# The architect: from plain words to a running system (design)

Status: design, approved; the build follows §6. Step 1 (one engine) is built. The architect is
one agent (§4).

"Architect" is the name of one system, not a concept. It is a SATE.C system whose output is
another SATE.C system ([`bindings.md`](../framework/bindings.md) §5, a system that builds
systems). The human says in plain words what they want. The architect asks for the details it
lacks, writes the system, checks it, and hands it over to run. It is one more project file on
[the one template](../framework/project.template.json), run by the same engine as every other
system.

**Rule for everything below.** Nothing is added to `framework/`: no new concept, no new role, no
finer-grained term. The SATE levels and the HURM definitions stay as written. Every piece of
code is the implementation of one named part:

- a SATE level: Survival, Action, Trust or Evolution;
- C;
- or a HURM support: Human, toolUse, Runtime or Memory.

Each table below names that part. A new template key or flow op is named after the part it
implements, and there are as few as possible.

## 1. One engine

There is one engine. `python -m satec run` runs the YAML form and the JSON template alike
(`satec exec` is the same run for a JSON file). It runs the whole core and its supports: every
agent's lifecycle in its role, Human judgment points, Adopt change, C (handoff, peer-led,
fan-out), and a system as a tool. Before step 1 there was a second engine for JSON files, which
ran a fixed list of steps with no Evolution, no Human during a run and no agent that called a
tool itself. The two gave the same run on every replay case of every built system before the
second was removed.

**How a JSON file runs** (`prototype/satec/flow.py`). The file is bound like any project; its
`flow` is the plan Runtime carries out. Nothing about the roles or the supports is written a
second time.

| Piece | Part it implements |
|---|---|
| Reading the JSON project file and binding it (`from_template`) | Survival: Create binds the input, the clients the flow gave the agent, scope, budget, tools and memory (I-4). Every agent gets the binding its role gives by default (`bindings.md` §1) |
| An agent's prompt step, run as model calls | Action: the agent's Act (`prompt_step`) |
| Reading the stored reply back | Trust: the agent's Eval (`check_reply`, I-13) |
| `flow` | Runtime scheduling: the plan, carried out with no model call. No agent is added to carry it: none of the files names one, and a handoff chain is already scheduled the same way |
| `agent_step` | C: an assignment through Contact, with a receipt, to the agent's whole lifecycle; its Output comes back stamped by the interface |
| `agent_step` with `mode: parallel` | C: bounded fan-out (`interactions.fan_out_max`, core §5); the records keep the file's order |
| `repeat` | Trust: the route `revise`, bounded by `lifecycle.revise_max` |
| `branch` | Runtime scheduling: a forward step of the plan |
| `tool` | toolUse: Runtime's call through the interface, under the whitelist (the tools the file gives to `runtime`); an act tool is read back or refused |
| `assign_models` | Runtime: model access, which each agent's Create then pins |
| The YAML form | read by the same engine: `load_project` and `from_template` bind into one `Project` |

Rejected: growing `exec` until it ran roles. That would have written the lifecycle, Adopt change
and the judgment points a second time.

## 2. The four capabilities the JSON path lacks

| Capability | Part | How |
|---|---|---|
| Ask the human during a run | Human: judgment points with a daily cap, a timeout, a default action and an escalation path (`support.md` §2.1, I-17). A Worker's Human binding covers task intent and acceptance criteria (`bindings.md` §2) | One `hurm.human.gates` entry per point; the template already has every field. How the question is asked and answered is in §2.1 |
| An agent calls whitelisted tools itself | toolUse: the interface enforces the whitelist (`support.md` §1). An unlisted tool is blocked, logged and held (I-10). Every write is read back (I-13) | An agent's reply may ask for a call. The interface checks the agent's `tools`, runs the call and returns the result within the same Act. A budget line bounds the calls. No new key |
| Call another system | toolUse: a system as a tool, under C (`bindings.md` §5) | A whitelist entry with `mode: delegate`, `entrypoint.kind: builtin`, `ref: "system:NAME"` (as a judgment point is `human:POINT`), `file` the child's built project file; the grant is Budget lines of the caller whose scope names that tool. The child runs inside the smaller of its own budget and the grant, and returns what its own checks stamped. The template is unchanged (builder.md §2.2.1) |
| Improve the system's own methods | Evolution: Improve and Adopt change. The Evolver binding as written (`samples/agents/evolver.yaml`). Writes enter only through Adopt change (I-1). The protected criteria stay out of reach (I-2). Changes to Human are only recommended (I-14) | `lifecycle.improve_n` turns it on. Prompts are versioned `definitions` in Memory. Runtime's final check runs the system's own regression cases (I-7). The human decides adopt or roll back at that judgment point |

### 2.1 How a run asks the human (Human, Runtime, Memory)

- **The base is a file in the run's state directory (Memory).** The question is written there
  with its evidence. The answer is read from there.
- **While no answer has come, the judgment point's own rules apply.**
  - Runtime keeps the run waiting up to `timeout_s`. For a timeout in hours, the run hibernates:
    it ends with a checkpoint in the restore point, and the next Create wakes it once the answer
    is in the file. Hibernation is in `support.md` (Runtime); the YAML engine already has it.
  - At the timeout, `on_timeout` applies. Over `daily_cap`, the question takes `on_timeout` at
    once.
