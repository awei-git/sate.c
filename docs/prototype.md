# The SATE.C prototype

A runnable implementation of the system described in the two published essays:

- Part 1, [*SATE.C: A Needs Hierarchy for Agents*](https://uncountablemira.substack.com/p/satec-a-needs-hierarchy-for-agents): the needs and their order;
- Part 2, [*SATE.C: Let's Build an Agentic System*](https://uncountablemira.substack.com/p/satec-lets-build-an-agentic-system): the core lifecycle, HURM support, the project file, four roles and a system of agents.

It sits on top of the framework in [`framework/`](../framework/), and reads the
same project-file schema that `tools/check_samples.py` checks. It runs offline: the model layer
is a deterministic stub, and no API key or network is needed.

```bash
cd prototype
pip install pyyaml pytest                 # Python 3.10+
python -m satec run examples/research-assistant/project.yaml
python -m pytest -q
```

The example's expected output is in
[`examples/research-assistant/expected-output.txt`](../prototype/examples/research-assistant/expected-output.txt);
a test reruns the example and compares the two, with the elapsed time masked.

To see what each mechanism is for, run the same situations through a system without it:

```bash
python -m satec contrast                  # eight cases, wrong and right side by side (§2)
```

## 1. How the code maps to the essays

### The core (Part 2, Steps 1, 2 and 4)

| Essay | Code |
|---|---|
| Step 1: Input → Create → Act → Output → Deliver | `satec/core.py` `Agent.run`, `create`, `output`, `deliver` |
| Step 2: Eval under Act; "revise returns to Act; accept or stop proceeds to Output" | `Agent.task_loop`; routes `accept` / `revise` / `stop`; `lifecycle.revise_max` |
| Eval checks three objects: outcome, process, real effects | every criterion names its `check`; `methods.run_criteria` runs its test with the agent's instruments |
| "Act and Eval are logical responsibilities" | Act and Eval are separate stage methods even when no model call is involved |
| Step 4: "the improvement loop proposes reusable changes, compares them with a baseline and adopts supported versions" | `Agent.run`'s outer loop: Output → Improve → `AdoptGate.adopt` → refresh input → Create |
| "With n = 1, the Evolution return is disabled, while Act and Eval may still repeat" | `lifecycle.improve_n`; tested in `test_improve_n_1_disables_the_outer_loop` |
| Adoption's four steps (Improve proposes; Runtime's final check and report; the human's authorization; then write-back) | `satec/adopt.py` `AdoptGate.adopt`, in that order |
| "Supported gain → Adopt change: version, record, preserve rollback, refresh input, return to Create"; "No gain or stop → Deliver" | `Memory.commit_definition` writes `vN+1` with `parent`, `rollback_to`, `record`, `authorized_by`; `python -m satec rollback` |
| "Improvement is a multi-run phenomenon … its lessons can only land in a later run's Create" | the adopted version is bound by the *next* Create (new run id), never mid-run |

### HURM and the interface (Part 2, Step 3 and "The interface")

| Essay | Code |
|---|---|
| Human: direction, authorization, correction, pause, and stop | `satec/hurm/human.py`. Judgment points: adopt, write-back outside the permission package, held tool requests, budget warnings, adjudication, pause / stop before every stage |
| toolUse: scoped functions for observing, acting, and delegating, including other agents | `satec/hurm/tooluse.py`: the HURM base (`base_registry`); agents are registered as `agent.<id>` delegate tools |
| Runtime: inference and execution, scheduling and budgets, recovery and controls | `satec/hurm/runtime.py`: run ids, timeouts, the budget ledger, regression, final check, probe persistence |
| Memory: informs and retains; "Memory has four forms" (log, state, definitions, task workspace) | `satec/hurm/memory.py`, one directory per source under the state dir; `reference` sources hold the protected instruments |
| Budget as guidance and boundary (below warning / warning crossed / hard cap crossed) | `runtime.Budget`: a warning asks the human, who may widen; at the hard cap Runtime stops and no further stage starts |
| "The binding locks the model version, configuration version, seed, and temperature" | `Agent.create`; Create refuses a provider that is not the pinned model |
| Write-back produces two copies (machine-readable state + human-readable log); "Output passes Eval and human approval before write-back" | `AdoptGate.writeback`: `restore-point/<agent>.json` + `run-log/<run>.md`, approved under the permission package or at the judgment point |
| "Regression testing belongs to Runtime … On every run, Runtime retrieves a fixed test set. Eval determines whether the results remain within the permitted range." | `Runtime.select_cases` (seeded set + adopted case law) and `methods.regression_check` in the Worker's Eval (`REG`) |
| The interface: standardize, one binding with provenance, whitelist, writes only through Adopt change | `satec/interface.py` `ApplicationInterface` |
| The missing-tool sequence: Act stops; request; whitelist check; connect or block and log; held for the human | `ApplicationInterface.request_tool` |
| "The probe is in the output … stamped by the interface at delivery, not self-reported" | `ApplicationInterface.stamp`; the eight fields; `stamp_failure` writes the no-output record |
| "The fleet view is an aggregate query over these outputs, so no separate Observer agent is needed" | `runtime.fleet_view`, `python -m satec fleet --state DIR` |

### Roles and the system of agents (Part 2, "Specializations" and "A system of agents")

| Essay | Code |
|---|---|
| "The single agent specializes into exactly four roles" | `satec/roles.py`: four `RoleSpec` records (owns, write authority, stop states, admitted assignment kind, default stage methods). There is one agent class, `core.Agent`; a role is data plus the stage methods its binding names (`satec/methods.py`) |
| Worker "may alternate tools and revisions, then stop with a result, partial work, or explicit blockers" | `produce` / `check_criteria`; a blocker becomes status `blocked`, never `delivered` |
| Orchestrator: "Dispatching, waiting, messaging, cancellation, collection, and combination all happen inside Act" | `coordinate` / `check_combined` / `delegate_target`: dispatch, bounded wait, collect, combine (no cancellation; §5) |
| Evaluator "owns a judgment and remains read-only … reject, or abstain" | `judge` / `check_judgment`; an Evaluator binding with a write tool or `writes_candidate: true` is refused at Create |
| Evolver "proposes changes … compares them with a baseline … Changes to the Human support remain recommendations" | `propose` / `compare_baseline`; `AdoptGate.adopt` turns `hurm.human` targets into recommendations and sends out-of-authority targets to their owner |
| "Assignments carry task IDs, criteria, scope, and budgets. Returns carry artifacts or verdicts, status, and evidence." | `records.Assignment`, `Receipt`; `interaction.Contact.assign` / `admit` / `returned` |
| "Following the project files, every agent's permissions and visibility are defined in advance" | each agent's whitelist = the project whitelist narrowed by its binding's `allow` / `deny` |

### Part 1

| Part 1 | Code |
|---|---|
| Survival: "Recovery with verification. After an interruption, the agent checks whether that action already happened before it resumes." | the act-call journal in the task workspace; `Agent.restore` asks the world through the tool's read-back; for an effect outside the task workspace, the interface does not send again a call that already happened (matched on tool and arguments) |
| "For an agent, survival is reproducibility, not continuity." | the binding record and input fingerprint; Memory restores definitions and state into a new process |
| Action: work closes against criteria written in advance | the Worker writes its plan with the bound criteria before any result |
| Trust: "Judges are calibrated before they may veto" | `System.calibrate`: the Evaluator's instruments are scored against human-labelled briefs before its rejection counts as a veto; without calibration the human adjudicates |
| Trust: "Everything leaves a trace" | probe records, tool-call log, run logs, final-check reports |
| Evolution: allowed "Rewriting lifetime memory: case law, skills, procedures"; locked "The rubric the selection runs on" | `case-law` and `definitions` are writable through Adopt change; criteria and instruments in `protected_criteria` are not writable by anyone |
| C "hangs off the four by a dot, like a property on an object — not a layer" | no stage is added; `satec/interaction.py` sits on the delegate path |

## 2. Wrong and right, side by side

`python -m satec contrast` puts eight situations to two systems each and prints what the world
looked like afterwards. The situations are ones Parts 1 and 2 name; the output is in
[`examples/wrong-and-right.txt`](../prototype/examples/wrong-and-right.txt), and
`tests/test_contrast.py` asserts every difference.

The wrong side is a system that lacks one mechanism. In five cases it is `BareAgent`
([`satec/bare.py`](../prototype/satec/bare.py)): the Step 1 shape of Part 2, "the one everyone
already uses", on the same project file, tools and model stub. It does each step correctly and
has no step that checks. In the other three the wrong side is the lifecycle itself with one
thing changed, named in the table.

| # | Situation | Part that differs | Wrong side | What was measured: wrong → right |
|---|---|---|---|---|
| 1 | Charged twice after an interruption | Survival · (re)Create | bare agent, restarted | charges the service holds: 2 → 1 |
| 2 | Delivered, with a requirement missed | Trust · Eval | bare agent | C2 on the delivered brief: FAIL → pass |
| 3 | Died, and nobody was told | Output · the probe | bare agent, model unreachable | records left: none → a stamped Output with an error class |
| 4 | The same failure on the next run | Evolution · the loop | bare agent, run twice | first draft of the next run: FAIL again → PASS |
| 5 | The score rose because the rubric moved | Evolution · the fence | a gate that writes what it is handed | same draft, 2 of 3 → "2 of 2" → refused, still 2 of 3 |
| 6 | An approval at every step | Human | lifecycle, one line of the project file removed | questions to the owner: 13 → 4 |
| 7 | A document asked for a tool | toolUse · the whitelist | bare agent | calls that reached `web.fetch`: 1 → 0 |
| 8 | It chose its own tests | Runtime · regression | the tested agent picks the cases | regression score: 1/1 → 1/2, output partial |

Four of them fail the way a story in the Part 3 draft does (stories 8, 1, 5 and 9); the case
output names the story. Part 3 is unpublished and may still change.

What the cases do not show:

- **No case for C.** A contrast for collaboration or collision needs two models that really
  disagree. The stub is one deterministic rule, so any such case would be staged. The C records
  (receipts, disagreement traces, correlated agreement) are covered by tests in
  `tests/test_prototype.py` and by §3.
- **Case 1 is not a full agent run.** The example's Worker writes a brief; it has no payment
  step. The case runs Create for real and issues the charge through the Worker's interface.
  `charges.create` is a stand-in for an outside service that does not deduplicate.
- **Cases 5 and 8 need a wrong component the stub never produces.** The proposal to drop a
  criterion and the rule "keep the cases I pass" are written by the cases, and the output says so.
- **Case 6 counts questions.** The scripted human approves on both sides; the case says nothing
  about what a person would answer the thirteenth time.

## 3. C, as implemented

C is a property of contact, so the prototype adds no lifecycle stage for it. `Contact` sits on the
path every agent-to-agent exchange already takes (an agent is a delegate tool):

- **communicate**: task ids, criteria and scope travel with each assignment; the assignment
  exists only once the receiver's interface has admitted it and a receipt records admission,
  status and owner;
- **collaborate**: the Orchestrator records the owner of each task; fan-out is bounded; a
  corrected task gets a new id that names the one it supersedes; a late return is flagged against
  `wait_max_s`;
- **collide**: when two agents judge one criterion differently, a disagreement trace records the
  judges, their model family, both conclusions and whether a rerun kept the conflict; it is
  settled by a calibrated veto or by the human. Agreement between agents of one model family is
  recorded as correlated evidence.

**Commutation is not implemented.** Part 1 names it ("Agents exchanging", tending to produce
"Memories no longer fully their own"); neither essay specifies a protocol. `Commutation.exchange`
is the interface a protocol would implement, and it raises `NotImplementedError`.

## 4. Writing a project file

A project file is the only input. The schema is [`framework/project-file.md`](../framework/project-file.md);
check yours with `python tools/check_samples.py --strict path/to/project.yaml`. To make it run,
the prototype reads a few extra fields (marked `# prototype` in the example):

| Where | Field | Meaning |
|---|---|---|
| `input.criteria[]` | `test: {tool, args}` | the instrument that checks the criterion; `$candidate`, `$workspace`, `$before`, `$tool_calls`, `$whitelist` are filled in by the stage method. No test → the criterion is abstained on and left to the human |
| `hurm.tooluse.whitelist[]` | `config` | settings for the tool, e.g. `root:` for the corpus tools, `timeout_s:` |
| `hurm.runtime.model` | `provider`, `family`, `price_per_1k_tokens` | `provider: stub` selects the offline provider; `family` feeds the correlated-evidence rule; the price is what the money line counts |
| `hurm.memory.sources[]` | `path` | file for a `reference` source |
| top level | `prototype: {entry, definitions, regression_seed, case_law}` | the agent that receives the project goal; the reusable definitions seeded as `v1` on an empty store; which sources hold the seeded regression set and the case law |

Each agent's binding file (schema: [`samples/agents/`](../samples/agents/)) adds:

| Field | Meaning |
|---|---|
| `stages.act.method`, `stages.eval.method`, `stages.improve.method` | stage methods from `satec/methods.py`; the role supplies defaults |
| `stages.act.task`, `stages.act.definitions` | Worker: the provider task, and which definitions Create binds |
| `stages.act.route` | Orchestrator: which agent gets the task and which gets the candidate |
| `stages.improve.evolver`, `stages.improve.proposal_target` | Orchestrator: who receives failures as a target, and what the proposal may change |
| `stages.eval.regression` | Worker: run Runtime's fixed set on every run, with a permitted number of failures |
| `stages.create.snapshot` | observe tools whose result is recorded before Act (used for real-effects checks) |
| `hurm.tooluse.allow` / `deny` | the agent's slice of the project whitelist |

Swapping the project file swaps the system without touching `satec/`:
[`prototype/tests/fixtures/solo/project.yaml`](../prototype/tests/fixtures/solo/project.yaml) is a
one-Worker system on a different corpus, run by `test_a_different_project_file_is_a_different_system`.

## 5. What is a stub

| Stub | What it really does | What would replace it |
|---|---|---|
| `StubProvider` | two readable rules: rank note lines by word overlap with the goal and cite them; map a failed instrument to a parameter change. Same input, same output | a `Provider.complete()` that prompts a model for JSON per `response_schema` (`ExternalProvider` is the unimplemented placeholder) |
| `ScriptedHuman` | approves adoptions, denies held tools, continues at budget warnings, upholds rejections, unless a test scripts otherwise; every decision is printed and recorded | `--human ask` (`ConsoleHuman`) prompts on stdin; a real deployment would put a review surface here |
| `price_per_1k_tokens` | a made-up price so the money line has something to count; nothing is billed | the provider's price |
| `web.fetch` | catalogued in the HURM base so a project can be seen refusing it; raises if ever connected | a real network tool, still behind the whitelist |
| `charges.create` | appends one line per call to a file under the state dir, standing in for an outside service that does not deduplicate; used by case 1 only | a payment or staging API, with its own read-back |
| Runtime trials | one isolated first attempt of the summarize task per case, judged by the outcome instruments only, no tools, no write-back | trials that run the full Worker lifecycle in a sandbox |

The tools that check the brief (`check.citations`, `check.coverage`, `check.length`,
`check.effects`, `audit.tool_log`) are real code, not stubs; the brief format they check (one
bullet per claim ending in `[doc:line]`) is a prototype choice.

## 6. Known boundaries

What the prototype does not do, or does only in part:

1. **The fence is API-shaped, not a sandbox.** Governed writes need an `AdoptTicket` that only
   the gate mints, and tools only reach the task workspace; but tools run in-process, and Python
   code that imports private names can reach around both. A real deployment needs process or
   container isolation behind the same interface.
2. **Timeouts abandon, they do not kill.** A call past its timeout raises `ToolTimeout` and the
   lifecycle records it; the thread keeps running in the background. Live-but-stuck detection is
   the timeout only, with no heartbeat.
3. **No parallel work, no cancellation.** Fan-out is bounded and recorded, but assignments run
   one after another, and an Orchestrator cannot cancel a child run once assigned.
4. **One budget ledger per system.** Assignments do not carry a share of the budget; the whole
   system draws on the project's lines. Model calls are charged to the run that made them; trial
   and regression runs are charged to Runtime (`trials`), so they count against the budget but
   not against any agent's probe cost.
5. **Commutation**: interface only (§3).
6. **Recursion**: an agent is a scoped tool (`agent.<id>`). A whole system called as a tool,
   and a parent system that builds a child system from a project file, are not implemented.
7. **Hibernation, expiring status claims (I-12), and consensus across several humans or stores**
   are not implemented. The interface records the provenance of the one binding it makes.
   Memory does not decay: nothing expires.
8. **Evaluator calibration** runs the Evaluator's instruments, not a model, against three
   human-labelled briefs. With a real model judge, calibration would score the model.
9. **Improvement runs at the system level.** Every binding configures Improve and Adopt change
   (I-6), but in the example only the Orchestrator's Improve is active; it hands failures to the
   Evolver. A Worker or Evaluator improving its own methods would bind an improve method of its
   own.
10. **No scheduler.** Part 2 gives Runtime "scheduling and budgets". The prototype has the
    budgets; a run starts when the command line starts it. There are no queues.
11. **One instance per role, manager-led.** Part 2 allows a role to be a pool, and handoffs and
    peer-led arrangements on the same lifecycle. None is implemented, and Workers exchange
    artifacts only through the Orchestrator. A failed child run comes back as a blocker; the
    Orchestrator does not retry it. No external auditor attaches.
12. **The human's choices are narrower than Part 2's.** A write-back or an adoption is approved
    or rejected, never modified. At a budget warning the human continues, stops or widens; the
    core does not narrow its plan. Pause is a stop that leaves the task owed for the next
    Create; a run does not resume in place.
13. **Act does not replan.** Part 1: "replan only when reality contradicts the plan". The
    Worker's plan is a fixed list of steps; a failed check sends the draft back with feedback,
    and the plan stays the same.

## 7. Where the framework text and the published essays differed

The first framework text quoted Part 1 from a draft and Part 3 from an eight-incident draft. It
was re-sourced on 2026-12-11 to the published Parts 1 and 2 and to the current nine-story Part 3.
Three differences this section used to list are closed:

| Topic | Before | Now, in `framework/` and here |
|---|---|---|
| Is C a layer? | a bracketed fifth need, "[C]" | Part 1: C "hangs off the four by a dot, like a property on an object — not a layer"; a need with no lifecycle stage |
| Memory forms | three (log, state, task workspace) | Part 2: "Memory has four forms": human-readable log, machine-readable state, definitions, task workspace; `definitions` is versioned and changes only through Adopt change |
| C meanings | failure modes from a draft | Part 1's table: commutation "Agents exchanging" → "Memories no longer fully their own"; collision "Agents contesting" → "Errors that do not correlate" |

Rules that no current essay states are tagged `FW` in the framework
([source key](../framework/README.md#source-key)). `tools/check_samples.py` now fails on a section
reference or a story number that the essays do not have.

## 8. Layout

```text
prototype/
  pyproject.toml
  satec/
    core.py          the one lifecycle (Agent)
    roles.py         four roles as data
    methods.py       stage methods per role
    interface.py     the application interface
    adopt.py         Adopt change: the only gate for governed writes
    interaction.py   C: receipts, ownership, disagreement traces; Commutation interface
    system.py        builds a system from a project file
    bare.py          the Step 1 agent: the wrong side of the cases
    contrast.py      eight situations, wrong and right side by side
    provider.py      Provider interface + StubProvider
    records.py       records that cross stage and agent boundaries
    hurm/            human.py · tooluse.py · runtime.py · memory.py
    __main__.py      python -m satec run | fleet | history | rollback | contrast
  examples/research-assistant/
  examples/wrong-and-right.txt
  tests/
```
