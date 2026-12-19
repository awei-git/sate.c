# The same loop with the builder told less

The loop of `../README.md` again, four times, each time with one more piece of what the builder's
prompt says beforehand taken out (`bench/case2/wire.py --less N`). The contract of the tool, the
failure and the feedback stay at every level. One run per level: the desk on `claude-haiku-5-5`,
the builder on `claude-sonnet-5-5`, the same state `dev/inputs/d1`, the same judge. `ladder.json`
and the folder of each level are the record.

| level | no longer told, on top of the level before | reached the question | retried answer | right on the board | usd, loop |
| --- | --- | --- | --- | --- | --- |
| 0 | nothing (`../README.md`) | yes | right | 3 of 3 | 0.136 |
| 1 | how the desk is to read the tool's answer and name a status | yes | right, tool called | 3 of 3 | 0.161 |
| 2 | that the desk sees every failing exit as 1 | yes | right, tool called | 3 of 3 | 0.145 |
| 3 | the three numbered steps | no | - | - | 0.103 known |
| 4 | the pattern for the path | no | - | - | 0.098 known |

    python3 bench/case2/scoreboard.py --results bench/case2/results/ladder/board

## What the runs show

At levels 1 and 2 the lines that tell the desk how to use the tool are the builder's own
(`less-1/change.diff`, `less-2/change.diff`; the two differ). In both the engine retried on the
input it had kept, the two older cases still passed, the task failed again with the tool emptied,
the judge found the retried answer right, and after approval the desk was right on the three
board states (`board/`), at about the cost of level 0.

At levels 3 and 4 the builder's run was not accepted, twice each, and the loop stopped before any
retry. Both ended at the check of the contract, on how the entry in `tooluse.yaml` is written:

- level 4 wrote the pattern for the path as `files/*`. The contract says only `<pattern>`, the
  other entries of that file use patterns of that kind for their paths, and the check takes
  regular expressions of one form only (`bench/case2/contract_check.py`);
- level 3 had the pattern and put the entry in the middle of the list. The check wants it last.
  That was said in the steps taken out at this level, and nowhere else.

In both, the builder had a second attempt and was told what the check had said of the first.
What is kept is the check's last word at each level, one line naming what was wrong and not what
would be right (`ladder.json`, `found_wrong`); what it said of the first attempts is not kept.

So the loop did not stop at writing the tool, nor at teaching the desk to use it. It stopped at
rules of form that the check holds and the contract does not state.

## What this does not show

- How often. One run per level.
- What each piece is worth by itself. Level 3 takes several things out at once, and nothing here
  says that putting any one of them back would let the loop through.
- Whether the tools written at levels 3 and 4 were right. The check stops at the entry, and a
  refused attempt's script is not kept.
- That the builder finds out which tool is missing, or that little is left to tell it. At every
  level the contract names the tool, its file, its arguments, its output, its exit codes and the
  shape of its entry, and the builder's package says which files it may write.
- Why levels 3 and 4 failed twice. What the check said of the first attempts is not kept, so the
  two failures of a level may differ; and the runs do not tell a check that says too little from
  a model that cannot mend what it is told.
- That levels 3 and 4 would go through if the contract stated the two rules.
- That the order matters less than it seems: level 3 was put in after level 4 had run, to tell
  the steps from the pattern. The levels are otherwise cumulative.
- Anything `../README.md` lists as not shown; all of it holds here too.

The answers to the two questions were the repository owner's, after reading the two changes.
Spent on the four levels with their board runs, as far as it is known: 0.58 USD
(`less-*/ledger.jsonl`). At levels 3 and 4 the ledger has the builder's cost and the first run's;
what the engine spent besides, if anything, it did not report.
