# Case 3: what is kept of it

A trading desk in which three analysts debate, moved out of an older program into a package. Of that
case this folder keeps what [case 6](../case6/) runs on: the generator of the made-up markets (`make.py`), the
one reading of a state and a record that generator and judge share (`reading.py`), the rules a record must
keep (`check.py`, `judge.py`), and the call of the small model with its ledger (`call_model.py`). `original/` is
the old program's debate, byte for byte; of
`run_package.py` only the keeper of the ledger is used, by case 4's adapter: the package it ran is on the branch.

The comparison the case was first made for, and its runs, are not on `main`: they are on the branch
`claude/case3-migration`. The rest of this page is that case's contract as it was frozen, the sections the scripts refer to.
Where it says *column*, it means a system under test. What it points to and is not here (the calibration, the repair
batch, the tables of results, the letters of the systems compared) is on that branch.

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
