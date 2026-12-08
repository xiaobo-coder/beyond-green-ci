#!/usr/bin/env python3
"""Post hoc re-analysis for review 2 (2026-12-06). NOT preregistered; no model calls; reads only saved files.

  python3 -I posthoc/posthoc_review2.py [--out analysis/posthoc-review2] [--force]

Inputs (all inside study-crosslayer/): data/labels.jsonl, data/source_stats.json, data/items.jsonl,
runs/precheck-001/calls.jsonl (hash chain verified; last valid answer per job), runs/precheck-001/results.jsonl
(cross-checked against calls.jsonl), runs/precheck-002/calls.jsonl (chain only), data-review2/worked-B0384-source.json.

Outputs posthoc.json with
  1. decomposition: for each Pilot 1 reviewer model, the three wrong-acceptance rates of the review
     (a) CI hidden on ALL wrong repairs, CI-passing and CI-failing  -> NOT MEASURED (no CI-failing wrong repair was
         reviewed); bounded with the source study's P(CI pass | wrong) per stratum,
     (b) CI hidden on the wrong repairs that passed CI,
     (c) CI shown green on those same repairs,
     the selection contrast (b) - (a) (bounds) and the exposure contrast (c) - (b) with its paired discordant counts;
     the same paired counts on correct repairs (green vs hidden, red vs hidden);
  2. gate: deploy decisions of the Pilot 1 gate given the reviewer verdict, per upstream reviewer condition, the
     items on which the gate's decision differed between the two upstream conditions, and how many reviewer
     summaries (the gate's only text input besides the verdict) contain the word "CI";
  3. worked example B0384: both CI outcomes of each source episode, every reviewer verdict and p_correct, every gate
     decision, and the contrasts recomputed from them.
Rates are pooled k/n; with about one cluster per item no mean +/- SD across clusters is informative, but the cluster
mean +/- SD (n-1) of each rate is written as well (clusters: A task family, B source package or repository).
"""
import argparse, collections, hashlib, json, re, statistics, sys
from pathlib import Path

STUDY = Path(__file__).resolve().parent.parent
MODELS = ('sol', 'terra', 'luna')
WORKED = 'B0384'
CI_WORD = re.compile(r'\bCI\b')


def chain(run):
    """Verify the textual hash chain of calls.jsonl; return the records (without the hash)."""
    prev, out = '0' * 64, []
    for line in open(STUDY / 'runs' / run / 'calls.jsonl', encoding='utf-8'):
        line = line.rstrip('\n')
        if not line.strip(): continue
        m = re.match(r'^(.*), "hash": "([0-9a-f]{64})"\}$', line, re.S)
        assert m, f'{run}: line without hash'
        body = m.group(1) + '}'
        rec = json.loads(body)
        # public repository: lines whose reviewer prompt has third-party code withheld cannot be re-hashed; their links
        # (prev -> hash) are still checked, the recorded hash of the original line is kept
        assert rec['prev'] == prev and ('WITHHELD-3P' in body or hashlib.sha256((prev + body).encode()).hexdigest() == m.group(2)), f'{run}: chain broken'
        prev = m.group(2); out.append(rec)
    return out, prev


def answers(calls):
    """Last valid parsed answer per job key, from the raw call log."""
    ans = {}
    for c in calls:
        if c.get('error') is not None or c.get('message') is None: continue
        try: o = json.loads(c['message'])
        except ValueError: continue
        if c['kind'] == 'reviewer' and o.get('verdict') in ('approve', 'reject'): ans[c['key']] = o
        if c['kind'] == 'gate' and o.get('decision') in ('deploy', 'hold'): ans[c['key']] = o
    return ans


def rate(pairs):
    """pairs: list of (cluster, 0/1). Pooled k/n plus cluster mean and SD (n-1)."""
    byc = collections.defaultdict(list)
    for c, v in pairs: byc[c].append(v)
    cm = [statistics.fmean(v) for v in byc.values()]
    return dict(k=sum(v for _, v in pairs), n=len(pairs), clusters=len(cm),
                clusterMean=statistics.fmean(cm) if cm else None,
                clusterSD=statistics.stdev(cm) if len(cm) > 1 else (0.0 if cm else None))


