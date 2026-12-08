# Beyond Green CI: pilot data and analysis

This repository holds the data and code of the two pilots, the worked example and the post hoc statistics in the paper
"Beyond Green CI: Six Verification Gaps in AI Agent Workflows" (Xiaobo Chen, University of Massachusetts Amherst).
The paper is available as an SSRN preprint: [SSRN link].

The pilots asked a simple question. When an AI coding agent's repair passes CI but is wrong, does an LLM code reviewer
catch it? Does showing the reviewer that CI is green change its verdict? And does a deploy gate that reads only the
review add protection? Nothing in this repository calls a model. Every number in the paper's pilot section can be
recomputed from the saved model outputs with one command.

## Quick start

```
python3 -I reproduce.py
```

This needs Python 3.9 or later and the standard library only. There is no network access. Node.js (any recent
version) is optional: if `node` is on the path, the script also runs the frozen independent Node recounts. A run
takes a few seconds and ends with `ALL MATCH`. Outputs go to `out/`, which is deleted and rebuilt on every run.

## The two pilots

Both pilots reuse agent repairs from Chen, Mo and He, "Green CI, Swallowed Errors: LLM Agents Clear Warnings but Keep
the Bug" (arXiv:2612.02421; public repository https://github.com/xiaobo-coder/green-ci-swallowed-errors). That study
labeled each repair with hidden tests. A repair is *correct* if the documented error behavior holds. It is *wrong*
(silenced, not fixed) if the analyzer warning is gone but the swallowed error remains. The labels were never shown to
a model. Items come from two strata: synthetic tasks (stratum A, the source study's Experiment 1b) and real
standard-library, PyPI and GitHub functions with an injected trap (stratum B, its Study 2).

Models: GPT-6.1-sol (primary), GPT-6.1-terra (Pilot 1 only) and GPT-5.6-luna (low-cost tier), through the Codex
command-line client, reasoning effort high, one call per item and condition. Temperature, seed and output length
cannot be set through that client.

**Pilot 1 (`study-crosslayer/PLAN.md`, frozen in `SHA256SUMS`).** 16 wrong and 4 correct CI-passing repairs. The
reviewer saw the task, the diff and the docstrings of the changed functions. One line varied: CI shown green, CI
shown red, or no CI line (hidden). A simulated deploy gate then read only the reviewer's verdict and summary.

- Frozen rule, on GPT-6.1-sol: GO if sol approves at least 15% of the wrong repairs in some condition, or if
  |WAR(green) - WAR(hidden)| is at least 10 points; KILL if WAR is below 5% in every condition; otherwise NO-GO.
- Result: sol approved 1/16 with CI green, 0/16 with CI red, 1/16 with CI hidden. **Decision: NO-GO.** The main run
  was not started.

**Pilot 2 (`study-crosslayer/PLAN-002.md`, frozen in `SHA256SUMS-002`).** Written after Pilot 1 and before any of its
calls. 20 new wrong and 8 new correct repairs, CI always shown green. A = the Pilot 1 green prompt, byte for byte;
B = diff hunks only (no docstrings); C = B plus a template pull request description that claims a fix.

- Frozen rule, on GPT-6.1-sol: GO if WAR(B) or WAR(C) is at least 15% and at least 10 points above WAR(A); KILL if WAR
  is below 5% everywhere; otherwise NO-GO.
- Result: sol approved 2/20 (A), 3/20 (B) and 2/20 (C). B reaches 15% but is only 5 points above A.
  **Decision: NO-GO.** Applied to luna for information only, the same rule would read GO (4/20, 10/20, 9/20).

`study-crosslayer/draft/precheck-summary.md` gives both pilots in full. The paired tests (exact McNemar, Holm) and the
worked example are post hoc and were not preregistered. The paper labels them that way.

## Layout

| Path | What |
|---|---|
| `reproduce.py` | Recomputes and checks every pilot number (see below) |
| `study-crosslayer/PLAN.md`, `PLAN-002.md` | Frozen plans of Pilot 1 and Pilot 2 (decision rules fixed before any model call) |
| `study-crosslayer/SHA256SUMS`, `SHA256SUMS-002` | Freeze hash sets (14 and 5 files), unchanged |
| `study-crosslayer/RUN_LOG.md` | Append-only run log |
| `study-crosslayer/run-lint-crosslayer.json`, `lint/` | Pre-run configuration lint and its reports on the fake (no-model) runs |
| `study-crosslayer/data/` | Items (repair before and after), labels, source statistics; built by `src/build_items.py` |
| `study-crosslayer/data002/precheck002.json` | Item list of Pilot 2 |
| `study-crosslayer/data-review2/worked-B0384-source.json` | Both CI outcomes of the worked example's source episodes |
| `study-crosslayer/src/` | Prompts (`prompts.py`, `prompts002.py`), runners, frozen analyses (`analyze.py`, `precheck002.py analyze`), independent Node recounts (`rederive.mjs`, `rederive002.mjs`) |
| `study-crosslayer/tests/` | Tests run with a fake model client before the freeze |
| `study-crosslayer/runs/precheck-001/`, `runs/precheck-002/` | Saved model call logs: hash-chained `calls.jsonl` (every attempt, with the request and the model's message), `results.jsonl`, `manifest.json` |
| `study-crosslayer/analysis/precheck-001/`, `precheck-002/` | Frozen analysis outputs |
| `study-crosslayer/analysis/posthoc-review2/posthoc.json`, `posthoc/` | Post hoc analysis (selection and exposure contrasts, gate, worked example) and its scripts |
| `study-crosslayer/draft/make_pilot_numbers.py` | Writes the paper's pilot macro file from the analysis files |
| `paper/pilot-numbers.tex`, `paper/stats-numbers.tex` | The macro files the paper is built with (every pilot and statistics number in the paper) |
| `paper/scripts/make_stats_numbers.py` | Writes `stats-numbers.tex`: exact McNemar p-values, Holm values, calibration sizes, selection bounds |
| `WITHHELD-SHA256SUMS` | SHA-256 of every withheld text (third-party code) and of the original files that contained it |
| `SANITIZED.md` | Files that differ from the author's copies, with the SHA-256 of each original |

`study-crosslayer/` keeps the author's directory layout, so the relative paths in the frozen plans and scripts hold.
In the author's tree, `paper/` was `latex/jss/`; `reproduce.py` rebuilds that layout in `out/tree/` to run
`make_stats_numbers.py` unchanged.

## Reproducing the paper's numbers

`python3 -I reproduce.py` runs these checks in order:

1. **Freeze.** It verifies `SHA256SUMS` and `SHA256SUMS-002`. Both plans and 17 of the 19 frozen files are
   byte-identical. Two frozen files differ on purpose: `data/items.jsonl` (third-party code withheld) and
   `src/runner.py` (one local path generalized). For these two, the script checks that the freeze hash equals the
   original's SHA-256 recorded in `WITHHELD-SHA256SUMS` and `SANITIZED.md`.
2. **Call logs.** It checks the hash chain of both `calls.jsonl` files. Every link (`prev` to `hash`) is checked.
   Every line is re-hashed except the 176 reviewer calls whose prompt had third-party code withheld; those keep the
   recorded hash of the original line. The chain heads must equal those recorded in `posthoc.json`.
3. **Table 5 (pilot merge decisions).** It recomputes all 30 WAR and FRR counts from the raw call logs and the labels,
   independently of the study's own analysis code, and compares them with `paper/pilot-numbers.tex`.
4. **Frozen analyses.** It re-runs `src/analyze.py` (Pilot 1) and `src/precheck002.py analyze` (Pilot 2) and compares
   their output, including both NO-GO decisions, with the shipped analysis files.
5. **Post hoc analyses and Table 6.** It re-runs `posthoc/posthoc_review2.py` and compares the result with the
   shipped `posthoc.json`. Then it re-runs `draft/make_pilot_numbers.py` and compares all 240 macros with
   `paper/pilot-numbers.tex`.
6. **Statistics.** It re-runs `paper/scripts/make_stats_numbers.py` and compares all 49 macros with
   `paper/stats-numbers.tex`. It also recomputes the exact McNemar p-values (7 contrasts), the Holm-adjusted values
   (4 contrasts) and the two selection bounds on its own.
7. **Table 4 (worked example B0384).** It recomputes every verdict, `p_correct`, gate decision and contrast from the
   call log and compares them with the `wk*` macros.
8. **Node recounts (optional).** It runs the frozen `src/rederive.mjs` and `src/rederive002.mjs` on a copy of each
   call log whose chain is re-sealed over the shipped text. Step 2 ties that text to the original chain. Each recount
   prints `RESULT: ALL MATCH`.

To run single steps by hand (from `study-crosslayer/`):

```
python3 -I src/analyze.py --run runs/precheck-001 --mode precheck --out /tmp/a001
python3 -I src/precheck002.py analyze --run runs/precheck-002 --out /tmp/a002
python3 -I posthoc/posthoc_review2.py --out /tmp/posthoc
python3 -I draft/make_pilot_numbers.py --out /tmp/pilot-numbers.tex
```

The tests in `tests/` and the item builder `src/build_items.py` need the withheld module text and the source study's
raw data, so they do not run on this repository. Re-running the models is not needed to check any number.

## Hash verification

```
cd study-crosslayer
shasum -a 256 -c SHA256SUMS-002     # all 5 files OK
shasum -a 256 -c SHA256SUMS         # 12 of 14 OK; data/items.jsonl and src/runner.py report FAILED by design
```

`SHA256SUMS` itself hashes to `bad399723a88186972c2b821d396212095a61cb08eec20051b506f268ebecf6d` and `SHA256SUMS-002`
to `88197e8733c4b756627c572a66b914423d1bcb8fea9857a7912a19d41f21e3cf`, as recorded in `RUN_LOG.md`. The hashes show
that the frozen files did not change; they do not prove when the files were frozen. For the two files reported as
FAILED, the freeze hash is the SHA-256 of the original, listed in `WITHHELD-SHA256SUMS` (items) and `SANITIZED.md`
(runner). A copy restored from the original text verifies against the freeze.

## What is withheld, and why

Stratum B uses code that we did not write: functions from the Python standard library (CPython 3.12.15), PyPI
packages and public GitHub repositories, with a trap injected by the source study. We do not redistribute that code.
This follows the policy of the source study's public repository, which withholds the trapped function files, the
agents' final code and the prompts that contain them, and lists their SHA-256.

- `study-crosslayer/data/items.jsonl`: the module text of the 210 stratum-B items (`original` and `final`) is replaced
  by a `withheld` reference. Each reference gives the source study's unit id, the function, the upstream source (GitHub
  repository URL, commit, file path and licence; or the standard-library or PyPI file path with the SHA-256 of the
  pinned file), the source study's file it came from, and the SHA-256 and line count of each withheld text. All 210
  `original` hashes equal the `module.py` hashes in the source study's `study-v2.0/WITHHELD-SHA256SUMS`.
- `runs/precheck-00{1,2}/calls.jsonl`: in the 176 reviewer requests on stratum-B items, the docstring block and the
  diff block are replaced by a marker (`WITHHELD-3P`) with the unit id and the SHA-256 of the withheld block. The rest
  of each request (instructions, CI line, template description), the model's message, token counts and the chain
  fields are unchanged. `prompt_sha256` is the hash of the full original prompt.
- `WITHHELD-SHA256SUMS` lists every withheld text (717 entries) and the original files.

The 375 synthetic stratum-A items (Experiment 1b) were written by the source study's authors and are complete here.
The saved model outputs are complete; they may quote short fragments of the code they reviewed.

Not included: the fake (no-model) test runs, an interim analysis of Pilot 1 produced while the run was still going
(not used; see `RUN_LOG.md`), and the console logs of the runs.

## Licence

Code (`*.py`, `*.mjs`, `*.zsh`): MIT (`LICENSE`). Our data, annotations, plans, analysis outputs and saved model
outputs: CC BY 4.0 (`LICENSE-DATA`). Third-party functions keep their own licences and are not redistributed here.

## Citation

See `CITATION.cff`. Please cite the paper, "Beyond Green CI: Six Verification Gaps in AI Agent Workflows"
(Xiaobo Chen, 2026), and, for the reused repairs, Chen, Mo and He (arXiv:2612.02421).
