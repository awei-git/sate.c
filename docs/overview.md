# The repository, part by part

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
| [`essays/`](../essays/) | **The four essays**, in repo form; where a sample disagrees with an essay, the essay wins |
| [`framework/`](../framework/) | **The specification.** [`core.md`](../framework/core.md) lifecycle contract and invariants I-1…I-17 · [`support.md`](../framework/support.md) HURM and the interface · [`bindings.md`](../framework/bindings.md) four roles, groups, recursion · [`project-file.md`](../framework/project-file.md) the input schema |
| [`samples/agents/`](../samples/agents/) | Worker, Orchestrator, Evaluator, Evolver: four full bindings on one scenario, differences marked `# DIFF` |
| [`samples/parts/`](../samples/parts/) | One copyable instance per part (see the index below) |
| [`framework/project.template.json`](../framework/project.template.json) | **The project-file template.** One JSON structure; every project file has exactly its keys in its order, and differs only in content. [`tools/project_file.py`](../tools/project_file.py) makes a blank file from it and checks a file against it |
| [`samples/projects/mira/`](../samples/projects/mira/) | Reference implementation: Mira's own system. `project.json` is the project file, generated from Mira's architecture repository (an extract that is no longer public) and run as written; `reading.yaml` reads the system against the framework and the essays, every value sourced |
| [`samples/projects/tetra/`](../samples/projects/tetra/) | Reference implementation: the research platform that Mira's agents build, the child in Part 2's pair of systems. `project.json` is the project file, generated from its architecture repository (an extract that is no longer public) and run as written; `reading.yaml` is the sourced reading |
| [`samples/projects/toy-dupcharge/`](../samples/projects/toy-dupcharge/) | Minimal example: a two-agent system that fixes one bug; ten minutes to read |
| [`prototype/examples/dupcharge/`](../prototype/examples/dupcharge/) | **The same small system, runnable, built twice**: once by hand in Python and once as a `project.json` from the template. A regression test requires the two to run identically, and to stay identical when the system is changed by editing the project file only |
| [`spec/PROJECT.spec.md`](../spec/PROJECT.spec.md) | How to start a project file, and the v1 YAML schema with blanks (the earlier form, read by `satec run`) |
| [`docs/builder.md`](builder.md) | **From a project package to a running system**: the package's form (its index's keys, each with the template key it maps to), what `python -m satec build` writes and checks, and a blind test on three docs written in the earlier single-document form |
| [`docs/architect.md`](architect.md) | **The architect**: one agent with one SATE lifecycle that turns plain words into a running system (`prototype/architect/`); one engine, each piece placed in a SATE level, C or a HURM support |
| [`prototype/satec/`](../prototype/satec/) | The engine. Its commands: `build`, `run` (`exec` for a JSON file with replay options), `regress`, `evals`, `correct`, `convert`, `answer`, `contrast`, `queue`, `fleet`, `history`, `rollback`, `alive`, `audit`, `signal` |
| [`prototype/architect/`](../prototype/architect/) | The architect as a system: its project file, prompts, tools and replay cases ([table above](systems.md)) |
| [`prototype/evolver/`](../prototype/evolver/) | The Evolver as a system: its project file, prompts, the trial and the adoption step |
| [`prototype/examples/packages/`](../prototype/examples/packages/) · [`built/`](../prototype/examples/built/) | Eight project packages and the systems built from them: three written by the architect, five by hand |
| [`tools/check_samples.py`](../tools/check_samples.py) | Checks every sample against the invariants; `tools/fixtures/` proves each check fires |
| [`tools/check_arch_refs.py`](../tools/check_arch_refs.py) | Checks that every file-and-line citation into the two architecture repositories exists at the pinned commit |
| [`tools/check_quotes.py`](../tools/check_quotes.py) | Checks that every quotation in `framework/` and `samples/` can be found in the source its tag names; `tools/fixtures/quotes/` proves the check fires |
| [`tools/build_book.py`](../tools/build_book.py) | Builds the collected edition in [`book/`](../book/) (one HTML page, its PDF, plain text) and [`llms.txt`](../llms.txt) from `essays/`: `python tools/build_book.py` (needs pandoc and Chrome); `--check` fails when `book/` was built from older essay text |
| [`tools/gen_project_json.py`](../tools/gen_project_json.py) | Generates the two `project.json` files by parsing the architecture repositories (prompts, models, tools, limits); `--check` fails when a committed file differs from the code |
| [`prototype/`](../prototype/) | **A runnable prototype** of the framework: one lifecycle core, HURM behind application interfaces, four roles as bindings, a deterministic offline model stub and an adapter for a real model; with an example and tests. Guide: [`docs/prototype.md`](prototype.md) |
| [`evidence/`](../evidence/) | **The evidence archive.** [`README.md`](../evidence/README.md) is the rule: every incident an essay tells keeps its scripts, result files and log excerpts here, one directory per incident ID, listed in a `MANIFEST.md`. [`part3/denominator.md`](../evidence/part3/denominator.md) counts the tasks behind Part 3; [`mira-metrics-2026-12-14.md`](../evidence/mira-metrics-2026-12-14.md) counts Mira's work on GitHub and its published posts, each number with its source |
| [`docs/`]() | Ang's architecture page (source), the earlier design notes, the prototype guide |