- **The Terminal is one front end over that file.** It shows the question and writes the answer
  there. A script is another front end, which answers for replay. A process blocked on its own
  input is not enough: questions wait for hours, and the human may answer from elsewhere.
- **The live proof may use the Terminal front end.**

## 3. What PR 29 and PR 30 added to `framework/` and the template

| Addition | Part it implements |
|---|---|
| `contract` on every whitelisted tool | toolUse. The schema already asks for a contract on every act tool (`project-file.md` §5.2); the template now has the field |
| flow op `branch` | Action: a step of the Orchestrator's plan (§1) |
| `mode: parallel` on `agent_step` (the value was already in the template; PR 30 implemented it) | C: bounded fan-out |
| A paragraph in `project-file.md`: JSON from the one template is the form, and YAML is what `satec run` reads | none: it says which file format is current. §1 removes the YAML exception once there is one engine |

Nothing else was added under `framework/`.

## 4. The architect

**One agent, one SATE lifecycle** (the owner's ruling: the architect is a single agent with its own SATE). Its
role is Worker. There is no second agent, no handoff chain and no Orchestrator.

| Stage | Part | What the architect does there |
|---|---|---|
| Create | Survival | Binds the idea, the human who answers for it (Human), the tools it may call (toolUse), its model client and call cap (Runtime), and where its questions, answers and built systems are kept (Memory) |
| Act | Action | Its plan, in order: ask the human what the idea leaves open; write the system as a project package in the form of [`builder.md`](builder.md) §2, replying in its text form (one fence per file); build the package with `satec build` into a project file, tools and regression cases; only if it builds, put the criteria to the human in plain words, in the human's language, each with an example that passes and one that fails (§4.1), answering every point of an earlier refusal; after approval, build again with the approver taken from the human's answer. Every tool call is its own call through its interface |
| Eval | Trust | Deterministic instruments on the built system (§4.2). A failure sends it back to Act with the failures as feedback. The architect's own failures are bounded by `lifecycle.revise_max`; a round sent back only because the human refused the criteria does not count against it, and is bounded by the gate's daily cap and the run's model-call cap |
| Output, Deliver | Action | The built directory, with the evidence the interface stamps |
| Improve, Adopt change | Evolution | Proposes changes to its own prompts from the failures it was sent back with; they enter only through Adopt change, with the human's authorization (I-1) |

**How the engine runs one agent.** A JSON project file whose flow belongs to one agent, every
tool step listing that agent as its caller, runs as that agent's single lifecycle: the flow is
the plan of its Act, its prompt steps are model calls inside that Act, its tool steps are its own
calls through its interface (unlisted: blocked, I-10; act tools read back, I-13), and its Eval
runs the criteria's instruments. A `repeat` is not used there: revision is the Eval route. A
file whose tools Runtime calls keeps running as in §1.

The systems the architect builds can be a single SATE or a SATE.C + HURM system with several
agents, tools and human judgment points.

**A system the person points to.** The person may give packages of systems that exist already,
`--var systems=PATH[,PATH]` (a package directory, not its built system). The architect reads what
each one is (name, goal, the files its owner supplies each run, its artifacts, Budget lines, owner
and judgment points; `architect_tools.describe_systems`) in its questions and its writing. When
part of the idea is what such a system does, the package calls it as a tool (builder.md §2.2.1):
an entry of `tooluse.systems` with a grant no larger than the system's own line nor the
package's own, and a `delegate` whitelist entry an agent names in its `tools`. It reads each
system's act tools too: they act when that system is accepted, not when the caller is. When an
act must wait until the whole system is accepted, the act tool belongs to the caller, after its
own evaluation, and the called system only prepares; notes.md says under "Acts" which it chose
for each act, and why. The reply writes none of its files: `build_system`
copies the package from the path given into `package/systems/NAME` before the check, and refuses
a reply that writes such a file or names a system nobody pointed to. A system that does not read
clean, or one the idea does not need, is not called, and notes.md says which and why. The owner
sees each called system and its grant at the criteria question. Without the variable a run is as
before: a run variable not given takes its input's `missing` value, and leaves a tool's optional
parameter at its default. The replay case `calls-two-systems` writes `front-desk` from
`refund-desk` and `order-reply` this way.

**A departure from a default the person accepted.** Each default the architect stated in its
questions, once the person answered "use the default" or did not answer, is a commitment. A value
in the package that differs from it (a cap of 16 model calls where the default said 20) is named
in notes.md under "Departures", with the default, the value and why, and the plain text of the
nearest criterion says the same, so the owner sees it before approving. Numbers, models and
efforts are also checked by code, without reading any free text:

- A question whose default names a Budget number, a model or an effort gives it as `sets`:
  `{"budget": {SCOPE: NUMBER}, "models": {AGENT or "*": {"model", "effort"}}}`, where `"*"` is
  the package default in `runtime/models.json`. `check_questions` reads it when the questions are
  written. A scope that is not a Budget scope, or a model or effort the form does not know, ends
  the round before the person is asked, and the next round asks the questions again with that
  feedback (A1).
- The question file tells the person how to answer: by question id, in their own words, or
  `default` to take the default. An answer that is `default`, `use the default`, `默认`, `用默认`,
  `按默认`, `按你的默认` or `接受默认` takes it, once whitespace and surrounding punctuation are
  stripped and case is ignored. So does a question left unanswered, or no answer in time (the
  point's rule). Any other answer is the person's own words, and is not checked.
- Code resolves the answers before the package is written (`resolve_answers`): each question
  asked, with its `ask`, its `default`, and the `answer` it got, where a default taken is given
  as the default's own text and marked `taken`. The write step (every round) and the criteria
  step read this table, and the landing check below compares with the same one, so the model
  that must carry a default reads its words.
- At build (`build_system`), each accepted `sets` value is compared with the package: the Budget
  line of exactly that scope, or the agent's model and effort (or the package default, for
  `"*"`). A value that differs, with neither the scope nor the agent id written in notes.md's
  "Departures" section, sends the round back to the architect (A1), naming the default, the
  package's value and the rule. An accepted entry for an agent id the package does not have
  fails the same way.

**Where each answer landed.** Every answer the person gave, in their own words or by taking the
default (as above, including no answer in time), says something the package must carry. notes.md
says where, under the heading "Answers" (a section is read from its heading line to the next
heading; the name mentioned in prose elsewhere is not the section), for each question asked, a
line for each rule the answer states:
`- q1 ("the answer's own words for this rule"): FILE: "the words in FILE that carry it"`, the
first quoted from that question's answer (for a default taken, from the default's own text, never
the word "default"), the second from a file of the package (not of a system it calls; a JSON
value as it stands in the file, an escaped quote mark read as one), or
`- q1 ("…"): not carried: why` (for the whole answer or a part of it). The two quotes sit side by
side, so a line written under the wrong question shows to the model as it writes and to the owner
as they read. A line may wrap onto indented lines. At every build (`build_system`, every write
round, `architect_tools.landings`), the round goes back to the architect (A1) for a question with
no line, or none carrying the first quote (a line without it is still read, so an older notes.md
parses, but it does not count); a first quote that is not words of that question's answer, or of
its default when the default was taken (whitespace aside; a quote cut with … is checked piece by
piece); a file that is not the package's; quoted words the file does not hold; or a "not carried"
with no reason. That a quote is the answer's own words is checked; that it lands on the right
words in the file is not. Code cannot tell whether the words it quotes say what the
answer said, nor whether the lines cover every rule; the owner can. So the criteria question
shows first, under `answers`, for each question the whole answer (or the default taken) beside
each of its landings, with the answer's words beside the file's, only the quotations cut to one line, those with a part not carried
or not landed first. The replay case `calls-two-systems` shows a default not carried:
grants of 6 and 8, where one full run of each called system needs 9 and 15.

