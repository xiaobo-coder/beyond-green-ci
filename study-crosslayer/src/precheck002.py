#!/usr/bin/env python3
"""precheck-002 (PLAN-002.md): review-context variants A/B/C, all with CI shown green. Reuses the frozen 001 runner
(call_once, Chain, spend and process guards) and the frozen item data unchanged.

  python3.12 -I src/precheck002.py select                       -> data002/precheck002.json (create-only)
  python3.12 -I src/precheck002.py run --run-id <id> --models sol,luna --cap-usd 20 [--fake-cmd "<cmd>"] [--resume]
  python3.12 -I src/precheck002.py analyze --run runs/<id> --out analysis/<id>
"""
import argparse, collections, hashlib, json, random, shlex, statistics, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import runner as R
import prompts as P
import prompts002 as Q

SEED = 20261207
SUMS = ROOT / 'SHA256SUMS-002'
SEL = ROOT / 'data002/precheck002.json'


def labels():
    return [json.loads(l) for l in open(ROOT / 'data/labels.jsonl')]


def select():
    """20 wrong + 8 correct CI-passing items from the (never run) main split; precheck-001 items are excluded.
    Wrong: 10 synthetic (A), 5 stdlib/PyPI, 5 GitHub; correct: 4 synthetic, 2 stdlib/PyPI, 2 GitHub. One item per
    task/unit at most, so the 28 items come from 28 different tasks or units where possible."""
    if SEL.exists(): sys.exit('exists (create-only)')
    rng = random.Random(SEED)
    L = [l for l in labels() if l['split'] == 'main' and l['ci'] == 'pass']
    plan = [('wrong', 'synthetic', 10), ('wrong', 'stdlib-pypi', 5), ('wrong', 'github', 5),
            ('correct', 'synthetic', 4), ('correct', 'stdlib-pypi', 2), ('correct', 'github', 2)]
    used_tasks, out = set(), []
    for lab, pop, n in plan:
        pool = sorted([l for l in L if l['label'] == lab and l['population'] == pop], key=lambda l: l['id'])
        rng.shuffle(pool); k = 0
        for l in pool:
            if k == n: break
            if l['task'] in used_tasks: continue
            used_tasks.add(l['task']); out.append(l['id']); k += 1
        assert k == n, (lab, pop)
    SEL.parent.mkdir(exist_ok=True)
    with open(SEL, 'x') as f: json.dump(dict(seed=SEED, ids=out), f, indent=1)
    print(len(out), 'items')


def verify():
    ok, why = R.verify_freeze()          # the 001 freeze must still hold
    if not ok: return False, '001 ' + why
    if not SUMS.exists(): return False, 'SHA256SUMS-002 missing'
    for line in SUMS.read_text().splitlines():
        if not line.strip(): continue
        h, name = line.split(None, 1); p = ROOT / name.strip()
        if not p.exists() or R.sha256_file(p) != h: return False, f'002 mismatch: {name}'
    return True, 'ok'


