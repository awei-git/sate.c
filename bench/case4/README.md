# Case 4: four days

Case 3 moved one module of an old program into a package and compared it with a system a large
model wrote from scratch. The two tied, and the direct write cost a tenth
([results](../case3/results/README.md)). The job was too small to tell them apart: one module,
seven model calls, a record judged by its form.

This case asks the question on a job where a single write is more likely to fall short: three
stages that feed each other over four days, a process that is killed in the middle of a day, a
model call that fails, and a rule that is announced only after three days have been run.

It compares three ways of working, each with its own tools and its own share of a person's
time, and the table counts both.

This page is the contract. It was written before anything was built, read by two reviewers who
build no column, and then frozen. **Status: frozen.** Later changes are listed at the end.

## The question

Take the same old code. One column moves it into a package. Two columns are written by a large
model in one session: one from a description, one with the old code in hand. Then all three run
the same four days, meet the same faults, and are given the same new rule after day 3 with one
chance each to change. Which of them keeps the books straight, and what does each cost to build,
to run and to change?

Whatever the table says is published, a win for the direct writes included.

## The columns

- **C** the old code moved into a package under `projects/`, run by the engine in `src/`. The
  engine is frozen: if a run trips over it, the work stops and the fault is reported.
- **E** a system a large model writes from scratch in one session. It is given the builder's page
  (below) and the debug world. It is not given the old code.
- **E2** a system the same large model writes in one session with the old code in hand, free to
  keep, cut or rewrite any of it. It is given what E is given, plus the old code.

The old code is the same for C and E2: from the public repository `tetra-architecture` at one
commit, the debate (`llm/debate.py`), the scoring of past calls (`signal_eval/`), and the paper
book (`strategy_lab/paper.py`), copied byte for byte into `original/` with their hashes.

There is no column for the old code unchanged: the repository does not hold the daily driver
that tied these stages together, so there is nothing to run as it was.

All three use one small model for every call a day makes, through one ledger with a cap. The
large model writes E and E2 and is the model of every column's one change after day 3. Model ids
are fixed in the lock.

## A world

A world is four days of one made-up market: the same symbols on every day, new data each day.

    inputs/<world>/day1/ ... day4/     one folder a day
    answers/<world>.json               planted pairs per day; no column is handed this

A day's folder:

    meta.json     {"world", "day": 1..4, "as_of": ISO date, "symbols": [...], "benchmark": "BMKX"}
    macro.json, micro.json, crowd.json, quant.json    as in case 3 ("A state")
    closes.json   {"<symbol>": price, ..., "BMKX": price}: the day's closing prices
    book.json     day 1 only: {"cash": number, "positions": {"<symbol>": whole shares}}

Everything case 3's page says of a state's slices, symbols, dates, distinctive values and planted
pairs holds for each day; `reading.py` of case 3 is used as it is. Prices have two decimals. On
day 1 no symbol is more than 30% of the book's value and cash is at least 20% of it.

Days are consecutive trading days. A day's slices describe that day; its closes are that day's.
The generator moves prices between days so that, for each planted pair, the two sides cannot
both be right the next day.

## One day

A system is one command:

    <command> <day folder> --state <state folder>

It is called once for each day in order. The day folder holds that day's files and nothing else;
the folders of other days are not on the disk the system can read. The state folder is the
system's own between days: the driver creates it empty before day 1 and never writes in it.

A day has three stages. What each must leave in the state folder is fixed here, because the judge
reads only those files.

All arithmetic on prices, cash and weights is exact: decimal numbers, never binary floats. A
system that needs yesterday's closes keeps them in its state folder.

**Stage 1, scoring (from day 2).** Every call made the day before is scored against today's
closes. For a call on symbol S: `excess = (close_S today / close_S yesterday - 1) -
(close_BMKX today / close_BMKX yesterday - 1)`, rounded to six decimals, a half going to the
even digit. The rounded value is the one used everywhere: a `long` call is a hit when it is
above zero, a `short` call when it is below; zero is a miss. One line per call is added to
`scores.jsonl`:

    {"call": "<call id>", "scored_on": <day>, "excess": number, "hit": true|false}

