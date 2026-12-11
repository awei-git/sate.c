# Toy project: the duplicate-charge fix

A ten-minute read. One project file ([`project.yaml`](project.yaml)) turns the SATE.C core into a
two-agent system that fixes one bug. It uses the same bug as Part 2, so you can read it next to
Part 2's Figure 1.

This sample is for reading. A version of the same system that runs, as a JSON project file with
a hand-written twin and a regression test between them, is in
[`prototype/examples/dupcharge/`](../../../prototype/examples/dupcharge/).

## The system in one picture

```text
owner (H) ── project.yaml ──► interface ──► fixer (Worker)    ──patch──►  verifier (Evaluator)
                                             Create→Act⇄Eval              Create→Act⇄Eval
                                                  │                             │
                                                  ▼                             ▼
                                            Output + probe  ◄──── verdict + evidence
                                                  │
                                    owner approves write-back (Adopt change)
                                                  │
                                    Improve (n = 2): one reusable proposal
```

## Read the file in six passes

1. **`input`**: the goal, three criteria and their evidence, scope and budget. C1 is an outcome
   check, C2 a process check, C3 a real-effects check: one each of Eval's three objects.
   C3 is the one that catches a duplicate charge, because it reads the state back from staging
   instead of trusting the HTTP response.
2. **`hurm.human`**: one human, `owner`, holds everything. Routine work runs under the permission
   package; the owner stands only at the four judgment points.
3. **`hurm.tooluse`**: four tools. The two that change something (`repo-write`, `staging-api`)
   carry a contract and `readback: required`. Anything else the fixer asks for is blocked, logged
   and held for the owner.
4. **`hurm.runtime`**: model, configuration version, seed and temperature pinned; a 60-second
   timeout on every external call; recovery for a process that is alive but stuck; regression
   cases chosen by Runtime, never by the fixer.
5. **`hurm.memory` and `protected_criteria`**: four memory sources. The calibration set and the
   regression set are the instruments that read the criteria, so nobody writes them
   (`write: none`), and no agent has them in its write scope.
6. **`agents`, `lifecycle`, `interactions`, `output`**: the two bindings are the stock samples
   in [`samples/agents/`](../../agents/). `improve_n: 2` allows one improvement step after
   delivery. With two agents, the C rules apply: a receipt before the handoff counts, a
   disagreement trace if a second judge is ever added.

## One run, end to end

| Step | What happens | Where it is specified |
|---|---|---|
| Create | fixer restores `restore-point/dupcharge.json`, pins versions, binds budget and tools | [`S-create.yaml`](../../parts/S-create.yaml) |
| Act | plan with C1–C3 written first; fix; replay in staging; read back the charge count | [`A-act.yaml`](../../parts/A-act.yaml) |
| Eval | outcome, process, real effects; regression set from Runtime; route `accept` | [`T-eval.yaml`](../../parts/T-eval.yaml) |
| Handoff | fixer → verifier with a receipt | [`C-interaction.yaml`](../../parts/C-interaction.yaml) |
| Verdict | verifier inspects read-only, cites evidence per criterion, may abstain | [`evaluator.yaml`](../../agents/evaluator.yaml) |
| Output | patch + probe stamped by the interface | [`output-probe.yaml`](../../parts/output-probe.yaml) |
| Write-back | owner approves; state and log written through Adopt change | [`M-memory.yaml`](../../parts/M-memory.yaml) |
| Improve | fixer proposes a recovery check for uncertain payment state; compared with the pinned skill; Runtime final check; owner authorizes | [`E-improve.yaml`](../../parts/E-improve.yaml) |

If the budget's hard cap is hit first, Runtime stops the run and the interface writes a
`no_output` probe record. That record is the delivery.

## Write your own

1. Copy `project.yaml`. Change `name` and `input.goal`.
2. Write criteria you could check without the agent's help, one per Eval check at least, each
   with the record that proves it.
3. List only the tools the job needs. Give every `act` tool a contract with a read-back.
4. Pin the model and configuration. Set a timeout.
5. Put your rubric and its instruments under `protected_criteria`, and give them `write: none`.
6. Run `python tools/check_samples.py --strict path/to/project.yaml`.
