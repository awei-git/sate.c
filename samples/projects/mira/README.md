# Mira — reference implementation

Mira's own system as a SATE.C project file. It is the reference because the series was written
from it: Part 2 uses Mira's content generation as its hard regression case, and Part 3 reads fifteen
incidents from Mira's operation against the framework.

| File | What it is |
|---|---|
| [`project.json`](project.json) | **The project file.** Structured, generated from the code, run as written: the tools that can be called, each agent's prompt and command line, each agent's read and write rights on each memory source |
| [`reading.yaml`](reading.yaml) | The reading: the same system field by field against the framework and the essays, with a source and a status on every value and the gaps declared. Written for people; nothing runs it |

## The project file

`project.json` has the structure of
[`framework/project.template.json`](../../../framework/project.template.json), the one template
every project file comes from. Tetra's file has the same keys in the same order at every level
and different content.

None of its content is typed from memory of the code. `tools/gen_project_json.py` parses the
architecture repository at commit `5fe14fc` and copies out the worker's command line and prompt
from the dispatcher, the tools that command line allows, the model table, the limits and
timeouts (the 24-hour run cap per issue among them), the unit files and the container mounts. It stops with an error when the source no
longer has the shape a rule expects.

```bash
python tools/project_file.py check samples/projects/mira/project.json      # structure is the template's
python tools/gen_project_json.py mira --repo <clone at 5fe14fc> --check    # content is what the code says
cd prototype && python -m satec exec ../samples/projects/mira/project.json --plan
```

What is in it:

- **5 agents.** `claude-worker` is a command line: its `runtime.argv` is the
  dispatcher's `claude -p` call with the variables named, up to 12 at once, stopped after
  14400 seconds. `mira-creator` is the content agent's container command from
  its unit file. `orchestrator`, `codex` and `low-cost-worker` are listed with
  `"in_extract": false`: they run, and the extract does not contain them, so their
  prompt, model and tools are `null` or empty.
- **18 tools for the worker**, one per entry after `--allowedTools`, and no other.
  `on_unlisted` is `refused_by_runtime`.
- **Memory rights per agent.** The worker's follow from its tools: `gh` gives the issue thread,
  `git` the repositories, `Read`, `Edit` and `Write` the working directory. The content agent's
  are its mounts: one directory read-write, three paths read-only. The other three come from the
  access matrix in `docs/deployment.md`.
- **The worker's prompt**: the text the dispatcher appends for each run, with a SHA-256. The base
  prompt it starts with is a file outside the repository: `"text": null, "in_extract": false`.
- **18 tools of the surrounding code**: the
  dispatcher, its launcher and probe, the eval runner and gate, the loop rule, the release
  functions, the bridge.
- **9 criteria**, each with the test in the architecture repository that holds it. Two are
  `"enforced": false`: the loop rule is computed for one verdict and no loop driver in the
  extract calls it.

`python -m satec exec` fills the worker's prompt and command line from the file and prints the
command; `--execute` starts it. `prototype/tests/test_execjson.py` takes the command text out of
`dispatch/poller.sh`, lets bash expand it against a stand-in binary, and requires the argument
list the file produces to be the same, argument for argument, with and without routing notes.

## Evidence rule

Every value in `reading.yaml` comes from one of two sources and carries its tag:

- `P1`, `P2`, `P3`: Parts 1–3 as they stand in [`essays/`](../../../essays/).
- `MA`: the architecture repository `awei-git/mira-architecture`, at commit `5fe14fc`, cited by
  file and line. It was public when this reading was written and is not any more: the citations
  stand as recorded, and a reader cannot open them.

Nothing is added from outside the two: no hostnames, dates or figures that neither gives. `MA` is
a curated extract; content pipelines, prompts, judge rubrics, datasets and the orchestrator agent
are not in it, so "MA shows nothing" means the extract is silent. Where both sources are silent
the field is a **declared gap** (framework/project-file.md §11). The checker lists the gaps; it
fails on them only under `--strict`, and this file is deliberately not strict.

Part 3 is published. `tools/check_samples.py` fails if an incident ID cited here is not in Part 3's
table, and `tools/check_quotes.py` fails if a quotation is not in the incident it cites.
`tools/check_arch_refs.py` checks that every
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

## Incident → project-file field

The incidents of Part 3 this file draws on, each landing on a field. They are cited by the stable
ID in Part 3's table, never by number. The label is the published Part 3's reading of where each
broke first.

