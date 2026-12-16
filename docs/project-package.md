# The project package

A project package describes one system, and nothing else describes it. It is a folder of YAML
files. This page covers what goes in each file, how `src/` reads a package and builds a system
from it, and what happens when that system runs.

The examples here come from [`projects/`](../projects/). [`repo-qa`](../projects/repo-qa/) has one
agent, [`release-notes`](../projects/release-notes/) has four agents (one of each role), and
[`release-desk`](../projects/release-desk/) calls the other two as child systems.
[`code-writer`](../projects/code-writer/) and [`airline-desk`](../projects/airline-desk/) are two
earlier open-source agent projects, gpt-engineer and swarm's airline example, rewritten as
packages.

## The rule: YAML, and nothing else

A package holds seven kinds of file and no others:

```
my-system/
  system.yaml          name, goal, entry agent, child systems
  human.yaml           H  who decides what
  tooluse.yaml         U  the tools
  runtime.yaml         R  models, budget, regression, claim window
  memory.yaml          M  the memory sources and what they start with
  agents/
    <name>.yaml        one agent: its role and its four stages, prompt included
  cases.yaml           the regression set
```

A package with any other file is refused: a Python file, a markdown prompt, a JSON file, or a
`.yml` spelling. A package also holds no recorded model replies; those are test data and live in
[`tests/fixtures/replies/`](../tests/fixtures/replies/).

Three reasons for the rule:

- **A package is data.** It can be read, diffed and reviewed line by line. Reading it twice gives
  the same system twice.
- **A package can do only what `src/` was written to do.** Tools and checks come in fixed kinds,
  written once in `src/` and tested there. A package picks kinds and fixes their scope. So the
  invariants hold for every package, including ones nobody has seen yet.
- **One description.** There is no second file, no generated project file and no script beside
  the YAML that says what the system really does.

When a package needs behaviour that no kind has, the fix is a new kind in `src/`, with its tests,
and not code in the package.

## The files

Each file is read by the part of `src/` that builds what it describes. That part also checks it.

| File | Checked and built by | Becomes |
|---|---|---|
| `system.yaml` | [`package.py`](../src/package.py), the three build files | the `System`: its name, its entry agent, its children |
| `human.yaml` | [`hurm/human.py`](../src/hurm/human.py) | `Human`: authorities, judgment points, the protected sources |
| `tooluse.yaml` | [`hurm/tooluse.py`](../src/hurm/tooluse.py) | `ToolUse`: one `Tool` per entry, of a fixed kind |
| `runtime.yaml` | [`hurm/runtime.py`](../src/hurm/runtime.py) | `Runtime`: models, the budget ledger, logs, claims, regression runs |
| `memory.yaml` | [`hurm/memory.py`](../src/hurm/memory.py) | `Memory`: versioned sources, seeded with their starting content |
| `agents/<name>.yaml` | [`sate/`](../src/sate/) (one file per stage) and [`satec/<role>.py`](../src/satec/) | one `Agent`, with its `Interface` |
| `cases.yaml` | [`package.py`](../src/package.py), then [`hurm/runtime.py`](../src/hurm/runtime.py) | the regression set Runtime selects and runs |

### system.yaml

```yaml
name: release-desk
goal: Draft a release announcement for a range of commits, from two systems that each do one part.
entry: director
systems:
  notes: ../release-notes
  qa: ../repo-qa
```

It has exactly these four keys. `entry` must be one of the agents in `agents/`. `systems` maps a
child's name to its package folder, relative to this one; `{}` means there are none. A child is a
whole package of its own. A parent reaches a child through a `delegate` tool, the same way it
reaches one of its own agents.

### human.yaml

