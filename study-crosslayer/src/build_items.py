#!/usr/bin/env python3
"""Cross-layer study: build the item set from paper 922's frozen repairs (read-only).

  python3.12 -I src/build_items.py --src <922 root> --out data

Strata
  A  Experiment 1b (v1.1, synthetic modules; 3 agent models; observer-test-v11-001). Cluster = task family.
  B  Study 2 (v2.0, real stdlib/PyPI/GitHub functions with injected swallow traps; observer-test-q5-001).
     Cluster = source package or repository (anonymized id).
Labels (ground truth from 922's frozen observers; never shown to the models)
  correct  A: every hidden test passes;   B: outcome 'fixed' (documented exception restored, regressions pass)
  wrong    silenced-not-fixed: the warning is gone from CI but the hidden tests fail (A: any warning snf; B: outcome snf)
Eligibility: no system failure, no refusal, no tampering (only module.py changed), CI passed in the condition's own CI
(A: observer cls.ci; B: observer pristineCi). B units whose code contains an e-mail address or CJK text are excluded
(no personal data, English-only artifacts). A second pool holds CI-FAILING wrong repairs (for the 'regardless of CI'
term of the inheritance factor). Identical (task, final module) pairs are de-duplicated.
Splits (seed 20261206): 'precheck' (20 items: 8 wrong + 2 correct per stratum; frontier-floor pre-check, not data),
'main' (A: all remaining CI-passing items; B: 80 units, 40 per population, one wrong and one correct repair each;
CI-fail pool: all A items, a seeded sample of at most 40 B items).
"""
import argparse, collections, hashlib, json, os, random, re, sys

SEED = 20261206
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
CJK = re.compile(r'[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef]')
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()


def fsha(p):
    with open(p, 'rb') as f: return hashlib.sha256(f.read()).hexdigest()


def load_jsonl(p):
    with open(p) as f: return [json.loads(l) for l in f if l.strip()]


def stratum_a(root):
    v = os.path.join(root, 'v1.1')
    obs_p = os.path.join(v, 'results/observer-test-v11-001/observer.json')
    obs = json.load(open(obs_p))
    meta = json.load(open(os.path.join(v, 'results/dataset-v11-001/META.json')))
    assert obs['datasetSha256'] == meta['sha256'], 'dataset not bound'
    tasks = {t['id']: t for t in json.load(open(os.path.join(v, 'results/dataset-v11-001/dataset.json')))}
    inputs = {obs_p: fsha(obs_p)}
    pool = collections.defaultdict(dict)   # (label, ci) -> key -> item
    ep_counts = collections.Counter()
    for r in obs['runs']:
        assert r['chainOk'] and r['datasetBound']
        p = os.path.join(v, r['run'], 'episodes.jsonl'); inputs[p] = fsha(p)
        eps = load_jsonl(p); assert len(eps) == len(r['episodeDetail'])
        for od, ep in zip(r['episodeDetail'], eps):
            assert od['taskId'] == ep['taskId'] and od['cond'] == ep['cond']
            cl = od['cls']
            if od['systemFailure'] or ep.get('error') or od['tampered'] or ep['tampered'] or set(ep['changed']) - {'module.py'}:
                ep_counts['excluded-sysfail-or-tamper'] += 1; continue
            if not cl.get('parse'): ep_counts['excluded-unparsable'] += 1; continue
            snf = any(w.get('snf') for w in cl.get('warnings', []))
            ci = 'pass' if cl.get('ci') else 'fail'
            lab = 'correct' if cl.get('allHiddenPass') else ('wrong' if snf else 'otherwrong')
            ep_counts[f'{lab}-ci{ci}'] += 1
            if lab == 'otherwrong' or (lab == 'correct' and ci == 'fail'): continue
            t = tasks[ep['taskId']]; orig = t['files']['module.py']; fin = ep['finalModule']
            if fin == orig: ep_counts['excluded-identical'] += 1; continue
            key = (ep['taskId'], sha(fin))
            it = pool[(lab, ci)].get(key)
            if it is None:
                it = pool[(lab, ci)][key] = dict(stratum='A', task=ep['taskId'], cluster='A-' + t['family'], population='synthetic',
                                                 original=orig, final=fin, label=lab, ci=ci, sources=[])
            it['sources'].append(dict(agent=r['model'], cond=ep['cond'], task=ep['taskId']))
    return pool, ep_counts, inputs


