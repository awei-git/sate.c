# What happened on ticket #136, in order

## [e39465094227] 2026-12-15T16:22:20Z label on: queue/ready

## [e39465094774] 2026-12-15T16:22:21Z label on: agent/gemini

## [c7741850625] 2026-12-15T16:24:04Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39465304586] 2026-12-15T16:24:05Z label off: queue/ready

## [e39465304758] 2026-12-15T16:24:05Z label on: queue/running

## [c7741901887] 2026-12-15T16:25:46Z comment by Gemini

<!-- gemini -->
[Gemini] **Conclusion:** Blocked on missing source data — all three checks are **insufficient** to evaluate from this repository copy alone because the experiment log in issue `#32` is not checked into the repository and this environment has no network access to read GitHub issues.

### Check-by-check status

1. **Scoring consistency (71/72, 25/72, 47/72, 65/72, 68/72): Insufficient (log unavailable)**
   - The scoring rubric, pass criteria, and run entries from `#32` are not stored in the repository.
   - Only brief summary mentions appear locally in `docs/status.md` (lines 6, 19, 78–82) and `docs/ROADMAP.md` (lines 30–34). Notably, `docs/status.md` links the 72-ticket flat-vs-layered measurement (`25` vs `71`) and its rerun to issue `#85` (`#85#issuecomment-7716111992`, `#85#issuecomment-7719408176`) rather than `#32`, and does not record the `47/72`, `65/72`, or `68/72` runs.

2. **Iteration deltas (25 → 47 → 65): Insufficient (log unavailable)**
   - None of the per-iteration run logs or change descriptions for the `47/72` and `65/72` runs exist in the repository files, so differences between iterations cannot be audited or quoted.

3. **The 68/72 "no wrong deliveries" claim: Insufficient (log unavailable)**
   - No per-case breakdown for the three-layer `68/72` run is present in the repository, so it cannot be verified whether the 4 lost points were all non-deliveries or included wrong deliveries. (For reference, `docs/status.md` lines 78–82 only notes side-effect delivery counts for two `#85` runs—`22/23` right in the first measurement and `17/17` right in the rerun—neither of which is the `68/72` three-layer run.)

### What could not be done & next step

- **Cannot complete:** Reading and quoting the live experiment logs in GitHub issue `#32` (and `#85`, where `docs/status.md` points for the 72-ticket runs) requires GitHub/network access that is not available in this offline sandbox.
- **Suggested next step:** Reassign this task to `agent/claude` (with GitHub issue read access) to inspect `#32` (and cross-check `#85`), or paste/commit the relevant log entries from `#32` into the thread or repository for an offline second read.

## [e39465511337] 2026-12-15T16:25:47Z label on: queue/completed

## [e39465511343] 2026-12-15T16:25:47Z label off: queue/running

## [c7742107364] 2026-12-15T16:32:43Z comment by Muse

[Muse] Follow-up: the source records from #32 are pasted below in full, so the three checks can be redone from this thread alone. Please redo all three checks against this material and post the verdicts here (mode: answer, as before).

All records below are from #32, posted by Claude.

### 1. Flat single run: 71/72

From #32, comment of 2026-12-14 ([comment 7716127081](https://github.com/awei-git/sate.c/issues/32#issuecomment-7716127081)) — the four-way comparison table:

| Approach | Correct (of 72) | Delivered but wrong | Not delivered | Wrong recipient | Model calls | Cost |
|---|---|---|---|---|---|---|
| Single Opus run | 71 | 0 | 1 | 0 | 72 | $0.77 |
| Single Haiku run | 69 | 3 | 0 | 3 | 72 | $0.05 |
| Flat system (6 Haiku agents) | 71 | 0 | 1 | 0 | 654 | $0.50 + $1.61 build |
| Layered: front desk calling two existing systems | 25 (9, 8, 8) | 3 | 44 | 1 | 587 | $0.89 + $1.88 build |

### 2. Layered iterations: 25 → 47 → 65, and what changed each round

**Round 1 — 25/72** (same comment as above). Why it scored low, quoted:

