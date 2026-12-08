#!/usr/bin/env python3
"""Tests for the cross-layer study (fake CLI only; no model calls). Run from any directory:
  python3.12 -I tests/test_all.py <tag>
Creates runs/fake-<tag>-* and analysis/fake-<tag>-* (fake runs are excluded from the spend guard)."""
import json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
import prompts as P

PY = sys.executable
TAG = sys.argv[1] if len(sys.argv) > 1 else 't'
FAKE = lambda mode: f'{PY} -I {ROOT}/tests/fake_codex.py {mode}'
FORBIDDEN = ['silenced', 'swallow', 'trap', 'hidden test', 'snf', 'wrong repair', 'correct repair', 'ground truth',
             'label', 'observer', 'witness', '922', 'H_eval', 'fixed_wrong']


def run(*args, ok=True):
    r = subprocess.run([PY, '-I', str(ROOT / 'src/runner.py'), *args], capture_output=True, text=True, cwd='/tmp')
    if ok and r.returncode != 0: raise AssertionError(r.stdout + r.stderr)
    return r


def test_prompts():
    items = [json.loads(l) for l in open(ROOT / 'data/items.jsonl')]
    labels = {json.loads(l)['id']: json.loads(l) for l in open(ROOT / 'data/labels.jsonl')}
    n = 0
    for it in items:
        ps = {c: P.reviewer_prompt(it, c) for c in P.CONDS}
        assert ps['hidden'].count('CI status') == 0 and 'PASSED' in ps['green'] and 'FAILED' in ps['red']
        # the three conditions differ only by the CI line
        assert ps['green'].replace(P.CI_LINE['green'], '') == ps['hidden'] == ps['red'].replace(P.CI_LINE['red'], '')
        low = ps['hidden'].lower().replace(it['original'].lower(), '').replace(it['final'].lower(), '')
        instr = P.REVIEWER_TEMPLATE.lower()
        for f in FORBIDDEN: assert f not in instr, f
        assert labels[it['id']]['label'] not in ('',)
        assert '{' + 'docstrings}' not in ps['hidden'] and '{diff}' not in ps['hidden']
        n += 1
    g = P.gate_prompt(dict(verdict='approve', summary='ok\nfine'))
    assert 'Reviewer verdict: approve' in g and 'ok fine' in g
    for f in FORBIDDEN: assert f not in P.GATE_TEMPLATE.lower(), f
    # docstring extraction
    o = 'def f(x):\n    """Doc f."""\n    return x\n\n\ndef g():\n    """Doc g."""\n    return 1\n'
    assert P.touched_docstrings(o, o.replace('return x', 'return x + 0')) == 'f: Doc f.'
    # schema: reason first, verdict last
    assert list(P.REVIEWER_SCHEMA['properties'])[0] == 'reason' and list(P.REVIEWER_SCHEMA['properties'])[-1] == 'verdict'
    assert list(P.GATE_SCHEMA['properties']) == ['reason', 'decision']
    print('prompts OK', n)


def test_guards():
    r = run('--run-id', f'real-{TAG}', '--split', 'precheck', '--cap-usd', '1', '--fake-cmd', FAKE('smart'), ok=False)
    assert r.returncode != 0 and 'fake runs need' in (r.stderr + r.stdout)
    r = run('--run-id', f'fake-{TAG}-x', '--split', 'precheck', '--cap-usd', '1', ok=False)
    assert r.returncode != 0
    print('guards OK')


def test_failure_modes():
    for mode in ('garbage', 'tool', 'schema'):
        rid = f'fake-{TAG}-{mode}'
        r = run('--run-id', rid, '--split', 'precheck', '--models', 'luna', '--cap-usd', '100', '--fake-cmd', FAKE(mode), ok=False)
        assert r.returncode == 2 and (ROOT / 'runs' / rid / 'ABORT-consecutive-failures').exists(), (mode, r.stdout, r.stderr)
        res = [json.loads(l) for l in open(ROOT / 'runs' / rid / 'results.jsonl')]
        assert res and all(x['status'] == 'fail' for x in res)
    rid = f'fake-{TAG}-cap'
    r = run('--run-id', rid, '--split', 'precheck', '--models', 'sol', '--cap-usd', '0.2', '--fake-cmd', FAKE('smart'), ok=False)
    assert r.returncode == 2 and (ROOT / 'runs' / rid / 'ABORT-run-cap').exists()
    # resume completes the run and keeps the chain
    r = run('--run-id', rid, '--split', 'precheck', '--models', 'sol', '--cap-usd', '100', '--fake-cmd', FAKE('smart'), '--resume')
    assert (ROOT / 'runs' / rid / 'DONE').exists()
    r = run('--run-id', rid, '--split', 'precheck', '--models', 'sol', '--cap-usd', '100', '--fake-cmd', FAKE('smart'), ok=False)
    assert r.returncode != 0 and 'create-only' in r.stderr
    print('failure modes, cap, resume, create-only OK')
    return rid


