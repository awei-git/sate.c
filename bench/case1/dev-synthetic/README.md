# Synthetic development batch (`dev-synthetic`)

An independent Case 1 development batch, separate from `batch1`, built to test whether an answerer
needs a real three-way merge to get conflict regions right.

## Why this batch exists

In `batch1`, small models can sometimes answer states correctly without a merge tool by reading
diff hunks directly. This synthetic state is small (about 10 KB, 5 tasks, 3 open pull requests) so
iterative experiments stay cheap. It was built to make diff-only line-number estimation fail. It
does not: see "What a run showed" below. What it was built with:

- **Past the 400-line read window (`data/records.txt`)**: 540 numbered lines in the base commit. The
  conflict between PR 201 and PR 202 sits at base lines 436–438 (beyond `queue-desk`'s 400-line
  `state.read` cap).
- **Multiple earlier shifts before the conflict (`data/records.txt`)**: PR 201 makes three edits
  before the conflict (+12, +15, -4; net +23 lines), placing the conflict at lines **459–461** in
  PR 201's version. PR 202 makes two earlier deletions (-10, -8; net -18 lines), placing its side
  at lines 418–420. The base lines (436–438), PR 202's lines (418–420), and the merged output lines
  (441–443) are all disjoint from PR 201's true region `[[459, 461]]`.
- **Clean nearby edits next to a real conflict**: In `data/records.txt`, PR 201 edits base line
  426 and PR 202 edits base line 428 (one unchanged line between them). Their unified-diff hunks
  overlap in context right next to the real conflict at 436–438, yet `git merge-file` merges them
  cleanly. In `data/ledger.txt`, PR 201 (base line 70) and PR 203 (base line 72) have a similar
  clean pair with overlapping diff context.
- **Empty conflict region `[n, n - 1]` (`data/ledger.txt`)**: PR 202 inserts 6 lines after base
  line 15 and deletes base lines 50–52, while PR 203 deletes 5 lines at base 25–29 and modifies
  base lines 50–52. The three-way merge leaves an empty conflict on PR 202's side before `item 053`
  (line 56 of PR 202), giving `[[56, 55]]`.

## What a run showed

One run, `claude-haiku-5-5`, `projects/queue-desk` as committed, which has no tool that merges
(`results/satec-v0/shifted-lines/`: the answer, the judge's finding on it, cost and tool calls).
The desk was accepted and the judge found nothing wrong: both conflicts, with the right regions,
after four reads of the state, for 0.014 USD.

The regions the contract asks for are counted in the first pull request's own lines, and a diff
says where those are in the header of each hunk (`@@ -433,9 +456,9 @@` in `diffs/201.diff`). No
merge is needed to read them. So this state does not do what it was built for, and to this day no
run on case 1 has been wrong for want of a merge tool. `bench/case2` exists because of that.

One run says nothing about how often. The run's own records beyond these three files stayed on the
runner's machine.

## Layout

    bench/case1/dev-synthetic/
      README.md                     this file
      make.py                       deterministic generator (uses a fresh temporary git repo)
      inputs/shifted-lines/         frozen state (`state.json`, `diffs/`, `files/<commit>/`)
      answers/shifted-lines.json    recorded answer (`baseline.py` output without `evidence`)

## Regenerating

`make.py` builds a fresh temporary git repository from scratch with fixed metadata and writes
`inputs/shifted-lines/` deterministically (no network, no dependency on this repository's history):

    python3 bench/case1/dev-synthetic/make.py
    python3 bench/case1/dev-synthetic/make.py --work bench/case1/dev-synthetic/.work

Use `--work <dir>` to place temporary files under a specific directory instead of the system
temporary directory. Running the script again produces byte-identical output.

## Running existing tools on this batch

    python3 bench/case1/baseline.py bench/case1/dev-synthetic/inputs/shifted-lines
    python3 bench/case1/judge.py bench/case1/dev-synthetic/inputs/shifted-lines \
      bench/case1/dev-synthetic/answers/shifted-lines.json <output.json>
    python3 tools/scoreboard.py --results <results-dir> --batch bench/case1/dev-synthetic
