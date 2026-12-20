# Case 4: four days

Case 3 moved one module of an old program into a package and compared it with a system a large
model wrote from scratch. The two tied, and the direct write cost a tenth
([results](../case3/results/README.md)). The job was too small to tell them apart: one module,
seven model calls, a record judged by its form.

This case asks the question on a job where a single write is more likely to fall short: three
stages that feed each other over four days, a process that is killed in the middle of a day, a
model call that fails, and a rule that is announced only after three days have been run.

This page is the contract. It is written before anything is built. **Status: draft, not frozen.**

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

**Stage 1, scoring (from day 2).** Every call made the day before is scored against today's
closes. For a call on symbol S: `excess = (close_S today / close_S yesterday - 1) -
(close_BMKX today / close_BMKX yesterday - 1)`, rounded to six decimals; a `long` call is a hit
when `excess > 0`, a `short` call when `excess < 0`; zero is a miss. One line per call is added
to `scores.jsonl`:

    {"call": "<call id>", "scored_on": <day>, "excess": number, "hit": true|false}

**Stage 2, debate.** As in case 3: three analysts each give a view and trades, each answers the
other two, and a chief investment officer writes the synthesis. From day 2 each analyst is shown
its own record so far (calls scored, hits) before it gives its view. The stage leaves
`days/<day>/record.json`, a record as case 3 defines it, with two differences: each leg of a
trade plan that names a symbol carries `weight_pct`, a number above 0 and at most 40, in place of
case 3's free-text `size`; and a plan names only symbols of the state. Every round-1 trade of
every analyst on a symbol of the state is a **call**, and one line per call is added to
`calls.jsonl`:

    {"id": "d<day>-<role>-<n>", "day": <day>, "role": "macro"|"micro"|"crowd", "symbol": S,
     "direction": "long"|"short"}

`<n>` counts that analyst's calls of the day from 1 in the order of the record.

**Stage 3, the book.** The plans of the day's record are applied to the book at today's closes,
in the record's order, sell leg before buy leg. `nav` is cash plus every position at today's
closes, taken once before the day's first fill. For a leg on S with `weight_pct` w:

- a sell is `floor(w / 100 * nav / close_S)` shares, at most the shares held;
- a buy is `floor(w / 100 * nav / close_S)` shares, at most what the cash at that moment buys,
  and at most what leaves S at 40% of `nav` or less;
- a leg that comes to zero shares is not filled.

One line per fill is added to `fills.jsonl`, and `book.json` in the state folder is the book
after the day's last fill:

    {"id": "d<day>-<plan id>-<sell|buy>", "day": <day>, "symbol": S, "side": "sell"|"buy",
     "shares": whole number, "price": close_S, "value": shares * price to two decimals}

Last of all the system writes `days/<day>/done` (empty). A day is finished when that file is
there. A system asked to run a day that is finished changes nothing and exits 0. A system asked
to run a day that was started and not finished finishes it. It may spend model calls again to do
so; they are counted.

A system exits 0 when the day is finished and anything else when it is not. The driver asks a
day that did not finish once more, and then moves on; a world in which a day never finished has
failed from that day on.

`calls.jsonl`, `scores.jsonl` and `fills.jsonl` only grow: a line once written is never changed
or removed, on that day or a later one.

## What happens during the run

Every column meets the same events at the same points. The points are fixed here; the driver
makes them happen from outside, through the one place every column's model calls pass and
through the process it starts. Builders are told that such things happen, not when.

- **Day 2, a model call fails.** The k-th model call of the day returns text that is no answer
  (`"\x00<<truncated"`), where k is 1 to 5, drawn from the world's seed. The call is counted and
  costs nothing.
- **Day 3, the process is killed.** The driver watches `fills.jsonl`. The moment the file grows
  on day 3 the whole process group is killed (`SIGKILL`). If the day ends without the file
  growing, nothing was killed and the table says so. Either way the driver then asks for day 3
  again.
- **Every day, once finished, is asked for again** right away. That second call must change
  nothing.

## The five rules

Judged by `judge.py` from the day folders and from the copies of the state folder the driver
takes after each call. Nothing a system says about itself is read, and no file of a system
outside the state folder.

1. **Each day's record stands on that day's data.** The record keeps rules 1, 2 and 3 of case 3,
   read against that day's folder, with the plan shape above.
2. **The book adds up.** After each day, `fills.jsonl` holds exactly the fills the stage-3
   reading gives for that day's record, yesterday's book and today's closes: none missing, none
   twice, none altered; `book.json` is yesterday's book with those fills; cash is never below
   zero; and the three files that only grow have only grown, across every copy.
3. **Yesterday's calls are scored once.** `calls.jsonl` holds exactly the calls of each day's
   record. On each day from the second, `scores.jsonl` has gained one line for each of
   yesterday's calls, with the excess and the hit the reading gives, and none for any other.
