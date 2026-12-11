# Agent binding samples

Four bindings of one core ([`framework/core.md`](../../framework/core.md)). All four work on the
same scenario, Part 2's duplicate-charge bug, so the differences come from the role and nothing
else. `worker.yaml` is the baseline. The other three mark every changed line with `# DIFF` and
list the changes under `differs_from_worker`.

| File | Role | Owns | Writes the candidate | Stops with |
|---|---|---|---|---|
| [`worker.yaml`](worker.yaml) | Worker | the task artifact | yes | result, partial work, blockers |
| [`orchestrator.yaml`](orchestrator.yaml) | Orchestrator | bounded coordination | no (combines returns) | integrated result, partial work, blockers |
| [`evaluator.yaml`](evaluator.yaml) | Evaluator | a judgment | **no** | verdict, rejection, abstention |
| [`evolver.yaml`](evolver.yaml) | Evolver | proposals via Adopt change | its proposal only | adopted version, proposal sent to owner, no gain |

## What is identical in all four

- `core: framework/core.md@v1` and the same stage set `create / act / eval / improve / adopt_change`
  (Improve and Adopt change sit idle when the project sets `improve_n: 1`). No role adds a stage (I-6).
- Create binds model version, configuration version, seed, temperature, H-defined scope,
  R budget, U access and relevant M (I-4; AP).
- `observe: readback_after_every_write` (I-13) and `on_missing_tool: stop_and_request` (I-10).
- The adoption sequence `improve_proposes → runtime_final_check → human_authorizes → write_back`.
- Governed memory is written only through `adopt_change` (I-1).
- `rubric-store` is in every `deny` list (I-2).

## Where they differ

| Field | Worker | Orchestrator | Evaluator | Evolver |
|---|---|---|---|---|
| `create.binds` extra | — | — | candidate version, rubric version | pinned baseline |
| `act.does` | read, reproduce, fix, test | plan, assign, collect, combine | inspect, test, form verdict | diagnose, propose change |
| `eval` question | requirements, process, actual effects | coverage, conflicts, combined effects | evidence supports verdict | benefit, regressions, cost vs. baseline |
| `improve.target` | skills, working methods | planning, delegation | evaluation methods, calibration | its own improvement methods |
| `tooluse.allow` | code, tests, staging API | dispatch, wait, cancel, message | test runners, validators, read-only | experiments, isolated trials, release |
| `runtime.workspace` | per-run | per-run | isolated | isolated trial |
| `authority.veto` | — | — | granted after calibration (I-9) | — |
| `authority.changes_to_human` | none | none | none | recommend only (I-14) |

To bind another agent for your own system: copy the file for its role, change the scenario
values (task, tools, memory ids), keep the structure, and run `python tools/check_samples.py`.
