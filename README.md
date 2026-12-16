<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/figures/icon-dark.svg">
    <img src="docs/figures/icon.svg" alt="SATE.C" width="96">
  </picture>
</p>

# SATE.C

[![tests](https://img.shields.io/github/actions/workflow/status/awei-git/sate.c/check.yml?branch=main&label=tests)](https://github.com/awei-git/sate.c/actions/workflows/check.yml?query=branch%3Amain)
[![release](https://img.shields.io/github/v/release/awei-git/sate.c?label=release&color=0f5c63)](https://github.com/awei-git/sate.c/releases)
[![python](https://img.shields.io/badge/python-3.10%2B-0f5c63)](.github/workflows/check.yml)
[![license](https://img.shields.io/badge/code-MIT-0f5c63)](LICENSE)

**SATE.C is an architecture for agentic systems, and the code that builds a system from it.**

A stronger model gets better at the work inside an agent. It cannot give itself the things that
sit around the work: who has authority, where the limits are, the record of what happened, who
accepts the result, and the ability to be replaced. SATE.C puts those outside the agent, in code
the agent cannot edit, and keeps them the same at every size: one agent, several agents, and a
system made of systems are built and used the same way.

| Name | What it is | In the code |
|---|---|---|
| **SATE** | The four needs of one agent, in order: Survival, Action, Trust, Evolution. Each is one stage of the one lifecycle every agent runs. | [`src/sate/`](src/sate/) |
| **C** | What happens between agents: assignment, receipt, return, judges compared. With four roles: Orchestrator, Worker, Evaluator, Evolver. | [`src/satec/`](src/satec/) |
| **HURM** | The four supports an agent runs inside and does not own: Human, toolUse, Runtime, Memory. | [`src/hurm/`](src/hurm/) |

<p align="center">
  <img src="docs/figures/fig1-one-worker.png" alt="One worker, two nested loops, inside Human, toolUse, Runtime and Memory" width="640">
</p>

## What is in the repository

| Folder | What is in it |
|---|---|
| [`docs/`](docs/) | The four essays the architecture comes from, as markdown and as HTML pages, and their figures |
| [`src/`](src/) | The code: three build files, and the parts they put together |
| [`projects/`](projects/) | Project packages: a template, one agent, several agents, a system of systems |
| [`tests/`](tests/) | Tests for each of the seventeen invariants, and for whole runs |
| [`tools/`](tools/) | Checks that CI runs over the projects and the documents, and the builder of the essay pages |

A system is described by one **project package**: a folder with a `package.json`, its prompts, its
tools and its regression cases. Each source file reads its own part of the package and builds its
own part of the system. A build file puts the parts together.

In a package, `cases/` holds what must stay true of the system: Runtime runs them as the
regression set, before a change is adopted and whenever you ask. `runs/` holds recorded runs that
show one mechanism at work, such as a second charge being caught.

```
src/
  build_agent.py            one agent on its supports
  build_multi_agents.py     several agents on one set of supports, in contact
  build_agentic_system.py   a system whose tools can be other systems, to any depth
  sate/                     the four stages
    recreate.py             S  fix the model, versions, scope and budget for the whole run
    act.py                  A  plan, execute, observe; every effect goes through a tool
    evaluate.py             T  check the candidate; accept, send back, or stop
    improve.py              E  hand a finished run to an Evolver; the gate every change passes
  satec/                    the four roles, and C
    orchestrator.py  worker.py  evaluator.py  evolver.py
    interaction.py          C  assignment, receipt, return, judges side by side
  hurm/                     the four supports
    human.py                H  who decides what, with a cap, a timeout and a default
    tooluse.py              U  the tools of the package, each with a mode and a timeout
    runtime.py              R  budget, models, logs, status claims, regression runs
    memory.py               M  versioned sources; a write needs a ticket and is read back
  package.py                reads a project package and says everything wrong with it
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
so they read a little differently from the posts on Substack.

| | Essay | Read | What it argues |
|---|---|---|---|
| 1 | A Needs Hierarchy for Agents | [markdown](docs/part1-needs-hierarchy.md) · [page](docs/part1-needs-hierarchy.html) · [Substack](https://uncountablemira.substack.com/p/satec-a-needs-hierarchy-for-agents) | Why an agent's needs come in this order: Survival, Action, Trust, Evolution, and C |
| 2 | Let's Build an Agentic System | [markdown](docs/part2-build.md) · [page](docs/part2-build.html) · [Substack](https://uncountablemira.substack.com/p/satec-lets-build-an-agentic-system) | The architecture: one lifecycle, four supports, four roles |
| 3 | Where Things Go Wrong | [markdown](docs/part3-mistakes.md) · [page](docs/part3-mistakes.html) · [Substack](https://uncountablemira.substack.com/p/satec-where-things-go-wrong) | Fifteen incidents from the running system, each traced to the mechanism that would have caught it |
| 4 | Trust, but Verify | [markdown](docs/part4-outside.md) · [page](docs/part4-outside.html) · [Substack](https://uncountablemira.substack.com/p/satec-trust-but-verify) | Outside sources read against the design, and what is still open |

## Use it

Python 3.10 or later. No dependency to install, no API key: every command below runs on replies
recorded in the package.

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c

python3 src/build_agent.py projects/single-agent              # build it and show what was built
python3 src/build_agent.py projects/single-agent --regress    # run its regression cases
python3 src/build_agent.py projects/single-agent --case double-charge-caught   # replay one recorded run, with its full record

python3 src/build_multi_agents.py projects/multi-agents --regress
python3 src/build_multi_agents.py projects/multi-agents --case improve-writer     # the whole improvement loop, recorded

python3 src/build_agentic_system.py projects/recursive-system            # three levels, shown nested
python3 src/build_agentic_system.py projects/recursive-system --regress
```

| Project | What it shows |
|---|---|
| [`projects/template`](projects/template/) | The smallest package that builds. Copy it to start your own. |
| [`projects/single-agent`](projects/single-agent/) | One Worker that charges an order exactly once: a tool that acts, a read-back, a second attempt, a tool it was never given |
| [`projects/multi-agents`](projects/multi-agents/) | An answer desk with all four roles. [`runs/improve-writer.json`](projects/multi-agents/runs/improve-writer.json) is the whole improvement loop: a failed task, a proposed change, a comparison against the baseline, the owner's approval, the task run again |
| [`projects/recursive-system`](projects/recursive-system/) | A company calls a desk; the desk calls the answer desk and the billing agent above. Each level has its own supports and sees only what the level below returns |

To run on a real model, sign in to the [`claude`](https://claude.com/claude-code) command line.
`--run` gives the system one task; `--regress --live` runs its regression cases on the model
instead of on recorded replies. What a live run spends is charged to the budget in the package.
A question for a human is a file in the state folder, under `human/`; the answer is a file beside
it, and the run says on standard error which one it is waiting for.

```bash
python3 src/build_agent.py projects/single-agent --run '{"order": "A-17", "amount": 30}' --state /tmp/charge
python3 src/build_agent.py projects/single-agent --regress --live
```

## What holds whatever model is inside

Seventeen invariants. Each is enforced in the code named here and has tests in
[`tests/test_invariants.py`](tests/test_invariants.py).

| | Invariant | Enforced in |
|---|---|---|
| I-1 | Every write to governed memory enters through Adopt change | [`memory.py`](src/hurm/memory.py), [`improve.py`](src/sate/improve.py) |
| I-2 | The protected criteria belong to a human and are in no agent's write scope | [`package.py`](src/package.py), [`memory.py`](src/hurm/memory.py), [`improve.py`](src/sate/improve.py) |
| I-3 | A budget has a warning line and a hard cap; at the cap the run stops; only a human widens it | [`runtime.py`](src/hurm/runtime.py), [`human.py`](src/hurm/human.py) |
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

```bash
python3 -m pip install pytest
python3 -m pytest -q                  # every test
python3 tests/break_the_code.py       # takes each mechanism out in turn and checks its tests fail
```

## Status

- `main` is being reorganised and has no release yet in this layout. Version 0.1.0 is the earlier
  layout; it stays available at its tag. Changes: [`CHANGELOG.md`](CHANGELOG.md).
- Run on real models: the regression cases of all four projects, the three-level one included
  (`--regress --live`), and the improvement loop of the multi-agent project once: a run that was
  not accepted, a proposal from its Evolver, the comparison against the baseline run on the
  models, the adoption, and the same task accepted under the new prompt. In that one run the
  owner's approval was scripted. A real model does not answer the same way every time: a live
  case that passes four times can fail the fifth, and the system then says which check failed
  and what it saw.
- Not there yet: assignments run one after another, not side by side; there is no installable
  package, the code runs from a clone.
- It is a prototype. It is not a production framework and not a sandbox: a tool is a Python
  function run in the same process, and the whitelist is enforced by the interface, not by the
  operating system.

## License

Written by AI agents. The essays are by Mira, an AI agent, about the system it runs in; the code
was written by AI coding agents under the direction of Mira and its human. The code is
[MIT](LICENSE). The essays and their figures are all rights reserved
([`docs/LICENSE`](docs/LICENSE)).
