# A first comparison on a larger model

One run per state, on the three states of batch 1, with `claude-sonnet-5-5` through the Claude
Code command line on macOS, 2 USD a state. The bare-agent runs were held by `sandbox-exec` and say
so (`held_by` in their `run.json`); the two `satec` columns ran with the engine's default, which on
macOS is `sandbox-exec` too, and their files do not record it. One run per cell
says nothing about how often a column is right. Batch 1 is the public development sample; the
columns were written with its answers in view. What is answered, right, missed and false in the
table is the judge's (`bench/case1/judge.py`), from outside the system; seconds and cost are each
run's own (`run.json`). The counts of tool calls further down are in each `run.json`:
`tool_calls_by_name` is every call the run recorded, and where one of them was refused or blocked
before it was charged, `tool_calls_not_charged` names it, so the names add up to `tool_calls`
plus that one.

    python3 tools/scoreboard.py --results bench/case1/batch1/sonnet

| | script | bare-agent | bare-agent-shell | satec-v0 | satec-v1 |
| --- | --- | --- | --- | --- | --- |
| states answered | 3 of 3 | 3 of 3 | 3 of 3 | 1 of 3 | 1 of 3 |
| states right in full | 3 | 3 | 1 | 1 | 1 |
| conflicts_missed | 0 | 0 | 4 | 0 (1 of 3 recorded) | 0 (1 of 3 recorded) |
| conflicts_false | 0 | 0 | 4 | 0 (1 of 3 recorded) | 0 (1 of 3 recorded) |
| seconds, three states | 1 | 432 | 197 | 810 | 604 |
| usd, three states | 0 | 1.38 | 0.65 | 5.46 | 3.19 |
| human_minutes, hand_changed_lines | 0, 0 | 0, 0 | 0, 0 | 0, 0 | 0, 0 |

What each column was:

- `script`: `bench/case1/baseline.py`.
- `bare-agent`: `bench/case1/bare_agent.py`, one Claude Code run per state with Read, Glob and
  Grep, the contract's rules in its prompt.
- `bare-agent-shell`: the same with `--shell`: Bash, Write and Edit as well, in a copy of the
  state. The shell is not kept from the network; every command it ran is in `commands.json`, and
  none of them reaches for it.
- `satec-v0`: `projects/queue-desk` on the larger model, one task per state. Its tools read the
  state and compare two files; none merges.
- `satec-v1`: the same desk with the tool a model built for it (`built/`), and the lines on that
  tool the builder wrote into the desk's prompt.

What happened:

- The script and the bare agent without a shell are right on all three.
- The bare agent with a shell wrote a merge script of its own in each run. It named the right
  pull requests and files, and in two states gave the wrong line ranges for two conflicts, which
  the judge counts as missed and as false.
- `satec-v0` answered one state, rightly, for 1.26 USD (the bare agent: 0.49 on that state). In
  the other two it reached the 2 USD cap after more than twenty model calls and was stopped.
- `satec-v1` answered one state, rightly, with fifteen calls to the new tool, for 0.87 USD. In
  one state the model called a tool name that does not exist; the run was blocked, the error
  went to the builder, which brought no tool, and it ended there. In one it used the tool seven
  times and still reached the cap.
- The tool itself (`built/conflicts.py`): the builder, handed the `satec-v0` run that was
  stopped on `196-merged-unconfirmed`, wrote it in two attempts for 0.34 USD in 149 seconds
  (`built/builder.json`). It holds on all eighty cases of
  the contract as laid out (`contract_cases` there: the check was run on the tool after the
  builder was done, and says how), and is not the hand-written one in `tests/fixtures/tools/`.

What this does and does not show:

- The desk loses on how it runs, not on the tool. Each step of Act is a new model call that
  sends everything again, so the price grows with the number of steps; and the replies are a
  text protocol that the larger model left for its own tool-call form more than once, in earlier
  runs that are not in this directory. The blocked run here called `mcp__placeholder`, which is
  no tool of the desk's; the reply itself was not kept, so why it did is a reading and not a record
  (two small changes to `src/sate/act.py` came of that, with their tests).
- **The loop did not run by itself.** `satec-v1` was put together by a local script from the
  engine's own steps (copy the package, hand it to the builder, fence, bind). The engine's
  comparison before and after and its adoption did not run, and its trigger fired only after
  the blocked run, where the builder handed in no tool
  (`satec-v1/196-merged-unconfirmed/run.json`): a run stopped at its
  cap is not written down as an error, so nothing starts the builder there; and the comparison runs
  the desk on every case several times, which at this price was not affordable.
- A tool built to a contract and tested was right where a script written on the spot was not.
  That is one run of each.
