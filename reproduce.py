#!/usr/bin/env python3
"""Recompute every pilot number of "Beyond Green CI: Six Verification Gaps in AI Agent Workflows" from the shipped files.

  python3 -I reproduce.py            (Python 3.9 or later, standard library only; no network, no model calls)

Each step prints OK or FAIL; the last line is ALL MATCH or MISMATCH. Outputs go to out/ (rebuilt on every run).
  1. freeze: study-crosslayer/SHA256SUMS (Pilot 1) and SHA256SUMS-002 (Pilot 2) verify. Two frozen files differ on purpose
     (data/items.jsonl: third-party code withheld; src/runner.py: a local path generalized); for them the freeze hash
     must equal the original SHA-256 recorded in WITHHELD-SHA256SUMS and SANITIZED.md;
  2. call logs: the hash chain of both runs/*/calls.jsonl. Every link (prev -> hash) is checked; every line is re-hashed
     except the reviewer calls whose prompt had third-party code withheld (their recorded hash is the original's);
  3. Table 5 (pilot counts): recomputed here from the raw call logs and the labels and compared with paper/pilot-numbers.tex;
  4. frozen analyses: study-crosslayer/src/analyze.py and src/precheck002.py re-run into out/ and compared with the shipped
     analysis files;
  5. post hoc: posthoc/posthoc_review2.py re-run and compared with the shipped posthoc.json; draft/make_pilot_numbers.py
     re-run and compared with paper/pilot-numbers.tex (every macro);
  6. statistics: paper/scripts/make_stats_numbers.py re-run in out/tree and compared with paper/stats-numbers.tex (every
     macro); the McNemar p-values, Holm values and selection bounds are also recomputed independently here;
  7. Table 4 (worked example B0384): every cell recomputed from the call log and compared with the wk* macros;
  8. Node (optional; skipped if node is not installed): the frozen independent recounts src/rederive.mjs and
     src/rederive002.mjs on a copy of each call log whose chain is re-sealed over the shipped text (step 2 ties the
     shipped text to the original chain).
"""
import hashlib, json, math, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
S = HERE / 'study-crosslayer'
OUT = HERE / 'out'
MARK = 'WITHHELD-3P'
OK = True
NAME = {'sol': ('Sol', 'GPT-6.1-sol'), 'terra': ('Terra', 'GPT-6.1-terra'), 'luna': ('Luna', 'GPT-5.6-luna')}
sha = lambda b: hashlib.sha256(b).hexdigest()


def check(name, cond, detail=''):
    global OK
    OK &= bool(cond)
    print(f"[{'OK' if cond else 'FAIL'}] {name}" + (f': {detail}' if detail and not cond else ''))


def macros(p):
    return dict(re.findall(r'\\newcommand\{\\(\w+)\}\{(.*)\}', Path(p).read_text()))


def chain(run):
    """Return (records, head, n_withheld, ok)."""
    prev, recs, nw = '0' * 64, [], 0
    for line in open(S / 'runs' / run / 'calls.jsonl', encoding='utf-8'):
        line = line.rstrip('\n')
        if not line.strip(): continue
        m = re.match(r'^(.*), "hash": "([0-9a-f]{64})"\}$', line, re.S)
        if not m: return recs, prev, nw, False
        body = m.group(1) + '}'; rec = json.loads(body)
        if rec['prev'] != prev: return recs, prev, nw, False
        if MARK in body: nw += 1
        elif sha((prev + body).encode()) != m.group(2): return recs, prev, nw, False
        prev = m.group(2); recs.append(rec)
    return recs, prev, nw, True