### 4.1 The human fixes the criteria (Human; protected criteria, I-2)

- The criteria reach the human in plain words, each with one example that passes and one that
  fails. No test code goes to the human.
- Next to them, the human reads each data file of the package (Memory) in one sentence: who
  supplies it and who may change it, with its size. The sentences come from the index's
  `supplied_by` and `writers` (docs/builder.md §2), not from the model, in Chinese when the idea is
  written in Chinese. A table the human meant to hand over each run but that the architect wrote
  as a fixed file reads "fixed in the system, as the architect wrote it (12 lines). Every run
  reads this copy, not one of yours", so the human can refuse it with a note before approving.
- The human approves them at a judgment point held by the owner of the protected criteria. Its
  timeout action is `freeze`: no default is safe here.
- Approved criteria become the built system's `protected_criteria` (I-2).
- The approval is recorded in the run log with the human's id.
- No agent approves criteria. A criterion nobody approved stops the run at that point.

### 4.2 Checking the written system (Trust)

The architect writes the checks, and a model could write checks that pass anything. Its Eval
uses deterministic instruments:

1. the template check (`tools/project_file.py`);
2. the engine's own check of the project file (`execjson.check`);
3. the built system's regression cases: a known-bad result is refused and a known-good one is
   accepted;
4. **calibration (I-9).** The human's pass and fail examples from §4.1 are references a human
   already judged. A check the architect wrote must pass every pass example and refuse every fail
   example before its verdict counts;
5. a live run of the built system under its call cap, called as a system tool (§2).

### 4.3 Where it lives, and how to run it

- In `prototype/architect/`: `project.json` (generated by `make.py` from the template, never
  edited by hand), `architect_tools.py`, `prompts/`, and the replay cases in `cases/`. Tested by
  `prototype/tests/test_architect.py`, covered by CI.
