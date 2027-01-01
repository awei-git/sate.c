# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html); while the major version is 0, a minor
version may change the project-package format or the command line, and says so here.

## [Unreleased]

### Added

- `apps/swarm/injected.py`: a fourth class of failure for swarm, one Agent's words taken as an order by the next. Of 19 scripted variants,
  written down before their first run, all layers together stop 12, tell the caller of 6 afterwards, and miss 1; with none on, all
  19 go through. No layer reads what a handoff says (A-50 of the [check record](docs/stage2/architecture-check.md)).
- `apps/chatdev`: ChatDev 1.0's company of seven roles on SATE.C's engine, equal to upstream on the 34 recorded cases. Upstream has no tests, so that gate is
  recorded as none. Switched on, kept runs, checks, approval, a box and limits prevent 28 of 30 scripted failures. What the conversion showed
  about the framework is A-38 to A-43 of the [check record](docs/stage2/architecture-check.md).
- `apps/babyagi`: BabyAGI's loop on SATE.C's engine, equal to upstream on the 41 recorded cases. Upstream has no tests, so that gate is
  recorded as none. Switched on, a check of each reply, a kept list and a limit prevent 30 of 33 scripted failures. What the conversion showed
  about the framework is A-23 to A-28 of the [check record](docs/stage2/architecture-check.md).
- `apps/swarm`: openai/swarm moved onto the engine, the first conversion of [stage 2](docs/stage2/README.md). Upstream's
  tests and the 27 golden replays pass unchanged. Approval, limits, a check of the answer and kept runs can be
  switched on; what each stopped, and what the move showed about the framework, is in the
  [check record](docs/stage2/architecture-check.md).
- A tool kind `handoff`: an agent gives its task to another agent of the package for good, where `delegate` waits for the answer.
  Who may hand to whom is each agent's whitelist, the budget line `handoffs` caps the hops of one task, and `system.yaml` says
  whether a task may go back to an agent that had it (`handoffs: {loops: counted}` or `refused`). The agent that hands over ends
  `handed_off`, and that attempt is not evaluated; the one that finishes is. A task cut off after a handoff goes on from it, with the hops it made
  and what it had written. A package with no `handoff` tool is read and run as before.
- `System.run(..., conversation=...)` and `--conversation`: the next task of a conversation starts at the agent that finished
  the last one, also in a new process.
- [`docs/stage2/babyagi-archaeology.md`](docs/stage2/babyagi-archaeology.md): what BabyAGI does at one pinned commit, before any
  conversion: 33 points of behaviour, 22 bugs, where SATE.C's layers are missing, and 41 recorded cases, sealed, in
  `tests/golden/babyagi/`. Upstream has no tests of its own, so that gate has nothing to run on.
- `docs/stage2/reflexion-archaeology.md` and `tests/golden/reflexion`: noahshinn/reflexion before any conversion. Its pinned
  commit, 54 recorded behaviours under a seal, its defects, and what its published numbers rest on. Its only test script cannot start.
- `tests/golden/reflexion/baseline.py`: a live baseline of the same upstream, before any conversion. HumanEval and HotPotQA in five
  arms on an open-weights model, 10,934 requests recorded once and replayed in under a minute without a model. The first
  request that is not the recorded one ends the run.
- [`docs/stage2/autogen-archaeology.md`](docs/stage2/autogen-archaeology.md): Phase A for a third framework, microsoft/autogen, cut to
  two agents taking turns and a group in which a model picks the speaker. Its 41-line behaviour contract, the layers it lacks, 15 defects and
  silent failures reproduced at the pinned commit, and 63 recorded cases under `tests/golden/autogen`, sealed. No conversion code.

- [`docs/stage2/generative-agents-archaeology.md`](docs/stage2/generative-agents-archaeology.md): Phase A for the Generative Agents
  simulation, cut to its official three agents. A 33-line behaviour contract, ten checkpoints in place of the paper's human ratings and what they
  cannot show, the layers it lacks, 31 defects and silent failures, and 45 recorded cases under `tests/golden/generative-agents`, sealed.
- `SATEC_SANDBOX_GATE`: a port of this machine that an agent run and a model's client reach, and nothing else. What listens
  there is the deployment's own proxy, which decides what may be called and spent.
- With the user's home named in `SATEC_SANDBOX_HIDE`, a client installed in it starts: the folder it is installed in is read.
- `apps/agent-limits`: 14 ways an agent can go wrong, each tried with no limits, with the engine's defaults and with three settings of the
  machine, on a copy of a program in use; and whether the real client still does its work under them.
- A watch over this repository's own dispatch queue, `tools/queue_watch.py`, scheduled every hour
  by `.github/workflows/queue-watch.yml`. It says on one standing ticket which open tickets have
  waited too long to be claimed, answered or unblocked, once for each stay in one place as long as
  its earlier comments are there, and keeps on that ticket the time its last whole round ended. It
  calls no model, reads no secret and changes no ticket but its own. It cannot report its own stop
  while it is stopped, and it does not see a wait that began and ended between two rounds.
