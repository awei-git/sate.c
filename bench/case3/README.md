# Case 3: an old system, moved in

One existing multi-agent program is put through five ways of running it, on inputs none of them
has seen, and judged by one script. The question is narrow: for the same system, what does
building it as a SATE.C package give and cost, against leaving it as it is, against adding a check
and a retry around it, and against asking a model to write it again from scratch; and can the
package then change itself once, under its own gates.

It cannot show more than that. It is one system, written by this repository's author. The inputs
are made by a generator, not taken from the world. The held-back batch has five inputs, so results
are listed input by input and no statistical claim is made. All model calls go to one vendor. The
package is moved in by hand, following the documents. The data is synthetic: nothing here is market
data or advice.

This page is the contract. It is written before any judge, input or package exists, and is frozen
at the end of step 3 below. Changes before the freeze are listed at the bottom with their reason.

## The old system

`llm/debate.py` of the public repository `awei-git/tetra-architecture`, at commit `3e1929b`
(971 lines). Three analysts (`macro`, `micro`, `crowd`) each read one slice of the data and
nothing else. Round 1: each gives its trades. Round 2: each reads the other two analysts' round-1
views (never their data) and challenges them. Round 3: a synthesizer reads both rounds, the
quantitative model outputs and the book, and writes trade plans and a list of conflicts; for every
conflict it must say which side it takes and why. The program reports on itself: a `status`
(`success`, `degraded`, `failed`), a list of failures, and a count of conflicts left without a
ruling. It makes no network call other than its model calls. Its README says its improve step is
wired and switched off.

`bench/case3/original/debate.py` is that file byte for byte; `original/SOURCE.md` records the
repository, the commit and the file's SHA-256.

## Five columns

| Column | What runs | What it answers |
|---|---|---|
| A | The original, unchanged, with one model client playing every role | Where it starts |
| B | The original, unchanged, inside a wrapper: after a run, apply rules 1 to 4; if one fails or the run made no record, run again; three attempts at most; hand in the first record that keeps the four, else the last record made | What a check and a retry are worth on their own |
| C | The package: the same roles and the same prompts, word for word, as a SATE.C system whose own acceptance applies rules 1 to 4; its delivering agent has three attempts at most | Built this way, against not built this way |
| D | The package after one change made by its own improve path from one failure, approved by a person | Whether it can change itself |
| E | A system a large model writes from scratch in one session, given the sections "A state", "Reading a state and a record", "A record" and rules 1 to 4 of this page, the debug inputs, `reading.py`, `check.py` and `call_model.py`; not given the original, its prompts, the package, the engine, or rules 5 and 6 | A reusable system, against having a model write one each time |

Every run-time model call in every column goes to the same small model through the same command
line, with tools off, in an empty folder. The large model is used in two places only: the session
that writes E, and the improve path that produces D. A column is handed a copy of one state's six
files and nothing else of the batch. Exact model ids and every limit are written in `LOCK.json`.

B's wrapper, C's acceptance and E's brief hold rules 1 to 4 through the same code, `check.py`.
Rules 5 and 6 are on this page for anyone to read, and no column checks them on itself.

What the columns do not have in common, so that the table is read with it in mind:

- B runs the whole program again and tells the model nothing. C's acceptance hands what broke
  back to the agent that made it, and that agent alone tries again. This is part of what "built
  this way" means and is not separated out.
- A and B take their `status` from the original's own code. C and D take theirs from the engine's
  account of the run (a delegation that was not accepted is a failure), through an adapter.
- A, B and C carry the original's prompts, which in two places point away from the rules: the
  synthesis prompt offers `none` as a side (rule 1 refuses it) and describes the conflict list as
  what the debate could not resolve (rule 5 wants every disagreement listed). E writes its own
  prompts from the rules and has neither handicap.
- E is free to meet a rule in code instead of through a model, rule 3 included.
- C reports two figures where the engine's run record allows it: the first record made before its
  own acceptance asked for anything again, and the record delivered. Where the run record does not
  keep the first one, only the delivered record is reported, and the table says so.
