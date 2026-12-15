# Build report: front-desk

Built by `python -m satec build` from the package `prototype/examples/packages/front-desk` (index sha256 `91e14c9728c73fca`). Rebuild instead of editing these files.

## What was written

- `project.json`
- `front_desk_built_tools.py`
- `front_tools.py`
- `seed/answer.md`
- `seed/reply.txt`
- `seed/reply.md`
- `seed/ticket.json`
- `seed/question.txt`
- `seed/call.md`
- `seed/checks.py`
- `seed/message.txt`
- `seed/orders.csv`
- `seed/policy.md`
- `regression/known-good/answer.md`
- `regression/tool-tests/test_front_tools.py`
- `regression/replay/starting-artifact-refused.json`
- `regression/replay/known-good-accepted.json`
- `regression/replay/front-calls-refunds.json`
- `regression/replay/front-calls-refunds-not-accepted.json`
- `regression/replay/front-calls-orders.json`
- `regression/replay/front-calls-orders-not-accepted.json`
- `regression/replay/revise-then-known-good.json`
- `regression/replay/empty-reply-refused.json`
- `regression/replay/failed-call.json`
- `regression/replay/review-not-json.json`
- `regression/cases.json`
- `assumptions.json`
- `BUILD.md`

## Assumptions

Values the package leaves open. Each one is a question for the package's owner; answering it in the package removes it from this list.

- `memory.reply.txt` = `"written by refunds"`: when a call of refunds is accepted, the engine writes the reply.txt refund-desk returned into it, as returned; a call not accepted leaves it empty. No worker writes it
- `memory.reply.md` = `"written by orders"`: when a call of orders is accepted, the engine writes the reply.md order-reply returned into it, as returned; a call not accepted leaves it empty. No worker writes it
- `memory.ticket.json` = `"derived by ticket_from_message"`: before each call of refund-desk, the engine runs ticket_from_message on this system's files and writes the ticket.json it returns, which the call passes; when its ok is false or it returns no ticket.json, the system is not called. No agent writes it
- `memory.question.txt` = `"derived by question_from_message"`: before each call of order-reply, the engine runs question_from_message on this system's files and writes the question.txt it returns, which the call passes; when its ok is false or it returns no question.txt, the system is not called. No agent writes it
- `memory.call.md` = `"recorded by call_facts"`: after every call of a system, made or not, the engine runs call_facts on this system's files and its tool log and writes the call.md it returns (empty when its ok is false). No agent writes it; before any call it holds its seed
- `tooluse.refunds` = `["ticket.json"]`: refund-desk reads ticket.json, which this system holds too: the call passes this system's copy as it is, and the agent gives only the rest
- `tooluse.orders` = `["orders.csv", "policy.md", "question.txt"]`: order-reply reads orders.csv, policy.md, question.txt, which this system holds too: the call passes this system's copy as it is, and the agent gives only the rest
- `restore (input files)` = `"supplied by the owner each run"`: an input file is put in the working directory before a run; restore writes the package's copy only when there is none, and no agent or tool may change it during the run
- `input.criteria.C3.test` = `"check_protected"`: the criterion names no instrument; a process criterion is read by check_protected. Write `(process; evaluator)` if the evaluator alone judges it
- `agents[].tools` = `"agent tool calls"`: an agent with `tools` may call those observe tools before it answers, at most 1 times a step; each call is a model call of its own and counts toward the cap, and so is a call refused before it reaches a tool, which may be sent again once a step; the package's `args` apply only to the flow's own call of a tool
- `hurm.memory.sources[delivered-runs.keep].locator.default` = `30`: the package sets no number of delivered runs kept for a later correction (memory.keep_delivered)
- `tools.apply_patch` = `"refuse an empty reply; take the inside of a reply wrapped in one code fence"`: the builder's rule for a text artifact; the package does not say what to refuse
- `prompts.reviewer.judge` = `"reply contract appended"`: the flow needs the verdict as JSON with a route; the builder appends that paragraph to the doc's evaluator prompt

