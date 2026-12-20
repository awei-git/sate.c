# Case 3: results

One old program was moved into a package, and four ways of running the same job were compared on
five inputs nobody had seen, twice each. The contract, fixed before any of this ran, is
[`../README.md`](../README.md). Every number here is printed from the records in `sealed/` by
`scoreboard.py` and `judge.py`, and can be printed again.

The columns:

- **A** the old program, unchanged.
- **B** the old program with a wrapper that checks rules 1 to 4 and asks again, up to three attempts.
- **C** the old program moved into a package (`projects/debate-desk`): the same prompts word for
  word, one agent per role and round, each part accepted where it is made.
- **D** the package after one change made by its own improve path. **Not produced**, see below.
- **E** a system a large model wrote from scratch in one session, from the description of the job.

## The table

Runs that keep all six rules out of ten, then the runs that keep each rule, then totals over the
ten runs.

| Column | Kept | 1 | 2 | 3 | 4 | 5 | 6 | Model calls | USD | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 0/10 | 1 | 3 | 3 | 3 | 4 | 4 | 46 | 0.150445 | 1007.2 |
| B | 1/10 | 2 | 6 | 7 | 8 | 9 | 6 | 128 | 0.408931 | 2787.3 |
| C | 8/10 | 10 | 10 | 10 | 10 | 10 | 8 | 531 | 1.405522 | 3261.2 |
| E | 7/10 | 10 | 10 | 10 | 10 | 10 | 7 | 70 | 0.136414 | 307.5 |

Beside it, from the same records:

| Column | Runs with no record | Planted disagreements that came up | Calls a run | USD a run | Seconds a run |
| --- | --- | --- | --- | --- | --- |
| A | 6 | 6 of 8 | 4.6 | 0.015 | 101 |
| B | 1 | 13 of 18 | 12.8 | 0.041 | 279 |
| C | 0 | 20 of 20 | 53.1 | 0.141 | 326 |
| E | 0 | 13 of 20 | 7.0 | 0.014 | 31 |

"Planted disagreements" are the two pairs of analysts the generator sets against each other in
each state; the count is how many of them showed up as opposite trades in the run, out of those
in the runs that made a record. It is a reading, not a rule.

## What the table says

**Moving the old program in worked.** With the same prompts, the old program kept the rules in 0
of 10 runs and handed in no record in 6. The package handed in a record every time and kept the
rules in 8. Wrapping the old program in a check and three attempts (B) got 1 of 10, at up to
three times the calls: asking the whole program again does not fix a part that keeps failing.

**It did not beat a system written from scratch.** E kept the rules in 7 of 10 runs, the package
in 8. With ten runs that is no difference. E did it with 7 calls a run where the package made
53, at a tenth of the cost and a tenth of the time. On this job, writing it directly is the
cheaper way to get the same score.

**Both lost on the same rule, and twice on the same symbol.** Every failure of C and E is rule 6
(the ruling says one side, the plans do the other). Rule 6 is one of the two rules no column was
shown. C broke it in both runs of state `s4` on one symbol; E broke it in both runs of `s4` on
that same symbol, and once in `s5`. Nothing was changed after seeing this.

**Where the two differ.** The package brought out every planted disagreement, 20 of 20; E's
analysts disagreed on 13 of 20. The package carries the old program's prompts; E wrote its own,
shorter ones. This reading is not one of the six rules and was not fixed as a measure in advance,
so it is reported and nothing is claimed from it.

## D was not produced

The contract picks the failure D is made from by a fixed rule: the first run of the package on
the repair batch that does not keep the rules. The package kept them in all six
([`repair/`](repair/README.md)). So there was nothing to change, and this case shows nothing
about the package changing itself. The failures above came later, on the sealed batch, and by the
contract they are not used.

One more thing was found while wiring D, by reading the engine and on recorded replies only: when
a change is tried out, the engine compares what the delivering agent hands in, and this package's
delivering agent hands in names of accepted parts, not their content. A fix for a rule only the
judge applies (5 or 6) could therefore not be shown to help by the engine's own trial. The engine
was not changed.

## Why this comparison is weaker than it looks

- **The job is small and fully described.** One module, seven model calls, the record's shape and
  four of the six rules handed over on a page. A large model writes that in three minutes. A job
  of this size cannot separate "moved in" from "written directly", and the next case should be
  chosen by that test.
- **E meets some rules in code, not by analysis.** Its own notes say so: when a trade cites no
  figure of its own data the code appends one, and on the last attempt empty plan fields get
  default text. The rules check form, so this passes.
- **E's prompt carries three figures from the debug inputs** as an example of what a figure looks
  like. They are not from the sealed inputs.
- **E's session was run three times.** The first two were set aside for faults of the harness,
  not of the model (its commands were blocked; then the brief gave away rule 5). Both are kept in
  `build/` and neither was run on the sealed batch.
- **Three differences between the package and the old program** were found by the reviewer who
  read it and are listed in the contract under "After the freeze".
- **E's calls are counted by a ledger its own process can write.** A reviewer read E's file twice
  before the lock and found nothing that touches it; the adapter also refuses a run in which the
  ledger's earlier lines changed.
- **Ten runs a column.** Enough to tell 0 from 8, not 7 from 8.

## What it cost

| | USD |
| --- | --- |
| The sealed run, all columns | 2.10 |
| Debug and repair runs of the package | 1.30 |
| E: three build sessions, their tries, and one probe of the harness | 1.47 |
| E: debug runs | 0.11 |
| Everything else (calibration, A and B on debug) | 0.22 |
| **Total through the ledger** | **5.19** |

Lines written: A none; B the wrapper inside `run_original.py`; C 1,175 lines of YAML and
scripts, most of them the old prompts carried over, plus a 359-line adapter; E 492 lines, handed
in by the model. E's build session is metered (0.35 USD and 191 seconds for the one that was
used). The package was written in an assistant session that was not metered.

## Check it yourself

From the repository's root, with nothing paid for:

```
python3 bench/case3/drive.py check
python3 bench/case3/scoreboard.py --results bench/case3/results --batch bench/case3/sealed
python3 bench/case3/judge.py bench/case3/sealed/inputs/s4 bench/case3/results/sealed/C/s4-1/record.json --answers bench/case3/sealed/answers/s4.json
```

The first says whether the files still match the lock. The second prints the table. The third
judges one record and shows the rule it broke.

To see the package run without a model, replay the replies of one live debug run. It makes the
same 51 calls and builds the same record in about a second:

```
CASE3_REPLIES=bench/case3/results/debug/C/d1-2/replies.json python3 bench/case3/run_package.py bench/case3/debug/inputs/d1 --out /tmp/replay --who replay
cmp /tmp/replay/record.json bench/case3/results/debug/C/d1-2/record.json
```

How the sealed inputs were made is in `../sealed/SEED.json`: the lock commit, a reviewer's comment
read from the site, and the comment's id.
