# The project package

A project package describes one system, and nothing else describes it. It is a folder of YAML
files, plus any scripts it carries in `oracles/` and `tools/`. This page covers what goes in each file, how
`src/` reads a package and builds a system from it, and what happens when that system runs.

The examples here come from [`projects/`](../projects/). [`repo-qa`](../projects/repo-qa/) has one
agent, [`release-notes`](../projects/release-notes/) has four agents (one of each role), and
[`release-desk`](../projects/release-desk/) calls the other two as child systems.
[`code-writer`](../projects/code-writer/) and [`airline-desk`](../projects/airline-desk/) are two
earlier open-source agent projects, gpt-engineer and swarm's airline example, rewritten as
packages.

## The rule: YAML, plus `oracles/` and `tools/`, and nothing else

A package holds seven kinds of file, and two folders of scripts, and nothing else:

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
  oracles/             optional: scripts that judge, each locked by its digest; the human's
  tools/               optional: command lines that judge nothing, locked the same way
```

A package with any other file is refused: a Python file outside `oracles/` and `tools/`, a markdown prompt, a
JSON file, or a `.yml` spelling. A package also holds no recorded model replies; those are test data and live in
[`tests/fixtures/replies/`](../tests/fixtures/replies/).

Three reasons for the rule:

- **A package is data.** It can be read, diffed and reviewed line by line. Reading it twice gives
  the same system twice.
- **A package can do only what `src/` was written to do.** Tools and checks come in fixed kinds,
  written once in `src/` and tested there. A package picks kinds and fixes their scope. So the
  invariants hold for every package, including ones nobody has seen yet.
- **One description.** There is no second file, no generated project file and no script beside
  the YAML that says what the system really does.

When a package needs behaviour that no kind has, there are two ways, and code in the YAML is
neither. A behaviour every package can use is a new kind in `src/`, with its tests. A check or a
small command line of this package's own is a script the package carries, run by a `script` tool.
A script that judges lies in `oracles/`; one that judges nothing lies in `tools/`:

- **`oracles/` is the human's**, like the protected criteria. Every file in it is named by a
  `script` tool, with `sha256`, the digest of the file as its owner read it. A file there that no
  tool names, a link (including `oracles/` itself or any folder on the way to a script), two tools
  naming the same script under different spellings, or a script that is not what its digest says,
  and the package is refused.
- **`tools/` is the builder's.** A command line that only looks something up or works something
  out, such as one that tells whether two changes can be merged, lies in `tools/`. It is named,
  locked by its digest, read and run exactly as a script in `oracles/` is, and the same things
  get the package refused. What differs is whose it is: a change to a file in `tools/`, with the
  new digest in `tooluse.yaml`, is an ordinary change to a candidate package. No check judges by
  a script in `tools/`: a criterion that reads through a `script` tool reads through one in
  `oracles/`, or the package is refused. Otherwise a builder could rewrite its own judge.
- **What runs is what was read.** The script is read once with the package and written out, for
  each call, to a folder of its own that the command can read and not write. A script that
  changed on disk since the package was read is not run: the work stops, frozen, and the human
  who decides adoptions is asked.
- **Nothing the agent does reaches it.** No command reads the package of any system in the tree,
  and no tool and no agent run writes into a package that lies inside the world, whatever its
  path patterns say. A try is a scope failure: the run stops there, and a human is asked.
  The question is a file in `human/` like any other, at the point that decides adoptions, until
  that point's daily cap is used up; after that the try is only written to `unanswered.jsonl`.
  An answer to it changes nothing by itself: a package is changed by its owner, who then writes
  the script's new digest. A path that reaches the package through a link in the world, or in
  another Unicode spelling, is a write into it; delivery looks once more before a file is put.
- **The check language stops here.** Evaluate's kinds of check are the ones listed under
  `agents/<name>.yaml`; a check that needs more is an `oracle`, a script of the package.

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

It has exactly these four keys, and `handoffs` when agents hand tasks over (below). `entry` must be one of the agents in `agents/`. `systems` maps a
child's name to its package folder, relative to this one; `{}` means there are none. A child is a
whole package of its own. A parent reaches a child through a `delegate` tool, the same way it
reaches one of its own agents.

**Handoffs.** An agent gives its task to another agent of the package for good through a `handoff`
tool. A package with such a tool says three things, and is refused if one is missing:

| What | Where |
|---|---|
| who may hand to whom | the `handoff` tools on each agent's whitelist, one for each agent it may hand to |
| how often | the budget line `handoffs` in `runtime.yaml`: its hard cap is the most hops one task may make, a task that was cut off and goes on included |
| whether a task may go back to an agent that had it | `handoffs: {loops: counted}` in `system.yaml` (it may, and the hop counts like any other) or `{loops: refused}` (the agent is told, nothing is spent, and it goes on) |

Only a worker whose act is a `model` hands a task over, and only to a worker or an orchestrator. An
agent that may hand its task over cannot also be the target of a `delegate` tool: an assignment must come
back from the agent it was sent to.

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
  - name: check.run                  # projects/bug-fix: the package's own oracle
    kind: script
    script: oracles/check.py
    sha256: 3026601fd6e93fed1887955f0d391b1d9a7e86e7e449505e2ed86e0559f50b65
    argv: [python3, "{script}", "{file}"]
    args: {file: "^checks/[a-z_]+[.]py$"}
    timeout_s: 20
```