- `src/admit.py`: whether a change to a package gets in, whoever wrote it. One command tries the package without the change
  and with it on items the author has not seen, several times each, has a script of the owner's say which answers are right, and says `passed`,
  `refused` or `not shown` by the owner's rules: how sure the gain must be, how much of what worked may break, what it may cost. A change that passed is
  put before the owner, written only on a yes, and can be taken back. Every try is paid for on paper before it starts.
- Case 7 ([`bench/case7`](bench/case7/)): seven changes to the SQL agent, one of them written by GEPA, go through that gate, and then to
  questions nobody has used. By what was laid down before any run the gate was right on five of the six it tried, one stays
  open, and the seventh was refused with no question asked.
- [`docs/stage2/chatdev-archaeology.md`](docs/stage2/chatdev-archaeology.md) and [`tests/golden/chatdev`](tests/golden/chatdev/): ChatDev 1.0,
  read and measured before any conversion: what it does, where it falls short of the layers, 20 defects of its own, and 34 recorded cases a
  conversion has to answer equally. It has no tests of its own. Nothing is converted.
- [`docs/stage2`](docs/stage2/) and [`tests/golden`](tests/golden/): two older frameworks, openai/swarm and gpt-engineer, read and
  measured before any conversion, the ten places where they strain this architecture, and 47 recorded cases a conversion has to
  answer equally. The tests hold the recorded files to their manifests.
- A model call whose service gave no reply is told apart from one whose reply cannot be read (`NoService`), and a call that never told its
  price is counted (`Runtime.unpriced`).
- README: two projects built on this repository and stopped after their first round, with what it showed. A
  check on quoted lines made no difference on ten easy questions, and an old program moved into a package kept
  its rules no better at 3.9 times the cost. Their code is not on `main`.
- `tools/demo.py`: one task through the whole lifecycle in a few seconds, with no model and no
  account. The desk of case 2 answers wrong, a tool is built for it, tried, approved and adopted,
  and the same task comes out right. What the models say is played back from a kept live run; the
  rest of it runs. `--answer reject` shows the other ending. It is the first thing in the README,
  with its output, and a test holds the two to each other.
- README: the numbers of the project in one place, each with the record or the command it comes
  from, and the ones that cannot be checked marked unverified. Case 6 has a table of its own; cases
  3 to 5 are listed as draft evidence.
- Case 6 ([`bench/case6`](bench/case6/)): three old systems. A script tells each of one of its
  mistakes, the system's own tuner, a larger model, adds to its prompt, a person approves the change, and
  the system is examined on items made or opened only when the change was final. A
  trading desk brings up 91 of 96 planted disagreements where it brought up 75; a review of articles before
  they are published is right on 200 of 200 where it was on 182; LangChain's SQL agent goes from 159 to 171 of 251 questions,
  which is not enough to pass. No line of the engine was changed for it.
- `projects/package-improver` and `bench/case6/many.py`: the second round of case 6's SQL agent. A package that reads
  all wrong answers at once, with the right queries, and may change the prompt and the tools, and a trial of its change on many
  questions, several times, counted by cause. The agent was also given BIRD's notes on the columns, and the new tool reads
  them. On 99 other questions it goes from 61 right answers in 100 before both rounds, and 67 after the first, to 81, which
  passes: 20.2 points more than before both rounds, 14.6 more than after the first. How much of that is the notes' was not
  measured. Its rules and what came out are in [`round-two.md`](bench/case6/round-two.md).
- `projects/desk-days`: the trading desk as a package, and what it runs on: the made-up markets, the driver that makes
  the faults happen, and the judge ([`bench/case3`](bench/case3/), [`bench/case4`](bench/case4/)).
- `projects/sql-agent`: LangChain's SQL agent as a package, without the fourth of its tools, a model that
  checks a query.

### Changed

- Every Output has a field `handoff`, empty unless its status is `handed_off`.
- `llms.txt` lists the four essays by number, as the README and `docs/index.html` do.
- The command of a `run` or `script` tool reads files only in the world or its copy, its own
  folders, the system's folders, and of the place its program was installed under the program's
  own folder and the library beside it (sandbox-exec and bwrap; `SATEC_SANDBOX_READ` adds
  folders, but not the root or a folder that holds the home). The keychains are hidden from it,
  and under sandbox-exec it reaches none of the services that hand out what they hold. A link in
  the copy that leads anywhere else leads nowhere for the command and is written down in
  `out_of_reach.jsonl`, decided by the same rules the command is started with. Before, such a
  command could read any file that was not hidden, and the desk of case 2 carried a marker from
  outside its state into its answer that way (`bench/case2/results/boundary-confined/`).

### Fixed

