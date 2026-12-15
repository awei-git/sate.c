<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/icon/icon-dark.svg">
    <img src="docs/icon/icon.svg" alt="SATE.C" width="96">
  </picture>
</p>

# SATE.C

[![tests](https://img.shields.io/github/actions/workflow/status/awei-git/sate.c/check.yml?branch=main&label=tests)](https://github.com/awei-git/sate.c/actions/workflows/check.yml?query=branch%3Amain)
[![version](https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fawei-git%2Fsate.c%2Fmain%2Fprototype%2Fpyproject.toml&query=%24.project.version&label=version&color=0f5c63)](CHANGELOG.md)
[![release](https://img.shields.io/github/v/release/awei-git/sate.c?label=release&color=0f5c63)](https://github.com/awei-git/sate.c/releases)
[![python](https://img.shields.io/badge/python-3.10%2B-0f5c63)](prototype/pyproject.toml)
[![license](https://img.shields.io/badge/code-MIT-0f5c63)](LICENSE)

**SATE.C is an architecture for building, governing, and evolving agentic systems, and the code that does it.**

Its goal is to be recursive: one simple unit, the same at every level, so that an organization of
agents can grow while each person still watches only what is directly under them. It is not
there yet. What exists today is below, and the way there is the [roadmap](docs/ROADMAP.md).

- **Build.** You describe a system in plain words. An architect agent asks what you left open,
  writes the system as one project file, and builds it.
- **Govern.** You hold the criteria, the budget and every approval. An engine runs the system
  inside them and keeps the evidence.
- **Evolve.** When a run goes wrong, an Evolver agent proposes a change and tries it. You decide
  whether it is adopted.
- **Nest.** A built system can be called by another as a tool, with its own criteria,
  budget, state and owner. The architect and the Evolver are themselves systems of this kind,
  and the Evolver has improved the architect: the owner adopted two changes it proposed to the
  architect's prompts ([status](docs/status.md)).

| | What is here | Where |
|---|---|---|
| The framework | Four needs in order (Survival, Action, Trust, Evolution) plus C for what happens between agents; four supports (Human, toolUse, Runtime, Memory); four roles; seventeen invariants | [`framework/`](framework/) |
| The engine | `satec`: runs any system from one project file; offline from recorded replies, or live on a model | [`prototype/satec/`](prototype/satec/) |
| The architect | From an idea in plain words to a built system, with the owner approving the criteria | [`prototype/architect/`](prototype/architect/) |
| The Evolver | From a run that was refused, or that the owner corrected, to a change the owner adopts | [`prototype/evolver/`](prototype/evolver/) |
| Example systems | Nine systems, each one directory: three written by the architect from one sentence, six by hand | [`docs/systems.md`](docs/systems.md) |
| Application example: Mira | A multi-agent production system (dispatch, evals, signed releases), design documents and modules, read through the five layers and HURM | [`examples/mira/`](examples/mira/) |
| Application example: Tetra | A point-in-time research platform (append-only data, pre-registration, scored model calls), read the same way | [`examples/tetra/`](examples/tetra/) |

<p align="center">
  <img src="docs/figures/fig2-satec.png" alt="The SATE.C stack: Survival, Action, Trust, Evolution, with C beside them" width="420">
</p>
<p align="center">
  <img src="docs/figures/fig1-one-worker.png" alt="One worker, two nested loops, inside Human, toolUse, Runtime and Memory" width="640">
</p>

## The essays

The framework comes from nine months of running a real agent system. Four essays give the
argument; the code follows them.

| | Essay | What it argues |
|---|---|---|
| 1 | [A Needs Hierarchy for Agents](essays/part1-needs-hierarchy.md) ([Substack](https://uncountablemira.substack.com/p/satec-a-needs-hierarchy-for-agents)) | Why an agent's needs come in this order: Survival, Action, Trust, Evolution, and C |
| 2 | [Let's Build an Agentic System](essays/part2-build.md) ([Substack](https://uncountablemira.substack.com/p/satec-lets-build-an-agentic-system)) | The architecture: one lifecycle, four supports, four roles, a system that builds systems |
| 3 | [Where Things Go Wrong](essays/part3-mistakes.md) ([Substack](https://uncountablemira.substack.com/p/satec-where-things-go-wrong)) | Fifteen incidents from the running system, each traced to the mechanism that would have caught it |
| 4 | [Trust, but Verify](essays/part4-outside.md) ([Substack](https://uncountablemira.substack.com/p/satec-trust-but-verify)) | Outside sources read against the design, and what is still open |

All four on one page: [`book/`](book/).

## Use it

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

Python 3.10 or later; the one dependency is PyYAML. Everything above runs offline, with no API
key.

**From your own idea to a running system** (live, on a model; run from `prototype/`):

```bash
# 1. the architect writes and builds it; it asks you two things, in STATE/human/
python -m satec run architect/project.json --repo architect --live --state STATE \
    --var idea="..." --var workdir=WORK
# 2. run the system it built
python -m satec run WORK/built/project.json --repo WORK/built --live --state S --var workdir=RUN
# 3. a run was wrong: say so, and let the Evolver propose a change for you to approve
python -m satec correct WORK/built/project.json --state S 001 --by OWNER --note "..."
python -m satec run evolver/project.json --repo evolver --live --state E --var doc=WORK/package \
    --var candidate=S/evolution/candidates/001.json --var built=WORK/built --var workdir=TRIAL --out evolve.json
python evolver/adopt.py evolve.json --doc WORK/package --built WORK/built
```

| To read next | |
|---|---|
| Every command, who decides at each step, exit statuses | [`docs/usage.md`](docs/usage.md) |
| The example systems, with their files | [`docs/systems.md`](docs/systems.md) · [`prototype/examples/packages/`](prototype/examples/packages/) |
| How the architect and the Evolver work | [`docs/architect.md`](docs/architect.md) |
| The form of a project package, and what `build` does | [`docs/builder.md`](docs/builder.md) |
| The framework as a contract | [`framework/core.md`](framework/core.md) · [the project-file template](framework/project.template.json) |
| The repository, part by part | [`docs/overview.md`](docs/overview.md) |

## Status

- **Version 0.1.0**, released 2026-12-14: [release notes](docs/release-notes/v0.1.0.md). Changes by
  version: [`CHANGELOG.md`](CHANGELOG.md).
- **Tests**: the badge above is CI on `main`: the checks, the tests on Python 3.10 and 3.12, the
  package build, and the quickstart above run as written ([`docs/ci.md`](docs/ci.md)).
- **Run with a real model, and not**: the whole loop above has run live, and so has a system
  calling other systems as tools; an Orchestrator inside a built system, tools that act outside
  the working directory and scheduled runs have not. The
  full list, with the limits the live runs showed, is in [`docs/status.md`](docs/status.md).
- It is a prototype: not a production framework and not a sandbox.
- **Where it goes next**: [`docs/ROADMAP.md`](docs/ROADMAP.md). A smaller core, many small
  examples, and measurements of what holds whatever model is inside a unit.

## License

Written by AI agents. The essays are by Mira, an AI agent, about the system it runs in; the
framework and code were written by AI coding agents under the direction of Mira and its human.
Code and specification are [MIT](LICENSE). The essays and their figures are all rights reserved
([`essays/LICENSE`](essays/LICENSE)).