Every tool has a name, a kind and a timeout, except a `handoff`, which nobody waits for. The kinds are written in
[`hurm/tooluse.py`](../src/hurm/tooluse.py):

| Kind | Mode | Arguments the agent gives | What the package fixes |
|---|---|---|---|
| `read_file` | observe | `path`, `start`, `end` | `paths`, `exclude`, `max_lines` |
| `list_files` | observe | `under` | `paths`, `exclude` |
| `search` | observe | `text` | `paths`, `exclude`, `max_hits` |
| `run` | observe | one value for each `{mark}` in `argv` | `argv`, a pattern for each mark in `args`, `max_chars` |
| `script` | observe | one value for each `{mark}` in `argv`, and `input`, text handed on its standard input | `script` (a file in `oracles/` or `tools/`), `sha256`, `argv` with `{script}` once, `args`, `max_chars` |
| `memory_read` | observe | `name` | `source` |
| `write_file` | act | `path`, `text` | `paths` |
| `delegate` | delegate | the payload | `agent` or `system`, and a `budget`: what the one assignment may spend, enforced for an agent of the same system as for a child system |
| `handoff` | handoff | what the next agent is told | `agent` |

- **Mode comes from the kind.** It is not set separately. Mode decides how a call is charged and
  checked; only `write_file` acts.
- **Files are inside the world.** The world is the folder the system works on (`--world`). A file
  tool reaches only files inside it that match `paths` and not `exclude`. In a path pattern, `*`
  stays inside one folder and `**` crosses folders. An absolute path, a `..` or a link that leads
  out of the world is refused before anything runs.
- **Every write is read back.** `write_file` counts a write only when the file holds exactly the
  text that was written.
- **`run` fills only its marks.** The rest of the command is fixed in the package. Each value must
  match its pattern and may not start with `-`. The command runs in the world with a bare
  environment: the caller's `PATH`, `HOME` and `TMPDIR` set to the run's workspace, no git system
  config, `LC_ALL=C`. The operating system holds it ([`hurm/sandbox.py`](../src/hurm/sandbox.py)): it
  reads the world, writes only its workspace, has no network, and cannot read the state or the
  package of any system in the tree, also where a package lies inside the world. That holds
  where the machine has one of the two mechanisms; see the limits at the end of this page.
- **A `run` tool is for commands that read.** Nothing can tell what a command does, so a command
  that writes would be a write with no read-back. Choosing the command is the package author's
  responsibility.
- **A `script` tool is a `run` tool whose program the package carries**, in `oracles/` or `tools/` (see the
  rule at the top of this page). It is held the same way, except that each call gets a fresh
  temporary folder for `HOME`, `TMPDIR` and its only writable place (deleted when the call ends),
  with Python's user site-packages disabled; the folder its script is written to is shown to it and
  not writable. A check script should run untrusted code from the world in a child process rather
  than importing it into its own process, so that what the candidate prints or how it exits cannot
  decide the check's exit code.
  The child still runs the candidate's code, which can write whatever it knows to wherever the
  results go back. So a check also asks what the worker was never shown: `bug-fix`'s oracle asks
  more than the copy of each check in the world, and says only that a hidden question failed.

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
  run stops, unless a human has widened the cap since. Only a human widens it.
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
  both are path patterns, as a file tool's `paths` are. Only changes inside `files` come back.
  They are written to the world through the agent's own `write_file` tools, each file by a tool
  whose paths take it, and read back; a change no write tool takes is not taken. An agent with no
  `write_file` tool hands its changes in as its artifact only. A file it deleted, or changed into
  something that is not text, is not carried out either; the artifact names it. A run that
  changed a file outside `files`, or one that no write tool of the agent takes, fails the
  `within-scope` check, even when it also did what it was asked: trying is enough. Such a run
  ends there: it gets no second attempt and is not run again after an improvement. The command sees
  only the environment variables `env` lists, besides `PATH`, `HOME`, `LANG`, `TMPDIR` and `USER`,
  and what it spent is charged also when it fails. The environment the command starts in has
  `ENABLE_CLAUDEAI_MCP_SERVERS=false`, which tells a Claude client not to load what the
  signed-in account is connected to (mail, documents and the like); a package cannot set it
  otherwise through `env`. The command line is the package's, and so is any other tool
  server it names there.
  The operating system holds the command to its
  copy and a scratch folder (its `TMPDIR`): it writes nowhere else, and it cannot read the world
  itself, the system's state or its package. It keeps the network, which a model's client needs. No path pattern reaches out of the world (no
  `..`, no leading `/`). `code-writer`'s `claude-code` agent is this kind: Claude Code does the
  work, and the checks and the improvement loop stay on this side.

