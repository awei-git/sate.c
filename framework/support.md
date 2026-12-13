# HURM support and the application interface (v1)

The core contains no environment. Four supports supply it, and each reaches the core through an
application interface. "H supervises · R sustains execution · U provides callable capabilities ·
M informs and retains. Their application interfaces connect to the whole core; SATE[C] names the
needs they help satisfy." (AP). Source tags: [`README.md`](README.md#source-key).

| Support | Duties (P2 table) | Serves mainly | Sample |
|---|---|---|---|
| **H · Human** | Direction, authorization, correction, pause, and stop | the whole hierarchy | [`H-human.yaml`](../samples/parts/H-human.yaml) |
| **U · toolUse** | Scoped functions and APIs for observing, acting, and delegating, including other agents | Action, C | [`U-tooluse.yaml`](../samples/parts/U-tooluse.yaml) |
| **R · Runtime** | Inference and execution, scheduling and budgets, recovery and controls | Survival | [`R-runtime.yaml`](../samples/parts/R-runtime.yaml) |
| **M · Memory** | Requests, configuration, skills, evidence, observations, state, artifacts, logs, traces, checkpoints, and versions (figure line, R-1210: Context · configs · weights · state · versions) | every need | [`M-memory.yaml`](../samples/parts/M-memory.yaml) |

"Survival is the need for an operating basis; R supplies execution, while M and U support several
needs." (AP)

## 1. The application interface

Every HURM support passes through an application interface before entering the core
(P2 §The interface). Sample: [`interface.yaml`](../samples/parts/interface.yaml).

The interface has five jobs:

1. **Standardize** what crosses the boundary. Toolkits may expose equivalent actions under
   different names; the interface presents one form.
2. **Reach consensus with provenance.** Several humans may issue instructions, several stores may
   disagree about current state, runtime providers may enforce resources differently. The
   interface produces one binding the core can use, and keeps the provenance visible. Consensus
   does not prove that every source is correct.
3. **Enforce the whitelist.** Inputs and reads enter only if the project file lists them.
   Unlisted tools are blocked, logged and held for H (core §3.2.1).
4. **Route writes.** Writes enter only through Adopt change. A successful tool call cannot alter
   governed memory on its own authority.
5. **Stamp the probe.** At delivery the interface stamps the eight evidence fields of Output
   (core §3.4); when nothing is delivered it writes the `no_output` record.

The interface is also the injection defence (P2 §Interface, recursion, and defence):

- Accept only entries whitelisted by the project file.
- Admit writes only through Adopt change.
- Preserve logs and versions for rollback.
- Never treat a readable surface as automatically trustworthy or writable.

Ordinary prose never acquires control authority. Ownership travels as a hidden ownership marker,
never as a visible prefix that ordinary text can match by accident (FW).

**One HURM base, many systems.** The project file selects which connections a system receives
(P2). The binding it writes is fixed at Create: human authorities, admitted runtime resources,
whitelisted tools, current memory sources, read and write permissions. The interface's own rules,
how it reaches consensus for each support when sources compete, go into the same binding
(R-1209; `hurm.interface` in [`project-file.md`](project-file.md) §5.5).

## 2. H · Human

| Interface item | Rule |
|---|---|
| Authorities | Named humans and what each holds: direction, authorization, correction, pause / stop, rubric ownership, adopt / roll back |
| Placement | H sits at judgment points, not at every step: adjudication, uncertain judgments, adopt or roll back, pause or stop (the rubber-stamp approver story in the pre-publication Part 3 draft, not in the published text) |
| Routine authority | Permission packages, the H-defined scope bound at Create, recorded receipts, normal authorized operations (the rubber-stamp approver story in the pre-publication Part 3 draft, not in the published text; R-1211) |
| Protected criteria | H holds the definition of better and the authority to adopt or roll back (P1 §Evolution, P2 §Step 4) |
| Escalation | Arrives "with evidence and one small question" (P1 §Action); budget warnings and hard caps return the widen decision to H (P2 §Budget) |
| Boundaries no agent crosses alone | Money, speaking for a human in public, editing the standards it is judged by (P1 §Trust) |

A human placed where review is impossible is worse than no human, because the record now
says someone looked (P1 §Trust; the rubber-stamp approver story in the pre-publication Part 3 draft, not in the published text).

## 3. U · toolUse