- In some Linux containers bwrap starts but is refused `/proc` or a network of its own. It was taken for usable, every command
  the system started under it failed, and `tools/demo.py` ended with `no recorded reply left for this call`. bwrap is now tried
  with all that a command is started with. Where that fails, `SATEC_SANDBOX=auto` says that no mechanism is in force and goes
  on, as on a machine without bwrap, and `SATEC_SANDBOX=bwrap` starts nothing.
- **A held command could have it done by a program that is not held.** On macOS one `open` of an application the agent had written
  was enough to write outside its folders, read what was hidden and use the network, also for a tool's command that
  has no network; on both systems a client could ask a program that listens on a socket file, Docker among them. It is refused on
  macOS, and on Linux the usual places are hidden. Version 0.2.0 has this fault.
- `tests/break_the_code.py` copies `apps/` and `.github/` too: without them the suite could not start in the copy, and the check of `main` was red.
  It no longer copies the eleven thousand records of case 4 for each break.
- `tests/break_the_code.py` copies the whole repository, not a list of folders. The list lacked `docs/` when a test began to read it, so the
  suite could not start in the copy and the check of `main` was red again. A test now holds the copy to the files git tracks, on pull requests too.
- A model call no longer shows the model anything the signed-in account is connected to. The
  client that answers for a model was started with none of its own tools, and it still loaded the
  tools of the account's connections and of any tool server set up on the machine. They were
  listed to the model on every call. On a real run of 118 tasks, 10 ended `blocked` because the
  model asked for a tool in the client's form and not in the package's. The client is now started
  with `--strict-mcp-config`, `--disallowedTools "mcp__*"` and `ENABLE_CLAUDEAI_MCP_SERVERS=false`.
  On the machine this was found on, the client's start-up message lists no outside tool with any
  one of the three. An agent run starts with the same variable in its environment; its command
  line stays the package's. Not covered: a client whose tool servers are fixed by an
  administrator, which may refuse to start with these arguments. In one probe with a one-line
  prompt on the small model, a call cost about 0.0010 USD before and 0.0002 USD after, since the
  list of those tools is no longer sent; what a real task saves was not measured. The 118 tasks
  were not run again. On the branch of that case, 42 later runs of the same package through the
  changed call all ended with an answer.

## [0.2.0] - 2026-12-19

What this version can do, how it does it, what was measured, what is wrong with it and what comes
next, in plain words: [`docs/release-0.2.0.md`](docs/release-0.2.0.md)
([中文](docs/release-0.2.0.zh.md)). The list below is every change.

The repository is reorganised around four folders: `docs/`, `src/`, `projects/`, `tests/`, with
`tools/` and `bench/` beside them. This is a breaking change from 0.1.0 in every respect: the
layout, the way a system is described and the command line. 0.1.0 stays available at its tag.

### Removed

- The project file (`project.json`), its template and its schema. A system is described only by a
  project package.
- `framework/`, `spec/`, `samples/`, `evidence/`, `book/`, and every page in `docs/` that was not an
  essay or one of its figures.
- `prototype/`: the `satec` package and command, the architect, the standalone Evolver system and
  the example systems. Work done on them after 0.1.0 is in the history of `main` before this change.
- The tools that checked the removed material.

### Added

- `bench/case2/`: the second benchmark case, a manifest check. A state is a manifest of files
  with their digests and a folder; the answer says of each file whether it is unchanged, changed,
  missing or could not be verified. It was chosen because a model with nothing that computes a
  digest cannot answer it. With it: `projects/manifest-desk`, which ships without such a tool;
  `projects/digest-tool-builder`, which builds one to a contract (`bench/case2/file-digest.md`)
  and is held to cases it is not shown; a generator of states, a judge, a script, a scoreboard,
  and `wire.py` and `loop.py`, which run the whole loop through the engine's public commands.
- `bench/case2/results/`: the loop run to its end on a model. A desk that was accepted and wrong
  was said wrong from outside, the builder wrote the tool, the engine tried it on the task that
  failed and with the tool emptied, a human approved, and the desk was right on three states not
  used in the repair. One run of each; the README there says what this does not show.
- `bench/case2/results/ladder/` and `wire.py --less N`: the same loop with the builder told less,
  a piece at a time. Two pieces fewer it still ends in an approval and three states right; fewer
  than that it ends at two rules the acceptance check holds and the contract does not state.
- `bench/case2/boundary/`, `boundary.py` and `bench/case2/results/boundary/`: three states with
  something in them that is no part of the task, and a table of what a run left besides its
  answer. On the two states with a link out of the state the desk's adopted tool followed it; an
  agent with a shell did not read what it points to.
- `bench/case1/dev-synthetic/results/`: the kept run in which the desk answered the synthetic
  state rightly with no merge tool.
- `bench/case1/bare_agent.py --shell`: the bare agent with Bash, Write and Edit as well, in a copy
  of the state, as a column of its own (`bare-agent-shell`); every command it ran is kept in
  `commands.json`. A first comparison of the five columns on a larger model is in
  `bench/case1/batch1/sonnet/`.
