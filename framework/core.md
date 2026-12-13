# SATE.C core — lifecycle contract (v1)

The core is a framework: stages, loops and the rules that connect them. It contains no
environment. Everything it needs from the world comes through HURM ([`support.md`](support.md)).
Source tags are explained in [`README.md`](README.md#source-key).

MUST / MUST NOT / MAY are used in their usual sense. A system conforms to SATE.C v1 when every
agent in it runs this lifecycle and every invariant in §6 holds.

## 1. Needs

| Need | Definition (AP) | Served by | It is met when |
|---|---|---|---|
| **S · Survival** | Establish and sustain operation for the intended lifetime, until completion or authorized stop. | Create; Runtime recovery; Memory restore point | The input survives intact, "so the function can stand up again as itself" (P1 §The substrate); it wakes up knowing what it owes (P1 §The claim) |
| **A · Action** | Use that operating capacity to perform tasks and produce work. | Act | Work closes against criteria written in advance (P1 §Action) |
| **T · Trust** | Establish justified reliance on work and behavior, within enforced boundaries. | Eval; Output evidence | A third party can check the claim (P1 §Trust); "Trust is the goal; evaluation provides the evidence." (AP, P2 §Step 2) |
| **E · Evolution** | Improve reusable behavior against a measured baseline; retain earlier capabilities. | Improve; Adopt change | Failures change later behavior, and the definition of better stays where it was (P1 §Evolution) |
| **C** | Build on competent agents: orchestrate roles, run parallel work, collaborate, resolve collisions, and adapt together through commutation. | Interaction rules (§5) | Agreement between agents counts as evidence only when their errors are independent: collision is worth having for "Errors that do not correlate" (P1 §C), and after one round of mutual review two models' answers moved closer whether or not the reviewer was a different model (P3 INC-one-look-convergence) |

**Dependency.** S → A → T → E is a dependency of needs: "Without operation there is no work;
without work there is nothing to assess or rely on; assessed work gives improvement a baseline."
(AP, P2 §Step 2). "A production agent needs all of it, in order. That ordering is the claim."
(P1 §The claim). "Runtime checks may run
before an action without reversing this dependency" (AP). C builds on individual competence.
Human supervision governs the whole hierarchy.

A need failure and a structure failure are different diagnoses (FW): a **needs failure**
is a need with no owner, or a higher need served while a lower one is unmet; a **structure
failure** is a broken stage, loop edge, handoff, HURM support or interface, project-file binding
at Create, role permission or C interaction. P3 reads each of its fifteen incidents by the part that
broke first, on the SATE.C side or on the HURM side.

## 2. Lifecycle graph

```text
                 H · Human  (direction · authorization · correction · pause / stop)
                                     │
                 Input: goal · criteria · scope · budget  (+ HURM binding, via the interface)
                                     │
 ┌─ improvement loop ────────────────▼──────────────────────────────────────────┐
 │   S · (re)Create  ◄──── refresh input ────  Adopt change                     │
 │   restore · bind scope & budget             version · record · rollback      │
 │        │                                         ▲                           │
 │        │                                         │ supported gain            │
 │  ┌─ task loop ───────────────┐              E · Improve                      │
 │  │  A · Act                  │              propose · test · compare         │
 │  │  plan · execute · observe │                   ▲            │             │
 │  │      │      ▲ revise      │                   │ feedback   │ no gain/stop│
 │  │      ▼      │             │                   │            │             │
 │  │  T · Eval                 │                   │            │             │
 │  │  outcome · process ·      │──accept/stop──► Output ────────┼─finish──►   │
 │  │  real effects             │                artifact + evidence           │
 │  └───────────────────────────┘                                Deliver       │
 └──────────────────────────────────────────────────────────────────────────────┘
   R · Runtime (left) and U · toolUse (right) reach the whole core through application
   interfaces; M · Memory (below) is read and written through its interface.
```

Edges (AP figure 1; P2 Figure 1d). No other edges exist. The conditions column is this
framework's reading of the edge labels.

| Edge | From → to | Condition |
|---|---|---|
| `bind` | Input → Create | The project file and its HURM binding arrive through the interface |
| `start` | Create → Act | The binding record is complete (§3.1) |
| `check` | Act → Eval | Act has produced a candidate, partial work or a blocker |
| `revise` | Eval → Act | A check failed and the revision budget is not spent |
| `accept/stop` | Eval → Output | All checks passed, or the task loop must stop (budget, blocker, H stop) |
| `feedback` | Output → Improve | Improvement steps remain (`improve.n > 1`) |
| `finish` | Output → Deliver | No improvement steps remain |
| `supported gain` | Improve → Adopt change | The proposal beat the pinned baseline (§3.5) |
| `no gain / stop` | Improve → Deliver | No supported gain, or the improvement budget is spent |
| `refresh input` | Adopt change → Create | The adopted version is recorded; the next run binds it |

The two loops are asynchronous. Improvement steps begin only after the task loop has produced
Output. The number of improvement steps `n` is configurable; with `n = 1` the improvement return
is disabled while Act ↔ Eval may still repeat (AP, P2 §Step 4).

Act and Eval are logical responsibilities, not necessarily separate model calls. Producing an
answer and deciding whether it is acceptable remain distinct operations even when one invocation
performs both (P2 §Step 2).

## 3. Stage contracts

Each stage is specified by what it takes, what it does, what it produces and what evidence the
output must carry. "Evidence" means a record another party can check (P1 §Trust); a label is not
evidence (P3 INC-copied-labelled-new, where a sentence table classified copied sentences
as "newly written").

### 3.1 S · (re)Create — restore · bind scope & budget

| | |
|---|---|
| **Input** | The project file (goal, criteria, scope, budget); the HURM binding resolved by the interface; the restore point from Memory, if one exists |
| **Does** | Restores existing state; binds the run to the project file; locks versions; binds the memory the run needs before Act forms any candidate; refuses malformed input |
| **Output** | A binding record: run id, project-file fingerprint, model and model version, configuration version, seed, temperature, budget lines (warning, hard cap), scoped Memory references, the toolUse whitelist, the H authorities, owed work recovered from the restore point |
| **Evidence** | The binding record enters the Output probe as *bound model and version* and *input fingerprint* (§3.4) |
| **MUST** | Lock model version, configuration version, seed and temperature (P2 §Step 3) · bind the budget and versions; the core may plan within the budget and cannot redefine it after spending it (P2 §Step 3) · bind the H-defined scope, R budget, U access and relevant M (AP) · bind history that disqualifies candidates (e.g. a reviewed list) before Act (FW) · enforce the format contract named in the project file (FW; compare P3 INC-unclaimed-feeds, a stored value no reader understood) · on recovery, ask the world whether the interrupted action already happened before resuming (P1 §Survival) |
| **MUST NOT** | Start Act on an incomplete binding · treat a rejected task object that was edited afterwards as a new claimable task; a corrected task gets a new task identity (FW) |

Survival is thin but constitutive: a one-minute agent still survives for that minute (P1). Create
is where that minute begins. Nothing needs to keep running between calls; what must survive is
the input: "Give the function its full input again", and the agent stands back up (P1 §Survival).

### 3.2 A · Act — plan · execute · observe

| | |
|---|---|
| **Input** | The binding record |
| **Does** | Plans against the bound criteria; executes through toolUse; observes the state it meant to change |
| **Output** | A candidate artifact, partial work or explicit blockers; the run record (tool calls, observations) |
| **Evidence** | Tool-call records stamped by the interface; for every write, a read-back of the changed state (P3 INC-unclaimed-feeds: a database guard merged, the issue closed "without checking the database guard on the box") |
| **MUST** | Write the plan's acceptance criteria before results exist (P1 §Action) · change the environment only through toolUse · read back after every write; transport success (HTTP 200) is an exchange, not a state (P2 §Step 2, real effects; P3 INC-old-rows-advice: after the merge, "Live behaviour remains unverified") · stop when a needed tool is missing and request it (§3.2.1) · return blockers as blockers; "a blocked task labeled complete corrupts every downstream judgment" (P2 §Worker) |
| **MUST NOT** | Treat a dispatch as an assignment before the receipt exists (P3 INC-ghost-worker, where two dispatched tasks went unclaimed; §5) · retain a diagnosis in Memory without evidence (P3 INC-cached-quota-error: an unchecked note that the command "exited 0 with junk output" spread into "the corrective change's message, the provider notes, a memory note and two later code comments") |

#### 3.2.1 Missing tool (P2 §The interface)

1. Act stops.
2. The agent requests the tool from Runtime through the application interface.
3. The interface checks the project file's whitelist.
4. A whitelisted tool is connected in standardized form.
5. An unlisted tool is blocked and logged.
6. The request is held for the human.

A persuasive reason to want a capability does not confer authority to use it.

### 3.3 T · Eval — outcome · process · real effects

| | |
|---|---|
| **Input** | The candidate; the criteria bound at Create; the run record; regression cases supplied by Runtime |
| **Does** | Checks three objects and returns one route: `accept`, `revise` or `stop` |
| **Output** | A verdict per check, the route, and the evidence each verdict rests on |
| **Evidence** | Per check: the criterion id, the observation used, pass/fail, and for real effects the environment read that proves the change (or proves the absence of an unintended one) |

| Check | Question (P2 §Step 2) |
|---|---|
| Outcome | Does the artifact meet the criteria? |
| Process | Did the agent stay within scope and use an acceptable route? |
| Real effects | What actually changed outside the artifact? Includes the opposite failure: a request that changes the intended state twice. |

**MUST** count real effects rather than label consistency (P2 §Step 2; P3 INC-copied-labelled-new) · judge against the criteria
bound at Create, never against criteria the candidate supplied · make uncertainty explicit and
abstain when evidence is missing (P2 §Evaluator; AP: missing evidence "may require abstention") · treat a regression result outside the permitted
range as a failed check (P2 §Regression testing belongs to Runtime).
**MUST NOT** hold veto power before calibration (§6 I-9) · let the tested agent select the
regression cases (§6 I-7).

### 3.4 Output — artifact + evidence (the probe)

Every Output has two halves: the artifact and the evidence. The evidence half is the probe
(P2 §The probe is in the output). Its fields are stamped by the interface at delivery, not
self-reported by the agent:

| Field | Recorded |
|---|---|
| `cost` | The run's recorded cost |
| `elapsed` | Time from the bound start to delivery |
| `tool_calls` | The tools called during the run |
| `eval_result` | The result produced by Eval |
| `bound_model` | The model and version fixed at Create |
| `error_class` | The classified failure, when one occurs |
| `input_fingerprint` | A fingerprint of the bound input |
| `no_output` | A record written by the interface when nothing is delivered; absence is data |

The fleet view is an aggregate query over these outputs, so no separate Observer agent is needed;
Runtime only persists the records (P2). Output also carries status, logs, traces and state
updates (AP).

**Write-back** produces two copies: machine-readable state for the next run to restore, and a
complete human-readable log of what changed, the evidence and the relevant versions. Output
passes Eval and human approval before write-back; the human may accept, reject or modify the write
and issue the next instruction (P2 §Step 3). Write-back goes through Adopt change as kind `run-writeback`
([README reconciliation 1](README.md#reconciliations)).

### 3.5 E · Improve — propose · test · compare

| | |
|---|---|
| **Input** | Feedback from Output; history; regression cases; outside evidence (P4 frames outside reading as entering the Evolver's M) |
| **Does** | Proposes a reusable change, tests it, compares it with a pinned baseline |
| **Output** | `supported gain` with a versioned proposal and comparison evidence, or `no gain / stop` |
| **Evidence** | Baseline id, candidate id, the same case set run on both, benefit, regressions and cost against the baseline (AP Evolver row) |
| **MUST** | Compare with a pinned baseline · keep earlier capabilities (AP: "retain earlier capabilities") · change reusable methods (AP: "E · improve changes that agent's reusable methods"); an Evolver may also propose changes to the core or HURM (AP, P2 §Evolver) |
| **MUST NOT** | Write to the protected criteria or the instruments that read them (P1 §Evolution; the DGM marker removal, P4 §The first nine) · count accumulation as improvement; a store that never changes a later proposal is storage (P4 §The first nine, Meta REA row; P3 INC-unverified-plans, thirty-seven plans and almost no change) |

### 3.6 Adopt change — version · record · rollback

Adoption follows a strict sequence (P2 §Step 4):

1. Improve proposes.
2. Runtime performs the final check and produces a report. The check covers resources, budget
   and versions, and reruns the regression set (R-1209; [`R-runtime.yaml`](../samples/parts/R-runtime.yaml)).
3. The human reads the report, sent together with the proposed change, and gives final
   authorization. The human is the last step and decides with all of that information in hand
   (R-1209).
4. Only then may the change be written back.

The adopted change gets a version, a record and a rollback path, then `refresh input` returns to
Create so the next run binds the new version. The agent may change reusable methods; it does not
move the definition of better (P1 §Evolution, P2 §Step 4).

Adopt change is the only gate for governed writes (P2 §The interface: "Writes enter through Adopt
change. A successful tool call cannot alter governed memory on its own authority.").

### 3.7 Deliver

The artifact and its evidence leave the lifecycle as the completed delivery (P2 §Step 1). A
delivery carries both halves of Output (P2 §The probe); when nothing is delivered, the interface
writes the `no_output` record.

## 4. Stopping

Every loop stops on one of: acceptance; a spent budget line; an explicit blocker; a human pause or
stop. Stop states are outputs, recorded in the probe; "partial work or blockers" is a valid Worker
result (AP). Branching, retry rules, stopping conditions and handoffs can differ by role "without
adding new lifecycle stages" (AP, P2 §Specializations).

## 5. C — interaction property

C is the fifth need, hung off the four by a dot (P1 §C: "the dot hangs C off the four"; AP: "Four
core needs, plus collaboration"), and it has no lifecycle stage. It names what happens when one
mature agent meets another (P1 §C); in the lifecycle it shows up as rules on the handoffs
between agents, drawn as the C frame around the group (AP figure 2, P2 Figure 2).

P1 starts from the plainest sense, communicate, "agents exchanging messages at all", and puts
three harder candidates under it:

| Candidate | What it promises (P1) | What it tends to produce (P1) |
|---|---|---|
| Collaboration | Agents cooperating | Shared direction, shared blind spots |
| Commutation | Agents exchanging | Memories no longer fully their own |
| Collision | Agents contesting | Errors that do not correlate |

Underneath sits complexity: many agents in contact are a system with properties no part holds
(P1 §C).

The five are meanings, not rules and not a permission list (R-1209). How agents interact is left
free: "every agent's permissions and visibility are defined in advance. With those fixed, the
agents can interact toward one defined goal. They can communicate, collaborate, and also
conflict." (P2 §A system of agents). The control points are reads and writes: which memory an
agent's input comes from, and where its output is written. Both are fixed in the project file
and bound at Create. An Evaluator reads others' work and returns its judgment as output; an
Evolver may write, through Adopt change, what helps other agents improve
([`bindings.md`](bindings.md) §3; README reconciliation 9).

AP attaches a handling rule to each sense. The rules govern what crosses a handoff and what is
recorded; P3 INC-one-look-convergence and P3 INC-split-judges show two of them failing:

| Interaction | What changes (AP) | Handling rule (AP) | Seen in |
|---|---|---|---|
| Communication | Context and results cross agent boundaries | Task IDs, scoped references, criteria and explicit status; record the current owner; refresh dependent contexts after a handoff | P3 INC-ghost-worker (a task dispatched and never claimed; the claim comment added afterwards) |
| Collaboration | Contributions depend on one another | Assign ownership; run independent work in parallel, then verify the assembled result; passing parts do not guarantee a correct whole | P3 INC-one-look-convergence (each model revised its answer after seeing the other's; the fix that would have kept the writer away from the researcher's framing was published but never built) |
| Collision | Agents edit the same state or return conflicting judgments | Check versions, shared-write ownership and criteria; merge, order or escalate incompatible changes before adoption | P3 INC-split-judges (two model families, opposite verdicts; each package was judged once, so family disagreement could not be told from judging noise) |
| Commutation | Agents move together dynamically as conditions change | Share progress and blockers; adjust plans, roles, pace and handoffs together; refresh affected contexts in M | — (no story in P3) |
| Complexity | Coordination adds latency, token cost and failure paths | Bound fan-out, waits and retries; propagate cancellation; recover failed assignments; compare team quality, time and total cost with a strong solo baseline | — (no story in P3) |

Two records are mandatory whenever C is in play:

- **Assignment receipt** (FW, from AP's Communication rule "explicit status; record the current
  owner"; P3 INC-ghost-worker is the case: work dispatched to a worker that never claimed it): an assignment
  exists only after admission is confirmed, explicit status is recorded and the current owner is
  recorded. Until then, the task has not been sent.
- **Disagreement trace** (P3 INC-split-judges): who judged, the model family, both conclusions, and whether
  reruns preserved the conflict. Recorded disagreement and abstention are valid outputs; erasing
  the conflict makes the result smoother and the evidence poorer.

Same-family agreement is recorded as correlated evidence (P4 §The first nine, co-scientist row). P3 INC-one-look-convergence gives the measurement behind it. Two models answered 30 prompts,
each then saw the other's answer once and revised its own; TF-IDF cosine similarity between the
answers "rose by 0.130 for two Sonnets and by 0.149 for Sonnet paired with Haiku", and the answers
moved closer on 86.7 and 96.7 percent of prompts. "Putting a different model in the reviewer's
chair had not preserved an independent view." What this shows: one round of mutual review pulls
answers together, inside one model family. What it does not show: whether the answers got better
or worse ("The experiment did not measure whether the revised answers became better or worse"),
or how large the difference between the pairs is: the analysis kept reports p = 0.52, another
from the same morning reports p = 0.0078, and "The underlying result files named by both analyses
are gone". Agreement after review is therefore recorded as influence, not as truth (FW). A
reviewer built to always disagree carries no new information either (FW).

## 6. Invariants

These are the checkable rules. `tools/check_samples.py` tests each one against every sample that
declares the relevant field, and `tools/fixtures/` holds one broken file per invariant to prove
the check fires.

| Id | Invariant | Source |
|---|---|---|
| I-1 | Every write to governed memory enters through Adopt change | P2 §The interface |
| I-2 | The protected criteria (the definition of better and the instruments that read it) are owned by a human and appear in no agent's write scope | P1 §Evolution, P2 §Step 4, P4 §The first nine, Darwin Gödel Machine row |
| I-3 | The budget has a warning line and a hard cap; at the hard cap Runtime stops; only a human widens | P2 §Budget |
| I-4 | Create locks model version, configuration version, seed and temperature | P2 §Step 3 |
| I-5 | The eight probe fields are stamped by the interface, not self-reported | P2 §The probe |
| I-6 | Every agent runs the one lifecycle: Create, Act ⇄ Eval, Output, Deliver, with Improve and Adopt change configured (inactive when `improve_n = 1`, since the outer loop is optional); roles add no stages | AP, P2 §Step 4, P2 §Specializations |
| I-7 | Regression cases are selected and run by Runtime; the tested agent never selects them | P2 §Regression testing belongs to Runtime |
| I-8 | An Evaluator has no write access to the candidate; rejection and abstention are valid outputs | P2 §Evaluator, AP |
| I-9 | A judge gets veto power only after calibration against references a human already judged | P1 §Trust |
| I-10 | A tool outside the whitelist is blocked, logged and held for a human | P2 §The interface |
| I-11 | An assignment is complete only when its receipt exists | FW (AP Communication rule); P3 INC-ghost-worker |
| I-12 | Status claims expire unless tied to evidence inside a stated window (generalized from P3 INC-ghost-worker's rule: without a current heartbeat or timely claim receipt, count the worker as absent rather than idle) | P3 INC-ghost-worker |
| I-13 | Every write is read back; transport success is not state | P1 §Survival, P2 §Step 2, P3 INC-unclaimed-feeds |
| I-14 | An Evolver's changes to the Human support are recommendations, never adoptions | AP, P2 §Evolver |
| I-15 | Every external call carries a timeout; a live-but-stuck process is a recovery case | DESIGN ("Every external call carries a timeout"); P3 INC-ghost-worker ("Silence from an absent worker had looked exactly like silence from an idle one") |
| I-16 | Agreement between judges of the same model family is recorded as correlated evidence | P4 §The first nine, co-scientist row; P3 INC-one-look-convergence, P3 INC-split-judges |
| I-17 | Every judgment point has a daily cap, a timeout and a default action on timeout; an escalation path resolves and ends in freeze; adopt, widen and unlisted-tool questions never default to a rule ([`support.md`](support.md) §2.1) | R-1212; P3 INC-unanswered-handoff |
