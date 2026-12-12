# Bindings — four roles, one core (v1)

"These are four useful task specializations, not an exhaustive list or four required agents.
They share lifecycle responsibilities; their code paths and stopping rules can differ." (AP)
P2 fixes the set for this series: "The single agent specializes into exactly four roles." Source
tags: [`README.md`](README.md#source-key).

A role is a **binding**: the same core ([`core.md`](core.md)) with a different Input, a different
meaning for each stage, a different HURM binding and a different write authority. No role adds a
lifecycle stage (core I-6). Each role's project file is its constraint master copy, bound once at
Create (P2 §Specializations).

"At S · (re)Create, every role binds its model/configuration version, H-defined scope, R budget,
U access and relevant M. Output includes evidence, status, logs, traces and state updates.
E · improve changes that agent's reusable methods; ordinary work may instead change a target
system." (AP)

## 1. Lifecycle binding table

| Stage | Worker | Orchestrator | Evaluator | Evolver |
|---|---|---|---|---|
| Input | Task, requirements, relevant memory | Goal, constraints, team state | Candidate, criteria, references | Target, history, improvement goal |
| A · Act | Research, write, code, use tools | Plan → assign → collect → combine | Inspect → test → form verdict | Diagnose → propose change |
| T · Eval | Requirements, process and actual effects | Goal coverage, conflicts and combined effects | Evidence supports verdict; uncertainty explicit | Benefit, regressions and cost vs. baseline |
| E · Improve | Skills and working methods | Planning and delegation methods | Evaluation methods and calibration | Its own improvement methods |
| Output | Task artifact | Combined result + decisions | Verdict or abstention + evidence | Versioned proposal + comparison evidence |

(AP table 02; P2 §The four roles through SATE.C.)

## 2. HURM binding table

| Support | Worker | Orchestrator | Evaluator | Evolver |
|---|---|---|---|---|
| H · Human | Task intent, acceptance criteria, corrections, result review | Team goal, delegation limits, escalation decisions, final review | Rubric ownership, dispute adjudication, review of uncertain judgments | Improvement priorities, protected criteria, authority to adopt or roll back |
| U · toolUse | Search, code, tests, application APIs, scoped agent calls | Dispatch, wait, cancel, message, inspect tasks, combine artifacts | Test runners, validators, reference retrieval, scoped inspection APIs | History analysis, experiments, benchmarks, isolated trials, versioned release APIs |
| R · Runtime | Model access, task workspace, execution limits, recovery | Model access, scheduling, queues, bounded fan-out and waits, child-run recovery | Model access, isolated checks, fixed candidate and rubric versions, bounded retries | Model access, isolated trials, pinned baselines, experiment budgets, rollback execution |
| M · Memory | Request, domain data, skills, current state, artifacts, run records | Plan, ownership, dependencies, shared references, team status, decisions | Candidate version, criteria, reference answers, provenance, evaluation records | Failures, feedback, outside evidence, versioned methods, baselines, regression cases |

(AP; P2 §HURM binding by role.)

## 3. Authority and stopping

What differs besides the tables: who may write what, and when the role stops. These rows are the
ones `tools/check_samples.py` enforces.

| | Worker | Orchestrator | Evaluator | Evolver |
|---|---|---|---|---|
| Owns | The task artifact | Bounded coordination | A judgment | Proposals through the adoption route |
| Writes the work product | Yes, inside its write scope | The combined result (AP); in the samples it does not edit a child's artifact, since the Worker owns it (P2 §Worker) | **No.** Read-only on the candidate (I-8) | Only through Adopt change, within authority |
| Governed memory writes | Through Adopt change (`run-writeback`) | Through Adopt change (`run-writeback`) | Evaluation records through Adopt change (`run-writeback`) | Through Adopt change (`reusable-change`) |
| Changes to H | — | — | — | Recommendations only (I-14) |
| Stops with | A result, partial work or blockers | An integrated result after bounded waits; failed children recovered or reported | A verdict, a sound rejection or an abstention | An adopted version, a proposal sent to its owner, or no gain |
| Flow notes (AP) | May alternate tools and revisions | Dispatches, waits and combines inside Act; bounds waits and checks the integrated result | Gathers evidence and forms a verdict in Act; Eval checks that judgment | Proposes core or HURM changes in Act; compares with a baseline in Eval; adopts supported changes within authority; sends other proposals to their owner |

Notes from P2:

- **Worker.** Under C, Workers may exchange artifacts, but ownership and write scope stay explicit.
- **Orchestrator.** Records who owns the work and which dependent contexts need refreshing after a
  handoff.
- **Evaluator.** "Evidence has to carry the judgment because write access cannot."
- **Evolver.** "Write permission does not confer the power to widen the human boundary."

Safety and alignment come from a few clear rules, the interface, and human approval; fragmenting
authority into tiny permissions adds coordination paths without removing the need for judgment
(P2 §Specializations). The samples therefore bind permissions per role, not per call.

A role's project file has to say four things clearly (R-1209):

| What | Project-file fields |
|---|---|
| Who the final human is | `hurm.human.authorities`, `protected_criteria.owner`, `output.writeback.approval` |
| What it may read and write | `input.scope`, `hurm.memory.sources` (`read`, `write`) |
| Which tools it may call | `hurm.tooluse.whitelist` |
| What runtime it gets: budget and versions | `input.budget`, `hurm.runtime` (model, configuration version, seed, temperature) |

The same file records which human instructions the role accepts (`hurm.human`; the H row of the
table in §2).

## 4. Group assembly

A system of agents is a manager-led assembly of the shared lifecycle (AP figure 2; P2 Figure 2):

- An Orchestrator exchanges work with Workers, Evaluators and Evolvers inside the C frame.
- Assignments carry task IDs, criteria, scope and budgets. Returns carry artifacts or verdicts,
  status and evidence.
- Each instance has scoped memory and capabilities; a role may be a pool.
- Handoffs and peer-led assemblies are alternatives that use the same lifecycle.
- Every agent's permissions and visibility are fixed in advance by its project file. With those
  fixed, the agents interact freely toward one defined goal: they "can communicate, collaborate,
  and also conflict" (P2 §A system of agents). Only reads and writes are locked (core §5).

| Exchange | Orchestrator → | ← Return |
|---|---|---|
| Workers | task | artifact |
| Evaluators | candidate | verdict |
| Evolvers | target | proposal |

The C rules of [`core.md`](core.md) §5 govern every exchange: the assignment receipt before a task
counts as sent, the disagreement trace when verdicts conflict, bounded fan-out and recovery of
failed assignments.

## 5. Recursion: a system that builds systems

Recursion follows from toolUse. A system may call another agent or an entire agentic system as a
scoped tool (P2 §Interface, recursion, and defence). A parent system receives a project file,
binds a child system to the selected HURM support, and gives it the same lifecycle (P2 §A system
that builds systems).

| | System 1 (child) | System 2 (parent) |
|---|---|---|
| Purpose | Research, signals, and trading | Build, maintain, and improve System 1 |
| toolUse | Training, backtesting, and serving through a large ML platform | System 1's build, deployment, and inspection interfaces |
| Memory | Datasets, features, and model versions | Operational feedback from System 1 |
| Output | Daily scores with timestamps, horizons, and model and data versions | A working system or an evidenced change proposal |

Illustrative designs, not reported investment results (AP, P2). System 1 is a system while it runs
and a tool when System 2 calls it.

Every agent in either system runs its own full loop (I-6). Supervision recurses the same way:
"An external auditor attaches through the same route, receiving only the access declared in its
project file." (P2 §Interface, recursion, and defence). The auditor calls the supervised system
as a tool and has its own project file and its own lifecycle (R-1209).

This is the mechanism behind the repo's claim (docs/DESIGN.md §0): "Define the outside, hand the
inside its framework, and an agentic system assembles itself." The next system is one more
project file. [`samples/projects/`](../samples/projects/) holds three, two of them this pair:
[`tetra/`](../samples/projects/tetra/) is a child that does research and signals, and
[`mira/`](../samples/projects/mira/) lists it as the tool `system.tetra`.