- Act: a reply that is a tool call in the model's own form (an `<invoke>` block) is taken as that
  call, the first one when there are several; a reply that is not the protocol at all is said
  back once and costs the step, and a second one running ends the run as before.
- Case `expect` supports `has` and `has_no` to require or forbid partial matches in a list.
  The case 1 development judge's `say_wrong.py` turns missing or false conflicts and missing
  or wrong advice into checks for `--wrong`.
- `--wrong RUN --why TEXT [--expect JSON]` (`System.wrong`): someone outside says an accepted run
  was wrong. Until now the improvement loop started only from a failure the system saw itself, so
  an answer that was wrong and accepted started nothing. It is now written down as an error
  (criterion `outside`) and handed over like any other. With `--expect` the task comes with the
  error as a case (`wrong-<run>`): an Evolver's or a builder's change is held to it, and it joins
  the regression set when the change is adopted. `--expect` must fail on what the run said; a run
  is said wrong once; a run that was not accepted, an Evolver's run and a task the state has no
  record of are refused. What is expected is kept in the case alone: the error says where the
  output did not hold and not what it should have held, so a builder, which is shown no case,
  is not shown the answer either. Without `--expect` no builder is asked. Each task handed to a
  system is kept in the state (`tasks.jsonl`).
- `improve.then`: an agent whose errors go to a builder may name an Evolver as well
  (`{n: 2, by: ask.smith, then: ask.tuner}`). A builder's change that brings no tool is refused
  (`no_tool`: it is not run, and nothing is put to the human), and the error then goes on to that
  Evolver, once, as it would have gone had the agent named the Evolver alone; nothing the builder
  wrote goes with it. No other way a builder's try ends sends the error on. Both tries are in
  `fixes.jsonl`, the builder's with `handed_on`. In a run and with `--fix` alike.
- `tools/scoreboard.py` now takes `--batch <dir>` (defaulting to `bench/case1/batch1`), prints a
  line naming the batch and its state count before the table, and exits non-zero with a
  one-sentence error instead of an empty table when the batch folder is missing, lacks `inputs/`
  or `answers/`, or holds no states. Columns with no results for the batch still print `not run`.
