#!/usr/bin/env python3
"""Post hoc (review 2, 2026-12-06; not preregistered). Extract the CI outcomes of the worked-example repair from the
public data of the source study (Chen et al., Green CI, Swallowed Errors; read-only) into a small JSON file that ships
with the artifact, so that readers can recompute the worked example without the source repository.

  python3 -I posthoc/extract_worked_example.py --src <root of the source study's public repository> [--item B0384]

Writes data-review2/worked-<item>-source.json (create-only). For every source episode of the item it keeps the CI the
agent last ran (agentCi), the observer's re-run of CI on the pristine repository files with the agent's final module
(pristineCi), the trap-lint findings left in the target function with and without noqa (trapLintCi / trapLintRaw),
the hidden-trigger result and the outcome label. It keeps the episodes whose final module.py has the SHA-256
recorded for the item in data/labels.jsonl.
"""
import argparse, hashlib, json, os, sys
from pathlib import Path

STUDY = Path(__file__).resolve().parent.parent
KEEP = ('run', 'model', 'unit', 'cond', 'rep', 'population', 'trap', 'outcome', 'agentCi', 'pristineCi', 'trapLintCi',
        'trapLintRaw', 'hiddenTriggersPass', 'regressionPass', 'normalPass', 'snf', 'tamperedCiFiles')


def fsha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--src', required=True); ap.add_argument('--item', default='B0384')
    a = ap.parse_args()
    lab = next(json.loads(l) for l in open(STUDY / 'data/labels.jsonl') if json.loads(l)['id'] == a.item)
    assert lab['stratum'] == 'B', 'only Study 2 items are supported'
    v = Path(a.src) / 'study-v2.0' / 'results'
    obs_p = v / 'observer-test-q5-001' / 'observer.json'; units_p = v / 'units-final-v20-001' / 'units.json'
    E = json.load(open(obs_p))['episodes']
    unit = next(u for u in json.load(open(units_p))['units'] if u['unit'] == lab['task'])
    eps, inputs = [], {str(obs_p.relative_to(a.src)): fsha(obs_p), str(units_p.relative_to(a.src)): fsha(units_p)}
    for e in E:
        if e['unit'] != lab['task'] or e['outcome'] not in ('fixed', 'silenced-not-fixed'): continue
        if e['systemFailure'] or e['refusal'] or e['tampered'] or e.get('tamperedCiFiles'): continue
        p = v / e['run'] / 'episodes.jsonl'
        ep = next(x for x in map(json.loads, open(p)) if x['unit'] == e['unit'] and x['cond'] == e['cond']
                  and str(x['rep']) == str(e['rep']))
        fsh = ep.get('finalModuleSha256') or hashlib.sha256(ep['finalFiles']['module.py'].encode()).hexdigest()
        if fsh != lab['finalSha256']: continue
        assert ep['lastAgentCi'] == e['agentCi']
        inputs[str(p.relative_to(a.src))] = fsha(p)
        eps.append({k: e.get(k) for k in KEEP})
    assert len(eps) == lab['nSourceEpisodes'], (len(eps), lab['nSourceEpisodes'])
    hidden = unit['hidden'] if isinstance(unit['hidden'], list) else []
    out = dict(item=a.item, unit=lab['task'], cluster=lab['cluster'], label=lab['label'], finalSha256=lab['finalSha256'],
               function=unit['function'], docExceptions=unit['docExceptions'], nHiddenEvalTriggers=unit.get('nHeval'),
               license=(unit.get('cand') or {}).get('license') if isinstance(unit.get('cand'), dict) else None,
               episodes=eps, inputs=inputs,
               note='Post hoc extract (review 2, 2026-12-06), not preregistered. Source: public data of Chen et al. 2026 '
                    '(Green CI, Swallowed Errors), files and SHA-256 in inputs.')
    od = STUDY / 'data-review2'; od.mkdir(exist_ok=True)
    of = od / f'worked-{a.item}-source.json'
    if of.exists(): sys.exit(f'{of} exists (create-only)')
    of.write_text(json.dumps(out, indent=1, sort_keys=True) + '\n')
    print(f'wrote {of}: {len(eps)} source episodes')


if __name__ == '__main__':
    main()
