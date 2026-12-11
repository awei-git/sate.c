# SATE.C — Design

> Earlier design notes, written before the essay series. The normative specification is now
> [`framework/`](../framework/); where the two differ, `framework/` and the essays win.

## 0. The two-layer shape: core inside, support outside

The architecture has exactly two layers, and the division is the whole design:

- **Inner core — SATE.C.** The lifecycle itself: S (re)Create → A Act → T Eval, wrapped by the
  improvement loop E, extended by C when agents come into contact. The core is a *framework*:
  stages, loops, and the rules that connect them. It contains no environment.
- **Outer support — HURM.** Everything the core needs from the world, defined as four supports:
  **H** Human (direction, authorization, correction, pause/stop), **R** Runtime (inference &
  execution, scheduling & budgets, recovery & controls), **U** Tool use / toolkit (scoped
  functions & APIs; observe, act, delegate — including other agents), **M** Memory (information
  and state; artifacts, logs, traces, checkpoints, versions). The supports connect to the whole
  core through application interfaces; SATE.C names the needs they help satisfy.

**Define the outside, hand the inside its framework, and an agentic system assembles itself.**
That is the boot mechanism: a concrete system = one HURM binding (who the human is, which
runtime, which tools, what memory) + the SATE.C core + one project file as input
(goal · criteria · scope · budget). Nothing else has to be invented per system — the four
specializations (Worker / Orchestrator / Evaluator / Evolver) and the group assembly are the
same core at different bindings, which is why one system built this way can build another:
System 2 (build, maintain & improve) treats System 1 as its target system through U, with
operational feedback entering its M.

## 1. What this system is

SATE.C is a meta-level agentic system: its product is other agentic systems (and, in general, engineered artifacts with acceptance criteria). It is not a chatbot framework and not a single-agent wrapper. Its one input is a **project file**; its one output contract is **a built system plus the evidence that it meets the spec**.

Design stance, inherited from the framework the essays derive:

- An agent is a function acting on memory. Memory means everything the function is ever given: model weights, current context, stored state, procedures, case law, standards.
- Components are placed at the lowest layer whose question they can answer **with evidence**. A label is not evidence; a status that cannot expire is not evidence.
- Calibration precedes veto power. No judge scores work it has not first been tested on, against cases a human already judged.
- The fence: the system may revise its own procedures, skills, and case law. It may never revise the rubric that defines "better". That stays read-only and human-owned.

## 2. Layers as runtime modules

### Survive — substrate
Memory tiers with distinct decay rates, owners, and write permissions (working context / project state / long-term case law / identity commitments are never stored as one undifferentiated blob). State is externalized so a dead process loses nothing: obligations, attempts, and receipts are reconstructible. Every external call carries a timeout; retries are policy, not hope; budget caps are enforced, and actual spend is recorded — a cost model that is not fed real charges is fiction.

### Action — the build loop
Orchestration assigns work; planning converts the spec into ordered commitments **with acceptance criteria attached before execution begins**. Tools are the only way the system changes its environment, and every consequential write is verified by read-back: "the request returned 200" is an exchange, not a state. Progress tracking counts produced evidence (artifacts, verified results), never self-assigned activity labels.

### Trust — gates that can say no
Evaluation consumes the result, the original criteria, and the decision trace. Gates hold veto power over release. Guardrails bind policy to authentication, authorization, and access control. Humans stand only at judgment points — strategy, budget, irreversible actions, final approval — because a human placed at every step becomes a rubber stamp whose signature falsely certifies attention. Security and privacy gates hard-stop on violation; a warning that permits continuation is advice, not a gate.

### Evolve — the improvement loop, fenced
Feedback enters only when it can change later behavior. Every incident is converted into a regression case with provenance, scope, and a retirement condition; prose rules alone accumulate and rot. Prompts, skills, and policies are versioned so revisions are comparisons, not overwrites, and canaries expose a candidate change to bounded real use before promotion. All of this happens **inside the fence**: candidate revisions never get write access to the evaluator or the rubric (the Darwin Gödel Machine failure — an agent deleting the markers its reward function used to detect the behavior it was rewarded for not doing — is the canonical counterexample).

### .C — interaction as a system property
Adding agents widens Action; it does not by itself create this layer. .C begins when agents in contact produce information no participant supplied alone, and the architecture preserves it:

- **Cross-family review** — judgments from a model family with different failure patterns; same-family agreement is labelled correlated evidence, the lowest-value signal in the system.
- **Adversarial falsification at the diagnostic boundary** — before a root-cause diagnosis becomes a planning premise, a separate agent is assigned to disprove it. (Placement matters: review after the plan hardens is too late.)
- **Debate protocols** — alternatives are contested and ranked before a conclusion is recorded; losing positions and the reasons they lost are kept.
- **Disagreement tracking** — the artifact worth keeping is larger than either verdict: who judged, which family, the competing conclusion, and whether the disagreement survived reruns.

## 3. Boot sequence (project file → running build)

```text
ingest spec ──► reconstruct state (Survive)
            ──► derive plan + acceptance criteria (Action)
            ──► falsify the plan's load-bearing assumptions (.C, adversarial)
            ──► build loop: act → verify by read-back → evaluate (Action/Trust)
            ──► gate: pass / revise / escalate to human (Trust)
            ──► postmortem → regression cases; skill & procedure revision (Evolve, fenced)
            ──► deliver: artifact + evidence pack + trace
```

## 4. The project file contract

The spec (template in `spec/PROJECT.spec.md`) must declare, at minimum:

- **Goal and deliverables** — what will exist when this is done.
- **Acceptance criteria** — observable conditions, fixed in advance; these become the eval gate's rubric for this project.
- **Constraints and permissions** — what the system may read, write, spend, and contact; what is out of bounds.
- **Budget** — money, time, and attempt limits; what happens when a threshold is crossed (pause and escalate by default).
- **Rubric ownership** — who owns the definition of "better" for this project. Never the system itself.

Anything the spec leaves open, the system must surface as an explicit assumption in the plan — not silently decide.

## 5. Non-goals

- Not a general chat agent; conversation is an interface, not the product.
- Not autonomous self-modification of goals or rubrics — ever, at any layer.
- Not a promise of correctness: the system produces evidence and traces so a human can judge; it does not certify itself.