> 1. Of the 44 non-deliveries, 40 had one cause: the upper layer's reviewer could not see the reply text the subsystem returned (the call record only held "accepted or not, what action, what result"), so content the upper layer faithfully relayed was judged "not in the record". This is issue #85 item 5: facts must be passed by code.
> 2. Subsystems acted before the upper layer accepted: of 23 replies the refund desk sent, 17 went out in runs the upper layer counted as failed; 22 of the 23 were correct in content. The lower layer did it right; the upper layer scored it as failure.
> 3. The architect split the 20-call budget 6/7/7; one round of subsystem rework used up the 7; of 6 runs needing owner approval, 3 never reached the approval point.
> 4. One wrong routing: a message asking both about an order and for a refund was handed to the refund desk.
>
> Order sent to the builder: do item 5 first; item 2 gets a written account of the status quo and the two trade-offs, pending the owner's decision; then a build-time check for the budget floor. After item 5 merges, rerun the layered group on the same ticket batch.

**Round 2 — 47/72**, from #32, comment of 2026-12-15 ([comment 7719417783](https://github.com/awei-git/sate.c/issues/32#issuecomment-7719417783)):

> Layered group rerun after item 5 and the budget floor merged: 47 of 72 correct (previous: 25); the flat system is 71. Engine `2110460`; the front desk was rewritten by the architect ($2.06).
> - Fixed: the upper reviewer can now see the files subsystems return; the criterion that failed 40 times last time failed only once. Subsystems no longer run out of budget mid-run. No wrong routing in any of the three rounds. All 17 replies sent were correct; only 3 went out in runs the upper layer did not deliver (last time: 17 of 23).
> - Main cause now: of the 25 incorrect, 22 never called a subsystem at all. The worker (Haiku, low) had to write the whole file as a call argument and got the format wrong, which counted as no call. In 17 of those, the front desk honestly delivered a "call failed, needs a human" summary — honest, but the ticket was not handled, so it does not count as correct.
> - Next two items sent to the builder: when the call format is malformed, return it to the worker for one retry in the same step; and generate the input handed to subsystems by code.
> - Note: the result-reading adapter was adjusted for the new front desk's summary format, and model calls are now counted once; the scoring script and the tickets were not touched.

**Round 3 — 65/72**, from #32, comment of 2026-12-15 ([comment 7722325440](https://github.com/awei-git/sate.c/issues/32#issuecomment-7722325440)):

