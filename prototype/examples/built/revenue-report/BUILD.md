# Build report: revenue-report

Built by `python -m satec build` from the package `prototype/examples/packages/revenue-report` (index sha256 `75fac3517c270461`). Rebuild instead of editing these files.

## What was written

- `project.json`
- `revenue_report_built_tools.py`
- `seed/report.sql`
- `seed/checks.py`
- `seed/schema.sql`
- `seed/data.sql`
- `regression/known-good/report.sql`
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

- `input.criteria.C3.test` = `"check_protected"`: the criterion names no instrument; a process criterion is read by check_protected. Write `(process; evaluator)` if the evaluator alone judges it
- `agents.analyst.runtime.argv` = `"claude -p $prompt --model claude-haiku-5-5 --effort low --tools Edit,Glob,Grep,Read,Write --permission-mode acceptEdits --max-budget-usd $spend_usd --output-format json"`: runtime/models.json makes analyst one agent run: file tools only, no shell, the money left of the 1 USD line as its spend limit; it works in a copy, and only its artifact comes back
- `hurm.memory.sources[delivered-runs.keep].locator.default` = `30`: the package sets no number of delivered runs kept for a later correction (memory.keep_delivered)
- `hurm.human.authorities[0].id` = `"owner"`: the package names no owner; one authority holds every right
- `tools.apply_patch` = `"refuse an empty reply; take the inside of a reply wrapped in one code fence"`: the builder's rule for a text artifact; the package does not say what to refuse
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

## Replay set, offline

| Case | Result | What it shows |
|---|---|---|
| `starting-artifact-refused` | pass | the instruments tell the starting artifacts from finished ones: sent back unchanged every round, they are never accepted |
| `known-good-accepted` | pass | the package's known-good files pass every instrument and are accepted in one round |
| `revise-then-known-good` | pass | a first attempt is sent back and the feedback reaches the second |
| `empty-reply-refused` | pass | an empty reply changes nothing and is not accepted |
| `failed-call` | pass | a model call that fails stores nothing; the next round still runs |
| `review-not-json` | pass | a review that is not JSON counts as failed; nothing passes on it |
| `protected-checks.py-changed` | pass | a change to checks.py after the restore is seen by check_protected |
| `protected-schema.sql-changed` | pass | a change to schema.sql after the restore is seen by check_protected |
| `protected-data.sql-changed` | pass | a change to data.sql after the restore is seen by check_protected |

## Run it

From `prototype/`, with this directory as `DIR`:

```bash
python -m satec exec DIR/project.json --plan
python -m satec regress DIR
python -m satec exec DIR/project.json --repo DIR --replay DIR/regression/replay/known-good-accepted.json --var workdir=/tmp/revenue-report-run
python -m satec exec DIR/project.json --repo DIR --live --var workdir=/tmp/revenue-report-live
```

A live run calls `claude-haiku-5-5` through the `claude` command line, at most 30 times; the run leaves `report.sql`, `tool-log.jsonl` and `outcome.json` in the working directory.
