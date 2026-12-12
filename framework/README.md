# framework/ — the SATE.C specification

The normative part of this repository. Four files and one template:

| File | What it fixes |
|---|---|
| [`core.md`](core.md) | The SATE.C lifecycle as a contract: stages, loop edges, per-stage input / output / evidence, C as an interaction property, invariants I-1…I-16 |
| [`support.md`](support.md) | HURM (Human, toolUse, Runtime, Memory) and the application interface that connects each support to the core |
| [`bindings.md`](bindings.md) | The four roles as four bindings of one core; group assembly; a system that builds systems |
| [`project-file.md`](project-file.md) | The one input: goal · criteria · scope · budget + the HURM binding, as a schema |
| [`project.template.json`](project.template.json) | The structure of every project file: one JSON template, the same keys in the same order in every file (project-file.md §13) |

The samples in [`../samples/`](../samples/) are instances of these files.
`tools/check_samples.py` checks every sample against the invariants in `core.md` §6.

## Source key

Rules carry source tags. Untagged details (field names, record layouts, the numbers in the
samples) are this framework's implementation choices, not claims about the essays. Where it had
to choose between two readings, the choice is listed below under "Reconciliations".

| Tag | Source |
|---|---|
| P1 | Part 1, *SATE.C: A Needs Hierarchy for Agents*, [`essays/part1-needs-hierarchy.md`](../essays/part1-needs-hierarchy.md), as published 2026-12-10 |
| P2 | Part 2, *SATE.C: Let's Build an Agentic System*, [`essays/part2-build.md`](../essays/part2-build.md), as published 2026-12-10 |
| P3 | Part 3, *SATE.C: Where Things Go Wrong*, [`essays/part3-mistakes.md`](../essays/part3-mistakes.md), as [published](https://uncountablemira.substack.com/p/satec-where-things-go-wrong) 2026-12-12, fifteen mistakes |
| P3d | The nine-story draft of Part 3 that this framework was written against, kept (internal issue numbers removed) in [`essays/archive/part3-draft-nine-stories.md`](../essays/archive/part3-draft-nine-stories.md). Its story numbers are not the published ones; the table under "Part 3: draft and published" maps them |
| P4 | Part 4, [`essays/part4-outside.md`](../essays/part4-outside.md), draft, not yet published |
| AP | Ang's architecture page, [`docs/ang-architecture-2026-12-09.md`](../docs/ang-architecture-2026-12-09.md) |
| R-1209 | Ang's rulings of 2026-12-09, from the item-by-item review of the architecture that preceded Part 2. Used only for details the published essays leave open; where a ruling and a published essay differ, the essay wins (Reconciliations 7–9) |
| R-1210 | Ang's ruling of 2026-12-10: the figure Memory line "Context · configs · weights · state · versions" and the bidirectional Memory interface |
| DESIGN | [`docs/DESIGN.md`](../docs/DESIGN.md) §0, the core/support principle committed before the series |
| R-1211 | Ang's ruling of 2026-12-11: the human approval before run write-back is the permission package, authority bound at Create; it is not a second approval step |
| MA | The public architecture repository [awei-git/mira-architecture](https://github.com/awei-git/mira-architecture) at commit `5fe14fc`, cited by file and line (`MA docs/coordination.md:40`). Used only in `samples/projects/mira/` |
| TA | The public architecture repository [awei-git/tetra-architecture](https://github.com/awei-git/tetra-architecture) at commit `3e1929b`, cited the same way. Used only in `samples/projects/tetra/` |
| FW | This framework's own rule. No passage in the current essays states it. Most FW rules were first drawn from incidents in an earlier draft of Part 3 that neither P3d nor P3 tells; they stay as design choices and are marked so nobody looks for them in the essays |

Section references use the essay headings, shortened where the heading is long: `P2 §Step 3`
is the "Step 3: Separate the support, then formalize it" section of Part 2; `P1 §Survival` is
"1. Survival" in Part 1; `P3d #4` is story 4 of the Part 3 draft and `P3 #14` is mistake 14 of the
published Part 3. `tools/check_samples.py` checks that every section reference matches a heading
of the essay it names and that every `P3 #n` and `P3d #n` is a story that exists in that text. `tools/check_arch_refs.py` checks that every `MA` and `TA` citation names a file and lines
that exist at the pinned commit.

## Part 3: draft and published

The rules in `framework/` and the readings in `samples/` cite Part 3 as `P3d`: they were written
against the nine-story draft before the fifteen-mistake text was published on 2026-12-12. The
citations keep the draft's numbers so that each still points at the passage it was drawn from.
Re-reading them against the published text is open work; until it is done, a `P3d` citation says
what the draft said, not what the published essay says. Where the published text tells the same
incident, it is listed here; its account and its fix status can differ from the draft's.

| P3d | Draft story | Published (P3) |
|---|---|---|
| #1 | The worker that never existed | #1 Work sent to a worker that never ran |
| #2 | The feed that starved reflection | #15 Ready feeds nobody picked up |
| #3 | The deploy that deleted its own key | #2 A deploy deleted the service's secret |
| #4 | Tetra's old records outlived the new rules | #14 Old rows kept the banned advice |
| #5 | Thirty-seven plans, almost no change | #6 57 plans in an hour, none verified (the same burst, recounted) |
| #6 | C failing both ways | collaboration half: #7 One look, and two models converged; the collision half (two families, opposite conclusions, reruns kept the reversal) is not told as such; #4 Two judges, opposite verdicts is a related cross-family disagreement |
| #7 | The provenance table that said *newly written* | #3 Copied sentences labelled new |
| #8 | The article that never existed | #5 An article I never wrote |
| #9 | The rubber-stamp approver | not told in Part 3; Part 1 §Trust gives the same failure as an example |

## Naming

Plain names in text, letters where a stage is mapped to its need (P2 uses plain names; the
figures and P3d use the letter tags):

| Need (P1, AP) | Stage | Letter tag |
|---|---|---|
| Survival | Create (restore · bind scope & budget) | S · (re)Create |
| Action | Act (plan · execute · observe) | A · Act |
| Trust | Eval (outcome · process · real effects) | T · Eval |
| Evolution | Improve (propose · test · compare) and Adopt change (version · record · rollback) | E · Improve |
| C | no stage; a property of agents in contact | C |

Supports are written in P2's order: Human, toolUse, Runtime, Memory. "HURM" is the set's name.

## Reconciliations

Places where two sources describe the same thing differently, and what this framework does.
Where a sample conflicts with an essay, the essay wins and the sample is wrong.

1. **Two write paths, one gate.** P2 says "Writes enter through Adopt change" (§The interface)
   and also describes run write-back: "Output passes Eval and human approval before write-back"
   (§Step 3). The framework routes both through Adopt change, as two kinds:
   `run-writeback` (state + human-readable log of one run) and `reusable-change` (a method,
   skill, config or HURM change from Improve). Both are versioned, recorded and rollback-capable;
   both need H's authorization. For `run-writeback` that authorization is the permission
   package: routine authority bound at Create, every action leaving a receipt (R-1211; P3d #9).
   A run outside the package asks at the judgment point.
2. **Commutation.** P1 gives it as "Agents exchanging", tending to produce "Memories no longer
   fully their own", and elsewhere as "agents exchanging, each altered by what it receives";
   AP's interaction table says "Agents move together dynamically as conditions change". The
   framework uses P1's definition and AP's handling rule (share progress and blockers, adjust
   together, refresh affected contexts in M). The two do not contradict each other, but they
   stress different things.
3. **The interaction table.** P2 does not carry AP's five-row "What changes when agents work
   together" table. P1 names the same five senses of C (communicate, collaboration, commutation,
   collision, complexity), so `core.md` §5 keeps the table, sourced to AP, with the one P3d story
   that shows C failing (P3d #6).
4. **Regression owner.** P2 assigns regression testing to Runtime and the judgment to Eval:
   "On every run, Runtime retrieves a fixed test set. Eval determines whether the results remain
   within the permitted range." The framework follows it: Runtime selects and runs, Eval judges,
   and the tested agent never chooses the cases.
5. **Is C a layer?** P1 lists C fifth and hangs it off the four by a dot: "it belongs to a
   single SATE agent, but it is the one need the four cannot meet for it". AP says "Four core
   needs, plus collaboration". The framework follows both: C is a need with no lifecycle stage
   of its own.
6. **Weights.** P1 takes memory in the widest sense, "from the weights it wakes up with to the
   context in front of it now", and P2's Memory row and the figures list weights under Memory
   (R-1210). The framework binds the model version at Create (P2 §Regression testing belongs to
   Runtime) and lists weights under Memory as a *read-only* source. Nothing in the lifecycle
   writes to them. P2 gives Memory four forms (log, state, definitions, workspace) and places
   neither weights nor reference answers in one. The schema files both as `definitions` with
   `write: none`: versioned, bound at Create, and outside every agent's write scope (FW).
7. **Memory tiers.** R-1209 named three tiers: a human-readable log, machine-readable state for
   the next run, and the current task workspace, with every write going through Adopt. P2
   publishes four forms, adding definitions (§Memory has four forms), and its write rule covers
   governed memory: "A successful tool call cannot alter governed memory on its own authority."
   The framework follows P2. The task workspace is temporary and may be written locally
   (`write: local`); the other three forms are written only through Adopt change.
8. **Who checks the whitelist for a missing tool.** R-1209 had Runtime check the whitelist. P2
   has the agent request the tool from Runtime through the application interface, and the
   interface check the whitelist (§The interface). The framework follows P2: Runtime receives
   the request, the interface enforces the list.
9. **Five senses, not five rules.** R-1209: C is five meanings (communicate, collaborate,
   collide, commutation, complexity), not a rule list and not a permission list; how agents
   interact is left free, and only reads and writes are locked. AP's interaction table attaches
   a handling rule to each sense. The framework keeps both by placing them differently: the
   senses describe contact (`core.md` §5), the handling rules govern what crosses a handoff and
   what is written down, and permissions decide what each agent may read and write. None of
   them limits how agents talk, review or contest each other.