```yaml
authorities:
  - {id: owner, holds: [adopt_or_rollback, budget_widen, unlisted_tool_request, adjudication]}
judgment_points:
  - {point: adopt_or_rollback, daily_cap: 5, timeout_s: 172800, on_timeout: freeze}
  - {point: budget_widen, daily_cap: 3, timeout_s: 3600, on_timeout: freeze}
  - {point: unlisted_tool_request, daily_cap: 10, timeout_s: 86400, on_timeout: freeze}
  - {point: adjudication, daily_cap: 5, timeout_s: 3600, on_timeout: apply_rule,
     rule: {choice: reject, says: "A judgment nobody could settle counts as a rejection."}}
protected: [criteria]
```

- **Authorities** are the humans and what each of them decides.
- **Judgment points** are the places a run may stop to ask a human. Each point gives:
  - `daily_cap`: how many questions it may open a day;
  - `timeout_s`: how long a question waits;
  - `on_timeout`: what happens when nobody answers. The choices are `freeze`, `escalate` (down
    an `escalate_to` list, ending in a freeze) or `apply_rule` (a fixed `choice`).
- **One decision, one id.** A decision's record (`<id>.decision.json` in the state folder) names
  the authorities it may go to, in order, the questions put so far, the deadline of the current
  one, and whether its answer has been used. A question asked without waiting (a budget's warning
  line) goes to the first authority only, and the run goes on; it escalates, or its `on_timeout`
  applies, only when someone looks again after the deadline. An answer that cannot be acted on
  (not JSON, a choice the point does not have, a key an answer does not have) is set aside as
  invalid, and a corrected answer is read again. A human can stop a run while it waits.
- A rule can never adopt a change, widen a budget or admit a tool; those three points freeze or
  escalate.
- **`via: pull_request`** on `adopt_or_rollback` asks it as a pull request instead of a file. The
  change goes into the package's own files on a new branch of the repository the package is in:
  the agent's prompt, or the item in `memory.yaml`, and the Evolver's case at the end of
  `cases.yaml`, with every comment kept, read back before it is sent. The pull request says which
  error it fixes and how the change compared with the baseline. **Merging it is the approval**:
  the next build reads the package, and memory takes the new text as a new version. Closing it is
  a rejection, and the error is open again. An error the Evolver says no change can fix goes to
  the same human as an issue; closing the issue says it is dealt with. This needs a git checkout
  with an `origin` and the `gh` command signed in; without them the question is a file.
- **`protected`** names the memory sources that hold the definition of better. They belong to a
  human, and no agent may have one in its writes.

### tooluse.yaml

```yaml
tools:
  - name: git.log
    kind: run
    argv: [git, log, --no-merges, "--format=%h %s", "{range}"]
    args: {range: "^[A-Za-z0-9._/~^-]+[.][.][A-Za-z0-9._/~^-]+$"}
    timeout_s: 20
  - {name: notes.write, kind: write_file, paths: [RELEASE_NOTES.draft.md], timeout_s: 10}
  - {name: ask.writer, kind: delegate, agent: writer, timeout_s: 600}
```

Every tool has a name, a kind and a timeout. The kinds are written in
[`hurm/tooluse.py`](../src/hurm/tooluse.py):

| Kind | Mode | Arguments the agent gives | What the package fixes |
|---|---|---|---|
| `read_file` | observe | `path`, `start`, `end` | `paths`, `exclude`, `max_lines` |
| `list_files` | observe | `under` | `paths`, `exclude` |
| `search` | observe | `text` | `paths`, `exclude`, `max_hits` |
| `run` | observe | one value for each `{mark}` in `argv` | `argv`, a pattern for each mark in `args`, `max_chars` |
| `memory_read` | observe | `name` | `source` |
| `write_file` | act | `path`, `text` | `paths`; `once`, `text` for a ledger entry |
| `delegate` | delegate | the payload | `agent` or `system`, a `budget` for a child, the tools it comes `after` |

- **Mode comes from the kind.** It is not set separately. Mode decides how a call is charged and
  checked; only `write_file` acts.
- **Files are inside the world.** The world is the folder the system works on (`--world`). A file
  tool reaches only files inside it that match `paths` and not `exclude`. In a path pattern, `*`
  stays inside one folder and `**` crosses folders. An absolute path, a `..` or a link that leads
  out of the world is refused before anything runs.
