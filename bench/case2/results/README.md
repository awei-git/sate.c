# One loop, end to end, on a small model

One run per cell, with `claude-haiku-5-5` through the Claude Code command line on macOS; the
tool builder alone ran on `claude-sonnet-5-5`. One run per cell says nothing about how often a
column is right, and the loop below was run to its end once. What is right and what is not is
the judge's (`bench/case2/judge.py`), from outside the system; seconds and cost are each run's
own (`run.json`). The bare-agent runs say what held them (`held_by`); the desk's runs went
through the engine's default, which on macOS is `sandbox-exec`, and their files do not record it.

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
- `desk-adopted-tool`: the same desk after the loop below, on the three board states. They were
  not used in the repair. They are not far from the one that was: the same script
  (`bench/case2/make.py`) made all four by the same rules, six short text files each, one
  character changed, no folders, no binary content.

## The loop

`loop/` is the record. All of it went through `bench/case2/loop.py`, which starts the engine's
commands and the scripts of this folder and nothing else, on a copy of the two packages made by
`bench/case2/wire.py`.

1. The desk without a tool ran on `dev/inputs/d1`. It was accepted, with the five files that are
   there marked `unverified` (`loop/before-output.json`): its own check looks at the form of an
   answer and whether a file is there, and computes no digest.
2. The judge found it not right (`loop/before-judged.json`). `say_wrong.py` turned that into
   `--wrong`, with what the answer should have held (`loop/said-wrong.json`).
3. `--fix` handed the error to `projects/digest-tool-builder`. In one attempt it wrote
   `tools/sha256.py`, its entry in `tooluse.yaml`, and in the desk's file the name of the tool
   among its tools and seven lines of its prompt (`loop/change.diff`; the case added to
   `cases.yaml` there is the engine's, not the builder's). Its run was accepted, which takes the
   sixteen cases of the contract the builder is not shown; that check's own output was not kept.
   The tool taken out of the change and checked again afterwards passes them
   (`loop/contract-check-afterwards.json`).
4. The engine ran the desk again on the input it had kept from the first run
   (`original_input` in `loop/loop.json`): all six entries right (`loop/retried-answer.json`),
   with `file.sha256` called. The two cases the package already had still passed; they ask little,
   a file reported missing and three names present. With the tool emptied, the task failed again.
5. It stopped at one question for a human. `confirm_fix.py` scored the retried answer with the
   judge and found the tool called. The human approved; `adopt` wrote the change into the package.

No line was changed by hand between step 1 and the last run of the table. That is the account of
the one who ran it (`hand_changed_lines` in `loop/loop.json` is written by hand); nothing in these
files proves it.

Cost: the first run 0.003 USD, `--fix` 0.133 (the builder 0.049, the desk's runs inside it
0.084; 72 model calls, the builder's one among them), together 0.136. The human's part was one
answer.

## What this does not show

- That the system sees which tool it lacks, or works out how to use one. The name of the tool
  and its contract were fixed beforehand, and the builder's prompt
  (`projects/digest-tool-builder/agents/builder.yaml`) gives nearly all the rest: the file to
  write, the pattern for the path, that the desk sees every failing exit as 1, and the rules by
  which the desk is to call a file ok, changed or missing, almost in the words that ended up in
  the desk's prompt. What the model added is 33 lines around `hashlib` and the fitting of the
  pieces into the package. How much of the success is the prompt's was not measured.
- That the system finds its own wrong answers. The judge, from outside and knowing the answer,
  said this one was wrong and what it should have held, and confirmed the retry. The other way
  into a repair, a run that is blocked, was not tried: there the engine asks only that the retry
  be accepted.
- That it happens again. The loop ran to its end once.
- That the smallest model can do all of it. The builder ran on the larger one.
- That the desk is right on states unlike these. See `desk-adopted-tool` above.
- That taking on a new task this way is worth its cost. What was written beforehand for this
  one is 2,156 lines (bench/case2 without its states and these results, the two packages
  without the generated oracle, the tests with their fixtures at 667 of them), and 2,362 with
  the hidden cases; the tool is 33.
- That a tool can go in without a human reading it. The contract says a regular file; the tool
  that was adopted also reads a link to one, reports a file it may not read as missing, and can
  print more than its entry lets through for a very long path. No hidden case tries any of the
  three, and none gives it two arguments or none.
- That this is worth anything on real work. Here the two columns with no way to compute a digest
  were right on no state; the task was chosen for that.
- That it beats an agent with a shell. `bare-agent-shell` was right on all three states at a
  seventh of the cost and a sixth of the time of `desk-adopted-tool`, and that leaves out the
  0.136 USD of the loop.

## What went wrong on the way

Kept here because the table leaves it out. This is the runner's account; `loop/ledger.jsonl`, the
ledger `loop.py` kept with the bare-agent runs and two probes added by hand, bears out the money
and nothing else. Spent in all: 0.36 USD, of which 0.15 on the second of these.

- One model call ended with exit 1 and nothing said, before any charge; the same command passed
  when started again (the first line of the ledger).
- The loop was first run with the state the engine keeps under a folder the launcher had hidden
  from every command. The engine keeps no copy of a run's input from under a hidden folder, so
  the question it raised said `original_input: false`. That run is the first `fix` of the
  ledger and is not the one recorded here; the loop was run again with the state where it could
  be kept.
- A hidden case of the contract asked for a name that differs only in case to count as missing.
  On a file system that does not tell the two apart no correct tool passes it; it was replaced
  before any run.
