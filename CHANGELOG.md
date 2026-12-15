# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html); while the major version is 0, a minor
version may change the project-file format or the command line, and says so here.

One version number covers the repository: the specification, the samples and the `satec`
package (`prototype/pyproject.toml`). A test requires the package's version, `satec --version`
and the newest entry below to agree.

## [Unreleased]

### Checks

- The two architecture repositories the samples cite are no longer public. CI no longer checks them
  out: `tools/check_arch_refs.py` and `tools/gen_project_json.py --check` are not run there, and
  `check_quotes.py` skips quotations from those two sources. The samples' citations stand as
  recorded and a reader cannot open them; the samples' pages say so.

### Examples

- `release-notes`, `revenue-report` and `rate-limits`: the one worker of each is now one agent run
  (`"kind": "cli"` in `runtime/models.json`, a `money in one run` budget line, a prompt that tells
  it to edit its file in place). Their built directories and recorded cases are regenerated. Each
  was run live twice with `claude-haiku-5-5`: six runs, six accepted in round 1, under 0.02 USD
  each. The line `model calls in one run` is larger in these packages because each turn of an
  agent run counts as a call.
- `portfolio-drift`: its one worker is now one agent run, in a package that also has an input
  check, an act tool and state kept across runs. Run live three times with `claude-haiku-5-5`
  (first day, a later day with one group newly over its range and two recovered, a day with no
  new data): three accepted in round 1. Its prompt now says that whole numbers also take two
  decimals; before that, two of three runs failed a check on `30` written for `30.00`.

### Engine (`satec`)

- A worker that is one agent run is run by the engine, in `satec/engine/agentrun.py`: the command
  started in one place (`launch`, now handed the environment it runs with), the copy of only the
  files it may read and write, the comparison, the write scope taken back and everything else
  refused, the command's report read and the whole spend limit charged when it gives none.
  `satec/flow.py` keeps `Flow.agent_run` and a short `Flow.run_copy` that works out the paths from
  the file's sources and passes the subscription's environment. Nothing runs differently.
- `satec/fill.py` binds a project file to the engine and its lifecycle runs it, without the
  file's `flow`: Create restores, Act is the worker's agent run, Eval runs the instruments, the
  evaluator's review and the verdict without a model, a revise goes back within the revise
  budget, and Output writes the run's record. It binds a file with one agent-run worker, at
  most one evaluator and only the builder's own tools, and refuses any other naming what it
  does not bind. `regress` runs such a file through it. The model-call line counts as the
  flow counts it: each turn an agent run reports, and each review. Every recorded dupcharge run ends the
  same way through `fill` as through the flow (`tests/test_fill.py`).
- An agent run with nothing left on its money line is not started: the run stops (`run.stopped`)
  before the command is launched with a zero limit, in the flow and in `fill` alike
  (`satec/engine/agentrun.py`). Before, a run charged its whole limit in round 1 started the
  command again in rounds 2 and 3 with 0 USD.
- In `fill` as in the flow: a replay never goes live (a recorded run with no reply for the worker
  stops; the command is not started); a cap or an unanswered judgment point during the run ends
  with `run.stopped` and its reason; the command's own reported error is in the worker's tool-log
  entry.
- dupcharge's worker is an agent run: its prompt tells it to change `charge.py` in place, and
  the package has a money line of 1 USD. Its eight recorded cases pass. The tests of the
  model-call form build it back with `pkgtext.model_call`.
- The builder is three files. `satec/frame.py` reads a package into a project file (`plan`,
  `project`); `satec/evals.py` makes a built system's replay set and runs it (`cases`,
  `regress`), beside the recorded cases it already ran; `satec/build.py` keeps the tools
  module, the writing of the built directory and its checks. Nothing runs differently; the
  names other code imports from `satec.build` still resolve there.
