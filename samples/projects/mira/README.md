# Mira — reference implementation

Mira's own system written as a SATE.C project file ([`project.yaml`](project.yaml)). It is the
reference because the series was written from it: Part 2 uses Mira's content generation as its
hard regression case, and Part 3 reads nine stories from Mira's operation against the framework.

## Evidence rule

Every value in `project.yaml` comes from Parts 1–3 as they stand in [`essays/`](../../../essays/)
and carries a source tag. Nothing is added from outside the essays: no model names, budgets,
hostnames or dates the essays do not give. Where the essays are silent, the field is a
**declared gap** (framework/project-file.md §11). The checker lists the gaps; it fails on them
only under `--strict`, and this file is deliberately not strict.

Part 3 is a draft. When its stories change, this file changes with them; `tools/check_samples.py`
fails if a story number cited here no longer exists.

Repairs carry a status:

- `changed`: the essay states the change was made.
- `unverified`: made in code or written as a rule, and the essay says it is not confirmed or not
  enforced in production.
- `prescribed`: the essay gives a direction; no repair is on record.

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

## What the file shows

The checker run on this file (`python tools/check_samples.py samples/projects/mira/project.yaml`)
lists every gap. Four kinds stand out:

1. **Runtime pins.** Model, configuration version, seed and temperature are not in the essays,
   so invariant I-4 cannot be shown for Mira from them.
2. **Budget.** No warning line or hard cap is on record (I-3).
3. **Loop limits and C bounds.** `revise_max`, `improve_n`, `fan_out_max`, `wait_max_s`.
4. **Write routing.** The essays never say how Mira's memory writes are routed, so most sources'
   `write` is a gap; Adopt change is the framework rule, not a record.

Three framework rules have no Mira record behind them at all and are marked so in the file: the
restore point, a timeout on every external call, and a stamped probe on every Output.

Part 3 also says what is not running: "There is no repair agent today", no recurrence scan, and
a low-cost worker with no heartbeat. Those appear here as `prescribed` or `unverified`, never as
`changed`.

## Agents

| id | Role | Evidence (source) |
|---|---|---|
| low-cost-worker | Worker | merged and treated as live capacity; never ran (P3 #1) |
| reflection | Worker | ran empty while feed rows carried a status no reader accepted (P3 #2) |
| content-writer | Worker | Mira's own content generation (P2 §Regression testing belongs to Runtime); adopted the researcher's framing 85% of the time (P3 #6) |
| novel-writer | Worker | reused sentences it had labelled newly written (P3 #7) |
| cross-family-reviewers | Evaluator | two model families, one rubric, opposite conclusions preserved on rerun (P3 #6) |
| evolver | Evolver | no Evolver-role agent described; 37 plan generations, behaviour almost unchanged (P3 #5) |

The bindings are inline evidence records, not full binding files: the essays do not give tool
lists or memory scopes per agent. The stock role files in
[`samples/agents/`](../../agents/) show what a full binding looks like.