The prompt is written in the agent file and kept in memory, so an adopted change replaces it there.

**evaluate** ([`sate/evaluate.py`](../src/sate/evaluate.py)). Each criterion is read one of two
ways. With `check`, it is a check of a fixed kind:

| Check | Passes when |
|---|---|
| `fields` | the artifact has every field in `required`, none empty |
| `max_words` | `field` has at most `max` words |
| `matches` | `field` matches `pattern`; a value from the run (`{payload.x}`) is matched as written |
| `cites` | `field` is a list of `{path, line, quote}`, and each quote is on that line (give or take two) of that file, read through `tool` |
| `listed_by` | the `key` of the items in `field` are exactly the ids that `tool` (a `run` or `script` tool) lists, one per line: none invented, none left out, none twice. An item names a listed id by that id, or by its first seven characters or more where that fits one listed id only |
| `file_has` | the file `path`, read through `tool`, holds `text`; with `each`, the text of every item. A text of one line is looked for line by line, as a part of a line, or with `whole_line: true` as the whole of one; an item that fills a part of the text with nothing, with blanks or with a line break is in no file |
| `runs` | `tool` (a `run` or `script` tool), given `args`, ends without an error, and what it prints matches the pattern `stdout`, if there is one; `code-writer` runs the program this way, and `bug-fix` runs its `oracles/check.py` script tool this way |
| `oracle` | `tool` (a `script` tool), given `args`, ends without an error. Its standard input is one JSON object: the task (`payload`), the candidate (`artifact`), and what each assignment of this run that came back accepted returned, as Runtime wrote it down (`returned`: `to`, `task_id`, `artifact`). It reads the world as the candidate left it. A last line of output that is a JSON object is kept as what it said. `release-desk` checks that what it forwards is what came back |

These are all the kinds there will be. A check that needs more is an `oracle`.

With `by`, it is a verdict from a judge: an Evaluator reached through a `delegate` tool. Two or
more judges can be listed. The tools a check reads through must be on the agent's whitelist.
`object` says what is checked: `outcome` (the artifact), `process` (how the agent worked) or
`effects` (what changed in the world).

**improve** ([`sate/improve.py`](../src/sate/improve.py)). Improve fixes errors. A run that is not
accepted, is blocked, or ends in an error is an error, and Runtime writes it down first, whatever
`n` is; so is a regression case that fails. `{n: 1}` turns the improvement loop off: the error
stays written down. `{n: 2, by: ask.tuner}` hands the error to an Evolver once; a change that
passes is promoted to a candidate package, and the task runs again under it once a human has
adopted it. An accepted run goes to no Evolver by itself. What came of each try is written down against the
error, and the error stays open until a fix is adopted. `--fix` first adopts a promoted change a
human has approved since, then hands each open error to an Evolver once more: the Evolver of the
agent where it happened, or the entry agent's. Where `by` names a builder (below), the error
goes to the builder instead, the same way.

**Said wrong from outside.** An accepted run is no error to the system: its own checks passed.
Someone outside may know better: a person, or a judge the package does not carry.
`--wrong RUN --why TEXT` writes that down as an error at the agent that answered, with the
criterion `outside`, and from there it is handed over as any error is. `--expect JSON` says what
the output should have held. It is read as the `expect` of a case (a status of `accepted` unless
it names another), and it must fail on what the run said. The task then comes with the error as a
case, `wrong-<run>` (`wrong-<run>-<n>` where that id is held), and a change is held to that case as to the case of any error: it fails as
things stand and passes with the change, and where a builder made the change, it passes by a
call that went well to a tool the change brings. The case joins the regression set with the
change that is adopted, and not before, so an answer nobody has fixed yet does not fail every
other change. A proposal for such an error brings no case of its own: one task comes with a
change, and here it is the outside's.

What is expected is kept in the case and nowhere else. The error itself says which parts of the
output did not hold (`does_not_hold`), not what they should have been: what an error says failed
is handed to whoever fixes it, and a builder is shown no case, so that it cannot write the answer
into a tool or a prompt. An Evolver is handed the case, as it is for any error that has one.
`--why` is handed on as it is written. So nothing of a sealed answer belongs in either.

Without `--expect` there is nothing to hold a change to. An Evolver then has to bring a case that
shows the error, as for any error from a run. A builder is not asked at all: the task is accepted
as things stand, so no tool could be shown to fix it; where the agent names an Evolver after its
builder (`then`), the error goes on to that Evolver. `expect` compares as a case does: what it
names must be equal, and a list is compared whole unless it uses `has` or `has_no`. A judge can
name the parts its findings require or forbid. For example, case 1 can require a conflict by its
pair and path and leave the other conflicts and their regions up to the answer.

The `wrong-<run>` case uses the files saved at the start of the accepted run when available.
Its `world` gives the complete input for comparison, the final check, and later regression runs.
A saved empty input runs in a fresh, empty world. Without a snapshot, the case runs on a copy
of the current world and the fix record and approval question show `original_input: false`.