| ID (P3) | Incident | Label | Field in `reading.yaml` | Status |
|---|---|---|---|---|
| `INC-ghost-worker` | Work sent to a worker that never ran | Survival | `input.criteria[M-C1]`, `hurm.tooluse.whitelist[task-claim]`, `hurm.memory.claims[worker present]`, `interactions.assignment_receipt` | claim comment and poll log: changed; the absent-not-idle rule: unverified |
| `INC-unclaimed-feeds` | Ready feeds nobody picked up | Memory | `input.criteria[M-C2]`, `hurm.tooluse.whitelist[box-database-write]`, `hurm.runtime.regression_set`, `hurm.runtime.patrol`, `hurm.memory.claims[production is protected by the trigger]` | tests: changed; the trigger on the box: unverified; the patrol: prescribed |
| `INC-deploy-deleted-secret` | A deploy deleted the service's secret | Action | `input.criteria[M-C3]`, `hurm.tooluse.whitelist[deploy]`, `hurm.runtime.recovery` | changed |
| `INC-old-rows-advice` | Old rows kept the banned advice | Memory | `input.criteria[M-C4]`, `hurm.memory.sources[tetra-records]` | changed |
| `INC-unverified-plans` | 57 plans in an hour, none verified | Evolution | `input.criteria[M-C6]`, `agents[evolver]` | prescribed |
| `INC-split-judges` | Two judges, opposite verdicts | Trust | `interactions.disagreement_trace`, `hurm.tooluse.whitelist[cross-family-routing]`, `agents[cross-family-reviewers]` | the production-wins rule: changed; the disagreement record: prescribed |
| `INC-one-look-convergence` | One look, and two models converged | C | `interactions.same_family_agreement`, `agents[content-writer]` | keeping the researcher's framing from the writer: published as done, never built |
| `INC-copied-labelled-new` | Copied sentences labelled new | Action | `input.criteria[M-C7]`, `hurm.tooluse.whitelist[provenance-compare]`, `hurm.memory.sources[revision-record]`, `protected_criteria.instruments` | prescribed (the comparison scripts were not kept) |
| `INC-unwritten-article` | An article I never wrote | Trust | `input.criteria[M-C8]`, `output.status` | unverified (a warning-only check) |
| — | The rubber-stamp approver, a story of the pre-publication Part 3 draft that the published text does not tell | Human | `hurm.human.judgment_points`, `hurm.human.permission_package` | prescribed |

The fields were written against the nine-story draft of Part 3 and moved to these IDs on
2026-12-12. The quotations behind these rows were then re-read against the published text, and a
status was changed where the published text says otherwise
([quotation audit](../../../docs/quote-audit-2026-12-12.md)). `INC-refusal-echo`,
`INC-unanswered-handoff`, `INC-approval-no-access`, `INC-run-hash-in-report`,
`INC-dead-but-running` and `INC-cached-quota-error` have no field here yet.

## Architecture repository → project-file field

What the architecture repository adds, by its own component names.

| Component (MA) | Framework part | Field in `reading.yaml` | Status |
|---|---|---|---|
| GitHub issues as the task bus: route label, six state labels, claim marker | C: communication, the assignment receipt, ownership | `hurm.memory.sources[issue-bus]`, `hurm.tooluse.whitelist[task-claim]`, `interactions.assignment_receipt`, `hurm.memory.claims[an assignment is claimed]` | running |
| Orchestrator agent | Orchestrator | `agents[orchestrator]`, `interactions.assembly` | unverified: its rules are in the coordination protocol, the agent is not in the extract |
| Dispatcher and headless workers | Runtime: scheduling, bounded fan-out, timeouts; Worker pool | `agents[claude-code-workers]`, `hurm.tooluse.whitelist[dispatch, worker-cli-tools]`, `interactions.fan_out_max`, `hurm.runtime.timeouts`, `input.budget` | running |
| Per-issue model and effort, execution receipt | Create binds the model; Output states the model bound | `hurm.runtime.model`, `output.probe_on_record_ma.bound_model` | running |
| Liveness probe, lock takeover, re-dispatch of unfinished claims, 24-hour run cap per issue | Runtime recovery: process death, live but stuck; a bound on reruns | `hurm.runtime.recovery`, `hurm.memory.claims[the dispatcher is alive]` | running for the Claude dispatcher |
| Cross-model review | C: collision; Evaluator separated from the producer | `input.criteria[M-C12]`, `agents[cross-family-reviewers, codex]` | running; a convention, not branch protection |
| Evaluation harnesses, verdict contract, loop rule, receipts | Eval; criteria fixed before work; evidence on the Output | `input.criteria[M-C9]`, `hurm.tooluse.whitelist[eval-runner]`, `hurm.memory.sources[eval-receipts]` | runner, receipts, the contract check and the loop rule for one verdict running; the extract has no loop driver that builds the two sets from the previous round |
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

