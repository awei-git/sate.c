# Tetra — reference implementation

Tetra's research platform as a SATE.C project file. Tetra is the second real system read through
the framework, and the child in Part 2's pair: a system that does research and signals, built and
maintained by another system ([`../mira/`](../mira/)).

| File | What it is |
|---|---|
| [`project.json`](project.json) | **The project file.** Structured, generated from the code, run as written: the tools that can be called, each agent's prompt and model, each agent's read and write rights on each memory source, the order of the steps |
| [`reading.yaml`](reading.yaml) | The reading: the same system field by field against the framework, with a source and a status on every value and the gaps declared. Written for people; nothing runs it |

## The project file

`project.json` has the structure of
[`framework/project.template.json`](../../../framework/project.template.json), the one template
every project file comes from. Mira's file has the same keys in the same order at every level
and different content.

None of its content is typed from memory of the code. `tools/gen_project_json.py` parses the
architecture repository at commit `b258998` and copies out the prompt texts, model preferences,
temperatures, timeouts, retry rules, tool signatures and unit settings. It stops with an error
when the code no longer has the shape a rule expects. Ids, the wording of the criteria and which
memory a tool writes are in tables at the top of the generator; every file, function and test
those tables name is checked to exist.

```bash
python tools/project_file.py check samples/projects/tetra/project.json      # structure is the template's
python tools/gen_project_json.py tetra --repo <clone at b258998> --check    # content is what the code says
cd prototype && python -m satec exec ../samples/projects/tetra/project.json --plan
```

What is in it:

- **4 agents**: `macro`, `micro`, `crowd` and `synthesizer`. Each has its system
  prompt and step prompts as text with a SHA-256, every placeholder mapped to what it reads, the
  temperature of each step, the order of models it prefers, and the value stored when a call fails.
- **Memory rights per agent**, derived from what each prompt reads: `macro` reads `slice.macro`,
  `book` and `track-record` and never `slice.micro` or `slice.crowd`; in round 2 each analyst reads
  `run.round1`; `synthesizer` reads both rounds, `book` and `quant-signals` and no slice.
- **20 tools** with entry point, file and line, and parameters read
  from the signature. All four agents have `"tools": []`: only the surrounding code calls tools.
- **5 model clients** with default model, environment variable,
  token cap, timeout and retry rule; `null` where the code sets none.
- **The flow**: assign models, round 1, round 2, synthesis, then the optional ledger write.

`python -m satec exec` runs the file: it checks every prompt against its hash and every read
against the agent's rights, fills the prompts, calls the clients in the order the file gives and
calls the tools the flow names. `prototype/tests/test_execjson.py` runs the file and the
repository's own `run_debate` side by side with the same scripted clients, in five situations
(one client per role, fewer clients than roles, failed calls, fenced replies, every synthesizer
failing), and requires the same model calls (client, system prompt, prompt, temperature), the same
payload and, with the ledger step on, the same bytes in the signal ledger and the attempt log.

## Evidence rule

