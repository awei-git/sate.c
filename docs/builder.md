# From one engineering doc to a running system

`python -m satec build` takes one engineering doc, written in Markdown in the form below, and
writes a system the engine runs: a project file from
[the template](../framework/project.template.json), the Python tools that file whitelists, and a
replay set derived from the doc's criteria. It then checks what it wrote and runs the replay set
offline.

```bash
cd prototype
python -m satec build examples/docs/dupcharge.md --out /tmp/dupcharge-built
python -m satec regress /tmp/dupcharge-built
python -m satec exec /tmp/dupcharge-built/project.json --repo /tmp/dupcharge-built --live --var workdir=/tmp/dupcharge-live
```

The builder writes no prompt and no check of its own. Prompts are the doc's text, checks and
probes are the doc's code. What it generates is the wiring: memory sources, each agent's read
rights (derived from what its prompt reads), the flow, the tools, the budget lines and the
cases. Anything the doc leaves open is written down as an assumption, never filled in silently
([`framework/project-file.md`](../framework/project-file.md)): it is listed in
`assumptions.json` and `BUILD.md`, and `--strict` makes the build fail while any is left.

## 1. What a build writes

| File | What it is |
|---|---|
| `project.json` | the project file; passes `tools/project_file.py check` and the engine's own check (`execjson.check`) |
| `<name>_built_tools.py` | the tools, generated from a fixed set of kinds, and a wrapper around each tool of the doc's own (§4) |
| the doc's tool files | the doc's own tool code, as the doc gives it (§2, Tools) |
| `seed/` | the doc's files: the artifacts, the checks, the probe, the fixtures. `restore` copies them into the working directory |
| `regression/` | `cases.json`, one replay file per scripted case, the known-good artifacts the doc gives, and the doc's tests of its own tools |
| `assumptions.json` | every assumption, every question for a human, everything the builder saw and did not read |
| `BUILD.md` | the same in prose, with the result of every check and every case |

Exit status: `0` built and every check and case passed; `1` built, but a check or case failed
(or, with `--strict`, something was left open); `2` not built, with the blocking questions
printed.

## 2. The form of the doc

A level-1 title names the system: the text before the colon becomes its name (`# dupcharge:
stop charging a card twice`). Under it, level-2 sections, read by their name. Any other section
(Background, Notes, ...) is kept as context: the build lists it as not read and goes on.

| Section | What goes in it |
|---|---|
| `## Goal` | prose; becomes `input.goal` |
| `## Files` | one level-3 heading per file, `` ### `name` (role) ``, followed by exactly one fenced block with the file's content |
| `## Criteria` | one bullet per criterion: `- C1 (outcome): statement`, `- C2 (process): ...`, `- C3 (real effects; probe.py): ...`. The part after `;` names the instrument: the checks or probe file, a tool of the doc's own, or `evaluator` when the evaluator alone judges it |
| `## Agents` | one level-3 heading per agent, `### name (worker)` or `### name (evaluator)`; under it a `System:` line and a `Prompt:` line followed by a fenced block, and optionally `Tools: name, name`: observe tools of the doc the agent may call by its own choice before it answers (§2.1). One or more workers, at most one evaluator |
| `## Tools` | optional: one level-3 heading per tool of the doc's own, `### name (observe)` or `### name (act)`, with the lines below |
| `## Budget` | bullets `Label: number unit`: `Fix attempts: 3`, `Model calls per run: 6`, `Check timeout: 30 s`, `Model call timeout: 120 s`; with an agent's `Tools:`, also `Tool calls per step: 2` |
| `## Model` | bullets `Model: claude-haiku-5-5`, `Effort: low` |
| `## Human` | bullet `Owner: id`: the one authority, holding every right. Bullet `Criteria approved by: who`: the person who approved the criteria and the checks that enforce them, recorded in the build's assumptions as `input.criteria (approval)`. Bullet `Judgment point: name before tool; waits 3600 s; on timeout freeze` (or `skip`): the owner is asked before that act tool of the doc runs (§3). Add `; only when report.held is true` (an observe tool of the doc and a key of its result) to ask only when that holds: when the owner wants to be asked is the owner's, so the condition is part of Human |
| `## Schedule` | optional: bullet `Every: 1 d` (`s`, `min`, `h`, `d`): the system runs on that interval, an entry of Runtime's scheduler (§3) |
| `## Out of bounds` | bullets in prose; copied into `input.scope.out_of_bounds` |