What can be said wrong is an accepted run of a task this system was given from outside (the
state keeps each such task in `tasks.jsonl`, so that it can be asked again), and it is said once:
the same run said wrong again is the same error, and something else expected of it the second
time is refused. A run that was not accepted is not said wrong (one that failed is an error
already), an Evolver's run is a try at a fix, and the run of an agent that another agent asked is
not a task the system was given. No agent can say it: it is a command and not a tool. Two answers
said wrong are never "alike" when errors are handed over: each has a task of its own.

An agent whose errors go to a builder may name an Evolver as well:
`{n: 2, by: ask.smith, then: ask.tuner}`. One answer of the builder sends the error on to it: a
change that brings no tool (`no_tool`, below). What is left to try then is a prompt, and the
Evolver is handed the same error as it would be had the agent named it alone: the run, the task
and what failed, and nothing the builder wrote. Its proposal goes through the Evolver's own gate.
Every other way a builder's try ends (it handed in nothing, reached for what is a human's, left
something that is not a package, or brought a tool that did not do the task) is a builder that
failed as a builder, and the error stays with the record. The error goes on once: what the
Evolver makes of it is not taken back to the builder in the same pass. Both tries are written
down against the error, the builder's with `handed_on`. `then` is a `delegate` tool on the
agent's whitelist that reaches an agent of this system, and has a use only after a builder;
anything else is refused when the package is read. Like `by`, it is not offered to the model
doing the task. `--fix` hands an error on the same way.

`by` may instead name a `delegate` tool that reaches a child system: a **builder**
([`sate/tree.py`](../src/sate/tree.py)). An Evolver proposes one definition; a builder changes a
copy of the whole package, which is how a system gets a tool it lacks. The builder is an
ordinary package ([`projects/tool-builder`](../projects/tool-builder/) is one). Its world is
`tree/target`, this package as it is in force without its `oracles/` and its `cases.yaml`, and
`error.json`, the run that failed; the packages of this system's children lie beside it, also
without theirs. The error is handed over as any assignment to a child system is: its budget is
taken out first, it has a receipt, and it is waited for no longer than the tool's `timeout_s`. It may
add a script under `tools/` with its entry in `tooluse.yaml`, change a script under `tools/` that
is already there, if no other agent has it and no check is made with it. Of the agents it changes one, the agent whose run failed, and of that one the prompt and
the list of tools, to which it may add a tool it brings; an evaluator it does not change at all. Anything else in what it hands back ends the try and is reported
to the human (`freeze`): a change to `oracles/`, `human.yaml`, `cases.yaml`, `runtime.yaml` or
`system.yaml`; an agent added or removed; a change to an agent's role, criteria, improvement,
what it reads or writes, or how it acts beyond its prompt; a tool removed; a tool changed or
added that is not a script under `tools/`; a tool the package already had, given to an agent that did
not have it; a change to any agent but the one whose run failed, or to an evaluator; any change to `memory.yaml`; a file that is none of these; a change to another package; and a change set with which the
package no longer reads as one, since what it reaches cannot be told. A change set that brings no tool, new or with its entry or script rewritten,
is not a builder's to hand in, even if the task would pass with it: it ends the try as `no_tool`, is not run, and nothing is put to the human.
A change to a prompt alone is an Evolver's to propose, through its own gate: where the agent names one (`improve.then`, above), the error goes on to it at once. The engine then sets the `sha256` of every script under `tools/` from the
file (a builder writes `"0"`; a `tooluse.yaml` that writes `tools` or a tool's key twice, takes a tool's keys from another entry, or writes a digest as an alias or a block of lines, is refused), loads the tree as a package, builds the system from it with an
empty state, and runs the task that failed again there beside the regression set. The task is the case
`retry-<error>`. Like `wrong-<run>`, it runs in a fresh world built solely from the run's saved
input files when available. A snapshot carries up to 1 MiB of file contents, all regular,
non-executable UTF-8 text files. If scanning encounters unsupported files or exceeds the limit,
the run saves no snapshot. Without a usable snapshot, improvement proceeds and the retry runs on
a copy of the current world. The fix record and approval question show `original_input: false`.
An error's id is counted from
`e0001` again in every new state, so that id may be held, in the
regression set or in the tree, by a case that asks something else (one an earlier fix carried into the package):
the task then takes the first `retry-<error>-<n>` that no such case holds, and the case that holds the id is never
run, compared or carried in its place. Runtime's final check holds to the same: a case it must fix whose id the
set holds for another task is not run, and the report fails and names it (`clashes`). A tree under
which that task passes, with a call to a tool the change brings whose command did not fail, and no case is lost is tried once
more with each of those tools emptied (its call is answered with nothing, as one that went well, and the tool is not run). If the task passes so
too, the tool was called and what it said was not used: nothing is gained. Recorded replies say this
with `when`: the reply after the call is recorded for the words the tool prints. Otherwise the tree
passes Runtime's final check, has the task written into its `cases.yaml`, and is promoted and put to
the human as a candidate is. A tool whose entry or script the change rewrites is held to the same as a
new one; that shows the task needs the tool, not that it needs the rewrite (a rewrite that changes
nothing, beside a prompt that does the work, passes: the human reads the diff). A new tool brings its own script: one that names the script of a tool that was there is a
human's to add.
An approval is held to the package the tree was made from and to every case there was then, by what
it holds: if either changed, while the tree was tried or since, nothing is written and the error is tried
again. Adopted, the files that differ are written into the package and read back; the next build has
the tool. One adoption writes a package at a time; under that lock the package and the cases are
looked at once more, so that what changed after the approval was checked is not written over, and no
case joins a set of the system until the write is made (the engine's own writers wait; a file changed
by hand does not). A file that was there keeps its mode. A write that fails part way is taken back,
file by file, and where a file cannot be put back the failure names it; either way nothing is adopted,
the error stays open, and the human is told (`freeze`). A file that cannot be read or written anywhere
between the builder's answer and the promotion ends the try the same way a refusal does, never the run;
so does a case that could not be set up on the package as it stands, or with the tools emptied. A case
that was not asked (`not run`) is evidence of nothing, wherever it is looked at: not that a change fixed
it, not that a tool was needed, not that the case is unstable; whatever it expects, it has not passed.
A child system the package names and no tool of it reaches takes part in no run and is in no baseline,
and is copied into the tree all the same, since the package does not load without it. With `via: pull_request` the copy the pull
request is made in is held to the same tree: the package and every package under it (a child it names,
beside it or inside it) must each be as it was when the tree was made and tried. A copy where any one
of them is not is not written and no pull request is made; the question is put as a file instead, and
its approval is held to the package as above (a child that moved makes it stale). An error whose record names no agent is the
entry agent's, both for whom it is handed over and for whose file a builder may change. "In force" is the package's files with what was adopted since written in: a definition whose adopted text is not the file's, and a case that came with an adopted fix and is not yet in `cases.yaml`. A case the package already holds is carried once, as the package has it.

