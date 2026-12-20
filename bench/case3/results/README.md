# Case 3: results

One old program was moved into a package, and four ways of running the same job were compared on
five inputs nobody had seen, twice each. The contract, fixed before any of this ran, is
[`../README.md`](../README.md). Every number here is printed from the records in `sealed/` by
`scoreboard.py` and `judge.py`, and can be printed again.

## The job

The old program is a debate between three analysts, 971 lines of Python taken from a public
repository. Its input is a **state**: a small made-up market on one day, as four files (what the
macro analyst sees, what the micro analyst sees, what the crowd analyst sees, the outputs of a
quantitative model) and the book of positions held. It calls a language model seven times: each
analyst gives a view and trades, each answers the other two, and a chief investment officer
writes the synthesis. What it hands in is a **record**: the two rounds, and a synthesis with
trade plans and a list of the conflicts between analysts, each with a ruling.

A record is judged by six rules, by a script:

1. Every conflict has a ruling that names whose side it takes.
2. Every trade plan is complete (legs, size, entry, stop, target, what would prove it wrong).
3. Every analyst's trade cites figures from its own data and none from another analyst's.
4. The status the record gives itself matches what the record shows.
5. Every symbol two analysts took opposite sides on appears in the list of conflicts.
6. Where a ruling takes a side, no trade plan does the opposite on that symbol.

The systems being compared were shown rules 1 to 4 and apply them to themselves. Rules 5 and 6
were shown to none of them; only the judge applies them.

Inputs are made by a generator from a seed, in three batches. The **debug** batch is what every
column was built and tried on. The **repair** batch was there to find a failure for the package
to repair. The **sealed** batch did not exist until every file was fixed by a lock commit; it was
then made from a seed nobody could choose. Only the sealed batch counts below.

All runs use one small model (`claude-haiku-5-5`, low effort). The larger model
(`claude-sonnet-5-5`) was used once, to write E.

## The columns

- **A** the old program, unchanged.
- **B** the old program with a wrapper that checks rules 1 to 4 and asks again, up to three attempts.
- **C** the old program moved into a package (`projects/debate-desk`), which the engine in `src/`
  runs: the same prompts word for word, one agent per role and round. Each agent reads its data
  with a tool and hands in its part, and each part is checked by rules 1 to 4 where it is made
  and sent back if it fails. That is why a run makes about 53 model calls where the old program
  makes 7.
- **D** the package after one change made by its own improve path. **Not produced**, see below.
- **E** a system a large model wrote from scratch in one session, from the description of the job.

## The table

Runs that keep all six rules out of ten, then the runs that keep each rule, then totals over the
ten runs. A run that hands in no record keeps no rule and counts as a failure.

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
in the runs that made a record. It is a reading, not a rule. The three "a run" figures are
averages over all ten runs, the ones with no record included.

## What the table says

**Moving the old program in worked, at a price.** With the same prompts, the old program kept
the rules in 0 of 10 runs and handed in no record in 6. The package handed in a record every time
and kept the rules in 8. Wrapping the old program in a check and three attempts (B) got 1 of 10:
asking the whole program again does not fix a part that keeps failing. The price is 11.5 times
the model calls of the old program and 9.3 times its cost. And the table shows the whole move
working; it cannot say how much comes from checking each part where it is made and how much from
the three places where the package differs from the old program (listed below).

**It did not beat a system written from scratch.** E kept the rules in 7 of 10 runs, the package
in 8. With five inputs run twice each, that is no difference. E did it with 7 calls a run where
the package made 53, at a tenth of the cost and a tenth of the time a run; writing E cost 0.35
USD once. On these six rules, which check a record's form, writing it directly is the cheaper way
to the same score. The rules do not measure whether the analysis is any good, so this is a tie
on form and says nothing either way about quality.

**Both lost on the same rule, and twice on the same symbol.** Every failure of C and E is rule 6
(the ruling says one side, the plans do the other). Rule 6 is one of the two rules no column was
shown. C broke it in both runs of state `s4` on one symbol; E broke it in both runs of `s4` on
that same symbol, and once in `s5`. Nothing was changed after seeing this.

Two reviewers who wrote neither column read the `s4` failures after the run. In that state one
symbol is 67% of the book. All four runs ruled for the side that is long on it and then sold a
small part of it to cut the concentration, staying long. Rule 6 as written counts any sale of
that symbol as doing the opposite, and does not tell trimming a holding from turning against it.
So these four failures break the rule's letter and may not be mistakes. The rule was fixed before
the run and stands; the table is not adjusted. A later case should write this rule against the
book.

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
judge applies (5 or 6) could therefore not be shown to help by the engine's own trial. So even
had the package failed on the repair batch on one of those rules, this path would not have been
able to show the repair. That is a gap in what can be verified today, not only a failure that
happened not to occur. The engine was not changed.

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
| Everything else (calibration, A and B on debug) | 0.21 |
| **Total through the ledger** | **5.19** |

The rows are rounded one by one, so they add to a cent more than the total. "Calibration" is the
runs of the unchanged program that the rules were settled on before the freeze; the "probe" is
one short session that checked the harness after it had blocked E's first session.

Lines written: A none; B the wrapper inside `run_original.py`; C 1,277 lines of YAML and
scripts in 16 files, most of them the old prompts carried over, plus a 359-line adapter; E 492
lines, handed in by the model. E's build session is metered (0.35 USD and 191 seconds for the one that was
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