- **Every write is read back.** `write_file` counts a write only when the file holds exactly the
  text that was written. A write replaces the file in one step.
- **A ledger entry is a contract of the tool.** With `once: true` a file is written once: the same
  text again changes nothing and says `already`, other text is refused as a conflict. With `text`
  (a pattern) the text must match it whole, such as a positive amount. A prompt that says "charge
  once" is then not what keeps a charge from happening twice.
- **Order between delegations.** `after: [ask.answers]` on a delegate tool means it is reached only
  once `ask.answers` has returned accepted work in the same run; before that the call is refused
  and the agent is told. Taking a payment only for an answered question is held here, on the
  answer's status.
- **`run` fills only its marks.** The rest of the command is fixed in the package. Each value must
  match its pattern and may not start with `-`. The command runs in the world with a bare
  environment: `PATH`, `HOME` set to the run's workspace, no git system config, `LC_ALL=C`.
- **A `run` tool is for commands that read.** Nothing can tell what a command does, so a command
  that writes would be a write with no read-back. Choosing the command is the package author's
  responsibility.

### runtime.yaml

```yaml
models:
  - {id: small, provider: claude-cli, model: claude-haiku-5-5, version: "5.5", family: claude,
     effort: low, timeout_s: 180}
  - {id: careful, provider: claude-cli, model: claude-sonnet-5-5, version: "5.5", family: claude,
     effort: medium, timeout_s: 300}
budget:
  - {dimension: money_usd, warning: 1.0, hard_cap: 2.0}
  - {dimension: model_calls, warning: 60, hard_cap: 90}
  - {dimension: attempts, warning: 10, hard_cap: 14}
  - {dimension: tool_calls, warning: 40, hard_cap: 60}
  - {dimension: delegations, warning: 10, hard_cap: 16}
regression: {select: 10}
claim_window_s: 300
```

- **Models.** An agent names one by `id`. `family` is recorded with a judge's verdict, because
  two judges of one family that agree are one piece of evidence, not two.
- **Budget.** Every line has a warning and a hard cap. `money_usd`, `model_calls` and `attempts`
  are required. Past the warning line, a human is asked and the run goes on. At the hard cap the
  run stops, unless a human has widened the cap since. Only a human widens it; the warning line
  moves up with the cap, so the human is asked again before the new cap. The lines here are the
  baseline and never change: each task gets its own copy, which its caller can lower, and a child
  system is given at most what its caller has left. A count is charged before the call it counts
  is sent. Money is reserved before a model call, up to what is left, and the call is told that
  bound (`--max-budget-usd`); what it cost is charged after, failed or not. The command line checks
  its bound after a turn, so one call can pass it: for money the hard cap stops the next call. A
  run's own cost in its probe is what was charged to it and to the work it handed out.
- **`regression.select`** is how many of the cases Runtime runs.
- **`claim_window_s`** is how long a status claim counts without new evidence.

### memory.yaml

```yaml
sources:
  - {id: prompts, form: definitions, from: agents}
  - id: criteria
    form: definitions
    items:
      rubric: |
        Judge the wording of each line; whether it is true is checked elsewhere. ...
  - id: references
    form: definitions
    items:
      cases:
        - {id: plain-lines, human: accept, payload: {...}}
  - {id: results, form: state}
  - {id: log, form: log}
```

There are four forms: `definitions` (prompts, criteria, references), `state` (results a later run
restores), `log` (an account a human can read) and `workspace` (scratch for the current run).

- **Starting content.** Only a definitions source starts with content. It comes from `items` (a
  name and a value each) or, with `from: agents`, from the prompt of every agent, under the
  agent's name. One source holds the prompts. A package needs at least one `state` and one `log`
  source.
- **Writes are governed.** Every source except a workspace needs a ticket to write. Only Adopt
  change ([`sate/improve.py`](../src/sate/improve.py)) mints tickets, and every write is read
  back.
- **Versions.** Each write makes a new version, and an earlier version can be put back. So the
  prompt in `agents/writer.yaml` is version 1. An adopted change makes version 2, and the next
  run reads version 2.

