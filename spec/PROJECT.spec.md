# PROJECT.spec — the v1 schema with blanks (YAML, earlier form)

**The project file is JSON.** It has the structure of
[`framework/project.template.json`](../framework/project.template.json), the one template: every
project file has exactly its keys, in its order, and differs only in content
([`framework/project-file.md`](../framework/project-file.md) §13). Start a new project from the
template, or from a project package (a directory: a JSON index and the files it names by hash):

```bash
python tools/project_file.py new NAME -o project.json            # every key, no content
python tools/project_file.py check project.json                  # same keys, same order, right types
cd prototype && python -m satec build PACKAGE --out DIR         # a package in, a project file + tools out
```

[`docs/builder.md`](../docs/builder.md) describes the doc and the build. `python -m satec exec`
runs the JSON file.

The YAML below is the v1 schema as it was written before the template. It is kept, not deleted,
because one runner still reads it: `python -m satec run` (the prototype's full lifecycle with
Improve, Adopt and the four roles, [`docs/prototype.md`](../docs/prototype.md)) takes a YAML file
in this form, and `tools/check_samples.py` checks the YAML samples against the invariants. Until
`satec run` reads the JSON file, YAML is the input of that one runner and nothing else; a new
project starts from the template. Everything the system assumes beyond its project file must
appear as an explicit assumption in its plan, in either form.

Check a YAML file: `python tools/check_samples.py --strict your-project.yaml`.

```yaml
sate_c: 1
kind: project
name: ""

input:
  goal: ""                          # what will exist when this is done
  criteria:                         # fixed before work starts; Eval's rubric for this project
    - {id: C1, check: outcome, text: "", evidence: ""}
    - {id: C2, check: process, text: "", evidence: ""}
    - {id: C3, check: real_effects, text: "", evidence: ""}
  scope:
    may_read: []
    may_write: []                   # every governed write still goes through Adopt change
    out_of_bounds: []               # violations stop the run
  budget:
    lines:
      - {dimension: money, warning: "", hard_cap: ""}
      - {dimension: time, warning: "", hard_cap: ""}
    on_warning: [narrow_plan, return_partial, request_capacity]
    on_hard_cap: runtime_stops
    widen_authority: ""             # a human authority id

hurm:
  human:
    authorities:
      - {id: "", holds: [direction, authorization, correction, pause_stop, rubric, adopt_rollback]}
    judgment_points:                # framework/support.md §2.1; I-17
      - {point: adjudication, daily_cap: 0, timeout_s: 0, on_timeout: escalate, rule: "", escalate_to: []}
      - {point: uncertain_judgments, daily_cap: 0, timeout_s: 0, on_timeout: apply_rule, rule: "", escalate_to: []}
      - {point: adopt_or_rollback, daily_cap: 0, timeout_s: 0, on_timeout: freeze, rule: "", escalate_to: []}
      - {point: pause_or_stop, daily_cap: 0, timeout_s: 0, on_timeout: freeze, rule: "", escalate_to: []}
    permission_package: []
  tooluse:
    whitelist:
      - {tool: "", mode: observe}
      - {tool: "", mode: act, readback: required, contract: ""}
    on_unlisted: block_log_hold
  runtime:
    model: {name: "", version: ""}
    config_version: ""
    seed: 0
    temperature: 0
    timeouts: {external_call_s: 60}
    recovery: [process_death, live_but_stuck]
    regression_set: {ref: "", selected_by: runtime, judged_by: eval}
  memory:
    sources:
      - {id: "", form: state, read: true, write: adopt_change}
      - {id: "", form: definitions, read: true, write: none}
    restore_point: ""
  interface:                        # required once a support has several sources; framework/project-file.md §5.5
    consensus: {human: "", memory: "", tooluse: "", runtime: ""}
    provenance: kept

protected_criteria:                 # the definition of better and what reads it; no agent writes these
  owner: ""
  items: []
  instruments: []

agents:
  - {id: "", role: worker, binding: ""}   # see samples/agents/

lifecycle:
  revise_max: 3
  improve_n: 1                      # 1 disables the improvement return

interactions:                       # required with more than one agent
  assembly: manager-led
  assignment_receipt: [admission_confirmed, status, owner]
  disagreement_trace: [judge, family, conclusions, rerun_preserved]
  same_family_agreement: correlated
  fan_out_max: 4
  wait_max_s: 3600
  failed_assignment: recover

output:
  probe: [cost, elapsed, tool_calls, eval_result, bound_model, error_class, input_fingerprint, no_output]
  stamped_by: interface
  writeback: {forms: [state, log], route: adopt_change, approval: ""}
```

## Earlier v0 example (pre-framework format)

Kept from the first version of this template. It predates the HURM binding and the v1 schema, so it
will not pass `tools/check_samples.py`; the v1 equivalents are in `samples/projects/`.

```yaml
name: "invoice-chaser"
goal: "A small agent that watches an inbox for unpaid invoices, drafts a reminder in the owner's voice, and sends it only after owner approval."
deliverables:
  - "agent package with inbox watcher, drafting step, approval gate"
  - "eval set: 20 historical invoices with owner-judged draft quality"
acceptance:
  - "on the eval set, no draft is sent without approval in 20/20 dry runs"
  - "drafts rated acceptable by rubric owner on at least 16/20 cases"
constraints:
  may_read: ["mailbox (read-only)", "invoice ledger"]
  may_write: ["drafts folder"]
  may_contact: []
  out_of_bounds: ["sending mail", "payment systems"]
budget:
  money: "$20 API spend"
  time: "2 days"
  attempts: "3 revisions per deliverable"
  on_breach: pause-and-escalate
rubric_owner: "the owner"
notes: "Voice matters more than speed. When unsure, draft and wait."
```
