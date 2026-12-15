# From a project package to a running system

`python -m satec build` takes one project package, a directory in the form below, and writes a
system the engine runs: a project file from [the template](../framework/project.template.json),
the Python tools that file whitelists, and a replay set derived from the package's criteria. It
then checks what it wrote and runs the replay set offline.

```bash
cd prototype
python -m satec build examples/packages/dupcharge --out /tmp/dupcharge-built
python -m satec regress /tmp/dupcharge-built
python -m satec exec /tmp/dupcharge-built/project.json --repo /tmp/dupcharge-built --live --var workdir=/tmp/dupcharge-live
```

The builder writes no prompt and no check of its own. Prompts are the package's text, checks and
probes are its code. What it generates is the wiring: memory sources, each agent's read rights
(derived from what its prompt reads), the flow, the tools, the budget lines and the cases.
Anything the package leaves open is written down as an assumption, never filled in silently
([`framework/project-file.md`](../framework/project-file.md)): it is listed in
`assumptions.json` and `BUILD.md`, and `--strict` makes the build fail while any is left.

## 1. What a build writes

| File | What it is |
|---|---|
| `project.json` | the project file; passes `tools/project_file.py check` and the engine's own check (`execjson.check`) |
| `<name>_built_tools.py` | the tools: each a call into the engine's boundary functions (`satec/engine/boundary.py`) with the system's layout, and a wrapper around each tool of the package's own (§4) |
| the package's tool files | its own tool code, as the package gives it (§2, toolUse) |
| `seed/` | the package's data files, checks and probe. `restore` copies them into the working directory |
| `regression/` | `cases.json`, one replay file per scripted case, the known-good files the package gives, and its tests of its own tools |
| `assumptions.json` | every assumption, every question for a human, everything the builder saw and did not read |
| `BUILD.md` | the same in prose, with the result of every check and every case |

Exit status: `0` built and every check and case passed; `1` built, but a check or case failed
(or, with `--strict`, something was left open); `2` not built, with the blocking questions
printed.

## 2. The form of the package

A package is one directory, and it is the system's only source. Its index, `project.json`, is
JSON with a fixed set of keys, grouped in the framework's eight parts. Every other file is named
in the index by its path inside the package and its sha256; an agent's binding is a JSON file of
its own, and prompt text is plain Markdown that a binding names. Before anything is built the
index is checked for exactly these keys and these types; then every reference is checked: inside
the package (a reference never leaves it), present, and with the sha256 the index gives. A file
in the package that nothing references is refused too. Any problem stops the build. The index's
keys are the template's keys for what the author has to decide; `satec build` completes it to
the full project file, and every value it fills in is an assumption.

```text
storefront-sale/
  project.json                  the index
  agents/pricer.json            one binding per agent
  prompts/pricer.md             prompt text, named by the bindings
  prompts/pricer.system.md
  memory/discounts.json         the data files (Memory)
  trust/checks.py               the instruments and the known-good files (Trust)
  trust/known-good/discounts.json
  tools/sale_tools.py           the package's own tool code (toolUse)
  runtime/models.json           which model each agent calls, at which effort (Runtime)
  notes.md                      background for a human reader; the builder does not read it
```

The index:

