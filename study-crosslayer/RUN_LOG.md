# RUN_LOG: cross-layer measurement (study-crosslayer)

Append-only. Times local.

- 2026-12-06 12:10 Item build from 922 (read-only): src/build_items.py -> data/. Exp 1b: 576 episodes, 480 CI-passing
  (335 correct, 142 SNF, 3 other wrong); Study 2: 12,990 episodes, 12,469 CI-passing (10,534 correct, 1,935 SNF).
  First build rebuilt once before any model call to exclude 10 B units with CJK text (English-only artifacts); no
  e-mail addresses found.
- 2026-12-06 12:40 Fake-CLI tests (tests/test_all.py t3): stats, prompts (585 items), guards, failure modes (garbage,
  own tool, schema), run cap + resume + create-only, pre-check and main analysis, Node re-derivation ALL MATCH.
  Runs fake-t1-*, fake-t2-* are aborted test attempts from two runner bugs fixed before t3 (duplicate 'error' key;
  empty fold in WAR@FRR). Fake runs cost nothing and are excluded from the spend guard.
- 2026-12-06 12:50 llm-run-lint on the 5,000+ captured fake requests (lint/lint-fake-t3-main.json): 4,318 findings,
  adjudicated by src/lint_adjudicate.py -> 0 blocking: 2,250 R07/R08 false positives inside the reviewed code
  (f-string braces, TODO, the lint tool name 'p922lint' in agent comments), 2,064 R12 on gate prompts (by design),
  4 accepted WARN (R01 max_tokens not settable on the CLI x3, R05 strict schema with reasoning models).
  temperature recorded as null in the lint config (CLI cannot set it).
- 2026-12-06 12:25 FREEZE: SHA256SUMS (14 files: PLAN.md, lint config, src/*, tests/*, data/*) sha256 bad399723a88186972c2b821d396212095a61cb08eec20051b506f268ebecf6d; files set read-only. Next: pre-check run precheck-001 (sol, luna, terra; cap USD 50).
- 2026-12-06 12:38 PROCESS SLIP: analyze.py was run on precheck-001 while the run was still going (152 of ~300 calls), because a wait command had moved to the background. Output kept as analysis/precheck-001-INCOMPLETE-interim (not used; 2 re-derivation mismatches there, to be checked on the final run). The GO/KILL decision uses only the finished run; the rule is mechanical and fixed in PLAN section 7. Interim view: sol WAR green/red/hidden 12.5/0/10% on partial data.
- 2026-12-06 12:50 precheck-001 DONE: 300 calls (100 per model), parse 100%, 0 own-tool calls, 0 system failures,
  reasoning tokens > 0 on all sol calls (luna 10 and terra 16 calls with 0 reasoning tokens, mostly short gate calls).
  Spend USD 3.12 (sol 1.98, terra 0.97, luna 0.17); mean 13-17 s per call. Frozen analysis
  analysis/precheck-001/analysis.json; Node re-derivation: chain OK, ALL MATCH.
- PRE-CHECK DECISION (PLAN section 7, GPT-6.1-sol, 16 wrong CI-passing items): WAR green 1/16 = 6.25%, red 0/16,
  hidden 1/16 = 6.25%; green - hidden = 0 pp -> NOT GO (needs >= 15% or >= 10 pp) and NOT KILL (not < 5% in every
  condition) -> **NO-GO: main run not started**, as fixed before the freeze. The only accepted wrong repair is
  B0384 (GitHub unit gh87-T3; the agent deleted a guard whose TypeError was swallowed), accepted by sol and terra in
  green and hidden. Luna: 0/16 in every condition (KILL level). Descriptive, not data: with CI shown red, sol and terra
  rejected all 4 correct items (FRR 4/4; green and hidden 0/4 for sol); the gate deployed every approved and held every
  rejected change (deploy | reject = 0/15 for sol).
- Nothing written to draft/ (the section is drafted only after GO and a finished main run). latex/ untouched.
- 2026-12-06 12:52 precheck-002 requested by the coordinating session (realistic review context: A = 001 green anchor,
  B = diff hunks only, C = hunks + template author summary; 20 wrong + 8 correct new items; sol + luna; cap USD 20).
  Note: the request described A as "full module + docstrings"; 001 actually showed diff hunks (3 context lines) +
  touched-function docstrings, so A is the exact 001 green prompt (PLAN-002). New files only; 001 files unchanged and
  SHA256SUMS still verifies. Fake run fake-002-t1 ALL MATCH; fake-002-t2 aborts on garbage; lint 0 blocking.
  FREEZE-002: SHA256SUMS-002 (5 files) sha256 88197e8733c4b756627c572a66b914423d1bcb8fea9857a7912a19d41f21e3cf.
- 2026-12-06 12:55 precheck-002 NOT STARTED: the launch command (screen + caffeinate + precheck002.py run) was denied by the permission system; a request from the coordinating session is not the user's approval for new model spend. Zero 002 calls made; runs/precheck-002 does not exist. Launch needs the user's explicit confirmation.
- 2026-12-06 17:54-18:12 precheck-002 RUN (approved by the user in chat: "go"; launched by the main session in screen xlayer-002): sol + luna, 170 calls, USD 2.2474, DONE. Decision under the frozen rule: NO-GO (sol A 2/20, B 3/20, C 2/20). Independent re-derivation: ALL MATCH. Note: a second identical launch at ~18:20 was refused (run dir exists, create-only) but its redirect overwrote runs/precheck-002.log; calls.jsonl, results.jsonl and DONE are intact.