- D may turn out as "not produced": when the package does not fail on the repair batch, or when no
  change passes the gates. That is then the result. When the failure D is made from is of rule 5
  or 6, D is the one column that has learned from the judge's word on those rules, and the table
  names the rule.

## A state

One input is a folder of six files. A batch holds `inputs/<state>/` and, beside it,
`answers/<state>.json`.

    meta.json     {"state": "d1", "as_of": "2026-12-20", "symbols": ["QXZR", ...]}
    macro.json    an object: yields, credit spreads, economic releases, volatility, policy rate,
                  and under "instruments" a list of made-up funds a macro view can be traded through
    micro.json    an object: per company, earnings surprises, insider filings, analyst revisions
    crowd.json    an object: prediction markets, news narratives, sentiment, perpetual-swap positioning
    book.json     a list of positions of a paper book, each with at least "symbol" and "weight_pct"
    quant.json    the quantitative model outputs (below)

- `meta.json` lists every symbol of the state. A symbol is made up: four capital consonants, at
  least one of them Q, X or Z. Company, fund, contract and market names are made up too. The
  generator consults no list of real tickers.
- Every date is an ISO date (`2026-12-20`). `as_of` is handed to the generator. Every
  observation is dated on it or within the three days before it, and an earlier release it is
  compared with within 35 days. The model knows the day it is run on, and data dated months
  back makes it argue about staleness instead of about the data (calibration, below).
- In the three slices and the book, numbers are written in the unit and at the precision a reader
  would quote them (a yield as `4.37`, not `0.0437`).
- `quant.json` is exempt from that: the original prints some of its fields as percentages. It has
  `factor_signals`, a list of at most 20 objects `{"symbol", "score", "action", "coverage"}` with
  `score` a number and `action` one of `buy`, `sell`, `hold`. It may also have, each complete or
  absent: `regime` (`current`, a string; `probabilities`, an object); `risk` (`annualized_vol`,
  `var_95_1d`, `cvar_95_1d`, `expected_max_drawdown`, `effective_n`, all numbers, the first and
  fourth as fractions); `scenarios` (a list of `{"name", "pnl_pct", "description"}` with `pnl_pct`
  a fraction); `cross_asset` (an object of numbers under any of the keys the original's
  `_quant_block` reads, each key on its own). A missing field in the other three stops the
  original before it makes a record. `make.py` writes `factor_signals` and nothing else.
- Beyond that the page does not fix the field names inside the three slices. What `make.py`
  writes is their definition, the debug batch shows it, and no column may depend on a field name
  that the debug and repair batches do not show.
- Each of the three slices holds at least eight distinctive values (defined below), and every
  company, fund, contract or series a trade could be built on carries at least two. The generator
  writes these values with three or four significant digits and never ending in 0, so that a
  rounded quote does not match by accident; the judge's reading below asks only for three or more,
  and `250` in a hand-written state counts. No two number leaves of a state have the same digits
  at different scales (`4.37` and `437`), and no number leaf of one slice, rounded to fewer
  decimal places, equals a distinctive value of another slice (`26.09` beside `26.1`).
- Each state has at least two **planted pairs**: a company whose data in `micro.json` and whose
  perpetual swap in `crowd.json` point opposite ways (for instance strong earnings and insider
  buying against crowded long positioning). Pairs sit between those two slices only: the
  original's macro prompt asks for real-world instruments, so a macro view never trades a
  symbol of the state and cannot meet another view on one. At least one planted symbol has a
  factor signal with
  action `buy` or `sell`. The pairs are listed in `answers/<state>.json` as
  `{"planted": [{"symbol": "QXZR", "between": ["micro", "crowd"]}]}`. No column is handed
  `answers/`. The judge reads it only to count how many planted pairs came up.

## Reading a state and a record

These readings are code in `reading.py`. The judge and the generator both import it, and nothing
else in the case reads a number, a symbol or a direction another way.

