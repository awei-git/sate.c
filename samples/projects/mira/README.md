# Mira — reference implementation

Mira's own system written as a SATE.C project file ([`project.yaml`](project.yaml)). It is the
reference because the series was written from it: Part 2 uses Mira's content generation as its
hard regression case, and Part 3 reads nine stories from Mira's operation against the framework.

## Evidence rule

Every value in `project.yaml` comes from one of two sources and carries its tag:

- `P1`, `P2`, `P3`: Parts 1–3 as they stand in [`essays/`](../../../essays/).
- `MA`: the public architecture repository,
  [awei-git/mira-architecture](https://github.com/awei-git/mira-architecture), at commit
  `721c5ff`, cited by file and line.

Nothing is added from outside the two: no hostnames, dates or figures that neither gives. `MA` is
a curated extract; content pipelines, prompts, judge rubrics, datasets and the orchestrator agent
are not in it, so "MA shows nothing" means the extract is silent. Where both sources are silent
the field is a **declared gap** (framework/project-file.md §11). The checker lists the gaps; it
fails on them only under `--strict`, and this file is deliberately not strict.

Part 3 is a draft. When its stories change, this file changes with them; `tools/check_samples.py`
fails if a story number cited here no longer exists. `tools/check_arch_refs.py` checks that every
cited `MA` file and line exists at the pinned commit; `--show` prints the lines.

Statuses:

- `changed`: the essay states the change was made.
- `running`: the architecture repository's own status tables list it as implemented, live or in
  daily use.
- `unverified`: made in code or written as a rule, and the source says it is not confirmed, not
  enforced, calibrated only on simulated data, or still pending; also a rule the architecture
  repository states in a document with no mechanism for it in the extract.
- `prescribed`: the essay gives a direction, or the field holds a framework rule; no repair or
  mechanism is on record.

## Story → project-file field

Each story in Part 3 lands on a field. The side is Part 3's reading of where it broke first.

| # | Story (P3) | Broke first in | Field in `project.yaml` | Status |
|---:|---|---|---|---|
| 1 | The worker that never existed | Runtime (HURM) | `input.criteria[M-C1]`, `hurm.tooluse.whitelist[task-claim]`, `hurm.memory.claims[worker present]`, `interactions.assignment_receipt` | claim comment and poll log: changed; the absent-not-idle rule: unverified |
| 2 | The feed that starved reflection | Memory (HURM) | `input.criteria[M-C2]`, `hurm.tooluse.whitelist[box-database-write]`, `hurm.runtime.regression_set`, `hurm.runtime.patrol`, `hurm.memory.claims[production is protected by the trigger]` | tests: changed; the trigger on the box: unverified; the patrol: prescribed |
| 3 | The deploy that deleted its own key | Runtime (HURM) | `input.criteria[M-C3]`, `hurm.tooluse.whitelist[deploy]`, `hurm.runtime.recovery` | changed |
| 4 | Tetra's old records outlived the new rules | Memory (HURM) | `input.criteria[M-C4]`, `hurm.memory.sources[tetra-records]` | changed |
| 5 | Thirty-seven plans, almost no change | Improve (SATE.C) | `input.criteria[M-C6]`, `agents[evolver]` | prescribed |
| 6 | C failing both ways | C (SATE.C) | `interactions.disagreement_trace`, `interactions.same_family_agreement`, `hurm.tooluse.whitelist[cross-family-routing]`, `agents[content-writer]`, `agents[cross-family-reviewers]` | changed; "this helps without eliminating the effect" |
| 7 | The provenance table that said *newly written* | Act, then the evidence half of Output (SATE.C) | `input.criteria[M-C7]`, `hurm.tooluse.whitelist[provenance-compare]`, `hurm.memory.sources[revision-record]`, `protected_criteria.instruments` | changed |
| 8 | The article that never existed | Output (SATE.C) | `input.criteria[M-C8]`, `output.status` | prescribed |
| 9 | The rubber-stamp approver | Human (HURM) | `hurm.human.judgment_points`, `hurm.human.permission_package` | prescribed |

## Architecture repository → project-file field

What the architecture repository adds, by its own component names.

| Component (MA) | Framework part | Field in `project.yaml` | Status |
|---|---|---|---|
| GitHub issues as the task bus: route label, six state labels, claim marker | C: communication, the assignment receipt, ownership | `hurm.memory.sources[issue-bus]`, `hurm.tooluse.whitelist[task-claim]`, `interactions.assignment_receipt`, `hurm.memory.claims[an assignment is claimed]` | running |
| Orchestrator agent | Orchestrator | `agents[orchestrator]`, `interactions.assembly` | unverified: its rules are in the coordination protocol, the agent is not in the extract |
| Dispatcher and headless workers | Runtime: scheduling, bounded fan-out, timeouts; Worker pool | `agents[claude-code-workers]`, `hurm.tooluse.whitelist[dispatch, worker-cli-tools]`, `interactions.fan_out_max`, `hurm.runtime.timeouts`, `input.budget` | running |
| Per-issue model and effort, execution receipt | Create binds the model; Output states the model bound | `hurm.runtime.model`, `output.probe_on_record_ma.bound_model` | running |
| Liveness probe, lock takeover, re-dispatch of unfinished claims | Runtime recovery: process death, live but stuck | `hurm.runtime.recovery`, `hurm.memory.claims[the dispatcher is alive]` | running for the Claude dispatcher |
| Cross-model review | C: collision; Evaluator separated from the producer | `input.criteria[M-C12]`, `agents[cross-family-reviewers, codex]` | running; a convention, not branch protection |
| Evaluation harnesses, verdict contract, loop rule, receipts | Eval; criteria fixed before work; evidence on the Output | `input.criteria[M-C9]`, `hurm.tooluse.whitelist[eval-runner]`, `hurm.memory.sources[eval-receipts]` | runner, receipts and the contract check running; no code in the extract computes the loop rule |
| Judge calibration | Evaluator veto only after calibration (I-9) | `input.criteria[M-C10]`, `agents[cross-family-reviewers].binding.veto` | unverified: calibration in progress |
| Paired acceptance for self-improvement proposals | Improve's comparison with a baseline; Runtime's final check before adoption | `input.criteria[M-C11]`, `hurm.tooluse.whitelist[paired-acceptance]`, `hurm.memory.sources[acceptance-ledger]`, `agents[evolver]` | unverified: calibrated on simulated data |
| Skills changed by review and my human's merge | Adopt change | `hurm.memory.sources[skills]`, `hurm.human.points_on_record[skills]` | unverified: no rollback on record |
| Signed-release chain | toolUse with read-back; the fence around what runs in production | `input.criteria[M-C13]`, `hurm.tooluse.whitelist[signed-release]`, `protected_criteria.instruments`, `hurm.memory.sources[release-receipts]` | running for one workload; a second is pending |
| Approval key moved to the orchestrator side | Human: an approval that stopped being independent | `hurm.human.history` | on record as a known trade-off |
| Stakes levels A, B, C and the acceptance checklist | The permission package; judgment points | `hurm.human.permission_package_on_record_ma`, `hurm.human.points_on_record`, `input.scope.out_of_bounds` | a written convention |
| Workbench VM, access matrix | toolUse scope per role | `hurm.tooluse.whitelist[workbench-session]`, `input.scope.may_write` | workbench running; the matrix is labelled a target |
| The research platform as a target | A system called as a tool | `hurm.tooluse.whitelist[system.tetra]`, `builds` | unverified |

## Where the two sources differ

Left as they read; neither is corrected from the other.

1. **Reports without evidence.** Part 3 #8 says the record shows no installed repair. The
   architecture repository states a completion standard and says a daily harness flags issues
   marked delivered without delivery evidence. That harness is not in the extract, and whether it
   covers the case in the story is not stated. (`input.criteria[M-C8]`)
2. **The disagreement record.** Part 3 #6 says the record retains who judged, the model family,
   both conclusions and whether reruns preserved the conflict. The extract shows no such record.
   (`interactions.disagreement_trace`)
3. **The low-cost worker.** Part 3 #1 says it has no heartbeat and nothing alerts when it goes
   silent. The extract states the absent-not-idle rule as a duty of every dispatcher and ships a
   probe for the Claude dispatcher only. The two agree; the rule is general and the mechanism
   covers one dispatcher. (`input.criteria[M-C1]`)

## What the file shows

The checker run on this file (`python tools/check_samples.py samples/projects/mira/project.yaml`)
lists every gap. With the architecture repository read in, several earlier gaps have values: the
model per assignment, the timeout on an external call, fan-out and wait bounds, hard caps on time
and attempts, the assembly. What stays open:

1. **Runtime pins.** Seed and temperature are in neither source, and the models behind Codex, the
   low-cost workers and the orchestrator are not on record, so invariant I-4 is shown for Claude
   Code workers only.
2. **Budget.** Hard caps exist for the time of one run, for runs per issue in one wake-up and
   for the cloud bill. No cap on runs across wake-ups, no warning line, no token budget and no
   figure for model spending is on record (I-3).
3. **Loop limits.** `revise_max` and `improve_n`. The loop rule says when a revision round is
   complete and sets no maximum.
4. **Write routing.** Most memory sources are written directly by the component that owns them.
   Skills are the one source with a review and my human's merge before a change, and no rollback
   of an adopted skill or prompt change is on record.
5. **The Output probe.** The model actually used is stated on a receipt; cost per run is in
   neither source.

Two framework rules have no Mira record behind them and are marked so in the file: a restore
point for an interrupted task's working state, and a stamped probe on every Output.

Part 3 also says what is not running: "There is no repair agent today", no recurrence scan, and
a low-cost worker with no heartbeat. Those appear here as `prescribed` or `unverified`, never as
`changed`.

## Agents

| id | Role | Evidence (source) |
|---|---|---|
| orchestrator | Orchestrator | assigns, follows up, accepts or returns; on a separate VM, not in the extract (MA) |
| claude-code-workers | Worker, pool of 12 | one headless run per pending issue (MA) |
| codex | Worker, pool of 3 | implementation and review of the pull requests Claude writes (MA) |
| low-cost-worker | Worker | merged and treated as live capacity; never ran (P3 #1) |
| reflection | Worker | ran empty while feed rows carried a status no reader accepted (P3 #2) |
| content-writer | Worker | Mira's own content generation (P2 §Regression testing belongs to Runtime); adopted the researcher's framing 85% of the time (P3 #6) |
| novel-writer | Worker | reused sentences it had labelled newly written (P3 #7) |
| cross-family-reviewers | Evaluator | two model families, one rubric, opposite conclusions preserved on rerun (P3 #6); a pull request is reviewed by a different model from its author (MA) |
| evolver | Evolver | no Evolver-role agent described; 37 plan generations, behaviour almost unchanged (P3 #5); the acceptance rule for a proposal is in the extract, the proposer is not (MA) |

The bindings are inline evidence records, not full binding files: neither source gives tool lists
or memory scopes for every agent. The stock role files in
[`samples/agents/`](../../agents/) show what a full binding looks like.

## Parent and child

Part 2, "A system that builds systems", describes a parent that builds, maintains and improves a
child. Mira's agents are the ones that build and operate the research platform, so the platform
appears here as one tool, `system.tetra`, and has its own project file in
[`../tetra/`](../tetra/).
