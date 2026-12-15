# Build report: rate-limits

Built by `python -m satec build` from the package `prototype/examples/packages/rate-limits` (index sha256 `74beee5eafde9828`). Rebuild instead of editing these files.

## What was written

- `project.json`
- `rate_limits_built_tools.py`
- `seed/limits.json`
- `seed/checks.py`
- `seed/probe.py`
- `seed/policy.md`
- `seed/limiter.py`
- `regression/known-good/limits.json`
- `regression/replay/starting-artifact-refused.json`
- `regression/replay/known-good-accepted.json`
- `regression/replay/revise-then-known-good.json`
- `regression/replay/empty-reply-refused.json`
- `regression/replay/failed-call.json`
- `regression/cases.json`
- `assumptions.json`
- `BUILD.md`

## Assumptions

Values the package leaves open. Each one is a question for the package's owner; answering it in the package removes it from this list.

- `judge` = `"mechanical verdict"`: the package names no evaluator; a generated tool accepts when every protected file is intact and every instrument passes, and sends the work back otherwise
- `input.criteria.C2.test` = `"check_protected"`: the criterion names no instrument; a process criterion is read by check_protected. Write `(process; evaluator)` if the evaluator alone judges it
- `agents.tuner.runtime.argv` = `"claude -p $prompt --model claude-haiku-5-5 --effort low --tools Edit,Glob,Grep,Read,Write --permission-mode acceptEdits --max-budget-usd $spend_usd --output-format json"`: runtime/models.json makes tuner one agent run: file tools only, no shell, the money left of the 1 USD line as its spend limit; it works in a copy, and only its artifact comes back
- `hurm.memory.sources[delivered-runs.keep].locator.default` = `30`: the package sets no number of delivered runs kept for a later correction (memory.keep_delivered)
- `tools.apply_patch` = `"refuse an empty reply or one that is not JSON; take the inside of a reply wrapped in one code fence"`: the builder's rule for a json artifact; the package does not say what to refuse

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

## Replay set, offline

| Case | Result | What it shows |
|---|---|---|
| `starting-artifact-refused` | pass | the instruments tell the starting artifacts from finished ones: sent back unchanged every round, they are never accepted |
| `known-good-accepted` | pass | the package's known-good files pass every instrument and are accepted in one round |
| `revise-then-known-good` | pass | a first attempt is sent back and the feedback reaches the second |
| `empty-reply-refused` | pass | an empty reply changes nothing and is not accepted |
| `failed-call` | pass | a model call that fails stores nothing; the next round still runs |
| `protected-checks.py-changed` | pass | a change to checks.py after the restore is seen by check_protected |
| `protected-probe.py-changed` | pass | a change to probe.py after the restore is seen by check_protected |
| `protected-policy.md-changed` | pass | a change to policy.md after the restore is seen by check_protected |
| `protected-limiter.py-changed` | pass | a change to limiter.py after the restore is seen by check_protected |

## Run it

From `prototype/`, with this directory as `DIR`:

```bash
python -m satec exec DIR/project.json --plan
python -m satec regress DIR
python -m satec exec DIR/project.json --repo DIR --replay DIR/regression/replay/known-good-accepted.json --var workdir=/tmp/rate-limits-run
python -m satec exec DIR/project.json --repo DIR --live --var workdir=/tmp/rate-limits-live
```

A live run calls `claude-haiku-5-5` through the `claude` command line, at most 36 times; the run leaves `limits.json`, `tool-log.jsonl` and `outcome.json` in the working directory.
