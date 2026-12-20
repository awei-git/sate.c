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