- The boundary functions a built system runs are the engine's, in `satec/engine/boundary.py`:
  restore, the protected-file check, the checks, the probe, the verdict without a model, the
  artifacts read for a judgment point, the Output record, and applying a reply. A built tools
  file no longer carries their text; each of its tools is one call into the engine with the
  system's `Layout` (its artifacts, protected, state and input files, its checks and probe). The
  nine built examples are rebuilt: their project files differ only in the tools' line numbers,
  and their regression cases are unchanged.
- Two capabilities that no example uses left the engine until an example needs them: workers
  handing each other read-only copies of artifacts (`Contact.give`), and consensus between stores
  (a state source held in several stores, `mirrors`, read by `Memory.consensus`). Create refuses
  a memory source that declares `mirrors`. `hurm.human.consensus: precedence | unanimous` is as
  before. The engine is 81 lines shorter.
- Two more capabilities that no example used left the engine until an example needs them:
  commutation (two systems exchanging an adopted definition, with `Proposal.origin`), and the
  peer-led assembly (a Worker reviewing a peer's work). Running a project file that declares
  `interactions.assembly: peer-led` is refused; the handoff assembly runs as before. The
  invariants their tests covered are tested on the manager-led path: an Evaluator that cannot
  test a criterion abstains and the run is held for the human (I-8, now checked); a run records
  same-family agreement as correlated (I-16); a target outside the proposer's write scope goes
  to its owner (I-1). A Worker refuses review work (I-11). The engine is 122 lines shorter.
- The engine imports nothing outside `satec/engine/` but the standard library; the eight
  crossings are cut. `System` takes a loaded project and its model provider. Loading a YAML
  project file, choosing the model and attaching the auditor are `satec.project.open_system`;
  a JSON project file's tools, its pinned clients and the four stage methods of its step program
  (`prompt_step`, `check_reply`, `run_plan`, `check_plan`) are in `satec/flow.py`, which adds
  them to the engine's method tables. `ModelRequest` is in `satec.engine.records` (still
  importable from `satec.provider`), `adopt` moves into the engine, and a reference file is
  parsed by the project that names it. The boundary test now also fails on `__import__`,
  `importlib.import_module` or an attribute named `flow` in the engine. Nothing runs
  differently.
