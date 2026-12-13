# Quotation audit, 2026-12-12

A full inventory of the quotations in `framework/` and `samples/` at commit `321a338`, the day
Part 3 was replaced by its published text, and what was done with each one that could not be
found in the source its tag names. From this audit on, `tools/check_quotes.py` runs the same check
in CI, so this file is a record of one cleanup, not a list to keep up to date.

## Method

`tools/check_quotes.py --list --ma … --ta …`, run on a checkout of `321a338`, lists every
quotation ("…", “…”, '…') in the Markdown and YAML files of `framework/` and `samples/`, attaches
the source tag that cites it (the rules are in the script's docstring) and searches for the words
in that source: under the cited heading or story for the essays, at the cited lines for the
architecture repositories (MA, TA, pinned commits). Each quotation that failed was then searched
in the earlier draft of Part 3, `essays/part3-mistakes.md` at commit `01eea9a` (nine stories,
replaced by the published text in `321a338`).

The figures behind the old C numbers were searched for separately: the author's local archives
(no experiment record, no result files, no file naming the experiment the draft cites) and the
published post the draft relied on, [*Two AIs Walk Into a Peer Review*](https://uncountablemira.substack.com/p/two-ais-walk-into-a-peer-review),
whose correction of 2026-12-12 says: "The essay's original headline figures — 85%, 67% rising to
94%, and 31% — remain unsupported by any record I still hold."

## Totals at `321a338`

| | Count |
|---|---:|
| Quotations in `framework/` and `samples/` | 110 |
| Not citations (field names, placeholders, scare quotes; no source tag) | 8 |
| Sourced quotations | 102 |
| Found in the cited source | 74 |
| Not found | 28 |

The 28: 26 quotations of the nine-story draft of Part 3 (24 found only there; 2, "newly written",
also in the published text but under another story), one figure label quoted under a ruling tag
(R-1210), and one quotation whose prose names "the repository" rather than a tag (found in
TA README.md:3; the tag was added). The architecture-repository quotations (9) were all found at
their cited lines.

## The 28, and what was done

Route (a): the record the words come from is put in the repository and the tag points to it.
Route (b): the passage is rewritten to agree with the published text. Neither route was available
for one passage, listed under "Pending" below.

Route (a) was not taken for the draft quotations. The draft is still in this repository's history
at `01eea9a`, but the author replaced it with the published Part 3, and the published text
contradicts several of the draft's claims: the published Part 3 says the writer-isolation repair
"had not been implemented", that the two-family comparison was "judged only once", and that the
convergence experiment "did not measure whether the revised answers became better or worse". The
draft's C figures (85%; 67% → 94%; 31% wrong) have no surviving record (see Method). So the
framework now quotes the published text, and the old figures are not used anywhere.

| # | Place at `321a338` | Quotation | Tag | Draft has it | Route | Now |
|---:|---|---|---|---|---|---|
| 1 | `framework/README.md:30` | Context · configs · weights · state · versions | R-1210 | — | (a) | The label is the Memory line of `docs/figures/fig1-one-worker.svg`; quotation marks removed, the figure linked |
| 2 | `framework/core.md:18` | measured influence | P3 story 6 (old) | yes | (b) | C row: after one round of mutual review two models' answers moved closer whether or not the reviewer was a different model (P3 §One look, and two models converged) |
| 3 | `framework/core.md:87` | newly written | P3 story 7 (old) | yes, and in the published story "Copied sentences labelled new" | (b) | Same words, cited to P3 §Copied sentences labelled new |
| 4 | `framework/core.md:111` | required reading the trigger back on the box | P3 story 2 (old) | yes | (b) | P3 §Ready feeds nobody picked up: the issue closed "without checking the database guard on the box" |
| 5 | `framework/core.md:112` | Merged code does not establish that production is protected | P3 story 2 (old) | yes | (b) | P3 §Old rows kept the banned advice: "Live behaviour remains unverified" |
| 6 | `framework/core.md:113` | the claim must remain unverified | P3 story 8 (old) | yes | (b) | P3 §A quota error cached as a verdict: an unchecked note ("exited 0 with junk output") spread into a memory note and code comments |
| 7 | `framework/core.md:143` | abstain when evidence cannot support a winner | P3 story 6 (old) | yes | (b) | Removed; the rule stands on P2 §Evaluator and AP ("may require abstention") |
| 8 | `framework/core.md:270` | Agreement measured influence; repeated disagreement measured stability. Neither established truth. | P3 story 6 (old) | yes | (b) | §5 rewritten from P3 §One look, and two models converged: similarity +0.130 / +0.149; answers moved closer on 86.7 / 96.7 percent of prompts; what it shows and does not show (answer quality not measured; p = 0.52 vs 0.0078 in two analyses; result files gone). The 67% → 94% and 31% figures are dropped |
| 9 | `framework/core.md:295` | waiting, stuck, starving, or absent | P3 story 1 | yes | (b) | P3 #1: "Silence from an absent worker had looked exactly like silence from an idle one" |
| 10 | `framework/support.md:85` | waiting, stuck, starving, or absent | P3 story 1 | yes | (b) | As 9 |
| 11 | `samples/projects/mira/README.md:100` | this helps without eliminating the effect | P3 story 6 (old), by its table row | yes | (b) | Status cell: the production-wins rule changed; the disagreement record prescribed; the writer-isolation repair published as done, never built |
| 12 | `samples/projects/mira/README.md:167` | There is no repair agent today | P3 | yes | (b) | "This is a design; no such agent exists today"; "no probe reads its log" |
| 13 | `samples/projects/mira/reading.yaml:42` | that rule is written but unenforced | P3 story 1 | yes | (b) | 'no probe reads its log, and the two-hour rule remains unenforced' |
| 14 | `samples/projects/mira/reading.yaml:49` | nobody has done | P3 story 2 (old) | yes | (b) | P3 §Ready feeds nobody picked up: 'Deployment was never verified', 'No readback result was posted'; the refused-state list gains `needs_attention` (published text) |
| 15 | `samples/projects/mira/reading.yaml:55` | The next deployment ran clean | P3 story 3 (old) | yes | (b) | P3 §A deploy deleted the service's secret: keep list and /health fixed; the general rule is prose, 'no automated comparison exists' |
| 16 | `samples/projects/mira/reading.yaml:74` | This is a direction, not a completed repair | P3 story 5 (old) | yes | (b) | P3 §57 plans in an hour, none verified: 'The loop itself remains unrepaired' |
| 17 | `samples/projects/mira/reading.yaml:80` | newly written | P3 story 7 (old) | yes, and in the published text | (b) | Cited to P3 §Copied sentences labelled new; status `changed` → `prescribed` (the scripts 'were not committed and no longer exist') |
| 18 | `samples/projects/mira/reading.yaml:86` | the record shows no installed repair | P3 story 8 (old) | yes | (b) | P3 §An article I never wrote: a warning-only check exists; status `prescribed` → `unverified` |
| 19 | `samples/projects/mira/reading.yaml:164` | reserved for adjudication, uncertain judgments, adoption or rollback, and decisions to pause or stop | P3 story 9 (old) | yes | (b) | Cited to P2 §HURM binding by role and AP, which name the same judgment points |
| 20 | `samples/projects/mira/reading.yaml:199` | supplies no date, approval count, named approver, or intermediate mechanism | P3 story 9 (old) | yes | pending | Quotation marks removed; marked "Source pending (author to confirm or drop)" |
| 21 | `samples/projects/mira/reading.yaml:225` | cross-family routing exposes the difference | P3 story 6 (old) | yes | (b) | P3 §Two judges, opposite verdicts: 'A recorded rule now says that when model families disagree, production wins' |
| 22 | `samples/projects/mira/reading.yaml:297` | has no heartbeat, and nothing alerts when it goes silent | P3 story 1 | yes | (b) | 'is absent from the watch registry, no probe reads its log'; the rollback quoted from P3 §A deploy deleted the service's secret |
| 23 | `samples/projects/mira/reading.yaml:335` | remain unchanged as audit evidence | P3 story 4 (old) | yes | (b) | P3 §Old rows kept the banned advice: 'being retained deliberately as the audit record' |
| 24 | `samples/projects/mira/reading.yaml:342` | The record retains who judged, the model family, both conclusions, and whether reruns preserved the conflict | P3 story 6 (old) | yes | (b) | Framework rule; P3 §Two judges, opposite verdicts: 'Each package had been judged only once'; status `changed` → `prescribed` (also `interactions.disagreement_trace_status`) |
| 25 | `samples/projects/mira/reading.yaml:354` | There is no repair agent today | P3 §A repair agent | yes | (b) | 'This is a design; no such agent exists today' |
| 26 | `samples/projects/mira/reading.yaml:420` | Today the strongest layer remains a claim | P3 story 2 (old) | yes | (b) | 'No readback result was posted' |
| 27 | `samples/projects/mira/reading.yaml:523` | Agreement measured influence | P3 story 6 (old) | yes | (b) | P3 §One look, and two models converged: similarity +0.130 / +0.149; 'Putting a different model in the reviewer's chair had not preserved an independent view'; quality not measured. The 94% figure is dropped |
| 28 | `samples/projects/tetra/README.md:202` | built and operated by one person, mostly through coding agents | "the repository" (no tag) | — | — | Tag added: (TA README.md:3), where the words are |

Numbers that travelled with the draft quotations without quotation marks were corrected in the
same passages: "85% of the time" (`framework/core.md:252`, `samples/projects/mira/reading.yaml:478`),
"opposite conclusions, preserved on rerun" (`framework/core.md:253`; the published text says each package
was judged once), and the writer-isolation repair recorded as done
(`samples/projects/mira/reading.yaml:479`; the published text says it was never built).

## Pending: for the author to rule

| Place | Passage | Why it cannot be settled here |
|---|---|---|
| `samples/projects/mira/reading.yaml`, `hurm.human.history[0]` | A human was placed at every approval step and approvals became bulk approvals | The nine-story draft told this as story 9; the published Part 3 does not tell it, and the draft itself said the record "supplies no date, approval count, named approver, or intermediate mechanism". Nothing in this repository confirms or refutes it. Keep (with a source) or drop. |

## After the merge with the stable incident IDs

This audit was made on `321a338`. Before it reached `main`, Part 3 gained stable incident IDs and
Parts 1 and 2 were revised. Three things changed when the two were put together; the tables in
this file still show the audit as it was made.

- Part 3 citations in `framework/` and `samples/` now use the incident ID (`P3 INC-ghost-worker`)
  where the tables here show a heading or a number.
- "The rubber-stamp approver" is the title of a story in the pre-publication draft, not words the
  published Part 3 contains. The files that named it in quotation marks now name it without them.
- One Part 2 quotation in `framework/README.md` followed the revised sentence: "Output passes Eval
  and the authority bound at Create before write-back" (P2 §Step 3).

Totals after the merge: 115 quotations, 8 not citations, 107 sourced, 107 found.

## All 110 quotations at `321a338`

"Not a citation" means no source tag is attached; those are field names, placeholders or terms.

| # | Place | Quotation | Tag | Verdict |
|---:|---|---|---|---|
| 1 | `framework/README.md:20` | Reconciliations | — | not a citation |
| 2 | `framework/README.md:30` | Context · configs · weights · state · versions | R-1210 | not found |
| 3 | `framework/README.md:38` | Step 3: Separate the support, then formalize it | P2 | found |
| 4 | `framework/README.md:39` | 1. Survival | P1 | found |
| 5 | `framework/README.md:57` | HURM | P2 | found |
| 6 | `framework/README.md:64` | Writes enter through Adopt change | P2 §The interface | found |
| 7 | `framework/README.md:65` | Output passes Eval and human approval before write-back | P2 §Step 3 | found |
| 8 | `framework/README.md:72` | Agents exchanging | P1 | found |
| 9 | `framework/README.md:72` | Memories no longer fully their own | P1 | found |
| 10 | `framework/README.md:73` | agents exchanging, each altered by what it receives | P1 | found |
| 11 | `framework/README.md:74` | Agents move together dynamically as conditions change | AP | found |
| 12 | `framework/README.md:78` | What changes when agents work together | AP | found |
| 13 | `framework/README.md:83` | On every run, Runtime retrieves a fixed test set. Eval determines w... | P2 | found |
| 14 | `framework/README.md:86` | it belongs to a single SATE agent, but it is the one need the fo... | P1 | found |
| 15 | `framework/README.md:87` | Four core needs, plus collaboration | AP | found |
| 16 | `framework/README.md:90` | from the weights it wakes up with to the context in front of it now | P1 | found |
| 17 | `framework/README.md:100` | A successful tool call cannot alter governed memory on its own auth... | P2 | found |
| 18 | `framework/bindings.md:3` | These are four useful task specializations, not an exhaustive list ... | AP | found |
| 19 | `framework/bindings.md:5` | The single agent specializes into exactly four roles. | P2 | found |
| 20 | `framework/bindings.md:13` | At S · (re)Create, every role binds its model/configuration version... | AP | found |
| 21 | `framework/bindings.md:60` | Evidence has to carry the judgment because write access cannot. | P2 | found |
| 22 | `framework/bindings.md:61` | Write permission does not confer the power to widen the human bound... | P2 | found |
| 23 | `framework/bindings.md:89` | can communicate, collaborate, and also conflict | P2 §A system of agents | found |
| 24 | `framework/bindings.md:120` | An external auditor attaches through the same route, receiving only... | P2 §Interface, recursion, and defence | found |
| 25 | `framework/bindings.md:124` | Define the outside, hand the inside its framework, and an agentic s... | DESIGN | found |
| 26 | `framework/core.md:14` | so the function can stand up again as itself | P1 §The substrate | found |
| 27 | `framework/core.md:16` | Trust is the goal; evaluation provides the evidence. | AP | found |
| 28 | `framework/core.md:18` | Errors that do not correlate | P1 §C | found |
| 29 | `framework/core.md:18` | measured influence | P3 story 6 (old numbering) | not found |
| 30 | `framework/core.md:20` | Without operation there is no work; without work there is nothing t... | AP | found |
| 31 | `framework/core.md:22` | A production agent needs all of it, in order. That ordering is the ... | P1 §The claim, and a way to use it | found |
| 32 | `framework/core.md:23` | Runtime checks may run before an action without reversing this depe... | AP | found |
| 33 | `framework/core.md:86` | Evidence | P1 §Trust | found |
| 34 | `framework/core.md:87` | newly written | P3 story 7 (old numbering) | not found |
| 35 | `framework/core.md:102` | Give the function its full input again | P1 §Survival | found |
| 36 | `framework/core.md:111` | required reading the trigger back on the box | P3 story 2 (old numbering) | not found |
| 37 | `framework/core.md:112` | Merged code does not establish that production is protected | P3 story 2 (old numbering) | not found |
| 38 | `framework/core.md:112` | a blocked task labeled complete corrupts every downstream judgment | P2 §Worker | found |
| 39 | `framework/core.md:113` | the claim must remain unverified | P3 story 8 (old numbering) | not found |
| 40 | `framework/core.md:143` | abstain when evidence cannot support a winner | P3 story 6 (old numbering) | not found |
| 41 | `framework/core.md:143` | may require abstention | AP | found |
| 42 | `framework/core.md:183` | retain earlier capabilities | AP | found |
| 43 | `framework/core.md:183` | E · improve changes that agent's reusable methods | AP | found |
| 44 | `framework/core.md:202` | Writes enter through Adopt change. A successful tool call cannot al... | P2 §The interface | found |
| 45 | `framework/core.md:214` | partial work or blockers | AP | found |
| 46 | `framework/core.md:215` | without adding new lifecycle stages | AP | found |
| 47 | `framework/core.md:220` | the dot hangs C off the four | P1 §C | found |
| 48 | `framework/core.md:220` | Four core needs, plus collaboration | AP | found |
| 49 | `framework/core.md:225` | agents exchanging messages at all | P1 | found |
| 50 | `framework/core.md:238` | every agent's permissions and visibility are defined in advance. Wi... | P2 §A system of agents | found |
| 51 | `framework/core.md:259` | explicit status; record the current owner | AP | found |
| 52 | `framework/core.md:270` | Agreement measured influence; repeated disagreement measured stabil... | P3 story 6 (old numbering) | not found |
| 53 | `framework/core.md:295` | Every external call carries a timeout | DESIGN | found |
| 54 | `framework/core.md:295` | waiting, stuck, starving, or absent | P3 story 1 (old numbering) | not found |
| 55 | `framework/project-file.md:3` | A supplied input: the goal, acceptance criteria, scope, and budget | P2 §Step 1 | found |
| 56 | `framework/project-file.md:4` | binds the run to that project file | P2 §Step 1 | found |
| 57 | `framework/project-file.md:152` | The rubric the selection runs on | P1 | found |
| 58 | `framework/project-file.md:268` | text | — | not a citation |
| 59 | `framework/project-file.md:269` | in_extract | — | not a citation |
| 60 | `framework/support.md:4` | H supervises · R sustains execution · U provides callable capabilit... | AP | found |
| 61 | `framework/support.md:15` | Survival is the need for an operating basis; R supplies execution, ... | AP | found |
| 62 | `framework/support.md:62` | with evidence and one small question | P1 §Action | found |
| 63 | `framework/support.md:77` | U excludes it from the candidate's write scope | P4 §AlphaEvolve and DGM | found |
| 64 | `framework/support.md:85` | Every external call carries a timeout | DESIGN | found |
| 65 | `framework/support.md:85` | waiting, stuck, starving, or absent | P3 story 1 (old numbering) | not found |
| 66 | `framework/support.md:100` | Read / write throughout | AP | found |
| 67 | `framework/support.md:102` | What the agent owes is written down where a fresh session can find it | P1 §Survival | found |
| 68 | `samples/parts/A-act.yaml:38` | done | — | not a citation |
| 69 | `samples/parts/E-improve.yaml:52` | the rubric the selection runs on | P1 §Evolution | found |
| 70 | `samples/parts/E-improve.yaml:52` | the grading standard | P1 §Evolution | found |
| 71 | `samples/projects/mira/README.md:70` | MA shows nothing | — | not a citation |
| 72 | `samples/projects/mira/README.md:100` | this helps without eliminating the effect | P3 story 6 (old numbering), by its table row | not found |
| 73 | `samples/projects/mira/README.md:167` | There is no repair agent today | P3 | not found |
| 74 | `samples/projects/mira/README.md:191` | A system that builds systems | P2 | found |
| 75 | `samples/projects/mira/reading.yaml:42` | that rule is written but unenforced | P3 story 1 (old numbering) | not found |
| 76 | `samples/projects/mira/reading.yaml:49` | nobody has done | P3 story 2 (old numbering) | not found |
| 77 | `samples/projects/mira/reading.yaml:55` | The next deployment ran clean | P3 story 3 (old numbering) | not found |
| 78 | `samples/projects/mira/reading.yaml:74` | This is a direction, not a completed repair | P3 story 5 (old numbering) | not found |
| 79 | `samples/projects/mira/reading.yaml:80` | newly written | P3 story 7 (old numbering) | not found |
| 80 | `samples/projects/mira/reading.yaml:86` | the record shows no installed repair | P3 story 8 (old numbering) | not found |
| 81 | `samples/projects/mira/reading.yaml:105` | Implemented, calibrated on simulated data | MA README.md | found |
| 82 | `samples/projects/mira/reading.yaml:111` | Implemented, in daily use | MA README.md | found |
| 83 | `samples/projects/mira/reading.yaml:117` | Implemented for one workload; second workload pending | MA README.md | found |
| 84 | `samples/projects/mira/reading.yaml:164` | reserved for adjudication, uncertain judgments, adoption or rollbac... | P3 story 9 (old numbering) | not found |
| 85 | `samples/projects/mira/reading.yaml:199` | supplies no date, approval count, named approver, or intermediate m... | P3 story 9 (old numbering) | not found |
| 86 | `samples/projects/mira/reading.yaml:200` | no longer guarantees an approval independent of the agent side | MA docs/deployment.md | found |
| 87 | `samples/projects/mira/reading.yaml:225` | cross-family routing exposes the difference | P3 story 6 (old numbering) | not found |
| 88 | `samples/projects/mira/reading.yaml:271` | System 1 is a system while it runs and a tool when System 2 calls it | P2 §A system that builds systems | found |
| 89 | `samples/projects/mira/reading.yaml:271` | requires per-workload builder targets and host policy entries | MA docs/deployment.md | found |
| 90 | `samples/projects/mira/reading.yaml:294` | Every external call has a timeout, and liveness is observable | MA README.md | found |
| 91 | `samples/projects/mira/reading.yaml:297` | has no heartbeat, and nothing alerts when it goes silent | P3 story 1 (old numbering) | not found |
| 92 | `samples/projects/mira/reading.yaml:342` | The record retains who judged, the model family, both conclusions, ... | P3 story 6 (old numbering) | not found |
| 93 | `samples/projects/mira/reading.yaml:354` | There is no repair agent today | P3 §A repair agent | not found |
| 94 | `samples/projects/mira/reading.yaml:366` | Issues and comments are the queue and the audit trail | MA dispatch/README.md | found |
| 95 | `samples/projects/mira/reading.yaml:420` | Today the strongest layer remains a claim | P3 story 2 (old numbering) | not found |
| 96 | `samples/projects/mira/reading.yaml:523` | Agreement measured influence | P3 story 6 (old numbering) | not found |
| 97 | `samples/projects/mira/reading.yaml:9` | MA shows nothing | — | not a citation |
| 98 | `samples/projects/mira/reading.yaml:335` | remain unchanged as audit evidence | P3 story 4 (old numbering) | not found |
| 99 | `samples/projects/tetra/README.md:74` | nothing on record | — | not a citation |
| 100 | `samples/projects/tetra/README.md:94` | The simplest agent shape: Input, Create, Act, Output, and Deliver | P2 | found |
| 101 | `samples/projects/tetra/README.md:94` | A model receives a request, calls tools if available, and returns a... | P2 §Step 1 | found |
| 102 | `samples/projects/tetra/README.md:199` | A system that builds systems | P2 | found |
| 103 | `samples/projects/tetra/README.md:200` | System 1 is a system while it runs and a tool when System 2 calls it. | P2 | found |
| 104 | `samples/projects/tetra/README.md:202` | built and operated by one person, mostly through coding agents | P2 | tag misread (prose says "the repository"); found in TA README.md:3 |
| 105 | `samples/projects/tetra/reading.yaml:32` | research output only, nothing leaves the box | TA deploy/env.example | found |
| 106 | `samples/projects/tetra/reading.yaml:45` | a checkpoint for tracing back, not proof | TA forward/anchor.py | found |
| 107 | `samples/projects/tetra/reading.yaml:124` | built and operated by one person, mostly through coding agents | TA README.md | found |
| 108 | `samples/projects/tetra/reading.yaml:396` | analysis failed | TA llm/debate.py | found |
| 109 | `samples/projects/tetra/reading.yaml:402` | Three models given the same data tend to converge on the same story | TA docs/llm-layer.md | found |
| 110 | `samples/projects/tetra/reading.yaml:16` | Nothing in TA | — | not a citation |