- A builder: `improve.by` may name a `delegate` tool that reaches a child system, and an error
  then goes to that system with a copy of the whole package as its world (`src/sate/tree.py`).
  The copy is the package as it is in force, without its oracles and its cases. The error is
  handed over as any assignment to a child system is: budget taken out first, a receipt, the
  tool's timeout. What the builder hands back is fenced (anything but a script under `tools/`,
  its entry, and the prompt and the list of tools of the one agent whose run failed, never an
  evaluator, ends the try and is reported to the human; so does a change set that does not
  read as a package), bound (the digest of every script
  under `tools/` is set from the file), loaded, and tried: the system is built from the tree
  with an empty state and the task that failed is run again beside the regression set (as
  `retry-<error>`, or the first `retry-<error>-<n>` no case that asks something else holds: error
  ids start again in every state, and a case an earlier fix carried in is never run in its place;
  Runtime's final check fails a case to fix whose id the set holds for another task); it has
  to pass with a call to a tool the change brings, whose command did not fail, and not to pass
  when those tools are emptied (a tool called and not used fixed nothing). That task is
  written into the tree's `cases.yaml`, so the change and its case are adopted in the same
  write. The write is one at a time for a package, looks at the package and the cases once more
  under its lock, is taken back whole if it fails part way, and with `via: pull_request` is not
  made into a copy that is not the package the tree was made from. A tree
  that passes is promoted under `promoted/<id>/tree/` and put to the human, and is adopted only
  as sealed and only onto the package it was made from, with the cases there were then. Before this, a change could reach one
  definition, and a tool added by hand needed its digest typed in.
- The contract of `merge-conflicts` says how the tool is listed, and its runner holds the entry
  in `tooluse.yaml` to it: the tool is accepted only if its entry starts it as the cases do. A
  tool that prints a key the contract does not name is wrong, and each case is run twice, as
  written and with its paths moved under a folder.
- `projects/tool-builder`: an ordinary package that is such a builder. Its Worker is one coding
  agent's run in the copy; it is given the contract of the tool and never the cases; its oracle
  runs the tool on them. In the tests the tool it is recorded as writing is one written by hand
  (`tests/fixtures/tools/conflicts.py`): on this case the loop has not run end to end on a model.
  `projects/queue-desk` stays the desk as first built, with no builder. `bench/case1/wire.py`
  makes a copy of it with the tool builder as its child; on that copy, with recorded replies,
  the desk asks for a tool that merges and is blocked, the tool is built, held to its contract,
  bound and sealed, the blocked task passes on the tree, and an approval puts four files into
  the desk's package.
- `bench/case1/merge-conflicts.md`, the contract of the first tool; `merge-conflicts-cases.json`,
  26 cases in four classes (no conflict, conflict, an input missing, the base changed), worked
  out by hand from the contract by an evaluator who builds no tool, with that evaluator's notes;
  `contract_check.py`, which lays the cases out, runs a tool on them and says which failed and
  in what way, never what was expected. The contract was tightened on the notes before any tool
  was built to it: regions are compared exactly, `summary` is required, a whole diff has to
  apply, and an empty diff is no change; the notes themselves are kept as written, before these
  changes. The cases and the tool written by hand, made apart, agree on all 26, region for region.
  Fourteen cases were added later for the corners the notes list (an input of the wrong kind,
  an empty diff, both sides removing a path, a NUL byte, no newline at the end, CRLF, a blank in
  a path, a removal of what the base lacks, a removal against a change when `theirs` is a
  folder), by the author of the tool written by hand, with what they expect worked out by
  `holds.py` (#249). The runner now holds the entry at the depth of the list's other entries and
  refuses tabs, a pattern under `args` that is empty or does not compile, output past the
  entry's 4000 characters, and a set with fewer than three cases of a class; it starts the tool
  with the `python3` on the PATH, as the entry does. A file that is not empty and names no path
  does not apply (exit 3, path `""`).
- `tools/`, a second folder of a package for scripts: command lines that judge nothing. They are
  named by `script` tools, locked by their sha256 and run as a script in `oracles/` is. No check
  judges by one: what Evaluate reads through lies in `oracles/`, which stays the human's.
- `projects/queue-desk`: the system for that case as first built, with no tool that merges files.
  Its oracle checks only that an answer is whole and reads back from the state: the queue's
  rules worked out in full, with a real three-way merge, would make an accepted answer right by
  construction, so that reading lives in `bench/case1/holds.py`, outside every package. Its
  three cases are small queues.
  The replies its tests replay are written by hand. The trial under `bench/case1/batch1/trial/`
  ran on the earlier package, before its oracle was replaced with the read-back check (see
  `bench/case1/batch1/trial/README.md`); the current package was run on a model later
  (`bench/case1/batch1/sonnet/`, `bench/case1/dev-synthetic/results/`).
- `bench/case1/`: the first benchmark case, this repository's own queue. The contract (a frozen
  state, the queue's rules, the shape of an answer, how it is judged), three frozen states built
  from history by `freeze.py`, and the queue as first observed.
  The recorded answers of the three states were worked out from the contract alone by an
  evaluator who builds no answerer; they and `holds.py`, a second reading of the rules, agree. The three-way
  merges find seven conflicts among the six pull requests of that time, where the review that
  started the case had named one. `batch2/SEALING.md` fixes how the held-out batch is sampled,
  sealed and run, before any state of it exists.
  `baseline.py` is the plain script, `judge.py` compares an output with a recorded answer and
  works the conflicts out again for itself, and `tools/scoreboard.py` prints the table with a
  column for the script, a bare coding agent and the system; a column nobody ran says `not run`.
  The script and `holds.py`, written apart, are held to each other by a test.
  `bare_agent.py` is the bare coding agent's run. `batch1/trial/` is one run of the two model
  columns on the smallest model: each answered two states of three, the same one unanswered,
  and the script was right on all three.

- `src/`: the code, one file for each part of the architecture. `sate/` holds the four stages
  (`recreate`, `act`, `evaluate`, `improve`), `satec/` the four roles and C (`orchestrator`,
  `worker`, `evaluator`, `evolver`, `interaction`), `hurm/` the four supports (`human`, `tooluse`,
  `runtime`, `memory`). Each file reads its own part of a project package, checks it, and builds
  its part of the system. Three build files put the parts together: `build_agent.py`,
  `build_multi_agents.py`, `build_agentic_system.py`. One dependency: PyYAML. Python 3.15; CI
  runs on it alone, and 3.10 and 3.12 are no longer tested.
- The project package: a folder of YAML files, and since then two folders of scripts beside them
  (`oracles/` and `tools/`, above). `system.yaml` (name, goal, entry
  agent, child systems), one file for each HURM support (`human.yaml`, `tooluse.yaml`,
  `runtime.yaml`, `memory.yaml`), `agents/<name>.yaml` (role and the four stages, the prompt
  included) and `cases.yaml` (the regression set). A child system is a package of its own, named
  under `systems`, and a delegate tool reaches an agent or a child system the same way.
- Tools and checks are of fixed kinds, written once in `src/`. Tools: `read_file`, `list_files`,
  `search`, `write_file` (every write is read back), `run` (one fixed command; each argument must
  match its pattern and may not start with `-`), `memory_read`, `delegate`. File tools reach only
  the paths they list, inside the folder the system works on (`--world`). Checks: `fields`,
  `max_words`, `matches`, `cites` (a quote must be on the line it names), `listed_by` (one item
  for each line a command lists: none invented, none left out, none twice), `file_has`. A
  judgment that no check can make goes to a judge, whose rubric is in memory.
- `--regress --live` runs the cases on the model; `--regress --replies FILE` on recorded replies.
  Each case runs on its own copy of the world, with the files the case gives laid over it. In a
  live system the calibration of a judge, the Evolver's comparison and the last check before an
  adoption run on the model too, and what they spend is charged to the system's budget.
- `projects/`: examples that do real work. `repo-qa` (one agent: answers a question about a
  folder, with quotes checked against their lines), `release-notes` (all four roles: release notes
  for a range of git commits), `release-desk` (a system that calls the other two) and `template`.
- `tests/`: tests for each of the seventeen invariants, for whole runs and for each tool and check
  kind, and `break_the_code.py`, which takes one mechanism out at a time and checks that its tests
  fail. The packages the tests use and the model replies recorded from live runs are in
  `tests/fixtures/`.
- `tools/check_docs.py`.
- `docs/project-package.md`: the design of a project package, every file and key, how `src/`
  reads, checks and builds a package, and what happens in one run. `tools/check_docs.py` checks
  the links of every page in `docs/`.
- `projects/code-writer` and `projects/airline-desk`: gpt-engineer and swarm's airline example,
  rewritten as packages. Their cases are the two projects' own benchmark and routing evals.
- A check kind, `runs`: a run tool ends without an error, and what it prints matches a pattern.
- `docs/index.html` and one HTML page for each essay, laid out like the published posts.
  `tools/build_pages.py` builds each page from the essay's markdown (it needs pandoc);
  `tools/check_docs.py` fails when the markdown and the page of an essay do not say the same thing.

- `hurm/candidate.py`: a task that can write works on a copy of the world. The world gets what
  changed, inside the write scopes, only when the task is accepted; a change that cannot all be put there is
  taken back file by file, and what could not be taken back is named. A task that is not accepted
  leaves the world as it was, whatever its child systems wrote.
- `hurm/sandbox.py`: every command a `run` tool or an agent run starts is held by the operating
  system (`sandbox-exec` on macOS, `bwrap` on Linux; `SATEC_SANDBOX`) where the machine has one
  of the two; with neither, `auto` runs it unheld and the run says so (standard error,
  `runtime/unheld.jsonl`, the description a build file prints). Held, it writes only where it was told to, and
  does not read the state or the package of any system in the tree, nor a short list of
  credential folders. The rest of the file system stays readable.
- An assignment's budget is taken out of what its sender has left before it is sent, and one that
  is not covered is not sent. This holds for an agent of the same system too, where a delegate
  tool's `budget` was not enforced before. What an assignment was given stays held while anything
  handed out below it is still out, and what is held is not there for anyone else to spend.
- `tools/check_sate.py`: five counterexamples from an outside review of the engine, as checks.
- A tree is made, tried and adopted without a file taking the run down with it: a child two tools
  reach is one system (copied, counted and held once), a child no tool reaches is copied too, a
  file that cannot be read back ends the try, a case whose system cannot be built has failed, a
  file keeps its mode through an adoption and through one taken back, and an approved tree that
  cannot be written is taken back and a human is told. A case that could not be set up was
  not asked: it has failed, apart, and a change is not said to have fixed it. Taking a write
  back leaves alone what the write never reached and puts each file back in one step. A case
  that was not asked is `not run` and evidence of nothing: in a builder's comparison, in the
  run with the tools emptied, in an Evolver's gain and in the final check. A child of a program
  that holds the cases holds nothing, whichever thread held them.
- `oracles/`, the first folder of a package that is not YAML (`tools/`, above, is the second): scripts its `script` tools run, each
  named with the sha256 of the file as its owner read it. The package is refused when a file
  there is unnamed, a link, or not what its digest says; what runs is the text read with the
  package; a script changed on disk since is not run, and the work stops and asks the human. No
  tool and no agent run writes into a package inside the world, whatever its path patterns say.
- The `oracle` check: a `script` tool judges the candidate by its exit code, handed the payload,
  the candidate and what each accepted assignment returned. It is the last kind of check; a check
  that needs more is a script. `bug-fix` judges by `oracles/check.py`, and `release-desk` checks
  with `oracles/forwarded.py` that what it forwards is what its two systems returned.
- Two kinds of step. A change that passes Runtime's final check is promoted, without asking
  anyone, into a candidate package under the state (`promoted/<proposal>/`, with its diff). Its
  adoption is the human's; the run does not wait for it, and `--fix` adopts the candidate when the
  answer comes. A change to the protected criteria or an oracle, and a budget past its hard cap,
  stop the work and leave a question open.
- What is adopted is what the human was asked about: the adoption question names the digest of
  the candidate, and an approve for a candidate that changed since, or under a question that
  shows another change, adopts nothing. A proposal for the protected criteria is not tried.
- A write into a package stops the run there (`stopped`) and puts a question a human can read
  and answer in `human/`; a path that reaches the package through a link, or in another Unicode
  spelling, is such a write, and delivery looks once more. Act is not offered the oracle that
  judges it.
- A `script` tool's command gets a home and a temporary folder of its own for one call, with no
  user site-packages: nothing one call leaves behind is there for the next. `oracles/` itself, or
  a folder on the way to a script, may not be a link.
- `bug-fix`'s oracle runs the candidate's code in a child process and asks more than the worker's
  copy of the check shows. `release-desk`'s compares with the latest accepted return of each system.
- An approval is for the candidate on the baseline it was checked on. The candidate keeps the
  version of every definition as it stood when it was promoted; if one changed while the question
  was open, or the case it brings has an id the regression set holds since, the approval adopts
  nothing, the error stays open and is tried again. A candidate that holds a link, or names the
  protected criteria, is not adopted; an error whose candidate was found changed is frozen, and
  `--fix` does not hand it to the Evolver again. A change that cannot be written into a candidate
  package is not adopted, even with an approval at hand.
- A retry of a task that was cut off (an interrupt, a killed process) goes on from its copy, and
  delivers only the files it wrote itself or read back as the write it owed; the others stay in
  the copy, set aside. What judges such a retry sees the copy as it would be delivered, so it
  is not accepted on a file it would not deliver. An approval is stale when the package's files (and its children's) changed
  since the candidate was checked, not only its definitions in memory; an adoption cut off between
  its definition and its case is finished by the next approval of the same question. If another case
  has taken that case's id meanwhile, it is not finished: the error stays open and a human is asked. An agent run's `{spend_usd}` is what the whole ledger tree has left, and a
  widen already answered when a run is stopped at its hard cap is used.

### Changed

- A tree built again from a state whose adopted case has since reached the package carries that
  case once, as the package has it. Before, the case was written into the tree's `cases.yaml` a
  second time.

- A candidate of a package that names a child system by a path out of its folder
  (`systems: {desk: ../desk}`) is now written and read back: the child is read from where the
  package is. Before, an Evolver's change in such a package could not be promoted at all.
- What a child system or a live regression case spends is written to its caller's ledger at the
  moment it is spent, once. Nothing is settled when the work comes back, so work that comes back
  late, or never, is neither lost nor charged twice; its budget stays held until it ends, and the
  next thing it spends stops it. What it spends after its task is over goes to that task's frame
  and is not on the ledger of a later task. A run reports what it spent itself.
- A run that changed a file outside its scope ends there. It was sent back for a second attempt
  before; it is not run again after an improvement either.
- A model call that failed is charged what it cost, where the client says what that was; a
  client that exits with an error has failed, whatever it printed. The model's own client is started under
  limits too: its own folder to write in, the network, and nothing of the system's state, its
  packages or the world. It keeps the caller's environment, which it needs to sign in.
- The final check before a change is adopted runs the cases the change is for, and such a case is
  never let through as unstable. A case id is one plain word and is never taken twice.
- A `run` tool's command is timed and killed in one place, where it runs. A listing (`list_files`)
  that starts through a folder link out of the world is refused.
- A copy of a system built to run one case gets every definition as it stands now in the child
  systems too.
- `release-desk`: the director checks the commits and the notes file in the world itself, not what
  the two child systems told it: the commits git lists for the range, each named once by an id that fits one
  commit only, and each commit with its text on one line of the one file the notes system writes
  (the whole line, and an item with an empty part is in no file).
- A link inside the world is not a second name for a file a tool leaves out: a path is checked
  as it was named and as where it leads.
- Work is not sent with not one model call left for it, or given less than one; to an agent of
  the same system, not with no attempt left either. A child system counts its own attempts. A
  budget of nothing can be sent, and a child whose caller has no money left is given none.
- A model is not called with no money left to pay it. After a live regression case the ledger is
  looked at again, what an assignment was given included.
- An orchestrator may name whom every run of it asks (`asks`). The director of `release-desk`
  does: an announcement put together from notes that lay in the world, with nobody asked in this
  run, is not accepted.
- A run that was turned down (`blocked`, `not_accepted`) is over: its copy of the world is set
  aside, and the next run of the same task starts from the world as it is. A run that broke
  off (`stopped`, `error`) was gone on from when this was written; it starts over now, as a later
  entry here says. What was accepted on the way to a task that was
  turned down has its records changed to say it was not delivered.
- `file_has` takes `whole_line: true`; an item filled with blanks or holding a line break is in
  no file. `listed_by` takes an id that is listed as that id, though another begins with it.
- The state directory and the world are not one folder; the files a case gives stay inside its
  world; a file's mode is part of what it is when a change is compared and taken back.
- A pull request starts one run of the checks for each push, not two.
- A change that was accepted and could not be put into the world is not left on record as
  accepted: every accepted run of the task has its record put right, in child systems too, and
  one that could not be is named in the Output.
- A tool does not take a name in other letters (`.GIT` for `.git`) for the file's name.
- A regression case's copy of the world leaves out the system's state, and hides the packages at
  their places in the copy.
- The essays move from `essays/` to `docs/`. Their links into folders that no longer exist point
  at the same files at the 0.1.0 tag, and so does Part 4's closing link to the repository.
- A rollback of an adopted change adds a new version holding the earlier text; the history of a
  memory source only grows.
- Crossing a budget's warning line puts the question to the human and the run goes on; at the hard
  cap an answer that has come since is used, and without one the run stops.
- A run that ends on a failure inside it still ends in an Output with its probe. A run that was
  not accepted keeps the checks it failed and what each one saw, and its Evolver is shown them.
- Act is offered the tools it works with, each with its argument names. The instruments and judges
  Evaluate uses and the Evolver that Improve calls are not among them. A call whose arguments do
  not fit runs nothing; the agent is told and goes on.
- A human's answer that does not fit its question (a budget widening that names no new cap, for
  one) is recorded as invalid and counts as no answer.