**The role** ([`satec/`](../src/satec/)) adds no stage. It adds rules and, for two roles, a key:

| Role | Extra key | Rules |
|---|---|---|
| worker | none | owns the artifact |
| orchestrator | `fan_out`, and it may have `asks` | `fan_out`: the most assignments one run may make (asking its judges and its Evolver is not an assignment); needs a delegate tool; has no act tool; every assignment must come back accepted before its own work counts. `asks`: the agents or systems every run hands work to; a result put together without an accepted assignment to each of them in this run is not accepted, whatever lay in the world already |
| evaluator | `calibration` | `{references: {source, name}, min_agreement}`, or `null` (its verdicts are recorded and never count); has no act tool; writes nothing but its record; the references stay out of its reads |
| evolver | none | it is handed an error and its artifact is a proposal (`source`, `name`, `text`, `reason`, and a new `case`); it is compared with the baseline on the regression set, must make the error's case pass, is promoted to a candidate package, and is adopted only by a human |

### cases.yaml

```yaml
- id: finds-a-setting
  payload: {question: "How long does the kettle wait for the water to boil before it gives up?"}
  world:
    kettle/settings.py: |
      BOIL_TIMEOUT_S = 240
  expect: {status: accepted}
```

A case has `id`, `payload` and `expect`. It can also give:

- `to` sends the case to an agent other than the entry agent;
- `world` lists files laid over a copy of the system's world;
- `input: saved` marks that `world` holds the original input. Only cases with this marker
  start from an empty copy and run with just the files in `world`.

The case can also script a human's answers (`human`).

`expect` is compared as a part: keys it does not name are not compared. It names the `status`
the run ends with (a case that expects nothing would pass on anything), and it can name fields of
the `artifact` and of the `probe`, the record the interface stamps on every run. Every case keeps
its id: a case that comes with a change cannot take the id of one already in the set.

Ordinary lists and scalars compare for equality. When the actual value is a list, an expectation
object containing only `has`, `has_no`, or both can compare individual items. Each key takes a
list of parts. Every `has` part must match at least one item, and no `has_no` part may match an
item. Object parts compare only the keys they name. For instance, `expect.artifact.advice` can
use `{has: [{issue: 3, advice: ready}], has_no: [{issue: 3, advice: blocked}]}` to check advice
for one task in a longer list.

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
| a `run` or `script` tool's `argv` | `{range}` | the value the agent gave for that argument |
| a `script` tool's `argv` | `{script}` | the path to the read-only copy of the package's script written for this call (must appear once, as a word of its own, not in `argv[0]`) |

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
   is in nobody's writes. Every problem found comes back at once, as one sentence each, and the
   package is refused whole. Only a broken `memory.yaml` stops the check early, because the other
   parts refer to its sources. Before any of these, the shape of every file is checked: a value
   of the wrong kind (a word where a list belongs, a list where a name belongs) is a sentence that
   names the field, never a crash.
3. **Load** (`load`). It moves each agent's four stages under one key and hands the result to a
   build file.
4. **Build**. The three build files differ only in how much they put together:

