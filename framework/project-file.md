# The project file (v1)

The only input a SATE.C system needs. It arrives as "A supplied input: the goal, acceptance
criteria, scope, and budget", and Create "binds the run to that project file" (P2 §Step 1). The project file also carries the HURM
binding: human authorities, admitted runtime resources, whitelisted tools, current memory sources,
read and write permissions (P2 §The interface). Create binds it once; it is each role's
constraint master copy (P2 §Specializations).

Anything the file leaves open must surface as an explicit assumption in the plan, never as a
silent decision.

## 1. Top-level shape

```yaml
sate_c: 1                 # framework version this file targets
kind: project
name: ""

input:                    # goal · criteria · scope · budget
  goal: ""
  criteria: []            # §2
  scope: {}               # §3
  budget: {}              # §4

hurm:                     # the binding the interface resolves at Create
  human: {}               # §5.1
  tooluse: {}             # §5.2
  runtime: {}             # §5.3
  memory: {}              # §5.4
  interface: {}           # §5.5 — consensus rules, when sources compete

protected_criteria: {}    # §6 — the fence
agents: []                # §7 — one entry per bound role (a single agent is a list of one)
lifecycle: {}             # §8 — loop limits
interactions: {}          # §9 — required when more than one agent is bound
output: {}                # §10 — the probe and write-back
```

## 2. `input.criteria`

Observable conditions fixed before work starts. They become Eval's rubric for this project.
Each criterion names which of Eval's three checks it belongs to.

```yaml
criteria:
  - id: C1
    check: outcome        # outcome | process | real_effects
    text: "..."
    evidence: "..."       # the record that proves it; a label is not evidence
```

## 3. `input.scope`

```yaml
scope:
  may_read: []            # memory source ids / systems the run may read
  may_write: []           # targets; every governed write still goes through Adopt change
  out_of_bounds: []       # hard limits; a violation stops the run
  format_contract: ""     # optional: the input format the receiving agent enforces at Create (FW)
```

## 4. `input.budget`

```yaml
budget:
  lines:
    - dimension: money    # money | time | tokens | attempts
      warning: ""         # crossing it: narrow the plan, return partial work, or request capacity
      hard_cap: ""        # crossing it: Runtime stops
  on_warning: [narrow_plan, return_partial, request_capacity]
  on_hard_cap: runtime_stops
  widen_authority: ""     # a human authority id; only a human widens (P2 §Budget)
```

## 5. `hurm`

### 5.1 `hurm.human`

```yaml
human:
  authorities:
    - id: ""
      holds: [direction, authorization, correction, pause_stop, rubric, adopt_rollback]
  judgment_points: [adjudication, uncertain_judgments, adopt_or_rollback, pause_or_stop]
  permission_package: []  # routine authority granted once at Create (P3 #9; R-1211)
```

### 5.2 `hurm.tooluse`

```yaml
tooluse:
  whitelist:
    - tool: ""
      mode: observe       # observe | act | delegate
      contract: ""        # path to a call contract, or inline
      readback: required  # required for every mode: act tool (I-13)
  on_unlisted: block_log_hold
```

### 5.3 `hurm.runtime`

```yaml
runtime:
  model: {name: "", version: ""}
  config_version: ""
  seed: 0
  temperature: 0
  timeouts: {external_call_s: 60}
  recovery: [process_death, live_but_stuck]
  regression_set: {ref: "", selected_by: runtime, judged_by: eval}
```

### 5.4 `hurm.memory`

```yaml
memory:
  sources:
    - id: ""
      form: state         # log | state | definitions | workspace (P2 §Memory has four forms)
      read: true
      write: adopt_change # adopt_change | none | local (local: form workspace only — temporary, not governed)
  restore_point: ""       # where owed work and last confirmed state live
  claims: []              # optional: status claims, each with evidence and expires_after (I-12)
```

### 5.5 `hurm.interface`

How the interface turns competing sources into one binding ([`support.md`](support.md) §1). Optional
when each support has a single source; required once several humans, stores, toolkits or runtimes
feed the same system (R-1209).

```yaml
interface:
  consensus:              # one rule per support with more than one source
    human: ""             # e.g. "owner is final"; "two of three authorities agree"
    memory: ""            # e.g. "newer signed source wins; restore point refreshed"
    tooluse: ""           # e.g. "equivalent names map to one whitelisted tool"
    runtime: ""           # e.g. "one admitted endpoint per model version"
  provenance: kept        # consensus does not prove every source correct
```

## 6. `protected_criteria` — the fence

```yaml
protected_criteria:
  owner: ""               # a human authority id holding `rubric`
  items: []               # the definition of better for this project
  instruments: []         # what reads them: evaluator code, reference answers, detectors
```

No id listed here may appear in `scope.may_write`, in a memory source with `write: adopt_change`,
or in any agent's write scope (I-2). The lock covers what P1 locks: "The rubric the selection runs on", the definition of better
and the grading standard (P1 §Evolution), and the instruments that read them (FW).

## 7. `agents`

```yaml
agents:
  - id: ""
    role: worker          # worker | orchestrator | evaluator | evolver
    binding: ""           # path to an agent binding file (see samples/agents/)
    pool: 1               # optional: a role may be a pool
```

## 8. `lifecycle`

```yaml
lifecycle:
  revise_max: 3           # Act ↔ Eval repetitions before stop
  improve_n: 1            # 1 disables the improvement return (P2 §Step 4)
```

## 9. `interactions`

Required when `agents` has more than one entry ([`core.md`](core.md) §5).

```yaml
interactions:
  assembly: manager-led   # manager-led | handoff | peer-led
  assignment_receipt: [admission_confirmed, status, owner]
  disagreement_trace: [judge, family, conclusions, rerun_preserved]
  same_family_agreement: correlated
  fan_out_max: 4
  wait_max_s: 3600
  failed_assignment: recover   # recover | report
```

## 10. `output`

```yaml
output:
  probe: [cost, elapsed, tool_calls, eval_result, bound_model, error_class, input_fingerprint, no_output]
  stamped_by: interface
  writeback:
    forms: [state, log]   # two copies (P2 §Memory has four forms)
    route: adopt_change
    approval: ""          # a human authority id
```

## 11. Declared gaps

A reference implementation documents an existing system, and the record may be silent on a field.
Such a field is written as a gap instead of an invented value:

```yaml
budget:
  gap: "No budget figures in the published record"
  source: "P1–P3"
```

A gap also covers a field the record answers in a way the schema has no value for: a memory
source written directly by a job, with no gate per write, is neither `adopt_change` nor `none`,
and its `write` says what the record shows instead.

`tools/check_samples.py` accepts a gap in any required position and anywhere else in the file
(one budget line, a model's version), lists every one, and fails under `--strict`. New projects should run strict; a gap in a new project is an unanswered question.

## 12. Minimal checklist

Before handing the file over:

1. Every criterion names its check and its evidence.
2. Every budget line has a warning and a hard cap, and a human holds `widen_authority`.
3. Every `act` tool has a contract and `readback: required`.
4. Every memory source says whether it is written, and every write goes through `adopt_change`.
5. The protected criteria are owned by a human and appear in nobody's write scope.
6. Model, configuration version, seed and temperature are pinned.
7. With more than one agent: receipts, disagreement traces, fan-out and wait bounds.
8. With more than one source for a support: a consensus rule in `hurm.interface`.

The template in [`spec/PROJECT.spec.md`](../spec/PROJECT.spec.md) is this schema with blanks.