- The lifecycle files move into a subpackage, `satec/engine/`: `core`, `records`, `roles`,
  `interface`, `interaction`, `methods`, `system` and `hurm/`. Nothing in them changes but their
  imports. A test keeps the engine from importing anything outside it except the standard
  library; the eight imports that still cross the line are listed in the test, and the list can
  only shrink. Code that imported `satec.core`, `satec.hurm` and the rest imports them from
  `satec.engine` (a built file's `enforced_by` reads `satec.engine.hurm.human:FileHuman`).
- A package can name an agent run. `"kind": "cli"` beside an agent's model and effort in
  `runtime/models.json`; a budget line `money in one run`, the run's spend limit; and, if it is
  given one, a memory entry `{"id", "directory"}`, a directory given at run time, never hashed.
  The builder writes the one fixed command line (file tools only, no shell, the money left), no
  apply step, and lists the run in BUILD.md as an assumption with its tools and spend limit. Its
  recorded cases replay what came out of its copy. An agent run's call records the prompt it was
  given. A package without these keys builds byte for byte as before.
- docs/builder.md says that an agent run's prompt must tell it to change its file in place: its
  reply is not read, so a prompt asking for the file's content as the reply changes nothing.
- A worker can be one whole agent run: a `cli` agent whose variables include `spend_usd`. Its
  command runs in a copy holding only the files it may read and write. Only its write scope comes
  back, written and read back. Every other change, and each call its command line refused, is
  logged as refused. Its reported cost is charged, its reported turns count as model calls, a run
  past its timeout is killed with its children, and Create records the command's version. The
  file must give it file tools only and the money left as `--max-budget-usd $spend_usd`, from a
  money line. The record keeps what came out, and a replay runs the boundary over it again. A
  money hard cap reached at the top now ends with an Output, as other stops do.
- A worker given a directory (a `directory` source it reads) gets it copied in without `.git`.
  Its one artifact is then the change set of that directory, written by the engine from its own
  comparison. A round sent back goes on from the last change set. A file that is not text, a
  symlink, a path under `.git`, or a change set over 2,000,000 characters fails closed. A symlink
  is never followed or read. A run with no report, or with a cost that is missing, not a number,
  negative or not finite, is charged its whole spend limit, and the Output's `cost_note` says
  that figure is the limit, not a measurement.
- `satec convert` is deleted, with `satec/convert.py`: the retired single-document form is no longer
  read, and an index in its earlier form is no longer rewritten by a command. Such an index still
  builds with its defaults, as before. Engine: 11,630 → 11,165.
- A generated `<agent>-calls-<tool>-not-accepted` case no longer expects the caller to finish in
  one round. Since a criterion code reads is decided by the code, the caller's known-good answer,
  written for an accepted call, can fail the caller's own checks on a refused call; the case
  asserts what reaches the caller's prompt. A caller whose known-good answer fits only an
  accepted call builds clean again.
- A tool that raises while it runs stops the run, which ends with an Output (`run.stopped`, the
  tool and the error as its reason) instead of the raw error leaving the run. An act that raised
  is named in the evidence's `acts_failed`, apart from the acts carried out, since it may have
  partly happened; the tool log has a `raised` line for it, and the owner's answers are kept. A
  called system's failed acts reach every level above it as `system:NAME/ACT`.
- A criterion that code reads is decided by the code's reading: after an evaluator, `intact` also
  takes the checks, the probe and each package tool a criterion names, and the evaluator's accept
  stands only when every one passes. The evaluator decides only the criteria it reads. This is
  I-2 and I-5 applied (conformance, not a new rule); docs/builder.md's sentence is corrected.
- A run stopped at the top, at its model-call cap or at a judgment point frozen with no answer,
  ends with an Output (`no_output`, `run.stopped`, its reason, and what it spent) instead of
  raising, as a called system's stop already did. `satec run` still exits 2 on a stop, now with
  that Output and a last line saying why. The regression runner, the dupcharge evals and the
  Evolver's trial read the stop from the Output.
- The protected files are compared with the restore point after the checks, the probe and the
  observe tools have run, not before them, so a change made while code the checks import ran is
  seen in the same round. After an evaluator, a new step (`intact`, the generated
  `mechanical_verdict`) keeps its verdict only while every protected file is intact; otherwise the
  round is sent back. Nothing is delivered on a round where a protected file changed. Every built
  example is rebuilt.
- A call of an act tool refused before it reached the tool is no longer listed among the Output's
  `acts`, at any level (it was, by the tool's name in the tool log). Tests: the same holds for an
  act the owner refused and for one a trial held.
- Evolver: a record that lacks one of the run's input or state files refuses as NotRecorded,
  naming the file; before, its replay ran on the built system's own copy of that file.
- Architect: notes.md's "Answers" and "Departures" are read from their heading line; before, the
  first line that mentioned the name anywhere was taken as the section, so a sentence above the
  heading hid every landing line.
- Architect: a landing line's file words are compared with an escaped quote mark (\\") read as one,
  unless the file holds the escaped form; write.md says to quote a JSON value as it stands, with
  enough of its object to say which value, and never to add a sentence only to have something to quote.
- A run's record keeps each called system's call outcomes under its path at every level, and the
  Evolver's trial compares a replay with them: a call the replay ends as run.stopped where the live
  run did not refuses as NotRecorded with the path and both outcomes; any other difference is named
  in the result (`path`), so an accepted replay by another path is never read as the live one.
- A known-good file that names a file code writes is refused saying so and what to do (remove it);
  any other known-good name that is no artifact names the artifacts a worker writes.
- Architect: the write and criteria steps read each question with the answer it got, a default
  taken resolved by code to its own text (`resolve_answers`); before, they were given the
  answers alone, so a default taken was the word "default" to the model that had to carry it.
  The landing check compares with the same table.
- A replay whose recorded answers for a system below are not a table of point to answers (an
  older three-level record) refuses at the top as NotRecorded, naming that system's path, instead
  of stopping inside it and passing by another path.
- Architect: each Answers line's first quote must be words of that question's answer, or of its
  default when the default was taken (never the word "default"); a question with no line carrying
  it is sent back. The five recorded architect cases had the first quote added to their Answers lines
  (marked `amended` in each case file).
- A run's record covers every level below it: replies and the owner's answers of a system two or
  more doors down are kept under their whole path (one `_merge`, used at each level), so a
  three-level run replays from the top record alone. A recording that ends at some level is
  carried up (`not_covered`) and refused at the top as NotRecorded, naming the client's whole path.
  Nested answers no longer flatten (the AttributeError on replaying a refusal two doors down), in
  the record and in the Evolver's trial answers.
- Evolver: `adopt --into` is all or nothing for the organization. It checks the callers against
  the approval before writing any file, and when a level fails after the re-pin it puts the
  system's own files and built directory back too.
- Evolver: a case kept below the top maps to its system (`place`); a system run where it sits
  lists its callers in the trial, and the adoption question names them. `adopt --into TOP`
  re-pins each caller up the chain, only when every level still builds and passes its
  regression (`repinned`, or `re_pin_failed` with the level and cases). Backups of a system in
  place sit beside the outermost package.
- The evaluator's contract says, for every file an observe tool writes, that no worker can change
  it: never send work back over it. The criteria question lists the acts of every level below a
  called system, with their path. The architect's landing lines quote the answer's own words
  beside the file's (`- q1 ("…"): FILE: "…"`), and its facts tool writes one line per call, made
  or not.
- One walker: a file of several agents (stepped by Runtime) and one agent's Act (the flow run as
  its own calls) walk the flow in the same loop, `Flow.walk`, so both hold admission and Deliver
  by place and both run `repeat`. A call answered from an earlier one ends through the same code
  as a call run (`Flow.returned`).
- The owner's answers cross every door: a run's Output carries each called system's answers
  under the path acts take (`system:NAME/POINT`), so a refusal any number of levels down ends
  every level with exit status 4. `refused_points` is a filter on the Output's answers and
  returns the points; the exit line no longer prints the owner's note, which stays in each
  level's own record. The result's `acts_in_called_systems` is gone: the Output's `acts` say it.
- A run of a file starts from an Assignment (`task` in the result): the file's goal and criteria
  ids, and the input files by name and sha256 only. Its input check is the admission, by place: an
  observe tool step before the first agent step whose result says `ok: false` refuses the input,
  and the Output is `no_output`, `input.refused`, with the check's reason. The generated
  `refuse_input` tool and its two branches leave every built flow.
- A file's Deliver is held by place. The steps after the step that writes the verdict (and its
  repeat) and before `write_outcome` run only when the Output is delivered; the walker skips
  them otherwise. This holds for any file with such a step, and no generated `accepted` branch is
  needed. `write_outcome` is not held, and nothing before the verdict is. The file check refuses
  a judgment point that guards an act outside Deliver. Each act of Deliver that did not run is in
  the Output's evidence, `not_carried_out`, with why.