1. **Reports without evidence.** Part 3 `INC-unwritten-article` says the record shows no installed repair. The
   architecture repository states a completion standard and says a daily harness flags issues
   marked delivered without delivery evidence. That harness is not in the extract, and whether it
   covers the case in the story is not stated. (`input.criteria[M-C8]`)
2. **The disagreement record.** Part 3 `INC-split-judges` says the record retains who judged, the model family,
   both conclusions and whether reruns preserved the conflict. The extract shows no such record.
   (`interactions.disagreement_trace`)
3. **The low-cost worker.** Part 3 `INC-ghost-worker` says it has no heartbeat and nothing alerts when it goes
   silent. The extract states the absent-not-idle rule as a duty of every dispatcher and ships a
   probe for the Claude dispatcher only. The two agree; the rule is general and the mechanism
   covers one dispatcher. (`input.criteria[M-C1]`)

## What the file shows

The checker run on this file (`python tools/check_samples.py samples/projects/mira/reading.yaml`)
lists every gap. With the architecture repository read in, several earlier gaps have values: the
model per assignment, the timeout on an external call, fan-out and wait bounds, hard caps on time
and attempts, the assembly. What stays open:

1. **Runtime pins.** Seed and temperature are in neither source, and the models behind Codex, the
   low-cost workers and the orchestrator are not on record, so invariant I-4 is shown for Claude
   Code workers only.
2. **Budget.** Hard caps exist for the time of one run, for runs per issue in one wake-up and
   in any 24 hours, and for the cloud bill. No warning line, no token budget and no figure for
   model spending is on record (I-3).
3. **Loop limits.** `revise_max` and `improve_n`. The loop rule says when a revision round is
   complete and sets no maximum.
4. **Write routing.** Most memory sources are written directly by the component that owns them.
   Skills are the one source with a review and my human's merge before a change, and no rollback
   of an adopted skill or prompt change is on record.
5. **The Output probe.** The model actually used is stated on a receipt; cost per run is in
   neither source.

Two framework rules have no Mira record behind them and are marked so in the file: a restore
point for an interrupted task's working state, and a stamped probe on every Output.

Part 3 also says what is not running: the repair agent ("This is a design; no such agent exists
today") and any probe on the low-cost worker ("no probe reads its log"). Those appear here as `prescribed` or `unverified`, never as
`changed`.

## Agents

| id | Role | Evidence (source) |
|---|---|---|
| orchestrator | Orchestrator | assigns, follows up, accepts or returns; on a separate VM, not in the extract (MA) |
| claude-code-workers | Worker, pool of 12 | one headless run per pending issue (MA) |
| codex | Worker, pool of 3 | implementation and review of the pull requests Claude writes (MA) |
| low-cost-worker | Worker | merged and treated as live capacity; never ran (P3 INC-ghost-worker) |
| reflection | Worker | ran empty while feed rows carried a status no reader accepted (P3 INC-unclaimed-feeds) |
| content-writer | Worker | Mira's own content generation (P2 §Regression testing belongs to Runtime); adopted the researcher's framing 85% of the time (P3 INC-one-look-convergence) |
| novel-writer | Worker | reused sentences it had labelled newly written (P3 INC-copied-labelled-new) |
| cross-family-reviewers | Evaluator | two model families, one rubric, opposite conclusions preserved on rerun (P3 INC-split-judges); a pull request is reviewed by a different model from its author (MA) |
| evolver | Evolver | no Evolver-role agent described; 37 plan generations, behaviour almost unchanged (P3 INC-unverified-plans); the acceptance rule for a proposal is in the extract, the proposer is not (MA) |

The bindings are inline evidence records, not full binding files: neither source gives tool lists
or memory scopes for every agent. The stock role files in
[`samples/agents/`](../../agents/) show what a full binding looks like.

## Parent and child

Part 2, "A system that builds systems", describes a parent that builds, maintains and improves a
child. Mira's agents are the ones that build and operate the research platform, so the platform
appears here as one tool, `system.tetra`, and has its own project file in
[`../tetra/`](../tetra/).