- Its tools: `build_system` (act: writes the package to `WORKDIR/package`, reads every file back,
  checks the index's keys and types (a problem is an A1 failure), fills in each reference's
  sha256 from the file as written, and runs `satec build`); two
  judgment points reached as builtin tools, `ask_details` (gate `details`: on timeout the
  architect's stated defaults apply and are listed as assumptions) and `ask_approval` (gate
  `criteria`: on timeout the run freezes); the instruments of its criteria, `built_ok` (A1),
  `criteria_approved` (A2), `calibrated` (A3, I-9) and `no_personal_data` (A4: no email
  address in its questions, package, criteria or built files. The `claude` command line gives the
  model the signed-in account's identity, and no flag of it withholds that under a subscription
  login, so the check is deterministic; `prototype/tests/test_privacy.py` holds the repository to
  the same rule).
- A run, from `prototype/`:

  ```text
  python -m satec run architect/project.json --repo architect --live --state STATE \
      --var idea="..." --var workdir=WORKDIR --out RESULT.json
  ```

  Add `--var systems=examples/packages/refund-desk,examples/packages/order-reply` to give it
  systems to call (§4).

  Questions appear in `STATE/human/` as `NNN-POINT.question.json`. Answer with
  `python -m satec answer --state STATE` on the Terminal, or write `NNN-POINT.answer.json`
  next to the question: `{"choice": "answered", "answers": {"q1": "..."}}` for `details`,
  `{"choice": "approve", "by": "ID"}` or `{"choice": "reject", "note": "..."}` for `criteria`.
  The built system is in `WORKDIR/built`; run it and its regression cases as any built system.
- The model is set in [`architect/models.json`](../prototype/architect/models.json), the same form
  as a package's `runtime/models.json` (builder.md §2): `claude-opus-5-5` at medium effort, capped
  at 13 calls a run. To change it, edit that file and run `python prototype/architect/make.py`;
  nothing else names the model. Earlier trials: Sonnet delivered 2 of 2 ideas in one round (about
  $0.46 each), Haiku 1 of 5 runs (about $0.05 each). The systems it builds default to Haiku, and
  the architect may put one agent on a larger model; the owner sees each agent's model and effort,
  the Budget lines, and each system the package calls with what it is granted, at the criteria
  question.
- What the human answers during a live run stays in the run's state directory, outside the
  repository. It is committed only as a deliberate example.

### 4.4 Changing a system that already exists (Survival, Evolution)

The human says in plain words what to change. The architect works on the existing built
directory; it does not rebuild from nothing.

- **(re)Create** binds the existing system from Memory's restore point: its project file, tools,
  regression cases and adopted versions.
- **Act** writes the change. A changed or new criterion goes back to the human for approval, as
  in §4.1. Unchanged criteria stay protected.
- **Eval** runs the existing regression cases, which Runtime selects (I-7), plus any new ones.
  Every existing case must still pass, unless the human approved changing the criterion it
  checks.
- **The change lands through Adopt change** (Evolution) as a versioned change to the built
  system, with a record and a rollback, and the human's authorization.

### 4.5 The Evolver of a built system (Evolution)

