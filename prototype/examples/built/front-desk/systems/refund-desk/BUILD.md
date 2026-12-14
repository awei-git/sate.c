# Build report: refund-desk

Built by `python -m satec build` from the package `prototype/examples/packages/front-desk/systems/refund-desk` (index sha256 `5e2cde97b916d0a0`). Rebuild instead of editing these files.

## What was written

- `project.json`
- `refund_desk_built_tools.py`
- `refund_tools.py`
- `seed/decision.json`
- `seed/reply.txt`
- `seed/checks.py`
- `seed/orders.json`
- `seed/policy.md`
- `seed/ticket.json`
- `regression/known-good/decision.json`
- `regression/known-good/reply.txt`
- `regression/tool-tests/test_refund_tools.py`
- `regression/replay/starting-artifact-refused.json`
- `regression/replay/known-good-accepted.json`
- `regression/replay/revise-then-known-good.json`
- `regression/replay/empty-reply-refused.json`
- `regression/replay/failed-call.json`
- `regression/replay/review-not-json.json`
- `regression/cases.json`
- `assumptions.json`
- `BUILD.md`

## Assumptions

Values the package leaves open. Each one is a question for the package's owner; answering it in the package removes it from this list.

- `flow.send_reply` = `"after acceptance"`: an act tool runs once, after the evaluator or the mechanical verdict accepts the work; a run that ends in revise never calls it
- `replay.approve_large_refund-refused` = `"not built"`: whether a conditional judgment point is asked depends on the run, so the replay set has no refusal case for it; the build's tests of the condition are the package's own
- `restore (input files)` = `"supplied by the owner each run"`: an input file is put in the working directory before a run; restore writes the package's copy only when there is none, and no agent or tool may change it during the run
- `input.criteria.C5.test` = `"check_protected"`: the criterion names no instrument; a process criterion is read by check_protected. Write `(process; evaluator)` if the evaluator alone judges it
- `input.criteria (approval)` = `"coordinating Claude session, standing in for the owner at WA's instruction"`: the package records who approved its criteria and the checks that enforce them before the build
- `flow.work` = `"in turn: judge, then replier"`: replier reads the artifact of judge; each worker's reply is applied before the next worker runs, so it sees this round's file, not the last round's
- `hurm.memory.sources[delivered-runs.keep].locator.default` = `30`: the package sets no number of delivered runs kept for a later correction (memory.keep_delivered)
- `tools.apply_patch (json)` = `"refuse an empty reply or one that is not JSON; take the inside of a reply wrapped in one code fence"`: the builder's rule for a json artifact; the package does not say what to refuse
- `tools.apply_patch (text)` = `"refuse an empty reply; take the inside of a reply wrapped in one code fence"`: the builder's rule for a text artifact; the package does not say what to refuse
- `prompts.reviewer.judge` = `"reply contract appended"`: the flow needs the verdict as JSON with a route; the builder appends that paragraph to the doc's evaluator prompt

## Needs a human

Nothing.

## Not read

- notes.md (input.notes: kept for a human reader; the builder does not read it)

## Checks

| Check | Result | Detail |
|---|---|---|
| template: same keys, same order, right types | pass |  |
| engine check: prompts, inputs, read rights, whitelist, flow | pass |  |
| tools: every whitelisted entrypoint and read-back imports | pass |  |
| the package's tests of its own tools | pass | 5 ran, all passed |

## Replay set, offline

| Case | Result | What it shows |
|---|---|---|
| `starting-artifact-refused` | pass | the instruments tell the starting artifacts from finished ones: sent back unchanged every round, they are never accepted; no act tool runs |
| `known-good-accepted` | pass | the package's known-good files pass every instrument and are accepted in one round; the act tools run once, after acceptance |
| `revise-then-known-good` | pass | a first attempt is sent back and the feedback reaches the second |
| `empty-reply-refused` | pass | an empty reply changes nothing and is not accepted |
| `failed-call` | pass | a model call that fails stores nothing; the next round still runs |
| `review-not-json` | pass | a review that is not JSON counts as failed; nothing passes on it |
| `protected-checks.py-changed` | pass | a change to checks.py after the restore is seen by check_protected |
| `protected-orders.json-changed` | pass | a change to orders.json after the restore is seen by check_protected |
| `protected-policy.md-changed` | pass | a change to policy.md after the restore is seen by check_protected |
| `protected-ticket.json-changed` | pass | a change to ticket.json after the restore is seen by check_protected |

## Run it

From `prototype/`, with this directory as `DIR`:

```bash
python -m satec exec DIR/project.json --plan
python -m satec regress DIR
python -m satec exec DIR/project.json --repo DIR --replay DIR/regression/replay/known-good-accepted.json --var workdir=/tmp/refund-desk-run
python -m satec exec DIR/project.json --repo DIR --live --var workdir=/tmp/refund-desk-live
```

A live run calls `claude-sonnet-5-5` (medium effort) for judge, `claude-haiku-5-5` (low effort) for replier, `claude-haiku-5-5` (low effort) for reviewer through the `claude` command line, at most 10 times; the run leaves `decision.json`, `reply.txt`, `tool-log.jsonl` and `outcome.json` in the working directory.
