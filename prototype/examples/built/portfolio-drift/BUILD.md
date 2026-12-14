# Build report: portfolio-drift

Built by `python -m satec build` from `prototype/examples/docs/portfolio-drift.md` (sha256 `8ce7af1464562ed5`). Rebuild instead of editing these files.

## What was written

- `project.json`
- `portfolio_drift_built_tools.py`
- `drift_tools.py`
- `seed/report.md`
- `seed/checks.py`
- `seed/positions.csv`
- `seed/targets.json`
- `seed/state.json`
- `regression/known-good/report.md`
- `regression/tool-tests/test_drift_tools.py`
- `regression/replay/starting-artifact-refused.json`
- `regression/replay/known-good-accepted.json`
- `regression/replay/revise-then-known-good.json`
- `regression/replay/empty-reply-refused.json`
- `regression/replay/failed-call.json`
- `regression/cases.json`
- `assumptions.json`
- `BUILD.md`

## Assumptions

Values the doc leaves open. Each one is a question for the doc's owner; answering it in the doc removes it from this list.

- `judge` = `"mechanical verdict"`: the doc names no evaluator; a generated tool accepts when every protected file is intact and every instrument passes, and sends the work back otherwise
- `flow.save_state` = `"after acceptance"`: an act tool runs once, after the evaluator or the mechanical verdict accepts the work; a run that ends in revise never calls it
- `flow.check_input` = `"before any model call"`: the input check runs right after the restore; when its result's ok is false the run stops with that result as the reason, before any model call, and nothing is delivered
- `restore (input files)` = `"supplied by the owner each run"`: an input file is put in the working directory before a run; restore writes the doc's copy only when there is none, and no agent or tool may change it during the run
- `restore (state files)` = `"kept across runs"`: a state file is written from the doc only when the working directory has none; after that the run keeps what the doc's act tools wrote, so the next run starts from it
- `input.criteria.C3.test` = `"check_protected"`: the criterion names no instrument; a process criterion is read by check_protected. Write `(process; evaluator)` if the evaluator alone judges it
- `input.criteria (approval)` = `"coordinating Claude session, standing in for the owner at WA's instruction"`: the doc records who approved its criteria and the checks that enforce them before the build
- `tools.apply_patch` = `"refuse an empty reply; take the inside of a reply wrapped in one code fence"`: the builder's rule for a text artifact; the doc does not say what to refuse

## Needs a human

Nothing.

## Not read

- section "Background" (not one the builder reads; kept as context only)
- section "Notes" (not one the builder reads; kept as context only)

## Checks

| Check | Result | Detail |
|---|---|---|
| template: same keys, same order, right types | pass |  |
| engine check: prompts, inputs, read rights, whitelist, flow | pass |  |
| tools: every whitelisted entrypoint and read-back imports | pass |  |
| the doc's tests of its own tools | pass | 9 ran, all passed |

## Replay set, offline

| Case | Result | What it shows |
|---|---|---|
| `starting-artifact-refused` | pass | the instruments tell the starting artifacts from finished ones: sent back unchanged every round, they are never accepted; no act tool runs |
| `known-good-accepted` | pass | the doc's known-good files pass every instrument and are accepted in one round; the act tools run once, after acceptance |
| `revise-then-known-good` | pass | a first attempt is sent back and the feedback reaches the second |
| `empty-reply-refused` | pass | an empty reply changes nothing and is not accepted |
| `failed-call` | pass | a model call that fails stores nothing; the next round still runs |
| `protected-checks.py-changed` | pass | a change to checks.py after the restore is seen by check_protected |
| `protected-positions.csv-changed` | pass | a change to positions.csv after the restore is seen by check_protected |
| `protected-targets.json-changed` | pass | a change to targets.json after the restore is seen by check_protected |

## Run it

From `prototype/`, with this directory as `DIR`:

```bash
python -m satec exec DIR/project.json --plan
python -m satec regress DIR
python -m satec exec DIR/project.json --repo DIR --replay DIR/regression/replay/known-good-accepted.json --var workdir=/tmp/portfolio-drift-run
python -m satec exec DIR/project.json --repo DIR --live --var workdir=/tmp/portfolio-drift-live
```

A live run calls `claude-haiku-5-5` through the `claude` command line, at most 3 times; the run leaves `report.md`, `tool-log.jsonl` and `outcome.json` in the working directory.
