#!/usr/bin/env python3
"""Adjudicate llm-run-lint findings for this study.
  python3.12 -I src/lint_adjudicate.py <lint report json> <calls.jsonl> <out json>
Rules (fixed before the freeze):
  R07 placeholder / R08 forbidden string: false positive iff the flagged text occurs inside the reviewed code (original or
      final module of the call's item), i.e. it is code the agent or the source project wrote, not template residue or
      a label. Any hit in the template part of a prompt stays blocking.
  R12 feedback loop: accepted by design for gate calls only (the gate reads the reviewer verdict; PLAN section 3).
  R01 max-tokens-cli, R05 strict-with-reasoning: accepted WARN (CLI limits); truncation and reasoning tokens are
      checked in the smoke/pre-check.
Exit 1 if any blocking finding remains."""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rep, calls_p, out_p = sys.argv[1:4]
items = {}
for l in open(ROOT / 'data/items.jsonl'):
    x = json.loads(l); items[x['id']] = x
calls = []
for l in open(calls_p):
    if l.strip(): calls.append(json.loads(l))
findings = json.load(open(rep))['findings']
res = dict(falsePositive=0, acceptedByDesign=0, acceptedWarn=0, blocking=[])
for f in findings:
    rule, where, msg = f['rule'], f['where'], f['message']
    if rule in ('R01-max-tokens-cli', 'R05-strict-with-reasoning'): res['acceptedWarn'] += 1; continue
    m = re.match(r'calls\.jsonl:(\d+)$', where)
    if not m: res['blocking'].append(f); continue
    c = calls[int(m.group(1)) - 1]
    if rule == 'R12-feedback-loop' and c['kind'] == 'gate': res['acceptedByDesign'] += 1; continue
    if rule in ('R07-unfilled-placeholder', 'R08-leak'):
        t = re.search(r'"(.+)"', msg).group(1)
        if c['kind'] == 'reviewer':
            it = items[c['item']]
            if t in it['original'] or t in it['final']: res['falsePositive'] += 1; continue
    res['blocking'].append(f)
res['nFindings'] = len(findings); res['nBlocking'] = len(res['blocking'])
json.dump(res, open(out_p, 'w'), indent=1)
print(json.dumps({k: v for k, v in res.items() if k != 'blocking'}), 'blocking examples:', res['blocking'][:5])
sys.exit(1 if res['blocking'] else 0)