### agents/&lt;name&gt;.yaml

The file name is the agent's name. Its keys are `role`, the four stages, and the extra keys its
role needs. The writer of release-notes, shortened:

```yaml
role: worker                 # worker, orchestrator, evaluator or evolver

recreate:                    # S: fixed for the whole run
  model: small
  config_version: "1"
  seed: 11
  temperature: 0
  requires: [range]          # the payload must carry these
  reads: [prompts]           # memory sources it may read
  writes: [log]              # memory sources its accepted work is written to
  tools: [git.log, git.show, notes.write, notes.read]

act:                         # A: one model call a step
  kind: model
  max_steps: 12
  prompt: |
    You write release notes for the commits in one range of this repository, ...

evaluate:                    # T: what the work must pass
  max_attempts: 2
  criteria:
    - {id: file-and-items, object: outcome, check: fields, required: [file, items]}
    - {id: one-item-per-commit, object: outcome, check: listed_by, field: items, key: commit,
       tool: git.log, args: {range: "{payload.range}"}}

improve: {n: 1}              # E: 1 turns the improvement loop off
```

**recreate** ([`sate/recreate.py`](../src/sate/recreate.py)). Model, configuration version, seed
and temperature are required. These, the version of every definition the agent reads, the budget
and the whitelist are all fixed at Create and do not move until the next Create. Every name in
`reads`, `writes` and `tools` must exist in the package.

**act** ([`sate/act.py`](../src/sate/act.py)). There are two kinds:

- **`model`.** Each step is one model call, and its reply is one JSON object:
  - `{"call": {"tool": ..., "args": {...}}}` uses a tool;
  - `{"artifact": ...}` hands in the work;
  - `{"blocker": "..."}` says why the work cannot go on.
- **`agent_run`.** The step is one whole run of another coding agent's command (`argv`), in a
  copy of the world that holds only the files it may read (`reads_files`) and write (`files`);
  both are path patterns inside the world, as a file tool's `paths` are. Only a worker may have
  one. The command runs contained: it sees `PATH`, the locale and a temporary folder, and of the
  rest of the environment only the names listed in `env` (`HOME` is the copy unless listed); it
  runs in a process group of its own that is killed whole when it ends or times out. The network
  is not closed. What comes back is a change set: the text files changed inside `files`, the files
  deleted (`deleted`), and what could not be handed back (`not_taken`: outside `files`, or not
  text). The changed files are written to the world through the agent's own `write_file` tools,
  each file by a tool whose paths take it, and read back; a change no write tool takes is not
  taken, and a deletion is reported and not made. An agent with no `write_file` tool hands its
  changes in as its artifact only. A run that fails is charged what it reports; one that times out
  is charged its whole money bound. `code-writer`'s `claude-code` agent is this kind: Claude Code
  does the work, and the checks and the improvement loop stay on this side.

The prompt is written in the agent file and kept in memory, so an adopted change replaces it there.

**evaluate** ([`sate/evaluate.py`](../src/sate/evaluate.py)). Each criterion is read one of two
ways. With `check`, it is a check of a fixed kind:

| Check | Passes when |
|---|---|
| `fields` | the artifact has every field in `required`, none empty |
| `max_words` | `field` has at most `max` words |
| `matches` | `field` matches `pattern`; a value from the run (`{payload.x}`) is matched as written |
| `cites` | `field` is a list of `{path, line, quote}`, and each quote is on that line (give or take two) of that file, read through `tool` |
| `listed_by` | the `key` of the items in `field` are exactly the ids that `tool` (a `run` tool) lists, one per line: none invented, none left out, none twice |
| `file_has` | the file `path`, read through `tool`, holds `text`; with `each`, the text of every item; with `whole: true`, the file is that text and nothing else (45 is not found in 145) |
| `runs` | `tool` (a `run` tool), given `args`, ends without an error, and what it prints matches the pattern `stdout`, if there is one; `code-writer` runs the program this way |