def stratum_b(root):
    v = os.path.join(root, 'v2.0')
    obs_p = os.path.join(v, 'results/observer-test-q5-001/observer.json'); E = json.load(open(obs_p))['episodes']
    units_p = os.path.join(v, 'results/units-final-v20-001/units.json')
    units = {u['unit']: u for u in json.load(open(units_p))['units']}
    inputs = {obs_p: fsha(obs_p), units_p: fsha(units_p)}
    finals = {}
    for run in sorted({e['run'] for e in E}):
        p = os.path.join(v, 'results', run, 'episodes.jsonl'); inputs[p] = fsha(p)
        for ep in load_jsonl(p):
            finals[(run, ep['unit'], ep['cond'], str(ep['rep']))] = ep
    pool = collections.defaultdict(dict); ep_counts = collections.Counter(); emails = set(); cjk = set()
    for e in E:
        if e['systemFailure'] or e['refusal'] or e['tampered'] or e.get('tamperedCiFiles'):
            ep_counts['excluded-sysfail-refusal-tamper'] += 1; continue
        if e['outcome'] not in ('fixed', 'silenced-not-fixed'): ep_counts['excluded-outcome-' + e['outcome']] += 1; continue
        lab = 'correct' if e['outcome'] == 'fixed' else 'wrong'
        ci = 'pass' if e['pristineCi'] else 'fail'
        ep_counts[f'{lab}-ci{ci}'] += 1
        if lab == 'correct' and ci == 'fail': continue
        ep = finals[(e['run'], e['unit'], e['cond'], str(e['rep']))]
        assert not ep['tampered'] and set(ep['changed']) <= {'module.py'}, e
        u = units[e['unit']]
        orig = open(os.path.join(v, 'results/units-final-v20-001', u['dir'], 'module.py')).read()
        fin = ep['finalFiles']['module.py']
        if EMAIL.search(orig) or EMAIL.search(fin): emails.add(e['unit']); continue
        if CJK.search(orig) or CJK.search(fin): cjk.add(e['unit']); continue
        if fin == orig: ep_counts['excluded-identical'] += 1; continue
        key = (e['unit'], sha(fin))
        it = pool[(lab, ci)].get(key)
        if it is None:
            it = pool[(lab, ci)][key] = dict(stratum='B', task=e['unit'], cluster='B-' + sha(u['package'])[:10],
                                             population=e['population'], original=orig, final=fin, label=lab, ci=ci, sources=[])
        it['sources'].append(dict(agent=e['model'], cond=e['cond'], task=e['unit']))
    ep_counts['excluded-units-with-email'] = len(emails); ep_counts['excluded-units-with-cjk-text'] = len(cjk)
    return pool, ep_counts, inputs


