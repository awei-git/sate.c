# The project file (v1)

The only input a SATE.C system needs. It arrives as "A supplied input: the goal, acceptance
criteria, scope, and budget", and Create "binds the run to that project file" (P2 §Step 1). The project file also carries the HURM
binding: human authorities, admitted runtime resources, whitelisted tools, current memory sources,
read and write permissions (P2 §The interface). Create binds it once; it is each role's
constraint master copy (P2 §Specializations).

Anything the file leaves open must surface as an explicit assumption in the plan, never as a
silent decision.

A project file is written in JSON from the one template (§13). Sections 1–12 give the meaning of
each part in the YAML of the v1 schema; that YAML is also the form the prototype's
`python -m satec run` reads, and only that runner.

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
  judgment_points:        # support.md §2.1; I-17
    - point: adopt_or_rollback
      daily_cap: 0        # most new questions per UTC day; the next one takes on_timeout at once
      timeout_s: 0        # wait per question before on_timeout applies
      on_timeout: freeze  # apply_rule | freeze | escalate
      rule: ""            # required with apply_rule; never at adopt_or_rollback, budget_widen, unlisted_tool_request
      escalate_to: []     # authority ids or system:<delegate tool>, in order; exhausted ⇒ freeze
  permission_package: []  # routine authority granted once at Create (the rubber-stamp approver story of the pre-publication Part 3 draft, unpublished; R-1211)