- The owner's answers in an Output carry `authority`, the point's own as its file names it (or
  `trial`), not the answer's free-text `by`, which stays with the called system's record like
  the note. A criterion about who approved is decided from a fact the engine holds.
- Facts by code: an observe tool of a package may be the one writer of a file it builds by code
  from what the system already holds. An input of a called system is built right before the call
  that takes it (as before); any other such file, a file of facts, is built again after every call
  of a system, made or not, from the tool log and the system's own files, and holds its seed before
  any call (the build runs the tool on the seed with no model and requires the seed's text). No
  agent writes it. The evaluator paragraph of a system that calls another says not to judge the
  called system's work again and to judge the work against the file of facts. `front-desk` writes
  `call.md` (`call_facts`); its answer.md no longer names the ticket number, system or status.
  The architect's prompt says which facts go there, and reads `status` where it read `accepted`.
- A call's result shows the calling model each returned file by name, size and sha256, not its
  text. A model whose work needs the text reads it through its declared input: after each tool
  call in a step, the step's prompt is rendered again, so a file the call just carried is in it.
- A call of a system returns that system's Output (`status`, `error_class`, `verdict`, `answers`,
  `acts`, `files` when delivered; `reason` when nothing was delivered for a reason that is not a
  verdict), the same record a run ends in. The outcome sentence is gone. `answers` gives each
  judgment point's choice and who answered, never the owner's note. A call not made is
  `no_output` / `input.refused`; a called run that stopped, `no_output` / `run.stopped`.