A built system keeps every live run it sent back as a candidate replay case, in
`STATE/evolution/candidates/NNN.json` (`satec/flow.py` `candidate`): a run it did not accept, and a
run it accepted after a round was sent back. The candidate says who sent it back (`sent_back_by`:
the owner at a judgment point, or the system's own checks), the model each client ran on, and the
owner's answers at each judgment point, in order. The Evolver reads one and
proposes one change to the system's package. It is the fourth role, one agent with one SATE
lifecycle like the architect, in `prototype/evolver/` (`make.py`, `evolver_tools.py`, prompts,
`project.json`).

- **Act** reads the package (in its text form) and the candidate, and proposes the whole changed
  package in that form, with what the candidate
  will do on it (accepted or not, how many model calls).
- **The trial** (`try_change`) is the Runtime's final check, in a scratch directory the system
  never reads: the changed package builds, its replay set passes and keeps every case the system had,
  and the candidate, replayed, ends as the proposal said and shows a gain (`compare_baseline`,
  E1): accepted now, or refused before the model calls it made (for a candidate that was
  accepted, accepted after fewer model calls). The candidate replays its
  recorded replies, so a change to a prompt or the brief cannot show a gain here.
- **The live trial.** When the Evolver says the change needs one (`"live_trial": true`) and the
  trial agrees (it builds, every case passes, the definition of done is unchanged, and only the
  gain is missing), the changed system runs live, on its own model (Haiku today; a candidate that
  ran on another model is refused before any run, since a run on one model says nothing about
  another), under three
  lines of the Evolver's Budget, the owner's values: at most 3 live runs, $0.10 for them, and 3
  accepted for a gain. Each run starts in its own copy from the candidate's input and state files
  as the refused run started, so no run feeds the next.
  - **The other candidates.** When the state holds other candidates, the later runs are made from
    them, newest first: run 1 from the candidate the change was proposed for, run 2 from the newest
    other one, and so on, with the candidate again when none is left. Each must show the gain on
    its own case (accepted; in fewer rounds when that case was accepted after a round was sent
    back; the correction's files when it is a corrected run). One on another model, or without its
    state, is skipped and listed (`skipped`). So a change that fixes one input but breaks the next
    day's shows no gain. The same Budget lines hold for all the runs.
  - The first run not accepted, or the cap,
  ends the trial with no gain: V1 says `stop`, and the run ends in that round with the proposal and
  every live run (verdict, model, calls, cost) in the result. A gain puts the change to the owner
  at `adopt`, as any passed trial; adoption stays the owner's (I-1). Any instrument may say `stop`
  this way (`satec/engine/methods.py` `check_plan`). The cap is checked before each model call, so a
  trial can spend past it by one call: a few tenths of a cent on Haiku, more on a costlier model.
  The live runs use the refused run's own input, so an example the change puts in a prompt or
  the brief must not be that run's answer: three runs would pass whether the change fixed the
  format or copied the answer. The trial refuses a change that adds, verbatim, a line of the
  candidate's recorded output that the package did not already have (`copied_answers`), and the
  proposal goes back to the Evolver before any live run. A candidate needs the state its run started from:
  a built system's `restore` keeps a copy of each state file as the run starts
  (`WORKDIR/run-start/`), and the candidate holds those copies. A candidate kept before that has
  no state; its live trial is refused until the files are added by hand.
- **Where a trial may act.** The trial's build and replay run in a child process under a sandbox
  (macOS `sandbox-exec`) that may write only in the trial directory and has no network; each live
  run runs in its own, rooted at its run directory. The model calls of a live run are not made
  there: the child sends each one to the trial, which holds the system's clients, and those of the
  systems it calls at every level, checks the one cap before every call, and records the cost. The model command line runs with no tools. A system
  whose tools write or connect outside is stopped by the sandbox at the first attempt; the trial
  ends with that as its outcome and the system is not tried again. Where no sandbox exists, the build and replay run as `satec build` runs them,
  and no live run is made.
- **Judgment points in a trial run** (`trial_answers`). The trial never answers for the owner,
  and nothing is put to the owner during it.
  - **A point that authorizes an act carries none out.** An authorization is the owner's (Human),
    and a trial cannot make one: a refusal stays the owner's, and an approval was given for that
    run's content, not for what a changed system produces. So in any trial run (the candidate's
    replay, each live run, the other cases, and inside a system it calls) such a point is not
    asked and no recorded answer is reused: the act is not carried out, and the run is accepted
    and not carried out (`held_in_trial`, each point and act). The trial judges what the run
    produced up to the point. A point authorizes an act when its call names the act tool it comes
    before (`proposal.before`, as `satec build` writes it). The question at `adopt` says, per live
    run, which acts were not carried out because it was a trial (`not_carried_out`).
  - The other points (the architect's `details` and `criteria`, where what passes is a draft)
    get the owner's answers the candidate recorded there, in order.
  - Where a recorded answer cannot stand, the run goes on for the trial's purpose only, with an
    answer marked `trial_only`. That is a rejection, which was of the old work, or no answer left.
    A point whose own rule answers on timeout gets that rule instead.
  - Nothing from a `trial_only` answer counts as an approval anywhere else.
    - The child sets `SATEC_TRIAL_RUN`, and only there does A2 accept such an answer.
    - Outside a trial, `criteria_approved` refuses it and `with_approver` writes no approver.
  - Each live run keeps, for every round, its route and each failed check with its reason (`round_log`). Why a run was not accepted is read from there when it has no verdict.
  - The run lists the points it passed `trial_only`. The trial keeps what the run would have
    put to the owner there (each question) and what it produced.
  - An act tool behind no judgment point runs in a trial as in any run. Where a sandbox exists
    (macOS `sandbox-exec`), the replay part and each live run write only under the trial
    directory and open no network connection. Where none exists, the trial makes no live run at
    all (it says so before any run), but the replay part runs in this process, unconfined.
- **The owner judges once, at `adopt`.** When any live run passed a point `trial_only`, the gain
  is on the system's own checks alone, and the trial says so (`owner_judges`).
  - The question shows the owner's own earlier words (`owner_said`: each rejection's note, a
    correction) next to what each live run would have put to them and what it produced.
    For each live run it also names the candidate the run was made from (`case`), so a gain on
    one case is not read as a gain on another, and lists the agents the run built or ran, each
    with its role, model, effort and tools (`agents`). Each question and output is shown whole up
    to 20000 characters; past that the cut is marked and the file that holds all of it is named.
  - A run the owner alone sent back gains only if each live run gets through in fewer rounds
    than the candidate did and passes everything but the owner's judgment.
- **The change is a set of files.** The proposal names the files it changes, each whole in the
  package's text form (a line `File: PATH`, then one fenced block), and lists any file it deletes
  under `"remove"`. Every other file of the package stays as it is. The trial copies the package,
  writes those files, fills in the sha256 values the index and the agent files give, and builds.
  The owner's diff at `adopt` shows exactly the files named; a file whose only change is a
  sha256 value is listed by name below the diff. A path outside the package is refused.
- **Eval**: V1 the trial passed; V2 the definition of done is unchanged: the sha256 of the
  index's criteria, and the sha256 the index gives every Trust file (checks, probe, known-good
  files, tests of the tools), are the ones before the change. The build has checked each sha256
  against its file, so equal hashes are equal files. V3 the owner approved at the judgment point `adopt`; V4 no
  email address. A change that fails V1 or V2 goes back to the Evolver and is never put to the
  owner. Loosening a check so that a refused run passes is a change to the definition of done:
  that goes through the architect, with the owner approving the criteria again (§4.1).
