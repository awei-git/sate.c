# Table text versions

On the published pages of Parts 1–3, every table is an image. A reader who cannot see the image,
a search engine and a machine reader get only the alt attribute, which today is just the header
row ("Table: Part | The claim"). This file lists every table image, where its text lives in this
repository, and the alt text each image should carry.

Inventory taken 2026-12-12 from the published pages: **15 table images** (Part 1: 3, Part 2: 10,
Part 3: 2). Each image was read cell by cell against the essay markdown here; all 15 match word
for word. No table needed to be added to the repository: every one was already a markdown table,
or for the repair agent a fenced `yaml` block. Each now has a fixed anchor (`<a id="table-pN-k">`)
just above it, and `tools/check_samples.py` fails if a `#table-…` link points at an anchor that
does not exist.

Since the inventory, the Part 3 text here has been revised ahead of the published page: table P3-1
has two more columns (`ID`, `Also involves`), and each criterion in P3-2 carries a `# scripted` or
`# agent` note. The published images still show the earlier versions.

The other images on the pages (the SATE.C stack, Maslow's pyramid, Figures 1a–1e, 2, 3–10) are
diagrams, not tables, and are outside this list.

## Practice followed

- A data table should be text, not an image ([WCAG 2.2 SC 1.4.5 Images of Text](https://www.w3.org/WAI/WCAG22/Understanding/images-of-text.html)).
  The publishing platform renders no tables, so the images stay and the text version is linked
  under each one.
- Every image needs a text alternative that serves the same purpose ([SC 1.1.1](https://www.w3.org/WAI/WCAG22/Understanding/non-text-content.html)).
  For a complex image the W3C tutorial gives a two-part answer: a short alt that says what the
  image is and what it shows, plus a long description next to it or one link away
  ([WAI Images Tutorial: Complex Images](https://www.w3.org/WAI/tutorials/images/complex/)).
  The alt texts below carry the rows, the columns and their values; for the four largest
  tables (P2-8, P2-9, P3-1, P3-2) they carry the structure and the key values, and the linked
  text version carries every cell.

## Map: published image → text version

Base URL for the links: `https://github.com/awei-git/sate.c/blob/main/` (the anchors resolve once
this change is on `main`).

| ID | Part | Table (header row) | Section on the page | Text version |
|---|---|---|---|---|
| P1-1 | 1 | Part \| The claim | after "Every part of SATE.C is a claim about that memory" | [essays/part1-needs-hierarchy.md#table-p1-1](../essays/part1-needs-hierarchy.md#table-p1-1) |
| P1-2 | 1 | Allowed \| Locked | after "SATE.C's Evolution is the same machine with the fitness function locked" | [essays/part1-needs-hierarchy.md#table-p1-2](../essays/part1-needs-hierarchy.md#table-p1-2) |
| P1-3 | 1 | Candidate \| What it promises \| What it tends to produce | after "Under it sit three harder candidates" | [essays/part1-needs-hierarchy.md#table-p1-3](../essays/part1-needs-hierarchy.md#table-p1-3) |
| P2-1 | 2 | Support \| Duties | opening, after the HURM paragraph | [essays/part2-build.md#table-p2-1](../essays/part2-build.md#table-p2-1) |
| P2-2 | 2 | Stage \| What happens to the task | Step 1: One task, start to finish | [essays/part2-build.md#table-p2-2](../essays/part2-build.md#table-p2-2) |
| P2-3 | 2 | Check \| Question | Step 2: + Eval | [essays/part2-build.md#table-p2-3](../essays/part2-build.md#table-p2-3) |
| P2-4 | 2 | Boundary \| System response \| Authority | Budget as guidance and boundary | [essays/part2-build.md#table-p2-4](../essays/part2-build.md#table-p2-4) |
| P2-5 | 2 | Form \| Purpose | Memory has four forms | [essays/part2-build.md#table-p2-5](../essays/part2-build.md#table-p2-5) |
| P2-6 | 2 | Result \| Route | Step 4: + Evolution | [essays/part2-build.md#table-p2-6](../essays/part2-build.md#table-p2-6) |
| P2-7 | 2 | Field \| What is recorded | The interface | [essays/part2-build.md#table-p2-7](../essays/part2-build.md#table-p2-7) |
| P2-8 | 2 | Role \| Input \| Act \| Eval \| Improve \| Output | The four roles through SATE.C | [essays/part2-build.md#table-p2-8](../essays/part2-build.md#table-p2-8) |
| P2-9 | 2 | Support \| Worker \| Orchestrator \| Evaluator \| Evolver | HURM binding by role | [essays/part2-build.md#table-p2-9](../essays/part2-build.md#table-p2-9) |
| P2-10 | 2 | (blank) \| System 1 \| System 2 | after "These are illustrative designs, not reported investment results." | [essays/part2-build.md#table-p2-10](../essays/part2-build.md#table-p2-10) |
| P3-1 | 3 | # \| Label \| Symptom \| Fixes | The fifteen mistakes at a glance | [essays/part3-mistakes.md#table-p3-1](../essays/part3-mistakes.md#table-p3-1) |
| P3-2 | 3 | Project file: repair agent (YAML) | A repair agent | [essays/part3-mistakes.md#table-p3-2](../essays/part3-mistakes.md#table-p3-2) |

On each published page, under each image: a line `Text version` linking to base URL + the path
in the last column, and the alt attribute replaced by the text below.

## Alt text for each image

**P1-1.** Table of the five parts of SATE.C, each as a claim about the agent's memory. Survival: the input survives intact, so the function can stand up again as itself. Action: the function runs on the memory end to end, and writes results back. Trust: the memory's writes carry provenance, so a third party can audit them. Evolution: some regions of the memory may be rewritten by the agent; one region may not. C: the memory survives contact with a memory not its own.

**P1-2.** Two-column table of what Evolution may change (Allowed) against what stays fixed (Locked), three rows. Variation (new approaches, new drafts, new strategies) is allowed; the definition of better is locked. Selection (keep what passes, retire what fails) is allowed; the rubric the selection runs on is locked. Rewriting lifetime memory (case law, skills, procedures) is allowed; the genome and the grading standard are locked.

**P1-3.** Table of three candidates for the C layer, with what each promises and what it tends to produce. Collaboration: agents cooperating; tends to produce shared direction, shared blind spots. Commutation: agents exchanging; tends to produce memories no longer fully their own. Collision: agents contesting; tends to produce errors that do not correlate.

**P2-1.** Table of the four HURM supports and their duties. Human: direction, authorization, correction, pause, and stop. toolUse: scoped functions and APIs for observing, acting, and delegating, including other agents. Runtime: inference and execution, scheduling and budgets, recovery and controls. Memory, in the broad sense: context, short- and long-term memory, configurations, weights, state, and everything else the system retains: requests, skills, evidence, artifacts, logs, traces, checkpoints, and versions.

**P2-2.** Table of the five stages a task passes through, with what happens at each. Arrival: a supplied input, the goal, acceptance criteria, scope, and budget. Create: the agent restores existing state and binds the run to that project file. Act: the agent plans the repair, executes it, and observes the result. Output: the agent produces the artifact and its evidence. Deliver: the artifact and evidence leave the lifecycle as the completed delivery.

**P2-3.** Table of the three objects Eval checks, each with its question. Outcome: does the artifact meet the criteria? Process: did the agent stay within scope and use an acceptable route? Real effects: what actually changed outside the artifact?

**P2-4.** Table of three budget boundaries, the system's response and who holds authority. Below the warning line: continue within the plan; the core operates normally. Warning line crossed: narrow the plan, return partial work, or request capacity; the human decides whether to widen. Hard cap crossed: stop execution; the runtime stops and the human decides whether to widen.

**P2-5.** Table of the four forms of memory and their purpose. Human-readable log: a complete account the human can inspect. Machine-readable state: structured state another run can restore. Definitions: the versioned prompts, rubrics, skills, and configuration the agent works under. Task workspace: temporary material used during current work.

**P2-6.** Table of the two results of Improve and where each routes. Supported gain: adopt the change, that is version, record, preserve rollback, refresh input, and return to Create. No gain or stop: deliver.

**P2-7.** Table of the eight fields the probe records for each run. Cost: the run's recorded cost. Elapsed time: from the bound start to delivery. Tool calls: the tools called during the run. Eval result: the result produced by Eval. Bound model and version: fixed at Create. Error class: the classified failure, when one occurs. Input fingerprint: a fingerprint of the bound input. No-output or timeout: a record written by the interface when nothing is delivered; absence is data.

**P2-8.** Table of the four roles (rows: Worker, Orchestrator, Evaluator, Evolver) across five lifecycle columns: Input, Act, Eval, Improve, Output. Worker takes a task, requirements and relevant memory; researches, writes, codes and uses tools; is judged on requirements, process and actual effects; improves its skills and working methods; outputs the task artifact. Orchestrator takes goal, constraints and team state; plans, assigns, collects and combines; outputs combined result and decisions. Evaluator takes candidate, criteria and references; inspects, tests and forms a verdict; outputs a verdict or abstention with evidence. Evolver takes target, history and improvement goal; diagnoses and proposes a change; outputs a versioned proposal and comparison evidence. Every cell is in the text version linked below.

**P2-9.** Table of what each HURM support provides to each role: rows Human, toolUse, Runtime, Memory; columns Worker, Orchestrator, Evaluator, Evolver; 16 cells. For example, Human gives the Worker task intent, acceptance criteria, corrections and result review, and gives the Evolver improvement priorities, protected criteria and authority to adopt or roll back; toolUse gives the Orchestrator dispatch, wait, cancel, message, inspect tasks and combine artifacts; Runtime gives the Evaluator model access, isolated checks, fixed candidate and rubric versions and bounded retries; Memory gives the Evolver failures, feedback, outside evidence, versioned methods, baselines and regression cases. Every cell is in the text version linked below.

**P2-10.** Two-column comparison of System 1 and System 2, rows Purpose, Example work, Output, toolUse, Memory. System 1: research, signals and trading; forecasts excess returns over the next five trading sessions for a defined liquid-equity universe; outputs daily scores with timestamps, horizons, and model and data versions; uses training, backtesting and serving through a large ML platform; remembers datasets, features and model versions. System 2: builds, maintains and improves System 1; produces an initial release, repairs failures, and evaluates changes to the system or its HURM support; outputs a working system or an evidenced change proposal; uses System 1's build, deployment and inspection interfaces; remembers operational feedback from System 1.

**P3-1.** Table of the fifteen mistakes, one row each, columns: number, SATE.C label, symptom, and fixes (what was fixed so far, then what is proposed). Labels: 1 Survival; 2–3 Action; 4–5 Trust; 6 Evolution; 7–9 C; 10–11 Human; 12 Runtime; 13 toolUse; 14–15 Memory. Fixed: three rows (2, 12, 14). Partly fixed: seven rows (1, 4, 5, 8, 10, 11, 15). Not fixed: four rows (3, 6, 7, 9). On a branch, not merged: one row (13). Every symptom and fix is in the text version linked below.

**P3-2.** Project file for a proposed repair agent, in YAML; a design, no such agent exists. Input: goal, to find mistakes like these before my human does and put each one in front of someone who can fix it; criteria, seven checks a patrol must pass (worker heartbeats, claims that point to real artifacts, acknowledged handoffs, approvals that work where the work runs, merged fixes checked live, plans shown by a later run, release verdicts from a calibrated judge) and three things to escalate; scope, six things it reads and four it never does (change code, configuration, permissions or labels; stop or restart a worker; close a ticket; edit memory); budget, one patrol per hour, a daily spending cap set by my human, stop and open a ticket when the cap is reached. Binding: Human approves every repair and closes its tickets; Runtime is a scheduler separate from the poller it patrols; toolUse is read-only plus its own tickets; Memory reads incident records and its rules change only through Adopt change. Every line is in the text version linked below.

## Status of the published pages

Not yet updated. Adding the `Text version` links and the new alt attributes is an edit to the
published posts and is left to the author's publishing pipeline; until then this file is the
list to work from, one row at a time.
