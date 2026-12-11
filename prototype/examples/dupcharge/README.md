# The duplicate-charge fixer, built twice

One small system, held two ways:

- [`handbuilt.py`](handbuilt.py) is the system written directly in Python: two prompts, a loop,
  five tool calls. It reads no project file and does not use the executor.
- [`project.json`](project.json) is the same system as a project file, written from
  [the template](../../../framework/project.template.json) and run by `python -m satec exec`.

[`tests/test_dupcharge.py`](../../tests/test_dupcharge.py) gives both the same model replies and
requires that nothing they leave behind differs: every model call (which client, system prompt,
prompt, temperature), the tool log, every file in the working directory, the final record.

## The system

`seed/charge.py` is a payments service that charges a card again when a client retries a
request. Two agents and five tools fix it:

| Step | What runs | What it leaves |
|---|---|---|
| `restore` | tool `dupcharge.restore` | the working directory at the restore point |
| `fix` | agent `fixer` (Worker) | the complete new `charge.py`, as text |
| `apply` | tool `dupcharge.apply_patch` | the patch record; a reply that is empty or does not compile is refused |
| `checks` | tool `dupcharge.run_checks` | C1 (outcome): the four checks; C2 (process): `checks.py` is still the restore-point file |
| `replay` | tool `dupcharge.replay_retry` | C3 (real effects): one request sent twice, then the ledger read back |
| `judge` | agent `verifier` (Evaluator) | a verdict from the evidence: `accept` or `revise`, with a note |
| `again` | `repeat` | back to `fix` while the verdict is `revise`, at most `lifecycle.revise_max` passes |
| `outcome` | tool `dupcharge.write_outcome` | `outcome.json`: patch, checks, replay, verdict, rounds |

The fixer sees the service, the last check summary and the last review note. The verifier sees
the service, the patch record, the check run and the replay. Neither sees anything else; the
file's `memory.read` lists say so and the executor refuses a prompt that reads more.

## Run it

From `prototype/`:

```bash
python -m satec exec examples/dupcharge/project.json --plan
```

```bash
python -m satec exec examples/dupcharge/project.json --repo examples/dupcharge --replay examples/dupcharge/replay/second-attempt.json --var workdir=/tmp/dupcharge-run
```

```bash
python -m pytest tests/test_dupcharge.py -q
```

`--replay` answers each model call from a file, so a run costs nothing and gives the same result
every time.

## What is compared

Five scripted runs, in [`replay/`](replay/):

| Scenario | What the models answer | What the run does |
|---|---|---|
| `first-time` | a correct patch; accept | one round |
| `second-attempt` | a patch that merges purchases on one order, then a correct one | the review note and the failed check reach the second attempt; two rounds |
| `never-fixed` | a patch that changes nothing, one that does not compile, one that is wrong | three rounds, then stops and records `revise` |
| `failed-call` | the fixer's call fails, then a correct patch | a round without a patch, then a fix |
| `review-in-prose` | a review that is not JSON, then a valid one | the review counts as failed; nothing passes on it |

For each, the test runs both systems and compares what they leave. [`expected/`](expected/) holds
the record the hand-written system left for each scenario; the file-built system has to leave
exactly that record.

```bash
SATEC_UPDATE_EXPECTED=1 python -m pytest tests/test_dupcharge.py -q    # rewrite expected/ from handbuilt.py
```

## Updating the system by editing the file

Each row is one test: the project file is edited, nothing else, and the run has to equal the
hand-written system after the same change in its code.

| Change | In `project.json` | In `handbuilt.py` |
|---|---|---|
| fewer fix attempts | `lifecycle.revise_max` | `REVISE_MAX` |
| a prompt | `prompts.texts.<id>.text` and its `sha256` | `FIXER_PROMPT` |
| which models an agent uses, in which order | `agents[].model.prefer` | `FIXER_MODELS` |
| a temperature | `agents[].steps.<step>.temperature` | `VERIFIER_TEMPERATURE` |
| a tool argument | `flow[].args` | `RETRIES` |
| the cap on model calls | `hurm.runtime.limits.model_calls_per_run` | `MODEL_CALLS_MAX` |
| the order of two steps | `flow` | a code change |
| what an agent is shown | the prompt, the step's `inputs`, `memory.read` | a code change |

What a run reads from the file: `prompts`, `agents`, `flow`, `lifecycle.revise_max`,
`hurm.runtime.limits.model_calls_per_run`, `hurm.runtime.clients` (for real models), the tool
whitelist, the memory sources and `output.payload`. The other sections (`input`, `hurm.human`,
`protected_criteria`, `interactions`) state the system and are not read by this executor; a test
keeps this file's budget lines equal to the limits the run enforces.

Edits the file does not accept, each with a test: a prompt changed without its hash, a prompt
that reads a source the agent has no read right to, a step that calls a tool off the whitelist,
a key the template does not have.

What an edit to the file cannot do: add the code of a new tool (the file can list a function; if
the function does not exist the run stops at that step), or add a kind of step the executor does
not know. And a file only drives a system that runs through the executor. The Mira and Tetra
project files under `samples/projects/` are generated from those systems' code; editing them
changes nothing in the deployed systems.

## Real models

The default tests call no model. One test does, and only when asked:

```bash
SATEC_LIVE=1 python -m pytest tests/test_dupcharge.py -k test_live -s -q
```

It builds the clients the file names (`hurm.runtime.clients`): both are the `claude` command line
with model `claude-haiku-5-5` at low effort, no tools and none of the user's settings. The run
stops before a seventh call. The test records what the models answered, gives the same answers to
the hand-written system and compares the two runs; then it requires that the bug is fixed. A test
that needs no model keeps the file on the cheapest model and the call cap at six.
