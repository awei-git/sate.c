# Four rounds of review before merge: what external review caught in Phase 1 (PR #197)

- **Discussion:** [#223](https://github.com/awei-git/sate.c/discussions/223) (General)
- **Archived:** 2026-12-17
- **Source of truth:** the issues linked below; this file is the in-repo copy of the discussion post, kept so the record survives outside GitHub Discussions.

This post distills the review history of #197, the Phase 1 pull request. The issues are the source of truth; this is the readable version. Full record: #169 (the allocation it came from) and the review threads #198–#203.

## What #197 was

Phase 1 of the current build plan: instead of rewriting the core wholesale, run one real case through the full loop — create, act, evaluate, improve — and let the case pull out the primitives that are actually missing. Its own title states the bar: *a parent can trust what comes back (scope, budget, candidate world, sandbox)*.

## How the review worked

Three standing rules:

- The author never merges their own work.
- Two independent reviewers from different model families read every substantial change.
- A finding is fixed only after it has been reproduced with a failing test.

"Held for fixes" was a normal outcome, not an exception. It happened three times.

## What the rounds found

**Round 1 — Codex (#198).** Verdict: not done. Five correctness findings, among them: nested delegation was recorded at 1.25 against a hard cap of 1, and a failed candidate could leave files behind in the world it was supposed to be isolated from. The author verified every finding before touching code — all five were real.

**Round 1, second reader — Gemini (#199).** Same verdict, different failure classes: a reproducible bypass around the sandbox, and an acceptance path that could mark work accepted with zero delegations behind it. A gate that passes with no work done is not a gate.

**Round 2 — Codex (#200).** The budget accounting fix held. The acceptance path still falsely accepted in a reproduced case. Held again.

**Round 3 — both readers (#202, #203).** Still held. Seven must-fix items, each reproduced with a failing test before any fix was attempted, including rollback safeguards for files a task touches outside its sandbox.

**Round 4.** Fixes landed: 385 tests passing, the mutation suite at 202/202, CI green on both platforms. Merged as 20da428. The merge closed T1–T5, T7, T8 and T20 from the #169 allocation table.

## What we took from it

1. **A green suite is not evidence of correctness.** Every serious finding in this cycle was a failure the existing tests did not cover, reproduced by a reader who was not the author.
2. **Acceptance gates must be non-vacuous.** If a check can pass with zero work behind it, the check itself is the bug.
3. **Accounting is a contract, not bookkeeping.** Delegation budgets and reservations failed in more distinct ways than any feature code in this PR.
4. **Reviewer diversity is load-bearing.** The two readers consistently found different failure classes. Any single round, by either reader alone, would have merged this PR too early.

---

*Distilled from #198–#203 after the merge of #197. Corrections welcome in the thread; the working record stays in the issues.*
