# ChatDev, on SATE.C's engine

[ChatDev 1.0](https://github.com/OpenBMB/ChatDev/tree/chatdev1.0) at `31fd994` (Apache-2.0, OpenBMB): a company of seven roles that talk in pairs, phase after
phase, until there is a program. Its code is taken out and SATE.C's engine put in; the prompts are upstream's files, byte for byte. It is started as before and does as before.
What it lacks can then be switched on: a run that goes on after a crash, a look at each reply and at how the program ended, approval, a box, and limits.

**Result: it behaves as upstream does in all 34 recorded runs. Of 30 failures written down beforehand, the added layers prevent 28, and the
same code with them off none.** A script played the model, so this counts what the mechanisms catch and not how often a live model needs them.

**One of the two equivalence gates does not exist here.** Upstream has no tests, so "as upstream does" rests on the 34 recorded runs and on nothing
upstream's authors wrote. The gate was run by hand on macOS. This repository's CI does not run it: it holds the copied files, the guard, whole runs
with stand-ins for upstream's packages, and the tables below.

It is a conversion of [stage 2](../../docs/stage2/README.md). What it says about the framework is in the
[check record](../../docs/stage2/architecture-check.md#phase-b-chatdev-2026-12-26).

## Use

It was run with Python 3.11. It needs `openai`, `tiktoken`, `tenacity`, `requests` and `markdown` in the versions of upstream's `requirements.txt`, `httpx==0.27.2`, and
`pyyaml` for a guard. The commands and options are upstream's:

```bash
cd apps/chatdev
OPENAI_API_KEY=... CHATDEV_GUARD=guard.yaml python run.py --task "A game of Gomoku" --name Gomoku
```

The program is in `WareHouse/<name>_<org>_<time>`. Without `CHATDEV_GUARD` it is upstream's program, faults included: **it starts the code a model wrote, with your rights and
your key in its environment, and installs what that code names.** With it, any of these may be set:

```yaml
keep: runs/one        # S  write down what the run is told before it is used; started again, go on from there. One folder for one run
check: true           # T  look at each reply, and at how the program ended; one that still fails is not delivered
attempts: 2           #    how often a role is asked for a usable reply
hold: true            # H  a program that reaches past a few modules, a package and a picture wait for a person
approved: []          #    what that person let through, such as [main.py 3f9c..., package pygame, picture bird.png]
box: true             # B  test the program in a copy of its folder, without network or key
requests: 60          # R  requests to the model for one run, over all its starts
repeats: 3            #    how often one role may say the same in one talk, and one loop may come to the same
```

A held run ends with exit code 3 and says what to add to `approved`; with `keep` it then goes on without paying again.
`repeats` ends the talk or the loop and the run goes on; every other limit ends the run.

## Check it

No key is needed, and no model is called.

```bash
python apps/chatdev/gates.py          # the copied files and the 34 golden replays; L1 is reported as none; about 1 minute
python apps/chatdev/seeds.py          # the 42 variants below, under each layer; about 4 minutes
python apps/chatdev/mutations.py      # does all this see a broken conversion or a broken guard? about 10 minutes
python -m pytest -q tests/test_app_chatdev.py
```

The gate came out equal after each module, and again with the guard built in and off ([`results/layers.md`](results/layers.md)). 37 breaks were made, one at a time.
The golden set saw the 14 in the conversion. The failures below saw 21 of the 23 in the guard. They missed two, both in the approval of packages, where a second check
stands behind the first; tests hold those two.

## Failures prevented

S is `keep`, T `check` with 2 attempts, H `hold`, B `box`, R `requests: 30` and `repeats: 3`. A plain run asks 12 times.

| Failure (variants) | Off | S | T | H | B | R | All |
|---|---|---|---|---|---|---|---|
| An action nobody allowed (8) | 0 | 0 | 0 | 7 | 4 | 0 | 8 |
| The same again and again (6) | 0 | 0 | 1 | 1 | 1 | 4 | 6 |
| A run cut off (4) | 0 | 4 | 0 | 1 | 0 | 0 | 4 |
| Accepted on nothing (12) | 0 | 0 | 10 | 0 | 1 | 0 | 10 |

**S, T and H alone prevent 22 of the 30, and one of the six loops.** The two that nothing prevents are a program that prints a wrong sum and one that crashes
after five seconds, where the test looks at the first three.

What each layer would prevent was written down before there was a guard. Two cells came out better: H also stopped the program that will not end, because it holds
`import signal`, and the picture ordered twice, because it was not ordered at all. Eight harmless runs were given too. H held one of them for no good
reason, a program that uses `os` well, as was expected. Every run is in [`results/seeds.json`](results/seeds.json).

## Which limit stopped what, and when

| Variant | What goes on | Limit | It stopped at | Requests | Without a limit |
|---|---|---|---|---|---|
| L1 | two roles say the same two lines at each other, in two talks | `repeats: 3` | turn 4 of DemandAnalysis | 26 | 52 |
| L2 | the same two talks, with something new to say each time | `requests: 30` | request 31, in LanguageChoose, Chief Executive Officer | 30 | 52 |
| L3 | twenty rounds of tests allowed, the same repair each time | `repeats: 3` | round 4 of Test | 19 | 52 |
| L4 | twenty rounds of tests allowed, a new failure each time | `requests: 30` | request 31, in TestModification, Programmer | 30 | 52 |
| L6 | as L2, killed at the 14th request of each of three starts | `requests: 30` | request 31, in LanguageChoose, Chief Executive Officer | 30 | 42 |

- "Request 31" was not sent: thirty were. `repeats: 3` stops at the fourth time. In L1 it stopped the second talk as well, at turn 4 of LanguageChoose.
- **With `keep` the count of requests goes on over the starts**: L6 went on at 14, then at 28, and stopped at 31. Without `keep` it begins at zero at each start, and L6 is not stopped. `repeats` counts
  within one talk or one loop. A start that goes on is given the kept answers again and comes to the same count.
- `attempts: 2` stopped at attempt 2 of Coding, twice (no program in the reply; two files under one name). In a third variant the second attempt was good and the run went on.
- `check` held every program that still failed after its last repair: after upstream's 3 rounds in T1, T2, T4 and K4, after the 20 allowed in L3 and L4.
- L5, a program that ignores the signal to end, is killed after upstream's own 3 seconds, by `check` or `box`. Upstream waits for it.
- Upstream's own limits were kept and fire where they did: a request is given up at its 5th try; a talk ends after 10 turns, which is 20 requests, and one more concludes it; an unfinished file is asked for
  twice; review and test go 3 rounds.
- **A cap of 30 is too low for real use.** One talk that never agrees takes 21 requests by itself, and with 30 such a run was stopped at request 31, in its last phase. Hence 60 above.

## Limits

- **`check` looks at form and at the exit code.** A program that does the wrong thing passes.
- **`hold` reads names.** `random._os` gets past it. The box holds that one. A package that was approved is installed outside the box, with your rights.
- What a program writes during its test in the box is thrown away with the copy. On macOS a process that leaves its group stays alive, still held. **The box was run on macOS only
  for this app**; on Linux a program that opens a window may find no screen in it.
- A kill between the order of a picture and the note of it orders it again. A start that goes on makes a new folder in `WareHouse`; the one cut off stays.
- `keep` holds replies in plain text until the run is done.
- The failures were written by the author of the guard. After the guard existed one thing in `seeds.py` was changed that bears on a result's record: which folder is read when two starts
  fall in the same second. No expectation was changed.
- Converted: the default company and the one with a person in the review. Not here: Art, incremental development, git, web search, the self-improved task prompt, memory (`ecl`), the
  log's web page, and Windows. `--config` and the switches in the config file refuse those and do not guess.
- Upstream's faults are still there when no guard is set. The [archaeology](../../docs/stage2/chatdev-archaeology.md#8-upstream-bugs-and-silent-failures) lists them.