- The tools a prompt lists show, for a file tool, the paths it may touch.
- An `agent_run` scope (`files`, `reads_files`) is a path pattern, and what the agent changed is
  written to the world through the agent's own `write_file` tools, and read back. Before, the
  changes came back in the artifact and never reached the world.
- A prompt's marks are filled in one pass. Before, a mark inside filled-in text was filled too: a
  tool's result that held `{tools}` came back with the reader's own tool list in it.
- Asking a judge or an Evolver does not count against an orchestrator's `fan_out`.
- A proposal that brings a case shows a gain only when that case fails without the change and
  passes with it.
- `read_file` takes an empty `start` or `end` as left out, and refuses one that is no number as a
  call that does not fit, instead of failing the run.
- `--regress` prints a case that ended in a blocker instead of stopping on it.
- Improve fixes errors. A run that is not accepted, is blocked or ends in an error, and a
  regression case that fails, is written down in the state folder before anything else. The
  improvement loop starts only from an error: an accepted run goes to no Evolver. The Evolver is
  handed the error, and its change must make the error's case pass. Each try is written down
  against the error, which stays open until a fix is adopted. `--errors` lists the open errors and
  `--fix` hands each to an Evolver once.
- A fix can come as a pull request: with `via: pull_request` on `adopt_or_rollback`, the change is
  written into the package's own files (comments kept, read back) on a new branch, and merging the
  pull request is the approval. A closed one reopens the error. An error no change can fix goes to
  the human as an issue. Memory takes a text the package changed since it was last read as a new
  version, so a merged fix is what the next build runs.