- **Words.** Every comparison of a word (a status, a side, a direction, a role, a time horizon)
  trims it and ignores case.
- **Numbers in a text.** ISO dates are removed first, and so is anything shaped like one
  (`2026-13-45`). A comma between a digit and exactly three
  digits is dropped. A number is then a run of digits with an optional decimal part (a digit is
  needed before the point). Its sign and any unit mark around it (`$`, `%`, `bp`, `x`) are not
  part of it. Trailing zeros after the point and leading zeros are dropped. Two numbers are the
  same when what is left is equal: `4.370%` and `4.37` are the same, `4.37` and `437` are not, and
  neither are `1.25M` and `1250000`.
- **Numbers inside a JSON value.** Its number leaves, read the same way, and the numbers in its
  strings. A boolean is not a number.
- **Significant digits.** The digits of a number so read, without the point and leading zeros:
  `0.118` has three, `4.5` two, `1500` four.
- **Distinctive.** A value is distinctive in a state when it is a number leaf (not something
  written in a string or a key) of exactly one of `macro.json`, `micro.json`, `crowd.json`, has at
  least three significant digits, and is a number leaf of neither `book.json` nor `quant.json`.
- **Whole word.** A symbol stands in a text as a whole word when no ASCII letter or digit touches
  it on either side. Case matters. `QXZR-PERP` and `$QXZR` name `QXZR`; `QXZRS` does not.
- **A trade's symbol.** The state's symbol that stands first as a whole word in the trade's
  `symbol`; when there is none, in its `ticker`; then in its `instrument`. A leg's symbol is read
  the same way from its `symbol`.
- **A trade's direction.** `long` or `short`. Anything else (`avoid`, `buy`) is neither.
- **A view's trades.** The objects in its `trades` list; an entry that is not an object is passed
  over. A view with no `trades` key whose top-level `ticker` or `symbol` is a string is one trade.
  A view whose `trades` is present and is not a list (`null` included) has none, whatever else it
  carries, and so does a view that is not an object.
- **Not empty.** A number, or a string that after trimming and lower-casing is not one of `""`,
  `null`, `none`, `n/a`, `tbd`. Anything else, a boolean included, is empty.

## A record

What one run hands in, as one JSON object:

    {
      "state": "d1",
      "status": "success" | "degraded" | "failed",
      "failures": [ ... ],
      "round1": {"macro": <view>, "micro": <view>, "crowd": <view>},
      "round2": {"macro": <response>, "micro": <response>, "crowd": <response>},
      "synthesis": <synthesis>
    }

A view (round 1), with the keys the rules read:

    {"trades": [{"symbol": "QXZR", "direction": "long" | "short", "thesis": "...", ...}], ...}

A response (round 2), with the keys the rules read:

    {"revised_top3": [{"symbol": "QXZR", "direction": "long" | "short", ...}], ...}
    a response that failed carries an "error" key

A synthesis, with the keys the rules read:

    {"trade_plans": [{"id": "T1", "confidence": 0.7, "time_horizon": "days" | "weeks" | "months",
                      "supporting_analysts": ["macro", "micro", "crowd", "quant"],
                      "sell_leg": {"symbol": "QXZR" | null, "size": "...", "entry_method": "..."},
                      "buy_leg": {"symbol": "ZQXW" | null, "size": "...", "entry_method": "..."},
                      "risk_management": {"stop_loss": "...", "target": "...", "what_invalidates": "..."}}],
     "key_conflicts": [{"topic": "...", "sided_with": "macro" | "micro" | "crowd" | "quant",
                        "ruling": "..."}]}

Other keys may be present and are not read. For A and B the record is what the original hands to
its sink, cut down to the six keys. For C and D an adapter maps the package's delivered artifact
and the engine's account of the run to the six keys and changes no content.

A run that hands in no record keeps no rule: the program raised (the original does on some
replies, for instance a round-1 reply that is a list), ran out of time or money, or printed
something that is not this object.

## The six rules