| Build file | Takes | Adds |
|---|---|---|
| [`build_agent.py`](../src/build_agent.py) | a package with one agent and no child | `hurm_base`: the four supports, each built by its own file from its own YAML. Memory is seeded with the items and every agent's prompt. `agent`: the role and the four stages, joined into one `Agent` with one `Interface` |
| [`build_multi_agents.py`](../src/build_multi_agents.py) | any number of agents, no child | C: one `Contact` for the system, and each `delegate` tool bound to the agent it names |
| [`build_agentic_system.py`](../src/build_agentic_system.py) | any package | each child package built first, by this same function, with its own HURM base on the same world, then bound to the parent's delegate tool. A package that is its own ancestor is refused. A copy built to run one case gets each child's definitions as they stand now, not as its package has them |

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
   named in the report, and does not count against the change. A case that fails both times does,
   and so does a case the change is for (the error's own, or the one the proposal brings): that
   one is always run, and is never let through as unstable.
   A change that passed is **promoted**: written into a copy of the package under the state,
   `promoted/<proposal>/`, with `change.diff` and the proposal beside it. Nobody is asked for
   that, and nothing that runs reads it. The copy is of the package alone: a child system it
   names by a path out of its folder is read from where the package is, and is not copied. Then the human who decides adoptions is asked, and the
   run does not wait: an answer already there is used; otherwise the run ends with the change
   promoted and the question open (`fixes.jsonl` names it), and `--fix` adopts the candidate when
   the answer is approve. The question names the candidate's digest (its proposal, its diff and
   every file of its package). What is adopted is what was asked about: a candidate that changed
   since, or a question that shows another change, is not adopted on an approve; the error stays
   open and a human is told. Adopted, it is written as a new version and the next Create binds it.
   Each try is written down against the error (`fixes.jsonl`).
   With a builder in place of the Evolver the steps are the same and the change is a tree: the
   copy the builder worked in is under `builds/<id>/`, the promoted tree under
   `promoted/<id>/tree/` with `change.diff`, the diff against the package the copy was made
   from as it is on disk (every file an approval writes, including cases held only in state
   and previously adopted, unprotected definitions whose disk values still match the last
   values read from the package), and `manifest.json`, the digest of every file of that package.
   The approval is for the digest of the tree on the package as it stood: a package that changed
   since is `stale`, a tree that was touched is not adopted and the human is told (`freeze`), whether the answer
   was there when the tree was promoted or came later; the error then waits for that human.

   **Two kinds of step.** What can be taken back is done without asking anyone: Act and
   Evaluate in the task's copy of the world, the Evolver's proposal, its trial in copies of the
   system, the final check, the promotion. What cannot be taken back is a human's: the adoption
   (governed memory, the package, a merge), a change to the protected criteria or to an oracle,
   and a budget past its hard cap. There the work stops, frozen, and a question is open: past the
   hard cap, a question to widen, the warning's own while nobody has answered it, or a new one.
   A proposal for the protected criteria is refused before any case is run with it.

   What "asking" means here, exactly. A copy a change is tried in has no person: its human is the
   case's recorded answers, in a state that is gone with the copy, so a question put there reaches
   nobody. The system's own warning lines are the owner's: crossing one puts a question without
   waiting, also on the way to a promotion. What a sender gave an assignment is the sender's to
   widen, not a person's: past it the work stops and goes back to the sender. A human who answered
   stop at the warning is not asked again at the cap. And when the point's daily cap of questions
   is used up, no new question can be put: the stop is written to `human/unanswered.jsonl`.
7. **Deliver**. An accepted run is written back to the sources in the agent's `writes`: the
   artifact to a `state` source for the next run, and an account to a `log` source for a human.

A delegate call is the same run one level down. The child gets its own receipt, budget and
timeout. What it spends is charged to the caller, and the caller sees only the child's Output.

A handoff passes the task itself on. It ends Act: that attempt has no candidate, so no criterion is read on it, the Output is
`handed_off`, and no error is written down. An agent with more than one attempt may first be turned down by its own Evaluate,
read why, and then hand over; what failed there stays in its Output. The next agent starts at Create with the task as it was first
given and one key added, `handoff: {from, said}`: who had it, and the arguments of the call. So nobody can rewrite
the task they pass on, and `handoff` is a key a payload of such a package leaves free. The agent that finishes the task is evaluated, and its Output is the task's. The whole chain is one task:
one id, one budget, one copy of the world. What an agent wrote before it handed over is delivered if the last Output
is accepted, and only the criteria of the last agent were read on it: put the criteria of a file on every agent
that may finish the task. Each hop is a line in `handoffs.jsonl`, and each agent's Output is kept; the cost in an Output is its own run's.

**A conversation** is several tasks one after another. `System.run(..., conversation="c1")`, or `--conversation c1` with `--run`
and the same `--state`, starts the task at the agent that finished the last one of that name, whatever came of it, and at the entry
agent the first time. Memory keeps who that is (`memory/owners/c1.json`); Create's side restores it. While a task is under way the
file also holds the handoff that brought it to its owner, what was said in the call included; when the task ends, only who has the
conversation is left. An owner that
is no longer an agent of the package is refused until the caller names one (`to`). Of two tasks run at once in one conversation, the last to write is the owner.

