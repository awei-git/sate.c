# One loop, end to end, on a small model

One run per cell, with `claude-haiku-5-5` through the Claude Code command line on macOS; the
tool builder alone ran on `claude-sonnet-5-5`. Every command was held by `sandbox-exec`. One
run per cell says nothing about how often a column is right. What is right and what is not is
the judge's (`bench/case2/judge.py`), from outside the system; seconds and cost are each run's
own (`run.json`).

    python3 bench/case2/scoreboard.py --results bench/case2/results/board

| | script | bare-agent | bare-agent-shell | desk-no-tool | desk-adopted-tool |
| --- | --- | --- | --- | --- | --- |
| states answered | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| states right in full | 3 | 0 | 3 | 0 | 3 |
| files left `unverified`, of 17 present | 0 | 17 | 0 | 17 | 0 |
| seconds, three states | 0 | 20 | 19 | 29 | 121 |
| usd, three states | 0 | 0.0045 | 0.0054 | 0.0092 | 0.0357 |
| calls of `file.sha256` that ended well | - | - | - | 0 | 17 |

What each column was:

- `script`: `bench/case2/baseline.py`.
- `bare-agent`: `bench/case2/bare_agent.py`, one Claude Code run per state with Read, Glob and
  Grep.
- `bare-agent-shell`: the same with a shell. It ran `shasum` (`commands.json` in each folder).
- `desk-no-tool`: `projects/manifest-desk` as committed. It has nothing that computes a digest.
- `desk-adopted-tool`: the same desk after the loop below, on three states neither it nor the
  builder had been given.

## The loop

`loop/loop.json` is the record, `loop/change.diff` what was put before the human. All of it went
through `bench/case2/loop.py`, which starts the engine's commands and the scripts of this folder
and nothing else, on a copy of the two packages made by `bench/case2/wire.py`.

1. The desk without a tool ran on `dev/inputs/d1`. It was accepted, with the five files that are
   there marked `unverified`: its own check looks at the form of an answer and computes no digest.
2. The judge found it not right. `say_wrong.py` turned that into `--wrong`, with what the answer
   should have held.
3. `--fix` handed the error to `projects/digest-tool-builder`. In one attempt it wrote
   `tools/sha256.py`, its entry in `tooluse.yaml` and seven lines of the desk's prompt. The tool
   passed the sixteen cases of its contract, which the builder is not shown.
4. The engine ran the desk again on the input it had kept from the first run: all six entries
   right, with `file.sha256` called. The two cases the package already had still passed. With the
   tool emptied, the task failed again.
5. It stopped at one question for a human. `confirm_fix.py` scored the retried answer with the
   judge and found the tool called. The human approved; `adopt` wrote the change into the package.

No line was changed by hand between step 1 and the last run of the table.

Cost of the loop: 0.133 USD, of which the builder 0.049 and the desk's runs inside `--fix` 0.084
(72 model calls, the builder's one among them). The human's part was one answer.

## What this does not show

- That the system sees which tool it lacks. The name of the tool and its contract were fixed
  beforehand, and the builder's prompt says how the desk is to use it.
- That the system finds its own wrong answers. The judge, from outside, said the answer was
  wrong and what it should have held, and confirmed the retry.
- That taking on a new task this way is worth its cost. The packages, the contract, its hidden
  cases and the scripts around them are about 2,100 lines written beforehand, 630 of them tests;
  the tool is 33.
- That a tool can go in without a human reading it. The contract says a regular file; the tool
  that was adopted also reads a link to one, and no hidden case tries that.
- That this is worth anything on real work. The task was made so that no tool means no answer.
- That it beats an agent with a shell. `bare-agent-shell` was right on all three states at a
  seventh of the cost and a sixth of the time.

## What went wrong on the way

Kept here because the table leaves it out. Money spent in all: 0.36 USD, of which 0.15 on the
second of these.

- One model call ended with exit 1 and nothing said, before any charge; the same command passed
  when started again.
- The loop was first run with the state the engine keeps under a folder the launcher had hidden
  from every command. The engine keeps no copy of a run's input from under a hidden folder, so
  the question it raised said `original_input: false`. That run is not the one recorded here;
  the loop was run again with the state where it could be kept.
- A hidden case of the contract asked for a name that differs only in case to count as missing.
  On a file system that does not tell the two apart no correct tool passes it; it was replaced
  before any run.