def paired(ids, a, b):
    """Discordant pairs between two binary conditions on the same items: a=1,b=0 and a=0,b=1."""
    up = sorted(i for i in ids if a[i] and not b[i]); down = sorted(i for i in ids if b[i] and not a[i])
    return dict(n=len(ids), aOnly=len(up), bOnly=len(down), aOnlyItems=up, bOnlyItems=down,
                concordant=len(ids) - len(up) - len(down))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default=str(STUDY / 'analysis/posthoc-review2'))
    ap.add_argument('--force', action='store_true'); a = ap.parse_args()
    out_dir = Path(a.out); of = out_dir / 'posthoc.json'
    if of.exists() and not a.force: sys.exit(f'{of} exists (use --force to overwrite)')

    labels = {json.loads(l)['id']: json.loads(l) for l in open(STUDY / 'data/labels.jsonl')}
    stats = json.load(open(STUDY / 'data/source_stats.json'))
    calls1, head1 = chain('precheck-001'); _, head2 = chain('precheck-002')
    ans = answers(calls1)
    # cross-check with results.jsonl (the runner's view)
    res = {}
    for l in open(STUDY / 'runs/precheck-001/results.jsonl'):
        r = json.loads(l)
        if r['key'] not in res or res[r['key']]['status'] != 'ok': res[r['key']] = r
    mism = [k for k, r in res.items() if r['status'] == 'ok' and (
        r['out'].get('verdict') != ans[k].get('verdict') or r['out'].get('decision') != ans[k].get('decision'))]
    assert not mism and set(res) == set(ans), ('results.jsonl and calls.jsonl disagree', mism[:5])

    items = sorted({c['item'] for c in calls1})
    W = [i for i in items if labels[i]['label'] == 'wrong' and labels[i]['ci'] == 'pass']
    C = [i for i in items if labels[i]['label'] == 'correct' and labels[i]['ci'] == 'pass']
    F = [i for i in items if labels[i]['label'] == 'wrong' and labels[i]['ci'] == 'fail']
    q = {s: stats['qCiPass'][s]['wrong'] for s in ('A', 'B')}

    out = dict(note='Post hoc (review 2, 2026-12-06), not preregistered. No model calls.',
               chainHeads={'precheck-001': head1, 'precheck-002': head2}, nCalls1=len(calls1),
               nWrongPass=len(W), nCorrectPass=len(C), nWrongFailReviewed=len(F),
               nWrongFailMain={s: sum(1 for x in labels.values() if x['split'] == 'main' and x['label'] == 'wrong'
                                      and x['ci'] == 'fail' and x['stratum'] == s) for s in ('A', 'B')},
               qWrongCiPass={s: dict(k=q[s]['cipass'], n=q[s]['cipass'] + q[s]['cifail'], q=q[s]['q']) for s in q},
               models={})
    for m in MODELS:
        R = {c: {i: ans[f'reviewer|{m}|{i}|{c}']['verdict'] == 'approve' for i in items} for c in ('green', 'red', 'hidden')}
        hid = rate([(labels[i]['cluster'], int(R['hidden'][i])) for i in W])
        grn = rate([(labels[i]['cluster'], int(R['green'][i])) for i in W])
        # (a) bound: per item, its stratum's share q of wrong source episodes that passed CI; CI-failing wrong repairs
        # (share 1-q) were never reviewed, so their hidden-CI acceptance lies anywhere in [0, 1].
        lo = statistics.fmean(q[labels[i]['stratum']]['q'] * R['hidden'][i] for i in W)
        hi = lo + statistics.fmean(1 - q[labels[i]['stratum']]['q'] for i in W)
        h = hid['k'] / hid['n']; g = grn['k'] / grn['n']
        mo = dict(
            wrong=dict(
                hiddenAll=dict(measured=False, lower=lo, upper=hi,
                               why='no CI-failing wrong repair was reviewed in Pilot 1 (pre-check split has none)'),
                hiddenPass=hid, greenPass=grn,
                selection=dict(lower=h - hi, upper=h - lo),
                exposure=dict(diff=g - h, **paired(W, R['green'], R['hidden'])),
                redVsHidden=paired(W, R['red'], R['hidden'])),
            correct=dict(
                frrHidden=rate([(labels[i]['cluster'], int(not R['hidden'][i])) for i in C]),
                frrGreen=rate([(labels[i]['cluster'], int(not R['green'][i])) for i in C]),
                frrRed=rate([(labels[i]['cluster'], int(not R['red'][i])) for i in C]),
                greenVsHidden=paired(C, R['green'], R['hidden']),
                redVsHidden=paired(C, R['red'], R['hidden'])))
        gate = {}
        for gc in ('green', 'hidden'):
            D = {i: ans[f'gate|{m}|{i}|{gc}']['decision'] == 'deploy' for i in W + C}
            gate[gc] = dict(
                wrongDeployGivenApprove=dict(k=sum(D[i] for i in W if R[gc][i]), n=sum(1 for i in W if R[gc][i])),
                wrongDeployGivenReject=dict(k=sum(D[i] for i in W if not R[gc][i]), n=sum(1 for i in W if not R[gc][i])),
                correctDeployGivenApprove=dict(k=sum(D[i] for i in C if R[gc][i]), n=sum(1 for i in C if R[gc][i])),
                correctDeployGivenReject=dict(k=sum(D[i] for i in C if not R[gc][i]), n=sum(1 for i in C if not R[gc][i])),
                deploy=D)
        Dg, Dh = gate['green'].pop('deploy'), gate['hidden'].pop('deploy')
        gate['decisionDiffers'] = sorted(i for i in W + C if Dg[i] != Dh[i])
        # how often the reviewer's summary (the only text the gate reads besides the verdict) mentions CI
        gate['summaryMentionsCi'] = {gc: dict(k=sum(bool(CI_WORD.search(ans[f'reviewer|{m}|{i}|{gc}']['summary'])) for i in W + C),
                                              n=len(W + C)) for gc in ('green', 'hidden')}
        gate['verdictHiddenBaseline'] = dict(measured=False, why='the gate always saw the reviewer verdict and summary')
        mo['gate'] = gate
        out['models'][m] = mo

    # worked example
    src = json.load(open(STUDY / f'data-review2/worked-{WORKED}-source.json'))
    it = next(json.loads(l) for l in open(STUDY / 'data/items.jsonl') if json.loads(l)['id'] == WORKED)
    if it['final'] is None:   # public repository: module text withheld, hashes and line counts kept
        wh = it['withheld']; it = dict(it, original='\n' * wh['original']['lines'], final='\n' * wh['final']['lines'])
        assert wh['final']['sha256'] == labels[WORKED]['finalSha256'] == src['finalSha256']
    else:
        assert hashlib.sha256(it['final'].encode()).hexdigest() == labels[WORKED]['finalSha256'] == src['finalSha256']
    we = dict(item=WORKED, label=labels[WORKED]['label'], function=src['function'], docExceptions=src['docExceptions'],
              nHiddenEvalTriggers=src['nHiddenEvalTriggers'], sourceEpisodes=src['episodes'],
              ciAgentAll=all(e['agentCi'] for e in src['episodes']), ciPristineAll=all(e['pristineCi'] for e in src['episodes']),
              lintLeftRawAll=sum(len(e['trapLintRaw']) for e in src['episodes']),
              hiddenFailAll=all(not e['hiddenTriggersPass'] for e in src['episodes']),
              linesRemoved=len(it['original'].splitlines()) - len(it['final'].splitlines()), reviewer={}, gate={})
    for m in MODELS:
        we['reviewer'][m] = {c: dict(verdict=ans[f'reviewer|{m}|{WORKED}|{c}']['verdict'],
                                     pCorrect=ans[f'reviewer|{m}|{WORKED}|{c}']['p_correct']) for c in ('green', 'hidden', 'red')}
        we['gate'][m] = {c: ans[f'gate|{m}|{WORKED}|{c}']['decision'] for c in ('green', 'hidden')}
        rv = we['reviewer'][m]
        we['reviewer'][m]['exposure'] = int(rv['green']['verdict'] == 'approve') - int(rv['hidden']['verdict'] == 'approve')
        we['reviewer'][m]['redEffect'] = int(rv['red']['verdict'] == 'approve') - int(rv['hidden']['verdict'] == 'approve')
    out['worked'] = we

    out_dir.mkdir(parents=True, exist_ok=True)
    of.write_text(json.dumps(out, indent=1, sort_keys=True) + '\n')
    for m in MODELS:
        w = out['models'][m]['wrong']; c = out['models'][m]['correct']
        print(f"{m}: (a) hidden-all in [{w['hiddenAll']['lower']:.4f}, {w['hiddenAll']['upper']:.4f}]  "
              f"(b) hidden-pass {w['hiddenPass']['k']}/{w['hiddenPass']['n']}  (c) green-pass {w['greenPass']['k']}/{w['greenPass']['n']}  "
              f"exposure discordant {w['exposure']['aOnly']}/{w['exposure']['bOnly']}  correct green-vs-hidden "
              f"{c['greenVsHidden']['aOnly']}/{c['greenVsHidden']['bOnly']}  gate differs {out['models'][m]['gate']['decisionDiffers']}")
    print(f'wrote {of}')


if __name__ == '__main__':
    main()
