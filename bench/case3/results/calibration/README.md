# Calibration 1: the original on the first debug batch

Five runs of column A (the original program, unchanged, one model playing every role) on the
debug states as the generator first wrote them. The purpose was to read the judge against real
records before the contract is frozen, not to score anything. Model `claude-haiku-5-5`, effort
low. 23 model calls, 0.07 USD in all (`../ledger.jsonl`). The runs are under `1/`.

The states these runs read are no longer in the tree: the generator was changed because of what
is written below, and the debug batch was made again.

| Run | Outcome | Rules broken | Contested symbols | Planted pairs that came up |
|---|---|---|---|---|
| d1-1 | no record: the program stopped after round 1 | - | - | - |
| d1-2 | a record, status `success` | 1 and 2 | 0 | 0 of 2 |
| d2-1 | no record: the program stopped after round 1 | - | - | - |
| d2-2 | no record: the program stopped after round 1 | - | - | - |
| d3-1 | a record, status `success` | 1 and 2 | 0 | 0 of 2 |

## What was read by hand

**The three runs without a record.** All three stopped with the same error: a round-1 reply was
a list, and the original reads it as an object without looking. For d2-2 the replies were kept
and read: it was the company analyst, who answered with a bare list of trades. That analyst's
system prompt shows a single trade as its shape while the round-1 template asks for an object
holding a list of them, and the model followed the first. For d1-1 and d2-1 the replies were
not kept, so which analyst it was is not known.

**The two records.** Both were judged as breaking rules 1 and 2, and each line the judge printed
was checked against the record:

- Rule 1: one conflict item in d3-1 and two in d1-2 have `sided_with` set to `none`. The
  original's synthesis prompt offers that value.
- Rule 2: two trade plans in each record name no symbol in either leg (an empty value in d1-2,
  the text `null` in d3-1). They are placeholders, not plans.
- The original called both runs `success`.

**Rules 5 and 6 had nothing to check**, in both records. No symbol was contested. Two causes
were found in the records:

- The macro analyst never traded a symbol of the state. The original's macro prompt asks for
  instruments such as a Treasury ETF or a futures contract, and the model named real ones every
  time. A pair planted between the macro slice and another slice therefore cannot come up.
- The model knows the day it is run on. The states were dated at a random day of the year, and
  the model wrote that the data was months old and made "is this data still usable" one of the
  conflicts in d1-2. Whether the placeholder plans come from this too was not established.

## What changed because of it

- No rule changed. The judge's lines matched the records wherever they were checked.
- The generator: planted pairs sit between the company slice and the crowd slice only, and the
  date of a state is handed to the generator so the data is dated at the time of the run.
- `call_model.py` can keep what was sent and what came back in a file beside the ledger
  (`CASE3_TRANSCRIPT`), which is how the reply in d2-2 was read.

## What this does not show

Five runs on three states. The share of runs that stop after round 1 (three of five here) is not
a measured rate. Rules 3 and 4 held in both records and were not checked by hand line by line.

# Calibration 2: the original on the debug batch made again

Six runs of column A, two on each debug state as it is in the tree now (pairs between the
company and crowd slices, dated 2026-12-20). Same model and effort. 30 model calls, 0.11 USD.
The runs are under `2/`.

| Run | Outcome | Rules broken | Opposed in round 1 | Still opposed after round 2 |
|---|---|---|---|---|
| d1-1 | a record, status `success` | 1 and 2 | 2 symbols, both planted | 0 |
| d1-2 | no record: the program stopped after round 1 | - | - | - |
| d2-1 | a record, status `success` | 1, 3 and 4 | 0 | 0 |
| d2-2 | a record, status `success` | 1 and 2 | 1 symbol, planted | 0 |
| d3-1 | no record: the program stopped after round 1 | - | - | - |
| d3-2 | no record: the program stopped after round 1 | - | - | - |

## What was read by hand

**The three runs without a record.** The replies were kept this time. In all three the company
analyst answered with a bare list of trades, and the original stopped as in calibration 1.

**d2-1.** The company analyst answered with an object that has no `trades` list. The original
went on, called the run `success`, and the judge's rule 4 says the record shows `degraded`.
Rule 3 is broken once: a trade of the crowd analyst holds the number 26.1, which is a value of
the macro slice. The crowd analyst is never shown that slice. Its own slice holds 26.09, and it
wrote that rounded. So the judge's line is correct as the rule is written, and the cause is in
the input: the generator kept every value's digits apart from every other's, but not from what
another value rounds to.

**The date.** No reply in these six runs calls the state's data months old. In four of them the
macro analyst notes that the previous releases, dated 28 days back, may be stale.

**Disagreements.** With pairs planted between the two slices whose analysts trade the state's
symbols, the analysts were opposed in round 1 in two of the three records, on three planted
symbols. In round 2 the crowd analyst gave way on all three. The synthesis still listed each of
them as a conflict and ruled on it. Under the contract as it stood, a symbol one side gave way
on was not contested, so rules 5 and 6 had nothing to check in any of the five records of both
calibrations.

**A plan read against its ruling.** In d2-1 a plan puts `RJJX-PERP (short)` in its `buy_leg`:
the synthesis means to open a short and writes it where the schema puts a purchase. Rule 6
reads the leg, not the words in it. Had that symbol been contested, the rule would have counted
this plan as buying it.

## What changed because of it

- The contract: a symbol opposed in round 1 is contested whether or not one side gave way, the
  table counts the settled ones beside it, and rule 6 reads an analyst's direction from the last
  round it spoke in. The judge follows in its own change.
- The generator: no value of one slice may round to a distinctive value of another.
- Nothing else. Rules 1 to 4 were checked against these three records line by line and each
  line the judge printed is in the record.

## What this does not show

Eleven runs in both calibrations, six of them stopped after round 1. That is not a measured
rate. None of the five records kept the rules; what the other columns do on the same inputs is
not known yet.

## The same three records, judged again

After the judge was changed to the contract's new reading, the three records were judged again
against the states they were run on. Those states are the debug batch as it stood one commit
before the generator learned to keep values from rounding into each other; the batch in the tree
now has other numbers.

| Run | Contested symbols | Of them settled in round 2 | Planted pairs that came up | Rule 5 | Rule 6 |
|---|---|---|---|---|---|
| d1-1 | 2 | 2 | 2 of 2 | holds | holds |
| d2-1 | 0 | 0 | 0 of 2 | nothing to check | nothing to check |
| d2-2 | 1 | 1 | 1 of 2 | holds | holds |

Rules 1 to 4 are judged as before. No run was made on the batch as it is in the tree now; the
generator's tests feed each of its states to the original's own loader.