With `by`, it is a verdict from a judge: an Evaluator reached through a `delegate` tool. Two or
more judges can be listed; an empty list is refused. The tools a check reads through must be on the agent's whitelist.
`object` says what is checked: `outcome` (the artifact), `process` (how the agent worked) or
`effects` (what changed in the world).

**improve** ([`sate/improve.py`](../src/sate/improve.py)). Improve fixes errors. A run that is not
accepted, is blocked, or ends in an error is an error, and Runtime writes it down first, whatever
`n` is; so is a regression case that fails. `{n: 1}` turns the improvement loop off: the error
stays written down. `{n: 2, by: ask.tuner}` hands the error to an Evolver once and runs again
under an adopted change. An accepted run goes to no Evolver. What came of each try is written
down against the error, and the error stays open until a fix is adopted. `--fix` hands each open
error to an Evolver once more: the Evolver of the agent where it happened, or the entry agent's.

**The role** ([`satec/`](../src/satec/)) adds no stage. It adds rules and, for two roles, a key:

| Role | Extra key | Rules |
|---|---|---|
| worker | none | owns the artifact |
| orchestrator | `fan_out` | the most assignments of work one run may make in Act (asking its judges and its Evolver is recorded apart and is not an assignment of work); needs a delegate tool; has no act tool; every assignment of work, by task id, must come back accepted, or be retried with the same arguments by one that does, before its own work counts; one that never came back is open |
| evaluator | `calibration` | `{references: {source, name}, min_agreement}`, or `null` (its verdicts are recorded and never count); has no act tool; writes nothing but its record; the references stay out of its reads |
| evolver | none | it is handed an error and its artifact is a proposal (`source`, `name`, `text`, `reason`, and a new `case` with an id no case in the set has); it is compared with the baseline on the regression set, must make the error's case pass, and goes to a human; its case is in Runtime's final check, and the change and the case are adopted as one |

### cases.yaml

```yaml
- id: finds-a-setting
  payload: {question: "How long does the kettle wait for the water to boil before it gives up?"}
  world:
    kettle/settings.py: |
      BOIL_TIMEOUT_S = 240
  expect: {status: accepted}
```

A case has `id`, `payload` and `expect`. Two keys are optional:

- `to` sends the case to an agent other than the entry agent;
- `world` lists files laid over the copy of the world the case runs on.

The case can also script a human's answers (`human`).

`expect` is compared as a part: keys it does not name are not compared, and a key it names must
be there (`note: null` asks for a `note` that is null). It can name the `status`, fields of the
`artifact`, and fields of the `probe`, the record the interface stamps on every run. A run that
ends in anything but `accepted` passes only a case that names that status. A case whose run could
not even start has not passed, whatever it expects. An id is never used twice, and a case in the
set is never replaced.

These cases have to hold on a real model. Runtime selects and runs them, never the agent under
test, both before a change is adopted and whenever someone asks.

## Marks

A mark is a name in braces that is filled in when the text is used.

| Where | Mark | Filled with |
|---|---|---|
| a prompt | `{payload}` | the task's input, as JSON |
| a prompt | `{tools}` | the tools Act may call, with their argument names and, for a file tool, its paths |
| a prompt | `{observations}` | what the tools returned so far in this attempt |
| a prompt | `{feedback}` | what the checks said about the last attempt |
| a prompt or a check | `{source.name}` | the definition `name` in memory source `source`, if the agent reads it |
| a check | `{payload.x}`, `{artifact.x}` | a field of the input or of the candidate |
| a check with `each` | `{item.x}` | a field of the item being checked |
| a `run` tool's `argv` | `{range}` | the value the agent gave for that argument |

A mark that names a source the agent does not read refuses the package. Marks are filled in one
pass: text that was filled in, such as a payload or what a tool returned, is never read for marks
again.

## How `src/` reads a package

```
package.read ─▶ package.check ─▶ package.load ─▶ build file ─▶ System
  the YAML       each part checked   agents in        HURM base,
                 by its own file     the build form   agents, children
```