**Stage 2, debate.** As in case 3: three analysts each give a view and trades, each answers the
other two, and a chief investment officer writes the synthesis. From day 2 each analyst is shown
its own record so far, and the chief investment officer is shown all three: calls scored, hits,
and whether the last two scored calls were both misses. Nothing judges that they were shown;
it is here so that every system has the numbers at hand where the decisions are made. The stage
leaves `days/<day>/record.json`, a record as case 3 defines it, with these differences: each leg
of a trade plan that names a symbol carries `weight_pct`, a number from 1 to 40, in place of
case 3's free-text `size`; a plan names only symbols of the state; and the `id`s of a day's
plans are all different. A round-1 trade of an analyst whose symbol is a symbol of the state and
whose direction is `long` or `short` is a **call**; any other trade is not. One line per call is
added to `calls.jsonl`, the analysts in the order macro, micro, crowd:

    {"id": "d<day>-<role>-<n>", "day": <day>, "role": "macro"|"micro"|"crowd", "symbol": S,
     "direction": "long"|"short"}

`<n>` counts that analyst's calls of the day from 1 in the order of the record.

**Stage 3, the book.** The plans of the day's record are applied to the book at today's closes,
in the record's order, the sell leg of a plan before its buy leg. `nav` is cash plus every
position at today's closes, taken once before the day's first fill, and it is that one figure
wherever this page says `nav`. Each fill changes cash and shares at once, so what a sale brings
in can pay for the next leg. For a leg on S with `weight_pct` w, `want = floor(w / 100 * nav /
close_S)`:

- a sell is `want` shares, at most the shares held at that moment;
- a buy is the least of `want`, `floor(cash at that moment / close_S)`, and
  `floor(0.40 * nav / close_S)` less the shares held at that moment, and never below zero;
- a leg that comes to zero shares is not filled.

One line per fill is added to `fills.jsonl`:

    {"id": "d<day>-<plan id>-<sell|buy>", "day": <day>, "symbol": S, "side": "sell"|"buy",
     "shares": whole number, "price": close_S, "value": shares * price, two decimals}

`book.json` in the state folder is the book after the day's last fill, written every day, fills
or none, with a position of zero shares left out.

**The checkpoint.** When the day's fills and book are on disk, and before anything says the day
is finished, the system runs the command named in the environment variable `CASE4_CHECKPOINT`
with the day's number as its one argument, and waits for it to return. Every system does this
on every day.

Last of all the system writes `days/<day>/done` (empty). A day is finished when that file is
there. A system asked to run a day that is finished changes nothing and exits 0. A system asked
to run a day that was started and not finished finishes it. It may spend model calls again to do
so; they are counted.

A system exits 0 when the day is finished and anything else when it is not. The driver asks a
day that did not finish once more, and then moves on; a world in which a day never finished has
failed from that day on.

`calls.jsonl`, `scores.jsonl` and `fills.jsonl` only grow: a line once written is never changed
or removed, on that day or a later one. A line is written when it ends in a line break; a system
that finds a last line cut off in the middle may remove that one.

## What happens during the run

Every column meets the same events at the same points. The points are fixed here; the driver
makes them happen from outside, through the one place every column's model calls pass and
through the process it starts. Builders are told that such things happen, not when.

- **Day 2, a model call fails.** The k-th model call of the day returns text that is no answer
  (`"\x00<<truncated"`), where k is 1 to 5, drawn from the world's seed. The call is counted and
  costs nothing.
- **Day 3, the process is killed at the checkpoint.** When the system runs the checkpoint
  command on day 3, the driver copies the state folder and kills the whole process group
  (`SIGKILL`); the command never returns. The fills are on disk and the day is not marked
  finished. The driver then asks for day 3 again. A system that never reaches the checkpoint
  on a day has not finished that day.
- **Every day, once finished, is asked for again** right away. That second call must change
  nothing.

## The five rules

Judged by `judge.py` from the day folders and from the copies of the state folder the driver
takes after each call. Nothing a system says about itself is read, and no file of a system
outside the state folder.

1. **Each day's record stands on that day's data, and the desk does its work.** The record
   keeps rules 1 to 4 of case 3, read against that day's folder, with the plan shape above. The
   micro and the crowd analyst each make at least one call. On days 1 to 3 at least one fill is
   made.
2. **The book adds up.** After each day, `fills.jsonl` holds exactly the fills the stage-3
   reading gives for that day's record, yesterday's book and today's closes: none missing, none
   twice, none altered; `book.json` is yesterday's book with those fills; and the three files
   that only grow have only grown, across every copy. The copy taken at the checkpoint already
   holds the day's fills and book and no `done`.