File roles:

| Role | What it is | Who may change it |
|---|---|---|
| `artifact` | the file a worker rewrites: its whole content is the worker's reply. Each worker owns exactly one; with more than one worker the heading names the owner: `` ### `banner.txt` (artifact; copywriter) `` | its worker, through `apply_patch` |
| `checks` | a `unittest` module, run in the working directory against the artifact | nobody: protected |
| `probe` | a Python script run in the working directory; its last output line is JSON with a boolean `ok` and any other keys it reports | nobody: protected |
| `fixture` | any other file the checks, the probe or an agent reads | nobody: protected |
| `input` | Memory: what the owner supplies for each run (today's export, the ticket to answer): put in the working directory before the run; restore writes the doc's copy only when there is none; agents read it like a fixture, and nobody may change it during the run (`check_protected` compares it with the file the run started with) | nobody |
| `state` | Memory: what the system keeps across runs: written from the doc only when the working directory has none, then kept by every later run; agents read it like a fixture. `restore` keeps a copy of each as the run starts, in `run-start/`, so a refused run is kept with the state it started from | the doc's act tools |
| `known-good` | a finished artifact under the same name, used only by the replay set; no agent sees it | nobody |
| `tool` | Python code of the doc's own tools, written next to the generated module | nobody: no agent writes it |
| `tool-tests` | a `unittest` module that tests the doc's tools; the build runs it and fails when it fails | nobody |

What a prompt may read, written as `{name}` (Python format; a literal brace is `{{` or `}}`):

| Placeholder | Worker | Evaluator | Value |
|---|---|---|---|
| `{artifact}` | yes | yes, with one artifact | the worker's own artifact as it is in the working directory now |
| `{banner_txt}` | yes | yes | the artifact `banner.txt`, named as a fixture is (below). A worker that reads another worker's artifact runs after that worker (§3) |
| `{criteria}` | yes | yes | the criteria, one per line, as the doc states them |
| `{last_checks}`, `{last_probe}` | yes | | the summary of the last check or probe run, or `none yet` |
| `{last_review}` | yes | | the evaluator's last note, or `none yet` |
| `{patch}`, `{protected}`, `{checks}`, `{probe}` | | yes | the tool records of this round, as JSON; with several artifacts, `{patch_banner_txt}` for each |
| `{tool_margin_report}` | | yes | the record of the doc's observe tool `margin_report` this round, as JSON |
| `{orders_csv}` | yes | yes | the fixture `orders.csv`: its name with every non-letter, non-digit as `_` |

Each agent gets read rights to exactly what its prompt reads; the engine's check refuses a prompt
that reads more. The builder appends one paragraph to the evaluator's prompt: the JSON reply the
flow needs (`criteria`, `route`: `accept` or `revise`, `notes`). That is listed as an assumption
in every build that has an evaluator.

### 2.1 Tools an agent calls itself (toolUse)

An agent with `Tools: margin_report` may call that tool before it answers, at most `Tool calls
per step` times in one step. Only observe tools of the doc qualify: an act tool there is a blocking
question, since act tools run only in the flow, after acceptance and after any judgment point.
The builder appends a paragraph to the agent's prompt: each tool with its contract and
arguments, and the reply that calls one, `{"call": "margin_report", "args": {"floor_pct": 125}}`.
A reply that is exactly that is a call; any other reply is the agent's answer. The call goes
through the agent's own interface (the whitelist lists the agent among the tool's callers; mode
and log as for any call); `workdir`, and any parameter named like a run variable, takes the run's
value, never the model's; the doc's `Args:` values apply only to the flow's own call. The result
is added to the step's prompt, and the agent replies again. Each turn is one model call: it
counts toward the cap on model calls, and without `Model calls per run` the builder's default
leaves room for the tool turns. The calls a step may make are a line of the project file's
Budget (scope `tool calls in one agent step`).