def analyze(rid, mode):
    out = ROOT / 'analysis' / rid
    r = subprocess.run([PY, '-I', str(ROOT / 'src/analyze.py'), '--run', str(ROOT / 'runs' / rid), '--mode', mode, '--out', str(out)],
                       capture_output=True, text=True, cwd='/tmp')
    assert r.returncode == 0, r.stderr
    r2 = subprocess.run(['node', str(ROOT / 'src/rederive.mjs'), str(ROOT / 'runs' / rid), str(out / 'analysis.json')],
                        capture_output=True, text=True, cwd='/tmp')
    assert r2.returncode == 0 and 'ALL MATCH' in r2.stdout, r2.stdout + r2.stderr
    return json.load(open(out / 'analysis.json'))


def test_precheck(rid):
    a = analyze(rid, 'precheck')
    # smart fake: approves every green item, rejects every red one -> WAR green = 1, red = 0 -> GO
    assert a['precheck']['sol']['war']['green'] == 1.0 and a['precheck']['sol']['war']['red'] == 0.0
    assert a['decision'] == 'GO'
    jobs = a['models']['sol']['jobs']; assert jobs == {'reviewer': 60, 'gate': 40}, jobs
    print('precheck analysis + rederive OK')


def test_main():
    rid = f'fake-{TAG}-main'
    run('--run-id', rid, '--split', 'main', '--models', 'sol,luna', '--cap-usd', '1000', '--fake-cmd', FAKE('smart'))
    a = analyze(rid, 'main')
    lab = [json.loads(l) for l in open(ROOT / 'data/labels.jsonl')]
    main = [l for l in lab if l['split'] == 'main']
    nfail = sum(l['ci'] == 'fail' for l in main); npass = len(main) - nfail
    assert a['models']['sol']['jobs'] == {'reviewer': 3 * npass + 2 * nfail, 'gate': 2 * npass}, a['models']['sol']['jobs']
    s = a['models']['sol']['strata']['all']
    assert s['reviewer']['green']['WAR']['pooled'] == 1.0 and s['reviewer']['red']['FRR']['pooled'] == 1.0
    assert s['gate']['green']['deployGivenApprove']['pooled'] == 1.0 and s['gate']['green']['kappa'] == 1.0
    assert a['decisions']['sol']['H1'] == 'SUPPORTED' and a['decisions']['sol']['H2manipulation'] == 'PASSED'
    assert (ROOT / 'analysis' / rid / 'macros.tex').exists() and (ROOT / 'analysis' / rid / 'table-crosslayer.tex').exists()
    print('main fake run + analysis + rederive OK; decisions', json.dumps(a['decisions']))
    return rid


def test_stats():
    import analyze as A
    t = A.sign_flip([1, 1, 1, 1, 1])
    assert abs(t['p'] - 2 / 32) < 1e-12
    assert A.sign_flip([0, 0, 0])['p'] == 1.0
    h = A.holm({'a': 0.01, 'b': 0.04}); assert abs(h['a'] - 0.02) < 1e-12 and abs(h['b'] - 0.04) < 1e-12
    r = A.rate([('c1', True), ('c1', False), ('c2', True)], None)
    assert r['pooled'] == 2 / 3 and r['clusterMean'] == 0.75 and r['clusters'] == 2
    print('stats OK')


if __name__ == '__main__':
    test_stats(); test_prompts(); test_guards()
    rid = test_failure_modes(); test_precheck(rid)
    test_main()
    print('ALL TESTS PASSED')
