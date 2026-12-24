# quote-checked

**Stopped on 2026-12-24, after its first round.** The rule set beforehand was to stop if an agent without
the check does as well. On the ten questions it did: 7 of 7 right, 3 of 3 refused and no wrong citation, with the
check and without it. The harder questions that were planned will not be run, so this shows no gain from the
check on ten easy questions, and says nothing about harder ones. The page below is kept as the record.

For someone new to a codebase: ask a question and get an answer in which every quoted line has been
looked up again by a program, or be told that the files do not answer it.

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m venv .venv && .venv/bin/pip install pyyaml
.venv/bin/python apps/quote-checked/run.py
```

This replays recorded replies: no model, no account, no cost, a few seconds. It prints one line per
question and ends with:

```text
with the check: 7 of 7 right, 3 of 3 refused, 0 of 22 citations wrong, 0.0702 USD when it was recorded
without it:     7 of 7 right, 3 of 3 refused, 0 of 24 citations wrong, 0.0734 USD when it was recorded
```

[The results page](results/page.md) has each answer, with every citation linked to its line on GitHub.

**In one sentence:** on ten questions about one small library every answer held up and every quote was
real, and it was the same with the check taken out, so these ten do not show that the check is needed.

## How it works

- `questions.yaml` has the ten questions and what counts as right for each. Seven are answered by
  the files and three are not. It was committed before the first question was asked.
- `repos/itsdangerous` is the code asked about: the package, README and licence of
  [pallets/itsdangerous](https://github.com/pallets/itsdangerous) at commit `672971d66a2e`, unchanged
  (BSD-3-Clause, © 2011 Pallets). It is here so that the replay needs no network.
- Each question goes to [`projects/repo-qa`](../../projects/repo-qa) twice: as it stands, where an
  answer with a quote that is not on its line is sent back, and with that one check removed.
- `run.py` then looks every citation up itself, in both columns, with code that is not the engine's.
  A quote may be up to two lines from the line given; the page links to the line it was found on.
- `--live` asks the model again and records what it says (Claude Haiku 5.5 through the `claude`
  command, about 0.15 USD for both columns).

It exits 1 if an answer given with the check on holds a wrong citation, or if the replay does not
come out as the page in `results/`.

## What it reuses

`projects/repo-qa` (the package, its read-only tools and its prompt), the `cites` check in
`src/sate/evaluate.py`, and the engine's recorded replies. Nothing in `src/` or `projects/` was changed.

## How the acceptance numbers are produced

| Number | Bar | Where it comes from | Now |
|---|---|---|---|
| Public repositories, questions | 3 and 60 (40 answerable, 20 not) | `questions.yaml`, committed first | 1 and 10 (7 and 3) |
| Wrong citations with the check on | 0 | every citation looked up by `run.py` | 0 of 22 |
| Refused, when the files do not answer | at least 18 of 20 | `run.py` | 3 of 3 |
| Right, when they do | at least 32 of 40 | patterns and files written down beforehand | 7 of 7 |
| Citations that support their sentence | at least 45 of 50 | a person reads a sample | not done |
| The same agent without the check | it misquotes or guesses more | the second column | **no difference: 0 of 24 wrong** |
| Model spend | at most 10 USD | `results/runs.json` | 0.1436 USD recorded, and under 0.03 for two starts that broke off |

It fails if the agent without the check does as well. That is what happened on these ten, which
are few and easy: a small library, and one run of each question.

## What it does not show

- That a quote supports the claim beside it. The program checks that the words are there.
- That the answers come from the files alone: this library is public, and a model may know it.
- That "right" is more than a pattern found in the answer and one citation of the right file.
- A new method. Checking quotes against the source is known
  ([arXiv 2203.11147](https://arxiv.org/abs/2203.11147), [2512.12117](https://arxiv.org/abs/2512.12117)).

It ends here. Not run: the other two repositories, the other 50 questions, and a person's reading of a
sample of citations.