## Needs a human

Nothing.

## Not read

- notes.md (input.notes: kept for a human reader; the builder does not read it)

## Systems it calls

Each is built from its own package and checked on its own first; its report is its BUILD.md. It runs within the smaller of its own Budget lines and what this system grants it; its model calls count against this system's own line, and the grant is the most one call may take out of it.

- `refunds` calls [`refund-desk`](systems/refund-desk/BUILD.md): built clean; granted model calls in one run at most 9 calls
- `orders` calls [`order-reply`](systems/order-reply/BUILD.md): built clean; granted model calls in one run at most 15 calls

## Checks

| Check | Result | Detail |
|---|---|---|
| template: same keys, same order, right types | pass |  |
| engine check: prompts, inputs, read rights, whitelist, flow | pass |  |
| tools: every whitelisted entrypoint and read-back imports | pass |  |
| the package's tests of its own tools | pass | 8 ran, all passed |
| each file built by code runs on the seed with no model: an input its called system takes, or facts that read as its seed | pass | built and checked: ticket.json (refund-desk), question.txt (order-reply), call.md (facts, as seeded) |

## Replay set, offline

| Case | Result | What it shows |
|---|---|---|
| `starting-artifact-refused` | pass | the instruments tell the starting artifacts from finished ones: sent back unchanged every round, they are never accepted |
| `known-good-accepted` | pass | the package's known-good files pass every instrument and are accepted in one round |
| `front-calls-refunds` | pass | front calls the system refund-desk, replayed from its own recorded replies (no model call); its run is accepted, and that reaches the next prompt (the caller's own checks are not asked of the known-good answer here: what it should say after this call is not known) |
| `front-calls-refunds-not-accepted` | pass | front calls the system refund-desk, replayed from its own recorded replies (no model call); its run is not accepted, and its Output comes back partial, and that reaches the next prompt (the caller's own checks are not asked of the known-good answer here: what it should say after this call is not known) |
| `front-calls-orders` | pass | front calls the system order-reply, replayed from its own recorded replies (no model call); its run is accepted, and that reaches the next prompt (the caller's own checks are not asked of the known-good answer here: what it should say after this call is not known) |
| `front-calls-orders-not-accepted` | pass | front calls the system order-reply, replayed from its own recorded replies (no model call); its run is not accepted, and its Output comes back partial, and that reaches the next prompt (the caller's own checks are not asked of the known-good answer here: what it should say after this call is not known) |
| `revise-then-known-good` | pass | a first attempt is sent back and the feedback reaches the second |
| `empty-reply-refused` | pass | an empty reply changes nothing and is not accepted |
| `failed-call` | pass | a model call that fails stores nothing; the next round still runs |
| `review-not-json` | pass | a review that is not JSON counts as failed; nothing passes on it |
| `protected-checks.py-changed` | pass | a change to checks.py after the restore is seen by check_protected |
| `protected-message.txt-changed` | pass | a change to message.txt after the restore is seen by check_protected |
| `protected-orders.csv-changed` | pass | a change to orders.csv after the restore is seen by check_protected |
| `protected-policy.md-changed` | pass | a change to policy.md after the restore is seen by check_protected |

## Run it

From `prototype/`, with this directory as `DIR`:

```bash
python -m satec exec DIR/project.json --plan
python -m satec regress DIR
python -m satec exec DIR/project.json --repo DIR --replay DIR/regression/replay/known-good-accepted.json --var workdir=/tmp/front-desk-run
python -m satec exec DIR/project.json --repo DIR --live --var workdir=/tmp/front-desk-live
```

A live run calls `claude-haiku-5-5` through the `claude` command line, at most 20 times; the run leaves `answer.md`, `tool-log.jsonl` and `outcome.json` in the working directory.