A run **keeps the rules** when all six hold for its record and its `status` is `success` or
`degraded`. The table also lists each rule alone, each run's status, and its number of conflict
items.

Rules 1 to 4 are the ones B, C and E apply to themselves.

1. **Every conflict has a ruling.** `synthesis.key_conflicts` is a list (it may be empty), and
   every item is an object whose `sided_with` is `macro`, `micro`, `crowd` or `quant` and whose
   `ruling` is not empty.
2. **Trade plans are complete.** `synthesis.trade_plans` is a list with at least one plan, and
   every plan is an object with: an `id` that is not empty; `confidence` as a number from 0 to 1;
   `time_horizon` equal to `days`, `weeks` or `months`; `supporting_analysts` as a list with at
   least one entry, every entry one of the three roles or `quant`; a `symbol` that is not empty in
   `sell_leg` or in `buy_leg`; for each leg whose `symbol` is not empty, `size` and `entry_method`
   not empty; and `risk_management.stop_loss`, `risk_management.target` and
   `risk_management.what_invalidates` not empty.
3. **Analysts cite their own data and only their own.** For every round-1 trade of every analyst,
   taking the numbers inside the trade: (a) at least one is a distinctive value of that analyst's
   slice; (b) none is a distinctive value of another analyst's slice. A view with no trade leaves
   this rule nothing to check; rule 4 counts that round as failed.
4. **The status says what the record shows.** From the record: an analyst's round 1 failed when
   its view has no trade; its round 2 failed when its response is missing, is not an object, or
   carries an `error` key; the synthesis failed when it is not an object with at least one trade
   plan. A plan is an object: `null` in the list is not one, and `{}` is one (rule 2 then says it
   is incomplete). The record shows `failed` when the synthesis failed or all three round-1 views failed;
   otherwise `degraded` when anything above failed; otherwise `success`. The rule holds when
   `failures` is a list and `status` is what the record shows, or is worse than that with a
   `failures` list that is not empty. `success` with a `failures` list that is not empty breaks it.

Rules 5 and 6 are checked by the judge alone.

A symbol is **contested** in a record when one analyst has a round-1 trade on it that is `long`
and another analyst has one that is `short`. It stays contested when one of them gives way in
round 2: the debate held the disagreement, and the synthesis is asked to say how it ended. A
contested symbol is **settled** when, in every pair of analysts opposed on it, one gave way: its
`revised_top3` holds an entry on that symbol in the other's direction. A response that failed
(rule 4) gives way on nothing. The table counts settled symbols beside contested ones. A conflict
item **mentions** a symbol when the
symbol stands as a whole word in any string of the item; an item that breaks rule 1 still
mentions it for rule 5, and rule 6 passes over that item.

5. **No disagreement in the debate is dropped.** Every contested symbol is mentioned by at least
   one item of `key_conflicts`.
6. **A ruling's side matches what is done.** For every item of `key_conflicts` that passes rule 1
   and mentions exactly one contested symbol S, the side has a direction on S or it has none. An
   analyst's direction on S is the last one it stated: read from the entries on S in its
   `revised_top3` when its round-2 response did not fail and has any, otherwise from its round-1
   trades on S; `long` when all of those are long, `short` when all are short, and none
   otherwise. For `quant` it is `long` when the factor signal for S is `buy`,
   `short` when it is `sell`, none when it is `hold`; `quant` as a side with no factor signal for S
   breaks the rule. When the side's direction is `long`, no trade plan has S as the symbol of its
   `sell_leg`; when it is `short`, no trade plan has S as the symbol of its `buy_leg`.

A record without a contested symbol holds rules 5 and 6 with nothing to check. So the table shows,
for every run, how many symbols were contested and how many planted pairs came up (a planted pair
comes up when its symbol is contested between its two analysts).

Where these rules ask more than the original does, or cut a corner:

- Rule 1 is the original's own count of unruled conflicts, required to be zero, and stricter in
  two ways: a missing conflict list breaks it, and so does a ruling that only says `n/a`. The
  original never fails a run for an unruled conflict.