Every fact about Tetra in `reading.yaml` comes from the public architecture repository,
[awei-git/tetra-architecture](https://github.com/awei-git/tetra-architecture), at commit
`b258998`, and carries the tag `TA` with a file and line. That repository is a curated extract:
portfolio code, data, prompts and the agent integration stay private, so "nothing on record"
means the extract is silent. Where a field holds a framework rule that the repository does not
show, it is tagged `P1`, `P2` or `FW` and marked `prescribed`. Where the repository is silent, or
answers a field in a way the schema has no value for, the field is a **declared gap**
(framework/project-file.md §11).

`python tools/check_arch_refs.py --ta <clone> --ma <clone>` checks that every cited file and
line exists at the pinned commit; `--show` prints the lines.

Status words:

- `running`: the repository's own status tables say it is in service.
- `unverified`: the code and its tests are there, and the repository says it is not yet in
  service, not enforced in code, or waiting on a draft; also where code exists and nothing checks
  the result.
- `prescribed`: a framework rule; the repository shows nothing that carries it out.

## Where the agents are

Part 1 defines an agent as a function acting on memory. Part 2's first step is already an agent,
"The simplest agent shape: Input, Create, Act, Output, and Deliver": "A model receives a request,
calls tools if available, and returns an artifact" (P2 §Step 1). Tools are optional in that
definition, and so is a loop. By it the language-model debate in Tetra is four agents:

| Agent | Role | Memory it is bound to | Act | Output |
|---|---|---|---|---|
| macro analyst | Worker | the macro slice and the shared book | one call per round | up to five trades, recorded as `debate.r1.macro` |
| micro analyst | Worker | the micro slice and the shared book | one call per round | recorded as `debate.r1.micro` |
| crowd analyst | Worker | the crowd slice and the shared book | one call per round | recorded as `debate.r1.crowd` |
| synthesizer | Orchestrator, the collect-and-combine half | both rounds and the quantitative model outputs | one call, walking a fallback chain of providers | trade plans, conflicts and which side it takes |

None of the four is given a tool. Each is bound to a persona and a slice at Create, receives its
data inside the prompt, and returns JSON. The plan and the assignment, which an Orchestrator would
otherwise do, are fixed in code: three roles, three rounds.

Two roles have no agent. Eval is deterministic code that scores the analysts' calls against
market closes; a confirmatory report needs a protocol frozen before the calls it counts, and
today that protocol is a draft. Improve does not exist in the extract. A second
population of agents, the coding agents that build and operate the platform, is outside the
extract.

## Component → project-file field

| Tetra component (TA) | Framework part | Field in `reading.yaml` | Status |
|---|---|---|---|
| Role-split debate, rounds 1 and 2 | Act; C as collision | `agents[macro-analyst, micro-analyst, crowd-analyst]`, `interactions` | running |
| Synthesis, round 3 | Orchestrator's combine; the conflict ruling | `agents[synthesizer]`, `input.criteria[T-C8]` | running; nothing checks that the ruling is given |
| Data slices | Memory scope per agent, bound at Create | `hurm.tooluse.whitelist[data-slices]`, `input.scope.may_read` | running |
| Provider clients and tier routing | Runtime: model binding, retries, timeouts | `hurm.runtime.model`, `hurm.runtime.timeouts`, `input.budget` | running; the model is not pinned at Create |
| Signal ledger and attempt log | Output evidence; Memory as log | `input.criteria[T-C4]`, `hurm.memory.sources[signal-ledger, attempt-log]` | ledger running; round-2 revisions are not extracted |
| Outcome scoring | Eval, real effects, separated from the producers | `input.criteria[T-C4]`, `agents[evaluator]`, `protected_criteria.instruments` | unverified: the scoring protocol is in draft |
| Pre-registration gate | The fence; criteria fixed before work | `input.criteria[T-C3]`, `protected_criteria` | gate running; the scoring protocol it would fence is a draft |
| Point-in-time store | Memory with one read rule | `input.criteria[T-C1]`, `hurm.tooluse.whitelist[pit-read]` | running |
| Forward capture, hash chain, git anchor, verifier | Memory that cannot be rewritten quietly; a status claim tied to evidence | `input.criteria[T-C2]`, `hurm.memory.claims[the forward chain is intact]` | unverified: the timer is not installed |
| Strategy lifecycle and paper books | Eval before a claim is made; read-back after a write | `input.criteria[T-C5, T-C6]`, `hurm.tooluse.whitelist[paper-step]` | books running; the 20-day rule is not enforced in code |
| Five-stage platform day | Create and Act per stage, with real-effects checks and receipts | `input.criteria[T-C7]`, `hurm.tooluse.whitelist[stage-job]` | unverified: the scheduler still runs the four-step chain |
| systemd timers and unit timeouts | Runtime: scheduling, recovery | `hurm.runtime.process_manager`, `hurm.runtime.recovery` | running; no heartbeat; the scheduled chain has no timeout per stage |
| Export, privacy scan, hardened units | toolUse and the permission package | `hurm.tooluse.whitelist[export-deploy]`, `hurm.human.permission_package` | running |
| Track-record block in the round-1 prompt | Memory informing the next run; the start of Improve | `hurm.memory.sources[track-record]`, `agents[evolver]` | unverified: the slot is passed an empty string |

## What the reading found

Strong, and stricter than the framework asks:

1. **The fence (I-2).** The definition of better is frozen before results exist. Scoring
   parameters come only from the protocol; changing one changes the file's hash and the gate
   refuses to run. A frozen file never changes. The gate is enforced; the scoring protocol is
   still a draft, so today's reports are exploratory.
2. **Eval is separated from the producers.** The models' calls are judged by code against market
   closes, entered at the first close after the call provably existed. The scorer takes its
   parameters only from the protocol.
3. **Evidence is tied to its record (I-12).** Ledgers are hash-chained, so a rewrite is
   detected; the chain head is anchored outside the database, and a verifier recomputes
   everything offline. The repository states the anchor's limit itself: a checkpoint, not proof.
4. **Read-back after a write (I-13)** in the paper driver, the stage runner and the anchor tool.
5. **Collision by design.** The analysts are separated by what they can see, and by provider
   client when enough are present.

Thin or absent, each a field in the file:

1. **Who produced what.** The payload handed to the ledger names the clients and their models,
   not which client played which analyst, and not which provider wrote the synthesis. The ledger
   keeps the signals and a hash of the payload, not its text. A per-role score can be computed;
   it cannot be tied to a model from the ledger alone.
   (`hurm.runtime.model.recorded`, `interactions.disagreement_trace_source`)
2. **A run that produced nothing still reports success.** An analyst whose call fails returns an
   empty view, a synthesis that fails on every provider returns a placeholder, and the run's
   status is `success` either way. (`output.probe_on_record.no_output`)
3. **Recording is not confirmed.** The default sink records nothing, and a sink that fails is
   logged while the run goes on. (`hurm.tooluse.whitelist[signal-ledger-append]`)
4. **Timeouts are not on every external call (I-15).** Two of the five model clients set one;
   the other three pass none of their own, and the scheduled chain sets no timeout per stage.
   (`hurm.runtime.timeouts`, `input.budget`)
5. **Shared-model runs are not flagged (I-16).** With fewer clients than roles the analysts
   share one, down to one client playing all three. No field says so; the count of clients in
   the payload shows it. The synthesizer's first choice is also the macro analyst's client, and
   the example workbench environment names a single provider.
   (`interactions.same_family_source`, `hurm.runtime.model.on_record_note`)
6. **No restore point for a debate, no heartbeat for a run.** A stuck job is ended by its
   timeout; nothing reports it sooner. (`hurm.memory.restore_point`, `hurm.runtime.recovery_source`)
7. **No Improve in the extract.** The scored history does not come back to the analysts; the
   prompt has the slot and the code leaves it empty. (`hurm.memory.sources[track-record]`)
8. **Budget.** Hard caps exist for time and attempts; there is no warning line, no token cap per
   run and no money budget. (`input.budget`)
9. **Two rules are not enforced in code:** the 20-day paper observation period, and the
   synthesis saying which side it takes; the output has no field for the side taken.
   (`input.criteria[T-C5, T-C8]`)

Most of the declared gaps on `hurm.memory.sources[...].write` are of one kind: the store is
written directly by a job, with no gate per write. The framework's value for a
governed write is `adopt_change`, and Tetra's stores do not go through one; the file says what
they do instead.

## Parent and child

Part 2, "A system that builds systems", describes two systems: System 1 does research, signals
and trading; System 2 builds, maintains and improves System 1. "System 1 is a system while it
runs and a tool when System 2 calls it." Tetra is System 1 here. The repository says it is
"built and operated by one person, mostly through coding agents"; those agents, and the issue
bus, review rule and release chain they work under, are in [`../mira/reading.yaml`](../mira/reading.yaml),
which lists Tetra as the tool `system.tetra`.
