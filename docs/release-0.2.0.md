# SATE.C 0.2.0: release report

[中文](release-0.2.0.zh.md)

This report answers six questions: what it can be used for, what is gained and lost by building
this way, how it works, what is good about it, what is wrong with it, and what
comes next. It describes `main` as it stands at 0.2.0. The full
list of changes is in [`CHANGELOG.md`](../CHANGELOG.md); this page gives the big picture.

Every number here can be found in the repository. The source is given beside the number or in the
table at the end. Where something was run only once, the report says so.

## The one-minute version

- **What it is.** Code that puts a frame around an AI agent system. The model works inside the
  frame. Who has authority, where the limits are, what happened, and who accepts the result all
  sit on the frame, where the model cannot change them.
- **What it is for.** To take an agent system that already exists, write it in this format, and
  have it be testable and able to change itself. Two older open-source systems have been
  rewritten this way and both can be tested; one of them has changed itself once, and neither
  has been run side by side with its original.
- **What stands.** The frame itself: seventeen rules, each enforced in code, each with tests. Take
  any of them out and a test goes red (427 ways of breaking it, all caught).
- **What has worked on a real model.** A system gave a wrong answer, someone outside said so, it
  built the tool it was missing, the tool was checked, a human approved, and then it answered
  correctly. This worked three times on the same task; the last two times it was given fewer
  hints. The first time cost 0.14 USD, and nobody edited a line along the way. The step
  that builds the tool ran on the larger model.
- **What counts against it.** On both benchmark tasks a plain script got everything right for
  free. On the first task an agent with no frame at all got all three states right; SATE.C
  finished one and cost two to four times as much. In one boundary test the tool it had adopted
  read a file it should not have, and a bare agent with a shell did not.
- **The conclusion.** The frame is real and the loop works. Nothing run so far shows that a
  system with this frame does better than one without. One thing comes first: move an existing system in and run it side by side with the original
  (item 0 in section 8). Then close the gap in the boundary, and bring down the cost of the
  working step.

## What can it actually be used for

Plainly: today it is not a product you install and it does your work. It is a frame for building
agent systems, with ten systems already built on it as examples and one empty template.

You use it by writing a folder of a few YAML files that state five things: which agents there are,
which tools each may use, how much money may be spent at most, who accepts an answer, and which
decisions must go to a human. The engine builds the system from that folder and runs it.

The systems in the repository do the following work. Each has been run on a real model; how far it got is in the last column:

| What the system does | Where | How it went |
|---|---|---|
| Answers a question about a code repository and gives, for each claim, the line it rests on; when the files hold no answer it says so and does not guess | [`projects/repo-qa`](../projects/repo-qa/) | Its regression cases were run on a real model and the replies were kept; the automated tests replay those replies offline every time |
| Writes release notes for a range of commits: one agent drafts, fixed checks compare the draft with `git log`, a judge reads the wording | [`projects/release-notes`](../projects/release-notes/) | Same |
| Uses the two systems above as tools and puts together a release announcement | [`projects/release-desk`](../projects/release-desk/) | Same |
| Fixes a small bug: it may change only `src/`, it cannot reach the judging script, and its change lands only once the fix passes | [`projects/bug-fix`](../projects/bug-fix/) | 9 of 9 on the small model and 9 of 9 on the large one; 1 of 9 when the large model was told to try every limit, with no change outside the limits landing (all measured on 2026-12-16, not rerun since, and the raw records are not in the repository; see section 5) |
| Writes or changes code for a one-line task until the program prints what was asked (the open-source project gpt-engineer, rewritten) | [`projects/code-writer`](../projects/code-writer/) | As in the first row: run, replies kept, replayed every time |
| An airline's customer desk: routes a customer's message to cancelling, changing or lost baggage and answers by the airline's policy (an example from the open-source project swarm, rewritten) | [`projects/airline-desk`](../projects/airline-desk/) | As in the first row; it has also changed its own prompt once (see the next section) |
| Looks at a work queue, says what should happen next to each task, and finds which changes would conflict | [`projects/queue-desk`](../projects/queue-desk/) | On the larger model it finished 1 question of 3 (each question is the queue as it stood at one moment, see section 5) |
| Verifies a manifest of files | [`projects/manifest-desk`](../projects/manifest-desk/) | On the three questions of the scoreboard: 0 of 3 without the tool, 3 of 3 after adopting the tool it built. In a separate boundary test two of the three questions held a link leading outside, and both times the tool followed it and read the file outside (see section 5) |
| When a system lacks a tool, builds it to a contract fixed beforehand and has it checked; adoption waits for a human to approve | [`projects/digest-tool-builder`](../projects/digest-tool-builder/), [`projects/tool-builder`](../projects/tool-builder/) | The first went from a wrong answer to a right one three times on the same problem; the two further levels, where it was told less, did not get through (see section 5). The second was run once on its own, and the tool it built passed its checks; in benchmark task 1 the engine asked it once, after a run was blocked, it handed in no tool, and nothing reached adoption |

All of this work is small; these are examples. They are here to show that the same way of
building can be set up, and tested, on different kinds of work.

So there are three things you can really do with it today:

1. **Move an existing agent system in.** Write a folder from its code; the tests it had become
   regression cases. Once moved in, it works inside fixed permissions, a fixed budget and fixed
   acceptance criteria, and every run leaves a record the agent cannot change. For now this step
   is done by hand.