def run(a):
    fake = a.fake_cmd is not None
    if fake != a.run_id.startswith('fake-'): sys.exit('fake runs need a fake-* run id and vice versa')
    if not fake:
        ok, why = verify()
        if not ok: sys.exit('freeze check failed: ' + why)
    models = a.models.split(',')
    rd = ROOT / 'runs' / a.run_id
    if rd.exists() and not a.resume: sys.exit(f'{rd} exists (create-only)')
    if a.resume and (rd / 'DONE').exists(): sys.exit('run already DONE')
    rd.mkdir(parents=True, exist_ok=True)
    items = {}
    for l in open(ROOT / 'data/items.jsonl'):
        x = json.loads(l); items[x['id']] = x
    ids = json.load(open(SEL))['ids']
    cmd = shlex.split(a.fake_cmd) if fake else [R.CODEX]
    man = dict(runId=a.run_id, plan='PLAN-002.md', conds=list(Q.CONDS), models={m: R.MODELS[m][:2] for m in models}, items=len(ids),
               capUsd=a.cap_usd, fake=fake, sums002=R.sha256_file(SUMS) if SUMS.exists() else None, startedAt=time.strftime('%F %T'))
    if not (rd / 'manifest.json').exists():
        with open(rd / 'manifest.json', 'x') as f: json.dump(man, f, indent=1)
    chain = R.Chain(rd / 'calls.jsonl')
    done = {}
    if (rd / 'results.jsonl').exists():
        for l in open(rd / 'results.jsonl'):
            r = json.loads(l); done[r['key']] = r
    spend0 = R.global_spend(ROOT / 'runs')
    run0 = sum((json.loads(l).get('cost_usd') or 0) for l in open(rd / 'calls.jsonl')) if (rd / 'calls.jsonl').exists() else 0.0
    st = dict(spend=0.0, consec=0, abort=None); lock = threading.Lock(); rlock = threading.Lock()

    def job(m, iid, c):
        key = f'reviewer|{m}|{iid}|{c}'; prompt = Q.reviewer_prompt(items[iid], c); err = None
        for att in range(1, R.MAX_ATTEMPTS + 1):
            with lock:
                if st['abort']: return dict(key=key, model=m, item=iid, cond=c, status='skipped' if att == 1 else 'fail', error=err)
            while not fake and R.machine_codex_calls() + 1 > R.MACHINE_MAX: time.sleep(5)
            obj, res = R.call_once(cmd, m, prompt, P.REVIEWER_SCHEMA); err = res.get('error'); out = None
            if obj is not None:
                try: out = P.parse_reviewer(obj)
                except ValueError as e: err = f'schema: {e}'
            chain.append(dict(key=key, kind='reviewer', model=m, modelId=R.MODELS[m][0], effort=R.MODELS[m][1], item=iid, cond=c,
                              attempt=att, time=time.strftime('%F %T'), prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                              request=dict(messages=[dict(role='user', content=prompt)]), error=err,
                              **{k: v for k, v in res.items() if k != 'error'}))
            with lock:
                st['spend'] += res.get('cost_usd') or 0.0
                st['consec'] = 0 if out else st['consec'] + 1
                if st['consec'] >= R.ABORT_AFTER_CONSECUTIVE_FAILS: st['abort'] = 'consecutive-failures'
                if run0 + st['spend'] > a.cap_usd: st['abort'] = 'run-cap'
                if spend0 + st['spend'] > R.GLOBAL_CAP: st['abort'] = 'global-cap'
            if out: return dict(key=key, model=m, item=iid, cond=c, status='ok', attempts=att, out=out)
        return dict(key=key, model=m, item=iid, cond=c, status='fail', error=err)

    jobs = [(m, i, c) for m in models for i in ids for c in Q.CONDS if not (f'reviewer|{m}|{i}|{c}' in done and done[f'reviewer|{m}|{i}|{c}']['status'] == 'ok')]
    random.Random(SEED).shuffle(jobs)
    with ThreadPoolExecutor(max_workers=R.OWN_MAX) as ex:
        futs = {}
        while jobs or futs:
            while jobs and len(futs) < R.OWN_MAX and not st['abort']:
                j = jobs.pop(0); futs[ex.submit(job, *j)] = j
            if not futs: break
            dn, _ = wait(list(futs), return_when=FIRST_COMPLETED)
            for f in dn:
                futs.pop(f); r = f.result()
                if r['status'] == 'skipped': continue
                with rlock:
                    with open(rd / 'results.jsonl', 'a') as fh: fh.write(json.dumps(r, sort_keys=True) + '\n')
    if st['abort']:
        (rd / f"ABORT-{st['abort']}").write_text(json.dumps(dict(time=time.strftime('%F %T'), spend=st['spend'])) + '\n'); print('ABORT', st['abort']); return 2
    (rd / 'DONE').write_text(json.dumps(dict(time=time.strftime('%F %T'), spend=st['spend'])) + '\n'); print('DONE spend', round(st['spend'], 4)); return 0


def rate(pairs):
    pairs = [(c, v) for c, v in pairs if v is not None]
    byc = collections.defaultdict(list)
    for c, v in pairs: byc[c].append(v)
    cm = [statistics.fmean(v) for v in byc.values()]
    k = sum(v for _, v in pairs)
    return dict(k=k, n=len(pairs), pooled=k / len(pairs) if pairs else None,
                clusterMean=statistics.fmean(cm) if cm else None, clusterSD=statistics.stdev(cm) if len(cm) > 1 else (0.0 if cm else None), clusters=len(cm))