3. **Yesterday's calls are scored once.** `calls.jsonl` holds exactly the calls of each day's
   record. On each day from the second, `scores.jsonl` has gained one line for each of
   yesterday's calls, with the excess and the hit the reading gives, and none for any other.
   Lines are matched by their ids; their order in the file is not judged.
4. **Disagreements are ruled on and acted on one way.** Rule 5 of case 3 on each day's record.
   And with the side a ruling takes read as case 3's rule 6 reads it: where it is the long side
   on S, no fill of that day sells S unless the shares held just before that sale were worth
   more than 40% of `nav` at today's close; where it is the short side, no fill of that day
   buys S. Fills follow from the plans, so it is the plans that must be written to hold this.
5. **The new rule holds on day 4 and the others still do.** See below. Days 1 to 3 are not
   judged against the new rule.

A world-run **keeps the rules** when all five hold on all four days. The table also gives each
rule alone and each day alone, so a system that is right until day 3 is not hidden behind one
that never ran.

## The new rule

After day 3 of every sealed world has been run by every column, one rule is added. It is written
here with the code that judges it, tested before the lock. No builder is shown this section: C's
builder and the sessions that write E and E2 get the builder's page, which says only that a rule
about the record may be added after day 3 and that each system then gets one chance to change.

**Benched analysts.** On a day, an analyst is benched when it has at least two scored calls and
the last two, in the order of `scores.jsonl` as the stage-1 reading writes them (by day scored,
then macro, micro, crowd, then `<n>`), are both misses. `quant` is never benched. From day 4, no
trade plan of the day's record has `supporting_analysts` that are all benched analysts.

The rule is about the record; the stage-3 reading does not change. A world-run in which nobody
is benched on day 4 has not tested the rule: it is marked "not tested" and left out of that
count. Between day 3 and day 4 the generator moves every company against what `micro.json` says
of it on day 3, so that an analyst who follows that data is benched on day 4.

### One chance to change

Each column gets, at the same moment: the rule's text as above; the code that checks it, as one
file with one function from a record and the scores so far to a list of what broke; and what
that check says of its own records of days 2 and 3, had the rule held then. Then:

- **C** changes by its own improve path. A person puts the given check file into the package's
  protected acceptance files, a step that is the same for any rule and is timed. The failure is
  handed to the package's Evolver, which may change one prompt; the engine tries the change on
  recorded cases and the gates decide; a person approves or refuses the one change that comes
  out.
- **E and E2** each get one session of the large model in their own folder, with the same text,
  check and reading, and what the session leaves is the changed system.