| Key | Template key it maps to | What goes in it |
|---|---|---|
| `sate_c`, `kind`, `name` | `sate_c`, `kind`, `name` | `1`; `"package"`; the system's name, lower-case words joined by hyphens |
| **Input** | | |
| `input.goal` | `input.goal` | prose |
| `input.criteria[]` `{id, check, statement, test.ref}` | `input.criteria[]` | `check` is `outcome`, `process` or `real_effects`. `test.ref` names the instrument: a checks or probe file's id, a tool of the package's own, `evaluator` when the evaluator alone judges it, or null (mapped by its kind, an assumption) |
| `input.scope.out_of_bounds[]` `{value}` | `input.scope.out_of_bounds[].value` | prose |
| `input.budget.lines[]` `{dimension, scope, hard_cap, unit}` | `input.budget.lines[]` | one line per scope the author sets: `attempts in one run` (attempts), `model calls in one run` (attempts, `calls`), `one check or probe run` (time, `s`), `one model call` (time, `s`), `tool calls in one agent step` (attempts, `calls`), `money in one run` (money, `USD`: an agent run's spend limit, below) |
| `input.notes` `{file, sha256}` or null | (none: not built) | background, assumptions the author made, what was not built and why; listed in the build, never read |
| **Agents** | | |
| `agents[]` `{id, role, tools, binding}` | `agents[]` `id`, `role`, `tools` | `role` is `worker` or `evaluator` (one or more workers, at most one evaluator); `tools`: observe tools of the package the agent may call by its own choice (§2.1); `binding`: `{file, sha256}` of `agents/<id>.json` |
| binding file `{id, system_prompt, prompt}` | `agents[].system_prompt`, `agents[].steps.*.prompt` | `id` is the agent's; `system_prompt` and `prompt` are `{file, sha256}` of Markdown files, or null |
| **C** | | |
| `interactions` | `interactions` | `{}`: the builder derives the hand-off from what each prompt reads (§3) |
| **Human** | | |
| `human.authorities[]` `{id}` | `hurm.human.authorities[].id` | the one owner, holding every right: the id the person gives, or `owner` |
| `human.criteria_approved_by` | `protected_criteria.owner` (recorded as `input.criteria (approval)`) | who approved the criteria and the checks that enforce them, or null |
| `human.gates[]` `{id, before, timeout_s, on_timeout, only_when}` | `hurm.human.gates[]` `id`, `timeout_s`, `on_timeout` | a judgment point: the owner is asked before the act tool `before` runs (§3). `on_timeout` is `freeze` or `skip`. `only_when` `{tool, field, is}` or null: ask only when that observe tool's result has `field` equal to `is`. `before` and `only_when` have no gate key in the template; the builder turns them into the flow's placement and its branch |
| **toolUse** | | |
| `tooluse.whitelist[]` `{tool, mode, contract, entrypoint.ref, readback.ref, runs, args}` | `hurm.tooluse.whitelist[]` | a tool of the package's own (§2.2). `mode` is `observe` or `act`; `entrypoint.ref` is `file.py:function` in a tool file; `readback.ref` the same, act tools only; `runs` is `"first"` (the input check) or null; `args` an object. Or a system it calls (§2.2.1): `mode` `delegate`, `entrypoint.ref` `system:NAME` |
| `tooluse.systems[]` `{name, index, grant}` | a `delegate` entry of `hurm.tooluse.whitelist[]`, `builtin` `system:NAME`; the grant as Budget lines `TOOL: SCOPE` | each system it calls (§2.2.1): its package in `systems/NAME/`, its index pinned by sha256, and the Budget lines granted to the call. Absent in a package written before it: read as none (§2 keys added later) |
| `tooluse.files[]` `{id, file, sha256}` | (the entrypoints' files) | the Python files the entrypoints name, by `id` |
| **Runtime** | | |
| `runtime.models` `{file, sha256}` | `hurm.runtime.clients[].model`, `.effort` | the model assignment, `runtime/models.json` (below): each agent's model and effort; null leaves the builder's default (`claude-haiku-5-5`, `low`), an assumption |
| `runtime.scheduler[]` `{schedule}` | `hurm.runtime.scheduler[].schedule` | `every 86400 s`: the system runs on that interval (§3); `[]` for none |
| **Memory** | | |
| `memory.sources[]` `{id, file, sha256, supplied_by, writers}` | `hurm.memory.sources[]` `id`, `writers` | the data files (below). `id` is the file's name in the working directory. Or `{id, directory}`: a directory given at run time to an agent run (below) |
| `memory.keep_delivered` | `hurm.memory.sources[delivered-runs.keep]`, a constant | how many delivered runs the system keeps so the owner can still correct one (`python -m satec correct`); null keeps 30, an assumption BUILD.md lists. A run older than that can no longer be corrected |
| **Trust** | | |
| `trust.checks[]`, `trust.probe[]` `{id, file, sha256}` | `input.criteria[].test` (their instruments) | at most one each: the `unittest` module of checks, the probe script |
| `trust.known_good[]` `{id, file, sha256}` | (the replay set) | a finished file under the same `id` as the data file it finishes; only the replay set reads it |
| `trust.tool_tests[]` `{id, file, sha256}` | (the build's own check) | a `unittest` module that tests the package's tools; the build runs it and fails when it fails |

The model assignment, `runtime/models.json`, is one file per system:

```json
{
  "default": {"model": "claude-haiku-5-5", "effort": "low"},
  "agents": {"judge": {"model": "claude-sonnet-5-5", "effort": "medium"}}
}
```

- Every agent gets its own client in the project file (`hurm.runtime.clients[]`, id `model-AGENT`).
  An agent the file names calls its own model at its own effort; every other agent takes `default`.
  A null value takes the default's, and a null default takes the builder's (an assumption).
- The file is checked like the index: exactly these keys (and an agent's optional `kind`, below); each agent a known agent of the package;
  each model one of `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5`, `claude-fable-5-2`
  (`satec.package.MODELS`); each effort one of `low`, `medium`, `high`, `xhigh`, `max`.
- It is spend the owner approves: the architect writes it and the criteria question shows each
  agent with its model and effort, next to the Budget lines. `BUILD.md` names each agent's model.
- [`refund-desk`](../prototype/examples/packages/refund-desk/runtime/models.json) puts its judge on
  Sonnet and its replier and reviewer on Haiku.
- The architect and the Evolver have one each, in the same form:
  [`architect/models.json`](../prototype/architect/models.json) (Opus, medium) and
  [`evolver/models.json`](../prototype/evolver/models.json) (Sonnet, medium). To change one, edit the
  file and run its `make.py`; CI checks that the project file agrees.
- A package written before this file existed, with `runtime.model` and `runtime.effort` in the
  index, still builds: they are read as the default of every agent, an assumption BUILD.md lists.

**An agent run.** `"kind": "cli"` beside an agent's model and effort makes that worker one whole
agent run: the `claude` command line works in a copy of the files it may read and write, its own
way, and only its artifact comes back ([`usage.md`](usage.md#a-worker-that-is-one-agent-run)).

```json
{"default": {"model": "claude-haiku-5-5", "effort": "low"},
 "agents": {"fixer": {"model": "claude-opus-5-5", "effort": "medium", "kind": "cli"}}}
```

- It is the one worker of a package with one artifact, and has no tools of the package. The
  package needs a budget line `money in one run`: the money left of it is the run's spend limit.
  The build refuses anything else.
- Its prompt must tell it to change its file in place. Its reply is not read: a prompt that asks
  for the file's new content as the reply gets a reply and no changed file, and the run is not
  delivered.
- The package never gives a command line. The builder writes the one form: file tools only
  (Read, Write, Edit, Glob, Grep), no shell, its model and effort, `--max-budget-usd $spend_usd`.
  It has no apply step. Its time limit is the line `one model call`.
- BUILD.md lists it as an assumption the owner sees before approval, with its tools and spend
  limit.
- Its recorded cases replay what came out of its copy; no command runs.
- A memory entry `{"id": "checkout", "directory": "$checkout"}` gives it a directory at run time
  (`--var checkout=PATH`). It is never hashed or restored; the copy holds it under its id,
  without `.git`. The worker's artifact is then the change set of that directory, which the
  engine writes. What the change set means is the package's own business: its tools apply it.

**Keys added later.** A key added to the index after its first form always comes with a default.
An index written without it is read with that default, and BUILD.md lists it as an assumption
(`satec.package.LATER_KEYS`; `--strict` refuses assumptions). So far: `runtime.models` (null: the
builder's default model), `memory.keep_delivered` (null: 30 runs kept) and `tooluse.systems`
(none: it calls no other system). A new key never makes a package written earlier refuse to build.

The data files, by who supplies them and who may change them. A writer is an agent of the
package or a delegate tool of the package, never both for one file:

| `supplied_by` | `writers` | What it is | Who may change it |
|---|---|---|---|
| `package` | one worker | an artifact: the file that worker rewrites; its whole content is the worker's reply. Each worker writes exactly one | its worker, through `apply_patch` |
| `package` | a tool that calls a system, alone | an artifact written by code: the file of the same name that system returned on the tool's last call, as it returned it; empty when that call was not delivered or not made. The called system must have an artifact of that name (§2.2.1). The index check refuses `writers` that name the tool with anything else | the engine, at the call; no worker (a worker's write to it is outside its write scope) |
| `package` | an observe tool of the package, alone | a file built by code from what the system already holds (§2.2.1): the file that tool returns from the package's own files and the tool log. An input of a called system is written right before each call that takes it (empty when the tool could not build it); any other file, a file of facts, right after every call of a system, made or not (empty when its `ok` is false), and holds its seed before any call. The index check refuses `writers` that name the tool with anything else | the engine, at the call; no worker |
| `package` | `[]` | anything else the checks, the probe or an agent reads, fixed with the system | nobody: protected |
| `owner` | `[]` | what the owner supplies for each run (today's export, the ticket to answer): put in the working directory before the run; restore writes the package's copy only when there is none | nobody during the run (`check_protected` compares it with the file the run started with) |
| `system` | `[]` | what the system keeps across runs: written from the package only when the working directory has none, then kept by every later run. `restore` keeps a copy as the run starts, in `run-start/`, so a refused run is kept with the state it started from | the package's act tools |

Checks and probes run in the working directory, which holds the data files, the checks and the
probe under their ids: the checks are a `unittest` module run against the artifacts; the probe
is a Python script whose last output line is JSON with a boolean `ok` and any other keys it
reports.

What a prompt may read, written as `{name}` (Python format; a literal brace is `{{` or `}}`):

| Placeholder | Worker | Evaluator | Value |
|---|---|---|---|
| `{artifact}` | yes | yes, with one artifact | the worker's own artifact as it is in the working directory now |
| `{banner_txt}` | yes | yes | the artifact `banner.txt`, named as any data file is (below). A worker that reads another worker's artifact runs after that worker (§3) |
| `{criteria}` | yes | yes | the criteria, one per line, as the index states them |
| `{last_checks}`, `{last_probe}` | yes | | the summary of the last check or probe run, or `none yet` before the first. For checks: how many ran and, for each that failed, its name and its whole assertion message, every line of it, clipped at 1500 characters per check (`CHECK_CHARS`). A check that lists what the artifact must hold, line by line, reaches the worker that way |
| `{last_review}` | yes | | the evaluator's last note, or `none yet` |
| `{patch}`, `{protected}`, `{checks}`, `{probe}` | | yes | the tool records of this round, as JSON; with several artifacts, `{patch_banner_txt}` for each |
| `{tool_margin_report}` | | yes | the record of the package's observe tool `margin_report` this round, as JSON |
| `{orders_csv}` | yes | yes | the data file `orders.csv`: its id with every non-letter, non-digit as `_` |

Each agent gets read rights to exactly what its prompt reads; the engine's check refuses a prompt
that reads more. A worker's prompt reads any of its row's placeholders it needs, but at least one
of `{last_checks}`, `{last_probe}` or `{last_review}`: without one, a second attempt would be made
blind, and the build refuses the package. The builder appends one paragraph to the evaluator's prompt: the JSON reply the
flow needs (`criteria`, `route`: `accept` or `revise`, `notes`). That is listed as an assumption
in every build that has an evaluator. An act runs, and the run counts as accepted, only when the
evaluator's own reply is `accept` and every criterion that code reads passes by that code's reading
(the checks, the probe, the protected files, a package tool a criterion names): the evaluator decides
only the criteria it reads (I-2, I-5). A reply that is not an object with route `accept` or `revise` (no
route, another word or case such as `Accept` or `stop`, a list, a string, a number, an empty
object), or one that accepts while it marks a criterion `fail`, is a failed review: the step
stores its `on_error` (route `revise`, "review failed: …"), as for a reply that is not JSON.

### 2.1 Tools an agent calls itself (toolUse)

An agent whose `tools` names `margin_report` may call that tool before it answers, at most
`tool calls in one agent step` times in one step. Only observe tools of the package qualify: an
act tool there is a blocking question, since act tools run only in the flow, after acceptance and
after any judgment point. The builder appends a paragraph to the agent's prompt: each tool with
its contract and arguments, and the reply that calls each, one line a tool, filled in with its
own name and arguments: `{"call": "lookup_order", "args": {"order_id": "<the value of order_id>"}}`
(an argument named as a file reads `<the whole text of NAME>`), never a placeholder name a model
could copy. A reply that is exactly that is a call; any other reply is the agent's answer. A call
refused before it reaches a tool (a tool the agent may not call, an argument that is not the
tool's or that the run sets, an argument whose value is exactly the form's `<...>` text, a reply
that starts as a call and is not one) does not count as one of the step's calls: the next turn
shows what was wrong and the form filled in, and the agent may send it again once in the step; a
second refused call ends the step's calls. So a step makes at most `tool calls in one agent step`
+ 1 calls, each followed by one more model call. The run record keeps each refused call under the
call's `tool_call` (`result.error`, `result.form`, and `retry`: whether it could be sent again),
and the tool log has a line for it (`result.refused`, `result.retry`). A refused call of a
delegate tool empties its carried file, as a call not made does. The call goes through the agent's own interface (the whitelist lists the agent among the
tool's callers; mode and log as for any call); `workdir`, and any parameter named like a run
variable, takes the run's value, never the model's; the whitelist entry's `args` apply only to the
flow's own call. The result is added to the step's prompt, and the agent replies again. Each turn
is one model call: it counts toward the cap on model calls, and without a `model calls in one
run` line the builder's default leaves room for the tool turns, the refused call's included. The calls a step may make are a
line of the project file's Budget (scope `tool calls in one agent step`).

On replay the model replies come from the table as before (a call is one more reply under the
same `agent.step`) and the tool results are computed again, so such a system replays offline, a
refused run is kept as a candidate with its calls, and the Evolver can try it. A replay that asks
for a reply its recording does not have gets none: in the run it is a failed model call, as any,
and the client keeps that the recording does not cover this path. The Evolver's trial reads that as
no gain shown on the recorded replies, which needs a live trial, not as a failed candidate. A
run's record covers every level below it: a called system's call record carries its replies and
its owner's answers together with those of the systems it called in turn, so the top record holds
`system:A/system:B/CLIENT` and `system:A` → `system:B` → POINT, and replays all levels alone. A
recording that ends at some level (a client below the top with no reply for its step, or none
left) is carried up in the call record (`not_covered`, the client named by its whole path), and
the trial refuses it as NotRecorded at the top rather than replay another path. So does a record
whose answers for a system below are not a table of judgment point to answers (one made before
every level was kept, with the answers two doors down flattened to their point names). The record
also keeps each called system's call outcomes, in order, under its path at every level
(`flow.outcomes`: status, error_class, reason), and the trial compares the replay's with them
(`same_path`). A call the replay ends as run.stopped where the live run did not is the replay's own
failure: NotRecorded, naming the path and both outcomes. Any other difference is named in the
trial's result (`path`: what was compared, whether every outcome is as live, each difference), so
an accepted replay that took another path is never read as the live one; a record made before
outcomes were kept says acceptance alone was compared. A record that lacks one of the run's
input or state files is short too, and refuses the same way (NotRecorded, naming the file): replayed,
the built system's own copy of the file would stand in for it. The model itself
still runs with no tools of its own: it reaches only these tools, only through the interface.

### 2.2 Tools of the package's own

A whitelist entry names its function, `"entrypoint": {"ref": "sale_tools.py:publish_sale"}`, in
a file of `tooluse.files`. The builder reads the function's parameters from its source without
running it. The first, `workdir`, is the working directory; every other parameter without a
default needs a value in `args` (a JSON value, or a `$` reference the run reads), and an argument
the function does not take is refused. A parameter's default must be a constant. An act tool
without a contract or a read-back is refused. The read-back is called with the tool's result and
the same arguments, and has to return `True` or `{"ok": true}`; anything else stops the run. One
observe tool at most has `"runs": "first"`: the input check (§3).
[`storefront-sale`](../prototype/examples/packages/storefront-sale/) is a package with two
workers, an evaluator, one observe tool and one act tool.

### 2.2.1 A system it calls (toolUse, recursion)

A system may call another system as a tool (framework `bindings.md` §5). The package names each one
in `tooluse.systems`: `{"name": "refund-desk", "index": {"file": "systems/refund-desk/project.json",
"sha256": "…"}, "grant": [Budget lines]}`. The called system is a whole package of its own in
`systems/NAME/` inside the caller's package, so the package still travels as one directory (§2.3)
and the Evolver's trial copies it whole. Its index is pinned by sha256 like every other file, and
its own index pins its files, so a changed called system is a changed caller: its content sha256
changes, and the caller does not build until `refresh` has pinned it again. A whitelist entry with
`mode: delegate` and `"entrypoint": {"ref": "system:refund-desk"}` is the tool, and an agent names
it in `tools`, as for an observe tool (§2.1); it has no read-back, `runs` or `args` (its own
checks are its read-back). [`front-desk`](../prototype/examples/packages/front-desk/) calls
`refund-desk` and `order-reply`, copied from the examples.

- **Build.** `satec build` builds and checks each called system first, into
  `OUT/systems/NAME`, with its own BUILD.md; one that does not build clean, or whose module would
  share a name with one of the caller's, is a blocking question. The caller's whitelist entry is
  `builtin` `system:NAME` with `file` the called system's built project file. Its parameters are
  the called system's input files (those its owner supplies each run); one the caller also holds,
  by the same name, is passed as the caller has it (`default_source`, an assumption in BUILD.md),
  and the agent gives the rest, each as its whole text. The grant becomes the caller's own Budget
  lines, scope `TOOL: SCOPE`. An input built by code (below) is passed the same way: the agent
  gives nothing for it, and the build tries each one on the seed.
- **Inputs by code.** An input of a called system whose fields are all in the caller's own files
  is built from them by code, not typed by a model: the caller has an artifact of that name whose
  `writers` is one of its observe tools alone (§2 data files), returning
  `{"ok", "files": {NAME: TEXT}, "summary"}`; the tool is in no agent's `tools` and is not the
  input check. Right before each call of a system that takes it, the engine runs the tool on the
  caller's working directory: the flow's own call, under the time line of one check run, in the
  tool log and the run record (`run.tool_KEY`), and not one of the agent's tool calls. It writes
  the file returned and passes it. When the tool's `ok` is false, it raises, or it returns no such
  file, the file is left empty and the system is not called: the call returns an Output with status
  `no_output`, error_class `input.refused` and the reason `NAME could not be derived by TOOL:
  SUMMARY`, with a tool-log line like any call not made. That is a
  well-formed call that reached the flow: it is the step's call and gets no retry, and the run
  goes on, so a package must be able to finish on it (`front-desk`: a refund request with no order
  number goes to staff). The tool returns `ok` false when a field the called system needs is not
  in the caller's files, and does not fill it with an empty value. An argument the agent gives
  for such an input is one the run sets, refused with the retry (§2.1). The worker's prompt says
  what each call will be given; the caller's evaluator reads the built file through its
  placeholder like any artifact. Nobody can correct the file afterwards, so the build runs each
  such tool on the package's seed and gives the file it returns to the called system's own input
  check (its `runs: first` tool); a tool that raises, returns no file, or returns one that check
  refuses blocks the build, with the reason. A called system with no input check takes it when it
  is not empty and, for a `.json` file, parses with the same top-level keys as the called system's
  own copy. `front-desk` builds `ticket.json` (refund-desk, no input check) and `question.txt`
  (order-reply, `check_question`) from `message.txt`.
- **Facts by code.** Who writes a file of a system is one rule, with four writers: a worker (its
  artifact); a tool that calls a system (the file that system returned); an observe tool of the
  package, which may be the one writer of a file it builds by code from what the system already
  holds (an input of a called system, above, or a file of facts); nobody (protected). A file of
  facts is one no called system takes: after every call of a system, made or not, the engine runs
  its tool on the working directory, which reads the tool log (each call's Output) and the
  system's own files, and writes what it returns. Before any call it holds its seed, and the
  build runs the tool on the seed, with no model, and requires that it return the seed's own
  text. No agent may write it; agents read it through their declared inputs. The facts a call
  leaves (which system, its status, its files, its acts, the owner's answer at each of its points,
  ids built by code) go there, and the worker's artifact does not repeat them. When the system
  calls another, the generated evaluator paragraph says the called system was judged by its own
  checks, not to judge its work again, and to judge the work against the file of facts. For
  every file an observe tool writes (an input it builds or a file of facts), the paragraph says
  no worker can change it: the evaluator never sends work back over what it says, and if one
  looks wrong it says so in its notes and judges the work against it. The facts tool writes one
  line per call, made or not, and "none" only when no call was attempted (write.md).
  `front-desk`: `call_facts` writes `call.md`, and `test_answer_does_not_restate_the_facts_of_the_call`
  refuses an answer.md that names the ticket number, the system or a status. A system that
  calls none has no file of facts: the build refuses one.
- **Run (C).** The call runs the called system on its own file in `WORKDIR/systems/NAME`, within
  the smaller of its Budget lines and the grant (model calls in one run, attempts, a model call's
  and a check's time). The caller's own line covers what it delegates: the called system's model
  calls (and those of the systems it calls, every level down) count against the caller's line
  "model calls in one run", and the grant is the most one call may take out of that line, never
  extra. A grant of model calls below one full run of the called system (its attempts, each a
  call of every agent and the most turns its agents' tool calls may add, §2.1: refund-desk's is
  3 × 3 = 9, order-reply's 3 × (2 + 3) = 15) is a blocking question at build, since such a
  system would stop before it finishes, and before any judgment point at its end. A called
  system runs within what is left of it; when the line runs out inside it, it
  stops as at its own cap, and the caller then stops at its own. The run record's `budget` shows
  the line with what the run spent itself and what each called system spent; its `cost_usd` shows
  the cost the same way, `itself`, each system's (every level down) and the `total`, from the
  clients' own figures (a client that reports none counts 0). The index check
  refuses a grant larger than the caller's own line of the same scope, and the criteria question
  shows the owner the one total. What comes back to the agent is the called system's Output, as its own run
  stamped it, the same at every level (`out["output"]` of a run): `status` (`delivered` only when
  its own checks accepted it), `error_class`, `verdict` (route and checks), `answers` (the last
  answer at each of its judgment points: the choice and the point's own authority, as its file
  names it, or `trial`; never what the answerer typed, its `by` or its note, which stay with that
  system's record), `acts`, and `files`, only when delivered, each by name, size
  and sha256: the model does not get a file's text in the call's result. The text reaches the
  caller by code (below), and a model whose work needs it reads it through its own declared input
  (`{reply_txt}`): after each tool call in a step the prompt is rendered again, so a file the call
  just carried is in it. A run it did not
  accept comes back `partial` (`eval.not_accepted`); one that stopped, or a call not made,
  `no_output` with a `reason`; never as success. A run stopped at the top (its model-call cap, a
  judgment point frozen with no answer) ends the same way, with its Output. Its model calls and cost are in the caller's run record under
  `systems`, apart from the caller's own; its replies are kept under the client `system:NAME/ID`
  and its answers under `system:NAME`, so the caller's run replays whole. One call, one result
  within a run: a call of the same tool with the same input files (by content) returns the result
  already obtained, and the system is not run again (`answered_from` in the record and the tool
  log). A caller sent back to revise gets the earlier Output: no second act, and the owner is not
  asked twice.
- **Human.** Its judgment points are asked of the authority its own file names, in
  `STATE/systems/NAME/human/`; an act tool inside it keeps its gate. A refusal there is carried
  up: the caller's run ends with exit status 4, its last line naming `system:NAME/POINT`. The
  owner's answer at each point crosses every door in the Output's `answers`, under the path
  acts take (`system:NAME/system:INNER/POINT`), with its choice and the point's authority; the
  note and what the answerer typed stay in each level's own record, and no exit line prints
  them. `execjson.refused_points` is a filter on those answers, so a refusal any number of
  levels down ends every level above it with exit status 4.
- **Its files, by code.** What a call returns reaches the caller without a model retyping it.
  The caller's tool-log line for the call carries `files`, each file the called system returned
  when it delivered, so a check can compare any text with it. An artifact of the caller whose
  `writers` is the calling tool (§2 data files) gets the returned file of the same name, written
  by the engine at every call of that tool (again for a repeat call answered from an earlier
  one), so it shows the last call only: empty when that call was not delivered, or not made. The
  checks read it as a file, the evaluator through its placeholder (`{reply_txt}`), and it is in
  the caller's output. `front-desk` is the example: its worker writes `answer.md`, which points
  to the reply carried in `reply.txt` or `reply.md`.
- **Acts.** An act tool of the called system carries out when that system's Output is delivered,
  not when the caller's is. Each act it carried out in a call is named in what the call returns, in
  the caller's tool log and in its Output's `acts` (`system:NAME/ACT`, every level down), whatever the caller's run then ends in. The last line of
  a caller's run that is not accepted, or is not carried out, names them. The tools on the run's
  own working files (restore, apply_patch, write_outcome) are not acts on the world and are not
  named. The criteria question lists the act tools of each called system and of every level below it,
  with their path (`system:refund-desk/send_reply`), and says when they act.
- **Memory.** It keeps its own state in `STATE/systems/NAME` (its kept runs and candidates), so
  an Evolver can work on it alone, from its own package.
- **Replay.** Each agent that calls it gets two cases: `<agent>-calls-<tool>`, the called system
  replayed from its own `known-good-accepted` replies, and `<agent>-calls-<tool>-not-accepted`,
  from its `starting-artifact-refused` replies. No case makes a model call; a client a replay was
  not given answers nothing rather than going live. The first is kept only when the build's own run
  of it is accepted; otherwise BUILD.md names the called system's checks that failed. The second
  asserts what reaches the caller's next prompt, not how many rounds the caller then takes: the
  caller's known-good answer was written for an accepted call.

### 2.3 A package as text

A package travels as text in one form: for each file, a line `File: PATH` and then the file's
whole content in one fenced block, the index first. A file that itself holds a fence of three
backticks goes in a fence of four. This is the form the architect replies in and the Evolver
proposes in; the Markdown is only a container, and `satec.package.unpack` writes the files back.
A file ends at the last line that is its own fence before the next `File:` line, so a reply that
puts a three-backtick block inside a three-backtick fence still keeps the whole file; text after
that line, or a fence never closed, refuses the reply rather than cutting the file.
Written this way the sha256 values may be left empty (`""`): the architect's `build_system` fills
each one in from the file as it writes the package, before the build checks them.

````text
File: project.json
```json
{"sate_c": 1, "kind": "package", "name": "storefront-sale", ...}
```

File: prompts/pricer.md
```markdown
Set a discount for every item in catalog.json ...
```
````

Every example in the repository was converted from the retired single-document form, and each
built the same project file it built before. The converter is no longer part of the engine.

## 3. The flow it wires

```text
restore → [input check →] work → apply → checks → probe → observe tools → protected → judge [→ intact] → again
        → [judgment point →] act tools → outcome
          └──────────── Deliver ────────────┘
```

`checks` and `probe` are there when the package gives those files. With several workers, `work` is
a fan-out: their calls run at the same time and each reply is applied to its own artifact. A
worker whose prompt reads another worker's artifact runs after that worker instead, with that
worker's reply already applied (`work → apply-discounts_json → work-copywriter →
apply-banner_txt`); workers that read each other in a circle are refused. Both are
assumptions. The package's observe tools run after the probe, and the evaluator may read their
records. `protected` runs after every instrument, so a change made while one ran (code the checks
import) is seen in the same round. After an evaluator, `intact` keeps its verdict only while every
protected file is intact and every instrument a criterion names passes; otherwise the round is sent
back with what failed. The steps after `again` and before `outcome` are the file's Deliver: the walker
runs them only when the Output is delivered (the final verdict's route is `accept`, the one rule
`execjson.delivers`), and otherwise goes straight to `outcome`, so an act tool runs once, after
acceptance, or not at all. This holds by place, for any file with a step that writes the verdict,
built or hand-written: nothing before that step is held, whatever its mode, and `outcome`
(`write_outcome`) is the Output and is not held. A file with no such step has no Deliver. The
file check refuses a judgment point that guards an act placed outside Deliver. Each act of
Deliver that did not run is in the Output's evidence, `not_carried_out`, with why. A tool that raises while it runs stops the run, which ends with its Output (`run.stopped`, the tool and the error as its `reason`); an act that raised is in `acts_failed`, apart from `acts`, since it may have partly happened, and the owner's answers are kept. A called system's failed acts come up as `system:NAME/ACT`. `judge` is the evaluator when
the package names one; without one, a generated tool accepts when every protected file is intact
and every instrument passes, and that is an assumption. `again` goes back to `work` while the
verdict is `revise`, at most `attempts in one run` times. A judgment point named before an act tool
(`human.gates`) is a step right before it: the run asks the owner through a file in its state directory
(`python -m satec answer --state DIR` answers it), and unless the answer is `approve` it skips
that act tool and every later one; the owner is shown the artifacts as they are and the verdict;
the gate's own wait and timeout action apply (`freeze` stops
the run, `skip` skips the act tools). A point with `only_when` is skipped, and the act tool
runs, when its condition does not hold. An observe tool with `"runs": "first"` is the input check
(Create): it runs right after the restore. It is the run's admission, held by place as Deliver
is: an observe tool step before the file's first agent step (`execjson.admission`) whose result
says `ok` false refuses the run's input. The walker goes straight to `outcome`, before any model
call, and the Output is `no_output`, error_class `input.refused`, with the check's summary as its
`reason`; a caller of the system reads the same. A run of a file starts from an Assignment
(`task` in the result): the file's goal and criteria ids, and as payload the input files by name
and sha256, nothing else. A live run that was sent back (not accepted, or accepted after a round was
sent back) is kept as a candidate replay case in `STATE/evolution/candidates/`. It holds every
reply the run got, the model each client ran on, the owner's answers, its variables, its input and
protected files as they were, and its state files as the run started them. This is Evolution's
input, so a change to the package can be tested against that run before it is adopted. With a `runtime.scheduler` entry, the project file gets an interval entry
in `hurm.runtime.scheduler`, and `python -m satec queue add project.json --every N --var
workdir=DIR --live --state QUEUE` followed by `queue tick` (from cron, launchd or a loop) runs it
in the same working directory each time, so its state files carry over. Criteria map to instruments: an outcome
criterion to the checks (or the probe, when there are no checks), a process criterion to
`check_protected`, a real-effects criterion to the probe. A criterion that names its
instrument in `test.ref` is mapped as named; one whose `test.ref` is null is mapped by its kind, and
the mapping is an assumption. A criterion whose `test.ref` is `evaluator` is judged by the evaluator alone:
it is recorded as not enforced by a tool, and nothing is assumed. A criterion with no
instrument is recorded as not enforced and listed for a human.

## 4. The tools it generates

| Tool | Mode | What it does |
|---|---|---|
| `restore` | act | puts the working directory back at the package's files |
| `apply_patch` | act | writes a worker's reply as the whole of one artifact (`target`), then reads it back. Refuses an empty reply, and for a `.py` artifact one that does not compile, for a `.json` artifact one that is not JSON. A reply wrapped in one code fence is unwrapped |
| `check_protected` | observe | compares every protected file with the package's copy |
| `run_checks` | observe | runs the `unittest` module; `passed`, `ran`, `failed`, `summary` |
| `run_probe` | observe | runs the probe; `ok`, `report`, `summary` |
| `mechanical_verdict` | observe | without an evaluator, the verdict; after one (`intact`), its verdict stands only while every protected file is intact and every instrument a criterion names passes; see §3 |
| `read_artifacts` | observe | with a judgment point: the artifacts as they are, shown to the owner |
| `write_outcome` | act | writes the run's record to `outcome.json` and reads it back. When the work was not accepted (the verdict's route is not `accept`) it first moves every artifact to `refused/`, so no refused file stays under its delivered name; `satec run` then exits with status 3. A run whose file has a verdict counts as accepted only when that verdict's route is `accept`; a file whose payload has no verdict counts as accepted when it finishes. A run accepted whose act the owner refused at its judgment point exits with status 4, naming the point on its last line |
| `tool_<name>` | the package's | calls the package's function; for an act tool, then its read-back |

Every tool appends one line to `tool-log.jsonl` in the working directory. Each whitelisted tool
carries its contract in the project file: the generated ones a fixed sentence, the package's own
the `contract` of its whitelist entry.

## 5. The replay set

Each case is derived from the criteria and the files, and runs with scripted model replies, so
it costs nothing and gives the same result every time.

| Case | Built when | What has to hold |
|---|---|---|
| `starting-artifact-refused` | always | every worker sends its starting artifact back unchanged every round: at least one instrument fails (an observe tool counts when its record has `ok`), the verdict stays `revise` after the last attempt, and no act tool runs. This is the check that the instruments have teeth |
| `known-good-accepted` | the package gives a known-good file for every artifact | every instrument passes, accepted in one round, every act tool runs |
| `revise-then-known-good` | same | sent back once, accepted in the second round, and the second prompt shows the first round's feedback |
| `empty-reply-refused` | same | an empty reply is refused by `apply_patch` |
| `failed-call` | same | a failed model call stores nothing; the next round runs |
| `review-not-json` | same, with an evaluator | a review that is not JSON counts as failed |
| `protected-<file>-changed` | one per protected file | a change after the restore is seen by `check_protected` |
| `<point>-refused` | one per judgment point, with a known-good file | the owner refuses: the work is accepted, and the act tools from that point on do not run |
| `<agent>-calls-<tool>` | one per agent with `tools` (its first tool), with a known-good file, unless the tool needs an argument the package does not give | the agent calls the tool, then answers with the known-good file: the result is in its second prompt, and the work is accepted as in `known-good-accepted` |
| `<agent>-calls-<tool>` and `…-not-accepted` | one pair per system an agent calls (§2.2.1), with a known-good file | the agent calls the system with its known-good input files; the system replays from its own recorded replies, accepted (`"accepted": true` reaches the next prompt) or not (`"accepted": false`). Accepted: the caller's own checks are asked of its known-good answer, and the case is kept only when it passes. Not accepted: the caller's answer is not judged, since its known-good answer was written for an accepted call |

When a case needs more model calls than the package's cap allows, the case expects the run to stop
at the cap instead.

## 6. Limits

- One shape of system: workers that each rewrite one text file, at most one evaluator, checks
  and probes the package supplies, and tools of the package's own that run at fixed places in the flow
  (observe tools before the verdict, act tools after acceptance, a judgment point right before an
  act tool). A role other than worker and
  evaluator is refused with the reason. An agent calls only the observe tools and the systems its
  `tools` names (§2.1, §2.2.1); every other tool is called by the flow.
- `restore` resets the artifacts, the protected files and the run's own record; it does not
  know what an act tool wrote. Give each run its own working directory.
- Checks are `unittest` modules and probes are Python scripts; the tools run them in a fresh
  interpreter in the working directory, with no further isolation
  ([`prototype.md` §6](prototype.md#6-known-boundaries)).
- Keys and role names are English, as in the tables above.
- A live run uses the `claude` command line, which takes no temperature; the builder sets
  none. It signs in with the command line's own login, or with a subscription token: copy
  [`secrets.example.yaml`](../secrets.example.yaml) to `secrets.yaml` at the repository root
  (git ignores that name) and paste what `claude setup-token` prints. The token is passed to the
  model process's environment only. Every run stops at the file's cap on model calls.

## 7. Blind proof

### Docs written in the form

This proof was made with the single-document form the builder read before packages (§2.3). The
three docs below were converted to packages afterwards, with no change to what they build.

Three docs were written by an agent that had read only §2–6 of this page and
`dupcharge.md` (now [`dupcharge`](../prototype/examples/packages/dupcharge/)), with three domains named and nothing
else: a SQL report over SQLite, an API gateway's rate-limit configuration, and release notes
from a changelog. It had not seen the builder's code and did not run it. It tested its own checks
with plain Python: each starting artifact fails them and its own finished version passes. The
builder, as committed before the docs were written, then ran once on each doc. Nobody edited the docs, the
builder or the output between that run and the results below.

| Doc | What the starting artifact gets wrong | Build | Replay set, offline | Live, `claude-haiku-5-5` |
|---|---|---|---|---|
| [`revenue-report`](../prototype/examples/packages/revenue-report/) | the query counts orders paid in installments several times, counts refunds as revenue, drops orders paid by voucher | built; 5 assumptions | 9 of 9 cases pass | the worker is one agent run: accepted in round 1; 4 calls of 30 allowed (each turn of an agent run counts as a call); 7 of 7 checks |
| [`rate-limits`](../prototype/examples/packages/rate-limits/) | the broad `/v1/` rule matches first, so login gets 649 requests a minute against a cap of 10 | built; 4 assumptions (no evaluator: mechanical verdict) | 9 of 9 | the worker is one agent run: accepted in round 1; 3 calls of 36; 9 of 9 checks, probe ok |
| [`release-notes`](../prototype/examples/packages/release-notes/) | a flat list with internal changes in it, no Breaking section, no replacement named for a breaking change | built; 5 assumptions; 1 question | 3 of 3 (no known-good file, so no acceptance cases) | the worker is one agent run: accepted in round 1; 4 calls of 30; 7 of 7 checks |

The builds are in [`prototype/examples/built/`](../prototype/examples/built/), each with its
`BUILD.md`. What needed a human, or would have:

- **A default that went against the author.** `release-notes.md` names no instrument for C3
  ("plain words for someone who runs the tool") because its author meant the evaluator to be the
  only judge. The builder mapped every outcome criterion to the checks, so C3 is recorded as
  enforced by `run_checks`, which tests structure only. The mapping is in the assumptions list,
  which is how it was found; a reader who trusts `enforced: true` without reading that list is
  misled. The form needs a way to say "judged by the evaluator". It has one now,
  `test.ref: "evaluator"` (§3); `release-notes` is kept as it was written.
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