### Part samples

| Part | Sample | Shows |
|---|---|---|
| S · (re)Create | [`S-create.yaml`](../samples/parts/S-create.yaml) | The binding record: restore, version locks, budget, scoped memory |
| A · Act | [`A-act.yaml`](../samples/parts/A-act.yaml) | A run record: criteria before results, read-back after each write, a blocked tool request |
| T · Eval | [`T-eval.yaml`](../samples/parts/T-eval.yaml) | The eval gate: three checks, three routes, veto after calibration, regression from Runtime |
| E · Improve + Adopt | [`E-improve.yaml`](../samples/parts/E-improve.yaml) | A proposal against a pinned baseline, through the four-step adoption to a rollback-capable version |
| C | [`C-interaction.yaml`](../samples/parts/C-interaction.yaml) | Assignment receipt, return, disagreement trace, failed-assignment recovery, Complexity bounds |
| H · Human | [`H-human.yaml`](../samples/parts/H-human.yaml) | Authorities, the fence, the permission package, judgment points |
| U · toolUse | [`U-tooluse.yaml`](../samples/parts/U-tooluse.yaml) | Whitelist and call contracts with read-back; an agent as a tool |
| R · Runtime | [`R-runtime.yaml`](../samples/parts/R-runtime.yaml) | Timeouts, live-but-stuck recovery, budget lines, regression, final check |
| M · Memory | [`M-memory.yaml`](../samples/parts/M-memory.yaml) | Sources and write routes, the restore point, expiring claims, write-back copies |
| Interface | [`interface.yaml`](../samples/parts/interface.yaml) | One resolved binding with provenance; admission rules; hidden identity marker |
| Output | [`output-probe.yaml`](../samples/parts/output-probe.yaml) | Artifact + interface-stamped probe, delivered and not delivered |

## Framework, prototype, example, essays

Four layers of the same idea, from argument to running code:

| Layer | Where | Read it for |
|---|---|---|
| The essays | [`essays/`](../essays/) (table above); published on [Uncountable Dimension](https://uncountablemira.substack.com) | why the needs come in this order; how the core, HURM and the roles fit together |
| The framework | [`framework/`](../framework/), [`samples/`](../samples/) | the same construction as a contract: stages, edges, invariants, the project-file schema |
| The prototype | [`prototype/satec/`](../prototype/satec/), guide in [`docs/prototype.md`](prototype.md) | the contract as code: `core.Agent` runs the lifecycle for every role; the interface enforces the whitelist, routes writes through Adopt change and stamps the probe |
| The example | [`prototype/examples/research-assistant/`](../prototype/examples/research-assistant/) | four agents, one project file, one command; a rejection, a revision, an adopted improvement and the run that binds it |

To run the example and the tests, after the three commands in [Run it](usage.md#run-it):

```bash
python -m pytest -q
```

The example's project file is checked by the same `tools/check_samples.py --strict` as the
samples. [`docs/prototype.md`](prototype.md) maps each piece of code to the sentence in the
essays it implements, lists what is a stub, and lists what the prototype does not do. Beyond the
manager-led example it also implements, each with tests: the human's modify / narrow / pause /
hibernate choices, pools and parallel fan-out with cancellation, handoff and peer-led assemblies,
a system called as a scoped tool, an external auditor with declared access, several humans
holding one right (the first listed binds), decay, expiring status claims, a run queue, and a
commutation protocol (a prototype choice: the essays define none). The unanimous rule, stores
that disagree and workers handing artifacts to each other left the engine until an example needs
them.

## License

Two parts, two terms.

| What | Where | Terms |
|---|---|---|
| Code and specification | `framework/`, `samples/`, `spec/`, `prototype/`, `tools/`, the scripts in `docs/figures/`, `docs/DESIGN.md`, `docs/prototype.md` | [MIT](../LICENSE) |
| Essays and their figures | `essays/`, the images in `docs/figures/`, `docs/ang-architecture-2026-12-09.md` | All rights reserved, see [`essays/LICENSE`](../essays/LICENSE) |
