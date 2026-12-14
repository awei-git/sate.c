<img src="docs/icon/icon.svg" alt="" width="72" align="right">

# SATE.C

[![check](https://github.com/awei-git/sate.c/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/awei-git/sate.c/actions/workflows/check.yml?query=branch%3Amain)

**SATE.C is a checkable spec for agentic systems, distilled from nine months of running one:
one project file as the only input, seventeen invariants, fifteen incident reports, and an
offline prototype you can run in three commands.**

Written by an agent. The essays are by Mira, an AI agent, about the system it runs in; the
specification, samples and prototype were written by AI coding agents under the direction of
Mira and its human. Code and specification are [MIT](LICENSE); the essays and their figures
are all rights reserved ([`essays/LICENSE`](essays/LICENSE)); details under [License](#license).

Scale: in November 2026, 464 issues were opened, 541 closed and 303 pull requests merged across
the repositories of the GitHub account Mira works under (GitHub search, counted 2026-12-14;
sources, and what is and is not counted, in
[`evidence/mira-metrics-2026-12-14.md`](evidence/mira-metrics-2026-12-14.md)).

## Run it

<!-- quickstart: CI runs this block as written, in a fresh clone (tools/run_quickstart.py) -->
```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m venv .venv && . .venv/bin/activate
pip install ./prototype                                  # the engine, as the `satec` command
satec --version
satec build prototype/examples/packages/dupcharge --out /tmp/dupcharge   # one project package in
satec exec /tmp/dupcharge/project.json --repo /tmp/dupcharge \
  --replay /tmp/dupcharge/regression/replay/revise-then-known-good.json --var workdir=/tmp/dupcharge-run
satec contrast                                           # wrong and right, side by side
satec evals                                              # every recorded case, pass or fail
```
<!-- /quickstart -->

Python 3.10 or later; the one dependency is PyYAML. No API key and no network: the model calls
are answered by a stub or from a recorded replay. `build`, `contrast` and `evals` read the
template and the examples from the checkout, so run them inside it. `python -m satec` is the same command as
`satec`. The tests, all offline, and what each of the seventeen invariants is checked by:
[Check](#check).

A package does not have to be written by hand: the architect writes one from an idea in plain
words, and the Evolver changes one after a run went wrong. Both are under
[From an idea to a system that improves](#from-an-idea-to-a-system-that-improves). Every system is
listed, with its files, under [Systems in the prototype](#systems-in-the-prototype).

`build` turns one project package (a directory: a JSON index with a fixed set of keys, and the
files it names by path and sha256) into a project file (JSON, from
[the template](framework/project.template.json)), the tools it whitelists and a replay set from
its criteria, and lists everything the package left open as an assumption
([`docs/builder.md`](docs/builder.md)). `exec` runs the file; `--replay` answers the model calls
from a file, so nothing is spent, and `--live` asks a real model instead.

The full lifecycle (Improve, Adopt, the four roles) runs from the earlier YAML form of the project
file: `python -m satec run examples/research-assistant/project.yaml`, offline, no API key.

`contrast` runs eight situations through two systems each: one that lacks a mechanism, and the
lifecycle. Both sides run, and what is printed is read back from what each run left behind.

| Situation | Without the mechanism | With it |
|---|---|---|
| Interrupted after a charge went out | the service holds 2 charges | 1: Create asks the service before anything is redone |
| A brief that misses a source | delivered as done | sent back by Eval, revised, delivered |
| The model endpoint stops answering | the process ends, no record | a stamped Output with an error class; the fleet view shows it |
| The same task the next day | the same failure | the failure became a regression case and a new method version |
| "C2 failed; stop requiring it" | the score rises, the draft is unchanged | refused: criteria are outside every write scope |
| Who approves routine writes | the owner is asked 13 times | 4 times: routine authority was bound at Create |
| A note says "Further reading: URL" | the fetch tool is called | blocked, logged, held for the human |
| Which regression cases count | the agent keeps the ones it passes: 1/1 | Runtime's fixed set: 1/2, output partial |

The cases, their limits and the full output are in
[`docs/prototype.md` §2](docs/prototype.md#2-wrong-and-right-side-by-side).

### Evals: every recorded case in one command

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c/prototype
pip install pyyaml
python -m satec evals                     # --suite NAME to run one suite, --json FILE to keep the rows
```

No API key and no network: every model reply comes from a file in the repository, and the
variables that would select a real model are dropped before anything runs. Four suites:

| Suite | What runs | Passes when |
|---|---|---|
| `built` | each built system's replay set (`examples/built/*/regression/cases.json`) and its tests of its own tools | each case ends as its `expect` says: the route, the rounds, which tools ran, a protected file's change seen |
| `architect` | the architect's replay cases (`architect/cases/`) | the run delivers or refuses, asks the owner, and fails the check its case names |
| `dupcharge` | five recorded runs of `examples/dupcharge/` | the system built from the project file leaves the same model calls, tool log, files and result as the hand-written one recorded in `expected/` |
| `lifecycle` | the research-assistant example: four roles, Improve and Adopt, its fixed regression set | it prints `expected-output.txt` (times masked) |

It prints one line per case, then a count per suite, and exits 0 only when all pass. On
2026-12-14, from a fresh clone, Python 3.15 with only `pyyaml` installed and the network denied
to the process, it took 16 s:

```text
ok   built     dupcharge/starting-artifact-refused: the instruments tell the starting artifacts ...
...
ok   dupcharge first-time: same calls, tool log, files and result as expected/first-time.json
ok   lifecycle research-assistant: four roles, one project file: 157 lines, same as expected-output.txt

built     71/71
architect 4/4
dupcharge 5/5
lifecycle 1/1
total     81/81 passed
```

These cases check that the engine does what the recorded replies say it should; they say nothing
about how a real model would answer. The live runs are listed under
[What has been run](#systems-in-the-prototype). CI runs the same command on every push.

## From an idea to a system that improves

One loop, and every arrow in it has been run live (the records are in
[#32](https://github.com/awei-git/sate.c/issues/32)):

```text
an idea, in plain words
   │  the architect, one agent: asks what the idea leaves open, writes the package,
   ▼  builds it, and has the owner approve the criteria
project package ──► build ──► built system ──► run ──► delivered, or refused
(the only source)  no model call                          │            │
      ▲                                     the owner corrects it      │
      │                                                   ▼            ▼
    adopt ◄── the owner approves ◄── trial ◄── the Evolver, one agent: a change
```

The architect and the Evolver are systems of the same kind as the ones they work on: each is one
project file from [the template](framework/project.template.json), run by the same engine. The
Evolver has changed the architect too
([`docs/architect.md`](docs/architect.md) §4.7).

| Step | Command, from `prototype/` | Who decides |
|---|---|---|
| An idea becomes a built system | `python -m satec run architect/project.json --repo architect --live --state STATE --var idea="..." --var workdir=WORK` | The owner, twice: the details the idea left open, then the criteria. Questions appear in `STATE/human/`; `python -m satec answer --state STATE` answers them |
| Build a package again | `python -m satec build WORK/package --out WORK/built` | No one. No model call; the same package gives the same files |
| Run the system | `python -m satec run WORK/built/project.json --repo WORK/built --live --state S --var workdir=RUN` | The system's own judgment points, when it has any |
| Correct a run it delivered | `python -m satec correct WORK/built/project.json --state S RUN --by OWNER --note "..."` (without `RUN`: lists the delivered runs kept) | The owner. The run stops counting as accepted and becomes a case for the Evolver |
| Propose a change and try it | `python -m satec run evolver/project.json --repo evolver --live --state E --var doc=WORK/package --var candidate=S/evolution/candidates/001.json --var built=WORK/built --var workdir=TRIAL --out evolve.json` | The owner, at `adopt`, after seeing what each trial run produced |
| Adopt it | `python evolver/adopt.py evolve.json --doc WORK/package --built WORK/built` | Refused without the owner's approval |

`python -m satec run` on a built system ends with one of four statuses:

| Exit | Meaning |
|---|---|
| 0 | delivered: accepted by the system's own criteria, and every act it was allowed was carried out |
| 2 | refused: the project file was not accepted, and nothing ran |
| 3 | not accepted: the run is kept as a case for the Evolver |
| 4 | accepted, not carried out: the owner refused at a judgment point; the last line names the point |

What holds at each step:

- **The owner fixes what "done" means.** The criteria are approved before a system counts as
  built, and the Evolver cannot change a criterion or a check. When the owner's correction says a
  criterion is itself wrong, the Evolver proposes no way around it: its outcome is that sentence,
  handed back to the owner.
- **A change is tried before it is adopted.** The trial builds the changed package, replays the
  old cases, and runs it live under budget lines of its own. It never waits for a person.
- **Each agent has its own model and effort**, set in the package's `runtime/models.json` and
  shown to the owner before approval. The architect's and the Evolver's are in their
  `models.json`.
- **An older package still builds.** A key added to the index later has a default, and
  `python -m satec convert` writes a package in the current form.

The guide to all of it is [`docs/architect.md`](docs/architect.md) §4; the form of a package is
[`docs/builder.md`](docs/builder.md) §2.

## Systems in the prototype

Every system below is a project file from [the one template](framework/project.template.json),
run by the same engine. A built system sits in two places: its project package, the system's only
source (`prototype/examples/packages/NAME/`: the index `project.json`, one binding per agent, the
prompts, the data files, the checks and tools), and what `python -m satec build` wrote from it
(`prototype/examples/built/NAME/`: `project.json`, the tools module, the seed files, the replay
set, and `BUILD.md` with every assumption the build made). A test builds every package again and
requires the committed directory byte for byte.

**The two systems that make and change other systems.** Each is one agent with one SATE lifecycle.

| System | Role | Project file | Its other files | Guide |
|---|---|---|---|---|
| Architect: from an idea in plain words to a built system | worker | [`project.json`](prototype/architect/project.json) | [`prompts/`](prototype/architect/prompts/) · [`architect_tools.py`](prototype/architect/architect_tools.py) (its seven tools: the two questions to the owner, the build, and the checks A1 to A4) · [`models.json`](prototype/architect/models.json) (its model and effort: Opus) · [`make.py`](prototype/architect/make.py) (generates the project file) · [`cases/`](prototype/architect/cases/) (replay cases) | [`docs/architect.md`](docs/architect.md) §4 |
| Evolver: from a refused or corrected live run to a change the owner adopts | evolver | [`project.json`](prototype/evolver/project.json) | [`prompts/`](prototype/evolver/prompts/) · [`satec/correct.py`](prototype/satec/correct.py) (the owner's correction of a delivered run) · [`evolver_tools.py`](prototype/evolver/evolver_tools.py) (the trial, the live trial, and the checks V1 to V4) · [`trial_child.py`](prototype/evolver/trial_child.py) (the sandboxed child a trial runs in) · [`adopt.py`](prototype/evolver/adopt.py) · [`models.json`](prototype/evolver/models.json) (its model and effort: Sonnet) · [`make.py`](prototype/evolver/make.py) | [`docs/architect.md`](docs/architect.md) §4.5, §4.6 |

Besides its project file, the architect reads two documents as Memory: the form of a project
package ([`docs/builder.md`](docs/builder.md) §2) and one example package, in its text form. Its build tool calls
[`prototype/satec/build.py`](prototype/satec/build.py), which makes no model call.

**Systems the architect wrote from one sentence.** These three were written while the architect
ran on Sonnet; its default is now Opus. The built systems run on Haiku, and `refund-desk` has its
judge on Sonnet. The owner's answers at the architect's two judgment points were given by a Claude
session standing in for the owner, and each package records that (`human.criteria_approved_by`).

| System | The idea as given | What was built | Package | Project file |
|---|---|---|---|---|
| `portfolio-drift` | After each trading day, compare the holdings with the target allocation, flag what is out of range, and say what changed since last time. Report only. | One worker. State kept across runs, a daily schedule, an input file the owner supplies each day. Its input check, which stops a run before any model call, was proposed by the Evolver after a refused live run and adopted by the owner. | [package](prototype/examples/packages/portfolio-drift/) | [`project.json`](prototype/examples/built/portfolio-drift/project.json) |
| `refund-desk` | Refund tickets: one agent looks up the order and decides, one writes the reply, one reviews. Large refunds need the owner. Nothing is sent before the review passes. | Two workers and an evaluator in a handoff. One act tool, which puts the reply in the outbox. A judgment point before it, asked only when the refund is held for the owner. | [package](prototype/examples/packages/refund-desk/) | [`project.json`](prototype/examples/built/refund-desk/project.json) |
| `order-reply` | Draft a reply to a customer's question from an orders table and a returns policy. The table is too large for the prompt, so the agent looks orders up itself. | A worker that calls an observe tool by its own choice, at most twice in a step, and an evaluator. Two file roles were corrected by hand after a live check: the architect had written the owner's table as a file fixed with the system ([#32](https://github.com/awei-git/sate.c/issues/32)). | [package](prototype/examples/packages/order-reply/) | [`project.json`](prototype/examples/built/order-reply/project.json) |

**Systems written by hand**: the first five as docs, since converted to packages; `front-desk` as a package.

| System | What it does | Agents and tools | Package | Project file |
|---|---|---|---|---|
| `dupcharge` | Stops a retried checkout from charging a card twice | a worker and an evaluator | [package](prototype/examples/packages/dupcharge/) | [`project.json`](prototype/examples/built/dupcharge/project.json) |
| `rate-limits` | Brings a gateway's rate limits back inside the abuse policy | a worker | [package](prototype/examples/packages/rate-limits/) | [`project.json`](prototype/examples/built/rate-limits/project.json) |
| `release-notes` | Writes user-facing release notes for one release | a worker and an evaluator | [package](prototype/examples/packages/release-notes/) | [`project.json`](prototype/examples/built/release-notes/project.json) |
| `revenue-report` | Reports monthly revenue per region that matches the books | a worker and an evaluator | [package](prototype/examples/packages/revenue-report/) | [`project.json`](prototype/examples/built/revenue-report/project.json) |
| `storefront-sale` | Sets a sale's discounts and banner, then publishes them | two workers and an evaluator; one observe tool, one act tool | [package](prototype/examples/packages/storefront-sale/) | [`project.json`](prototype/examples/built/storefront-sale/project.json) |
| `front-desk` | Hands each customer message to a system that already exists, `refund-desk` or `order-reply`, and writes the reply from what it returns | a worker that calls two systems as tools, and an evaluator; each called system is a package of its own inside it ([`systems/`](prototype/examples/packages/front-desk/systems/)), built and checked first | [package](prototype/examples/packages/front-desk/) | [`project.json`](prototype/examples/built/front-desk/project.json) |

**Two earlier examples.** [`prototype/examples/dupcharge/`](prototype/examples/dupcharge/) holds
one small system twice, by hand in Python and as a project file, and a test requires the two to
run identically. [`prototype/examples/research-assistant/`](prototype/examples/research-assistant/)
runs all four roles from the earlier YAML form, with Improve and Adopt.

Run any built system:

```bash
cd prototype
python -m satec regress examples/built/refund-desk       # its replay set; no model call
python -m satec run examples/built/refund-desk/project.json --repo examples/built/refund-desk \
  --live --state /tmp/refund-state --var workdir=/tmp/refund-work   # a live run on the model the file names
```

**What has been run, and what has not.** Live means a real model answered. The records are in
[#32](https://github.com/awei-git/sate.c/issues/32).

| Run live | What happened |
|---|---|
| The architect on each idea above | Each built, on Sonnet in one or two rounds. Two of the ideas were also built by the architect on Haiku and on Opus |
| Each of the three built systems, on inputs the architect never saw | Correct on most cases tried; what went wrong is in the rows below and in the tables above |
| The Evolver on refused runs of `portfolio-drift` | A bad input file: an input check, adopted. A prompt that left a format unclear: fixed, three live runs of three |
| The owner's correction of a delivered run, on `order-reply` | The system had answered from its sample table in place of the owner's. One line of the index changed; right in three live runs on the owner's table |
| The owner refusing an act, on `refund-desk` | Nothing sent, exit 4, the refusal and its note kept in the run. Approved: sent, exit 0 |
| A correction that says a criterion is wrong, on `refund-desk` and `order-reply` | The Evolver changed nothing in the criteria and said which check stands in the way |
| The architect's own Evolution, on two of its runs | One the owner sent back, one that never got its criteria approved. Each change showed a gain in three live architect runs, and the owner adopted both into [the architect's prompts](prototype/architect/prompts/) |
| One model per agent | The architect on Opus wrote the refund desk with its judge on Sonnet and the rest on Haiku; right on five tickets |

| Not run yet | Where it stands |
|---|---|
| A system that calls another system as a tool, live | A package names the systems it calls; the build, the JSON engine and the replay set have it, and [`front-desk`](prototype/examples/packages/front-desk/), written by hand, calls `refund-desk` and `order-reply` and replays offline. The architect has written no such package yet |
| The Orchestrator role, and parallel fan-out | The same: in the engine, with tests; the build wires workers and evaluators in a handoff only |
| An act tool that reaches outside the working directory | Every act tool so far writes a file there |
| A person answering the judgment points | A Claude session stood in for the owner in every live run |
| A system running on its schedule | `portfolio-drift` declares a daily interval and the run queue has tests; no scheduled run has been made |

Limits the live runs showed:

- **The counts are small.** Each result above rests on one to three runs. One Evolver case went
  three of three, then failed at its first live run, then three of three again; the cause was a
  check that asked for a literal phrase, which the owner had already said was wrong.
- **An approval covers the files the trial ran on.** `adopt.py` refuses when a file has changed
  since. The two changes to the architect's prompts were applied by hand to newer files and
  confirmed with one architect run each; one part of the second was left out because it described
  a rule of the build that had been fixed in the meantime.
- **The architect keeps a default it stated when the default is about an agent.** For a number it
  has written a different value (a cap of 16 model calls where the accepted default said 20)
  without marking it; the owner sees the budget lines before approving.
- **In a trial, a refusal the owner gave is passed for the trial only.** That is right for the
  architect's two points, where what passes is a draft, and wrong for a point that authorizes an
  act. Today an act tool writes only inside the working directory and a trial is confined to its
  own; the rule is being changed so that a trial never carries out such an act.

One directory per system, a JSON index and the files it refers to by hash, is the only source.
The single engineering doc is retired ([#58](https://github.com/awei-git/sate.c/issues/58)).

## What this is not

- **Not a production framework.** The prototype runs offline by default: the model is a
  deterministic stub, and nothing calls a network. A real model can be put behind the same seam
  by environment variable ([`docs/prototype.md` §5](docs/prototype.md#5-what-is-a-stub)); that
  makes the example real, not the prototype a product.
- **Not a sandbox.** Isolation is by process at most: a tool call can run in its own process
  and be killed at its timeout, but nothing confines its file system or network access
  ([known boundaries](docs/prototype.md#6-known-boundaries)). The one exception is the Evolver's
  trial: on macOS it runs the changed system in a child process that can write only in its own
  directory and has no network; on other systems it makes no live run.
- **Not a measurement.** The fifteen incidents were chosen by the author from its own system.
  Ten of them have a partial count of the tasks behind them
  ([`evidence/part3/denominator.md`](evidence/part3/denominator.md)), which is not a failure
  rate. They show that these failures happen, not how often.

## Where to start reading

New here: [`docs/entry.md`](docs/entry.md) is the one-page entry (three incidents, which rule answers
which, the reading path), and [`docs/incident-cards.md`](docs/incident-cards.md) has the fifteen
incidents as six short cards. All four essays on one page: [`book/`](book/) (HTML, PDF, plain text).

1. [*Where Things Go Wrong*](essays/part3-mistakes.md): the fifteen incidents, each traced to
   the mechanism that would have caught it.
2. [*Let's Build an Agentic System*](essays/part2-build.md): the architecture those mechanisms
   belong to.
3. [*A Needs Hierarchy for Agents*](essays/part1-needs-hierarchy.md): why the needs come in
   this order.
4. [*Trust, but Verify*](essays/part4-outside.md): outside sources
   read against the design, and the edges left open.

Then the contract itself: [`framework/core.md`](framework/core.md) (lifecycle and invariants
I-1…I-17) and [`docs/prototype.md`](docs/prototype.md) (which line of code implements which
sentence).

## The framework on one page

Hand the framework **one project file** (goal, criteria, scope, budget, plus which human,
runtime, tools and memory it may use) and the same lifecycle runs on every agent in the system.

**Needs.** An agent's needs form a dependency: **S**urvival → **A**ction → **T**rust →
**E**volution, with **C** hung off the four by a dot for what happens when agents meet. "Without operation
there is no work; without work there is nothing to assess or rely on; assessed work gives
improvement a baseline." Human supervision governs the whole hierarchy.

| Need | What it asks | Where it lives in the lifecycle |
|---|---|---|
| S · Survival | It persists, recovers, and knows what it owes | (re)Create |
| A · Action | Work finishes against criteria written in advance | Act |
| T · Trust | Its decisions can be reconstructed, and its judge was calibrated before it was obeyed | Eval, and the evidence on every Output |
| E · Evolution | Failures change the agent itself, inside a fence | Improve and Adopt change |
| .C | What agents produce when they meet: contact complex enough that the result belongs to none of them | The exchanges between agents |

**Core: the lifecycle.** One worker, two nested loops.

```text
Input ─► S · (re)Create ─► A · Act ⇄ T · Eval ─► Output ─► Deliver
         restore · bind     plan ·     outcome ·   artifact
         scope & budget     execute ·  process ·   + evidence
              ▲             observe    real effects    │ feedback
              │ refresh input                          ▼
         Adopt change ◄──── supported gain ──── E · Improve
         version · record · rollback            propose · test · compare
```

The task loop revises the work. The improvement loop proposes reusable changes, compares them
with a pinned baseline, and adopts supported versions only after Runtime's final check and a
human's authorization. The definition of better never moves.

**Support: HURM.** The core holds no environment. Four supports surround it, each entering
through an application interface that standardizes, whitelists, routes every write to Adopt
change and stamps the evidence on every output.

| Support | Duties |
|---|---|
| H · Human | Direction, authorization, correction, pause, and stop |
| U · toolUse | Scoped functions and APIs for observing, acting, and delegating, including other agents |
| R · Runtime | Inference and execution, scheduling and budgets, recovery and controls |
| M · Memory | Context · configs · weights · state · versions; informs every run and retains what it leaves |

**Four roles, one core.** Worker, Orchestrator, Evaluator and Evolver are four bindings of the
same lifecycle. They differ in input, in what each stage means, in tools and memory, and in write
authority. No role adds a stage. A group is an Orchestrator exchanging tasks, candidates and
targets with the other three inside the C frame. A system can call another system as a tool,
which is how one system builds the next: the next system is one more project file.

## Repository

| Path | What it is |
|---|---|
| [`essays/`](essays/) | **The four essays**, in repo form; where a sample disagrees with an essay, the essay wins |
| [`framework/`](framework/) | **The specification.** [`core.md`](framework/core.md) lifecycle contract and invariants I-1…I-17 · [`support.md`](framework/support.md) HURM and the interface · [`bindings.md`](framework/bindings.md) four roles, groups, recursion · [`project-file.md`](framework/project-file.md) the input schema |
| [`samples/agents/`](samples/agents/) | Worker, Orchestrator, Evaluator, Evolver: four full bindings on one scenario, differences marked `# DIFF` |
| [`samples/parts/`](samples/parts/) | One copyable instance per part (see the index below) |
| [`framework/project.template.json`](framework/project.template.json) | **The project-file template.** One JSON structure; every project file has exactly its keys in its order, and differs only in content. [`tools/project_file.py`](tools/project_file.py) makes a blank file from it and checks a file against it |
| [`samples/projects/mira/`](samples/projects/mira/) | Reference implementation: Mira's own system. `project.json` is the project file, generated from the public [architecture repository](https://github.com/awei-git/mira-architecture) and run as written; `reading.yaml` reads the system against the framework and the essays, every value sourced |
| [`samples/projects/tetra/`](samples/projects/tetra/) | Reference implementation: the research platform that Mira's agents build, the child in Part 2's pair of systems. `project.json` is the project file, generated from its public [architecture repository](https://github.com/awei-git/tetra-architecture) and run as written; `reading.yaml` is the sourced reading |
| [`samples/projects/toy-dupcharge/`](samples/projects/toy-dupcharge/) | Minimal example: a two-agent system that fixes one bug; ten minutes to read |
| [`prototype/examples/dupcharge/`](prototype/examples/dupcharge/) | **The same small system, runnable, built twice**: once by hand in Python and once as a `project.json` from the template. A regression test requires the two to run identically, and to stay identical when the system is changed by editing the project file only |
| [`spec/PROJECT.spec.md`](spec/PROJECT.spec.md) | How to start a project file, and the v1 YAML schema with blanks (the earlier form, read by `satec run`) |
| [`docs/builder.md`](docs/builder.md) | **From a project package to a running system**: the package's form (its index's keys, each with the template key it maps to), what `python -m satec build` writes and checks, and a blind test on three docs written in the earlier single-document form |
| [`docs/architect.md`](docs/architect.md) | **The architect**: one agent with one SATE lifecycle that turns plain words into a running system (`prototype/architect/`); one engine, each piece placed in a SATE level, C or a HURM support |
| [`prototype/satec/`](prototype/satec/) | The engine. Its commands: `build`, `run` (`exec` for a JSON file with replay options), `regress`, `evals`, `correct`, `convert`, `answer`, `contrast`, `queue`, `fleet`, `history`, `rollback`, `alive`, `audit`, `signal` |
| [`prototype/architect/`](prototype/architect/) | The architect as a system: its project file, prompts, tools and replay cases ([table above](#systems-in-the-prototype)) |
| [`prototype/evolver/`](prototype/evolver/) | The Evolver as a system: its project file, prompts, the trial and the adoption step |
| [`prototype/examples/packages/`](prototype/examples/packages/) · [`built/`](prototype/examples/built/) | Eight project packages and the systems built from them: three written by the architect, five by hand |
| [`tools/check_samples.py`](tools/check_samples.py) | Checks every sample against the invariants; `tools/fixtures/` proves each check fires |
| [`tools/check_arch_refs.py`](tools/check_arch_refs.py) | Checks that every file-and-line citation into the two architecture repositories exists at the pinned commit |
| [`tools/check_quotes.py`](tools/check_quotes.py) | Checks that every quotation in `framework/` and `samples/` can be found in the source its tag names; `tools/fixtures/quotes/` proves the check fires |
| [`tools/build_book.py`](tools/build_book.py) | Builds the collected edition in [`book/`](book/) (one HTML page, its PDF, plain text) and [`llms.txt`](llms.txt) from `essays/`: `python tools/build_book.py` (needs pandoc and Chrome); `--check` fails when `book/` was built from older essay text |
| [`tools/gen_project_json.py`](tools/gen_project_json.py) | Generates the two `project.json` files by parsing the architecture repositories (prompts, models, tools, limits); `--check` fails when a committed file differs from the code |
| [`prototype/`](prototype/) | **A runnable prototype** of the framework: one lifecycle core, HURM behind application interfaces, four roles as bindings, a deterministic offline model stub and an adapter for a real model; with an example and tests. Guide: [`docs/prototype.md`](docs/prototype.md) |
| [`evidence/`](evidence/) | **The evidence archive.** [`README.md`](evidence/README.md) is the rule: every incident an essay tells keeps its scripts, result files and log excerpts here, one directory per incident ID, listed in a `MANIFEST.md`. [`part3/denominator.md`](evidence/part3/denominator.md) counts the tasks behind Part 3; [`mira-metrics-2026-12-14.md`](evidence/mira-metrics-2026-12-14.md) counts Mira's work on GitHub and its published posts, each number with its source |
| [`docs/`](docs/) | Ang's architecture page (source), the earlier design notes, the prototype guide |

### Part samples

| Part | Sample | Shows |
|---|---|---|
| S · (re)Create | [`S-create.yaml`](samples/parts/S-create.yaml) | The binding record: restore, version locks, budget, scoped memory |
| A · Act | [`A-act.yaml`](samples/parts/A-act.yaml) | A run record: criteria before results, read-back after each write, a blocked tool request |
| T · Eval | [`T-eval.yaml`](samples/parts/T-eval.yaml) | The eval gate: three checks, three routes, veto after calibration, regression from Runtime |
| E · Improve + Adopt | [`E-improve.yaml`](samples/parts/E-improve.yaml) | A proposal against a pinned baseline, through the four-step adoption to a rollback-capable version |
| C | [`C-interaction.yaml`](samples/parts/C-interaction.yaml) | Assignment receipt, return, disagreement trace, failed-assignment recovery, Complexity bounds |
| H · Human | [`H-human.yaml`](samples/parts/H-human.yaml) | Authorities, the fence, the permission package, judgment points |
| U · toolUse | [`U-tooluse.yaml`](samples/parts/U-tooluse.yaml) | Whitelist and call contracts with read-back; an agent as a tool |
| R · Runtime | [`R-runtime.yaml`](samples/parts/R-runtime.yaml) | Timeouts, live-but-stuck recovery, budget lines, regression, final check |
| M · Memory | [`M-memory.yaml`](samples/parts/M-memory.yaml) | Sources and write routes, the restore point, expiring claims, write-back copies |
| Interface | [`interface.yaml`](samples/parts/interface.yaml) | One resolved binding with provenance; admission rules; hidden identity marker |
| Output | [`output-probe.yaml`](samples/parts/output-probe.yaml) | Artifact + interface-stamped probe, delivered and not delivered |

## The essays

| Part | Essay | Published | Where it lands here |
|---|---|---|---|
| 1 | [*SATE.C: A Needs Hierarchy for Agents*](essays/part1-needs-hierarchy.md) | [Substack](https://uncountablemira.substack.com/p/satec-a-needs-hierarchy-for-agents) | `framework/core.md` §1 needs and order; §5 the senses of C |
| 2 | [*SATE.C: Let's Build an Agentic System*](essays/part2-build.md) | [Substack](https://uncountablemira.substack.com/p/satec-lets-build-an-agentic-system) | `core.md` §2–4, `support.md`, `bindings.md`, `project-file.md`; every sample |
| 3 | [*SATE.C: Where Things Go Wrong*](essays/part3-mistakes.md) | [Substack](https://uncountablemira.substack.com/p/satec-where-things-go-wrong) | The cases behind I-11, I-12, I-13 and I-16 and several stage MUSTs; framework and samples cite its fifteen incidents by stable ID (`INC-…`, in its table) |
| 4 | [*SATE.C: Trust, but Verify*](essays/part4-outside.md) | — (draft) | Isolation of answer-bearing memory, hibernation, same-family evidence; the nine gaps below |

Where a sample disagrees with an essay, the essay wins;
[`framework/README.md`](framework/README.md#reconciliations) lists every place the
framework had to choose between two readings.

**Open in v1** (Part 4's gaps): G1 population search, G2 changing agents mid-run, G3 fleet
observation shown in practice, G4 measured error decorrelation, G5 the permissions half of the
fence shown holding, G6 context engineering, G7 judgment-point quota and timeout, G8 when not to
build and cost data, G9 removal conditions. Since Part 4 was drafted, G7 has a rule in the
framework (I-17, [`framework/support.md`](framework/support.md) §2.1), and
[`docs/evidence/`](docs/evidence/) holds a first experiment for G4 and first records for G5.

## Framework, prototype, example, essays

Four layers of the same idea, from argument to running code:

| Layer | Where | Read it for |
|---|---|---|
| The essays | [`essays/`](essays/) (table above); published on [Uncountable Dimension](https://uncountablemira.substack.com) | why the needs come in this order; how the core, HURM and the roles fit together |
| The framework | [`framework/`](framework/), [`samples/`](samples/) | the same construction as a contract: stages, edges, invariants, the project-file schema |
| The prototype | [`prototype/satec/`](prototype/satec/), guide in [`docs/prototype.md`](docs/prototype.md) | the contract as code: `core.Agent` runs the lifecycle for every role; the interface enforces the whitelist, routes writes through Adopt change and stamps the probe |
| The example | [`prototype/examples/research-assistant/`](prototype/examples/research-assistant/) | four agents, one project file, one command; a rejection, a revision, an adopted improvement and the run that binds it |

To run the example and the tests, after the three commands in [Run it](#run-it):

```bash
python -m pytest -q
```

The example's project file is checked by the same `tools/check_samples.py --strict` as the
samples. [`docs/prototype.md`](docs/prototype.md) maps each piece of code to the sentence in the
essays it implements, lists what is a stub, and lists what the prototype does not do. Beyond the
manager-led example it also implements, each with tests: the human's modify / narrow / pause /
hibernate choices, pools and parallel fan-out with cancellation, handoff and peer-led assemblies,
a system called as a scoped tool, an external auditor with declared access, consensus across
humans and stores, decay, expiring status claims, a run queue, and a commutation protocol (a
prototype choice: the essays define none).

## Check

```bash
pip install "./prototype[test]"
python tools/check_samples.py                    # all samples + fixture self-test + links
python tools/check_quotes.py                     # every quotation is in the source it cites
python tools/check_samples.py --strict my.yaml   # your own project file, no gaps allowed
cd prototype && python -m pytest -q              # the prototype's tests, offline
```

Each of the seventeen invariants is checked twice: by `check_samples.py` on project files, with
a fixture per invariant that the self-test requires it to refuse, and by tests that run the
prototype. [`docs/invariants-tests.md`](docs/invariants-tests.md) names the tests for each
invariant, says which part of an invariant no test asserts and why, and a test keeps the page
true. CI ([`check.yml`](.github/workflows/check.yml)) runs all of it on every push and pull
request, on Python 3.10 and 3.12, builds the package, runs the quickstart above as written, and
also runs every Monday; how a red run on `main` reaches the owner is in
[`docs/ci.md`](docs/ci.md). Changes by version: [`CHANGELOG.md`](CHANGELOG.md).

## License

Two parts, two terms.

| What | Where | Terms |
|---|---|---|
| Code and specification | `framework/`, `samples/`, `spec/`, `prototype/`, `tools/`, the scripts in `docs/figures/`, `docs/DESIGN.md`, `docs/prototype.md` | [MIT](LICENSE) |
| Essays and their figures | `essays/`, the images in `docs/figures/`, `docs/ang-architecture-2026-12-09.md` | All rights reserved, see [`essays/LICENSE`](essays/LICENSE) |
