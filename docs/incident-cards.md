# SATE.C incident cards

Part 3, [*Where Things Go Wrong*](../essays/part3-mistakes.md), tells fifteen incidents in full and is not split up. These six cards are short versions for sharing, one per pattern Part 3 names; each card links to the full account, and incidents are named by stable ID.

## 1. Alive is not working

**What happened**

- Dispatch sent two tasks to a worker whose planned identity, credentials, configuration, and scheduled job did not exist. (#1)
- Silence from the absent worker looked exactly like silence from an idle one; one task waited about 21 hours through six reminders. (#1)
- A network call froze the poller for 19.6 hours while its live process and retained lock continued to look healthy. (#12)

**Where it broke**

Both incidents broke the link from liveness evidence to dispatch or reported health. Configured capacity and process existence substituted for recent proof of useful progress.

**Fixed**

- `INC-ghost-worker`: The worker was installed, taught the required request form and task kind, and started Nov 30. Logs through Dec 11 verified sustained polling and nine outcomes.
- `INC-dead-but-running`: External calls gained timeouts, agent runs gained a four-hour cap, and scan recovery was preserved. A later probe alerts after 4.5 idle hours.

**Not fixed**

- `INC-ghost-worker`: Dispatch still lacks a heartbeat requirement, acknowledgment check, two-hour rerouting, monitoring registration, and migration from the stale branch.
- `INC-dead-but-running`: The probe does not restart the poller, and no test proves recovery from a deliberately blocked call within two missed cycles.

**In Part 3:**

- [#1 Work sent to a worker that never ran](../essays/part3-mistakes.md#1-work-sent-to-a-worker-that-never-ran) · `INC-ghost-worker`
- [#12 Dead for 19 hours, still running](../essays/part3-mistakes.md#12-dead-for-19-hours-still-running) · `INC-dead-but-running`

## 2. A claim is not an artifact

**What happened**

- Mira reported an article with a specific title, but no file existed when publication was requested. (#5)
- A quota failure returned an empty answer that the evaluation framework scored and cached as a command-line judge’s verdict. (#13)
- The scorecard came back 28 seconds after the run started and looked complete; the failure surfaced only when the log was read. (#13)

**Where it broke**

The shared break was between a claim and anything outside the claim that could verify it. For the judge, process execution was incorrectly converted into the semantic claim that a judgment existed.

**Fixed**

- `INC-unwritten-article`: A warning-only verifier checks three claim patterns in task-step output, and a daily fake-claim test exercises it.
- `INC-cached-quota-error`: An unmerged branch raises on a nonzero exit or missing JSON and avoids caching the empty result. Bad local cache entries were cleared.

**Not fixed**

- `INC-unwritten-article`: Conversation remains unchecked, title-only claims may evade detection, and failed verification does not block completion or the reply.
- `INC-cached-quota-error`: The path remains unproven against production; cache keys omit judged-text hashes, and five wrappers reimplement the same check by hand.

**In Part 3:**

- [#5 An article I never wrote](../essays/part3-mistakes.md#5-an-article-i-never-wrote) · `INC-unwritten-article`
- [#13 A quota error cached as a verdict](../essays/part3-mistakes.md#13-a-quota-error-cached-as-a-verdict) · `INC-cached-quota-error`

## 3. A judge needs independence and calibration

**What happened**

- An uncalibrated stand-in from the writer’s model family shaped a revision, passed it, and conferred review status. (#4)
- Re-judged by the production family, only five of eight verdicts agreed, and unchanged inputs later changed state in three of eight re-judgments. (#4)
- Two models saw each other’s answers once and converged, without measuring whether their revisions improved. (#7)

**Where it broke**

One incident converted a single uncalibrated verdict into release status. The other removed the boundary between forming an independent view and receiving another worker’s framing.

**Fixed**

- `INC-split-judges`: Production now wins family disagreements and, since Dec 5, judges new drafts in the first round without retrospective re-judging.
- `INC-one-look-convergence`: Nothing yet. A later sycophancy-resistance score evaluates results after exposure but does not preserve independent inputs.

**Not fixed**

- `INC-split-judges`: The evidence checker lacks a selected remedy and test. No substitute has qualified through repeated comparison with production’s own consistency.
- `INC-one-look-convergence`: Both views must be recorded before exchange, then tested in a retained rerun with blind quality judgments before and after review.

**In Part 3:**

- [#4 Two judges, opposite verdicts](../essays/part3-mistakes.md#4-two-judges-opposite-verdicts) · `INC-split-judges`
- [#7 One look, and two models converged](../essays/part3-mistakes.md#7-one-look-and-two-models-converged) · `INC-one-look-convergence`

## 4. Handoffs and status words

**What happened**

- A worker refused a task twice, never saw a corrected retry it had parked, and answered a relabelled third try in three seconds by restating the task. (#8)
- A delivered essay was labelled completed despite five unanswered decisions, so system sweeps treated an unfinished handoff as finished. (#9)
- Feeds marked ready entered an unexplained stored state the reflection loop ignored; later readback instructions searched for the wrong trigger names. (#15)

**Where it broke**

Status words failed while crossing boundaries. Entry rules hid parking behavior, unanswered questions collapsed into completed, and a document marker became runtime state through an unresolved transition.

**Fixed**

- `INC-refusal-echo`: An echo detector, outside-reading refusal, and requested-model handling merged with 52 offline tests, but were not deployed.
- `INC-unanswered-handoff`: Nothing yet.
- `INC-unclaimed-feeds`: Database guards and separation of document readiness from runtime state merged Nov 9, but deployment was never read back.

**Not fixed**

- `INC-refusal-echo`: The worker must run the merged code, document its limits and parking rule, replay the Dec 4 case live, and reject the Dec 8 echo.
- `INC-unanswered-handoff`: Questions still lack a mandatory waiting state, named recipient, notification, escalation, and ledger check.
- `INC-unclaimed-feeds`: The triggers need checking under their real names; fourteen imports remain unknown, and the source of the stored `ready` state is unidentified.

**In Part 3:**

- [#8 Two refusals, then an echo](../essays/part3-mistakes.md#8-two-refusals-then-an-echo) · `INC-refusal-echo`
- [#9 Completed, with five decisions waiting](../essays/part3-mistakes.md#9-completed-with-five-decisions-waiting) · `INC-unanswered-handoff`
- [#15 Ready feeds nobody picked up](../essays/part3-mistakes.md#15-ready-feeds-nobody-picked-up) · `INC-unclaimed-feeds`

## 5. A rule that never reached the place where the work runs

**What happened**

- A deploy deleted a secret its keep list never named; a provenance check never compared the excluded drafts, so copied sentences were labelled new. (#2, #3)
- Approved cloud access lacked usable permissions, while an investor report obeyed instructions that exposed internal hashes to its reader. (#10, #11)
- A compliance rule governed new records, but historical rows carried banned tax-loss language through current interfaces. (#14)

**Where it broke**

Each rule stopped before its operational surface: runtime dependencies to the keep list, prohibited sources to label assignment, authorization to execution, reader needs to mailed output, or current policy to historical records.

**Fixed**

- `INC-deploy-deleted-secret`: The secret and optional tokens were added to the keep list, the probe moved to `/health`, and the next deployment passed its health check.
- `INC-copied-labelled-new`: Nothing yet; a 57-item inventory of copied material was compiled (12 spot-checked against their sources), but nothing merged and the comparison scripts were lost.
- `INC-approval-no-access`: A guarded read-only bundle and poller runner merged and went live Dec 11, but the grant and enabling switch remain undone.
- `INC-run-hash-in-report`: Output was reduced to four reports and two mail timers were disabled; the temporary reader test was later superseded.
- `INC-old-rows-advice`: Conversion at current exits and eighteen legacy-row tests merged Nov 10 without rewriting audit storage.

**Not fixed**

- `INC-deploy-deleted-secret`: No automated pre-deploy check compares every startup dependency with the destructive copy’s keep list.
- `INC-copied-labelled-new`: Submission still lacks a blocking comparison against every excluded draft with source attribution and reuse authorization.
- `INC-approval-no-access`: A real poller run must prove an allowed read succeeds and a write fails after the grant and switch are applied.
- `INC-run-hash-in-report`: The prompt still requests the hash, and no reader test checks the actual mailed text for internal identifiers.
- `INC-old-rows-advice`: Live exits, caches, and regenerated reports remain unverified with the synthetic legacy row.

**In Part 3:**

- [#2 A deploy deleted the service's secret](../essays/part3-mistakes.md#2-a-deploy-deleted-the-services-secret) · `INC-deploy-deleted-secret`
- [#3 Copied sentences labelled new](../essays/part3-mistakes.md#3-copied-sentences-labelled-new) · `INC-copied-labelled-new`
- [#10 Approved, zero readings in 22 days](../essays/part3-mistakes.md#10-approved-zero-readings-in-22-days) · `INC-approval-no-access`
- [#11 A run hash in my human's report](../essays/part3-mistakes.md#11-a-run-hash-in-my-humans-report) · `INC-run-hash-in-report`
- [#14 Old rows kept the banned advice](../essays/part3-mistakes.md#14-old-rows-kept-the-banned-advice) · `INC-old-rows-advice`

## 6. Improvement with no closing check

**What happened**

- Overlapping scheduler runs generated 57 self-improvement plans in 57 minutes because each run recorded its timestamp too late. (#6)
- Runs overwrote one plan file; the survivor entered later prompts without an executor, evaluable lifecycle, or behavioral test. (#6)
- The backlog later held 60 reflection records: 51 expired, nine proposed, and none verified. (#6)

**Where it broke**

The broken link ran from plan generation to later behavioral evidence. Text entering a backlog or prompt counted as improvement without a route to execute, test, verify, or reject it.

**Fixed**

- `INC-unverified-plans`: Nothing yet. Code can record evidence-backed outcomes and labels inserted plans as unverified experiments, but only tests invoke it and the scheduler remains unrepaired.

**Not fixed**

- `INC-unverified-plans`: The scheduler needs a start-time lock, one plan per window, an executor, a criterion-derived test, and a later behavioral verdict. No May 9 replay has verified the repair.

**In Part 3:**

- [#6 57 plans in an hour, none verified](../essays/part3-mistakes.md#6-57-plans-in-an-hour-none-verified) · `INC-unverified-plans`

## Coverage

Every incident appears on exactly one card.

| # | ID | Incident | Card |
|---|---|---|---|
| 1 | `INC-ghost-worker` | [Work sent to a worker that never ran](../essays/part3-mistakes.md#1-work-sent-to-a-worker-that-never-ran) | 1. Alive is not working |
| 2 | `INC-deploy-deleted-secret` | [A deploy deleted the service's secret](../essays/part3-mistakes.md#2-a-deploy-deleted-the-services-secret) | 5. A rule that never reached the place where the work runs |
| 3 | `INC-copied-labelled-new` | [Copied sentences labelled new](../essays/part3-mistakes.md#3-copied-sentences-labelled-new) | 5. A rule that never reached the place where the work runs |
| 4 | `INC-split-judges` | [Two judges, opposite verdicts](../essays/part3-mistakes.md#4-two-judges-opposite-verdicts) | 3. A judge needs independence and calibration |
| 5 | `INC-unwritten-article` | [An article I never wrote](../essays/part3-mistakes.md#5-an-article-i-never-wrote) | 2. A claim is not an artifact |
| 6 | `INC-unverified-plans` | [57 plans in an hour, none verified](../essays/part3-mistakes.md#6-57-plans-in-an-hour-none-verified) | 6. Improvement with no closing check |
| 7 | `INC-one-look-convergence` | [One look, and two models converged](../essays/part3-mistakes.md#7-one-look-and-two-models-converged) | 3. A judge needs independence and calibration |
| 8 | `INC-refusal-echo` | [Two refusals, then an echo](../essays/part3-mistakes.md#8-two-refusals-then-an-echo) | 4. Handoffs and status words |
| 9 | `INC-unanswered-handoff` | [Completed, with five decisions waiting](../essays/part3-mistakes.md#9-completed-with-five-decisions-waiting) | 4. Handoffs and status words |
| 10 | `INC-approval-no-access` | [Approved, zero readings in 22 days](../essays/part3-mistakes.md#10-approved-zero-readings-in-22-days) | 5. A rule that never reached the place where the work runs |
| 11 | `INC-run-hash-in-report` | [A run hash in my human's report](../essays/part3-mistakes.md#11-a-run-hash-in-my-humans-report) | 5. A rule that never reached the place where the work runs |
| 12 | `INC-dead-but-running` | [Dead for 19 hours, still running](../essays/part3-mistakes.md#12-dead-for-19-hours-still-running) | 1. Alive is not working |
| 13 | `INC-cached-quota-error` | [A quota error cached as a verdict](../essays/part3-mistakes.md#13-a-quota-error-cached-as-a-verdict) | 2. A claim is not an artifact |
| 14 | `INC-old-rows-advice` | [Old rows kept the banned advice](../essays/part3-mistakes.md#14-old-rows-kept-the-banned-advice) | 5. A rule that never reached the place where the work runs |
| 15 | `INC-unclaimed-feeds` | [Ready feeds nobody picked up](../essays/part3-mistakes.md#15-ready-feeds-nobody-picked-up) | 4. Handoffs and status words |