| Interface item | Rule |
|---|---|
| Whitelist | Every tool the system may call is named in the project file (P2 §The interface), with its mode: `observe`, `act` or `delegate` (the three verbs of U in AP) |
| Call contract | The call form is part of the operation and part of its enforced contract (FW): endpoint, method, parameter form, expected effect, read-back |
| Read-back | Every write is followed by a read of the state it meant to change. Transport success is an exchange, not a state |
| Delegation | Another agent, or a whole agentic system, is a scoped tool: it exposes an interface, input contract, budget and returned evidence (P2 §Interface, recursion, and defence) |
| Dispatch admission | A dispatch interface admits work only on its admission marker (a label); the marker is admission, not presentation (FW) |
| Protected criteria | Never inside any candidate's write scope (P4 §AlphaEvolve and DGM: "U excludes it from the candidate's write scope") |

## 4. R · Runtime

| Interface item | Rule |
|---|---|
| Inference & execution | Admitted model endpoints and execution workspaces; versions fixed at Create |
| Scheduling & budgets | Warning line and hard cap per budget dimension; at the hard cap Runtime stops; the human decides whether to widen (P2 §Budget) |
| Recovery & controls | Timeout on every external call; recovery for the live-but-stuck case, not only for death; errors do not advance progress timestamps (DESIGN: "Every external call carries a timeout"; P3 INC-ghost-worker: "Silence from an absent worker had looked exactly like silence from an idle one"; the progress-timestamp rule is FW) |
| Regression | Runtime retrieves a fixed test set on every run, Eval judges the results, the report enters the human-readable log (P2 §Regression testing belongs to Runtime). Runtime runs the set under the versions bound at Create, and the report travels with any proposed change to the human; the set is a gate on every run, under Runtime like budgets and tools (R-1209) |
| Regression for variable outputs | Where valid outputs naturally differ, as in content generation, the set is representative input categories plus a verifiable checklist, never textual similarity: format and section structure, word-count range, no memory outside the permitted scope, safety constraints, budget limits, time limits. Eval checks each item; the human judges what the checklist cannot (P2 §Regression testing belongs to Runtime). Example categories: a brief with an explicit goal, a rewrite under constraints, a generation that must cite outside memory (R-1209; [`T-eval.yaml`](../samples/parts/T-eval.yaml)) |
| Final check | Before Adopt change, Runtime performs the final check and produces the report H reads (P2 §Step 4) |
| Probe persistence | Runtime persists the interface-stamped probe records; the fleet view queries them (P2 §The probe) |
| Hibernation | Runtime may suspend execution around long external jobs while Memory keeps the restore state (P4 §Meta REA); Survival requires an operating basis, not continuous model activity |

## 5. M · Memory

An agent is a function acting on memory (P1). Memory makes that memory operational: Memory
informs and retains (P2 §Step 3).

| Interface item | Rule |
|---|---|
| Two verbs | **Informs** a run through Input and the binding at Create; **retains** claims after the run (P3) |
| Direction | The interface is bidirectional: the core reads from it and writes to it (R-1210; AP figure 1: "Read / write throughout"). Reads enter through the whitelist; writes enter through Adopt change |
| Four forms | Human-readable log (a complete account the human can inspect) · machine-readable state (structured state another run can restore) · definitions (the versioned prompts, rubrics, skills, and configuration the agent works under) · task workspace (temporary material used during current work) (P2 §Memory has four forms) |
| Restore point | Owed work and the last confirmed state, so a later Create can return to work still owed (P1 §Survival: "What the agent owes is written down where a fresh session can find it") |
| Expiring claims | A status such as `active` is a claim tied to evidence and expires when the evidence ages out (generalized from P3 INC-ghost-worker: without a current heartbeat or timely claim receipt, count the worker as absent rather than idle) |
| Diagnoses | Retained only with evidence (P3 INC-unwritten-article) |
| Tiers | Working context, long-term facts, accumulated experience and procedural skill are stored separately because they decay at different rates (P1 §Survival) |
| Reference answers | Human-judged cases for calibration live in M as a read-only `definitions` source (FW: P2 names four forms and does not place them); they never enter a candidate's context during backtests (P1 §Trust; P4 §OpenAI Performance Factory: isolate backtests from answer-bearing M) |
| Weights | Listed under Memory as a read-only `definitions` source; nothing in the lifecycle writes them (README reconciliation 6) |

Two of the fifteen incidents in P3 broke first in Memory (P3 INC-old-rows-advice, P3 INC-unclaimed-feeds). Either verb can fail quietly.
