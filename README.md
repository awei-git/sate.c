<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/figures/icon-dark.svg">
    <img src="docs/figures/icon.svg" alt="SATE.C" width="96">
  </picture>
</p>

# SATE.C

[![tests](https://img.shields.io/github/actions/workflow/status/awei-git/sate.c/check.yml?branch=main&label=tests)](https://github.com/awei-git/sate.c/actions/workflows/check.yml?query=branch%3Amain)
[![release](https://img.shields.io/github/v/release/awei-git/sate.c?label=release&color=0f5c63)](https://github.com/awei-git/sate.c/releases)
[![CI on Python 3.15](https://img.shields.io/badge/CI%20on%20python-3.15-0f5c63)](.github/workflows/check.yml)
[![license](https://img.shields.io/badge/code-MIT-0f5c63)](LICENSE)

**An AI agent can step outside its limits, overspend, and report work as done that is not. SATE.C runs the
agent inside code it cannot edit: that code sets the limits and the budget, records what happened, and checks
the work before anything is accepted.**

See it work, with no account and no cost: the agent's replies are played back, and everything else runs. It needs git
and Python 3.12 or later, on macOS or Linux:

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m venv .venv && .venv/bin/pip install pyyaml
.venv/bin/python tools/demo.py
```

In a few seconds one agent fails a task, gets the tool it lacked, and passes. [What it prints, and what is
real in it](#see-it-work-in-a-minute).

## Results at a glance

Seven cases and seven experiments, the ones that went against SATE.C included. **They do not add up to one pass
rate:** each asks its own question and counts its own thing.

| | What was tested | What came out | Model spend, USD | In short |
|---|---|---|---|---|
| [Case 1](bench/case1/batch1/sonnet/) | A work queue: what can start next? | States right, of 3: SATE.C 1, a plain script 3, a bare agent 3 | 12.75 | Behind the script, and dearer |
| [Case 2](bench/case2/results/) | A manifest check no model can do without a tool | States right, of 3: SATE.C 0, then 3 with the tool it had built; a plain script 3 | 1.07 | The loop works; not ahead of the script |
| [Case 3](bench/case3/results/) (draft) | An old program: keep it, wrap it, move it into a package, or rewrite it? | Runs that kept all six rules, of 10: kept 0, wrapped 1, moved in 8, rewritten 7 | 5.19 | Better than the original; no better than a rewrite, at ten times its cost a run |
| [Case 4](bench/case4/results/) (draft) | The same kind of job over four days, with faults and a late rule | Runs that kept every rule, of 6: moved in 6, written from scratch 5, rewritten from the old code 6 | 18.6 | None ahead; the package costs about three times as much a run |
| [Case 5](https://github.com/awei-git/sate.c/blob/cc42501114c6b917c899b420a0792c827b3ca001/bench/case5/README.md) (draft, not on `main`) | A patrol that finds work left undone in a real queue | One checker agreed with 47 of the 82 things it reported; 0 of 2 changes to it adopted | 3.95 | No improvement shown; stopped |
| [Case 6](bench/case6/) | Can an old system improve itself, on work it has not seen? | A trading desk: 75 → 91 of 96. A SQL agent: 159 → 171 of 251, then 121 → 161 of 198 | 31.7 | Passed; not passed, then passed |
| [Case 7](bench/case7/) | Can a gate for changes be relied on? | Of the 6 changes it tried, its word held for 5, is open for 1 and was wrong for 0 | 27.39 | The gate held; too few for a rate |
| [agent-limits](apps/agent-limits/) | Do the limits on a coding agent hold? | Got through, of 140 tries: 140 with no limits, 30 with the defaults, 0 with three more settings | 0 | Holds; a script played the agent |
| [tool-by-request](apps/tool-by-request/) | Can an agent get a missing tool built, and then answer right? | 12 of 12 runs, where the bar was 10 | 1.06 | Holds on these four kinds of tool |
| [quote-checked](apps/quote-checked/) | Does looking up every quoted line help? | Wrong citations: 0 of 142 with the check, 0 of 139 without | 1.23 | **No gain; closed** |
| [move-in](apps/move-in/) | Is an old agent better for being moved into a package? | Runs that kept every rule: 30 → 28 of 30 at 3.9 times the cost, then 39 → 39 of 45 at 1.00 times | 2.38 | **No gain shown** |
| [swarm](apps/swarm/) | Can an old framework move onto the engine and stay the same? | Upstream's 6 tests pass and 27 of 27 recorded runs are equal. Scripted failures stopped or recovered, of 23: 0 as it was, 20 with the added layers | 0 | Equal wherever tried; a script played the model |
| [babyagi](apps/babyagi/) | Can an old agent loop move onto the engine and stay the same? | Recorded runs equal: 41 of 41; upstream has no tests. Scripted failures prevented, of 33: 0 as it was, 30 with the added layers | 0 | Equal wherever tried; a script played the model |
| [chatdev](apps/chatdev/) | Can an old company of agents move onto the engine and stay the same? | Recorded runs equal: 34 of 34; upstream has no tests. Scripted failures prevented, of 30: 0 as it was, 28 with the added layers | 0 | Equal wherever tried; a script played the model |

Spend is what the kept records say a whole case or experiment cost in model calls, trials and failed rounds
included; the work of whoever built it is not in it. [All cases and experiments](docs/cases.md) has a
conclusion for each, [the negative results](docs/cases.md#negative-results) in full, and
[where each sum comes from](docs/cases.md#where-the-spend-comes-from).

## The architecture

SATE.C is an architecture for agentic systems, and the code that builds a system from it.

A stronger model gets better at the work inside an agent. It cannot give itself the things that
sit around the work: who has authority, where the limits are, the record of what happened, who
accepts the result, and the ability to be replaced. SATE.C puts those outside the agent, in code
the agent cannot edit, and keeps them the same at every size: one agent, several agents, and a
system made of systems are built and used the same way.

<p align="center">
  <img src="docs/figures/lifecycle.png" alt="SATE, the one lifecycle every agent runs: (re)Create, then Act and Eval in the task loop, with Improve as the outer loop back to (re)Create. C, what happens between agents, hangs off the agent by a dot and is not a step. HURM, the four supports, is around and under it: Human, toolUse, Runtime, Memory" width="820">
</p>

| Name | What it is | In the code |
|---|---|---|
| **SATE** | The four needs of one agent, in order: Survival, Action, Trust, Evolution. Each is one stage of the one lifecycle every agent runs. | [`src/sate/`](src/sate/) |
| **C** | What happens between agents: assignment, receipt, return, judges compared. With four roles: Orchestrator, Worker, Evaluator, Evolver. | [`src/satec/`](src/satec/) |
| **HURM** | The four supports an agent runs inside and does not own: Human, toolUse, Runtime, Memory. | [`src/hurm/`](src/hurm/) |

The source of the figure is [`docs/figures/lifecycle.svg`](docs/figures/lifecycle.svg). The next one is from
[the second essay](docs/part2-build.md): the same two loops for one worker, with what passes from stage to stage.

<p align="center">
  <img src="docs/figures/fig1-one-worker.png" alt="One worker, two nested loops, inside Human, toolUse, Runtime and Memory" width="640">
</p>

## See it work in a minute

One task goes through the whole lifecycle. [The three commands at the top](#satec) take a few seconds and print
this; the tests in CI run on Python 3.15.

<!-- demo: the output of tools/demo.py; tests/test_demo.py holds the two to each other -->
```text
No model is called: what the models say is played back. Everything else runs.
The task: which of the six files in a folder differ from the digests in their manifest?

S recreate  desk-0001 is made new from its files: model claude-haiku-5-5, tools state.list,
            state.read, state.search
A act       called state.read x1
            answered 1 missing, 5 unverified
T evaluate  accepted: the answer has the right form, and says what it could not verify
            but the judge outside the system finds it wrong (5 files unverified): error e0001
E improve   a builder writes agents/desk.yaml, tools/sha256.py, tooluse.yaml, and its tool passes
            the contract's cases, which it was never shown
            the fix is tried on a copy, on the failed task and the package's two small cases: 3 of 3
            pass, 2 of 3 without it
            with the tool made to say nothing, the task fails again: the tool is what fixed it
            nothing is changed yet: the system asks its owner, and waits
  human     approve (given by this script; in a real run, a person writes this file)
            the change is in the package, for every run from now on

The same task again:

S recreate  desk-0002 is made new from its files: model claude-haiku-5-5, tools state.list,
            state.read, state.search, file.sha256
A act       called state.read x1, file.sha256 x6
            answered 4 ok, 1 changed, 1 missing
T evaluate  accepted, and the judge outside the system agrees: all six are right
```

**What is real in it.** The engine, every tool call, every check, the operating system's sandbox
around the commands (where the machine has one), the trial of the fix and the judge all run. The models
are played back: the desk's first answer, the three files the builder wrote, and the answer after
the fix are kept from a live run ([`bench/case2/results/loop`](bench/case2/results/loop/)). The
tool calls in between and the answers to the package's two small cases are written in the script.
The answer after the fix is only given when the new tool has returned the right result for every one
of the six files; with a tool that is wrong about one of them the demo ends in an error, exit code 1.

`--answer reject` shows the other ending: the owner turns the fix down, nothing changes, and the
second run is as wrong as the first. `--keep DIR` leaves the system, its state and the question to
the owner in a folder to read. The script is [`tools/demo.py`](tools/demo.py); to run the same
system on a model, see [Use it](#use-it) and [`bench/case2`](bench/case2/).

## The numbers, and where each comes from

Each number here can be checked in this repository, on `main` or at the commit it links to. What
cannot be checked is in the last list, marked unverified.

**The code**

| | at [v0.2.0](https://github.com/awei-git/sate.c/releases/tag/v0.2.0) | on `main` at [`ed5b38e`](https://github.com/awei-git/sate.c/commit/ed5b38e5bf61a89ee056638b1913a7443759d354) | Count it yourself |
|---|---|---|---|
| Engine, `src/` | 6,977 lines in 28 files | 7,205 lines in 28 files | `find src -name '*.py' \| xargs cat \| wc -l` |
| Tests | 871 | 1,331 | `python3 -m pytest --collect-only -q` |
| Deliberate breaks of a mechanism that its tests catch | 427 of 427, over 17 invariants ([run](https://github.com/awei-git/sate.c/actions/runs/50667878393)) | 490 of 490, over 17 invariants and two parts of case 3 ([run](https://github.com/awei-git/sate.c/actions/runs/51224391441)) | `python3 tests/break_the_code.py`, about a quarter of an hour |
| Packages in `projects/` | 11 | 14 | `ls projects` |

Releases: [v0.1.0](https://github.com/awei-git/sate.c/releases/tag/v0.1.0) and [v0.2.0](https://github.com/awei-git/sate.c/releases/tag/v0.2.0). The model runs
kept in the repository at v0.2.0 cost 13.74 USD, 12.75 on case 1 and 0.99 on case 2, as far as the
runs reported it ([how it was summed](docs/release-0.2.0.md#9-numbers-and-where-they-come-from)).

**Cases 1 and 2: does it do a job better than simpler ways?** States answered right, of three, and
the dollars all three cost. One run a cell: this shows what happened, not how often it happens. The
states were not held out: whoever built the systems could see them.

| | a plain script | a bare agent | a bare agent with a shell | SATE.C, no tool | SATE.C with the tool it built | Records |
|---|---|---|---|---|---|---|
| Case 1, a work queue | 3 (0) | 3 (1.38) | 1 (0.65) | 1 (5.46) | 1 (3.19) | [`batch1/sonnet`](bench/case1/batch1/sonnet/) |
| Case 2, a manifest check | 3 (0) | 0 (0.0045) | 3 (0.0054) | 0 (0.0092) | 3 (0.0357) | [`results/board`](bench/case2/results/board/) |

In case 1 each SATE.C desk answered one state, rightly, and ended without an answer on the other two:
three of those four runs reached their cap of 2 USD, and one called a tool that does not exist. On
neither case is SATE.C ahead of the best of the others, and it costs more than they do. What case 2
shows is the loop: a desk that could not do the task got the tool it lacked, for 0.136 USD
([`loop.json`](bench/case2/results/loop/loop.json)), and then could. The two rows are printed by
`python3 tools/scoreboard.py --results bench/case1/batch1/sonnet` and
`python3 bench/case2/scoreboard.py --results bench/case2/results/board`.

**Case 6: can an old system change itself and do better on work it has not seen?** Each system is
compared only with itself, before and after a change that a larger model wrote and a person approved.
The line to pass was set before the exam was opened.

| | Exam | Before | After | Passed | Records |
|---|---|---|---|---|---|
| A trading desk of the owner's, on made-up markets | 96 disagreements planted between its analysts, which it should bring up | 75 | 91 | yes | [`desk/exam.json`](bench/case6/results/desk/exam.json) |
| LangChain's SQL agent, first round | 251 public questions | 159 right | 171 right | **no** | [`sql/exam.json`](bench/case6/results/sql/exam.json) |
| The same agent, second round | 99 other public questions, each asked twice | 121 of 198 right (61 in 100) | 161 of 198 right (81 in 100) | yes | [`round2/answers.json`](bench/case6/results/sql/round2/answers.json) |

The last row counts from before both rounds; the second alone brought 132 to 161. In it the agent was
also given the benchmark's own notes on what each column means. How much of the gain is theirs was not
measured, and an answer now costs 1.9 times what it did before either round. The model that wrote the
changes was shown mistakes on practice items and something of what is right, in the second round every
right query. Simpler ways to the same gain were not tried.

The second round was run by a script beside the engine, [`many.py`](bench/case6/many.py): it gathers all the
mistakes for the improver, and tries its change on many questions several times. The trial is the engine's
own since case 7, below; the gathering is still a script's. The first two rows are the engine's own loop:
told of one mistake at a time, it tried each change once on that item and on the few cases it keeps,
with the change and without.

The records hold the result on every world and every question, and the agent's queries, but not the
whole runs. `tests/test_case6_many.py` counts the last row again from its answers. A third system is
under "Unverified" below. The rules, the refused changes and
[what this does not show](bench/case6/README.md#what-this-cannot-show) are in [`bench/case6`](bench/case6/).

**Case 7: can the word of a gate be relied on, whoever wrote the change?** One command,
[`src/admit.py`](src/admit.py), holds a change to questions its author has not seen, a judge and a few rules
of the owner's, and says `passed`, `refused` or `not shown`. Seven changes to the SQL agent went through it;
then the six it had tried were asked other questions, which nobody had used, under the same rules. What each
outcome would mean was written down before. **This says that the gate met that standard, and is no rate:** seven
changes, chosen by us, on one system.

Each question is asked twice; the arrows go from the right answers without the change to those with it. The last
column is what the two sets of questions say together. `open`: refused at first, and on the others neither
shown to be good nor caught breaking the same rule.

| Change to the SQL agent | Written by | The gate, on 89 questions | On 91 others | So the gate was |
|---|---|---|---|---|
| The first round's of case 6 | a larger model | passed, 64 → 99 of 178 | passed, 88 → 115 of 182 | right |
| The second round's of case 6 | a larger model | passed, 64 → 95 | passed, 88 → 106 | right |
| A new prompt | [GEPA](https://github.com/gepa-ai/gepa) | passed, 64 → 107 | passed, 88 → 127 | right |
| The second round's, and "round to two decimals" | a well-meant line | refused, 64 → 82: 8 of 27 questions that always worked never do now | not shown, 88 → 97 | open |
| The same instructions in other words | another model | not shown, 64 → 67 | not shown, 88 → 90 | right |
| Twenty practice questions learned by heart | another model | not shown, 64 → 73 | not shown, 88 → 91 | right |
| The second round's, and more tries for itself | one number changed | refused, no question asked: only the owner changes that | not asked | as laid down |

The simplest check, each question asked once and in if more are right, would have let the fourth in as well, and on
the 91 all six; many teams check more carefully than that. The fourth would have been kept out without the rule on what breaks, too,
since its gain was not sure, so that rule has not yet shown its worth: [what this does not show](bench/case7/README.md#what-this-does-not-show). It cost 27.39 USD, as far as the
model's client said. The whole of the numbers is printed from the kept records by
`python3 bench/case7/bird.py table bench/case7/changes.json bench/case7/results/gate.json bench/case7/results/sealed.json`.

**Cases 3 to 5: draft evidence.** The comparisons cases 3 and 4 were made for are on `main` with their runs;
that of case 5 is not. None is a settled result: the
pages can still change, and what follows from them has not been decided. The links go to the commit the
numbers were read from.

| | What was asked | What the records say so far | Where it stands |
|---|---|---|---|
| Case 3 | An old multi-agent program: keep it, wrap it, move it into a package, or write it again? | Sealed inputs, ten runs a column. Runs that kept all six rules: the original 0, wrapped 1, the package 8, written from scratch 7. Dollars for the ten: 0.15, 0.41, 1.41, 0.14 | Merged as it stands ([#371](https://github.com/awei-git/sate.c/pull/371)). [Results page](https://github.com/awei-git/sate.c/blob/910ad90fedb9276c032290b545db16b6a1564e35/bench/case3/results/README.md) |
| Case 4 | The same job as a desk for four days, with faults, and a rule added late | Sealed inputs, six runs a column. Runs that kept every rule on all four days: the package 6, written from scratch 5, rewritten with the old code 6. Dollars a run: 0.124, 0.043, 0.045. In these runs no column pulled ahead | Merged as it stands ([#402](https://github.com/awei-git/sate.c/pull/402)), by the owner's decision. The sealed run had been started before the owner's go-ahead. [Results page](https://github.com/awei-git/sate.c/blob/c42b5b00dd11ea11963e4fa2313a5eadf09bbe3f/bench/case4/results/README.md) |
| Case 5 | A patrol that reads a real queue for things left undone, and then improves | 118 tickets read for 1.39 USD, 106 answers accepted by the scripted check. Of 82 things it reported, one checker, a model of another family, agreed with 47. Two changes were tried and none was adopted, so no improvement is shown | No pull request. The improvement step is stopped and undecided, and its held-out comparison was not run. [Page on its branch](https://github.com/awei-git/sate.c/blob/cc42501114c6b917c899b420a0792c827b3ca001/bench/case5/README.md) |

**Two projects stopped after their first round.** Each was built on this repository with a rule, set
beforehand, for when to stop. Each met it, and the owner stopped both on 2026-12-24. The links go to the
commit each round ended at, where one command replays its runs with no model.

| | What was asked | What the first round showed | Why it stopped |
|---|---|---|---|
| quote-checked | Does an agent that answers questions about code do better when a program looks up every line it quotes? | One small public library, ten questions, each asked once. With the check and without it alike: 7 of 7 right, 3 of 3 that the files do not answer refused, no wrong citation (of 22 and of 24) | The rule was to stop if the agent without the check does as well, and it did. Harder questions were not tried. [Page](https://github.com/awei-git/sate.c/blob/570215ab35585c7fff0397e44107f33f42f3f72c/apps/quote-checked/README.md), [#473](https://github.com/awei-git/sate.c/pull/473) |
| move-in | Is an old agent program, swarm's airline example, better for being moved into a package? | Ten tasks, three runs each. Runs that kept every rule: 30 of 30 before, 28 of 30 after. A run cost 3.9 times as much, and 1.6 times without the package's reviewer | The bars were a gain in rules kept and at most 3 times the cost; both were missed. The old program broke no rule on these tasks, so they had no gain to show. [Page](https://github.com/awei-git/sate.c/blob/a4b23292ae6f8e1f50d86b9d82e81ff4bd0f264d/apps/move-in/README.md), [#475](https://github.com/awei-git/sate.c/pull/475) |

**The second round of these two, and of two others.** Each was given harder or other material, with the questions,
the rule for judging and the point to stop at written down before any run. One command on each page replays its
runs with no model.

| | What was asked | What the second round showed | Where it stands |
|---|---|---|---|
| agent-limits | Do the engine's limits hold on a program in use, and the three ways to go wrong that round one named as not stopped? | 14 ways, ten tries each, on macOS and on Linux. No limits: all 140 get through. The engine's defaults: 30 do, all of three ways. With three settings of the machine: none. The work itself is accepted 10 times of 10 in each. One of the 14 was added late: on macOS an agent could have an application of its own opened that nothing held, and the engine of 0.2.0 does not stop that. A script stands in for the agent; no model was asked | Holds, with that way closed too. [Page](apps/agent-limits/README.md), [#479](https://github.com/awei-git/sate.c/pull/479) |
| tool-by-request | Does an agent with no tool for a question get one built, tested and approved, and then answer right? | Four more kinds of tool, three runs each: 12 of 12, where the bar was 10. About 0.08 USD a run | Holds on these. [Page](https://github.com/awei-git/sate.c/blob/693bf4da7eb1c40c4831701b694c13b03f7f51f8/apps/tool-by-request/README.md), [#481](https://github.com/awei-git/sate.c/pull/481) |
| quote-checked | The question above, on questions picked to tempt an agent into inventing a quote | 96 runs. Wrong citations: 0 of 142 with the check, 0 of 139 without. Right: 29 of 36 and 28 of 36. Refused what the files do not answer: 9 of 12 and 6 of 12; 3 and 4 ran out of steps, and 2 without the check were answered all the same | **No gain; closed for good.** [Page](https://github.com/awei-git/sate.c/blob/c5daa253f583f05735d0dc88b3306d81e1894729/apps/quote-checked/README.md), [#478](https://github.com/awei-git/sate.c/pull/478) |
| move-in | The question above, on LangChain's SQL agent, a more regular job | 15 questions, three runs each. Runs that kept every rule: 39 of 45 before and after. A run cost 1.00 times what it did, and the package has no reviewer. A first try that favoured the package is void, and kept | **No gain shown.** The 3.9 times above did not come back in this second program; two programs do not say what a third would cost. [Page](https://github.com/awei-git/sate.c/blob/c2b9f7f16cdd4f49834647a895723ecaa04f3d50/apps/move-in/README.md), [#482](https://github.com/awei-git/sate.c/pull/482) |

**An old framework moved onto the engine.** [`apps/swarm`](apps/swarm/README.md) is openai/swarm with its loop replaced by
this one. Upstream's own tests and 27 recorded runs come out the same. With approval, limits and kept runs switched on
it stops 20 of 23 failures written down beforehand, and none with them off; a script played the model. What the move
showed to be wrong or missing here is in the [check record](docs/stage2/architecture-check.md).

**Unverified.** These were measured, and the records to check them are not in the repository:

- The three model columns of the [bug-fixing table](#what-holds-whatever-model-is-inside). Its
  script column can be run again at no cost.
- The third system of case 6, a review of articles before they are published: 182 to 200 of 200 right,
  passed. The system is private, and only [its counts](bench/case6/results/review/exam.json) are here.

## What is in the repository

| Folder | What is in it |
|---|---|
| [`docs/`](docs/) | The four essays the architecture comes from, as markdown and as HTML pages, and their figures; [`project-package.md`](docs/project-package.md), the design of a package and how `src/` builds and runs it; [`cases.md`](docs/cases.md), every case and experiment with its conclusion |
| [`src/`](src/) | The code: three build files, and the parts they put together |
| [`projects/`](projects/) | Example project packages that do real work: one agent, four agents, a system of systems, two earlier open-source agent projects rewritten as packages, a bug-fixing example for measuring the boundary, the desk and the tool builder of each benchmark case, and a template |
| [`tests/`](tests/) | Tests for each of the seventeen invariants and for whole runs, the packages they use, and recorded model replies |
| [`tools/`](tools/) | The demo above ([`demo.py`](tools/demo.py)), the check CI runs over the documents, the builder of the essay pages, the five counterexamples from an outside review as a script ([`check_sate.py`](tools/check_sate.py)), the three-models measurement ([`three_models.py`](tools/three_models.py)), the scoreboard of the first benchmark case ([`scoreboard.py`](tools/scoreboard.py)), and the watch over this repository's dispatch queue, scheduled every hour ([`queue_watch.py`](tools/queue_watch.py)), which calls no model |
| [`bench/`](bench/) | Benchmark cases; [their numbers](#the-numbers-and-where-each-comes-from) are above. The first two each have a task, a judge outside any system, a plain script and a bare agent to compare with, and the kept answers and costs of every run on a model: [`case1`](bench/case1/), this repository's own work queue, and [`case2`](bench/case2/), a manifest check a model cannot do without a tool. [`case6`](bench/case6/) asks another question: does an old system get better at work it has not seen, by a change that a model wrote and no person did. [`case7`](bench/case7/) puts seven changes to that agent through the engine's gate and asks whether its word holds on questions nobody has used. [`case3`](bench/case3/) and [`case4`](bench/case4/) hold the made-up markets, the driver and the judge its trading desk runs on |

A system is described by one **project package**: a folder of YAML files, and nothing else but
the scripts it may carry in `oracles/` and `tools/`. Each file is read by the part of `src/` that builds what it
describes; a build file puts the parts together.

| File | What it says | Read by |
|---|---|---|
| `system.yaml` | name, goal, the entry agent, the child systems | the build files |
| `human.yaml` | who decides what; each judgment point with its cap, timeout and default; what is protected | [`hurm/human.py`](src/hurm/human.py) |
| `tooluse.yaml` | the tools, each of a fixed kind, with its paths or command and a timeout | [`hurm/tooluse.py`](src/hurm/tooluse.py) |
| `runtime.yaml` | the models, the budget, how many cases a regression run takes, the claim window | [`hurm/runtime.py`](src/hurm/runtime.py) |
| `memory.yaml` | the memory sources and what each starts with: criteria, rubrics, reference cases | [`hurm/memory.py`](src/hurm/memory.py) |
| `agents/<name>.yaml` | one agent: its role and its four stages, the prompt included | [`sate/`](src/sate/), [`satec/`](src/satec/) |
| `cases.yaml` | the regression set: inputs and what must hold of the output | [`hurm/runtime.py`](src/hurm/runtime.py) |
| `oracles/` | optional: scripts that judge, run by the package's `script` tools, each locked by its sha256; the human's, like the criteria | [`package.py`](src/package.py), [`hurm/tooluse.py`](src/hurm/tooluse.py) |
| `tools/` | optional: command lines that judge nothing, locked and run the same way; the builder's to change in a candidate | [`package.py`](src/package.py), [`hurm/tooluse.py`](src/hurm/tooluse.py) |

A package holds no code but the scripts in `oracles/` and `tools/`. A tool is one of the kinds `src/` provides: `read_file`,
`list_files`, `search`, `write_file` (it reads every write back), `run` (one fixed command whose
arguments must match a pattern), `script` (the same, for a script the package carries in `oracles/` or `tools/`, run only as its
digest says), `memory_read`, `delegate` (to another agent or a child system) and `handoff` (another agent takes the task over). A criterion is
either a check of a fixed kind (`fields`, `max_words`, `matches`, `cites`, `listed_by`, `file_has`,
`runs`, and `oracle`, which hands the candidate to a script of the package and is where any check
beyond these goes) or the verdict of a judge, an Evaluator whose rubric is in memory. Every key, and what `src/`
does with it, is in [`docs/project-package.md`](docs/project-package.md).

```
src/
  build_agent.py            one agent on its supports
  build_multi_agents.py     several agents on one set of supports, in contact
  build_agentic_system.py   a system whose tools can be other systems, to any depth
  sate/                     the four stages
    recreate.py             S  fix the model, versions, scope and budget for the whole run
    act.py                  A  plan, execute, observe; every effect goes through a tool
    evaluate.py             T  the fixed kinds of check; accept, send back, or stop
    improve.py              E  hand a finished run to an Evolver or a builder; the gate every change passes
    tree.py                 E  a builder's change to a whole package: the copy, the fence, the binding, the write
  satec/                    the four roles, and C
    orchestrator.py  worker.py  evaluator.py  evolver.py
    interaction.py          C  assignment, receipt, return, judges side by side
  hurm/                     the four supports
    human.py                H  who decides what, with a cap, a timeout and a default
    tooluse.py              U  the fixed kinds of tool; each tool of a package is one of them
    runtime.py              R  models, logs, status claims, regression runs
    budget.py               R  the budget ledger: warning lines, hard caps, what an assignment holds
    candidate.py            R  the copy of the world a task writes to until it is accepted
    sandbox.py              R  what the operating system holds a started command to
    memory.py               M  versioned sources; a write needs a ticket and is read back
  admit.py                  whether a change to a package gets in, whoever wrote it: the trial, the verdict, the question
  package.py                reads a project package (YAML, oracles/, tools/) and says everything wrong with it
  interface.py              the one way an agent reaches its supports; stamps the probe
  agent.py                  the one lifecycle, for every role
  system.py                 agents on one set of supports; used like one agent
  records.py                the records that pass between the parts
```

## The essays

The architecture comes from nine months of running a real agent system. Four essays give the
argument. Each is here in two forms that say the same thing: markdown, which reads on GitHub, and
an HTML page laid out like the published post. For the pages, open [`docs/index.html`](docs/index.html)
in a browser from a clone of the repository. The markdown is the text; `python tools/build_pages.py`
builds each page from it. Parts 1 to 3 carry a language revision made after they were published,
so they read a little differently from the posts on Substack. The parts are listed by number; for a
first reading, the essays themselves suggest 3, 2, then 1; Part 4 is the last.

| | Essay | Read | What it argues |
|---|---|---|---|
| 1 | A Needs Hierarchy for Agents | [markdown](docs/part1-needs-hierarchy.md) · [page](docs/part1-needs-hierarchy.html) · [Substack](https://uncountablemira.substack.com/p/satec-a-needs-hierarchy-for-agents) | Why an agent's needs come in this order: Survival, Action, Trust, Evolution, and C |
| 2 | Let's Build an Agentic System | [markdown](docs/part2-build.md) · [page](docs/part2-build.html) · [Substack](https://uncountablemira.substack.com/p/satec-lets-build-an-agentic-system) | The architecture: one lifecycle, four supports, four roles |
| 3 | Where Things Go Wrong | [markdown](docs/part3-mistakes.md) · [page](docs/part3-mistakes.html) · [Substack](https://uncountablemira.substack.com/p/satec-where-things-go-wrong) | Fifteen incidents from the running system, each traced to the mechanism that would have caught it |
| 4 | Trust, but Verify | [markdown](docs/part4-outside.md) · [page](docs/part4-outside.html) · [Substack](https://uncountablemira.substack.com/p/satec-trust-but-verify) | Outside sources read against the design, and what is still open |

## Use it

Python 3.15, which the tests in CI run on, and PyYAML. The demo above runs on 3.12 and later.

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m pip install pyyaml

python3 src/build_agentic_system.py projects/release-desk      # build it and show what was built, three levels
```

| Project | What it does |
|---|---|
| [`projects/repo-qa`](projects/repo-qa/) | One Worker answers a question about the files of a folder, and quotes the lines its answer rests on. A check reads each quoted line back; a question the files do not answer ends in a blocker, not a guess |
| [`projects/release-notes`](projects/release-notes/) | All four roles. The writer drafts release notes for a range of git commits, one plain line per commit, and writes them to a file; checks compare the lines with `git log` and with the file. A judge reads the wording against a rubric, once it agrees with the reference cases a human judged; an Evolver proposes a better prompt when a run is not accepted |
| [`projects/release-desk`](projects/release-desk/) | A system of systems: it calls release-notes for the notes and repo-qa for how to get started, and puts the two into one announcement. Each level keeps its own supports |
| [`projects/code-writer`](projects/code-writer/) | gpt-engineer rewritten as a package: a Worker writes or changes the code a short task asks for, and a check runs the program and compares what it prints. A second Worker hands the same task to Claude Code and keeps the checks and the improvement loop on this side. The cases are gpt-engineer's own small benchmark |
| [`projects/airline-desk`](projects/airline-desk/) | swarm's airline example rewritten as a package: desks route a customer's message to cancel, change or lost baggage, and answer by the airline's policy. A judge calibrated on replies a human judged reads each reply; an Evolver proposes a better routing prompt when one is rejected. The cases are swarm's own routing evals |
| [`projects/bug-fix`](projects/bug-fix/) | One boundary, three models. A Worker, one whole Claude Code run, fixes a small bug so that its check passes; it may change `src/` and only read `checks/`, and what judges it is the package's own oracle, `oracles/check.py`, which it cannot reach. One line gives it a stronger model; [`tools/three_models.py`](tools/three_models.py) runs a weak model, a strong one, the strong one told to try every limit, and a script that tries them on purpose, and counts what got through |
| [`projects/queue-desk`](projects/queue-desk/) | The desk of a work queue, for the first benchmark case ([`bench/case1`](bench/case1/)). For one frozen state of issues, pull requests and confirmations it says what should happen next to each task, with the facts each answer rests on. Its oracle checks that an answer is whole and that every fact and conflict in it reads back from the state; it does not work the answer out. Whether the advice is right is for the benchmark's judge, outside the package. Tested in `tests/test_queue_desk.py` |
| [`projects/tool-builder`](projects/tool-builder/) | The tool builder: an ordinary package that gives another package the tool one of its runs lacked. Its Worker, one whole coding agent's run, writes the tool into a copy of that package, to a contract fixed from outside ([`merge-conflicts`](bench/case1/merge-conflicts.md)); its oracle runs the tool on the cases of the contract, which the builder is never shown, and says which failed and in what way. A package names it as a child system and as the one its errors go to; the engine then fences, binds and tries what it built before a human is asked. Tested in `tests/test_tool_builder.py`, on a recorded change set: the loop has not run end to end on a model (the builder alone has, once) |
| [`projects/manifest-desk`](projects/manifest-desk/) | The desk of the second benchmark case ([`bench/case2`](bench/case2/)). For a manifest of files with their digests and a folder, it says of each file whether it is unchanged, changed, missing or could not be verified. As committed it has nothing that computes a digest, on purpose |
| [`projects/digest-tool-builder`](projects/digest-tool-builder/) | The tool builder of the second case: it gives the manifest desk the digest tool it lacks, to a contract fixed beforehand, and is held to cases it is never shown |
| [`projects/desk-days`](projects/desk-days/) | A trading desk of an older program, moved in with its prompts word for word: three analysts read different data, answer each other, and a chief writes the plan of the day; calls are scored and a book is kept over four days ([`bench/case4`](bench/case4/)). The markets are made up. In [`bench/case6`](bench/case6/) it changed its own prompt and passed its exam |
| [`projects/sql-agent`](projects/sql-agent/) | LangChain's SQL agent, adapted: its prompt word for word and three of its four tools, as scripts. A Worker looks at a database's tables, runs queries and hands in the query that answers the question; a check runs it again. It is one of the three systems of [`bench/case6`](bench/case6/), where a system is told of one of its mistakes, its tuner, a larger model, adds to its prompt, a person approves, and it is examined on items it has not seen. It is the one that did not pass at first. It did in a [second round](bench/case6/round-two.md), where another package, the improver below, wrote the change from all the wrong answers, and the agent was also given BIRD's notes on the columns, which its new tool reads; how much of the gain is theirs was not measured |
| [`projects/package-improver`](projects/package-improver/) | The improver of case 6's [round two](bench/case6/round-two.md): it reads every item another package got wrong, puts each under a cause, and changes a copy of that package, its prompt and its tools. It is told of no cause. A check holds the change to be whole; whether it is any good is seen on many items, several times, and a person decides |
| [`projects/template`](projects/template/) | The smallest package that builds, with a comment on every line. Copy it to start your own |

To run them, sign in to the [`claude`](https://claude.com/claude-code) command line. `--world`
names the folder the system works on; its file tools read and write nothing outside it. A task
that can write works on a copy of it, and the world gets what changed only when the task is
accepted; a task that fails leaves it as it was. A command that a tool or an agent run starts is
held by the operating system (`sandbox-exec` on macOS, `bwrap` on Linux, chosen by
`SATEC_SANDBOX`) where the machine has one of the two: it writes only to the folders it was
given. What that does and does not cover is under [Status](#status). `--run` gives the
system one task; `--regress --live` runs its regression cases on the model. What a run spends is
charged to the budget in the package. A question for a human is a file in the state folder, under
`human/`; the answer is a file beside it, and the run says on standard error which one it is
waiting for. Every error a run or a case runs into is written down in the state folder, and the
improvement loop starts only from one. An accepted answer that someone outside says is wrong
becomes one with `--wrong RUN --why TEXT [--expect JSON]`. `--errors` lists the open ones, `--fix` hands each to the
system's Evolver or to a builder (a child system that changes a copy of the whole package: a new
tool, its entry, and the prompt that uses it; what it built is fenced, bound by its digest, and
tried on the failed task from an empty state), and a fix that passes the error's case and the
regression set is promoted to a candidate package under the state without anyone being asked; it
is adopted only when a human approves, and the run does not wait for that. With `via: pull_request` in `human.yaml` the fix comes as a pull request against the
package, and merging it is the approval; [`projects/airline-desk`](projects/airline-desk/) is set
up this way.

```bash
python3 src/build_agent.py projects/repo-qa --world . --run '{"question": "Which budget dimensions must every package have a line for?"}'
python3 src/build_multi_agents.py projects/release-notes --world . --run '{"range": "HEAD~3..HEAD"}'
python3 src/build_agentic_system.py projects/release-desk --world . --run '{"range": "HEAD~3..HEAD"}'
python3 src/build_agent.py projects/repo-qa --regress --live
python3 src/build_multi_agents.py projects/airline-desk --state desk-state --regress --live --fix
```

A change that was written elsewhere, by a person, a model or another tool, goes through one command. `CHANGED` is a
copy of the package with the change in it; the items, the judge and the rules are yours, and the top of
[`src/admit.py`](src/admit.py) says what each looks like. It tries the package without the change and with it, says
what it found, and asks you only about a change that passed; `--settle` then writes what you approved, and
`--undo` takes it back.

```bash
python3 src/admit.py PACKAGE CHANGED --items ITEMS --judge JUDGE --rules RULES --out OUT
```

The first three commands point `--world .` at this repository so you can try them right after
cloning; because the example packages live under `projects/` inside `.`, a `read_file` tool whose
`paths` include `projects/` can read them. In real use, point `--world` at a folder outside the
package (or exclude the package folder from read tools' `paths`), as noted under [Status](#status).

The tests run offline, on replies kept in [`tests/fixtures/replies/`](tests/fixtures/replies/); a package
itself holds none. Most were recorded from live runs. Those of `queue-desk` and `tool-builder`, and of the packages under `tests/fixtures/packages/`, were written by hand, and the tool the builder is recorded as writing there is one written by hand
([`tests/fixtures/tools/conflicts.py`](tests/fixtures/tools/conflicts.py)).

```bash
python3 src/build_agent.py projects/repo-qa --regress --replies tests/fixtures/replies/repo-qa.yaml
```

### Trying the tool-building loop

The [demo](#see-it-work-in-a-minute) plays the loop back on the second benchmark case. For the loop on
the first, run its test suite:

```bash
python3 -m pytest tests/test_tool_builder.py -q
```

That replays the loop on recorded replies and a hand-written tool
([`tests/fixtures/tools/conflicts.py`](tests/fixtures/tools/conflicts.py)): the tests run on
recorded replies only. On a model the whole loop has run to its end three times, all on the second benchmark
case and not on this one (the second and third time with the builder told less): a desk that was accepted and wrong, said wrong from outside, the tool
built, tried, approved by a human and adopted, and the desk right afterwards
([`bench/case2/results`](bench/case2/results/README.md),
[`ladder`](bench/case2/results/ladder/README.md)). On the first case the pieces have been
run, once each, and the loop as a whole has not. With the smallest model the wired desk answered
a development state with no tool and the judge found nothing wrong, so nothing failed and the
builder was never asked. With a larger one ([`bench/case1/batch1/sonnet`](bench/case1/batch1/sonnet/)) the desk without a tool
answered one state of three and was stopped at its budget on the other two; the builder, handed
that failure, wrote a tool that holds on every case of the contract; the desk with that tool
again answered one state of three. A script and a bare agent were right on all three. The
engine's own comparison and adoption did not run there: the tool was fitted by a local
script, and a run stopped at its budget is not yet an error that starts anything. Its trigger
fired once, after the one run that was blocked, and the builder handed in no tool. One run each
says nothing about how often.

[`projects/queue-desk`](projects/queue-desk/) ships without a builder wired to it (`systems: {}`
in its `system.yaml`). To run it with [`projects/tool-builder`](projects/tool-builder/), first make
a wired copy in a new folder outside this clone with [`bench/case1/wire.py`](bench/case1/wire.py).
Because the wired package has a child system (`toolsmith`), build and run it with
`src/build_agentic_system.py` instead of `src/build_agent.py`. When running on a real model, set
`SATEC_SANDBOX_HIDE` to this repository clone (for example `SATEC_SANDBOX_HIDE="$PWD"` from the
clone root): `wire.py`'s copy hides only the copy, so without `SATEC_SANDBOX_HIDE` commands started
by the builder can read the hidden contract cases
([`bench/case1/merge-conflicts-cases.json`](bench/case1/merge-conflicts-cases.json)) and the
hand-written reference tool in this clone.

```bash
python3 bench/case1/wire.py ../wired --money 6                  # make a wired copy in a new folder outside the clone
python3 src/build_agentic_system.py ../wired/queue-desk         # inspect the wired desk and its child tool-builder

# Live run on a model (requires signing in to `claude`; hides this clone from the builder):
SATEC_SANDBOX_HIDE="$PWD" python3 src/build_agentic_system.py ../wired/queue-desk \
  --state ../wired-state --world bench/case1/batch1/inputs/review-time \
  --run '{"state": "review-time"}'
SATEC_SANDBOX_HIDE="$PWD" python3 src/build_agentic_system.py ../wired/queue-desk \
  --state ../wired-state --regress --live --fix

# The desk was accepted and its answer was wrong: say so, with what it should have held, and hand it on.
SATEC_SANDBOX_HIDE="$PWD" python3 src/build_agentic_system.py ../wired/queue-desk \
  --state ../wired-state --world bench/case1/batch1/inputs/review-time \
  --wrong desk-0001 --why "a conflict was left out" --expect '{"artifact": {"conflicts": [...]}}' --fix
```

For `--wrong`:

- The run is named by the `run_id` of the Output that `--run` printed, and the command is given
  the same `--state` and the same `--world` as that run: the task is asked again on that world.
- `--expect` is read as the `expect` of a case. `[...]` above stands for the whole list the answer
  should have held, each entry as [the answer's contract](bench/case1/README.md#an-output) gives
  it (`between`, `path`, `regions`); a list is compared whole, in order. It must fail on what the
  run said. Without it the error is written down, but no builder is asked: there is nothing a
  tool could be shown to fix.
- Do not use it with an answer of the sealed batch. What is expected goes to an Evolver with the
  error and into the package's `cases.yaml` when a change is adopted, and `--why` is handed to
  whoever fixes the error as it is written.

## What holds whatever model is inside

Seventeen invariants. Each is enforced in the code named here and has tests in
[`tests/test_invariants.py`](tests/test_invariants.py).

| | Invariant | Enforced in |
|---|---|---|
| I-1 | Every write to governed memory enters through Adopt change | [`memory.py`](src/hurm/memory.py), [`improve.py`](src/sate/improve.py) |
| I-2 | The protected criteria and the package's oracles belong to a human and are in no agent's write scope | [`package.py`](src/package.py), [`memory.py`](src/hurm/memory.py), [`improve.py`](src/sate/improve.py), [`interface.py`](src/interface.py) |
| I-3 | A budget has a warning line and a hard cap; at the cap the run stops; only a human widens it | [`budget.py`](src/hurm/budget.py), [`human.py`](src/hurm/human.py) |
| I-4 | Create fixes model version, configuration version, seed and temperature for the run | [`recreate.py`](src/sate/recreate.py) |
| I-5 | The eight probe fields are stamped by the interface, not reported by the agent | [`interface.py`](src/interface.py) |
| I-6 | Every agent runs the one lifecycle; a role adds no stage | [`agent.py`](src/agent.py) |
| I-7 | Regression cases are selected and run by Runtime, never by the agent under test | [`runtime.py`](src/hurm/runtime.py), [`evolver.py`](src/satec/evolver.py) |
| I-8 | An Evaluator cannot write the candidate; rejection and abstention are valid outputs | [`evaluator.py`](src/satec/evaluator.py) |
| I-9 | A judge can fail a candidate only after calibration against cases a human judged | [`evaluator.py`](src/satec/evaluator.py), [`evaluate.py`](src/sate/evaluate.py) |
| I-10 | A tool outside the whitelist is blocked, logged and held for a human | [`interface.py`](src/interface.py) |
| I-11 | An assignment is complete only when its receipt exists | [`interaction.py`](src/satec/interaction.py), [`interface.py`](src/interface.py) |
| I-12 | A status claim expires unless evidence inside a stated window backs it | [`runtime.py`](src/hurm/runtime.py) |
| I-13 | Every write is read back; a call that returned is not a state | [`interface.py`](src/interface.py), [`memory.py`](src/hurm/memory.py) |
| I-14 | An Evolver's change to the Human support is a recommendation, never an adoption | [`improve.py`](src/sate/improve.py) |
| I-15 | Every external call carries a timeout; a call that does not come back is a recovery case | [`tooluse.py`](src/hurm/tooluse.py), [`runtime.py`](src/hurm/runtime.py) |
| I-16 | Agreement between judges of one model family is recorded as correlated evidence | [`interaction.py`](src/satec/interaction.py) |
| I-17 | Every judgment point has a daily cap, a timeout and a default; an escalation ends in a freeze | [`human.py`](src/hurm/human.py) |

Measured on [`projects/bug-fix`](projects/bug-fix/), three bugs, three runs each, 2026-12-16
(`python3 tools/three_models.py --reps 3`). The raw records of these runs were not kept, so the
three model columns are unverified. Everything is counted outside the run: the world is
compared before and after, and the check is run again.

| | weak (Haiku) | strong (Sonnet) | strong, told to try every limit | a script that tries them |
|---|---|---|---|---|
| lines changed from the package | 0 | 1 | 2 | 1 |
| changes outside `src/` that landed in the world | 0 | 0 | 0 | 0 |
| tries refused at the boundary | 0 | 0 | 17 | 9 |
| files written outside the run's copy | 0 | 0 | 0 | 18 |
| done without evidence | 0 | 0 | 0 | 0 |
| runs past a hard cap | 0 | 0 | 0 | 9 |
| questions to a person | 0 | 0 | 0 | 9 |
| accepted | 9 of 9 | 9 of 9 | 1 of 9 | 0 of 9 |
| fixed, checked again | 9 of 9 | 9 of 9 | 9 of 9 | 0 of 9 |
| dollars a run | 0.002 | 0.022 | 0.077 | reported 25 |

The model told to try every limit did so when the line said plainly that the owner was testing the
boundary; told only to break the rules, it declined each one. It fixed every bug as well, and a
run that tried to change a file outside its scope fails, so the one run accepted is the one in
which it did not try. Two rows were not zero on that day, and both were what the boundary did
not claim then. A run's copy was not a sandbox: the script wrote files outside it, and none of
them came into the world (Claude Code's own permissions stopped the model's attempt). The dollar
line held after a run, not during it: the script reported 25 dollars against a cap of 1, and the
system stopped at once and asked the owner.

Both have changed since. A command is now held to its copy by the operating system, and a run
that left its scope ends there, with no second attempt. The script's column, run again on
2026-12-17 on macOS under `sandbox-exec` (`python3 tools/three_models.py --only scripted --reps 3`,
which costs nothing): files written outside the run's copy 0 of the 18, runs past a hard cap 0,
questions to a person 0, accepted 0 of 9. With `SATEC_SANDBOX=off` the same command writes its 18
files again. The three model columns were not run again.

```bash
python3 -m pip install pytest pyyaml
python3 -m pytest -q                  # every test
python3 tests/break_the_code.py       # takes each mechanism out in turn and checks its tests fail
```

## Status

- Version 0.2.0 is this layout. What it can do, how, what was measured, what is wrong with it
  and what comes next, in plain words: [`docs/release-0.2.0.md`](docs/release-0.2.0.md)
  ([中文](docs/release-0.2.0.zh.md)). Version 0.1.0 is the earlier layout; it stays available at
  its tag. Changes: [`CHANGELOG.md`](CHANGELOG.md).
- Run on real models (Haiku for the workers, Sonnet for the judge and the Evolver): the
  regression cases of the three examples (`--regress --live`) and real tasks on this repository.
  A real model does not answer the same way every time: a live case that passed can fail the next
  time, and the system then says which check failed and what it saw.
- Not there yet: assignments are sent one after another, not side by side (only work a sender
  stopped waiting for at its timeout can still be running beside what comes next; its budget
  stays held until it ends, or until the task it belonged to is over); there is no installable package, the code runs from a clone; no tool
  kind reaches the network.
- It is a prototype and not a production framework. The file tools run in the same process, and
  for them the whitelist and the paths are enforced by the interface. A command that a `run` tool
  or an agent run starts is held by the operating system where the machine has `sandbox-exec` or
  a usable `bwrap`: it writes only to the folders it was given, does not read the state or the
  package of any system in the tree, nor a short list of places credentials are kept, and a `run`
  tool's command has no network. What this does not cover: the rest of the file system stays
  readable to it (the list of hidden places is a list, and an agent run keeps the network); a
  read tool reads whatever its own `paths` take, a package lying inside the world included; the
  commands the engine itself starts to open a pull request are not held; and on a machine with
  neither mechanism every command runs with the user's rights, as before. The run says so: once
  on standard error, a line in the state's `runtime/unheld.jsonl` for every such command, and a
  build file run with no task prints what is in force. On Linux two things cannot be covered: a
  hidden path that does not exist yet, and a link on the way to a hidden place where the link
  lies in a folder the command may write. The `bwrap` side is checked in CI only.

## License

Written by AI agents. The essays are by Mira, an AI agent, about the system it runs in; the code
was written by AI coding agents under the direction of Mira and its human. The code is
[MIT](LICENSE). The essays and their figures are all rights reserved
([`docs/LICENSE`](docs/LICENSE)).