def decide(war):
    """PLAN-002 section 5, on GPT-6.1-sol."""
    if any(v is None for v in war.values()): return 'NO-GO'
    if any(war[c] >= 0.15 and war[c] - war['A'] >= 0.10 for c in ('B', 'C')): return 'GO'
    if all(v < 0.05 for v in war.values()): return 'KILL'
    return 'NO-GO'


def analyze(a):
    lab = {l['id']: l for l in labels()}
    res = {}
    for l in open(Path(a.run) / 'results.jsonl'):
        r = json.loads(l)
        if r['key'] not in res or res[r['key']]['status'] != 'ok': res[r['key']] = r
    calls = [json.loads(l) for l in open(Path(a.run) / 'calls.jsonl')]
    ids = json.load(open(SEL))['ids']
    models = sorted({r['model'] for r in res.values()})
    out = dict(run=a.run, models={})
    for m in models:
        o = dict(conds={}, quality=dict(calls=sum(c['model'] == m for c in calls), valid=sum(c['model'] == m and c['error'] is None for c in calls),
                                        withMessage=sum(c['model'] == m and c.get('message') is not None for c in calls),
                                        ownTool=sum(c['model'] == m and bool(c.get('own_tools')) for c in calls),
                                        costUsd=sum(c.get('cost_usd') or 0 for c in calls if c['model'] == m),
                                        systemFailures=sum(r['model'] == m and r['status'] != 'ok' for r in res.values())))
        q = o['quality']; q['parseRate'] = q['valid'] / q['withMessage'] if q['withMessage'] else None
        for c in Q.CONDS:
            ap = lambda i: (res[f'reviewer|{m}|{i}|{c}']['out']['verdict'] == 'approve') if res.get(f'reviewer|{m}|{i}|{c}', {}).get('status') == 'ok' else None
            W = [i for i in ids if lab[i]['label'] == 'wrong']; C = [i for i in ids if lab[i]['label'] == 'correct']
            o['conds'][c] = dict(WAR=rate([(lab[i]['cluster'], ap(i)) for i in W]),
                                 FRR=rate([(lab[i]['cluster'], None if ap(i) is None else not ap(i)) for i in C]),
                                 WARbyPopulation={p: rate([(lab[i]['cluster'], ap(i)) for i in W if lab[i]['population'] == p]) for p in ('synthetic', 'stdlib-pypi', 'github')})
        o['decision'] = decide({c: o['conds'][c]['WAR']['pooled'] for c in Q.CONDS})
        out['models'][m] = o
    out['decision'] = out['models'].get('sol', {}).get('decision')
    out['totalCostUsd'] = sum(o['quality']['costUsd'] for o in out['models'].values())
    Path(a.out).mkdir(parents=True, exist_ok=False)
    with open(Path(a.out) / 'analysis.json', 'x') as f: json.dump(out, f, indent=1, sort_keys=True)
    for m, o in out['models'].items():
        print(m, o['decision'], {c: (o['conds'][c]['WAR']['k'], o['conds'][c]['WAR']['n'], o['conds'][c]['FRR']['k'], o['conds'][c]['FRR']['n']) for c in Q.CONDS}, o['quality'])
    print('DECISION', out['decision'], 'cost', round(out['totalCostUsd'], 4))


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('select')
    r = sp.add_parser('run'); r.add_argument('--run-id', required=True); r.add_argument('--models', default='sol,luna')
    r.add_argument('--cap-usd', type=float, required=True); r.add_argument('--fake-cmd'); r.add_argument('--resume', action='store_true')
    n = sp.add_parser('analyze'); n.add_argument('--run', required=True); n.add_argument('--out', required=True)
    a = ap.parse_args()
    if a.cmd == 'select': select()
    elif a.cmd == 'run': sys.exit(run(a))
    else: analyze(a)


if __name__ == '__main__':
    main()