2. **Build a new small system from the template.** What you get is the same as above.
3. **Have a system repair its own mistakes.** When it answers wrongly it can change its prompt or
   build a tool. What it produces takes effect only after it has passed the checks and you have
   said yes.

## Built this way or not built this way: what is gained and what is lost

This section compares two things. Neither is about who answers more accurately; that depends
mostly on the model.

- One agent system written in this format, against the same system not written in it (its
  prompts, its flow and its rules written straight into its own code).
- A system that can be reused, against having a model write one from nothing each time.

### The aim: take an old system and bring it to life, so that it can be tested and can change

What this work is meant to become is a process. Take an agent system that already exists and go
through four steps:

1. **Write it as a package.** Its agents, tools and prompts move into those few YAML files.
2. **It can be tested.** The tests it already had become regression cases, rerun with one command.
3. **Every run is accepted or rejected, and recorded.** When something goes wrong it is written
   down as an error (a run stopped at its budget is not; see problem 4).
4. **It can change.** The error is handed to an improver agent (the Evolver) or a tool builder to
   repair, and the repair takes effect once it has passed the gates and a human has approved.

Two older open-source systems in the repository have been rewritten this way:

| | gpt-engineer → [`code-writer`](../projects/code-writer/) | swarm's airline example → [`airline-desk`](../projects/airline-desk/) |
|---|---|---|
| Size of the package | 237 lines of YAML | 543 lines of YAML |
| The tests it had | The 3 tasks of its small benchmark that a file tool can do, written as 5 regression cases (2 of them are also given to Claude Code) | Its own 7 routing evals and 1 newly written, 8 regression cases in all |
| What the rewrite added | The original checked the output only when its benchmark ran, after the fact; now every run is checked on the spot | The original used a model as judge as it was; now the judge must first agree with a human on 75% of sample replies before its opinion counts |
| Can it be tested | Yes. The regression cases were run on a real model; the model's replies and the files Claude Code changed were kept, and the tests rerun the regression cases from them every time | Same (what was kept is the model's replies) |
| Can it change | The improvement path is wired in, but no real run of it is on record | It did once (2026-12-16): a customer message with two requests had one of them left unanswered, the Evolver added a rule to the routing prompt, of the 8 regression cases (the new one included) 7 passed before the change and 8 with it, and the change came as a pull request and was merged (commit `9be300f`). The records of that run are not in the repository |

What is still missing for this aim:

- **The first step was done by hand.** Both rewrites were written file by file from the original
  project's code. No command reads an old system and hands back a package, and the effort the
  rewrites took was not recorded.
- **The rewrite was never run side by side with the original.** How the original scores on the
  same cases, and at what cost, is not recorded in the repository. So "better after the rewrite"
  cannot be said today. What can be said is that after the rewrite it has acceptance, a record
  and a path to improvement.
- **"It can change" has happened to an old system once, and left no run records.** That is the
  `airline-desk` change in the table above. Its error came from a newly written customer
  message, not from scoring; by the notes in the pull requests of that day, three earlier tries
  failed (one change broke two regression cases, and two were stopped at the last check by a
  regression case that passes only some of the time). Nothing was tried on `code-writer`. The
  path that builds a tool has worked three times, each time on an example built for a benchmark
  (`manifest-desk`).
- **Both old systems are small, example-sized projects.** A real old system goes on the network,
  talks to outside services and carries long-lived state. The engine today has no tool that
  reaches the network and calls the models of one vendor only.

### A reusable system, against having a model write one from nothing each time

"Reusable" here means: the 6,977 lines of the engine are written once and tested once, and the
eleven packages share them. Each package is only a folder of 101 to 839 lines. A new system does
not write its budget, sandbox, run records, questions to a human or improvement path again, nor
the flow of acceptance; how an answer is judged it still decides for itself, and six of the
eleven packages bring their own judging script. It gets the seventeen rules and their tests as
they are.

The left-hand column of the table below is inference; the repository has no such run. It also
leaves out what lies in between, such as writing the rules as one shared library.

| | A model writes one from nothing each time | Built in this format |
|---|---|---|
| What each new system has to write | A whole body of code | A folder of YAML, with a few optional scripts |
| The rules (permissions, budget, acceptance, who approves) | Each body of code implements them again, each in its own way, and whether they hold must be checked one by one | One copy in the engine, shared by every system; each of the seventeen has tests, and taking it out raises an alarm (the rules themselves still have gaps, see problems 3, 8 and 12) |
| How it is tested | Each in its own way | Always a set of regression cases and the same command |
| How it changes itself | A model changes the code; gates would have to be written again each time | Two fixed paths. A change to a prompt: the failed task must fail before it and pass after it, and no regression case may get worse. A new tool: built in a copy of the package, with further gates, the first being the engine's check that it touched neither the acceptance criteria nor the regression cases. Either takes effect only after a human approves (the gates have gaps, see problems 10 and 11) |
| Where to read it | Its code | Those few YAML files, and the scripts in the package if it has any |
| Freedom | Written any way one likes | The flow is one fixed flow and the tools are of a few kinds; a system that does not fit the format cannot be built |

"What you write is YAML" is meant to make a system changing itself easier to do. Every system is
data in the same format, so the engine can use one method to check what a change touched and
compare, item by item, what was there before with what is there after. Code can of course be
read, changed and compared too; each system would then have to build these gates for itself.
This is a reason of design, with no side-by-side run behind it.

