# evals

The evaluation base: a runner that executes eval specs and writes content-addressed receipts, a verdict schema with a contract checker, the loop rule, and the paired acceptance gate used to decide whether a candidate change beats its parent.

| Path | What it is |
|---|---|
| `runner/runner.py` | Discovers specs under `harnesses/<slug>/specs/<line>/`, runs them, writes receipts, compares receipts, pins baselines. Exit codes: 0 pass, 1 a gate missed its target, 2 error or refusal. |
| `runner/receipt.py` | Canonical JSON, sha256 content addressing, write-once receipt files and an append-only `index.jsonl`. Every `run` executes and writes a receipt; an earlier receipt is never looked up to skip a run. |
| `runner/github_read.py` | Read-only GitHub client used by dispatch specs (token from the environment, retry, search cap). |
| `schema/verdict.schema.json` | JSON Schema (draft 2020-12) for review verdicts: a partial verdict must state its coverage and can never pass. |
| `contract/check_contract.py` | Checks every harness against `registry.example.yaml`, validates its sample verdicts against the schema, and rejects a verdict whose `overall` is `pass` while the loop rule is not met. |
| `contract/loop_rule.py` | The loop rule for one verdict (stdlib only): complete, incomplete or undetermined, with the blocking criteria of the must-fix and no-regression sets. Exit codes: 0 complete, 1 incomplete, 2 undetermined or unreadable. |
| `acceptance/paired_accept.py` | The paired acceptance gate (repairs vs regressions against a noise floor, MAE bootstrap interval, A/A band). |
| `acceptance/calibrate.py` | Simulates the gate's false-accept and false-reject rates for a given configuration. |
| `harnesses/` | Three small synthetic harnesses that exercise the runner and the contract. |

Specs that need things the runner cannot see record `not_evaluated` instead of a result: `EVAL_PRODUCTION_ROOT` (a checkout of the code under test), `--allow-network` / `--allow-model`, or a spec precondition such as `EVAL_GITHUB_OWNER`.

```
python3 evals/runner/runner.py list
python3 evals/runner/runner.py run C1_draft_gate --out /tmp/receipts
python3 evals/contract/check_contract.py
python3 evals/contract/loop_rule.py evals/harnesses/draft-eval/samples/queue-migration.verdict.json
```

## Tests

From the repository root, with `requirements-dev.txt` installed:

```
pytest evals/tests
```