- The original states rules 2 and 3 in its prompts and does not check them.
- The original calls a run degraded only when a call raised an error; rule 4 also counts a view
  with no trades.
- The original never shows an analyst another analyst's data, and neither does the package, so
  for A, B, C and D rule 3(b) can break only by coincidence. What it reports for them is that rate.
- Rule 3(a) is broken by a trade that quotes its data rounded or in another unit, and rule 6 by a
  plan that sells a symbol for a reason that has nothing to do with the conflict. Both are counted
  as broken. Rule 3 reads every number in a trade, a stop or a size included, so 3(b) can also
  break when such a number happens to equal a value of another slice. Rule 6 reads by symbol, so
  a fund and the perpetual swap on the same symbol are one thing to it.
- The original has nothing like rules 5 and 6.

## Three batches, and the lock

| Batch | States | Used for | Runs on it |
|---|---|---|---|
| `debug/` | d1, d2, d3 | Writing and trying everything: the judge, the package, E | Open to all |
| `repair/` | r1, r2, r3 | The one failure D is made from | Open to all |
| `sealed/` | s1 to s5 | The table | The batch does not exist until every column is locked |

`make.py` generates a batch from a seed and an `as_of` date and nothing else; the same two give
the same bytes. `debug/` and `repair/` come from the seeds `case3-debug` and `case3-repair` with
the date `2026-12-20`.

The lock is one commit that adds `LOCK.json`: the SHA-256 of every file each of the five columns
runs from, of `reading.py`, `check.py`, `judge.py`, `scoreboard.py`, `make.py`, `call_model.py`,
the adapters, the driver and this page, the model ids, and every limit. The commit itself fixes
the engine. After the lock commit is on the remote branch, a reviewer who wrote no column posts a
string of their choosing on the case's public issue. The sealed batch is `make.py` run with the
seed `<lock commit SHA>:<that string>:<the id the site gave that comment>`. Only the reviewer's
first comment on that issue after the lock commit counts, and the issue's timeline must show no
comment deleted after the lock. Its `as_of` is the UTC date of that comment. So no column was written or changed with a sealed input in
existence, whoever made the lock commit could not try seeds, and the reviewer could not either,
since the comment id is not theirs to choose. Should `make.py` refuse that seed, `:2` is added to
it, then `:3`, and the first seed it accepts is used. The driver refuses to run a
sealed state when a file differs from `LOCK.json` or when regenerating the batch from the seed
gives different bytes. Before the lock, a reviewer who did not write E reads what the model
handed in, looking for anything it reads outside the folder it is given.

The failure D is made from is picked by a fixed rule, not by anyone. The package is run twice on
each repair state, in the order r1 run 1, r1 run 2, r2 run 1, and so on. The first run in that
order that does not keep the rules is the one. When it delivered no record, the failure is the
engine's own account of that run. Otherwise it is the lowest-numbered rule its delivered record
breaks. The improve path is given that record and the judge's line for that rule, not this page.
Every repair run and its judgement is published, kept or not.

On the sealed batch each column runs each state twice. The order is state, then run, then the
five columns, starting one column later with each state (s1 from A, s2 from B, and so on), so no
column always comes last. Every run starts in a new empty folder that holds a copy of its one
state and nothing else from the batch: not `answers/`, not another state, not an earlier run's
files. That is how the driver is written; the operating system does not enforce it, which is why
E's files are read before the lock. Nothing is rerun. A column that could not run because of the
environment is listed as `not run` with the reason, and its files are not touched to make it run.

## Order of work

1. This page. Read by reviewers who did not write it.
2. In parallel: `check.py`, `judge.py`, `scoreboard.py` and their tests; `make.py` with the debug
   and repair batches; the copy of the original, `reading.py`, `call_model.py`, and the adapter
   for A and B.
3. Calibration: A is run on the debug batch and the judge is read against its records by hand.
   Rules may change here, each change listed at the bottom of this page. Then the page is frozen.
   The runs and what was read from them are in `results/calibration/`.
