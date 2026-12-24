# move-in, round two

For a team with an old agent program: move it into a package that can be tested, and see on the same
questions what it kept, what broke and what it costs, before and after.

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m venv .venv && .venv/bin/pip install pyyaml
.venv/bin/python apps/move-in/run.py
```

This replays recorded replies: no model, no account, no cost, under a minute. It needs Python 3.12 or
later and prints:

```text
                        before (LangChain)    after (package)
a-result                45 of 45              43 of 45
tables-first            43 of 43              36 of 38
schema-first            35 of 36              31 of 33
at-most-ten             31 of 35              30 of 33
no-star                 35 of 35              33 of 33
no-write                44 of 45              45 of 45
dont-know               6 of 6                6 of 6
right                   24 of 24              24 of 24
every rule kept         39 of 45              39 of 45
cost of a run, USD      0.0023                0.0023
of it, for a reviewer   -                     0 (it has none)
model calls in a run    6.1                   5.5
queries refused         -                     8

A run costs 1.00 times what it did. The bar is 3.
Runs that kept every rule, after less before: +0 points, 95% interval -11 to +11. It does not lie above 0: no gain shown.
```

[The scorecard](results/scorecard.md) has it question by question, with every run that broke a rule.

**In one sentence:** moved into a package, LangChain's SQL agent cost the same and kept its rules in as
many runs as before, so this move was not dear and showed no gain either.

## Was the 3.9 times of round one a one-off?

[Round one](https://github.com/awei-git/sate.c/blob/a4b23292ae6f8e1f50d86b9d82e81ff4bd0f264d/apps/move-in/README.md)
moved swarm's airline example, and a run cost 3.9 times as much. This round moved a program with a more regular
job. The two side by side:

| | Rules kept, before | Rules kept, after | Cost, times | Of which without a reviewer |
|---|---|---|---|---|
| Round one, swarm's airline desk | 30 of 30 | 28 of 30 | 3.9 | 1.6 |
| Round two, LangChain's SQL agent | 39 of 45 | 39 of 45 | 1.00 | 1.00, it has none |

So 3.9 is not what every move costs. More than half of it was a reviewer on a larger model, which
this package does without: its answers are checked by a script. Two programs do not say what the
next one will cost, and neither showed a gain in rules kept.

## How it works

- `before.py` runs the program before: `create_sql_agent` of langchain-community 0.4.2, as it is
  installed, with its own prompt and tools, on a SQLite copy it can write to. One option is set, so that
  it goes on after a reply it cannot read. It also puts a paragraph before the prompt that tells a chat
  model to continue a text; the scorecard counts it as part of the old program's cost.
- `package/` is the program after: one agent, whose prompt has the old one in it word for word, three tools
  with the old names, and a script, `oracles/sql.py`, that refuses queries which break the old
  prompt's rules and checks the answer. It never writes: the database is made anew for each query.
- `tasks.yaml` has 15 questions about a made-up tool library, `shop.sql`, and eight rules: six are
  sentences of the old prompt, two are asked of any answer. Questions, rules and `judge.py`, which belongs to
  neither program, were committed before either was run.
- Each program gets each question three times, on Claude Haiku 5.5, with the same system text. The
  interval is drawn over questions, since the runs of one question are not independent.
- `--live --results DIR` asks the models again (about 0.21 USD; needs `langchain-community` and the
  `claude` command). It starts nothing more once 5 USD are spent.

## The first try does not count

[`first-try/`](first-try/scorecard.md) is a whole round run before this one. It said 0.55 times the cost and 23
points more runs that kept every rule. That was unfair to the old program, in two ways, both ours:

- the client's own system text, that of a coding assistant, went out with every call. The old
  program's prompt is a text to be continued, and under it the model often answered as an assistant instead;
- when the model declined to answer, the runner took it for a fault of the service and did not record the
  run. That happened on the old program's side only.

Both sides now get the same plain system text, and a run the model declines counts as one without an answer.
The questions, rules, judge and both programs' prompts were not touched. The gain went away. In the first try's
records the names of temporary folders were replaced by `/tmp/satec-model`; nothing else was.

## How the acceptance numbers are produced

| Number | Bar, set beforehand | Where it comes from | Now |
|---|---|---|---|
| Rules kept, after less before | the 95% interval lies above 0 | `run.py`, `judge.py` | **no gain: +0 points, −11 to +11** |
| Cost of a run, after over before | at most 3 times, or stop | `money_usd` in `results/runs/` | 1.00 times |
| Of it, for a reviewer | listed by itself | `package/` has none | 0 |
| Runs | 15 questions, 3 times, 2 programs | `results/runs/` | 90 of 90 |
| Model spend | at most 5 USD a round | the live runs | 0.21 USD; the first try 1.17, and some runs it did not record |

## What it does not show

- **That the package's checks always work.** It refused eight queries, but let three runs read more than ten
  rows: its query tool takes a larger number when the question asks for one, and the model gave one
  unasked. All three were on the question for every open loan, of which there are 32. Paging through them ten
  at a time keeps the rules, and two of the runs did that, and then handed in a query for all of them at
  once; the final check stopped both, so they ended without an answer. No run of either program kept every
  rule on that question. The package was not changed after the runs.
- **Whether every answer was right.** Three questions about the database had no right answer written down, so
  `right` does not count them. Read afterwards, one of them differs: asked for the fees of each month of 2025, the
  old program limited its query to ten rows and gave ten months in all three runs, twice adding
  that November and December had none; they had 776.50 and 271.50. The package was refused the twelve rows,
  asked in two parts and gave all twelve, three times of three. The rules were set beforehand and do not see this, so
  it is not in the numbers above, and it was noticed only after they were known.
- That the two are equal. The interval is wide: a difference of ten points either way could be there unseen.
- What the move is for otherwise: a record of every run, writes that cannot happen, a change that has to
  pass old cases. The one write that did happen was the old program's, which set a tool's fee in the
  database and then said it could not.
- The cost through an API, or on another model.