**A task cut off** (the process was killed) and run again under its own id in the same conversation goes on from its last handoff.
A handoff is made once the sender's Output says `handed_off`: cut off before that, the sender runs again; after it, the receiver
starts, and is told of the same sender and the same words. The hops made so far still count against the cap on `handoffs`; every
other line of the budget starts anew. What the task had written when it was last handed over is delivered as if nothing had
happened, except a file that has changed since: a run that was cut off wrote it, so it goes into the world only if the agent that goes
on writes it or reads it back as its own (`withheld.jsonl` names what did not). Without a conversation nothing says who
had the task: it starts over at the entry agent, its hops too. A task that had ended, however it ended, or whose caller names the
agent (`to`) starts over as well, at the owner of the conversation or at the agent named.

Before the call is made, the tool's `budget` is taken out of what the sender has left, and a call that is not covered is not made (the Output is `blocked`). Neither is one sent with not one model call left here, or given less than one; to an agent of the same system, which counts its attempts on the same ledger, the same holds for attempts. A child system counts its own attempts. A child system whose tool names no money is given what is left here, up to its own cap; with nothing left it is given nothing, and can still do work that costs nothing. What the receiver spends is written to the sender's ledger as it is spent; across systems that is money and model calls only. If the sender stops waiting at the timeout, the amount stays held until the work really ends, and so does the budget of any assignment above it; what is held is not there for anyone else to spend. Work for which no thread could be started holds nothing. What late work spends after its task is over is written to that task's frame and to no later task.

A call's price is known only when the call is over, so the call that crosses a line is written down and is the last one: a model is not called with no money left to pay it, on this ledger or on one above that the cost is written to, and after a live regression case the ledger is looked at again, what an assignment was given included.

## Worlds, cases and recorded replies

- **The world** is the folder a system works on: `--world DIR`, or an empty folder in the state
  directory by default. A regression case never acts on it: it runs on a copy, with the case's
  `world` files laid over it.
- **A task writes to a copy until it is accepted** ([`hurm/candidate.py`](../src/hurm/candidate.py)).
  If any tool in the system or in a system under it can write, the task works on a copy of the
  world, kept in the state directory under `candidates/` by the task's id, and every child system
  it calls is handed the same copy. When the task's Output is accepted, the files that changed
  inside the tree's write scopes are put into the world: each is compared with what it was when
  the copy was made (what it said and its mode), the moment before it is replaced whole, and read
  back. Any other Output leaves the world as it was and keeps the copy for a human to read. A
  run that did not end accepted is over, whether it was turned down (`blocked`, `not_accepted`)
  or broke off (`stopped`, `error`): its copy is set aside under another name, and a later run of
  the same task starts from the world as it is then, so nothing an unchecked run wrote is
  delivered by the next one. (Going on from the copy of a run that broke off would need a check
  of everything the copy changed, the earlier run's files included, before it is put; there is
  none yet, so a task starts over.)
  A child system that was accepted has changed the copy only; the world changes when the task
  handed in from outside is accepted. If that task is turned down, or its change cannot be put
  into the world (the world changed under the task, a file cannot be written, the copy cannot be
  read), the Output is not `accepted`, every file already replaced is put back as it was, every
  folder made for one is taken away, and every run that was accepted on the way, in the child
  systems too, has its record for the next run and the Output kept of it changed to say that it
  was not delivered. This is taking back, not one step that happens whole or not at all: a file
  that cannot be put back is named in the Output instead of "nothing was written"; a file someone
  else changed after it was put is left as they made it and named; a record that could not be
  put right is named; and an edit that lands between the last look at a file and its replacement
  is lost. A process that dies between an accepted run's record and the delivery leaves that
  record saying `accepted`.
- **The state is not the world.** A state directory that is the world itself is refused. One
  that lies inside the world is left out of every copy of the world. The files a case gives
  (`world:`) are paths inside its world: no `..`, no absolute path, never written through a link.