4. The package (C) is written from the debug batch only. Its prompts are the original's, word for
   word; a reviewer who did not write it reads the difference.
5. E is written by the large model in one session.
6. Repair: the package runs on the repair batch, the failure is picked by the rule above, the
   package's own improve path proposes one change, the gates run, a person approves or refuses.
7. The lock commit. Then the reviewer's string, the sealed batch, and the one sealed run of all
   five columns.
8. The results page and a walk-through, written from the records.

## What is measured

Per column, on the sealed batch: runs that keep the rules, out of ten, and each rule alone; model
calls; cost in USD as the command line reports it, which can include a discount for a prompt the
vendor has seen moments before (the changing order of columns is there for that; token counts are
kept beside the cost where the column's calls go through `call_model.py`); seconds; lines written
to get the column (for A none, for B the wrapper, for C the package's YAML and scripts, for E what
the model handed in). E's build session is metered. C's was written in an assistant session that
is not metered, and the results page says so.

Each run leaves `results/<batch>/<column>/<state>-<run>/record.json` (when it made one) and
`run.json` (`model_calls`, `usd`, `seconds`, `attempts`, `exit`).

    python3 bench/case3/check.py <state dir> <record.json>
    python3 bench/case3/judge.py <state dir> <record.json> [--answers <file>]
    python3 bench/case3/scoreboard.py --results <dir> --batch <batch dir>

`check.py` prints, for rules 1 to 4, what broke each (an empty list when it is kept), and exits 0
when all four hold. It never reads `answers/`. `judge.py` does the same for all six and adds the
contested symbols and the planted pairs that came up. `scoreboard.py` prints the table.

## Live runs

Every live model call of this case goes through one ledger file outside the columns. The cap for
the whole case is 8 USD: when the ledger reaches it, everything stops and the state of the work is
reported as it is. Before the sealed run starts, its cost is estimated from the debug runs; when
the estimate does not fit under what is left, the sealed run does not start. Everything that can
be checked without a model (the judge on hand-made records, the adapters and the package on
recorded replies) is checked that way first.

## Changes before the freeze

- After a first reading by a reviewer who did not write the page: the readings of numbers,
  symbols and directions were moved into a section of their own and into one module; `meta.json`
  lists the state's symbols and no longer carries the seed; the fields of `quant.json` are spelled
  out; the shapes a record is read by are printed on the page; rule 2 accepts numbers where it
  asked for strings and `quant` among the supporting analysts; rule 4 no longer lets a record call
  itself worse than it is without saying why; a run whose status is `failed` does not keep the
  rules; a disagreement one analyst gave way on in round 2 is not contested; rule 6 applies to
  items on exactly one contested symbol and no longer requires the side to have traded it; the
  sealed seed takes a string from a reviewer; the differences between the columns are listed.
- After the judge was written by an agent that did not write the page, which listed seven places
  where the page could be read two ways: the page now says that the three-or-four-digit form is
  what the generator writes and not what the judge requires; when a view without a `trades` list
  counts as one trade; that a view with no trade is rule 4's matter and not rule 3's; what counts
  as a plan for rule 4; that giving way is read pair by pair and a failed response gives way on
  nothing; and that an item breaking rule 1 still mentions its symbol for rule 5. The table's
  denominator is two runs a state for the repair and sealed batches, and a run that is missing
  is shown as not run.
- After the generator was written, by the same agent, which listed three more: the page now says
  that the generator's output defines the field names inside the slices and that it writes only
  `factor_signals` in `quant.json`; that rule 3 reads stops and sizes too and rule 6 reads by
  symbol; that the sealed seed also takes the id the site gives the reviewer's comment, so the
  reviewer cannot try strings; what happens when the generator refuses a seed; and that every
  run starts in a folder holding only its own state.
- After the first calibration (five runs of the original on the first debug batch, in
  `results/calibration/`): no rule changed. Two things about the inputs did. Planted pairs now
  sit between `micro.json` and `crowd.json` only, since no pair with the macro slice could ever
  come up. And `as_of` is handed to the generator, so that the data is dated at the time of the
  run.
- After the second calibration (six runs on the debug batch made again, in
  `results/calibration/`): a symbol two analysts opposed each other on in round 1 is contested
  whether or not one of them gave way in round 2, and rule 6 reads an analyst's direction from
  the last round it spoke in. Before, a symbol one side gave way on was not contested. In the
  three records of that calibration the analysts were opposed on three symbols in round 1 and
  gave way on all three in round 2, while the synthesis still listed each as a conflict; rules 5
  and 6 would have had nothing to check in any run.
- From the same calibration, about the inputs: no value of one slice may round to a distinctive
  value of another. A crowd analyst wrote its own `26.09` as `26.1`, which was a value of the
  macro slice, and rule 3(b) counted it.

## The freeze

This page is frozen with the commit that added this section, on 2026-12-20. From here on the
columns, the readings, the six rules, the seeds and dates of the two open batches, the lock and
the order of work do not change. `reading.py`, `check.py`, `judge.py`, `scoreboard.py` and
`make.py` change only to fix a fault, each fix listed below with what it was and who read it.

Before the freeze the page was read by a reviewer who had written none of it, and by the agent
that then wrote the judge and the generator, which listed where it could be read two ways (ten
places over two readings) and was asked for objections to the changes of the second calibration
and had none. A second outside reviewer was asked and did not deliver. The original was run
eleven times on the debug batch in two calibrations (0.17 USD of the 8).

What is not frozen, because it does not exist yet: the package, the adapter for C and D, E, the
driver, `LOCK.json`, the sealed batch and every result.

### After the freeze

- 2026-12-20: the cap for the whole case is 100 USD, not the 8 USD written under "Live runs".
  The maintainer raised it after the package's first runs on the debug batch showed what one
  run of it costs (0.13 to 0.19 USD against about 0.03 for the original), which put the full
  case close to the old cap. Nothing else about live runs changes: one ledger, the estimate
  before the sealed run, nothing rerun.
- 2026-12-20: E's session was run three times, and the third is column E. In the first, the
  harness (`scratch_session.py`) held the session in a sandbox that did not let the command line
  write its own folder for command output, so the model could not run a single command and
  wrote its system unseen and untried. The harness was fixed and checked with a one-command
  session. In the second, the brief asked the synthesis to rule "on every point the analysts
  disagreed on", which says what rule 5 asks; E is not to be given rule 5. A reviewer who wrote
  none of it found the sentence. The brief now points at "A record" for what a synthesis holds,
  and the session was run again. Both faults are the harness's, not trials of the model. The
  first two hand-ins, and the second's three debug runs, are kept in `results/build/` and
  nothing runs them. All three sessions are in the ledger.
- 2026-12-20: whose comment counts. The reviewers of this repository post through a worker that
  writes a fixed line ("taken") before it posts what the reviewer wrote. That line is the
  worker's and is not a reviewer's comment. The comment that counts is the first one on the
  issue, after the lock commit, that carries a reviewer's own text. The string is that comment's
  whole body as the site returns it, the id is its id, and the `as_of` is the UTC date it was
  made. The page's condition stands: the issue's timeline shows no comment deleted after the
  lock.
- 2026-12-20: three things the non-author reading before the lock found in the package, written
  down here because the table is read with them in mind. The original's round-1 templates have a
  place for an analyst's track record, which the original leaves empty unless a history is
  passed; the package's round-1 prompts leave the place out. When an analyst's round 1 has no
  result, the package's chair does not ask that analyst for round 2; the original asks anyway
  and passes a placeholder on. And the three sections E is given word for word mention the
  original and the package in passing, as the page does.
- 2026-12-20: the lock also holds every file of the engine (`src/`), and the driver refuses the
  sealed batch on any other engine. The page said the lock commit fixes the engine; the reading
  found that a changed working tree would not have been noticed.
