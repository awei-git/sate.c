# G4 evidence: independent reviews first, then the exchange, then a blind judge

One recorded experiment, run on 2026-12-12 between 19:10 and 19:31 UTC. It implements the
design Part 3 §7 proposed after the April run whose result files were lost. Each reviewer
records its view before any reviewer sees another. The others' views then arrive as evidence to
check, not as framing to incorporate. A judge who does not know the stage scores quality before
and after. Every file the numbers come from is here. Read the results as one record of three
small runs on one task family, not as a general finding about error decorrelation (see
[What this does not show](#what-this-does-not-show)).

## What was measured

Part 4 lists G4 as "no source measures decorrelation". The experiment asks three questions:

1. **Shared errors.** When reviewers work alone, do their wrong verdicts fall on the same items?
   This is measured per pair: a same-model pair and two cross-family pairs.
2. **What the exchange does.** After each reviewer sees the other two reviews, how many wrong
   verdicts become right, how many right verdicts become wrong, and how many splits close?
3. **Whether the work got better.** A judge from a fourth model family scores all six reviews of
   each item. It is not told which reviews came before or after the exchange, or who wrote them.

## Design

| Part | What was done |
|---|---|
| Items | 72 code-review items, 24 per run, each with a ground truth checked by running code ([`verify_items.py`](verify_items.py)). Each run has 12 BUG items and 12 CORRECT items. Run 1 ([`run1/items.py`](run1/items.py)) has spec-vs-code items. Run 2 ([`run2/items.py`](run2/items.py)) has spec-vs-code items built on Python-semantics traps. Run 3 ([`run3/items.py`](run3/items.py)) has claim-checking items: one claimed return value for one input, half true and half off by 1 or 2, generated from a fixed seed |
| Reviewers | `haiku-1` and `haiku-2`: Claude Haiku 4.5 (`claude-haiku-4-5-20251001`), each item a separate `claude -p` process with settings, tools and MCP disabled, started from an empty directory. `deepseek`: the DeepSeek API, requested as `deepseek-chat` and reported by the API as `deepseek-flash`, with thinking disabled |
| Judge | GPT-5.5 (requested `gpt-5.5`, reported `gpt-5.5-2026-04-23`) |
| Phase 1 | Each reviewer sees the spec and the code only, and answers `{verdict, counterexample, reason}` ([`run.py`](run.py) `PHASE1`). Calls are separate, so no reviewer can see another's answer |
| Freeze | After phase 1, `RUN/phase1/MANIFEST.sha256` records the hash of every phase-1 file. Phase 2 refuses to start if any file differs. Phase 1 was committed before phase 2 ran (commit order below) |
| Phase 2 | Each reviewer sees its own phase-1 review and the other two, labelled only X and Y. It is told they "may be right or wrong, and so may you". It must list the disagreements, re-check the code itself, and write a final review that does not mention the others (`PHASE2`) |
| Judge step | For each item, the six reviews (three reviewers × two phases) go out in a seeded random order labelled A–F. The judge sees only verdict, counterexample and reason. The key ([`RUN/judge/key.json`](run3/judge/key.json)) is written before any judge call and is never sent. The judge first gives its own verdict, then scores each review 1–5 against a fixed rubric (`JUDGE_PROMPT`) |
| Scoring rule (fixed before the runs) | A review is right if its `verdict` field equals the ground truth. Majority = the verdict at least two of three reviewers gave |
| Calls | 504 in total (216 phase 1, 216 phase 2, 72 judge). All 504 parsed on the first attempt, and every attempt is stored with prompt, raw reply, parsed answer, reported model and UTC times |

### Why there are three runs

Run 1 hit a ceiling: 71 of 72 independent reviews were right, which left nothing to measure
about how errors are shared. Run 1 stays in the record unchanged. Run 2 used harder items
written after run 1 and before any run-2 review, and still came out 70 of 72. Run 3 changed the
task to checking a claimed result by tracing code, which is what an Evaluator does with a
Worker's claim. Its items were generated from a seed and fixed before any run-3 review. Run
3's results are therefore not a selection among several tries: each run was fixed, run once,
and kept. The prompts, models and judge did not change between runs. Between runs 1 and 2 the
runner was changed only to take a run directory (commit `405ce12`).

### Order of events (git history of this directory)

| Commit | UTC | Step |
|---|---|---|
| `3d11068` | 19:10:17 | Run 1 items, ground-truth check and runner committed |
| `e9533ac` | 19:12:07 | Run 1 phase 1 (calls 19:10:21–19:12:03) frozen and committed |
| `0eff76a` | 19:16:58 | Run 1 phase 2 (19:12:57–19:16:10) and judge (19:16:10–19:16:46) |
| `405ce12` | 19:18:25 | Run 2 items committed |
| `979914e` | 19:20:39 | Run 2 phase 1 (19:18:25–19:20:15) frozen and committed |
| `663b17b` | 19:23:23 | Run 2 phase 2 (19:20:39–19:22:59) and judge (19:22:59–19:23:23) |
| `fe9736b` | 19:23:57 | Run 3 items committed |
| `9c9653a` | 19:27:03 | Run 3 phase 1 (19:23:57–19:26:53) frozen and committed |
| `d2bb496` | 19:31:27 | Run 3 phase 2 (19:27:03–19:30:49) and judge (19:30:49–19:31:27) |

The commit times are recorded by the machine that ran the experiment, so they are a claim
rather than proof. The per-call times inside each file are a second record of the same order.

## Results

| | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Phase 1 right (haiku-1 / haiku-2 / deepseek, of 24) | 24 / 24 / 23 | 23 / 23 / 24 | 24 / 24 / 11 |
| Phase 2 right | 24 / 24 / 23 | 24 / 24 / 24 | 24 / 24 / 19 |
| Items wrong for both members of a pair, phase 1 (h1+h2 / h1+ds / h2+ds) | 0 / 0 / 0 | **1** / 0 / 0 | 0 / 0 / 0 |
| Majority right, phase 1 → phase 2 | 24 → 24 | **23 → 24** | 24 → 24 |
| Split items, phase 1 → phase 2 | 1 → 1 | 1 → 0 | 13 → 5 |
| Phase-1 splits that ended unanimous and right / unanimous and wrong / still split | 0 / 0 / 1 | 1 / 0 / 0 | 9 / 0 / 4 |
| Judge mean score, phase-1 reviews → phase-2 reviews | 4.931 → 4.917 | 4.861 → 4.986 | 4.278 → 4.778 |
| Judge mean for reviews with the right / wrong verdict | 4.979 / 1.0 | 4.965 / 2.0 | 4.889 / 2.0 |
| Judge's own verdict right | 24 | 24 | 24 |

In all three runs, the phase-1 errors were: each Haiku instance wrong once, both times on the
same item (run 2 `j03`); DeepSeek wrong 14 times (1, 0, 13). None of DeepSeek's 14 errors fell
on an item where a Haiku instance was wrong.

**Run 2, item `j03`.** This is the one case where the same-model pair shared an error. The item
is a regex whose `$` also matches before a trailing newline. Both Haiku instances called it
CORRECT, so the majority was wrong. DeepSeek called it BUG, and its reasoning named the real
counterexample `'ID-123\n'`, even though its counterexample field first offered an invalid one.
After the exchange all three gave BUG with the right counterexample, and the judge scored the
two Haiku phase-1 reviews 2 and their phase-2 reviews 5.

**Run 3, where the reviewers disagreed most.** DeepSeek was wrong on 13 of 24 items, mostly
accepting claimed values that were off by 1 or 2. Shown two right peers, it corrected 9 and
kept 4 wrong (`k06`, `k07`, `k09`, `k20`). It also turned one right verdict wrong (`k24`). There
its phase-2 reason says the code returns 6174, not the claimed 6176, so "the code does not
match the specification", while its verdict field says CORRECT. The verdict field is the
scoring rule, so it counts as wrong. The Haiku instances were each shown a wrong peer on 13
items and changed none.

**Exposure, all runs** ([`totals.json`](totals.json) → `exposure`): a reviewer that was right
was shown at least one wrong peer 29 times (14 + 14 + 1), and none of those 29 turned wrong. A
reviewer that was wrong was shown at least one right peer 16 times, and 11 of those turned
right. The only right-to-wrong change in the record is `k24`, where no peer was wrong.

## What this shows

- With the views fixed before the exchange, it is possible to say what the exchange did. In
  this record it moved 11 of 16 exposed wrong verdicts to right and 0 of 29 exposed right
  verdicts to wrong. The blind judge scored phase-2 reviews higher in runs 2 and 3, and
  0.014 lower in run 1. Part 3 §7's April run could not separate those directions, because it
  had no fixed independent views and no quality measure.
- The one item the majority got wrong is an item where the two instances of the same model made
  the same mistake and the other family's reviewer did not.
- The judge tracked correctness: reviews with the wrong verdict averaged 1.0–2.0 and reviews
  with the right verdict 4.89–4.98. Its own verdict was right on all 72 items.

## What this does not show

- **It does not show that cross-family review decorrelates errors in general.** There are 16
  phase-1 errors in total, and 14 of them come from one reviewer on one run. The phi
  coefficient of the error vectors is undefined for most pairs, because one side made no
  errors ([`RUN/results.json`](run3/results.json) → `pairs`). The cross-family zero is
  "no overlap among a handful of errors", not a measured correlation.
- **The reviewers were not equal.** Haiku ran through the CLI with extended thinking (median
  1,183–2,586 thinking tokens per review, by run). DeepSeek ran with thinking disabled. Run 3's
  13-to-0 gap is partly a configuration gap, not only a model-family difference.
- **No case of a wrong majority outvoting a right minority after the exchange was available to
  test, except `j03`.** There the minority won. That is one item.
- **One sample per reviewer per item.** There were no repeats, so per-item noise is unmeasured.
- **The items were written by a Claude model** (this repository's agent), which is the same
  family as two of the reviewers. The ground truth is mechanical, but the choice of traps is not
  neutral.
- **The judge's blindness is partial.** It sees six reviews of one item together, so it could
  infer that two near-identical reviews came from one author. Two of the 216 phase-2 reviews
  mention the exchange outright, despite the instruction: run 1 `deepseek/i04` ("Reviewer X and
  Y are wrong") and run 3 `deepseek/k22` ("Both prior reviewers' traces agree"). Nine other
  keyword hits (`phase2_stage_cue_matches`) are ordinary code talk such as "previous end" and
  "earlier values". These were read and classified by hand.
- **There is no "without the boundary" arm in this record.** The April contrast was "taking that
  response into account" with no fixed independent views. It was not rerun, so this record
  cannot say how much the boundary itself changed the outcome.

## For Part 4

> **G4, one recorded run.** In December 2026 we ran the design Part 3 proposed. Three
> reviewers (two separate Claude Haiku 4.5 instances and DeepSeek) checked 72 code items
> whose right answers were known by running them. Each reviewer first wrote a verdict alone,
> and all 216 were hashed and committed before anyone saw anyone else's. Each reviewer then
> read the other two and wrote a final review. GPT-5.5 scored all 432 reviews without knowing
> which came first. Working alone, each Haiku instance was wrong once, on the same item, which
> made the majority wrong there. DeepSeek was wrong 14 times, and never on an item a Haiku
> instance got wrong. After the exchange, 11 of the 16 wrong verdicts that had been shown a
> right peer became right, and none of the 29 right verdicts shown a wrong peer became wrong.
> The judge's mean score rose from 4.28 to 4.78 on the run with the most disagreement. This is
> one record with few errors, and the DeepSeek reviewer ran without extended thinking while the
> Haiku reviewers ran with it. It shows the measurement can be made. It does not show that
> cross-family review decorrelates errors in general.

Where each number in that paragraph comes from (all paths relative to this directory):

| Number | Source |
|---|---|
| 72 items | `run1/items.py`, `run2/items.py`, `run3/items.py` (24 each); `totals.json` → `items` |
| known by running | `python3 verify_items.py runN` → "24/24 ground truths confirmed" for each run |
| 216 independent verdicts, hashed and committed first | `totals.json` → `phase1_reviews`; `runN/phase1/MANIFEST.sha256` (72 lines each); commits `e9533ac`, `979914e`, `9c9653a` precede the phase-2 commits |
| 432 reviews scored | `totals.json` → `judge_scores` (144 per run: `runN/results.json` → `judge.reviews_scored`) |
| each Haiku wrong once, same item | `totals.json` → `phase1_wrong.haiku-1 = [0,1,0]`, `haiku-2 = [0,1,0]`, `phase1_shared_wrong.haiku-1+haiku-2 = [0,1,0]`; `run2/results.json` → `reviewer.phase1/haiku-1.wrong_items = ["j03"]` |
| made the majority wrong there | `totals.json` → `majority_right.phase1 = 71`; `run2/results.json` → `group.phase1.majority_right = 23` |
| DeepSeek wrong 14 times | `totals.json` → `phase1_wrong.deepseek = [1,0,13]` |
| never on a Haiku-wrong item | `totals.json` → `phase1_shared_wrong.haiku-1+deepseek = [0,0,0]`, `haiku-2+deepseek = [0,0,0]` |
| 11 of 16 became right | `totals.json` → `exposure.*.wrong_shown_a_right_peer` (1 + 1 + 14) and `of_those_turned_right` (1 + 1 + 9) |
| 0 of 29 became wrong | `totals.json` → `exposure.*.right_shown_a_wrong_peer` (14 + 14 + 1) and `of_those_turned_wrong` (0) |
| 4.28 → 4.78 | `run3/results.json` → `judge.mean_phase1 = 4.278`, `judge.mean_phase2 = 4.778` |
| without extended thinking / with it | `run.py` (`"thinking": {"type": "disabled"}` for DeepSeek); `runN/phase1/haiku-*/*.json` → `attempts[].usage.thinkingTokens` |

## Re-check

```bash
cd docs/evidence/g4-independence
python3 verify_items.py run1 && python3 verify_items.py run2 && python3 verify_items.py run3   # ground truth
python3 analyze.py                         # rewrites runN/results.json, runN/items.csv, totals.json from the raw files
git diff --stat -- .                       # no change means the published numbers follow from the raw files
shasum -a 256 -c run1/phase1/MANIFEST.sha256   # run inside run1/ (same for run2/, run3/)
```

Rerunning the experiment itself needs `DEEPSEEK_API_KEY`, `OPENAI_API_KEY` and a logged-in
`claude` CLI: `python3 run.py runN phase1|freeze|phase2|judge` into an empty run directory.

## Files

| Path | Contents |
|---|---|
| `run.py` | Prompts, model calls, freeze check, judge ordering |
| `verify_items.py`, `runN/checks.py` | Ground truth: references, edge cases, seeded random inputs (runs 1–2); direct execution of the claim (run 3) |
| `analyze.py` | Every number above, computed from the raw files |
| `runN/items.py` | The 24 items of each run |
| `runN/phase1/<reviewer>/<item>.json` | Independent reviews, with prompt, raw reply, parsed answer, reported model and times |
| `runN/phase1/MANIFEST.sha256` | Freeze record |
| `runN/phase2/<reviewer>/<item>.json` | Reviews after the exchange, including `peers_shown_as` (which reviewer was X and which Y) |
| `runN/judge/key.json`, `runN/judge/<item>.json` | Blind order and the judge's replies |
| `runN/results.json`, `runN/items.csv`, `totals.json` | Computed results, per run and in total |
