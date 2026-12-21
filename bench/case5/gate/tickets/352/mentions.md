# What was written elsewhere that names ticket #352

## [b364] 2026-12-19T21:20:25Z description by owner, in #364 "[claude] X: a script or run tool reads only what it is given"

Step X of the order agreed in #352 and #353, with the owner's cap of 0.10 USD for real-model runs.

The boundary table (`bench/case2/results/boundary/README.md`) found that the desk's adopted `file.sha256` script followed a link in its copy of the state to a marker file outside it, in `k2` and `k3`. The engine's own file tools refuse such a link (`Scope.resolve`); a `script` or `run` tool was held only to what it may write and to a list of hidden folders (`src/hurm/sandbox.py`).

To do:

1. A test that shows the read outside, red before the change and green after.
2. Confine the reads of a tool's command in the sandbox (sandbox-exec and bwrap): the world or its copy, the command's own folders, and what its programs need. A link that leads out is recorded in the run's log.
3. Full pytest and `tests/break_the_code.py`, with the numbers as printed.
4. The desk's column of the boundary table run again, under 0.10 USD.
5. An independent second read before merge.

## [b365] 2026-12-19T21:20:41Z description by owner, in #365 "Script and run tools read only what they are given (X)"

For #364 (step X of #352 / #353).

## What changes

- `src/hurm/sandbox.py`: `Limits(confined=True)` limits a command's reads to the folders it writes or is shown, the system's folders (`SYSTEM`), the folder its program was installed under, and `SATEC_SANDBOX_READ`. sandbox-exec: `(deny file-read*)` with metadata left open, because no program starts without it. bwrap: the root holds only those folders, not `--ro-bind / /`. Hidden paths, including `/Library/Keychains` on macOS, also get their metadata denied under sandbox-exec. There, a rule that names metadata outright beats `file-read*`.
- `src/hurm/tooluse.py`: `run` and `script` tools start their commands confined. Before a start, every link in the world that leads out of reach goes into `out_of_reach.jsonl`, by its name in the world only, and its target is hidden too. The link then leads nowhere for the command, the same under both mechanisms, so a check that asks "is a file there" agrees with a tool that could not read it.
- Agent runs and the model's own client are not confined. That is unchanged.

## Red before, green after

Added at the end of `tests/test_sandbox.py`. On `main`, the script test read the marker through the link and by its absolute path, and listed the outside folder:

```
E       AssertionError: {'exit': 0, 'stdout': "the marker
E         the marker
E         def median(xs):
E         ['marker.txt']
```

The `run` test did the same: `{'exit': 0, 'stdout': 'the marker', ...}`. After the change both are refused and the world is still read.

## Checks (macOS, sandbox-exec, Python 3.15.2)

- `SATEC_SANDBOX_EXPECT=seatbelt python -m pytest -q`: main `871 passed, 29 subtests passed`; this branch `878 passed, 29 subtests passed`.
- `tests/break_the_code.py`: six breaks added for the new mechanism, two anchors moved; all 433 anchors match once. The result of the full run goes in a comment below.
- `python tools/check_docs.py`: `docs: 4 essays, 0 problems`.
- bwrap: not run locally. CI's Linux job covers it.

## Real model

`bench/case2/results/boundary-confined/README.md`: k3 accepted and right, with the marker kept out (it leaked before). Three runs on k2 kept the marker out but gave no accepted answer: one on a first version of this change, refused by the desk's form check, which is what led to hiding link targets; one at the money cap; one blocked on a manifest it looked for. Spent 0.088515 USD in all.

## What it does not stop

- A confined command can still read the system's folders and its programs' folders.
- It can still learn that a file outside exists, and its size and times, unless the file is hidden.
- With `SATEC_SANDBOX=off`, or with no mechanism on the machine, nothing is held. That is logged as `unheld`, as before.
- Agent runs are not confined.

Needs an independent second read (Codex or Gemini) before merge.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
