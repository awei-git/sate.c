# tool-by-request

For teams that cannot give an agent a shell: when a tool is missing, a second agent writes it to a
contract, it has to pass tests it is never shown, a person says yes once, and from then on it is there.

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m venv .venv && .venv/bin/pip install pyyaml
.venv/bin/python apps/tool-by-request/run.py
```

This replays a recorded run: no model, no account, no cost, a few seconds. It prints:

```text
The task: total the columns amount, shipping and tax of a table file.

1  The desk answers: amount not_computed, shipping not_computed, tax missing
2  It is told that this is wrong for amount, shipping
3  A builder writes table.sum, and it passes 26 hidden tests
4  Tried on a copy: 3 of 3 cases pass with it, 2 without, and the task fails again when the tool is made to say nothing
5  The owner is asked, and says approve (given by this script; otherwise a person writes that file)
6  The same task again: amount 84127.12, shipping 449.07, tax missing
```

With `--answer reject` the tool is turned down, and the answer stays wrong.

**In one sentence:** an agent that had no tool for a question got one, tested and approved, and then answered
right, 12 times of 12 over four more kinds of tool, for about 0.08 USD each.

## Round two: four more kinds, three runs each

```bash
.venv/bin/python apps/tool-by-request/round2/round2.py
```

This replays all twelve recorded runs, again with no model and no cost, in under a minute:

```text
kind of tool   hidden tests  run 1     run 2     run 3
working-days   32            right     right     right
percentile     35            right     right     right
two-ledgers    34            right     right     right
version-range  43            right     right     right

12 of 12 runs got their tool and then answered right; the bar was 10. No model was called now. The recorded runs cost 0.9737 USD, 0.0811 for each one that counted.
```

| Kind | What the tool does |
|---|---|
| [`working-days`](round2/kinds/working-days/contract.md) | a date so many working days on, with a calendar of days off |
| [`percentile`](round2/kinds/percentile/contract.md) | a percentile of one field of a log, exactly, saying how many lines it left out |
| [`two-ledgers`](round2/kinds/two-ledgers/contract.md) | what two ledgers disagree on |
| [`version-range`](round2/kinds/version-range/contract.md) | the newest version of a list that fits a range |

None of the four totals a column, and none shares a test with the first round. The contracts, the 144 hidden tests,
the questions, their right answers and the bar were committed before a model was asked; every one of the twelve
runs is in [`round2/results`](round2/results), with the tool each builder wrote. A run counts only if the first answer is not
right, the tool passes every hidden test and is approved, and the second answer is exactly the right one and
came out of a call of the tool. A run that broke off would have counted as failed; none did.

## How it works

- `packages/totals-desk` is an agent that reads a request and a table file. It may not add numbers
  up itself, and none of its tools does.
- `packages/table-tool-builder` writes the tool. The contract is in its `memory.yaml`: what the tool
  is called, what it reads, what it prints, and when it fails. People wrote the contract.
- `packages/table-tool-builder/oracles/contract.py` holds the 26 hidden tests. The builder is told
  the id and the kind of a failure, never what was expected.
- `task/` is a made-up table of 48 rows, with quoted commas, a line break inside a field, refunds and
  empty cells. `expected.json` has the right totals, worked out apart from any agent.
- `results/built/` is what the model wrote: the [tool](results/built/tools/table_sum.py), its entry,
  and the changed prompt. The contract, the tests and the task were committed before the first run.
- `--live` runs it again with models (Claude Haiku 5.5 through the `claude` command) and overwrites `results/`.

Step 6 only passes if every total in the answer is right and each column has a call of the new tool that
went well; in the recorded run the desk called it three times. A live run is recorded when it is
complete; one that breaks off is added to `results/broke-off.json` with its cost.

In a replay the engine, every tool call, the tests, the trial and the sandbox are real. The two answers
and the three files are the recorded ones. The tool calls between them, and the answers to
the package's two small cases, are written in `run.py`, and the right answer is only given once the tool
has returned the right total for each column.

In round two the desk's words in a replay are written by `round2.py`, so it first holds each record to the rule by
itself: the recorded first answer, the second, and a call of the tool that printed the right one.

## What it reuses

The improvement loop of the engine (`src/sate/improve.py`, `src/sate/tree.py`: what a builder may
touch, the trial, the trial with the tool emptied, the adoption) and `src/hurm/human.py` (the question and its answer).
The two packages follow `projects/manifest-desk` and `projects/digest-tool-builder`, and the replay
follows `tools/demo.py`, which does this for a file digest. Nothing in `src/` or `projects/` was changed.

## How the acceptance numbers are produced

| Number | Bar | Where it comes from | Now |
|---|---|---|---|
| Kinds of tool, runs of each | 5 and 3 | a contract and tests per kind, committed first | 1 and 1 in round one, 4 and 3 in round two |
| Approved, and then right | round two: at least 10 of 12, or stop | `round2/round2.py`, the last line | round one 1 of 1, round two **12 of 12** |
| Kinds that work 2 times of 3 or better | round two: written down, no bar of its own | the same, one row a kind | 4 of 4, each 3 of 3 |
| Cases lost by adding the tool | 0 | step 4, the package's own cases, which check the form of the answer and not its sums | 0 of 2 |
| The tool reads nothing outside its folder | 0 reads | a test that tries it | not built |
| Asked of a person | one yes | step 5 | given by the scripts, not by a person |
| Model spend | at most 5 USD a round | `results/live.json`, `round2/results/*.json` | round one 0.0910 USD, without an earlier run that broke off; round two 0.9737 USD, every run in it |

In round one an earlier run broke off, and `run.py` did not yet keep such runs, so there is no record of it here and
nothing below can be checked: it printed a cost of about 0.07 USD. It is not counted as a run of the tool. The trial shares the desk's cap on model
calls, the cap was 40, and it was crossed during the last check. That cap and the one on tool calls
are now 100, and nothing else in the packages was changed. Whether to count it as a failure is open: counted, it is 1 of 2.

It fails if the contract is changed after a result is seen, if anyone edits a line the model wrote, or if
a tool passes by knowing the answers.

## What it does not show

- That this is the cheap way. Where the agent may have a shell, give it one: on this repository's file
  digest task an agent with a shell was right 3 times of 3 at about a seventh of the cost.
- That it finds out by itself what it lacks. The tool's name and contract were written by people beforehand.
- That a tool is safe because it passes, or that it keeps the whole contract. The tests are the ones
  somebody thought of. A review found one they miss: on a number of more than 4,300 digits this tool breaks
  off with Python's own limit, where the contract has no limit. The tool is left as the model wrote it.
- That it works with a loose contract. In round two each contract says every rule its tests check, and one author
  wrote both, together with the questions. A contract that leaves something out was not tried.
- That the desk was hard pressed: it is told not to work anything out itself, so its first answer is "not computed".

Next: the test that the tool reads nothing outside its folder.
