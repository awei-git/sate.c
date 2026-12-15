# The SATE.C prototype

A runnable implementation of the system described in the two published essays:

- Part 1, [*SATE.C: A Needs Hierarchy for Agents*](https://uncountablemira.substack.com/p/satec-a-needs-hierarchy-for-agents): the needs and their order;
- Part 2, [*SATE.C: Let's Build an Agentic System*](https://uncountablemira.substack.com/p/satec-lets-build-an-agentic-system): the core lifecycle, HURM support, the project file, four roles and a system of agents.

It sits on top of the framework in [`framework/`](../framework/), and reads the
same project-file schema that `tools/check_samples.py` checks. By default it runs offline: the
model layer is a deterministic stub, and no API key or network is needed. The same command runs
on a real model when the environment names one ([§5](#running-on-a-real-model)).

```bash
cd prototype
pip install pyyaml pytest                 # Python 3.10+
python -m satec run examples/research-assistant/project.yaml
python -m pytest -q
```

The example's expected output is in
[`examples/research-assistant/expected-output.txt`](../prototype/examples/research-assistant/expected-output.txt);
a test reruns the example and compares the two, with the elapsed time masked.

The example is one manager-led system. What the essays name beyond it (the human's other
choices, parallel work, pools, handoffs, peer-led work, a system called as a tool, an auditor,
consensus, decay, scheduling, commutation) is implemented too and is exercised by
[`prototype/tests/test_extensions.py`](../prototype/tests/test_extensions.py), each on a variant
of the example's project file. §1 says which code answers which sentence; §6 says what is still
missing.

To see what each mechanism is for, run the same situations through a system without it:

```bash
python -m satec contrast                  # eight cases, wrong and right side by side (§2)
```

## 1. How the code maps to the essays

### The core (Part 2, Steps 1, 2 and 4)

| Essay | Code |
|---|---|
| Step 1: Input → Create → Act → Output → Deliver | `satec/engine/core.py` `Agent.run`, `create`, `output`, `deliver` |
| Step 2: Eval under Act; "revise returns to Act; accept or stop proceeds to Output" | `Agent.task_loop`; routes `accept` / `revise` / `stop`; `lifecycle.revise_max` |
| Eval checks three objects: outcome, process, real effects | every criterion names its `check`; `methods.run_criteria` runs its test with the agent's instruments |
| "Act and Eval are logical responsibilities" | Act and Eval are separate stage methods even when no model call is involved |
| Step 4: "the improvement loop proposes reusable changes, compares them with a baseline and adopts supported versions" | `Agent.run`'s outer loop: Output → Improve → `AdoptGate.adopt` → refresh input → Create |
| "With n = 1, the Evolution return is disabled, while Act and Eval may still repeat" | `lifecycle.improve_n`; tested in `test_improve_n_1_disables_the_outer_loop` |
| Adoption's four steps (Improve proposes; Runtime's final check and report; the human's authorization; then write-back) | `satec/engine/adopt.py` `AdoptGate.adopt`, in that order |
| "Supported gain → Adopt change: version, record, preserve rollback, refresh input, return to Create"; "No gain or stop → Deliver" | `Memory.commit_definition` writes `vN+1` with `parent`, `rollback_to`, `record`, `authorized_by`; `python -m satec rollback` |
| "Improvement is a multi-run phenomenon … its lessons can only land in a later run's Create" | the adopted version is bound by the *next* Create (new run id), never mid-run |

### HURM and the interface (Part 2, Step 3 and "The interface")

| Essay | Code |
|---|---|
| Human: direction, authorization, correction, pause, and stop | `satec/engine/hurm/human.py`. Judgment points: adopt, write-back outside the permission package, held tool requests, budget warnings, adjudication, and pause / stop / hibernate before every stage. A pause the human ends with `resume` continues the run in place. From outside the process: `python -m satec signal --state DIR stop\|hibernate` |
| toolUse: scoped functions for observing, acting, and delegating, including other agents | `satec/engine/hurm/tooluse.py`: the HURM base (`base_registry`); agents are registered as `agent.<id>` delegate tools |
| Runtime: inference and execution, scheduling and budgets, recovery and controls | `satec/engine/hurm/runtime.py`: run ids, timeouts, the budget ledger, regression, final check, probe persistence, a heartbeat at every stage boundary (`liveness`, `python -m satec alive`), cancellation; `satec/schedule.py`: a queue of runs and a scheduler (`python -m satec queue add\|list\|tick`) |
| Memory: informs and retains; "Memory has four forms" (log, state, definitions, task workspace) | `satec/engine/hurm/memory.py`, one directory per source under the state dir; `reference` sources hold the protected instruments |
| Budget as guidance and boundary (below warning / warning crossed / hard cap crossed); at the warning: "Narrow the plan, return partial work, or request capacity" | `runtime.Budget`: a warning asks the human, who may continue, `narrow` (no further revision, no optional tool request, no improvement step), take the `partial` work now, stop, or widen; at the hard cap Runtime stops and no further stage starts |
| "The binding locks the model version, configuration version, seed, and temperature" | `Agent.create`; Create refuses a provider that is not the pinned model |
| Write-back produces two copies (machine-readable state + human-readable log); "Output passes Eval and human approval before write-back" | `AdoptGate.writeback`: `restore-point/<agent>.json` + `run-log/<run>.md`, approved under the permission package or at the judgment point |
| "The human may accept, reject, or modify the write and issue the next instruction." | `modify` at a write-back corrects the recorded status and leaves an instruction the next Create reports; `modify` at an adoption replaces the proposed parameters, and Runtime's final check runs again on the modified version before anything is written |
| "The interface standardizes what crosses the boundary and establishes consensus when several sources compete. Several humans may issue instructions. Several stores may disagree about current state." | several holders of one right: `hurm.human.consensus: precedence \| unanimous`, every answer kept in `Human.provenance`; a state source with `mirrors: n` is written to every store and read by `Memory.consensus` (majority, then the latest write), with the losing copies named at Create. "Consensus here does not prove that every source is correct": the line is printed with the binding |
| "Regression testing belongs to Runtime … On every run, Runtime retrieves a fixed test set. Eval determines whether the results remain within the permitted range." | `Runtime.select_cases` (seeded set + adopted case law) and `methods.regression_check` in the Worker's Eval (`REG`) |
| The interface: standardize, one binding with provenance, whitelist, writes only through Adopt change | `satec/engine/interface.py` `ApplicationInterface` |
| The missing-tool sequence: Act stops; request; whitelist check; connect or block and log; held for the human | `ApplicationInterface.request_tool` |
| "The probe is in the output … stamped by the interface at delivery, not self-reported" | `ApplicationInterface.stamp`; the eight fields; `stamp_failure` writes the no-output record |
| "The fleet view is an aggregate query over these outputs, so no separate Observer agent is needed" | `runtime.fleet_view`, `python -m satec fleet --state DIR` |

### Roles and the system of agents (Part 2, "Specializations" and "A system of agents")

| Essay | Code |
|---|---|
| "The single agent specializes into exactly four roles" | `satec/engine/roles.py`: four `RoleSpec` records (owns, write authority, stop states, admitted assignment kind, default stage methods). There is one agent class, `core.Agent`; a role is data plus the stage methods its binding names (`satec/engine/methods.py`) |
| Worker "may alternate tools and revisions, then stop with a result, partial work, or explicit blockers" | `produce` / `check_criteria`; a blocker becomes status `blocked`, never `delivered` |
| Orchestrator: "Dispatching, waiting, messaging, cancellation, collection, and combination all happen inside Act" | `coordinate` / `check_combined` / `delegate_target`: dispatch, bounded wait, collect, combine. With `stages.act.fan_out: n` the task goes to n members of a pool at once (`Contact.assign_many`); a run not back within `wait_max_s` is cancelled and stops at its next stage boundary |
| "It bounds fan-out and waits, recovers failed child runs, and checks the integrated result. The Orchestrator records who owns the work and which dependent contexts need refreshing after a handoff." | `interactions.failed_assignment: report \| retry \| handoff`, `retry_max`; `Contact.handoff` records both owners and the agents whose returns were built on the old owner's work |
| "Workers may exchange artifacts, but ownership and write scope stay explicit." | `Contact.give`: a read-only copy for the receiver; the task's owner does not change; the giver needs the receiver on its whitelist |
| "A role may be a pool." | `pool: n` on an agent entry: n instances of one binding (`writer.1`, `writer.2`), each with its own interface, journal and restore point |
| "This system is manager-led, though handoffs and peer-led arrangements can use the same lifecycle." | `interactions.assembly: handoff \| peer-led` with `chain: [producer, reviewer]` (`System.run_chain`). No Orchestrator. In a handoff the work and its ownership pass to an Evaluator; peer-led, a second Worker reviews (assignment kind `review`), its verdict is advice, and agreement between peers of one model family is recorded as correlated |
| "Recursion follows from toolUse. A system may call another agent or an entire agentic system as a scoped tool. The called system exposes an interface, input contract, budget, and returned evidence." | a whitelist entry `system.<name>` with `config: {project, budget}`: the child system is built from its own project file, runs inside the smaller of its own budget and the caller's grant, returns its stamped probe, and its spending is charged to the caller |
| "An external auditor attaches through the same route, receiving only the access declared in its project file." | a whitelist entry `auditor.<name>` with `config.access`; `satec/audit.py` reads the state directory through a view that opens only those names. A check whose evidence is outside the access is reported `not examined`, never passed. `python -m satec audit` |
| Roles table, Improve column: Worker "Skills and working methods" | `improve_own_method` with `stages.improve.steps`: a Worker diagnoses the failures it was sent back with and proposes a change to its own method; the same Adopt change decides, and the target must be in the Worker's write scope |
| Evaluator "owns a judgment and remains read-only … reject, or abstain" | `judge` / `check_judgment`; an Evaluator binding with a write tool or `writes_candidate: true` is refused at Create |
| Evolver "proposes changes … compares them with a baseline … Changes to the Human support remain recommendations" | `propose` / `compare_baseline`; `AdoptGate.adopt` turns `hurm.human` targets into recommendations and sends out-of-authority targets to their owner |
| "Assignments carry task IDs, criteria, scope, and budgets. Returns carry artifacts or verdicts, status, and evidence." | `records.Assignment`, `Receipt`; `interaction.Contact.assign` / `admit` / `returned`. `interactions.assignment_budget` gives each assignment a share; a run that spends its share stops with `budget.assignment` while the system's own lines are untouched; the return reports what was spent |
| "Following the project files, every agent's permissions and visibility are defined in advance" | each agent's whitelist = the project whitelist narrowed by its binding's `allow` / `deny` |

### Part 1

| Part 1 | Code |
|---|---|
| Survival: "Recovery with verification. After an interruption, the agent checks whether that action already happened before it resumes." | the act-call journal in the task workspace; `Agent.restore` asks the world through the tool's read-back; for an effect outside the task workspace, the interface does not send again a call that already happened (matched on tool and arguments) |
| "For an agent, survival is reproducibility, not continuity." | the binding record and input fingerprint; Memory restores definitions and state into a new process |
| Action: work closes against criteria written in advance | the Worker writes its plan with the bound criteria before any result |
| Action: "replan only when reality contradicts the plan" | a listed document that cannot be read changes the Worker's plan, with what was expected, what was observed and what changed recorded in the plan (`plan.replans`) |
| Survival: "Layered memory … stored separately, because they decay at different rates" | `retain: {runs: n}` on a source (`Memory.decay`): working context older than n runs is deleted, logs older than n runs move to `archive/`; state keeps its value but its claims expire; definitions and case law do not decay |
| Hibernation ([`framework/support.md`](../framework/support.md), from the Part 4 draft: Runtime may suspend execution while Memory keeps the restore state) | at a pause, or on an operator's signal, the answer `hibernate` ends the run with status `hibernated` and a checkpoint (stage, attempt, feedback) in the restore point; the next Create for the same goal wakes it and continues the attempt count |
| Trust: "Judges are calibrated before they may veto" | `System.calibrate`: the Evaluator's instruments are scored against human-labelled briefs before its rejection counts as a veto; without calibration the human adjudicates |
| Trust: "Everything leaves a trace" | probe records, tool-call log, run logs, final-check reports |
| Evolution: allowed "Rewriting lifetime memory: case law, skills, procedures"; locked "The rubric the selection runs on" | `case-law` and `definitions` are writable through Adopt change; criteria and instruments in `protected_criteria` are not writable by anyone |
| C "hangs off the four by a dot, like a property on an object — not a layer" | no stage is added; `satec/engine/interaction.py` sits on the delegate path |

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

Three of them fail the way an incident in Part 3 does (`INC-unwritten-article`,
`INC-ghost-worker`, `INC-unverified-plans`); the case output names the incident by its stable ID
and title. Case 6 was tied to "The rubber-stamp approver", a story of the pre-publication draft
that the published Part 3 does not tell; it names no incident until the author maps it.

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

**Commutation is a prototype choice.** Part 1 names it ("Agents exchanging", tending to produce
"Memories no longer fully their own"); neither essay specifies a protocol, so the one in
`interaction.Commutation` is this prototype's and can be replaced without touching the core:

- what is exchanged is an adopted definition version and the case law recorded with it; nothing
  behind the fence is offered;
- what arrives is a proposal, never a write. It passes the receiver's own Adopt change: Runtime's
  final check on the receiver's fixed cases, then the receiver's human. One side may adopt and
  the other refuse;
- the adopted version keeps its origin (system, version, who authorized it there) in its record.
  `Commutation.lineage` reads it back, and `shared_origin` tells when two systems' methods come
  from one source, so that their agreement is not counted as two independent witnesses.

The [architecture page](ang-architecture-2026-12-09.md) describes commutation differently: agents
sharing progress and blockers and adjusting plans, roles and handoffs together, then refreshing
the affected contexts. Of that, the prototype has the handoff record with its list of contexts to
refresh; it has no shared replanning between agents.

## 4. Writing a project file

This section is about the YAML form of the project file, which `satec run` reads. A new project
file is JSON from the one template and runs with `satec run` (or `satec exec`); it can be built from a
project package ([`builder.md`](builder.md)). There is one engine
([`architect.md`](architect.md) §1): a JSON file runs on the same role engine as the YAML form
(`satec/flow.py`). Runtime carries out the file's `flow`; each agent step is an assignment
through Contact to that agent's own lifecycle, and each tool step is Runtime's call through the
interface, with act tools read back (I-13). A file whose one agent calls every tool of its flow
itself runs as that agent's single lifecycle instead (`architect.md` §4: the architect is one).
A file `satec/fill.py` binds runs without its `flow`: Create puts the working directory back at
the restore point, Act is the worker's agent run, Eval runs the checks, the probe, the protected
files' check, the evaluator's review and the verdict without a model, and Output writes the
run's record. Today that is a file with one worker that is an agent run, at most one evaluator,
and only the builder's own tools (dupcharge); `fill.fits` names what else a file holds.
For `satec run`, the project file is the only input. The schema is [`framework/project-file.md`](../framework/project-file.md);
check yours with `python tools/check_samples.py --strict path/to/project.yaml`. To make it run,
the prototype reads a few extra fields (marked `# prototype` in the example):

| Where | Field | Meaning |
|---|---|---|
| `input.criteria[]` | `test: {tool, args}` | the instrument that checks the criterion; `$candidate`, `$workspace`, `$before`, `$tool_calls`, `$whitelist` are filled in by the stage method. No test → the criterion is abstained on and left to the human |
| `hurm.tooluse.whitelist[]` | `config` | settings for the tool, e.g. `root:` for the corpus tools, `timeout_s:` |
| `hurm.runtime.model` | `provider`, `family`, `price_per_1k_tokens` | `provider: stub` selects the offline provider; `family` feeds the correlated-evidence rule; the price is what the money line counts |
| `hurm.memory.sources[]` | `path` | file for a `reference` source |
| `hurm.memory.sources[]` | `mirrors`, `retain: {runs}`, `claims_expire_after_s` | a state source held in several stores; how many runs of working context or logs to keep; how old a status claim may be before Create checks its artifact again (I-12) |
| `hurm.human` | `consensus` | `precedence` (default) or `unanimous`, when several authorities hold one right |
| `hurm.runtime` | `isolation` | `process`: every tool call runs in its own process and is killed at its timeout (needs `fork`); default `thread` |
| `hurm.tooluse.whitelist[]` | `system.<name>` with `config: {project, budget}`; `auditor.<name>` with `config: {access}` | another system as a scoped tool; an external auditor and what it may read (`probes`, `run-log`, `definitions`, `restore-point`) |
| `agents[]` | `pool` | number of instances of this binding |
| `interactions` | `assembly`, `chain` | `manager-led` (default), `handoff` or `peer-led`; for the last two, the producer and the reviewer |
| `interactions` | `failed_assignment`, `retry_max`, `cancel_grace_s`, `assignment_budget` | `report`, `retry` or `handoff`; how many times; how long a cancelled run gets to stop; each assignment's share of the budget |
| top level | `prototype: {entry, definitions, regression_seed, case_law}` | the agent that receives the project goal; the reusable definitions seeded as `v1` on an empty store; which sources hold the seeded regression set and the case law |

Each agent's binding file (schema: [`samples/agents/`](../samples/agents/)) adds:

| Field | Meaning |
|---|---|
| `stages.act.method`, `stages.eval.method`, `stages.improve.method` | stage methods from `satec/engine/methods.py`; the role supplies defaults |
| `stages.act.task`, `stages.act.definitions` | Worker: the provider task, and which definitions Create binds |
| `stages.act.route` | Orchestrator: which agent gets the task and which gets the candidate |
| `stages.improve.evolver`, `stages.improve.proposal_target` | Orchestrator: who receives failures as a target, and what the proposal may change |
| `stages.act.fan_out` | Orchestrator: send the task to this many pool members at once and keep the first return the judge passes |
| `stages.improve.steps` | any role: the number of improvement steps of its own loop (default 1: disabled) |
| `stages.eval.regression` | Worker: run Runtime's fixed set on every run, with a permitted number of failures |
| `stages.create.snapshot` | observe tools whose result is recorded before Act (used for real-effects checks) |
| `hurm.tooluse.allow` / `deny` | the agent's slice of the project whitelist |

Swapping the project file swaps the system without touching `satec/`:
[`prototype/tests/fixtures/solo/project.yaml`](../prototype/tests/fixtures/solo/project.yaml) is a
one-Worker system on a different corpus, run by `test_a_different_project_file_is_a_different_system`.

## 5. What is a stub

| Stub | What it really does | What would replace it |
|---|---|---|
| `StubProvider` | two readable rules: rank note lines by word overlap with the goal and cite them; map a failed instrument to a parameter change. Same input, same output | `ExternalProvider`, implemented: the same two tasks written as instructions, answered by a real model as schema-checked JSON. Chosen by the environment, below |
| `ScriptedHuman` | approves adoptions, denies held tools, continues at budget warnings, upholds rejections, unless a test scripts otherwise; every decision is printed and recorded | `--human ask` (`ConsoleHuman`) prompts on stdin; a real deployment would put a review surface here |
| `price_per_1k_tokens` | a made-up price so the money line has something to count; nothing is billed | on a real model it is not used: each call's cost comes from the provider's record (the command line's reported cost, or the reported tokens at the prices you set) |
| `web.fetch` | catalogued in the HURM base so a project can be seen refusing it; raises if ever connected | a real network tool, still behind the whitelist |
| `charges.create` | appends one line per call to a file under the state dir, standing in for an outside service that does not deduplicate; used by case 1 only | a payment or staging API, with its own read-back |
| Runtime trials | one isolated first attempt of the summarize task per case, judged by the outcome instruments only, no tools, no write-back | trials that run the full Worker lifecycle in a sandbox |

The tools that check the brief (`check.citations`, `check.coverage`, `check.length`,
`check.effects`, `audit.tool_log`) are real code, not stubs; the brief format they check (one
bullet per claim ending in `[doc:line]`) is a prototype choice.

### Running on a real model

`python -m satec run` takes its model from the environment. With nothing set it is the stub, as
above. To run the research-assistant example on a real model, set a provider and a model id
and run the same command:

```bash
cd prototype

# a Claude model through the `claude` command line, on the account it is signed in with
SATEC_PROVIDER=claude-cli SATEC_MODEL=claude-sonnet-5-5 SATEC_EFFORT=low \
  python -m satec run examples/research-assistant/project.yaml

# the Anthropic API (prices: USD per million tokens, from the provider's price list)
export ANTHROPIC_API_KEY=...            # in your shell, never in a file in this repository
SATEC_PROVIDER=anthropic SATEC_MODEL=<model id> \
SATEC_PRICE_INPUT_PER_MTOK=<in> SATEC_PRICE_OUTPUT_PER_MTOK=<out> \
  python -m satec run examples/research-assistant/project.yaml

# any endpoint that speaks the OpenAI chat-completions protocol
export OPENAI_API_KEY=...              # or SATEC_API_KEY
SATEC_PROVIDER=openai SATEC_MODEL=<model id> [SATEC_BASE_URL=<endpoint>] \
SATEC_PRICE_INPUT_PER_MTOK=<in> SATEC_PRICE_OUTPUT_PER_MTOK=<out> \
  python -m satec run examples/research-assistant/project.yaml
```

| Variable | Meaning |
|---|---|
| `SATEC_PROVIDER` | `stub` (default), `claude-cli`, `anthropic` or `openai` |
| `SATEC_MODEL` | the model id as the provider names it. Pin a full id: a reply from any other model, other than a dated snapshot of this id, is refused (I-4) |
| `SATEC_API_KEY` | the key; if unset, `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`. `claude-cli` reads no key |
| `SATEC_BASE_URL` | another endpoint for the same protocol |
| `SATEC_PRICE_INPUT_PER_MTOK`, `SATEC_PRICE_OUTPUT_PER_MTOK` | required for `anthropic` and `openai`, whose replies report tokens but not cost |
| `SATEC_EFFORT` | effort for `claude-cli` (`low` keeps the example's calls at a few seconds) |
| `SATEC_TIMEOUT_S` | seconds per model call, in place of the project's `external_call_s` (30 s in the example) |
| `SATEC_MAX_TOKENS`, `SATEC_MODEL_FAMILY` | reply limit (2048); family for the correlated-evidence rule (default: the vendor) |

What changes, and what does not:

- **The binding.** Before anything binds, the environment's model replaces the project's model
  line, and the run says so on its first line (`[U] model from the environment: ...`). Create
  pins `<model id>@<route>`, for example `claude-sonnet-5-5@claude-cli`: a real model id is
  already a version, and the same id by another route is another binding, with its own price and
  defaults. The project file is not edited. The input fingerprint changes, because the input did.
- **The stamp.** `cost` is the sum of the run's call records, not tokens at a made-up price;
  `elapsed` is wall time; `tool_calls` is the interface's log, as before. Each probe also carries
  `model_calls`: per call, the provider, the requested and served model, input and output
  tokens, cost and its basis, the duration Runtime measured, the provider's request id and
  the sampling used. `python -m satec run` prints them under *Model calls*, and Runtime keeps
  them in `runtime/model-calls.jsonl` in the state dir. A call is charged even when its answer is
  then refused.
- **The reply.** Each task has a written contract and a JSON schema (`TASKS` in
  `satec/provider.py`). The Anthropic API is asked through a forced tool whose input schema is
  the task schema; the command line gets `--json-schema`; the OpenAI protocol gets JSON mode.
  A reply outside the schema stops the run as `model.output`; a failed call as `model.call`.
- **What stays the stub.** `python -m satec contrast` (§2) and the bare agent always use the stub,
  as do the tests, except one: `tests/test_provider.py` ends with a live test. It is skipped
  unless the shell that runs pytest sets `SATEC_PROVIDER` and `SATEC_MODEL` (and a key for the
  HTTP providers); every other test clears these variables and runs offline.

A real model does not give the expected output: it chooses lines on its own, and runs differ.
Known differences on the example are in §6, items 17 to 19.

## 6. Known boundaries

What the prototype does not do, or does only in part:

1. **Isolation is by process, not by sandbox.** Governed writes need an `AdoptTicket` that only
   the gate mints, and tools only reach the task workspace. With `isolation: process` a tool call
   runs in its own process: it cannot change the caller's memory, and it is killed at its
   timeout. Nothing confines its file system or network access; that needs a container or an OS
   sandbox behind the same interface, which plain Python does not provide. The default is
   `thread`, where a call past its timeout is abandoned, not killed. Process isolation uses
   `fork`, so it is not available on Windows, and Python warns about forking a process that has
   threads.
2. **A model call is never killed by Runtime.** Tool calls can be isolated; a provider call runs
   in a thread under a timeout. Cancellation and the operator's signals take effect at the next
   stage boundary, not in the middle of a call. A real model's transport has its own timeout set
   to the same value (the command line is killed, an HTTP request gives up), but a call that
   times out returns no usage record, so whatever the provider bills for it is not charged.
3. **The heartbeat is written at stage boundaries.** `liveness` counts an agent as absent when
   its last beat is older than the window. An agent stuck inside one long stage looks alive
   until the window passes; nothing restarts it. The scheduler takes over a lock whose holder
   has gone silent; it does not kill the holder.
4. **Fan-out sends the same task to several members.** It does not split a task into different
   subtasks; the Orchestrator's plan is still task, then candidate, then combine. Round-robin
   over a pool is per process and is not persisted.
5. **Trial and regression runs are charged to Runtime** (`trials`), so they count against the
   budget and against an assignment's share, but not against any agent's probe cost.
6. **Commutation is one protocol of several possible** (§3), exchanged between two systems in
   one process. There is no transport, and no exchange of working context between agents.
7. **A called system takes no arguments.** Its input contract is its own project file: goal,
   criteria and scope are fixed there. The caller chooses which system and how much budget. The
   human is the same person seen with the called system's authorities.
8. **The auditor is five fixed checks**, not an agentic system. The essays say how an auditor
   attaches and what it may see, not what it runs.
9. **Consensus covers humans and state stores.** Part 2 also names toolkits that "expose
   equivalent actions under different names" (the registry maps aliases to one standard name)
   and Runtime providers that "enforce resources differently" (not implemented: there is one
   Runtime).
10. **Evaluator calibration** runs the Evaluator's instruments, not a model, against three
    human-labelled briefs. With a real model judge, calibration would score the model. This
    cannot be shown with a deterministic stub.
11. **Only the Worker has an improvement method of its own.** Every binding configures Improve
    and Adopt change (I-6), and `stages.improve.steps` works for any role. The Evaluator's
    methods are fixed instruments and the Evolver's is the stub's one rule, so neither has
    anything reusable of its own to change here.
12. **Replanning is one case.** The Worker replans when a listed document cannot be read. Other
    contradictions between plan and world end the attempt as a blocker.
13. **Case law and definitions never decay**, by choice: a rule that retired tests without a
    human would weaken the fence. Retention is counted in runs, not in time.
14. **The scheduler is a single process.** One run at a time per queue directory; `tick` runs
    what is due and returns. Nothing calls `tick` for you: a cron entry or a service does.
15. **Hibernation is asked for, not automatic.** A human or an operator's signal puts a run to
    sleep at a stage boundary. Runtime does not suspend a run by itself around a long external
    job, which is the case the framework describes.
16. **Pause from the console is by signal file.** `--human ask` cannot interrupt a running
    process from stdin; `python -m satec signal` leaves a stop or hibernate signal that is read
    before the next stage. A scripted human can pause and resume in place.

17. **On a real model, the fixed regression case can fail under `summarize@v1`.** The seed case
    (`seed-wal-two-notes`) asks for coverage of two notes with two bullets and no
    `cover_all_sources`. The stub's ranking happens to take one line from each note; a real model
    may take both from one note, as Claude Sonnet 5.5 did in both runs of 2026-12-12. A regression
    failure then routes the writer to *revise*, and a revision uses the same definition, so it
    spends the revise budget (3) without a chance of passing. The run still delivers through the
    checker and coordinator, but the writer's own output is `partial`. A regression failure that
    no revision can fix should stop, or go to Improve; the prototype does not tell the two apart.
18. **The Evolver's token gate is set for the stub.** `max_token_increase: 2000` (E3) compares
    the tokens of trial runs. The command line sometimes reports about twice the tokens for a call
    of the same size (it may take more than one turn for one structured answer; the call record
    keeps `turns`). In the same runs, one candidate trial took 5,438 tokens against 2,469 for the
    baseline, E3 failed and the proposal was not adopted. On a
    real model this bound needs to be set from measured variance.
19. **Sampling is pinned only where the route takes it.** Create binds `temperature: 0`; the HTTP
    providers send it, the command line takes none and runs at its default. Each call record
    says which (`sampling`). The seed is recorded in the binding but not sent to any route.
## 7. Where the framework text and the published essays differed

The first framework text quoted Part 1 from a draft and Part 3 from an eight-incident draft. It
was re-sourced on 2026-12-11 to the published Parts 1 and 2 and to the nine-story Part 3 draft of
that date; on 2026-12-12 its references moved to the stable incident IDs of the published
fifteen-incident Part 3.
Three differences this section used to list are closed:

| Topic | Before | Now, in `framework/` and here |
|---|---|---|
| Is C a layer? | a bracketed fifth need, "[C]" | Part 1: C "hangs off the four by a dot, like a property on an object — not a layer"; a need with no lifecycle stage |
| Memory forms | three (log, state, task workspace) | Part 2: "Memory has four forms": human-readable log, machine-readable state, definitions, task workspace; `definitions` is versioned and changes only through Adopt change |
| C meanings | failure modes from a draft | Part 1's table: commutation "Agents exchanging" → "Memories no longer fully their own"; collision "Agents contesting" → "Errors that do not correlate" |

Rules that no current essay states are tagged `FW` in the framework
([source key](../framework/README.md#source-key)). `tools/check_samples.py` now fails on a section
reference the essays do not have, on an incident ID that is not in Part 3's table, and on any
numbered Part 3 reference.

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
    interaction.py   C: receipts, ownership, fan-out, handoff, disagreement traces, commutation
    system.py        builds a system from a project file; assemblies; a system as a tool
    audit.py         the external auditor: fixed checks over declared access
    schedule.py      Runtime scheduling: a queue of runs
    bare.py          the Step 1 agent: the wrong side of the cases
    contrast.py      eight situations, wrong and right side by side
    provider.py      Provider interface + StubProvider + ExternalProvider (a real model, chosen by SATEC_PROVIDER)
    execjson.py      reads and checks a JSON project file; its clients; python -m satec exec
    flow.py          runs it on the role engine: Runtime schedules its flow, each agent step
                     is an assignment to that agent's lifecycle
    fill.py          binds a project file to the engine: its lifecycle runs the file, without
                     its flow (today the files whose one worker is an agent run, as dupcharge)
    clients.py       model clients a JSON project file can name
    records.py       records that cross stage and agent boundaries
    hurm/            human.py · tooluse.py · runtime.py · memory.py
    __main__.py      python -m satec run | fleet | history | rollback | contrast | alive | audit | signal | queue
  examples/research-assistant/
  examples/dupcharge/        one small system twice: handbuilt.py and project.json, and the
                             regression test that requires them to run the same
  examples/wrong-and-right.txt
  tests/
```