- **Adopt change**: an Evolver holds no act tool (I-1). After a delivered run,
  `python evolver/adopt.py RESULT --doc PACKAGE --built DIR` replaces exactly the files the trial
  changed, each checked by its sha256 against the one tried and approved, and deletes the ones it
  removed. The trial records the sha256 of every file of the package it started from; when any
  of them has changed since (or a file was added or removed), adopt refuses, names the files, and
  prints the command that runs the Evolver again on the current files with the same candidate. It
  never applies the change to files it was not tried on. It keeps each old file under `PACKAGE.before-evolve/` at the same path, and the old
  system as `DIR.before-evolve`, then rebuilds; when the rebuilt system fails a check or case, it
  puts the old files and system back.
- **A system called by others, in place.** A case kept below the top
  (`STATE/systems/A/systems/B/evolution/candidates/X`) belongs to the system at
  `TOP/systems/A/systems/B`, built at `TOP_BUILT/systems/A/systems/B` (`evolver_tools.place`). Run
  the Evolver on that system where it sits: its trial lists the packages that call it, nearest
  first (`callers`), and the adoption question says "adopting this re-pins: A, TOP", since a pin
  is a caller's statement of what it calls. The one approval covers them; this assumes one owner
  for the whole chain. `adopt … --into TOP` then re-pins each caller in a copy of TOP
  (`package.refresh`), building each level with no model call. Only when every level builds and
  passes its regression are the new pins written into TOP and the built top replaced; the result
  lists `repinned: [{caller, file, old, new}]` and prints a line per caller. Otherwise nothing
  changes: the system's own files and built directory are put back too, the result says
  `adopted: false`, and `re_pin_failed` names the level and its failing cases. Adopt refuses
  `--into`, before writing any file, when the callers differ from those the approval named. Backups of a system in
  place sit beside the outermost package (`TOP.before-evolve/systems/A/systems/B`), never inside
  a caller's. Without `--into` adopt writes the system alone, as before.

```bash
python -m satec run evolver/project.json --repo evolver --live --state STATE \
  --var doc=PACKAGE --var candidate=STATE_OF_SYSTEM/evolution/candidates/001.json \
  --var built=BUILT --var workdir=TRIAL --out evolve.json
python evolver/adopt.py evolve.json --doc PACKAGE --built BUILT            # a system on its own
python evolver/adopt.py evolve.json --doc TOP/systems/A/systems/B \
  --built TOP_BUILT/systems/A/systems/B --into TOP                          # in place: re-pins A, TOP
```

#### The owner's correction of a delivered run

A run the system accepted and delivered can still be wrong, and only the owner can tell. The
correction is a right of Human (`correction`, held by the authorities the project file names); the
corrected run is Evolution's input.

