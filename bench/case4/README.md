# Case 4: what is kept of it

The same desk over four days that feed each other: calls are scored the next day, a book of shares is
kept, a model call fails, the process is killed in the middle of a day, and a rule is added for day 4. Of that
case this folder keeps what [case 6](../case6/) runs on: the generator of the worlds (`make.py`, `sample.py`), the
arithmetic of a day (`stages.py`, `new_rule.py`), the driver that makes the faults happen (`drive.py`, `events.py`,
`model.py`, `checkpoint.py`), the judge (`judge.py`), the adapter that runs the package for a day
(`run_package.py`) and the way a change to it is told and settled (`change_package.py`). `debug/` and `sealed/` are
two small batches of worlds the tests use; `original/` is the old program, byte for byte.

The comparison the case was first made for, and its runs, are not on `main`: they are on the branch
`claude/case4-days`. The rest of this page is that case's contract as it was frozen, the sections the scripts refer to.
Where it says *column*, it means a system under test. What it points to and is not here (the table of results, the
page the builders were given, the letters of the systems compared) is on that branch.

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
