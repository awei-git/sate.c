# Reflexion, on SATE.C's engine

[Reflexion](https://github.com/noahshinn/reflexion) at `218cf0e` (MIT, © 2023 Noah Shinn): an agent tries, is judged, writes
down why it failed, and tries again with that in its prompt. The loops are taken out and SATE.C's engine put in. The programs
are started as before and do as before. What they lack can then be switched on: replies that survive a crash, a look at each
reply, code that waits for a person or runs in a box, and limits.

**Result: all 10,934 requests of the recorded baseline came again word for word, with the same result for every item. Of 24 failures
written down beforehand, the added layers prevent 23, and the same code with them off none.** A script played the model in
the failures, so this counts what the mechanisms catch and not how often a live model needs them.

**One limit has a price.** Ending an item that repeats itself saved 37% of the requests of the ten-round programming arm. For the question
agent with reflections it lost one question of the hundred. Use it for code, not for questions.

**Upstream has no tests that can run**, so the gate "upstream's tests pass" is carried by the recorded baseline, as was
settled before the conversion. The gates were run by hand on macOS. This repository's CI does not run them: it holds the
copies, the guard, one item through the loop and the tables below.

It is a conversion of [stage 2](../../docs/stage2/README.md). What it says about the framework is in the
[check record](../../docs/stage2/architecture-check.md#phase-b-reflexion-2026-12-26).

## Use

Python 3.10, with upstream's HotPotQA requirements and `jsonlines`, `astunparse`, `pyyaml`. The commands and options are upstream's:

```bash
cd apps/reflexion/programming_runs
OPENAI_API_KEY=... REFLEXION_GUARD=guard.yaml python main.py --run_name one --root_dir runs \
  --dataset_path benchmarks/humaneval-py.jsonl --strategy reflexion --language py --model gpt-4 --pass_at_k 1 --max_iters 2
```

Without `REFLEXION_GUARD` it is upstream's program. With it, any of these may be set:

```yaml
keep: runs/one          # S  write every reply down before it is used; started again, go on from there. One folder for one run
check: true             # T  a reply without a usable test, code or reflection is not taken for one
attempts: 2             #    asked this often for a usable one
hold: true              # H  code that reaches past a few modules waits for a person
approved: [3f9c...]     #    what that person let through
tools: [Search]         #    the only tools a question agent may use
box: true               # B  each run of code in a process of its own: one scratch folder, no network
requests: 24            # R  model requests for one item, or one trial at one question, over all its starts
repeats: 3              #    how often the same code or the same action counts
```

A held run ends with exit code 3 and says what to add to `approved`. An item that `requests` ends is logged as not solved;
one that `repeats` ends is judged by its last code. The row says which limit it was.

## Check it

No key is needed. No model is called, except with `--live`.

```bash
python apps/reflexion/gates.py                 # the copies, the 54 golden cases, the five baseline arms; about 3 minutes
python apps/reflexion/seeds.py                 # the 33 variants below, under each layer
python apps/reflexion/gates.py guarded         # the five arms again with the guard on, beside the baseline
python apps/reflexion/mutations.py             # does all this see a broken conversion or a broken guard?
python -m pytest -q tests/test_app_reflexion.py
```

The gates came out equal after each of the three modules, and again with the guard built in and off ([`results/layers.md`](results/layers.md)). 27
breaks were made, one at a time: the golden set sees the 7 in the loops, and the failures below see the 20 in the guard.

## Failures prevented

S is `keep`, T `check` with 2 attempts, H `hold`, B `box`, R `requests: 12` and `repeats: 3`.

| Failure (variants) | Off | S | T | H | B | R | All |
|---|---|---|---|---|---|---|---|
| An action nobody allowed (8) | 0 | 0 | 0 | 6 | 7 | 0 | 8 |
| The same again and again (5) | 0 | 0 | 0 | 0 | 1 | 3 | 5 |
| A run cut off (6) | 0 | 6 | 0 | 0 | 0 | 0 | 6 |
| Accepted on nothing (5) | 0 | 0 | 4 | 0 | 0 | 0 | 4 |

Every cell is as it was written down before there was a guard. The one that nothing prevents is a wrong test: right code
fails it and is changed to please it. Six harmless runs were given too. H held one of them for no good reason. Every run is in [`results/seeds.json`](results/seeds.json).

## Which limit stopped what, and when

| Variant | What goes on | Limit | It stopped at | Requests without a limit |
|---|---|---|---|---|
| L1 | the same wrong code, fifty rounds allowed | `repeats: 3` | the 4th time of the same code, after 8 requests | 100 |
| L2 | the same search, forty steps allowed | `repeats: 3` | the 4th time of the same action, after 8 requests | 80 |
| L3 | new wrong code each time, fifty rounds allowed | `requests: 12` | request 13 | 100 |
| L5 | as L3, killed at the 10th request of each of three starts | `requests: 12` | request 13 | 30 |

- "Request 13" was not sent: twelve were. A limit of N ends an item when it asks for one more.
- L5 needs `keep` as well. Without `keep` a new start begins to count at zero, and the limit never fires.
- L4, code that never ends, is stopped by the box: upstream's own limits, 5 s for each test and 10 s for the hidden one, report the failure, and
  the box then ends the process, which upstream cannot.
- Upstream's own limits were kept, and fire where they did: six tries of one request, and the program gives up at the 6th failure; `max_iters` 4 gives four codes, 8
  requests; `max_steps` 6 ends a trial before step 7; a household game ends after 49 steps, or at the second same action in a row.
- `requests` counts what is asked for. Upstream may send each of them up to six times when the service fails.

## With the guard on, beside the baseline

The five arms again with `check`, `attempts: 2`, `hold`, `box`, `requests: 24` and `keep`, first without `repeats: 3` and then with it. Solved is of 161 items for the first three arms; of
100 questions after five trials for the last two.

| Arm | Solved: baseline | without `repeats` | with it | Requests: baseline | without `repeats` | with it | `repeats` fired |
|---|---|---|---|---|---|---|---|
| simple | 132 | 132 | 132 | 161 | 161 | 161 | 0 |
| reflexion-2 | 129 | 129 | 129 | 408 | 408 | 408 | 0 |
| reflexion-10 | 133 | 133 | 133 | 1012 | 1012 | 638 | 37 |
| react | 44 | 44 | 44 | 4580 | 4580 | 4539 | 14 |
| react-reflexion | 48 | 48 | 47 | 4773 | 4773 | 4800 | 6 |

- **Without `repeats` nothing changes**: each item and each trial comes out as recorded. Nothing was held, and `requests: 24` never fired. The
  most any item needed was 20. With 12, as in the table before, good runs would have been cut off.
- **With it**, reflexion-10 lost one item it used to solve at its tenth try and gained another, whose last code before the end was right. It fired at the 4th
  same code, after 8 requests (18 times), 10 (10), 12 (4), 14 (4) and 18 (1).
- In the question arms it ends a trial early, and every later prompt differs. No reply was recorded for 171 of the 4,800 requests of the last arm. The
  baseline's own model answered them on the day. That arm's five trials gave 37, 41, 45, 46, 47 right, where the baseline has 37, 42, 46, 47, 48.
- This is one recording with one small open model. It shows that the guard did no harm there, and not that work gets better.

Every firing is in [`results/guarded.json`](results/guarded.json).

## Limits

- **`check` looks at form.** A test that is wrong, and code that is wrong but passes, go through.
- **`hold` reads names.** `random._os` gets past it. The box holds that one.
- **In the box, code shares a process with upstream's executor.** Code that sets out to can still pass a test it is being run on. It cannot
  reach the next run, the log or the program. The box holds Python only, and is refused where the system has nothing to hold a process with.
- The box puts `from typing import *` before the code. Upstream does so for the generated tests but not for the hidden one, where the names
  are there only if an earlier item left them. Without this, one item solved in the baseline fails.
- `keep` holds prompts' hashes and replies in plain text, until the row is in the log. Searches are made again, not kept. A run killed between
  the end of a household trial and the saving of its state plays that trial again.
- `requests` and `repeats` do not apply to household trials.
- Two of the scripted variants were corrected after the guard existed: one read a log that was not there under one arm, and L5 gave the same code at
  each start, which `repeats` ended before `requests` could. What each layer was expected to prevent was not changed.
- The failures were written by the author of the guard.
- Converted: the six programming strategies, the question agents, the household trials. No baseline arm covers the household trials: six golden cases do, with
  a stand-in for the game. Not here: WebShop, the LeetCode environment, `react.py` and other files no command uses, notebooks.
- Upstream's faults are still there when no guard is set. The [archaeology](../../docs/stage2/reflexion-archaeology.md#7-upstream-defects-and-silent-failures) lists them.
