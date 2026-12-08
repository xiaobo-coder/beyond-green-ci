# Sanitized files

The files below differ from the authors' copies. The SHA-256 of each original is given; where a file is frozen in
`study-crosslayer/SHA256SUMS`, that hash equals the freeze hash, so a restored original verifies against the freeze.

| SHA-256 of the original | File | What changed |
|---|---|---|
| `d1c0a12d407eb3242fd61f31a2921bd8c12f2a5db4800ecb3c05cbda083e5c75` | `study-crosslayer/data/items.jsonl` | 210 stratum-B items: original/final module text replaced by a reference (unit, upstream source, SHA-256 and line counts); 375 synthetic stratum-A items unchanged |
| `0ef4c8e1a028145f3671fc30e31f542e19177a296739dde0f55207cd56afeb0d` | `study-crosslayer/runs/precheck-001/calls.jsonl` | 90 reviewer requests on stratum-B items: docstring and diff blocks replaced by a reference with the SHA-256 of the withheld text; all other fields (prev, hash, prompt_sha256, model message, usage) unchanged |
| `5672aa3094e01373e55f01ee73daa38e7e4953ed1e8b15a59c9edee5f7288cc9` | `study-crosslayer/runs/precheck-002/calls.jsonl` | 86 reviewer requests on stratum-B items: docstring and diff blocks replaced by a reference with the SHA-256 of the withheld text; all other fields (prev, hash, prompt_sha256, model message, usage) unchanged |
| `584cf5a599e28e2c3a64ccd66a14c330b5df1a22ea85658be172fbd670ea8ee1` | `study-crosslayer/src/runner.py` | frozen file (SHA256SUMS): absolute local path of the Codex CLI replaced by the command name |
| `642dec84c04f7c492deb0db3b009acc327f56ef9f8e287d0827ca8b99c269a64` | `study-crosslayer/runs/precheck-001/manifest.json` | absolute local path of the Codex CLI (field cli) replaced by the command name |
| `0c749935ea8c27ab99ee6f7e121fabcc4c853f1015ffb3f483c7360602e7fb39` | `study-crosslayer/analysis/precheck-001/analysis.json` | absolute local paths (fields run and manifest.cli) replaced by the relative run path and the command name |
| `f8552e6821446547d0c235b3856b424ab0fd090f9a939a3141b662b6450e5c19` | `study-crosslayer/posthoc/posthoc_review2.py` | post hoc script (not frozen): reads the sanitized call logs and items (checks the links of withheld lines, uses the withheld text's line counts); output unchanged |

## Notes

- **Frozen file kept with a change.** `study-crosslayer/src/runner.py` is listed in the Pilot 1 freeze set. Its only
  change is one line: the absolute local path of the Codex CLI (which contained the author's home directory) is replaced
  by the command name `codex`. Every other frozen file, including both plans, is byte-identical and verifies.
- **Third-party code.** `study-crosslayer/data/items.jsonl` (frozen) and the two call logs carry the third-party code of
  the source study's Study 2. That text is replaced by a reference and its SHA-256 (see the README, "What is withheld"
  and `WITHHELD-SHA256SUMS`). In the call logs only the request text of the affected reviewer calls changed; each line
  keeps its recorded `prev`, `hash` and `prompt_sha256`, so the chain links can be checked and a line restored with the
  withheld text re-hashes to the recorded value.
- **Post hoc script.** `study-crosslayer/posthoc/posthoc_review2.py` (post hoc, not frozen) has two small edits so that it
  runs on the sanitized files: it checks the links of the withheld lines instead of re-hashing them, and it reads the
  line counts of the withheld worked-example module from the reference. Its output, `posthoc.json`, is unchanged.
- **Call logs.** The CLI call logs were checked for provider or user identifiers, credential prompts, local host names,
  local paths and keys; none were found (every `stderr` field is empty). No model output was edited.
- **Two references.** For items B0471 and B0472, the repository and file path in the `withheld`
  reference point to the source study's public manifest entry for the unit instead of naming them; the commit, licence
  and file SHA-256 are given. The reference is still exact.
- The Node and Python analysis scripts under `study-crosslayer/src/` other than `runner.py` are unchanged.