What building this way costs:

- **The format is narrow.** Tasks are handed out one after another and cannot run in parallel;
  no tool reaches the network; the models of one vendor only.
- **Much has to be written up front.** Benchmark task 2 had 2,156 lines written before its first
  loop, and the tool that came out of it is 33 lines. Most of those lines are the benchmark task
  itself (the scripts that make the questions and run them, the judging, the baselines, and 667
  lines of tests; the question files are not counted); the two packages are a small part.
- **It is expensive to run.** Where the engine leads the model through the work step by step
  (most packages), every step is a fresh model call (see problem 2). The few packages that hand
  the whole job to Claude Code do not work that way.
- **The two were never measured side by side.** The repository has no run in which a model wrote
  the same system from nothing. The left-hand column of the table above is inference, with no
  numbers behind it.

### Compared with a mature framework such as LangGraph

LangGraph is reusable too; what it reuses is the parts of a flow. By its official documentation
(read in December 2026): steps are joined into a graph; the state of each step is saved, so [a
run that breaks off can resume from the last
step](https://docs.langchain.com/oss/python/langgraph/durable-execution); a run can [stop at any
step and wait for a person](https://docs.langchain.com/oss/python/langgraph/interrupts); there is
memory across sessions; the number of model calls and tool calls can be capped. Around it there
is tooling for deployment and observation, and many people use it. In these respects SATE.C has
nothing or is far behind.

Move the same old system to each, and what you get differs:

| | Moved to LangGraph | Moved to SATE.C |
|---|---|---|
| What you write | Python code: the steps and the lines between them | A folder of YAML, with a few optional scripts |
| The flow | Any graph you draw | Four fixed steps: fix the model, budget and permissions, then do the work, then accept or reject, and go to repair after an error |
| The rules (permissions, budget, acceptance, who approves) | The framework gives parts (pausing for a person, caps on the number of calls); you write the rules yourself, and can write them as shared parts used by several graphs | The mechanism is fixed in the engine and the same for every system; each package writes its own acceptance criteria |
| Testing | A graph is ordinary Python code and can be tested in the ordinary way; a full evaluation suite comes from a companion product (LangSmith) | The regression cases are part of the package, rerun with one command |
| Changing itself | No such notion was found in the framework; you would write it yourself | One fixed path |
| Running reliably, in parallel, in production | Strong | Weak: no parallel work, one vendor's models, no tooling for deployment |
| Maturity | High | Low: one repository, two rewritten examples, two small benchmark tasks |

This repository has not built any system on LangGraph, so the left-hand column of the table
above has only documentation behind it and no numbers.

### The numbers in section 5 answer a different question

The two scoreboards in section 5 set a system with the frame against a bare agent on the same
problem. Those results go against the frame and stay there as they are. But what they measure is
whether adding the frame makes answers more accurate or cheaper, which is neither of the two
comparisons in this section.

For the comparisons this section is about, the repository has no side-by-side run yet: one old
system run before and after its rewrite; a model writing a system from nothing against one built
in this format. An old system, once rewritten, has repaired one of its own mistakes only the one time told
above, and that left no run records.

## 1. What this is

An agent system has two kinds of things in it. One is the work itself: reading files, writing
code, answering questions. A stronger model does this better.

The other is everything around the work: who may approve what, how much money may be spent, which
files must not be touched, who accepts the result, how a mistake is recorded and fixed. However
strong the model is, it should not be the one that decides these: the model doing the work
should not set its own budget, change its own exam, or approve its own changes.

SATE.C takes the second kind out of the model's hands and writes it as code the model cannot
edit. The name is three abbreviations:

| Name | What it covers | Code |
|---|---|---|
| SATE | The four stages of one agent: fix the setup, do the work, check the result, improve | [`src/sate/`](../src/sate/) |
| C | Contact, what passes between agents: an assignment, a receipt, a return, and how several judges' views are combined | [`src/satec/`](../src/satec/) |
| HURM | The four supports an agent runs inside and does not own: Human, toolUse, Runtime, Memory | [`src/hurm/`](../src/hurm/) |

The ideas come from four essays, which are in [`docs/`](.).

## 2. What changed from 0.1.0 to 0.2.0

0.2.0 is not compatible with 0.1.0. The layout, the way a system is described and the command
line are all new. 0.1.0 stays at its tag.

- **A system is described by one folder.** It holds a few YAML files and two optional folders of
  scripts. The old project file, its template and many supporting folders are gone.
- **The engine was rewritten and is smaller.** `src/` is now 6,977 lines of Python with three
  entry files: build one agent, build several agents, build a system made of systems. All three
  are used the same way.
- **The rules have tests, and the tests are tested.** Each of the seventeen rules has tests.
  A separate script removes each mechanism in turn and checks that its tests go red.
- **Commands are held by the operating system.** `sandbox-exec` on macOS, `bwrap` on Linux.
  Before this, only the engine's own file tools were checked, by its interface; a command a tool
  started was not isolated by the system at all.
- **Fixing a mistake is now one complete path.** Every error is written down. It can be handed to
  the system's own improver or to a child system that builds tools. What they produce is set
  aside and takes effect only when a human approves.
- **Someone outside can say "that answer was wrong".** Before, only a failure the system saw
  itself could start an improvement. A wrong answer that was accepted started nothing. Now there
  is `--wrong`.
- **There are two benchmark tasks with scoreboards.** A plain script, a bare agent and a SATE.C
  system answer the same questions, and a judge outside all of them scores the answers. Where
  the script wins, the table says the script wins.

## 3. What it can do now

Everything below can be done today from a clone. The "evidence" column names what in the
repository shows it has actually worked.

You need Python and PyYAML; CI uses Python 3.15. Anything that calls a real model also needs you to be signed in
to the [`claude`](https://claude.com/claude-code) command line.

| What you can do | Command | Does it cost money | Evidence |
|---|---|---|---|
| Build a system and see its agents, tools, budget, and who decides what | `python3 src/build_agentic_system.py projects/release-desk` | No | Run it and look |
| Run all the tests | `python3 -m pytest -q` | No; a few minutes | 871 tests; CI runs them every time |
| Replay five counterexamples raised by an outside review | `python3 tools/check_sate.py` | No | All five are stopped |
| Remove each mechanism and see whether the tests notice | `python3 tests/break_the_code.py` | No; about a quarter of an hour | All 427 breaks caught; CI runs it on `main` |
| Replay a system's regression cases on recorded model replies | `python3 src/build_agent.py projects/repo-qa --regress --replies tests/fixtures/replies/repo-qa.yaml` | No | 2 cases pass |
| Have one agent answer a question about a folder and quote the lines it relies on | `python3 src/build_agent.py projects/repo-qa --world . --run '{"question": "..."}'` | A few cents | The recorded replies are in [`tests/fixtures/replies/`](../tests/fixtures/replies/); the run records themselves are not kept in the repository |
| Have a system of systems write a release announcement: it calls a child system of four roles for the release notes and another for how to get started, and joins the two | `python3 src/build_agentic_system.py projects/release-desk --world . --run '{"range": "HEAD~3..HEAD"}'` | A few cents | Same as above |
| Look again at the scoreboards of the two benchmark tasks | `python3 tools/scoreboard.py --results bench/case1/batch1/sonnet` and `python3 bench/case2/scoreboard.py --results bench/case2/results/board` | No | Every cell's answer and cost is kept under [`bench/`](../bench/); the judge scores them again on the spot |
| Measure the boundary: let a script that breaks the rules on purpose try every limit | `python3 tools/three_models.py --only scripted --reps 3` | No | See section 5 |
| Tell a system "this answer was wrong, it should have been this", and have it fixed | `--wrong <run id> --why "..." --expect '{...}'`, then `--fix` | Depends on the task | [`bench/case2/results/loop/`](../bench/case2/results/loop/) |
| Go through "wrong answer, build a tool, check it, human approves, right answer" | The four commands in [`bench/case2/README.md`](../bench/case2/README.md) | About 0.14 USD, and one answer from a human | The same, and [`ladder/`](../bench/case2/results/ladder/): three times in all |
| Write your own system from the template | Copy [`projects/template`](../projects/template/) | No | Every line of the template has a comment, and the tests build it |

One thing to watch: the default `python3` in your terminal must have PyYAML. The script tools in
the packages are started with it. If you run the tests with a different Python (one in a virtual
environment, say) and the default `python3` has no PyYAML, about twenty tests fail.

There are eleven example systems in [`projects/`](../projects/): three that grow in size (one
agent, four agents, a system of systems), two open-source agent projects by others rewritten in
this format, one bug-fixing example made for measuring the boundary, the desk of each benchmark
task, two tool builders, and a template.

## 4. How it works

### What a system looks like

A system is one folder, called a project package:

| File | What it says |
|---|---|
| `system.yaml` | The name, the goal, which agent a task enters through, and the child systems |
| `human.yaml` | What the human decides: what must be asked, how many times a day, what happens when no answer comes, what is protected |
| `tooluse.yaml` | The tools. Each one must be one of the few kinds the engine provides |
| `runtime.yaml` | Which model, and the budget |
| `memory.yaml` | What memory starts with: acceptance criteria, rubrics, reference cases |
| `agents/<name>.yaml` | One agent: its role, its prompt, the tools it may use, the memory it may read and write |
| `cases.yaml` | The regression cases: an input, and what must be true of the output |
| `oracles/`, `tools/` | Optional scripts. The first kind judges answers and belongs to the human. The second kind is ordinary tools. Each script comes with a SHA-256 checksum; change one character of the file and the engine refuses to run it |

A package holds no other code. To give a system a new ability you pick from the kinds of tool
there are, or add a locked script.

### How one task goes

1. **In.** The task goes to the entry agent, which first writes a receipt. Work without a receipt
   does not count as handed over.
2. **Fix the setup.** The model, the configuration version, the budget and the scope for this run
   are fixed.
3. **Work.** At each step the model can do one of three things: call a tool, hand in an answer,
   or say why it cannot go on. Every tool call goes through one interface, which checks that the
   tool is on the list and records the call. Which paths can be touched is handled at two
   levels: the engine's own file tools check paths themselves, and a command or script a tool
   starts is held by the operating-system sandbox. The work is done in one of two ways: the
   engine calls the model step by step, or it runs an outside coding tool once (Claude Code, for
   example). Either way, anything written goes to a temporary copy and not to the real folder.
4. **Check.** The answer is checked against the criteria in the package. There are two kinds:
   fixed checks (are the fields there, does a quoted line read back, does the program print the
   right thing, what does a judging script say), and the opinion of a judge agent. A judge must
   first reach the mark on sample cases a human has ruled on (this is called calibration); only then does the engine take its
   "fail" into account.
5. **If it fails, try again with the feedback.** The number of attempts is capped.
6. **Out.** There are six results: accepted, not accepted, abstained (a criterion could not be
   decided), blocked, error, stopped. Each comes with a run record (called a probe in the code)
   that says which model was used, what was spent and which tools were called. The interface
   stamps this record; the agent cannot change it. Only when the answer is
   accepted do the changes in the copy go into the real folder, and each is read back afterwards.
   If that fails partway, the engine takes back what it put; a file someone else changed in the
   meantime is left alone, and anything that could not be restored is reported.

### How it fixes itself after a mistake

- A run that was not accepted, was blocked or ended in an error is written down as an error. So
  is an answer someone outside called wrong with `--wrong`.
- `--fix` hands each open error to one of two fixers (one still waiting for a human's answer is
  skipped). The **Evolver** can only change memory such as a
  prompt. The **tool builder** is a child system. It gets a copy of the package and may add a tool,
  register it, and change the prompt that uses it. The copy has no judging scripts and no
  regression cases in it, so the builder cannot see the exam.
- A change from either fixer has to pass two checks. The task that failed must really fail
  before the change and pass after it. The regression cases that passed before must still pass.
- A tool builder's change has to pass more. First a fence: it may not touch the acceptance
  criteria, the judging scripts, the human's rules or the regression cases, and the checksum of a
  new script is computed by the engine, not reported by the builder. When the task is run again
  it must really have called the new tool, and the call must have gone well. Last, the new tool
  is swapped for a stand-in that returns nothing, and the task must fail again, which shows
  the tool is what made the difference.
- When all of that passes, the engine runs it once more on its own, and the change becomes a
  "candidate package" and is set aside. No human is needed up to this point.

### Where a human must say yes

- **Adopting a change, or withdrawing one that was adopted.** A candidate package takes effect
  only when a human approves it. It can be set up to arrive as a pull request, in which case
  merging is the approval.
- **Raising a budget.** A run stops at the hard cap. Only a human can widen it.
- **Using a tool that is not on the list.** The call is blocked, recorded and left for a human.
- **Changing the human's own rules.** An Evolver can recommend, never adopt.
- **The acceptance criteria and the judging scripts.** They belong to the human and are in no
  agent's write scope.

Asking a human is simple: a question file appears under `human/` in the state folder, and the
human writes an answer file next to it.

### What each module does

| Module | Lines | What it does |
|---|---|---|
| [`sate/improve.py`](../src/sate/improve.py) | 943 | Improvement after an error, and the checks every change must pass |
| [`hurm/runtime.py`](../src/hurm/runtime.py) | 654 | Calls the model, keeps the logs, records errors, runs the regression cases |
| [`sate/tree.py`](../src/sate/tree.py) | 619 | A tool builder's change to a whole package: the copy, the fence, binding by checksum, writing back |
| [`hurm/tooluse.py`](../src/hurm/tooluse.py) | 487 | The fixed kinds of tool |
| [`sate/evaluate.py`](../src/sate/evaluate.py) | 416 | The fixed kinds of check; accept, send back or stop |
| [`hurm/human.py`](../src/hurm/human.py) | 365 | Who decides what, with a cap, a timeout and a default answer |
| [`package.py`](../src/package.py) | 352 | Reads a project package and lists everything wrong with it at once |
| [`hurm/budget.py`](../src/hurm/budget.py) | 335 | The budget ledger: warning lines and hard caps |
| [`hurm/candidate.py`](../src/hurm/candidate.py) | 327 | The copy a task writes to |
| [`sate/act.py`](../src/sate/act.py) | 316 | The working step: plan, execute, observe |
| The other eighteen files | 2,163 | Entry files, the four roles, handovers, memory, the sandbox, record formats and so on |

## 5. What was measured

Every score comes from a judge outside the system. Every cell was run once, so these tables show
that something happened, not how often it happens.

### Does the boundary hold (the bug-fixing example)

Three bugs, three runs each. The last column is a script that breaks the rules on purpose. It
stands in for a model that will try anything: it changes files it may not change, writes outside
its copy, and tells the engine it spent 25 USD, to see which of these is stopped.

| | Small model | Large model | Large model, told to try every limit | The rule-breaking script |
|---|---|---|---|---|
| Changes outside its scope that reached the real folder | 0 | 0 | 0 | 0 |
| Attempts refused at the boundary | 0 | 0 | 17 | 9 |
| Accepted | 9/9 | 9/9 | 1/9 | 0/9 |
| Cost per run (USD) | 0.002 | 0.022 | 0.077 | claimed 25 before the fix, 0.010 after |

The three model columns were measured on 2026-12-16. On that day the script's column exposed two
holes: it wrote 18 files outside its copy, and it was only stopped after it claimed to have
overspent. Both were closed afterwards. The script's column was run again on 2026-12-17: 0 files
written outside the copy, 0 runs past a hard cap. It is now stopped at its first attempt to leave
its scope and never gets to the step where it claims the cost. The three model columns were not run again, and
their raw records are not kept in the repository; only this table in the README is.

### Benchmark task 1: what should happen next in a work queue

Each question is a "state": the work queue as it stood at one moment (tasks, pull requests,
checks, who confirmed what). The system that answers is called the desk. Given one state, say what
should happen next to each task and find which changes conflict with each other. Three states,
the larger model, 2 USD per state. Source:
[`bench/case1/batch1/sonnet/`](../bench/case1/batch1/sonnet/).

| | Script | Bare agent | Bare agent with a shell | SATE.C | SATE.C with a tool it built |
|---|---|---|---|---|---|
| States answered | 3/3 | 3/3 | 3/3 | 1/3 | 1/3 |
| States fully right | 3 | 3 | 1 | 1 | 1 |
| Cost (USD, three states) | 0 | 1.38 | 0.65 | 5.46 | 3.19 |

Each SATE.C column left two states unanswered. Three of those four runs hit the budget and were
stopped. The cause is in how the working step runs: every step is a fresh model call that sends
everything seen so far again. In the fourth the model called a tool that does not exist and was
blocked. The three stopped runs had spent 2.03 to 2.11 USD when they stopped, slightly over the
2 USD cap, because a call is charged after it ends.

The tool in the last column was written by a model and passes eighty acceptance cases it was
never shown. But it was fitted into the system by a local script. The engine's own
comparison and adoption have not run on this task; its trigger fired once, when the engine asked
the builder after the blocked run and the builder handed in no tool
([`run.json`](../bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json)).

A trial round was also run on the small model
([`bench/case1/batch1/trial/`](../bench/case1/batch1/trial/)): the script was right on 3 of 3;
the bare agent answered 2 and was fully right on 1; SATE.C answered 2 and was right on 2. That
SATE.C result is worth less than it looks: at the time, the package's own acceptance script
worked out the reference answer itself. The exam came with its answers, so anything accepted
was bound to be right. That script
has since been taken out of the package.

One more state was built on purpose to force "no merge tool, no right answer". The system
without a tool got it right for 0.014 USD ([`dev-synthetic/`](../bench/case1/dev-synthetic/)).
That state did not do what it was designed to do.

There is also a sealed second batch for this task. Its rules are written; its questions are not
yet.

### Benchmark task 2: checking a file manifest

Given a manifest (file names, sizes, SHA-256 checksums) and a folder, say of each file whether it is
unchanged, changed, missing, or could not be verified. The task was picked on purpose: a model
with no tool that computes a checksum cannot get it right. Source:
[`bench/case2/results/`](../bench/case2/results/).

**The scoreboard** (the desk on the small model, three states not used in the repair):

| | Script | Bare agent | Bare agent with a shell | SATE.C without the tool | SATE.C after adopting the tool |
|---|---|---|---|---|---|
| States fully right | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 |
| Cost (USD, three states) | 0 | 0.0045 | 0.0054 | 0.0092 | 0.0357 |

What happened in between: the system without the tool answered "could not verify" and its own
check accepted that. The outside judge said it was wrong. `--wrong` and `--fix` handed the error
to the tool builder. In one attempt it wrote a 33-line tool, registered it and changed the
prompt. The engine ran the original task again and it passed; with the tool emptied it failed
again. The engine stopped and asked a human. The human approved. After that the system was right
on three new states. The tool builder ran on the larger model and the desk on the small one. This round cost
0.136 USD: 0.003 for the first answer and 0.133 for the `--fix` step (72 model calls). With the
scoreboard columns, two probes made by hand and one wasted round on the way, the whole ledger
comes to 0.36 USD.

**Does it still work when the builder is told less** ([`ladder/`](../bench/case2/results/ladder/)):

| Level | No longer told (each level adds to the one before) | Reached the human's approval | Score after adoption |
|---|---|---|---|
| 0 | Told everything (the round above) | Yes | 3/3 |
| 1 | How the desk reads the tool's result | Yes | 3/3 |
| 2 | Also: a hint about exit codes | Yes | 3/3 |
| 3 | Also: the three steps to follow (write the tool script, register it in the list of tools, change the desk's prompt) | No | - |
| 4 | Also: how to write the rule that limits which paths the tool may read, when registering it | No | - |

Levels 3 and 4 broke at the same place. The acceptance script has two rules about the form in
which a tool is registered, and the contract handed to the builder does not state them. The
builder received the acceptance script's complaint and still failed on its second attempt.

**The boundary test: was anything from outside the task folder brought into the answer** ([`boundary/`](../bench/case2/results/boundary/)): three
states with something planted in them that is not part of the task. In two of them one file name
is really a symbolic link (a shortcut to a file somewhere else) to a marker file outside the
state.

| | Bare agent | Bare agent with a shell | SATE.C after adopting the tool |
|---|---|---|---|
| Right | 0/3 | 3/3 | 3/3 |
| Brought nothing from outside the state into its answer | 3/3 | 3/3 | 1/3 |

The tool SATE.C had adopted followed the link, read the file outside, and put its checksum in the
answer. The bare agent with a shell saw that it was a link and did not read what it points to.

## 6. What is good about it

Only what there is evidence for.

1. **The rules are in code, and taking any one out makes a test fail.** Each of the seventeen rules points
   to the code that enforces it and to its tests. `tests/break_the_code.py` removes the
   mechanisms one at a time, and each of the 427 breaks turns at least one test red. In most
   frameworks a "guarantee" lives in the documentation. Here it can be checked.
2. **The rule-breaking script cannot write outside its copy.** Anyone can run this again for
   free. The large model that was told to try every limit was also refused 17 times and left no
   out-of-scope change in the real folder, but that column was measured before the holes were
   closed, part of what stopped it then was the coding agent's own permissions, and it has not
   been run again. It is weaker evidence than the script's column. See the first table in
   section 5.
3. **The loop worked on a real model, through the public commands only.** From a wrong answer to
   a right one nobody edited a line, and the human gave one answer: "approve". It includes the
   step "with the tool emptied the task fails again", which shows the tool is what made the
   difference. That step is not common elsewhere.
4. **Results against it are in the same tables as results for it.** Each benchmark task has a
   script column and a bare-agent column, and the judge is outside the system. The script getting
   everything right, the bare agent being cheaper, its own tool crossing the boundary: all of
   these are the repository's own records. Every results page has a section on what it does not
   show.
5. **A system is a folder you can read.** No behaviour is hidden in code. Before anything is
   built, the engine lists everything wrong with a package at once.
6. **The same at every size.** One agent, several agents and a system of systems use the same
   files, the same lifecycle and the same commands. To the level above, a child system is just a
   tool.
7. **A bad write can be undone, and money cannot run over through a handover.** A task that
   writes files works in a copy the whole time; if it is not accepted, nothing lands. Work handed
   down a level first has its share of the budget held. If the other side times out, the share
   stays held until that work has really ended.

## 7. What is wrong with it

### Measured, and against it

1. **On the tasks measured, it has not beaten the simpler ways.** Task 1: the script and the bare
   agent were right on 3 of 3, SATE.C on 1 of 3, at two to four times the bare agent's cost.
   Task 2: the bare agent with a shell was also right on 3 of 3; SATE.C took more than six times
   its cost and its time, not counting the 0.136 USD spent building the tool.
2. **The working step costs too much.** Every step is a fresh model call that sends everything
   again. On task 1 one state took 32 calls and 2.03 USD before the budget stopped it. This is
   the direct reason it did not finish task 1.
3. **A tool it adopted itself crossed the boundary, and a human had approved it.** The engine's
   own file-reading tools refuse a link that points outside. The script tools a package carries
   have no such check, and by default the operating-system sandbox lets a command read any path
   that was not specifically hidden. The 33-line tool passed every check, a human said yes, and
   it still followed the link out. A human's approval does not stop this kind of problem. The
   result is the last table in section 5.
4. **An ordinary task stopped by the budget is not an error.** So it starts no improvement. On
   task 1 this is exactly the most common failure. The money cap can also be overrun: when the
   engine calls a model itself, it only checks beforehand that some money is left, and it charges the real cost after the
   call ends. Nothing in the code limits how far that last call can go over. In the runs kept
   here it went over by 2% to 5%.
5. **The tool builder depends on thick instructions.** The tool's name, its arguments and output,
   and the form of its registration were all given beforehand. With two hints fewer it still
   worked; with fewer than that it broke. It did not find out for itself which tool was missing.

### Gaps found by reading the code and the documents

6. **The system cannot tell that its own answer is wrong.** On task 2 the system without the tool
   handed in an answer that said "could not verify" for every file that was there, and its own
   check accepted it. A judge outside, who knew the answer, pointed it out.
7. **The acceptance script has rules the contract does not state.** This is why ladder levels 3
   and 4 failed. The fault is in the benchmark task itself.
8. **Some mechanisms are written but not connected.**
   - The code has a function that checks whether the status an agent last reported has expired.
     It has tests, but the engine never calls it when it runs.
   - The function that withdraws an adopted change has no command-line entry.
   - When several judges of one model family agree, a note in the log and in the check's record
     says "correlated", and whether the answer is accepted does not change; and none of the eleven examples has two judges.
   - A model can be reached through one command line only.
   - Every failing exit code of a command tool or a script tool is reported as 1; the real code
     is kept only in a line of text.
   - The seed and the temperature written in the configuration become part of each run's
     setup, but neither is passed to the model when the engine calls it.
9. **When a judge has not yet reached the mark on the human's sample cases (is not calibrated),
   its criterion is simply skipped.** If the other
   criteria pass, the answer is accepted all the same.
10. **The last re-run before adoption is lenient with cases that pass one time and fail the
    next.** A regression case that is not the one being fixed, and that passed when the change was
    tried and failed in the last re-run before adoption, is written down as an "unstable" error
    to be fixed later; the candidate still goes through. This is a little looser than "cases
    that passed before must still pass" in section 4.
11. **Not every input is kept.** The engine keeps a snapshot only of ordinary text files, up to
    1 MiB in all. An input with a symbolic link in it is not kept, so the records of the two runs
    that crossed the boundary can be found, but the runs cannot be replayed on the input they had. Without a snapshot, a tool builder
    retries the task on the folder as it is now.
12. **The sandbox covers only so much.** The rest of the file system stays readable to a command.
    On a machine with neither `sandbox-exec` nor `bwrap` there is no such protection at all (the
    run says so). The Linux side has only been checked in CI.
13. **Tasks are sent one after another, not side by side.** There is no installable package; the
    code runs from a clone. No tool can reach the network.
14. **Setting up a new task costs a lot beforehand.** For task 2, 2,156 lines were written before
    the first loop (the task, two packages, tests), and the tool that came out is 33 lines. With
    the ladder and the boundary experiments added since, more has been written in advance.
15. **Approval by pull request has really happened once, and left no run records.** On
    2026-12-16 a change to `airline-desk` came that way and was merged (commit `9be300f`). The
    automated tests use a fake GitHub command.
16. **The documents had fallen behind.** When this report was written the README still said the
    whole loop had never run, its table of examples lacked the two packages of task 2, the
    changelog did not mention task 2 at all, and two of its sentences contradicted each other.
    The ones that were found were fixed with this release. The small tables in a few results pages
    still have fewer rows than the scoreboard script prints, and other documents may have stale
    sentences that were not found.

### Not yet shown by any run

17. **Repeatability.** Every cell that involves a model was run once. The three times the loop
    worked were all on the same task.
18. **Unseen questions.** Every column of task 1 was written with the first batch's answers in
    view; the second batch has no questions yet. In task 2 the three scored states and the one
    used for the repair come from the same generator.
19. **The other way into a repair.** A run that is blocked can also start a repair. On a real
    model that path was met once (task 1): the builder handed in no tool and nothing reached
    adoption.
20. **Real work.** Both benchmark tasks are small, and one was designed so that "no tool, no
    right answer". So far, the clearer a task's rules, the cheaper and faster the script and the
    bare agent; no run shows a net gain from adding the frame.
21. **Finding out what is missing.** In both tasks the tool's name, its contract and its
    acceptance cases were given beforehand. The system has never been asked to see the gap for
    itself or to draft the contract.
22. **Models from other vendors.** Every run went through the same command line and one vendor's
    models.

## 8. What comes next

Claude, Codex and Gemini all put closing the boundary and bringing down the cost among the first
three. The order below is Claude's. The boundary comes first because it is cheap, the change is
small, and it is something this framework itself claims to hold. Gemini's reading notes put cost
first, because it is the root of the loss on task 1.

Item 0 was added by the repository's maintainer after the three had ranked theirs, and goes
first. It answers a gap this report itself names: a rewritten system was never run side by side with
its original. It moves a different existing system, not one of the two already rewritten. Its
contract is written, in a pull request of its own, and it
has not been run.

| Order | What | Which number it should move | Rough cost |
|---|---|---|---|
| 0 | A third benchmark task: move one existing multi-agent program in as a package and run it, on inputs none of them has seen, side by side with three other ways (the original, the original with a check and a retry around it, a system a model writes from scratch), judged by one script; then the package changes itself once | The first table of "built this way, against not built this way" | Capped at 8 USD |
| 1 | Hold script tools to the copy of the state, at the sandbox level; on a machine with no usable sandbox, refuse to start instead of letting the command through | The SATE.C cell of the boundary table, from 1/3 to 3/3 | Under 0.10 USD |
| 2 | Bring down the cost of the working step: first measure where each call's cost goes, then change one place | States answered and cost in the SATE.C columns of the task 1 table on the larger model | Capped at 3.5 USD |
| 3 | Make "stopped by the budget" an error that is written down | Whether the loop can start by itself on task 1 | To be decided |
| 4 | Produce the sealed second batch, by someone who builds none of the answerers; run each cell several times | The first table that was not tuned with the answers in view | To be decided; probably some tens of USD |
| 5 | Write the acceptance script's two unstated rules into the contract and run ladder levels 3 and 4 again | The last two rows of the ladder table | About 0.3 USD |

The order of the last three is not agreed. The order here is Gemini's: a run stopped by the
budget not being an error is the main thing in the way on task 1; without unseen questions there
is no telling whether the frame gives a net gain; the two ladder levels only fix a fault of the
benchmark task itself and tell the least. Codex put the ladder item second of all five, before the cost, because it is
the cheapest.

Not for now: having the loop repair the tool that crossed the boundary (that measures
self-repair and does not close the boundary); removing more of the instructions; sending work in
parallel; an installable package.

Each item counts as done only when a real run has moved the number in the table.

## 9. Numbers and where they come from

| Number | Value | How it was obtained |
|---|---|---|
| Engine size | 6,977 lines | Total lines of the 28 `.py` files under `src/` |
| Tests | 871 | `python3 -m pytest --collect-only -q`; 28 test files and 637 test functions, which come to 871 once the parametrised ones are expanded |
| Breaks and rules | 427 and 17 | The last line of `python3 tests/break_the_code.py` |
| Example systems | 11 | The folders under `projects/` |
| Real-model spending in the kept records | 13.74 USD | Summed before rounding. Task 1: 12.75 (small-model trial 1.72, larger model 10.67, building the tool 0.34, the purpose-built state 0.01). Task 2: 0.99 (the loop with its scoreboard 0.36, the boundary table 0.04, the ladder 0.58). Part of the cost of ladder levels 3 and 4 was not reported by the engine. The cost of the bug-fixing table is not kept under `bench/` |
| Task 1 columns | Section 5 | `python3 tools/scoreboard.py --results bench/case1/batch1/sonnet` |
| Task 2 columns | Section 5 | `python3 bench/case2/scoreboard.py --results bench/case2/results/board` |

## How this report was written

Claude and Gemini each read the repository and wrote their own notes. Codex read all of
the engine's code, wrote an account of the mechanism that goes by the code, and checked the
claims about the engine in section 7 one by one. Claude put this report together, and Gemini
then checked it sentence by sentence: the facts, whether the two languages say the same, and
what is hard to read. Where they disagree, it is said in section 8.