1. **Read** ([`package.py`](../src/package.py) `read`). It opens the seven kinds of file, refuses
   a folder with any other file or with one missing, and names a file that is not valid YAML. The
   agents come back as a list, each named after its file.
2. **Check** (`check`). Every part is checked by the file that will build it: `memory.check`,
   `human.check`, `runtime.check`, `tooluse.check`, `recreate.check`, `act.check`,
   `evaluate.check`, `improve.check`, the role's `check`. `package.py` itself holds only the rules
   that cross parts: the entry is an agent, a child's folder holds a package, a protected source
   is in nobody's writes. Before any of them reads a value, the shape of every file is checked:
   each value has the type its part declares (`SHAPE` beside each `check`), and a value of the
   wrong type is named by its path (`runtime.yaml.budget[0].warning: a number, not a word`) rather
   than ending the check in a crash. A whole number is never a yes or no. A part whose shape is
   wrong is not read further. Every problem found comes back at once, as one sentence each, and
   the package is refused whole. Only a broken `memory.yaml` or `system.yaml` stops the check
   early, because the other parts refer to them.
3. **Load** (`load`). It moves each agent's four stages under one key and hands the result to a
   build file.
4. **Build**. The three build files differ only in how much they put together:

| Build file | Takes | Adds |
|---|---|---|
| [`build_agent.py`](../src/build_agent.py) | a package with one agent and no child | `hurm_base`: the four supports, each built by its own file from its own YAML. Memory is seeded with the items and every agent's prompt. `agent`: the role and the four stages, joined into one `Agent` with one `Interface` |
| [`build_multi_agents.py`](../src/build_multi_agents.py) | any number of agents, no child | C: one `Contact` for the system, and each `delegate` tool bound to the agent it names |
| [`build_agentic_system.py`](../src/build_agentic_system.py) | any package | each child package built first, by this same function, with its own HURM base on the same world, then bound to the parent's delegate tool. A package that is its own ancestor is refused |

The larger build file takes the smaller packages too, so `build_agentic_system.py` builds any
package.

## What happens in one run

```
Input ─▶ admit ─▶ Create ─▶ Act ⇄ Evaluate ─▶ Output ─▶ Deliver
                    ▲                           │ when improve.n > 1
                    └──── Adopt change ◀─ Improve
```

1. **Admit** ([`interface.py`](../src/interface.py)). The receipt is logged. Until then the work
   was never handed over.
2. **Create** ([`sate/recreate.py`](../src/sate/recreate.py)). Restore what an interrupted run
   owes, refuse a payload without its `requires`, and fix the binding: model and version, seed,
   temperature, the version of each definition read, the budget, the whitelist.
3. **Act** ([`sate/act.py`](../src/sate/act.py)). Read the prompt from memory, fill its marks,
   and call the model. Each tool call goes through the interface, in this order:
   1. A tool off the whitelist is blocked, logged and held for a human.
   2. Arguments that do not fit are refused; nothing runs, and the agent is told.
   3. The call is charged to the budget and runs under its timeout.
   4. A write is noted before it starts and read back after. An interrupted write is not made
      twice: the next run finds the note and reads the state first.

   Act is not offered the judges or the Evolver; those belong to the other stages.
4. **Evaluate** ([`sate/evaluate.py`](../src/sate/evaluate.py)). Run every criterion. A check's
   reads go through the agent's own tools. A judge's rejection counts only after the judge has
   been calibrated on references a human judged ([`satec/evaluator.py`](../src/satec/evaluator.py)).
   The route is one of:
   - **accept**;
   - **revise**: back to Act with the feedback, up to `max_attempts`;
   - **stop**.
5. **Output**. The interface stamps the probe: the model the run was bound to, the tool calls,
   the cost, the checks' result, the time, the error class, a fingerprint of the input, and
   whether anything was delivered. The agent does not report these itself. Every way a run can end
   (accepted, not accepted, blocked, error, stopped) ends in an Output with a probe.