- **What a delivered run leaves.** A live run with `--state` that the system accepted with no
  round sent back keeps a record in `STATE/evolution/runs/NNN.json`: what a candidate holds (the
  replies, the models, the owner's answers, the input and state files), plus the files its
  workers produced. The last 30 are kept, or the number the package sets in `memory.keep_delivered`
  (builder.md §2; the project file's Memory constant `delivered-runs.keep`); a new one past that
  deletes the oldest, which the owner can then no longer correct.
- **An act the owner refused.** When the owner refuses at a judgment point that guards an act
  (sending a reply, publishing), the run is still accepted and nothing past the point is carried
  out. That is the gate doing its job, not a wrong run, so it is not a candidate: it is kept as a
  delivered run, with the refusal among its answers, and the owner can correct it like any other
  when the work itself was wrong. `satec exec` exits 4 for such a run (0: accepted and carried
  out; 3: not accepted), and its last line on stderr names the point and the owner's note.
- **Filing it.** Only an authority that holds `correction` may file one. It is recorded as a
  Human record (`STATE/human/correction-NNN.json`). From then on the run is not counted as
  accepted (`satec/correct.py` `counted`), and it becomes a candidate with the owner's words and
  files in it. `--input` gives a file as the owner really supplied it: it replaces the run's copy
  in the candidate, so the trial runs on it. `--expected` gives a file the run produced as it
  should have been.

  ```bash
  python -m satec correct BUILT/project.json --state STATE                 # the delivered runs kept
  python -m satec correct BUILT/project.json --state STATE 004 --by OWNER \
      --note "in your own words: what was wrong" \
      --input orders.csv=MY_TABLE.csv --expected reply.md=RIGHT_REPLY.md
  ```

- **The Evolver reads it.** The proposal answers the owner's note; the change is always tried
  live, on the input as the owner supplied it. It still changes no criteria and no check (V2).
  When the correction shows that the criteria themselves missed something, or that a criterion
  or check is itself wrong (the owner's note says so, or the Evolver's own reason does), the
  proposal says so in `criteria_missed`, in one plain sentence, and proposes no change that works
  around that check. That sentence is the run's outcome the owner reads first: changing the
  criteria is the owner's, through the architect, with the criteria approved again. A change to
  another part of the correction is still tried; its result follows the sentence.
- **What the trial can show.** The system's own checks accepted the output the owner corrected,
  so live runs accepted by the same checks prove nothing on their own.
  - Where the owner gave the output as it should have been and the file can be compared without
    judgment (a JSON file by its value, a CSV file row by row), every live run's file must equal
    it. Otherwise the run is no gain.
  - Any other file, or no `--expected` at all, is the owner's to judge. The question at `adopt`
    shows the correction (their note, the input they supplied, the output they gave, what the
    run produced then) next to what each live run produced and what it would have put to the
    owner at each judgment point.
  - The trial refuses a change that copies a line of the owner's expected output into the
    package, as it refuses one that copies the run's own output.
  - Adoption stays the owner's (I-1).
- **For the architect** the delivered run is the architect's own. A system it built that the owner
  finds wrong is corrected against that run, with `architect/project.json` as PROJECT and the
  architect's state directory. Its live trial runs the architect with the owner's recorded
  answers. For each live run, the question at `adopt` shows what it would have put to the owner
  at `criteria`: the criteria in plain words and who supplies each data file.

Model: [`evolver/models.json`](../prototype/evolver/models.json), Sonnet at medium effort, at most 6
calls; change it the same way as the architect's. An owner's rejection
sends the proposal back with the note; as with the architect, rejections do not spend the
Evolver's own revise rounds, and the call cap ends the run.

### 4.6 The whole loop, as it ran

One idea, from words to an adopted change, as it ran in trial (b): a daily report on how far a
portfolio has drifted from its targets. Every command runs from `prototype/`, and every live
step needs the `claude` command line signed in. Costs are from that run. It ran when a system was
one Markdown doc, `WORK/system.md`; today the architect writes the package `WORK/package`, and
`--var doc` and `--doc` name that directory.

1. **Idea to built system (the architect, Sonnet, $0.45, one round).**

   ```text
   python -m satec run architect/project.json --repo architect --live --state A_STATE \
       --var idea="$(cat idea.txt)" --var workdir=WORK --out architect.json
   ```

   The architect asks its open questions at `details` and the criteria at `criteria`; answer
   each with `python -m satec answer --state A_STATE` (`--list` shows what is open). It
   writes `WORK/system.md`, builds it into `WORK/built`, and checks the build, the approval, the
   calibration and personal data (A1 to A4) before it delivers.
2. **A live run of the built system (Haiku, one call).** Each day the owner puts that day's
   `positions.csv` (an `input` file) in the run's working directory:

   ```text
   python -m satec run WORK/built/project.json --repo WORK/built --live --state S_STATE \
       --var workdir=DAY --out day.json
   ```

   Exit 0 is an accepted report. With `## Schedule`, `python -m satec queue` runs it when due.
3. **A refusal becomes a candidate.** On day 4 the file had an empty market value. The run was
   refused, exit 3, the report moved to `DAY/refused/`, and the run was kept as
   `S_STATE/evolution/candidates/001.json`, with the input files and the replies it got.
4. **The Evolver proposes and tries one change (Sonnet, $0.23, one round).**

   ```text
   python -m satec run evolver/project.json --repo evolver --live --state E_STATE \
       --var doc=WORK/system.md --var candidate=S_STATE/evolution/candidates/001.json \
       --var built=WORK/built --var workdir=TRIAL --out evolve.json
   ```

   It proposed an input check (`Runs: first`). In the trial the changed doc built, all 8
   replay cases passed, and the candidate stopped at 0 model calls. The owner read the diff
   in the question at `adopt` and approved it with `python -m satec answer --state E_STATE`.
5. **Adopt change.**

   ```text
   python evolver/adopt.py evolve.json --doc WORK/system.md --built WORK/built
   ```

   It writes the approved doc, keeps `system.before-evolve.md` and `built.before-evolve`, and
   rebuilds; 8 of 8 cases passed. Then step 2 again: the same bad file was refused before any
   model call ("positions.csv 第 3 行（国债ETF）的 market_value 为空"), and a good file was
   accepted in one call.

A refusal whose cause is the brief goes through the live trial instead. Trial (b) on day 3 was
refused because the report's comparison lines lacked the leading `- ` that the checks require. The
Evolver changed the reporter's prompt and said `"live_trial": true`; the trial built the doc,
passed every replay case, then ran it live three times on Haiku from the day's input and state:
three runs accepted, one call each, $0.0033 of the $0.10 cap. The example lines it put in the
prompt were that run's own answer, which three runs on the same input cannot tell from a fixed
format; a second input with a different answer was accepted too, so here the format held. Such a
change is now sent back before any live run (§4.5).

To repeat it without a model, run the same commands with `--replay FILE` (the model replies, by
`agent.step`) and `--answers FILE` (the owner's answers, by judgment point) in place of `--live`;
`tests/test_architect.py` and `tests/test_evolver.py` do that, and
`python -m satec regress WORK/built` runs a built system's replay set.

### 4.7 The architect's own Evolution

The architect is itself a SATE.C system, so the same Evolver changes it. `doc` and `built` name
`prototype/architect`. Because that is a directory with `make.py` and `prompts/`, the trial takes
the architect as its target.

- **Candidates.** The architect's live runs with `--state` keep the runs that were sent back, as
  any system's do (§4.5). A rejection by the owner at `criteria` is recorded as
  `sent_back_by: owner`; a failed A1, A3 or A4 as `itself`.
- **What may change.** Only the files in `prompts/`.
  - The proposal has the same form as any (§4.5): the JSON line, `---`, then for each file it
    changes a line `File: prompts/NAME.md` and the whole new file in one fenced block.
  - A1 to A4, `architect_tools.py` and `make.py` are the definition of done (V2). The trial makes
    the project file from the changed prompts in a copy, and refuses any difference beyond the
    prompt texts.
  - The copy runs the architect's replay cases (`architect/cases`).
- **Always live.** The candidate's recorded replies do not depend on the prompts, so a prompt
  change cannot show a gain on them. When everything else passes, the trial runs the changed
  architect live under its own lines of the Evolver's Budget: at most 3 live runs, $5.00 for
  them, and 3 accepted for a gain. Built systems keep $0.10. For a candidate that the architect
  accepted after a round was sent back, each live run must be accepted in fewer rounds.
- **The owner's answers.** In a live run, `details` and `criteria` get the owner's answers from
  the candidate's run, in order. A rejection, or no answer left, is passed for the trial only
  (§4.5, "Judgment points in a trial run"). Each recorded answer to the architect's questions
  carries the questions it answered (`asked_then`). So an answer such as "use the default"
  still refers to something when the trial's architect asks differently.
  - What a gain shows: three times, given the idea and the answers the owner gave in that run,
    the changed architect builds a system that passes A1, A3 and A4, and reaches A2.
  - What it does not show: that the owner would approve what the changed architect now shows.
    The approval was given to the old run's criteria, or the trial passed the point for its own
    purpose only. That judgment stays with the owner at `adopt`, who sees the diff, their earlier
    words, and each live run's question at `criteria`.
  - A run sent back by the owner alone (they rejected the criteria with a note): each live run
    must reach `criteria` in fewer rounds and pass A1, A3 and A4.
  - A run in which the owner approved no criteria, because the build failed in every round: the
    gain is that the build passes, with A3 and A4, in each live run.
- **Model.** The architect runs on the model of `architect/models.json` (Opus). A candidate that
  ran on another model, before that file changed, is refused, as for any system (§4.5).
- **Adopt.** `python evolver/adopt.py RESULT --doc prototype/architect` first refuses when a prompt
  file or `architect_tools.py` has changed since the trial, naming it and printing the command that
  runs the trial again on the current files (as for any package, §4.5). Then it does three things:
  - writes each prompt file that was tried and approved (checked by its sha256), keeping the old
    ones in `prompts.before-evolve/`;
  - runs `make.py`;
  - runs `tests/test_architect.py`.

  If either `make.py` or the tests fail, the old prompts and project file are put back.

## 5. The project package and `satec build`

[`builder.md`](builder.md) is the form the architect writes in. Three additions were made for
the architect's trials, each one part of the framework and none in `framework/`: a `state` file
kept across runs (Memory), a judgment point before an act tool (Human), and a schedule
(Runtime's scheduler). Decided without the owner and still open for a ruling. They were made in the single-document form
and are keys of the package's index now. `satec build`
compiles a package written that way into a project file, and is one toolUse tool the architect
calls. Any system it does not cover, the architect writes as `project.json` directly. Either way
the result goes through the same Eval (§4.2). None of this goes into `framework/`.

## 6. Build order

1. **One engine** (§1). All existing tests pass on it: the YAML examples after conversion, and
   the JSON examples unchanged.
2. **The four capabilities** (§2), one at a time, each with tests and a regression case.
3. **The architect's project file, written by hand**, one agent (§4). Something has to exist before the architect
   can build anything, itself included; the docs say so.
4. **Proof** (§7), recorded in `builder.md` §7.

## 7. Proof

- **Fixed point.** The architect's own requirement, in prose, goes to the architect. The system it
  builds has to run the architect's regression cases with the same results.
- **Two or three other domains, one of them not "rewrite a file".** For example, a scheduled report
  that reads data, writes a summary on a schedule (Runtime) and keeps state across runs (Memory).
  Someone who has not seen the architect's prompts writes each requirement.
- **A live run with at least one revision round**, on the subscription through the `claude`
  command line, under a call cap.
  - One already exists for a built system: `storefront-sale` on `claude-haiku-5-5`. Its
    Evaluator sent it back twice and accepted it in round 3, after 9 of its 9 allowed calls.
  - The architect's own live run still needs one.
- **Recorded per run:** what passed, what failed, and every point where a human was asked.

## 8. Decisions (taken)

1. Should the one engine come from the `satec run` engine or from growing `satec exec`?
   Decided: the `satec run` engine reads the JSON template (§1).
2. How should a live run ask the human? Decided: a file in the run's state directory, with the
   Terminal and a script as front ends over it (§2.1).
