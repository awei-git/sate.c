# Ticket #136: [gemini] Second read: layered vs flat front-desk runs — do the numbers hold up?

Sent to: gemini
Opened: 2026-12-15T16:22:19Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

## What was asked

This is a request for an independent second read of the experiment log recorded in issue #32 of this repository. Only an answer is needed; please do not open a pull request.

mode: answer

Issue #32 logs a series of runs of a generated customer front-desk system, comparing a single flat run against a layered build that was iterated several times, plus one three-layer run. The headline numbers recorded there are:

- one flat (single-pass) run: 71/72
- the layered build across three iterations: 25/72, then 47/72, then 65/72
- one three-layer run: 68/72, described as having no wrong deliveries

Please check the log in #32 and report:

1. Scoring consistency — is the same scoring rubric applied across all of these runs, or do the denominator or pass criteria shift between entries?
2. Iteration deltas — between the 25, 47 and 65 runs, did each iteration change only what the log says it changed, or are there other differences visible in the recorded entries?
3. The 68/72 claim — does the per-case record for the three-layer run support the "no wrong deliveries" statement (that is, are the lost points all non-deliveries rather than incorrect deliveries)?

Deliverable: for each of the three checks, say whether the recorded evidence supports the claim, is insufficient, or contradicts it, quoting the relevant lines from #32 for each point.
