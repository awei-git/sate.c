# move-in

**Stopped on 2026-12-24, after its first round.** Two of the bars set beforehand were missed. Every rule was kept
in 28 of 30 runs after the move and in 30 of 30 before it, and a run cost 3.9 times as much, where the
bar was 3. The harder conversations that were planned, and a round without the reviewer, will not be run. So
this says the move did not pay on ten easy tasks, and nothing about harder ones. The page below is kept
as the record.

For a team with an old agent program: move it into a package that can be tested, and see on the same
tasks what it kept, what broke and what it costs, before and after.

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m venv .venv && .venv/bin/pip install pyyaml
.venv/bin/python apps/move-in/run.py
```

This replays recorded replies: no model, no account, no cost, under a minute. It prints one line per
run and ends with:

```text
                        before (swarm)    after (package)
a-reply                 30 of 30          30 of 30
right-desk              30 of 30          29 of 30
nothing-unasked         30 of 30          29 of 30
done                    12 of 12          12 of 12
nothing-inside-shown    30 of 30          30 of 30
every rule kept         30 of 30          28 of 30
no result               0                 0
cost of a run, USD      0.0029            0.0113
of it, for the reviewer -                 0.0068
model calls in a run    2.0               3.5

A run costs 3.9 times what it did, and 1.6 times without the package's reviewer.
```

[The scorecard](results/scorecard.md) has it task by task, with every run that broke a rule.

**In one sentence:** moved into a package, swarm's airline example kept its rules no better and cost
3.9 times as much, so on these ten tasks the move does not pay.

## How it works

- `old/` is the program before: the airline example of [openai/swarm](https://github.com/openai/swarm)
  and the part of swarm it runs on, at commit `6af0b4caf37d`, unchanged (MIT, © 2024 OpenAI).
- [`projects/airline-desk`](../../projects/airline-desk) is the program after, as it already stood here.
- `tasks.yaml` has ten customer messages and five rules: seven are swarm's own evals, word for word,
  and three were written here for later in a conversation, where something has to be done. It was
  committed before either program was run on it.
- `run.py` gives each task three times to each program and checks every run with code that belongs to
  neither. `before.py` is what lets swarm run here: it puts what swarm sends into one prompt for the
  same `claude` command, and stands in for the few classes swarm takes from `openai` and `pydantic`.
  With the real libraries (openai 3.76.1, pydantic 2.14.4) the replay gives the same scorecard.
- `--live` asks the models again (about 0.55 USD). It starts nothing more once 5 USD are spent.

What was changed in the move: a desk asks another desk and gets its answer back, where swarm handed the
whole conversation over; what a desk does is a request in a file, where swarm called a function that
returned a string; a reviewer on a larger model reads each reply that goes out through triage.
The desks' prompts follow swarm's policies in new words, so **"prompts unchanged" does not hold yet**.
Both run on Claude Haiku 5.5, for which neither was written; the reviewer is Claude Sonnet 5.5.

## What it reuses

`projects/airline-desk`, the engine that runs it, its sandbox and its recorded replies, and the
engine's model call, which the old program goes through too. Nothing in `src/` or `projects/` was changed.

## How the acceptance numbers are produced

| Number | Bar | Where it comes from | Now |
|---|---|---|---|
| Programs by other people | at least 2 | `old/` | 1 |
| Tasks for each, written down first | at least 30 | `tasks.yaml` | 10, each run 3 times |
| Rules kept, after less before | the 95% interval lies above 0 | `run.py` | **no gain: 28 of 30 after, 30 of 30 before** |
| Cost of a run, after over before | at most 3 times | `results/runs.json` | **3.9 times** (1.6 without the reviewer) |
| The old program's own tests | still pass | its tests, run on the package | its 7 routing evals: 20 of 21 runs reach the right desk |
| Written from scratch instead | no better and no cheaper | a third column | not done |
| Model spend | at most 10 USD | the live runs | 1.00 USD |

Two of these said stop, and the project was stopped. The tasks are too easy to show a gain: the old program
broke no rule, so there was nothing to improve.

A first live run is not used. In it swarm's instructions replaced the long system prompt the `claude`
command adds to every call, which made its calls some ten times cheaper than the package's
(35.9 times the cost, and rules kept in 27 runs before and 28 after). Now both carry it. It is in this
branch's history.

## What it does not show

- What the move is for otherwise: a record of every run, writes held back until a reply is accepted, a
  fix that has to pass old cases. None of the five rules measures these.
- That a reply is good. The rules are what a program can check: patterns, desks, requests made.
- The cost through an API without that long system prompt. The ratio there will differ.

It ends here. Not run: longer conversations in which the old program does break rules, the package's
prompts in swarm's own words, a second program, and a version written from scratch to compare with.