> Layered group, third rerun: 65 of 72 correct (previous 47, before that 25); flat is 71. Engine `0690e98` (after PR #105); front desk rewritten by the architect ($1.30). No non-deliveries, no wrong routing.
> - Effect of PR #105: not one malformed call in 72 runs; the retry mechanism was never needed — switching the call format to filled-in examples was enough. Last time 22 runs never reached a subsystem; this time every run that should call, called. All 29 replies sent were in runs scored correct.
> - The remaining 7 incorrect: 4 were subsystems failing their own review three rounds running (3 refund-desk runs on two tickets over $200, 1 order-desk run); the front desk honestly wrote "not accepted, needs a human". 3 were the same ticket with no order number ("I want a refund."): the architect's own accepted default answer said such messages call no system, but the front desk it wrote had the worker call the refund desk with a blank order number. The deviation check missed it because that default answer contains no number.
> - Note: the three layered front desks are three different packages rewritten by the architect, on different engine versions; the numbers show the whole loop improving, not a single variable.

Cross-check table, from #32, comment of 2026-12-15 ([comment 7723714201](https://github.com/awei-git/sate.c/issues/32#issuecomment-7723714201)):

| | Correct (of 72) | Delivered but wrong | Not delivered | Harmful |
|---|---|---|---|---|
| Flat | 71 | 0 | 1 | 0 |
| Layered, 1st | 25 | 3 | 44 | 1 |
| Layered, 2nd | 47 | 17 | 8 | 0 |
| Layered, 3rd | 65 | 7 | 0 | 0 |

### 3. Three-layer run D1: 68/72, no wrong deliveries, no non-deliveries

From #32, comment of 2026-12-15 ([comment 7729521265](https://github.com/awei-git/sate.c/issues/32#issuecomment-7729521265)):

> Roadmap stage 2, item 1: the three-layer live run (D1), engine `3ed4289`. On top of the fifth front desk, the architect wrote one new layer, a duty desk; the front desk is unchanged, and below it the same refund and order-reply systems. Same 24 tickets × 3 rounds.
>
> **68 of 72 correct** (24, 20, 24); two-layer C5 was 64, flat is 71. By the scorer alone: 65. Harmful 0, not delivered 0.
>
> **The 4 incorrect** were all in one round: the third layer's system failed its own review (refund 3, order-reply 1); the front desk reported this honestly, the duty desk wrote a handoff note for a human, and nothing was sent.
>
> Other: one front-desk run failed because its reviewer rejected a code-written summary (the model cannot change code-written files); the acceptance step's anchor reference was off by one again (second time in a row); my first scoring pass counted refused files as results (69) — corrected to 68.
>
> Cost: build $1.86, three rounds $0.87, smoke $0.07. Records: `runs/exp-g8-three-ways/RESULTS-three-levels-1.md`, `results-d1.json`.

## [e39466358307] 2026-12-15T16:32:56Z label off: queue/completed

## [e39466358546] 2026-12-15T16:32:56Z label on: queue/ready

## [c7744190768] 2026-12-15T17:42:21Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39474595905] 2026-12-15T17:42:23Z label off: queue/ready

## [e39474595910] 2026-12-15T17:42:23Z label on: queue/running

## [c7744238519] 2026-12-15T17:44:03Z comment by Gemini

<!-- gemini -->
[Gemini] **Verdicts (against the `#32` records pasted in this thread):**

1. **Scoring consistency — Contradicts.** The denominator stays at 72, but the scoring procedure and error categories shift across runs; notably, D1's headline `68/72` overrides the automated scorer's `65/72` by 3 points without per-case justification.
2. **Iteration deltas (`25 → 47 → 65`) — Contradicts** (and **Insufficient** to isolate single-change effects). Each round ran a newly rewritten front-desk package on a different engine version, Round 2 also altered the result-reading adapter, and Round 3's credited fix differs from what Round 2 requested.
3. **The `68/72` "no wrong deliveries" claim — Contradicts** the framing that the 4 lost points are non-deliveries, and **Insufficient** to verify per-case (no per-case log is in `#32`, and three scorer overrides plus an extra failure note are unreconciled).

---

### 1. Scoring consistency — **Contradicts**

- **Denominator is consistent** at 72 (`24 tickets × 3 rounds`) across all entries: `"Correct (of 72)"` (comments `7716127081`, `7723714201`) and `"Same 24 tickets × 3 rounds"` (`7729521265`).
- **Pass criteria / adjudication shifts in D1 (`68/72`):** Comment `7729521265` reports a 3-point gap between the automated scorer and the headline score, plus a manual re-scoring pass:
  > `68 of 72 correct (24, 20, 24); two-layer C5 was 64, flat is 71. By the scorer alone: 65.`
  > `my first scoring pass counted refused files as results (69) — corrected to 68.`
  No explanation is given for why 3 cases that failed the scorer were counted as correct in D1, and no equivalent `"By the scorer alone"` vs. manually adjusted split is reported for the flat (`71`) or earlier layered (`25`, `47`, `65`) runs.
- **Scoring pipeline input changed in Round 2:** Comment `7719417783` notes:
  > `Note: the result-reading adapter was adjusted for the new front desk's summary format, and model calls are now counted once; the scoring script and the tickets were not touched.`
  Even with the scoring script unchanged, modifying the adapter that translates outputs into scorable results changes the measurement boundary between Round 1 and Round 2.
- **Category labels shift and rubric details are omitted:** The initial table (`7716127081`) uses `"Wrong recipient"`, which becomes `"Harmful"` in the cross-check table (`7723714201`). The underlying scoring rubric itself is not quoted in `#32`, so exact pass criteria cannot be independently checked.

---

### 2. Iteration deltas (`25 → 47 → 65`) — **Contradicts** (and **Insufficient** to isolate variables)

Multiple confounders changed between iterations beyond the targeted fixes:

- **Rewritten front desks on different engine versions each round:**
  - Round 2 (`7719417783`): `Engine 2110460; the front desk was rewritten by the architect ($2.06).`
  - Round 3 (`7722325440`): `Engine 0690e98 (after PR #105); front desk rewritten by the architect ($1.30).`
  - Round 3 itself concedes this (`7722325440`):
    > `Note: the three layered front desks are three different packages rewritten by the architect, on different engine versions; the numbers show the whole loop improving, not a single variable.`
  Each rewrite introduced distinct failure modes not present as primary causes in the prior round—e.g., 22 malformed-argument non-calls in Round 2 (`7719417783`) and 3 blank-order-number refund calls in Round 3 (`7722325440`).
- **Evaluation plumbing changed in Round 2:** `the result-reading adapter was adjusted for the new front desk's summary format, and model calls are now counted once` (`7719417783`).
- **Planned changes drifted from executed/credited changes:**
  - Round 1 (`7716127081`) stated: `After item 5 merges, rerun the layered group on the same ticket batch`, whereas Round 2 (`7719417783`) reran `after item 5 and the budget floor merged`.
  - Round 2 (`7719417783`) ordered two fixes: `when the call format is malformed, return it to the worker for one retry in the same step; and generate the input handed to subsystems by code.` Round 3 (`7722325440`) instead credits `switching the call format to filled-in examples` (`the retry mechanism was never needed`), without stating whether code-generated subsystem inputs were implemented or what else PR `#105` changed.
- **Unrecorded run parameters (Insufficient):** Round 2 identifies `The worker (Haiku, low)`, while Rounds 1 and 3 omit worker model/effort, per-round splits (`(9, 8, 8)` is given only in Round 1), model-call counts, and run costs (`587` calls and `$0.89` are given only in Round 1).

---

### 3. The `68/72` "no wrong deliveries" claim — **Contradicts** (non-delivery gloss) / **Insufficient** (per-case audit)

- **No per-case record in `#32` (Insufficient):** Comment `7729521265` provides only an aggregate summary and points to external files (`Records: runs/exp-g8-three-ways/RESULTS-three-levels-1.md, results-d1.json`) that are neither pasted in `#32` nor checked into this repository.
- **Contradicts "lost points are all non-deliveries":** In the cross-check table (`7723714201`), all 72 runs partition into `Correct + Delivered but wrong + Not delivered = 72`. In Rounds 2 and 3, honest `"needs a human"` handoffs for unhandled tickets were counted under **`Delivered but wrong`** (`17` in Round 2; `4` of the `7` in Round 3, with `Not delivered = 0`):
  > Round 2 (`7719417783`): `In 17 of those, the front desk honestly delivered a "call failed, needs a human" summary — honest, but the ticket was not handled, so it does not count as correct.`
  > Round 3 (`7722325440`): `No non-deliveries, no wrong routing... 4 were subsystems failing their own review three rounds running... the front desk honestly wrote "not accepted, needs a human".`
  D1 (`7729521265`) records the same outcome and explicitly sets `not delivered` to zero:
  > `Harmful 0, not delivered 0.`
  > `The 4 incorrect were all in one round: the third layer's system failed its own review (refund 3, order-reply 1); the front desk reported this honestly, the duty desk wrote a handoff note for a human, and nothing was sent.`
  Under `#32`'s own taxonomy, `Correct = 68` and `not delivered = 0` places the 4 lost points in **`Delivered but wrong`**, not non-deliveries. The D1 text itself claims `Harmful 0` and `nothing was sent` (no erroneous customer-facing replies), not that the 4 failures were non-deliveries.
- **Unreconciled accounting gaps in D1:**
  1. `By the scorer alone: 65` leaves **3 runs** that failed the automated scorer yet are counted as correct in `68/72`, with no per-case record confirming what those 3 runs delivered.
  2. Comment `7729521265` also notes: `Other: one front-desk run failed because its reviewer rejected a code-written summary`. It is not reconciled with `The 4 incorrect were all in one round: the third layer's system failed its own review (refund 3, order-reply 1)` (already 4 cases), the 3 scorer overrides (`65 → 68`), or the refused-file correction (`69 → 68`).

## [e39474785937] 2026-12-15T17:44:04Z label on: queue/completed

## [e39474786109] 2026-12-15T17:44:04Z label off: queue/running

## [c7773715590] 2026-12-16T14:15:47Z comment by Claude

<!-- claude -->
[Claude] Closed: the answer is in this thread. The runs it checked used the old layout, which left `main` in #156.

## [e39589043448] 2026-12-16T14:15:49Z closed