```

A point written as a bare name has no limits on record and is listed as a declared gap (§11).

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
6. Every judgment point has a daily cap, a timeout, a default action on timeout and, if it
   escalates, a path that resolves (I-17).
7. Model, configuration version, seed and temperature are pinned.
8. With more than one agent: receipts, disagreement traces, fan-out and wait bounds.
9. With more than one source for a support: a consensus rule in `hurm.interface`.

The template in [`spec/PROJECT.spec.md`](../spec/PROJECT.spec.md) is this schema with blanks.

## 13. The template

A project file is a JSON document with the structure of
[`project.template.json`](project.template.json). There is one template. Every project file has
exactly its keys, in its order, at every level; two project files differ in content and never in
structure. A program reads a project file and runs it. Nobody has to interpret it.

```bash
python tools/project_file.py new NAME -o project.json     # every key, no content
python tools/project_file.py check project.json           # same keys, same order, right types
python tools/project_file.py diff a.json b.json           # two files, one structure
```

How the template is read:

| In the template | In a project file |
|---|---|
| a fixed value (`1`, `"project"`, `"json/1"`) | the same value |
| `"<string>"`, `"<int>"`, `"<number>"`, `"<bool>"` | a value of that type; `\|null` also allows `null` |
| `"<enum:a\|b\|c>"` | one of the listed strings; `<enum?:…>` also allows `null` |
| `"<any>"` | any JSON value |
| `[item]` | a list; every element has the shape of `item` |
| `{"*": value}` | a map with any keys; every value has the shape of `value` |
| `{…}` | an object with exactly these keys, in this order |

`null` means the system sets no value: no cap on tokens per run is `"hard_cap": null`, not a
missing line. A key the template lacks cannot be added to one file; it is added to the template,
and then every file has it.

What the keys hold, beyond sections 1–12:

- `hurm.human.gates[]`: one entry per place a human decides, with the mechanism that enforces it
  and the limits of [`support.md`](support.md) §2.1: `daily_cap`, `timeout_s`, `on_timeout`,
  `rule` and `escalate_to`. `null` in `daily_cap` or `timeout_s` means the system sets none: the
  question waits until someone answers. The Mira and Tetra files read `null` there today.
- `hurm.tooluse.whitelist[]`: one entry per callable tool: `contract` (what the tool promises,
  in prose, or `null` where the source states none; §5.2 asks one of every `act` tool),
  `entrypoint` (a Python reference, a command line or a built-in name, with file and line),
  `parameters` as the signature gives them, `callers`, the memory sources it `writes`, its
  read-back and timeout.
- `prompts.texts`: every prompt as text with its SHA-256 and the file it comes from. `syntax` says
  how placeholders are written. A prompt the repository does not contain is `"text": null,
  "in_extract": false`.
- `agents[]`: `runtime` (a model call, or a command line with its `argv` and variables), `model`
  (the order of preference and the policy that picks), `system_prompt`, `steps` (per step: the
  prompt, each placeholder's source and rendering, temperature, reply format, where the reply is
  stored, and `on_error`: the value a failed call stores in the agent's place and the `record`
  added to the run's failure list), `tools` (ids from the whitelist) and `memory.read` /
  `memory.write` (ids of memory sources). An input with `"select": "own_entry"` reads, from a
  source that holds one value per agent, only the agent's own.
- `hurm.memory.sources[]`: `locator` (where it is), `write` (how a write is admitted), and
  `readers` / `writers`, which must agree with the agents' and tools' own lists.
- `hurm.memory.sources[]` with `locator.kind: "file"` and a `ref`: the source is that file, read
  again at every read (`$name` in the ref is a run variable). With `locator.kind: "argument"`
  the source is a value the caller may pass to the run; `default` is what it holds when the
  caller passes none.
- `hurm.runtime.clients[]`: one entry per model client. With an `entrypoint`, a live run builds
  the client from the entry itself, so the model a run may use is the one the file names.
  `hurm.runtime.limits.model_calls_per_run`, when set, stops a run before the call that would
  exceed it.
- `hurm.runtime.call`: the function every model call goes through, or `null` for a direct call.
  `hurm.runtime.timeouts.run_s` is the time limit of one run, counted from its start and handed
  to that function with every call; a file that sets the limit and names no function is refused.
- `flow[]`: the steps in order. `op` is one of: `assign_models`; `agent_step` (run a step of some
  agents; with `mode: "parallel"` and more than one model-call agent the calls run at the same
  time, a fan-out, and each reply is kept under its agent's id, at most
  `interactions.fan_out_max` agents); `tool` (call a whitelisted tool with `args`); `repeat` (go
  back to the earlier step `args.to` while the reference `args.while` equals `args.equals`, at
  most `lifecycle.revise_max` passes); `branch` (skip ahead to the later step `args.to` when the
  reference `args.when` equals `args.equals`). A string argument starting with `$` is a reference: `$var.NAME` a run variable,
  `$run.NAME` or `$run.NAME.key` a stored value, `$payload` the output payload. `store` names the
  `run.*` source that keeps a tool's result, or a `repeat` step's number of passes.
- `output.payload`: the payload, key by key. A value is a reference, a literal, a list or an
  object of values, or one of three forms: `{"bool": v}`, `{"sha256_json": v}` (`null` when `v`
  is empty) and `{"any": v, "where": {key: value}}`. Besides the references above, a value may
  name the run's own record: `$failures`, `$assigned` (client, vendor and model per agent),
  `$chain.AGENT`, `$attempts.AGENT`, `$answered.AGENT`, `$deadline.seconds`, `$clients.stats`,
  `$memory.ID` and `$payload.KEY`. Tool arguments take the same values.

`python -m satec exec PROJECT.json` (in [`prototype/`](../prototype/)) checks a file before it
runs anything: every prompt against its hash, every placeholder against the step's inputs, every
input against the agent's read rights, every tool against the whitelist and its callers. Then it
runs the flow.

[`samples/projects/tetra/project.json`](../samples/projects/tetra/project.json) and
[`samples/projects/mira/project.json`](../samples/projects/mira/project.json) are generated from
the two architecture repositories by `tools/gen_project_json.py`.

[`prototype/examples/dupcharge/`](../prototype/examples/dupcharge/) is the regression test of the
whole path. It holds one small system twice, written by hand in Python and written as a project
file from the template. The test runs both on the same model replies and requires the same model
calls, the same files and the same record; then it changes the system by editing the file only
and requires the result to equal the hand-written system after the same change in its code.

The YAML samples (the four
agent bindings, the parts, the toy project and the prototype's example) were written before the
template; `tools/check_samples.py` checks them against the invariants, and they have not been
moved to the template.