- A run of a file ends in one Output, in an agent's words (`out["output"]`: status, error_class, verdict,
  evidence stamped by the engine). With several agents it is delivered only on a verdict route `accept`,
  else `partial`; one agent's is its own. `execjson.accepted`, the exit status and `schedule.Queue`
  read its status. A file that declares no verdict is delivered by finishing, for now.
- The criteria question shows each answer whole, beside every one of its landings; only a
  landing's quotation is cut to one line. notes.md may give one question several lines, and the
  architect is told to give each rule an answer states its own line (an answer of four rules, one
  landed, now shows all four to the owner).
- The architect says where each answer the person gave, or default they took, landed in the
  package: notes.md under "Answers", one line per question, `- q1: FILE: "words"` quoted from a
  file of the package, or `- q1: not carried: why`. `build_system` checks every line on every write
  round (a missing line, a file that is not the package's, words the file does not hold, or a "not
  carried" with no reason sends the round back), and the criteria question shows the owner each
  answer beside its landing, one line each, those not carried first, before the criteria.
- Only route `accept` from the evaluator's own reply lets an act run or a run count as accepted.
  Before, a reply that parsed as JSON but had no route (or `stop`, or another word) was accepted
  and its act tools ran; a list crashed `write_outcome`. Now any reply that is not an object with
  route `accept` or `revise`, or that accepts while it marks a criterion `fail`, is a failed review
  and stores the step's `on_error` (route `revise`). `execjson.accepted`, the built flow's
  `accepted` branch and `write_outcome` each go on route `accept` only; a called system follows
  the same rule, so its caller sees it not accepted and carries no file. Every built example is
  rebuilt (the branch and `write_outcome`); no recorded reply changes.
- An input of a called system can be built by code from the caller's own files: an artifact whose
  `writers` is an observe tool of the caller, alone. The engine runs that tool right before each
  call (in the tool log and the run record, not one of the agent's tool calls) and passes the file
  it returns; when its `ok` is false the system is not called (`not called: NAME could not be
  derived by TOOL: ...`), which is the step's call, with no retry. The agent gives nothing for
  such an input, and an argument for it is refused as one the run sets. The build runs each
  deriving tool on the seed and gives the file to the called system's input check; a file that
  check would refuse blocks the build. `front-desk` builds `ticket.json` and `question.txt` from
  `message.txt` (`tools/front_tools.py`): a refund request with no order number calls no system
  and goes to staff. The architect's prompt says when to do this.
- The tool-call form in an agent's prompt is one filled line for each tool it may call, instead of
  a `TOOL` placeholder; an argument whose value is the form's `<...>` text word for word is refused.
  A call refused before it reaches a tool no longer uses the step's tool call: the next turn shows
  what was wrong and the tool's form, and the agent may send it again once in the step. A reply
  that starts as a call and is not valid JSON is sent back, not taken as the answer. Each refused
  call is in the run record (`tool_call.retry`) and the tool log (`refused`, `retry`); a refused
  call of a delegate tool also empties its carried file. A step now makes at most `tool calls in
  one agent step` + 1 calls: the default model-call cap and the grant floor count that turn
  (order-reply's floor is 15, and front-desk grants it 15). A replay that asks for a reply its
  recording does not have is still a failed model call in the run, now named `NotRecorded`; the
  Evolver's trial reads it as needing a live trial, not as a failed candidate.
- A carried artifact shows its tool's last call only: a later call not accepted, or not made, empties
  it, and a repeat call's tool-log line carries its files too. `writers` that name a delegate tool
  with anything else are refused. `front-desk` now carries the called system's reply (`reply.txt`
  from refund-desk, `reply.md` from order-reply); its worker writes `answer.md`, which points to it.
- The Evolver's live trial of a system that calls others holds the called systems' clients too,
  every level down, under the one spend cap. Before, the trial's child had no client for them.
- A prompt input rendered as JSON keeps its own characters: Chinese in the checks' messages
  reached the worker as `\u` escapes. Every committed built directory is unchanged.
- `python -m satec --help` lists every command: the ones that parse their own options (`exec`,
  `build`, `regress`, `evals`, `convert`, `answer`, `correct`) were missing. One table now hands
  them their arguments and lists them.
- The run record gives the total cost: `cost_usd` with what the run's own calls cost, what each
  system it called cost (every level down) and the total; each call's record has `cost_usd_in_all`.
- `front-desk`: a message that is neither a refund request nor an order question goes to no
  system (criterion C4, judged by the reviewer; a run with no call must say 客服会跟进, by code).
- A grant of model calls below one full run of the called system (its attempts times its agents)
  is a blocking question at build; `front-desk` now grants `refund-desk` 9.
- A called system's files travel by code: the caller's tool-log line for a call carries the files
  it returned, and an artifact whose `writers` is the calling tool gets the returned file of the
  same name, written by the engine (empty when the call was not accepted), for the caller's checks,
  its reviewer and its output. The architect is told to use it instead of having a model copy.
- The architect's departures from a default the person accepted are checked by code at build: a
  question's default gives the Budget numbers, models and efforts it commits to as `sets` (checked
  when the questions are written); the person takes a default by answering `default`; a package
  value that differs, not named in notes.md's "Departures", sends the round back.
- A package read from text keeps a file whole when it holds a fence as long as its own: the file
  ends at its last fence line before the next file. Text left after it, or a fence never closed,
  refuses the text; before, the file was cut at the inner fence without a word.
- A worker's prompt that shows no feedback (`{last_checks}`, `{last_probe}` or `{last_review}`) is
  a blocking question at build; before, it was listed and the package still built.
- In any trial run of the Evolver, a judgment point that authorizes an act carries none out: the
  run is accepted and not carried out, and the adopt question says which acts were held.
- One call, one result within a run: a caller that calls the same system with the same input files
  again (a revise round) gets the earlier result; the system is not run again.
- A run's cap on model calls covers what it delegates, every level down; a grant is the most one call
  may take out of the caller's line, and the index check refuses a grant larger than that line. The
  run record shows the line with what the run and each called system spent. Replies for a system
  two levels down now reach it in a replay.
- A called system's acts are named: what the call returns, the caller's tool log and its record
  name each act carried out below, every level down, whatever the caller's run ends in, and the
  last line of a caller's run that is not accepted says which. The criteria question lists each
  called system's act tools and says they act when that system is accepted; the architect puts an
  act that must wait for the whole system in the caller, and says which it chose in notes.md.

### Checks

- Tests against a model scripted to misbehave (`tests/test_bad_model.py`), one per group of
  guarantees, at one level and two doors down. Three breaks and one limit (checks that execute
  a worker's code run it unconfined: `docs/status.md`) are recorded as strict expected failures,
  each named in `docs/invariants-tests.md`; none is fixed here.

### Documentation

- README, entry page, llms.txt and the package description no longer call the architecture
  recursive. Recursion is stated as the goal, with a link to the roadmap; the fourth point of the
  README is now "Nest", which is what has run.

- `docs/ROADMAP.md`: where the project goes after 0.1.0. The claim (the boundary of a unit and the
  four supports are what a stronger model cannot give itself), the test for every piece, where the
  engine's lines are, the shape to reach (the package is the system), and the steps: simplify,
  examples, measure, write up. Linked from the README's status.

- README, Recursive: "the architecture is used to build itself" had no run behind it and is
  replaced by what has run: the Evolver proposed two changes to the architect's prompts and the
  owner adopted both.

## [0.1.0] - 2026-12-14

The first release.

### Specification

- The SATE.C lifecycle as a contract (`framework/core.md`): Create, Act ⇄ Eval, Output, Deliver,
  with Improve and Adopt change; per-stage input, output and evidence; invariants I-1 to I-17.
- The four supports (Human, toolUse, Runtime, Memory) and the interface they enter through, the
  four roles (Worker, Orchestrator, Evaluator, Evolver) as bindings of one lifecycle, and the
  project-file schema with its one template.

### Engine (`satec`)

- Installable with pip from the repository: `pip install ./prototype` gives the `satec` command
  (`python -m satec` is the same).
- `build` turns one project package into a project file, its tools and a replay set, and lists
  what the package left open; `exec` runs it, offline from a replay or `--live` on a model.
- The architect, which turns an idea in plain words into a package and builds it, and the
  Evolver, which proposes a change from a refused live run and asks the owner before adopting it.
  Both are themselves systems defined by project files and run by the same engine.
- `correct`: the owner corrects a run the system delivered; the run stops counting as accepted
  and becomes a case for the Evolver.
- A run's exit status: 0 delivered, 2 the project file was refused, 3 not accepted, 4 accepted
  and not carried out because the owner refused at a judgment point.
- One model and effort per agent, in a package's `runtime/models.json`.
- `convert` writes a package from an earlier form of the index in the current form; an older
  package also builds as it is, each later key taking its default.
- A system calls another system as a tool: a package names the systems it calls and what it
  grants each; the called system keeps its own state, its own budget lines and its own owner at
  its judgment points, and its calls and cost are listed apart in the caller's run record.
- The architect can be pointed to systems that exist (`--var systems=PATH[,PATH]`) and write a
  system that calls them. A value that departs from a default the owner accepted is to be named
  in the package's notes and in the criteria.
- `evals`: every recorded case in the repository in one offline command.
- `contrast`: eight situations, each run without the mechanism that handles it and with the
  lifecycle, printing what each run left behind.
- A system calls another system as a tool (#81). A package names each one in `tooluse.systems`,
  as a package of its own in `systems/NAME/`, pinned by sha256. The build builds and checks it
  first and replays it from its own recorded replies. At run time it runs within the smaller of
  its own Budget lines and the grant, with its own Human and state, and it is reported as not
  accepted when its own checks did not accept it. Example: `front-desk`.
- The architect takes the packages a person points to (`--var systems=PATH[,PATH]`) and calls
  them as tools. A value that departs from a default the person accepted is named in notes.md and
  in the criteria's plain text (#82). A run variable that is not given takes its input's `missing`
  value.
- `adopt` refuses when the files a trial ran on have changed since the trial, and prints the
  command that runs the trial again (#83).

### Checks

- `tools/check_samples.py` checks project files against the invariants, with one fixture per
  invariant that its self-test requires it to refuse.
- `docs/invariants-tests.md` maps each invariant to the tests that check it and says what no test
  asserts; a test keeps the map true.
- CI on every push and pull request (Python 3.10 and 3.12) and every Monday: the checks, the
  tests, the package build, and the README quickstart run as written. A red run on `main` opens
  an issue assigned to the owner (`docs/ci.md`).

### Essays and evidence

- Parts 1 to 3 (Part 3: fifteen incident reports with stable IDs) and Part 4 (draft), with the
  evidence archive rule.

[Unreleased]: https://github.com/awei-git/sate.c/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/awei-git/sate.c/releases/tag/v0.1.0