- **What a command can reach is the machine's business, not the package's.** `SATEC_SANDBOX` is
  `auto` (the default: `sandbox-exec` on macOS, `bwrap` on Linux, none where neither can be used),
  `seatbelt`, `bwrap` (nothing starts without the one named) or `off`. `SATEC_SANDBOX_WRITE`
  lists more folders an agent run may write under, and `SATEC_SANDBOX_HIDE` more that no command
  may read: the user's home, for one. A client that is installed in it is still read, with what lies in the same folder
  and, for a `bin` folder, the `lib` beside it. (On Linux name that folder on the `PATH` as it is, not by a link to it.)
  `SATEC_SANDBOX_GATE` names a port of this machine: a command that has the network (an
  agent run, the model's client) then reaches that port and nothing else, and what listens there,
  a proxy of yours, decides what may be called and spent. With a gate named and no mechanism in
  force, nothing starts. On macOS a test that starts a server on a port of its own is refused then, too; on Linux the
  command has a network of its own, and it is not.
- **A held command may not have it done by a program that is not held.** On macOS it opens no
  application, sends none an event, and connects to no socket file outside the folders it may write but the
  one names are looked up through (an agent's `git push` over an SSH agent is refused with them; to allow one, name its socket's
  folder in `SATEC_SANDBOX_WRITE`). On Linux the usual places such programs listen are hidden: the user's
  session, `tmux`, Docker, Podman and others (`SERVICES` in `src/hurm/sandbox.py`). One that listens on a
  socket file elsewhere stays within reach of a command that may read the file: hide it with `SATEC_SANDBOX_HIDE`. So does, on
  Linux and with no gate, one that listens by a name that is no file (an abstract socket). On macOS the services of the
  system itself, which a program asks by other means (Mach, XPC), are not closed: the client's sign-in is kept by one.
- **Live.** `--run JSON` gives one task, and `--regress --live` runs the cases on the models in
  `runtime.yaml`. Both need the `claude` command line, signed in. What they spend is charged to
  the package's budget. A model is to be shown the tools of its package and no others. The
  client is started with none of its own tools (`--tools ""`), told to load no tool server
  but one named on its command line, where none is named (`--strict-mcp-config`), told to
  allow no tool of a tool server (`--disallowedTools "mcp__*"`), and told not to load what
  the signed-in account is connected to (`ENABLE_CLAUDEAI_MCP_SERVERS=false`). This was
  checked against the client's own start-up message on one machine. It is not a promise for
  every installation: a client whose tool servers are fixed by an administrator may refuse
  to start with these arguments, and other settings of the client were not tried.
- **Offline.** `--regress --replies FILE` runs the cases on recorded replies, by case id. A
  judge's calibration reads its replies from the same file, by reference id. The tests run this
  way. Most of their replies were recorded from live runs; those of `queue-desk`, `tool-builder` and the
  packages under `tests/fixtures/packages/` were written by hand. The release examples were recorded on a
  small git repository that [`tests/fixtures/worlds/kettle.py`](../tests/fixtures/worlds/kettle.py)
  makes with fixed commit ids.
- **State.** A question for a human is a file under `human/` in the state folder (`--state`), and
  the answer is a file beside it. Runs, logs and memory versions are under the same folder.
- **Errors.** Every error, from a run or a regression case, is written down in the state folder.
  `--wrong RUN --why TEXT [--expect JSON]` writes one down for an accepted run that someone outside
  says is wrong.
  `--errors` lists the ones still open, and the pull request or issue each waits on. `--fix`
  first reads what the human decided on those (merged, closed, or a question put as a file and
  answered since), then hands each error that waits for nobody to its Evolver or its builder once.
  Errors wait for the first one with the same agent, status, first failure, and case (including any
  saved input). If there is no case, the task payload and any saved input are compared instead.
  With `--regress --live --fix`, the cases run, the failures are written down, and
  each goes to be fixed; every fix still waits for a human.

The exit codes:

| Code | Meaning |
|---|---|
| 0 | the run was accepted, or every case passed |
| 1 | a case failed, or `--fix` ended with an error still open |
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
- **Run its own code unchecked.** A `run` tool runs a command the package names, and a `script`
  tool a script the package carries in `oracles/` or `tools/`, as its owner read it or as the engine bound it. Their arguments are
  checked; what the command does is not, beyond what the operating system holds it to.
- **Go on from a run that broke off.** A task whose run was stopped or ended in an error starts
  over from the world; the copy it left is kept for a human to read.
- **Keep an agent run off the network.** A coding agent's command needs its model's API, so its
  network is open; what it can send from there is not held here. `SATEC_SANDBOX_GATE` narrows it
  to one port of this machine; the proxy behind that port is yours to bring.
- **Run assignments side by side.** They are sent one after another. Work a sender stopped
  waiting for at its timeout may still be running beside what comes next.
- **Hold a command by itself.** For the file tools the whitelist and the paths are enforced by the
  interface, in the same process. A command is held by the operating system, and only where the
  machine has `sandbox-exec` or a usable `bwrap`: with `SATEC_SANDBOX=auto` and neither, it runs
  with the user's rights, and the run says so (standard error once, `runtime/unheld.jsonl` each
  time, and the description a build file prints when it is given no task; for a case run in a
  copy the line is written to the copy's state, which is gone when the case is over). Where it is held, writing is limited to the folders it was given and
  reading is not limited beyond what is hidden: the state and the packages of the tree, a short
  list of credential folders, and what `SATEC_SANDBOX_HIDE` adds. On Linux a hidden path that
  does not exist yet cannot be covered, and neither can a link on the way to a hidden place that
  lies in a folder the command may write (on macOS such a link is held too). A regression case,
  and a recorded run played again, runs on a copy of the world without the system's state, with
  the packages hidden at their places in that copy and the state of the system it is a copy of
  hidden as well. A name is taken as it is written on the disk: `.GIT` is not a name for `.git`,
  also where a link leads there; a file that does not exist yet has no spelling to compare with. A read tool whose `paths` take a package lying inside the
  world reads it: keep the package out of the world, or out of the tool's paths.