On replay the model replies come from the table as before (a call is one more reply under the
same `agent.step`) and the tool results are computed again, so such a system replays offline, a
refused run is kept as a candidate with its calls, and the Evolver can try it. The model itself
still runs with no tools of its own: it reaches only these tools, only through the interface.

A tool of the doc's own takes these lines under its heading:

```text
Function: `sale_tools.py:publish_sale`        the function, in a file of role tool
Contract: what it reads and writes, and what its result means
Read-back: `sale_tools.py:confirm_published`  act tools only: confirms what the tool wrote
Runs: first                                   one observe tool at most: the input check (below)
Args:
- outbox: "published"                         a JSON value, or a $ reference the run reads
```

The builder reads the function's parameters from its source without running it. The first,
`workdir`, is the working directory; every other parameter without a default needs a line under
`Args:`, and an argument the function does not take is refused. An act tool without a contract
or a read-back is refused. The read-back is called with the tool's result and the same
arguments, and has to return `True` or `{"ok": true}`; anything else stops the run.
[`storefront-sale.md`](../prototype/examples/docs/storefront-sale.md) is a doc with two
workers, an evaluator, one observe tool and one act tool.

## 3. The flow it wires

```text
restore → work → apply → protected → checks → probe → observe tools → judge → again
        → accepted → [judgment point →] act tools → outcome
```

`checks` and `probe` are there when the doc gives those files. With several workers, `work` is
a fan-out: their calls run at the same time and each reply is applied to its own artifact. A
worker whose prompt reads another worker's artifact runs after that worker instead, with that
worker's reply already applied (`work → apply-discounts_json → work-copywriter →
apply-banner_txt`); workers that read each other in a circle are refused. Both are
assumptions. The doc's observe tools run after the probe, and the evaluator may read their
records. `accepted` is a branch: when the final verdict is `revise` it skips to `outcome`, so
an act tool runs once, after acceptance, or not at all. `judge` is the evaluator when
the doc names one; without one, a generated tool accepts when every protected file is intact
and every instrument passes, and that is an assumption. `again` goes back to `work` while the
verdict is `revise`, at most `Fix attempts` times. A judgment point named before an act tool
(Human) is a step right before it: the run asks the owner through a file in its state directory
(`python -m satec answer --state DIR` answers it), and unless the answer is `approve` it skips
that act tool and every later one; the owner is shown the artifacts as they are and the verdict;
the gate's own wait and timeout action apply (`freeze` stops
the run, `skip` skips the act tools). A point with `only when` is skipped, and the act tool
runs, when its condition does not hold. An observe tool with `Runs: first` is the input check
(Create): it runs right after the restore, and when its result's `ok` is false the run stops
there, before any model call, with the check's summary as the reason (`refuse_input`), and
nothing is delivered. A live run that was sent back (not accepted, or accepted after a round was
sent back) is kept as a candidate replay case in `STATE/evolution/candidates/`. It holds every
reply the run got, the model each client ran on, the owner's answers, its variables, its input and
protected files as they were, and its state files as the run started them. This is Evolution's
input, so a change to the doc can be tested against that run before it is adopted. With `## Schedule`, the project file gets an interval entry
in `hurm.runtime.scheduler`, and `python -m satec queue add project.json --every N --var
workdir=DIR --live --state QUEUE` followed by `queue tick` (from cron, launchd or a loop) runs it
in the same working directory each time, so its state files carry over. Criteria map to instruments: an outcome
criterion to the checks (or the probe, when there are no checks), a process criterion to
`check_protected`, a real-effects criterion to the probe. A criterion that names its
instrument after `;` is mapped as named; one that does not is mapped by its kind, and the
mapping is an assumption. A criterion marked `(…; evaluator)` is judged by the evaluator alone:
it is recorded as not enforced by a tool, and nothing is assumed. A criterion with no
instrument is recorded as not enforced and listed for a human.

