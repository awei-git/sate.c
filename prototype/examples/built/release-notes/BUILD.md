# Build report: release-notes

Built by `python -m satec build` from the package `prototype/examples/packages/release-notes` (index sha256 `e24d4fe080cbd9fb`). Rebuild instead of editing these files.

## What was written

- `project.json`
- `release_notes_built_tools.py`
- `seed/RELEASE_NOTES.md`
- `seed/checks.py`
- `seed/changes.json`
- `regression/replay/starting-artifact-refused.json`
- `regression/cases.json`
- `assumptions.json`
- `BUILD.md`

## Assumptions

Values the package leaves open. Each one is a question for the package's owner; answering it in the package removes it from this list.

- `input.criteria.C3.test` = `"run_checks"`: the criterion names no instrument; an outcome criterion is read by run_checks. Write `(outcome; evaluator)` if the evaluator alone judges it
- `input.criteria.C4.test` = `"check_protected"`: the criterion names no instrument; a process criterion is read by check_protected. Write `(process; evaluator)` if the evaluator alone judges it
- `agents.editor.runtime.argv` = `"claude -p $prompt --model claude-haiku-5-5 --effort low --tools Edit,Glob,Grep,Read,Write --permission-mode acceptEdits --max-budget-usd $spend_usd --output-format json"`: runtime/models.json makes editor one agent run: file tools only, no shell, the money left of the 1 USD line as its spend limit; it works in a copy, and only its artifact comes back
- `hurm.memory.sources[delivered-runs.keep].locator.default` = `30`: the package sets no number of delivered runs kept for a later correction (memory.keep_delivered)
- `tools.apply_patch` = `"refuse an empty reply; take the inside of a reply wrapped in one code fence"`: the builder's rule for a text artifact; the package does not say what to refuse
- `prompts.reviewer.judge` = `"reply contract appended"`: the flow needs the verdict as JSON with a route; the builder appends that paragraph to the doc's evaluator prompt

## Needs a human

- the package gives no known-good file for RELEASE_NOTES.md: the replay set cannot show that a correct result is accepted, only that the starting one is refused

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
| `protected-checks.py-changed` | pass | a change to checks.py after the restore is seen by check_protected |
| `protected-changes.json-changed` | pass | a change to changes.json after the restore is seen by check_protected |

## Run it

From `prototype/`, with this directory as `DIR`:

```bash
python -m satec exec DIR/project.json --plan
python -m satec regress DIR
python -m satec exec DIR/project.json --repo DIR --replay DIR/regression/replay/starting-artifact-refused.json --var workdir=/tmp/release-notes-run
python -m satec exec DIR/project.json --repo DIR --live --var workdir=/tmp/release-notes-live
```

A live run calls `claude-haiku-5-5` (low effort) for editor, `claude-haiku-5-5` (medium effort) for reviewer through the `claude` command line, at most 30 times; the run leaves `RELEASE_NOTES.md`, `tool-log.jsonl` and `outcome.json` in the working directory.