6. **Improve and Adopt change** ([`sate/improve.py`](../src/sate/improve.py)), when the Output is
   an error. Runtime writes the error down (`errors.jsonl` in the state folder). When `n > 1`, the
   Evolver gets the error and the checks that failed, and proposes a change to one definition
   with a case. Runtime runs the regression set with and without the change, on copies. The
   change must fix the error and break nothing: the error's case fails without it and passes
   with it, whether that is the regression case that failed or the case the proposal brings (an
   error from a run has no case, so its fix brings one). Runtime then reruns the regression set
   with the change (the final check). A case that passed with the change in the comparison and
   fails with it now gives no one answer: it is written down as an error of its own (`unstable`),
   named in the report, and does not count against the change. A case that fails both times does.
   A human approves the change, it is written as a new version, and the next Create binds it.
   Each try is written down against the error (`fixes.jsonl`).
7. **Deliver**. An accepted run is written back to the sources in the agent's `writes`: the
   artifact to a `state` source for the next run, and an account to a `log` source for a human.

A delegate call is the same run one level down. The child gets its own receipt, budget and
timeout. What it spends is charged to the caller, and the caller sees only the child's Output.

## Worlds, cases and recorded replies

- **The world** is the folder a system works on: `--world DIR`, or an empty folder in the state
  directory by default. A run acts on it. A regression case never does: it runs on a copy, with
  the case's `world` files laid over it.
- **Live.** `--run JSON` gives one task, and `--regress --live` runs the cases on the models in
  `runtime.yaml`. Both need the `claude` command line, signed in. What they spend is charged to
  the package's budget.
- **Offline.** `--regress --replies FILE` runs the cases on recorded replies, by case id. A
  judge's calibration reads its replies from the same file, by reference id. The tests run this
  way. Their replies were recorded from live runs, and the release examples were recorded on a
  small git repository that [`tests/fixtures/worlds/kettle.py`](../tests/fixtures/worlds/kettle.py)
  makes with fixed commit ids.
- **State.** A question for a human is a file under `human/` in the state folder (`--state`), and
  the answer is a file beside it. Runs, logs and memory versions are under the same folder.
- **Errors.** Every error, from a run or a regression case, is written down in the state folder.
  `--errors` lists the ones still open, and the pull request or issue each waits on. `--fix`
  first reads what the human decided on those (merged, closed), then hands each error that waits
  for nobody to its Evolver once; errors alike (same agent, status and first failure) wait for
  the first. With `--regress --live --fix`, the cases run, the failures are written down, and
  each goes to be fixed; every fix still waits for a human.

The exit codes:

| Code | Meaning |
|---|---|
| 0 | the run was accepted, or every case passed |
| 1 | a case failed |
| 2 | the run was not accepted |
| 3 | the package was refused |

## Writing your own

1. Copy [`projects/template`](../projects/template/). Every line in it carries a comment.
2. Rename it in `system.yaml`. Write the agent's prompt and its checks in `agents/agent.yaml`.
3. Add the tools it needs to `tooluse.yaml` and their names to the agent's `recreate.tools`.
4. Write at least one case the system must pass, in `cases.yaml`.
5. Run it:

```bash
python3 src/build_agent.py path/to/my-system                                  # check it and show what was built
python3 src/build_agent.py path/to/my-system --world DIR --run '{"task": "..."}'
python3 src/build_agent.py path/to/my-system --regress --live
```

To add an agent, add a file under `agents/` and a `delegate` tool that reaches it. To use another
system, name its package under `systems` and give it a `delegate` tool with a `budget`. The build
file to use is the smallest one that takes the package: `build_agent.py` for one agent,
`build_multi_agents.py` for several, `build_agentic_system.py` once there is a child.

## What a package cannot do

- **Reach the network.** No tool kind does that yet.
- **Run its own code.** A `run` tool runs a command, with the user's rights. Its arguments are
  checked; what the command does is not.
- **Run assignments side by side.** They run one after another.
- **Sandbox.** The whitelist and the paths are enforced by the interface, not by the operating
  system.
