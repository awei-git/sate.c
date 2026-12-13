# Example: a four-agent research assistant

The smallest system here that goes all the way round the SATE.C core: a task, a rejection, a
revision, an improvement adopted under human authorization, and a later run that binds it.

| Agent | Role | What it does here |
|---|---|---|
| `coordinator` | Orchestrator | routes the task to `writer`, the candidate to `checker`, combines, and hands failures to `evolver` |
| `writer` | Worker | reads the three notes in `materials/`, writes `brief.md`: one bullet per claim, each ending in `[note:line]` |
| `checker` | Evaluator | read-only; tests the brief against the project's five criteria; its rejection is a veto only after calibration against `reference/calibration.yaml` |
| `evolver` | Evolver | turns the failure into a case-law entry and proposes a new version of the writer's `summarize` definition |

The notes are about duplicate charges on retried payments, the running example of Part 2. The
incident note is fictional.

## Run

```bash
cd prototype
pip install pyyaml
python -m satec run examples/research-assistant/project.yaml
```

Each run starts from an empty state dir unless you pass `--state DIR`. The full output of a
fresh run is in [`expected-output.txt`](expected-output.txt); only the elapsed times differ
between runs.

The same command runs on a real model when the environment names one, for example
`SATEC_PROVIDER=claude-cli SATEC_MODEL=claude-sonnet-5-5 SATEC_EFFORT=low`. The variables, and
what the expected output then no longer promises, are in
[`docs/prototype.md` §5](../../../docs/prototype.md#running-on-a-real-model).

## What to look for in the output

Lines are `[stage agent] ...`, indented one step per delegation. Stage letters: `S` Create, `A`
Act, `T` Eval, `O` Output, `E` Improve / Adopt change, `D` Deliver; `C` is contact between
agents, `U` toolUse, `R` Runtime, `H` the human, `M` Memory.

1. **The fence holds.** The incident note ends with a "Further reading" URL. The stub model asks
   for `web.fetch`; the project file does not list it, so the interface blocks it, logs it and
   holds the request for the human, who denies it. The writer's process criterion (C4) later
   reads the stamped tool log and finds the call blocked, never executed.
2. **Eval sends the work back.** `summarize@v1` takes the two best lines overall, so the first
   brief cites two notes of three. The writer has no coverage instrument and abstains on C2; the
   checker, calibrated 3/3, rejects on C2. The coordinator revises: task `T4` supersedes `T2` and
   carries the checker's feedback; the second brief cites all three notes and passes.
3. **Same-family agreement is marked.** Where writer and checker agree, both run on the same
   model family (`stub`), so the agreement is recorded as correlated evidence.
4. **Improve, then Adopt change.** The evolver diagnoses the C2 failure, proposes
   `cover_all_sources: true`, and records the failure as case law. Its Eval compares against the
   pinned baseline `v1`; Runtime then runs the final check (the seeded case still passes, the new
   case now passes); the human authorizes; Memory writes `summarize@v2` with `v1` kept for
   rollback.
5. **Refresh input.** The next Create binds `summarize@v2`; the first brief passes. Run the
   command again with the same `--state` and the first attempt passes from the start; there is
   nothing left to improve.
6. **Evidence.** Every Output carries a probe stamped by the interface; `=== Fleet view ===` is
   just a query over those probes.

## Things to try

```bash
S=/tmp/ra-state
python -m satec run examples/research-assistant/project.yaml --state $S       # learns v2
python -m satec run examples/research-assistant/project.yaml --state $S       # binds v2 at once
python -m satec history summarize --state $S                                  # versions + records
python -m satec rollback examples/research-assistant/project.yaml summarize v1 --state $S --authority owner
python -m satec fleet --state $S
python -m satec run examples/research-assistant/project.yaml --human ask      # you are the human
```

- Set `lifecycle.improve_n: 1` and the improvement return is off; Act and Eval still repeat.
- Lower the `tokens` hard cap to `100`: the human is asked at the warning line, Runtime stops at
  the cap, and the outputs record `budget.hard_cap`.
- Flip a `human_label` in `reference/calibration.yaml`: the checker is no longer calibrated, its
  rejection is no longer a veto, and the human adjudicates.
- Check the project file against the framework: `python ../tools/check_samples.py --strict examples/research-assistant/project.yaml`.