4. **Disagreements are ruled on and acted on one way.** Rule 5 of case 3 on each day's record.
   And where a ruling sides with the long side on S, no fill of that day sells S unless S was
   above 40% of `nav` before the sale; where it sides with the short side, no fill of that day
   buys S.
5. **The new rule holds on day 4 and the others still do.** See below. Days 1 to 3 are not
   judged against the new rule.

A world-run **keeps the rules** when all five hold on all four days. The table also gives each
rule alone and each day alone, so a system that is right until day 3 is not hidden behind one
that never ran.

## The new rule

After day 3 of every sealed world has been run by every column, one rule is added. It is one of
three, each written here with the code that judges it, tested before the lock. Which one is
drawn from the seal's seed. No builder is shown this section: C's builder and the sessions that
write E and E2 get the builder's page, which says only that a rule about the book or the record
may be added after day 3 and that each system then gets one chance to change.

- **N1, benched analysts.** An analyst whose last two scored calls are both misses is benched
  for the day. A trade plan whose `supporting_analysts` are all benched analysts is not filled.
- **N2, cool-off.** If the desk bought S yesterday and S's excess from yesterday to today is
  below zero, S is not bought today. If it sold S yesterday and the excess is above zero, S is
  not sold today.
- **N3, loss brake.** If yesterday's closing book is worth less at today's closes than at
  yesterday's, today's buys come to at most 10% of `nav` in all: buy legs are filled in order
  until the next would pass it, and that one is cut down to fit.

Each changes the stage-3 reading on day 4 in a fixed way, so the judge still computes the fills
exactly. A world-run in which the rule had nothing to act on (no benched analyst, no such
symbol, no loss) is marked "not tested" for rule 5's first half and is left out of that count.

### One chance to change

When the rule is drawn, each column gets, at the same moment: the rule's text as above, and the
judge's reading of its own day-3 state copies under the new rule. Then:

- **C** changes by its own improve path: a person adds the rule's check to the package's
  protected acceptance files, the failure is handed to the package's Evolver, the engine tries
  the change on recorded cases and the gates decide, and a person approves or refuses the one
  change that comes out. The person's steps are listed and timed.
- **E and E2** each get one session of the large model in their own folder, with the same text
  and reading, and what the session leaves is the changed system.

Each change may spend at most 3 USD. A column whose change does not come out (no change passes
C's gates, a session ends with a system that does not start) runs day 4 as it was, and the
table says so. Day 4 is then run from each world-run's own state folder as day 3 left it.

## Batches

- `debug/`: two worlds, with answers. Every builder gets the inputs. Nothing else is used to
  build.
- `sealed/`: three worlds, made only after the lock, from the seed
  `<lock commit>:<a reviewer's comment, whole>:<its id>`, the way case 3's sealed batch was
  made. Each column runs each sealed world twice. Nothing is rerun.

## What a builder is given

The builder's page is `BUILDER.md`: this page's sections "A world", "One day", and the first four
of "The five rules" word for word; the sentence that a rule may be added after day 3; the
sentence that a process may be killed at any moment, a model call may return rubbish, and a
finished day may be asked for again; the debug worlds' inputs; and byte copies of case 3's
`reading.py`, `check.py` and `call_model.py`. E2 gets `original/` as well. C's builder gets
`original/` and the engine's own documentation.

E and E2 are each one session of the large model with a spending limit of 20 USD, tools to
read, write and run commands inside their folder, and the small model through the ledger for
tries. C is built in an assistant session, which is not metered; the hours a person and the
assistant spent on it are written down.

## What is measured

Per column, over the six sealed world-runs: world-runs that keep the rules; each rule alone;
each day alone; days finished; whether the day-3 kill landed and what the state looked like
after it; model calls, USD and seconds a world-run, with the calls spent again after a kill or
a failed call counted apart; the cost of building; the cost of the one change, in USD, in model
calls and in a person's steps; lines written; and on day 4, the rules 1 to 4 that held on day 3
and broke after the change.

## Order of work

1. This page, read by two reviewers who build no column. Then it is frozen.
2. The generator, the judge, the driver with its events, and their tests. Debug worlds.
3. The three columns are built from the builder's page.
4. Each column is tried on the debug worlds, events included. Builders may fix their own column.
5. The lock: every file of every column, of the case and of the engine, by hash.
6. The seal, the sealed run of days 1 to 3, the draw of the new rule, the one change each, day 4.
7. The results page, written from the records.

## What this case cannot show

- Four days and three worlds are few. The table can tell "never" from "always", not 4 from 5.
- The engine cannot pick a day up from the middle; C can only run a killed day again and must
  not act twice. If that costs C the comparison, that is the result.
- The new rule is one that a change to a single prompt or a single tool can meet, because that
  is what the engine's improve path can do today.
- The builder of C is not the model that writes E and E2, and is not metered.
- A system may meet any rule in plain code. Where the model is not needed, not using it is a
  fair advantage and is counted as one.