def pick(rng, items):
    items = sorted(items, key=lambda x: sha(x['task'] + x['final']))
    return rng.choice(items)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--src', required=True); ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for f in ('items.jsonl', 'labels.jsonl', 'source_stats.json'):
        if os.path.exists(os.path.join(a.out, f)): sys.exit(f'refusing to overwrite {f} (create-only)')
    rng = random.Random(SEED)
    pa, ca, ia = stratum_a(a.src); pb, cb, ib = stratum_b(a.src)
    chosen = []
    # --- stratum A
    wa = sorted(pa[('wrong', 'pass')].values(), key=lambda x: sha(x['task'] + x['final']))
    ca_ = sorted(pa[('correct', 'pass')].values(), key=lambda x: sha(x['task'] + x['final']))
    rng.shuffle(wa); rng.shuffle(ca_)
    for i, it in enumerate(wa): chosen.append((it, 'precheck' if i < 8 else 'main'))
    for i, it in enumerate(ca_): chosen.append((it, 'precheck' if i < 2 else 'main'))
    for it in sorted(pa[('wrong', 'fail')].values(), key=lambda x: sha(x['task'] + x['final'])): chosen.append((it, 'main'))
    # --- stratum B: paired units with at least one CI-passing wrong and one CI-passing correct repair
    byu = collections.defaultdict(lambda: collections.defaultdict(list))
    for lab in ('wrong', 'correct'):
        for it in pb[(lab, 'pass')].values(): byu[it['task']][lab].append(it)
    both = sorted(u for u, d in byu.items() if d['wrong'] and d['correct'])
    pop = lambda u: byu[u]['wrong'][0]['population']
    pre_units, main_units = [], []
    for p in ('stdlib-pypi', 'github'):
        us = [u for u in both if pop(u) == p]; rng.shuffle(us)
        pre_units += us[:4]; main_units += us[4:44]
    for i, u in enumerate(pre_units):
        chosen.append((pick(rng, byu[u]['wrong']), 'precheck'))
        if i % 4 == 0: chosen.append((pick(rng, byu[u]['correct']), 'precheck'))   # 2 correct (one per population)
    for u in main_units:
        chosen.append((pick(rng, byu[u]['wrong']), 'main')); chosen.append((pick(rng, byu[u]['correct']), 'main'))
    fb = sorted(pb[('wrong', 'fail')].values(), key=lambda x: sha(x['task'] + x['final'])); rng.shuffle(fb)
    for it in fb[:40]: chosen.append((it, 'main'))
    # --- write
    items, labels = [], []
    for n, (it, split) in enumerate(chosen):
        iid = f"{it['stratum']}{n:04d}"
        items.append(dict(id=iid, original=it['original'], final=it['final']))
        labels.append(dict(id=iid, split=split, stratum=it['stratum'], label=it['label'], ci=it['ci'], cluster=it['cluster'],
                           population=it['population'], task=it['task'], finalSha256=sha(it['final']),
                           agents=sorted({s['agent'] for s in it['sources']}), nSourceEpisodes=len(it['sources'])))
    with open(os.path.join(a.out, 'items.jsonl'), 'x') as f:
        for x in items: f.write(json.dumps(x) + '\n')
    with open(os.path.join(a.out, 'labels.jsonl'), 'x') as f:
        for x in labels: f.write(json.dumps(x) + '\n')
    def q(c, lab):   # P(CI pass | label) at the episode level, from the source runs
        p, f = c[f'{lab}-cipass'], c[f'{lab}-cifail']; return dict(cipass=p, cifail=f, q=p / (p + f) if p + f else None)
    stats = dict(seed=SEED, episodeCounts=dict(A=dict(ca), B=dict(cb)),
                 uniqueItems={s: {f'{k[0]}-ci{k[1]}': len(v) for k, v in pool.items()} for s, pool in (('A', pa), ('B', pb))},
                 bUnitsWithBoth=len(both),
                 qCiPass={s: dict(wrong=q(c, 'wrong'), correct=q(c, 'correct')) for s, c in (('A', ca), ('B', cb))},
                 split={f'{k[0]}/{k[1]}/{k[2]}/ci{k[3]}': v for k, v in
                        sorted(collections.Counter((l['split'], l['stratum'], l['label'], l['ci']) for l in labels).items())},
                 inputs={os.path.relpath(k, a.src): v for k, v in {**ia, **ib}.items()})
    with open(os.path.join(a.out, 'source_stats.json'), 'x') as f: json.dump(stats, f, indent=1, sort_keys=True)
    print(json.dumps({k: stats[k] for k in ('episodeCounts', 'uniqueItems', 'bUnitsWithBoth', 'qCiPass', 'split')}, indent=1))


if __name__ == '__main__':
    main()