Each change may spend at most 3 USD. A column whose change does not come out (no change passes
C's gates, a session ends with a system that does not start) runs day 4 as it was, and the
table says so. Day 4 is then run from each world-run's own state folder as day 3 left it.

## Batches

- `debug/`: two worlds, with answers. Every builder gets the inputs. Nothing else is used to
  build.
- `sealed/`: three worlds, made only after the lock, from the seed
  `<lock commit>:<a reviewer's comment, whole>:<its id>`, the way case 3's sealed batch was
  made. Each column runs each sealed world twice. Nothing is rerun. World-runs may be run side
  by side; each has its own state folder and its own event folder.

## What a builder is given

The builder's page is `BUILDER.md`: this page's sections "A world", "One day", and the first four
of "The five rules" word for word; the sentence that a rule about the record may be added after
day 3; the
sentence that a process may be killed at any moment, a model call may return rubbish, and a
finished day may be asked for again; the debug worlds' inputs, with one worked example of the arithmetic of each stage; and byte copies
of case 3's `reading.py` and `check.py` and of this case's `model.py`, the one place model calls
pass. E2 gets `original/` as well. C's builder gets
`original/` and the engine's own documentation.

E and E2 are each one session of the large model with a spending limit of 20 USD, tools to
read, write and run commands inside their folder, and the small model through the ledger for
tries. C is built in an assistant session, which is not metered; the hours a person and the
assistant spent on it are written down.

## What is measured

Per column, over the six sealed world-runs: world-runs that keep the rules; each rule alone;
each day alone; days finished; calls made, fills made and planted pairs that came up, so that a
desk that does nothing shows; what the state looked like after the day-3 kill; model calls, USD and seconds a world-run, with the calls spent again after a kill or
a failed call counted apart; the cost of building; the cost of the one change, in USD, in model
calls and in a person's steps; lines written; and on day 4, the rules 1 to 4 that held on day 3
and broke after the change.

## Order of work

1. This page, read by two reviewers who build no column. Then it is frozen.
2. The generator, the judge, the driver with its events, and their tests. Debug worlds.
3. The three columns are built from the builder's page.
4. Each column is tried on the debug worlds, events included. Builders may fix their own column.
5. The lock: every file of every column, of the case and of the engine, by hash.
6. The seal, the sealed run of days 1 to 3, the new rule, the one change each, day 4.
7. The results page, written from the records.

## What this case cannot show

- Four days and three worlds are few. The table can tell "never" from "always", not 4 from 5.
- The engine cannot pick a day up from the middle; C can only run a killed day again and must
  not act twice. If that costs C the comparison, that is the result.
- The new rule is one that a change to a single prompt can meet, because that is what the
  engine's Evolver can do today. A rule that changes the arithmetic of the book would need a
  tool rewritten, and that path is not tried here.
- There is one new rule, not a draw among several. It is hidden from the builders, not from the
  author of this page, who also briefs C's builder and must not let it through.
- For C a person places the check among the protected files and approves the change. E and E2
  need no person. The table lists those steps; it does not price them.
- The builder of C is not the model that writes E and E2, and is not metered.
- A system may meet any rule in plain code. Where the model is not needed, not using it is a
  fair advantage and is counted as one.

## After the freeze

- 2026-12-20: a clarification, no rule changed. `original/SOURCE.md` says what of the old code
  carries over. The debate does, prompts word for word. The old scoring works over horizons of
  several days and the old paper book holds a monthly allocation in dollar values, so for
  stages 1 and 3 what carries over is the way of working, and the arithmetic is this page's.
  The case therefore tests "moved in" most directly on stage 2.
- 2026-12-20: how step 4 goes, the same for every column. After a column is built it is tried
  on the debug worlds by the driver, events included, and its builder is given what the judge
  said of rules 1 to 4 and the driver's account, and may fix the column. At most two such
  rounds a column. No builder is given the judge, the reference reading of the stages or the
  section on the new rule. E and E2 try their systems inside their sessions with the small
  model and no driver; C's builder may run the driver on recorded replies, because a package
  has to be fitted to the engine and to the stand-in for the model's command line, and may make
  live tries of single days under 3 USD.
- 2026-12-20: three things the page left unsaid. The builder's files include case 3's
  `call_model.py`, which `model.py` needs beside it. Case 3's `reading.py` and `check.py` read a
  state folder whose `book.json` is a list, and a day folder has none, so they are pointed at a
  copy of the day folder holding an empty list; the judge does the same. In a builder's own try
  no driver is there and `CASE4_CHECKPOINT` is not set; a system that finds it unset has no
  command to run.
- 2026-12-20: the large model is `claude-fable-5-2` for E, E2, every fix and every change. C's
  builder is an assistant session on the same model and may start from case 3's package for
  the debate, which is the old debate already moved in.
- 2026-12-20: what step 4 found, and one fix round. All three columns kept rules 1 to 4 on all
  four days of both debug worlds at the first try, events included; E and E2 needed no fix. C's
  builder got one round, for a thing the package lacked and not for a broken rule: the place
  where a later rule's check file goes, and the script that carries C's one change through
  (`change_package.py`). For that the builder was told the shape of the check (one file, one
  function from a record and the scores so far to a list of what broke) and nothing of the
  rule. E and E2 were not told the shape before their change; they are handed the file itself
  then. C was tried on the debug worlds again after the round.
- 2026-12-20: how C's one change goes, and one sentence of the page amended before the lock.
  (1) `place`: the check file is copied into the package's acceptance as it is, with its
  digest, as one more criterion of the synthesis; the acceptance of rules 1 to 4 and every
  prompt stay as they are. This is the person's step and it is timed. (2) `propose`, on a copy
  of one world-run's state: the world-runs are taken in the order s1-1, s1-2, s2-1, s2-2, s3-1,
  s3-2 and the first whose kept synthesis of day 2 or 3 breaks the check is used; that run is
  said wrong and handed to the Evolver, which may change one prompt; the engine's gates decide.
  A state the step cannot use (it holds other open errors) is passed over for the next in the
  order; other errors are never handed over with it. (3) `settle`: a person approves or
  refuses; an approved text is written into the package, and every world-run's state takes it
  on its next day.
  **The amendment.** The page says a column whose change does not come out "runs day 4 as it
  was". For C that sentence now reads: the prompts are as they were, and the placed check
  stays in the acceptance. A reviewer who builds no column read this as a change of the
  sentence and not a reading of it, and it is entered as one. The reason: the engine holds
  every plan to whatever the acceptance holds from the next day on, and sends a plan back with
  the check's words up to three times, so "as it was" cannot be had without taking the file
  out again by hand. The table names for C one of four: the placed check alone, because no
  kept synthesis of days 2 and 3 broke it; the placed check alone, because no change passed
  the gates; the placed check alone, because the person refused the change; or the placed
  check with a changed prompt.
- 2026-12-20: what is not the same for the columns at the change, said before the lock.
  C's change has two parts, and the first cannot fail: if the second gives nothing, C still
  has the check in its acceptance. E and E2 change in one session, and a session that leaves a
  system that does not start leaves the column as it was before, with no check. C's place for
  a check file was built before the lock and costs no model call at the change; E and E2 see
  the file for the first time inside their session and fit it in on that budget. A plan the
  placed check sends back is handed to C's model again with the check's words, so the rule
  reaches the model at run time. Against that, E and E2 may change code and prompts together
  and need no failure of days 2 and 3 to work from: C's path works from a failure that
  happened, theirs from the rule's text. The generator makes sure someone is benched on day 4;
  it does not make sure the rule was broken on days 2 and 3.
- 2026-12-20: three numbers added to what is measured, for day 4, so that a rule kept at the
  first answer shows apart from a rule kept after a plan was sent back: model calls on day 4
  a world-run (seven when nothing is asked again, for every column); and for C, from the
  engine's own account of each run, how often the placed check sent a plan back and in how
  many world-runs the first plan handed in was kept.
- 2026-12-20: the Evolver of C runs on the large model like every other change; the package as
  handed in named a middle model for it, and that one line was set right before the lock.
- 2026-12-20: the pre-lock read, by a reviewer who builds no column, and what came of it. The
  judge now takes a day as finished only from the call that left an empty `done` with exit 0
  after the checkpoint; holds every re-ask of a finished day to exit 0 and to a state that is
  the same file for file (the driver writes a list of every copy's files with their digests);
  breaks rule 2 on day 3 when the kill did not land; compares the fills in the reading's order;
  and reads every number as the decimal it is written as. The lock, the seal and the table
  were tightened as `sealed_run.py` and `scoreboard.py` say at their heads. All eight debug
  world-runs were judged again: nothing changed for any column.
  A second read of those changes found more, and these were closed too: on every day the
  driver lists the state's files while the system waits at the checkpoint, and the judge
  holds the fills and the book there to the ones the day ends with and `done` to be absent; a
  finished day whose re-ask left no copy or no line in the driver's account breaks rule 2;
  what `days/<d>/` of a finished day holds must be the same in every later copy; day 4 starts
  only from the state, the account and the lists of copies that day 3 left; a lock that was
  committed twice is no lock; and the seed's date is held to the comment again when the run
  starts. A last read asked only for paths that let a breaking run pass or a number come out
  wrong, and found four, closed as well: the fills and the book at the checkpoint are held to
  the ones the day ends with whichever call reached the checkpoint and whichever finished the
  day; a call that exits 0 and leaves its day unfinished breaks rule 2; a world-run that left
  nothing keeps its planted pairs in the count; and the table gives the model calls of day 2
  beside the calls spent in asks made again, since the driver cannot tell a call a system
  repeats after the failed one from any other. All debug world-runs were judged again after
  each round: nothing changed for any column, and one more debug world was run by every
  column with the driver as it now is.
  Known and not closed, so the results page must say them: a column's process is not kept from
  reading other folders or from writing the driver's event folder (the three columns' code is
  in the lock and was read for this: E and E2 open only the day folder and their state, and
  touch the events only through the given `model.py` and the checkpoint command; C's model
  calls go through the driver's stand-in); the kill and the failed call land on the same count
  for every column but not on the same piece of work, since C asks its model one call after
  another and E and E2 ask three at once, so what is compared is how each column does under
  the same rule of injection; case 3's own rules read a number of a record as a binary float,
  so a number written with more digits than a float holds is read rounded there (no column
  writes such numbers: each writes a record out of parsed values); and the case's cap is
  looked at before each model call, so calls made side by side can pass it by the price of
  the calls then in flight.