## 4. The tools it generates

| Tool | Mode | What it does |
|---|---|---|
| `restore` | act | puts the working directory back at the doc's files |
| `apply_patch` | act | writes a worker's reply as the whole of one artifact (`target`), then reads it back. Refuses an empty reply, and for a `.py` artifact one that does not compile, for a `.json` artifact one that is not JSON. A reply wrapped in one code fence is unwrapped |
| `check_protected` | observe | compares every protected file with the doc's copy |
| `run_checks` | observe | runs the `unittest` module; `passed`, `ran`, `failed`, `summary` |
| `run_probe` | observe | runs the probe; `ok`, `report`, `summary` |
| `mechanical_verdict` | observe | only without an evaluator; see §3 |
| `refuse_input` | observe | with an input check: stops the run before any model call, with the check's summary |
| `read_artifacts` | observe | with a judgment point: the artifacts as they are, shown to the owner |
| `write_outcome` | act | writes the run's record to `outcome.json` and reads it back. When the work was not accepted it first moves every artifact to `refused/`, so no refused file stays under its delivered name; `satec run` then exits with status 3 |
| `tool_<name>` | the doc's | calls the doc's function; for an act tool, then its read-back |

Every tool appends one line to `tool-log.jsonl` in the working directory. Each whitelisted tool
carries its contract in the project file: the generated ones a fixed sentence, the doc's own
the doc's `Contract:` line.

## 5. The replay set

Each case is derived from the criteria and the files, and runs with scripted model replies, so
it costs nothing and gives the same result every time.

| Case | Built when | What has to hold |
|---|---|---|
| `starting-artifact-refused` | always | every worker sends its starting artifact back unchanged every round: at least one instrument fails (an observe tool counts when its record has `ok`), the verdict stays `revise` after the last attempt, and no act tool runs. This is the check that the instruments have teeth |
| `known-good-accepted` | the doc gives a known-good file for every artifact | every instrument passes, accepted in one round, every act tool runs |
| `revise-then-known-good` | same | sent back once, accepted in the second round, and the second prompt shows the first round's feedback |
| `empty-reply-refused` | same | an empty reply is refused by `apply_patch` |
| `failed-call` | same | a failed model call stores nothing; the next round runs |
| `review-not-json` | same, with an evaluator | a review that is not JSON counts as failed |
| `protected-<file>-changed` | one per protected file | a change after the restore is seen by `check_protected` |
| `<point>-refused` | one per judgment point, with a known-good file | the owner refuses: the work is accepted, and the act tools from that point on do not run |
| `<agent>-calls-<tool>` | one per agent with `Tools:` (its first tool), with a known-good file, unless the tool needs an argument the doc does not give | the agent calls the tool, then answers with the known-good file: the result is in its second prompt, and the work is accepted as in `known-good-accepted` |

When a case needs more model calls than the doc's cap allows, the case expects the run to stop
at the cap instead.

## 6. Limits

- One shape of system: workers that each rewrite one text file, at most one evaluator, checks
  and probes the doc supplies, and tools of the doc's own that run at fixed places in the flow
  (observe tools before the verdict, act tools after acceptance, a judgment point right before an
  act tool). A role other than worker and
  evaluator is refused with the reason. An agent calls only the observe tools its `Tools:` line
  names (§2.1); every other tool is called by the flow.