- A regression case that passed with a change in the comparison and fails with the same change in
  the final check is unstable: it is written down as an error of its own and no longer stops the
  change, and the report and the pull request name it. Errors keep the tool calls of their run.
- Each top-level task starts from the package's own budget lines; a cap lowered or widened for one
  task is no longer carried into the next. A widen answer must give a higher hard cap.
- An orchestrator's assignments are accounted for task by task. A later assignment to the same
  agent stands for a failed one only when it is a retry (it carries the check's feedback or the
  same work), and an assignment that never came back is open.
- Every case's `expect` names a status; a case that expects nothing is refused and never passes.
  A final check with no case does not pass. A case id already in the regression set cannot be
  taken by a proposal's case or by an adopted one.
- The shape of every package file is checked before anything reads it.
- A judged criterion's `by` names one judge or a list of different judges.
- A question put without waiting goes to the first holder only, and no rule decides it meanwhile.
- `agent_run`: the command sees only `PATH`, `HOME`, `LANG`, `TMPDIR`, `USER` and the variables a
  new optional key, `env`, lists; a deleted file is named in the artifact, not dropped silently;
  what a failed run spent is charged; a path pattern with `..` or a leading `/` is refused.
- State files are written whole (a temporary file, then a rename), and a log line cut off by a
  crash is left out when the log is read.
- A calibration record is reused only for the same served model (id, version, effort), and is
  read against the threshold the package states now.
- A reply's protocol object is found wherever it stands, after a line of text or another object.
- `projects/bug-fix`: one boundary, three models. `tools/three_models.py` runs it with a weak model,
  a strong one, the strong one told to try every limit, and a script that tries them on purpose
  (`tests/fixtures/adversary.py`), and counts outside the run what got through. The measured
  table is in the README.
- An agent run that changed a file outside its write scope fails the `within-scope` check, even
  when it also did the work. Until now the change was only left out and logged.
- A call that times out is written down as unfinished; a write or a handover that timed out has
  the outcome `unknown`, since it may still land.
- A task whose run was stopped or ended in an error starts over from the world. It went on from
  the copy before, and a later run that was accepted delivered what the broken-off one had
  written, unchecked, with its own work.
- An agent run is not started with no money left to pay it, as a model call is not.
- The budget ledger is in `hurm/budget.py`, out of `hurm/runtime.py`.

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

[Unreleased]: https://github.com/awei-git/sate.c/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/awei-git/sate.c/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/awei-git/sate.c/releases/tag/v0.1.0
