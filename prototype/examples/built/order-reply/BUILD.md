# Build report: order-reply

Built by `python -m satec build` from `prototype/examples/docs/order-reply.md` (sha256 `6682b5c058654d4b`). Rebuild instead of editing these files.

## What was written

- `project.json`
- `order_reply_built_tools.py`
- `order_tools.py`
- `seed/reply.md`
- `seed/checks.py`
- `seed/orders.csv`
- `seed/policy.md`
- `seed/question.txt`
- `regression/known-good/reply.md`
- `regression/tool-tests/test_order_tools.py`
- `regression/replay/starting-artifact-refused.json`
- `regression/replay/known-good-accepted.json`
- `regression/replay/replier-calls-lookup_order.json`
- `regression/replay/revise-then-known-good.json`
- `regression/replay/empty-reply-refused.json`
- `regression/replay/failed-call.json`
- `regression/replay/review-not-json.json`
- `regression/cases.json`
- `assumptions.json`
- `BUILD.md`

## Assumptions

Values the doc leaves open. Each one is a question for the doc's owner; answering it in the doc removes it from this list.

- `flow.check_question` = `"before any model call"`: the input check runs right after the restore; when its result's ok is false the run stops with that result as the reason, before any model call, and nothing is delivered
- `restore (input files)` = `"supplied by the owner each run"`: an input file is put in the working directory before a run; restore writes the doc's copy only when there is none, and no agent or tool may change it during the run
- `input.criteria.C3.test` = `"check_protected"`: the criterion names no instrument; a process criterion is read by check_protected. Write `(process; evaluator)` if the evaluator alone judges it
- `input.criteria (approval)` = `"coordinating Claude session, standing in for the owner at WA's instruction"`: the doc records who approved its criteria and the checks that enforce them before the build
- `agents[].tools` = `"agent tool calls"`: an agent with `Tools:` may call those observe tools before it answers, at most 2 times a step; each call is a model call of its own and counts toward the cap; the doc's `Args:` values apply only to the flow's own call of a tool
- `tools.apply_patch` = `"refuse an empty reply; take the inside of a reply wrapped in one code fence"`: the builder's rule for a text artifact; the doc does not say what to refuse
- `prompts.reviewer.judge` = `"reply contract appended"`: the flow needs the verdict as JSON with a route; the builder appends that paragraph to the doc's evaluator prompt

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
| the doc's tests of its own tools | pass | 5 ran, all passed |

## Replay set, offline

| Case | Result | What it shows |
|---|---|---|
| `starting-artifact-refused` | pass | the instruments tell the starting artifacts from finished ones: sent back unchanged every round, they are never accepted |
| `known-good-accepted` | pass | the doc's known-good files pass every instrument and are accepted in one round |
| `replier-calls-lookup_order` | pass | replier calls lookup_order before it answers; the result reaches its next prompt and the work is accepted as before |
| `revise-then-known-good` | pass | a first attempt is sent back and the feedback reaches the second |
| `empty-reply-refused` | pass | an empty reply changes nothing and is not accepted |
| `failed-call` | pass | a model call that fails stores nothing; the next round still runs |
| `review-not-json` | pass | a review that is not JSON counts as failed; nothing passes on it |
| `protected-checks.py-changed` | pass | a change to checks.py after the restore is seen by check_protected |
| `protected-orders.csv-changed` | pass | a change to orders.csv after the restore is seen by check_protected |
| `protected-policy.md-changed` | pass | a change to policy.md after the restore is seen by check_protected |
| `protected-question.txt-changed` | pass | a change to question.txt after the restore is seen by check_protected |

## Run it

From `prototype/`, with this directory as `DIR`:

```bash
python -m satec exec DIR/project.json --plan
python -m satec regress DIR
python -m satec exec DIR/project.json --repo DIR --replay DIR/regression/replay/known-good-accepted.json --var workdir=/tmp/order-reply-run
python -m satec exec DIR/project.json --repo DIR --live --var workdir=/tmp/order-reply-live
```

A live run calls `claude-haiku-5-5` through the `claude` command line, at most 20 times; the run leaves `reply.md`, `tool-log.jsonl` and `outcome.json` in the working directory.