- `restore` resets the artifacts, the protected files and the run's own record; it does not
  know what an act tool wrote. Give each run its own working directory.
- Checks are `unittest` modules and probes are Python scripts; the tools run them in a fresh
  interpreter in the working directory, with no further isolation
  ([`prototype.md` §6](prototype.md#6-known-boundaries)).
- Section and role names are English, as in the tables above.
- A live run uses the `claude` command line, which takes no temperature; the builder sets
  none. It signs in with the command line's own login, or with a subscription token: copy
  [`secrets.example.yaml`](../secrets.example.yaml) to `secrets.yaml` at the repository root
  (git ignores that name) and paste what `claude setup-token` prints. The token is passed to the
  model process's environment only. Every run stops at the file's cap on model calls.

## 7. Blind proof

### Docs written in the form

Three docs were written by an agent that had read only §2–6 of this page and
[`dupcharge.md`](../prototype/examples/docs/dupcharge.md), with three domains named and nothing
else: a SQL report over SQLite, an API gateway's rate-limit configuration, and release notes
from a changelog. It had not seen the builder's code and did not run it. It tested its own checks
with plain Python: each starting artifact fails them and its own finished version passes. The
builder, as committed before the docs were written, then ran once on each doc. Nobody edited the docs, the
builder or the output between that run and the results below.

| Doc | What the starting artifact gets wrong | Build | Replay set, offline | Live, `claude-haiku-5-5` |
|---|---|---|---|---|
| [`revenue-report.md`](../prototype/examples/docs/revenue-report.md) | the query counts orders paid in installments several times, counts refunds as revenue, drops orders paid by voucher | built; 4 assumptions | 9 of 9 cases pass | accepted in round 1; 2 calls of 6 allowed; 7 of 7 checks |
| [`rate-limits.md`](../prototype/examples/docs/rate-limits.md) | the broad `/v1/` rule matches first, so login gets 649 requests a minute against a cap of 10 | built; 5 assumptions (no evaluator: mechanical verdict; no model named) | 9 of 9 | accepted in round 1; 1 call of 4; 9 of 9 checks, probe ok |
| [`release-notes.md`](../prototype/examples/docs/release-notes.md) | a flat list with internal changes in it, no Breaking section, no replacement named for a breaking change | built; 4 assumptions; 1 question | 3 of 3 (no known-good file, so no acceptance cases) | accepted in round 1; 2 calls of 6; 7 of 7 checks |

The builds are in [`prototype/examples/built/`](../prototype/examples/built/), each with its
`BUILD.md`. What needed a human, or would have:

- **A default that went against the author.** `release-notes.md` names no instrument for C3
  ("plain words for someone who runs the tool") because its author meant the evaluator to be the
  only judge. The builder mapped every outcome criterion to the checks, so C3 is recorded as
  enforced by `run_checks`, which tests structure only. The mapping is in the assumptions list,
  which is how it was found; a reader who trusts `enforced: true` without reading that list is
  misled. The form needs a way to say "judged by the evaluator". It has one now,
  `(outcome; evaluator)` (§3); `release-notes.md` is kept as it was written.
- **No known-good file.** `release-notes.md` leaves it out on purpose, so that a reference text
  does not anchor the evaluator. The build says so as an open question: its replay set shows
  only that the starting artifact is refused, not that a good one is accepted.
- **Context the builder does not read.** All three docs have a Background section. Two repeat
  what matters in the prompts; the builder lists the section as not read, and nothing in the
  build depends on it.
- **Live runs needed a signed-in command line.** They ran in a terminal where the `claude`
  command line was logged in to a subscription; without that, or a token in `secrets.yaml`,
  `--live` stops at the first call.

What this does not show: each live run was accepted in its first round, so the live runs did not
exercise revision, which only the replay sets do. Three docs in one shape are not a measure of how
often the builder succeeds; they show that a doc written without the builder's code in view
compiles and runs without a hand edit.