def answers(recs):
    v, g, p = {}, {}, {}
    for c in recs:
        if c.get('error') is not None or c.get('message') is None: continue
        try: o = json.loads(c['message'])
        except ValueError: continue
        if c['kind'] == 'reviewer' and o.get('verdict') in ('approve', 'reject'):
            v[(c['model'], c['item'], c['cond'])] = o['verdict'] == 'approve'; p[(c['model'], c['item'], c['cond'])] = o['p_correct']
        if c['kind'] == 'gate' and o.get('decision') in ('deploy', 'hold'):
            g[(c['model'], c['item'], c['cond'])] = o['decision']
    return v, g, p


def mcnemar(b, c):
    n = b + c
    return 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, j) for j in range(min(b, c) + 1)) / 2 ** n)


def fmt(p):
    return f'{p:.3f}' if p >= 0.001 else '<0.001'


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def main():
    if OUT.exists(): shutil.rmtree(OUT)
    OUT.mkdir()
    py = [sys.executable, '-I']
    pm, sm = macros(HERE / 'paper/pilot-numbers.tex'), macros(HERE / 'paper/stats-numbers.tex')
    # 1. freeze
    withheld = {l.split(None, 1)[1].strip(): l.split()[0] for l in open(HERE / 'WITHHELD-SHA256SUMS') if l.strip() and not l.startswith('#')}
    sanitized = dict(re.findall(r'^\| `([0-9a-f]{64})` \| `([^`]+)`', (HERE / 'SANITIZED.md').read_text(), re.M))
    sanitized = {v: k for k, v in sanitized.items()}
    expected = {'data/items.jsonl': withheld.get('study-crosslayer/data/items.jsonl (original file, frozen in SHA256SUMS; contains the third-party code)'),
                'src/runner.py': sanitized.get('study-crosslayer/src/runner.py')}
    for sums in ('SHA256SUMS', 'SHA256SUMS-002'):
        bad, diff = [], []
        for line in open(S / sums):
            h, rel = line.split(None, 1); rel = rel.strip()
            if sha((S / rel).read_bytes()) == h: continue
            if rel in expected and expected[rel] == h: diff.append(rel)
            else: bad.append(rel)
        n = sum(1 for l in open(S / sums) if l.strip())
        check(f'freeze {sums}: {n - len(diff)}/{n} files unchanged' + (f'; original hash recorded for {", ".join(diff)}' if diff else ''),
              not bad, ', '.join(bad))
    # 2. chains
    r1, h1, w1, ok1 = chain('precheck-001'); r2, h2, w2, ok2 = chain('precheck-002')
    check(f'hash chain runs/precheck-001/calls.jsonl ({len(r1)} calls, {len(r1) - w1} re-hashed, {w1} with withheld code)', ok1)
    check(f'hash chain runs/precheck-002/calls.jsonl ({len(r2)} calls, {len(r2) - w2} re-hashed, {w2} with withheld code)', ok2)
    ph = json.load(open(S / 'analysis/posthoc-review2/posthoc.json'))
    check('chain heads = heads recorded in posthoc.json', ph['chainHeads'] == {'precheck-001': h1, 'precheck-002': h2})
    if not (ok1 and ok2): print('MISMATCH'); sys.exit(1)
    lab = {json.loads(l)['id']: json.loads(l) for l in open(S / 'data/labels.jsonl')}
    v1, g1, p1 = answers(r1); v2, _, _ = answers(r2)
    # 3. Table 5 counts
    cnt, bad = {}, []
    for (pilot, v, conds) in (('One', v1, ('green', 'red', 'hidden')), ('Two', v2, ('A', 'B', 'C'))):
        for m in {k[0] for k in v}:
            for c in conds:
                ids = sorted({i for (mm, i, cc) in v if mm == m and cc == c})
                W = [i for i in ids if lab[i]['label'] == 'wrong' and lab[i]['ci'] == 'pass']
                C = [i for i in ids if lab[i]['label'] == 'correct' and lab[i]['ci'] == 'pass']
                kw, kf = sum(v[(m, i, c)] for i in W), sum(not v[(m, i, c)] for i in C)
                cnt[(pilot, m, c)] = ((kw, len(W)), (kf, len(C)))
                key = f"p{pilot}{NAME[m][0]}{c.capitalize() if pilot == 'One' else c}"
                for suf, (k, n) in (('W', (kw, len(W))), ('F', (kf, len(C)))):
                    if pm.get(key + suf) != f'{k}/{n}': bad.append((key + suf, pm.get(key + suf), f'{k}/{n}'))
    check(f'Table 5: {2 * len(cnt)} WAR/FRR counts from the call logs = paper macros', not bad, str(bad[:4]))
    txt = ['Table 5 (recomputed): WAR = wrong repairs approved, FRR = correct repairs rejected']
    for pilot, conds in (('One', ('green', 'red', 'hidden')), ('Two', ('A', 'B', 'C'))):
        for c in conds:
            cells = [f'{NAME[m][1]} WAR {cnt[(pilot, m, c)][0][0]}/{cnt[(pilot, m, c)][0][1]} FRR {cnt[(pilot, m, c)][1][0]}/{cnt[(pilot, m, c)][1][1]}'
                     if (pilot, m, c) in cnt else f'{NAME[m][1]} not run' for m in ('sol', 'terra', 'luna')]
            txt.append(f"Pilot {1 if pilot == 'One' else 2} {c:<7} " + '; '.join(cells))
    (OUT / 'table5-pilot.txt').write_text('\n'.join(txt) + '\n'); print('\n'.join('      ' + t for t in txt))
    # 4. frozen analyses
    p = run(py + [str(S / 'src/analyze.py'), '--run', str(S / 'runs/precheck-001'), '--mode', 'precheck', '--out', str(OUT / 'analysis-001')])
    q = run(py + [str(S / 'src/precheck002.py'), 'analyze', '--run', str(S / 'runs/precheck-002'), '--out', str(OUT / 'analysis-002')], cwd=S)
    check('re-run frozen src/analyze.py (Pilot 1)', p.returncode == 0, p.stderr[-300:])
    check('re-run frozen src/precheck002.py analyze (Pilot 2)', q.returncode == 0, q.stderr[-300:])
    if p.returncode == 0 and q.returncode == 0:
        def strip(o):   # paths differ by machine; floats rounded (last-digit differences between Python versions)
            if isinstance(o, dict): return {k: strip(x) for k, x in o.items() if k not in ('run', 'manifest')}
            if isinstance(o, list): return [strip(x) for x in o]
            if isinstance(o, float): return round(o, 9)
            return o
        for new, old in ((OUT / 'analysis-001/analysis.json', S / 'analysis/precheck-001/analysis.json'),
                         (OUT / 'analysis-002/analysis.json', S / 'analysis/precheck-002/analysis.json')):
            check(f'{old.relative_to(HERE)} reproduced', strip(json.load(open(new))) == strip(json.load(open(old))))
        a1, a2 = json.load(open(OUT / 'analysis-001/analysis.json')), json.load(open(OUT / 'analysis-002/analysis.json'))
        check(f"frozen decisions: Pilot 1 {a1['decision']}, Pilot 2 {a2['decision']} (paper: {pm['pOneDecision']}, {pm.get('pTwoDecision')})",
              a1['decision'] == pm['pOneDecision'] and a2['decision'] == pm.get('pTwoDecision', a2['decision']))
    # 5. post hoc
    p = run(py + [str(S / 'posthoc/posthoc_review2.py'), '--out', str(OUT / 'posthoc')])
    check('re-run posthoc/posthoc_review2.py', p.returncode == 0, p.stderr[-300:])
    if p.returncode == 0:
        check('analysis/posthoc-review2/posthoc.json reproduced', json.load(open(OUT / 'posthoc/posthoc.json')) == ph)
    p = run(py + [str(S / 'draft/make_pilot_numbers.py'), '--out', str(OUT / 'pilot-numbers.tex')])
    check('re-run draft/make_pilot_numbers.py', p.returncode == 0, p.stderr[-300:])
    if p.returncode == 0:
        new = macros(OUT / 'pilot-numbers.tex')
        diff = sorted(k for k in set(new) | set(pm) if new.get(k) != pm.get(k))
        check(f'paper/pilot-numbers.tex reproduced ({len(pm)} macros)', not diff, str(diff[:5]))
    # 6. statistics: the paper's script in the authors' layout (latex/jss/scripts next to study-crosslayer)
    tree = OUT / 'tree'; (tree / 'latex/jss/scripts').mkdir(parents=True)
    shutil.copy2(HERE / 'paper/scripts/make_stats_numbers.py', tree / 'latex/jss/scripts/make_stats_numbers.py')
    try: os.symlink(S, tree / 'study-crosslayer', target_is_directory=True)
    except OSError: shutil.copytree(S, tree / 'study-crosslayer')
    p = run(py + [str(tree / 'latex/jss/scripts/make_stats_numbers.py')])
    check('re-run paper/scripts/make_stats_numbers.py', p.returncode == 0, p.stderr[-300:])
    if p.returncode == 0:
        new = macros(tree / 'latex/jss/stats-numbers.tex')
        diff = sorted(k for k in set(new) | set(sm) if new.get(k) != sm.get(k))
        check(f'paper/stats-numbers.tex reproduced ({len(sm)} macros)', not diff, str(diff[:5]))
    # independent recomputation of the paired tests and bounds
    items2 = sorted({i for (_, i, _) in v2}); wrong2 = [i for i in items2 if lab[i]['label'] == 'wrong']
    raw, bad = {}, []
    for m, M in (('sol', 'Sol'), ('luna', 'Luna')):
        for x, y in (('A', 'B'), ('A', 'C'), ('B', 'C')):
            up = sum(not v2[(m, i, x)] and v2[(m, i, y)] for i in wrong2); dn = sum(v2[(m, i, x)] and not v2[(m, i, y)] for i in wrong2)
            for k, val in ((f'st{M}{x}{y}Up', str(up)), (f'st{M}{x}{y}Down', str(dn)), (f'st{M}{x}{y}P', fmt(mcnemar(up, dn)))):
                if sm.get(k) != val: bad.append((k, sm.get(k), val))
            if x == 'A': raw[(M, x, y)] = mcnemar(up, dn)
    run_max = 0.0
    for r, (key, pv) in enumerate(sorted(raw.items(), key=lambda kv: kv[1])):
        run_max = max(run_max, min(1.0, (len(raw) - r) * pv))
        if sm.get(f'st{key[0]}{key[1]}{key[2]}Holm') != fmt(run_max): bad.append((key, fmt(run_max)))
    corr1 = sorted({i for (_, i, _) in v1 if lab[i]['label'] == 'correct'})
    b = sum(v1[('terra', i, 'green')] and not v1[('terra', i, 'hidden')] for i in corr1)
    c = sum(not v1[('terra', i, 'green')] and v1[('terra', i, 'hidden')] for i in corr1)
    if (sm['stTerraCorrB'], sm['stTerraCorrC'], sm['stTerraCorrP']) != (str(b), str(c), fmt(mcnemar(b, c))): bad.append(('terra correct', b, c))
    src = json.load(open(S / 'data/source_stats.json'))['episodeCounts']
    for st, tag in (('A', 'Syn'), ('B', 'Real')):
        ok_, fail = src[st]['wrong-cipass'], src[st]['wrong-cifail']
        if sm[f'stSelBound{tag}'] != f'{100 * fail / (ok_ + fail):.1f}': bad.append(('selection bound', tag))
    check('McNemar p (7 contrasts), Holm (4), selection bounds (2), recomputed independently = paper macros', not bad, str(bad[:4]))
    # 7. Table 4, worked example
    W = 'B0384'; bad = []
    if pm['wkItem'] != W: bad.append('wkItem')
    for m in ('sol', 'terra', 'luna'):
        M = NAME[m][0]
        for c in ('green', 'red', 'hidden'):
            vv = 'approve' if v1[(m, W, c)] else 'reject'
            if pm[f'wk{M}{c.capitalize()}V'] != vv: bad.append((m, c, 'verdict'))
            if pm[f'wk{M}{c.capitalize()}P'] != f'{p1[(m, W, c)]:g}': bad.append((m, c, 'p_correct', p1[(m, W, c)]))
        for c in ('green', 'hidden'):
            if pm[f'wk{M}Gate{c.capitalize()}'] != g1[(m, W, c)]: bad.append((m, c, 'gate'))
        if pm[f'wk{M}Exp'] != str(int(v1[(m, W, 'green')]) - int(v1[(m, W, 'hidden')])): bad.append((m, 'exposure'))
    it = next(json.loads(l) for l in open(S / 'data/items.jsonl') if json.loads(l)['id'] == W)['withheld']
    srcw = json.load(open(S / f'data-review2/worked-{W}-source.json'))
    if pm['wkLinesRemoved'] != str(it['original']['lines'] - it['final']['lines']): bad.append('lines removed')
    if pm['wkEpisodes'] != str(len(srcw['episodes'])) or pm['wkTriggers'] != str(srcw['nHiddenEvalTriggers']): bad.append('source episodes')
    check('Table 4 (worked example B0384): verdicts, p_correct, gate decisions, contrasts, source episodes = paper macros', not bad, str(bad[:4]))
    w = [f"Table 4, worked example {W}: function {srcw['function']} ({it['upstream']['repository']}, {it['upstream']['path']}), label wrong"]
    for m in ('sol', 'terra', 'luna'):
        w.append('  ' + f'{NAME[m][1]:<14}' + '; '.join(f"{c} {'approve' if v1[(m, W, c)] else 'reject'} ({p1[(m, W, c)]:g})" for c in ('green', 'hidden', 'red'))
                 + f"; gate after green {g1[(m, W, 'green')]}, after hidden {g1[(m, W, 'hidden')]}")
    (OUT / 'table4-worked.txt').write_text('\n'.join(w) + '\n'); print('\n'.join('      ' + x for x in w))
    # 8. Node recounts (optional)
    node = shutil.which('node')
    if not node:
        print('[SKIP] node not found: frozen Node recounts not run')
    else:
        for rid, script, an in (('precheck-001', 'rederive.mjs', 'analysis/precheck-001/analysis.json'),
                                ('precheck-002', 'rederive002.mjs', 'analysis/precheck-002/analysis.json')):
            d = OUT / 'resealed' / rid; d.mkdir(parents=True)
            prev, outl = '0' * 64, []
            for line in open(S / 'runs' / rid / 'calls.jsonl', encoding='utf-8'):
                if not line.strip(): continue
                rec = json.loads(line); rec.pop('hash'); rec['prev'] = prev
                body = json.dumps(rec, sort_keys=True); h = sha((prev + body).encode())
                outl.append(body[:-1] + ', "hash": "' + h + '"}'); prev = h
            (d / 'calls.jsonl').write_text('\n'.join(outl) + '\n')
            p = run([node, str(S / 'src' / script), str(d), str(S / an)])
            (OUT / f'node-{script}.txt').write_text(p.stdout + p.stderr)
            last = (p.stdout.strip().splitlines() or [''])[-1]
            ok = p.returncode == 0 and ('ALL MATCH' in last or ('MISMATCH' not in p.stdout and 'chain OK' in p.stdout))
            check(f'node src/{script} on the re-sealed copy of runs/{rid}/calls.jsonl: {last}', ok, p.stdout[-400:] + p.stderr[-300:])
    print('ALL MATCH' if OK else 'MISMATCH')
    sys.exit(0 if OK else 1)


if __name__ == '__main__':
    main()
