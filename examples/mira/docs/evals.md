# Evaluation-first design

Generating output is cheap for an agent system; knowing whether the output is right is the scarce part. Mira treats evaluation as the definition of each pipeline's quality bar. A pipeline is not considered built until it has a harness, and a change to a prompt, workflow or model is judged by that harness, not by the agent that made it.

## Harnesses

One harness per kind of artifact, all in one repository and all implementing one contract:

| Harness | Artifact |
|---|---|
| InkEval | Long-form writing and fiction |
| LightEval | Photographs |
| PubEval | Published content, including deterministic pre-publication gates |
| SignalEval | Technical blog posts |
| FrameEval | Technical videos |
| StratEval | Investment strategies (adapter over the research platform's reports) |
| AgentEval | Agent deliverables on GitHub issues |

A registry records each harness's entry point, status (`running`, `intermittent`, `uncalibrated`, `code_only`) and data class (`public`, `mixed`, `private`). Contract CI fails if the registry and the directory tree disagree.

## The verdict contract

Input: one artifact, by path or URI, with its content hash.

Output: a verdict that conforms to [`evals/schema/verdict.schema.json`](../evals/schema/verdict.schema.json).

- **Per-criterion verdicts:** `pass`, `fail`, `partial` or `not_evaluated`, each with the criterion's rubric version.
- **Evidence:** a verbatim quote plus a locator (paragraph or line for text, timecode for video, region for an image, test name for a strategy).
- **Directive:** `action`, `target`, `instruction`, written so the producing agent can execute it without interpretation.
- **Set membership:** each criterion belongs to `must_fix`, `no_regression` or `new`.
- **Overall:** `pass`, `revise`, `kill_recommended` or `incomplete`.
- **Meta:** harness name and version, artifact hash, rubric version, judge model and version.

There is deliberately no score field. A score invites averaging, and averaging lets a gain on one criterion cover a regression on another.

### Partial runs

A harness may run only part of its criteria, for example the deterministic layer while its judge is still being calibrated. Criteria it did not run are `not_evaluated`, and the verdict carries `coverage: {evaluated, not_evaluated, reason}`. The schema forbids `overall: pass` when any criterion is `not_evaluated`: a hard defect in the evaluated layer gives `revise`, otherwise the result is `incomplete`. Like a skipped test, it is reported and never counted as passed.

## The loop rule

A revision round is complete if and only if:

- every criterion in the must-fix set passes (FAIL_TO_PASS), and
- every criterion in the no-regression set still passes (PASS_TO_PASS).

This is the same acceptance shape as a bug-fix benchmark: fix what was broken without breaking what worked.

[`evals/contract/loop_rule.py`](../evals/contract/loop_rule.py) computes the rule for one verdict and reports the blocking criteria of each set:

- **Only `pass` counts.** A `partial` or `not_evaluated` criterion in either set blocks the round, the same as `fail`.
- **`new` criteria are outside the rule.** One that does not pass is listed as open and does not block this round; the next round's must-fix set is drawn from it.
- **A criterion without a set is never guessed into one.** The schema makes `set` optional. Such criteria are listed separately; one that does not pass leaves the outcome `undetermined`, unless a criterion in one of the two sets already blocks.
- **Empty sets are flagged.** When both sets are empty the rule holds vacuously (a first-round verdict, for example) and the result says so.

Round completion says only that the two sets hold. Whether the artifact is accepted is the verdict's `overall`. The contract check ties the two together in one direction: a verdict whose `overall` is `pass` while a must-fix or no-regression criterion has not passed is rejected. Building the two sets from the previous round's verdict is each harness's job; this repository has no loop driver.

## Judges and calibration

- A language-model judge may gate output only after passing a meta-evaluation against human-labelled cases for that harness. The result is stored with the harness.
- The runner enforces the gate side mechanically: a spec of kind `llm_judge` cannot run in gate mode.
- Deterministic checks gate from day one; judged criteria join the gate once their judge is calibrated. Two examples that run daily: the pre-publication gates (privacy and package checks) are themselves tested against known-good and known-bad texts, and the agent-output harness flags GitHub issues marked delivered that carry no delivery evidence or were sent back.

## Caching and receipts

- Every cache or reuse key includes the artifact content hash, so the same ID with changed content is judged again.
- Each run writes a content-addressed, write-once receipt. The runner never looks up an earlier receipt to skip a run: every `run` executes. The receipt holds the run's start and finish times to the second, so running the same evaluation again on the same code and data gives a second receipt. Repeat runs of an unchanged version are what the A/A test in the reporting tiers below is made of, and part of what a run depends on (recorded inputs, the judge and its prompt hash, live data) is only known once it has run.
- The one case where two runs share a receipt is byte identity: a document equal in every field, times included (two identical runs that start and finish within the same second), is the same file, written once and indexed once. A receipt file whose bytes no longer match its name is rejected.
- The runner records missing prerequisites (a model, network access, a production checkout) as `not_evaluated`, never as a pass.
- `compare` reports per-criterion deltas and per-case flips between two runs; `baseline` pins a run as the reference for later comparisons.

## Reporting tiers

Evaluation runs are noisy, especially with model judges. Any reported comparison between versions carries a tier label; an unlabelled number is read as tier 0.

| Tier | Label | Condition |
|---|---|---|
| 0 | Single run | Each version evaluated once, or no A/A test |
| 1 | Beyond noise band | At least two runs per version, A/A tested, gain larger than the noise band |
| 2 | Paired confirmed | Tier 1 plus per-case stable repairs and regressions that pass the paired rule below |
| 3 | Held-out confirmed | Reproduced on a sealed set used only once |

Decisions to adopt, merge or select need tier 1. Automatically proposed changes need tier 2. Every report states, under its results table, the unit count, runs per version, the A/A flip rate and the tier.

## Paired acceptance for self-improvement proposals

The system can propose changes to its own prompts and skills. Such a proposal is accepted only through a paired comparison against the incumbent on the same cases ([`evals/acceptance/`](../evals/acceptance/)):

- Every run is booked in an append-only ledger, one row per case per run, so per-case results survive and any summary is a view over the ledger.
- The incumbent is evaluated 4 times and labels each case `stable_pass`, `stable_fail` or `fragile`. Each candidate is evaluated twice.
- A **stable repair** is a case the incumbent fails in all four runs and the candidate passes in both; a **stable regression** is the mirror. Fragile cases are excluded; cases where the candidate's two runs disagree are unresolved.
- **N0** measures the noise of an unchanged system: the incumbent's runs 1–2 play parent and runs 3–4 play child under the same rule, and N0 is the larger of the repairs and regressions found.
- Acceptance needs all four conditions:
  1. `R - G >= max(N0 + 1, 2)`, with R repairs and G regressions;
  2. `G <= 1`, counting unresolved cases that fail a tie-break run; more regressions send the candidate to a repair round;
  3. the mean error improves with a 90% paired-bootstrap interval above zero and by more than the A/A band;
  4. no subgroup has two or more regressions, and the deterministic checks pass.
- A condition that was not evaluated blocks acceptance (`incomplete`). A third tie-break run is spent only when R and G alone would already pass.
- The loop stops after six steps, or when two consecutive candidates show no more repairs than the noise (`R <= N0`).
- McNemar's test is reported for reference and does not decide.

The rule is deliberately conservative: a proposal that cannot show more stable repairs than the incumbent's own noise is rejected even when its average looks better.

## Production evidence

The operating standard for the whole system: production completion requires the source revision, the production execution, the artifact and the delivery receipt, bound together. A local sample, a successful build or a dispatched command is reported as what it is, never as completion.
