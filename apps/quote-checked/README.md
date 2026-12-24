# quote-checked

**Closed on 2026-12-24, after its second round: no gain shown.** The question was whether an agent that
answers questions about code does better when a program looks up every line it quotes. In 116 answers and
refusals over two public libraries, the agent without the check did not misquote once in 163 citations, and
the check never sent an answer back. There was nothing for it to catch. The page below is kept as the record.

For someone new to a codebase: ask a question and get an answer in which every quoted line has been
looked up again by a program, or be told that the files do not answer it.

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m venv .venv && .venv/bin/pip install pyyaml
.venv/bin/python apps/quote-checked/run.py
```

This replays recorded replies: no model, no account, no cost, under a minute. It prints one line per
question of each round and ends each round with its numbers. The second round ends with:

```text
with the check: 29 of 36 right, 9 of 12 refused (3 ran out of steps), 0 of 142 citations wrong, 0.5492 USD when it was recorded
without it:     28 of 36 right, 6 of 12 refused (4 ran out of steps), 0 of 139 citations wrong, 0.5400 USD when it was recorded
answers handed over with a wrong citation: 0 with the check, 0 without it, so 0 fewer; right answers lost by it: -4
by the rule in questions-2.yaml this is no gain
```

The pages of [round 1](results/page.md) and [round 2](results-2/page.md) have each answer, with every
citation linked to its line on GitHub.

**In one sentence:** on 34 questions, 24 of them picked to tempt an agent into inventing a quote, this model
invented none, so a program that looks for invented quotes changed nothing.

The four more right answers with the check are not its doing: it never sent anything back, so the two columns
are the same system asked again, and that is how far two askings differ.

## How it works

- **Round 1**, `questions.yaml`: ten easy questions about
  [pallets/itsdangerous](https://github.com/pallets/itsdangerous) at commit `672971d66a2e`, each asked once
  a column. Seven are answered by the files and three are not.
- **Round 2**, `questions-2.yaml`: 24 hard ones about [pallets/click](https://github.com/pallets/click) at
  commit `874ca2bc1c30` (release 8.1.7), each asked twice a column. 18 are answered by the files: the exact words
  of long messages, answers spread over files, questions that assume something false. Six are not, among them
  features only other releases have, which a model may remember.
- What counts as right for each question, and in round 2 what counts as a gain, was committed before the first
  question was asked. A gain was at least 5 fewer answers handed over with a wrong citation, and fewer than 2 right
  answers lost.
- `repos/` holds the code asked about, unchanged (both BSD-3-Clause, © Pallets; from click the images and the build
  file of its docs are left out), so that the replay needs no network.
- Each question goes to [`projects/repo-qa`](../../projects/repo-qa) twice: as it stands, where an
  answer with a quote that is not on its line is sent back, and with that one check removed.
- `run.py` then looks every citation up itself, in both columns, with code that is not the engine's.
  A quote may be up to two lines from the line given; the page links to the line it was found on.
- `--live --round N --results DIR` asks the model and records what it says in DIR, a folder of its own: what
  a folder already holds is not asked again, so that a round that broke off can go on (Claude Haiku 5.5 through the `claude`
  command, about 0.15 USD for round 1 and 1.10 for round 2).

It exits 1 if an answer given with the check on holds a wrong citation, or if the replay does not
come out as the page in `results/`.

## What it reuses

`projects/repo-qa` (the package, its read-only tools and its prompt), the `cites` check in
`src/sate/evaluate.py`, and the engine's recorded replies. Nothing in `src/` or `projects/` was changed.

## How the acceptance numbers are produced

| Number | Bar | Where it comes from | Round 1 | Round 2 |
|---|---|---|---|---|
| Questions, times asked in each column | written down first | `questions.yaml`, `questions-2.yaml` | 10, once | 24, twice |
| Answers handed over with a wrong citation, with and without the check | round 2: at least 5 fewer with it | every citation looked up by `run.py` | 0 and 0 | **0 and 0** |
| Wrong citations, with and without | | the same | 0 of 22, 0 of 24 | 0 of 142, 0 of 139 |
| Right, when the files answer, with and without | round 2, with the next row: fewer than 2 lost | patterns and files written down beforehand | 7 of 7, 7 of 7 | 29 of 36, 28 of 36 |
| Refused, when they do not, with and without | | `run.py` | 3 of 3, 3 of 3 | 9 of 12, 6 of 12 |
| Model spend | at most 5 USD a round | `runs.json` of each round | 0.1436 USD, and under 0.03 for two starts that broke off | 1.0891 USD |

A refusal is counted only if the agent says that the files do not hold the answer. In round 2 a run that used up its
ten steps without a word is its own number: 3 of 12 with the check, 4 of 12 without. The program first
counted those as refusals too (12 and 10); a review found it after the runs, and the verdict is the same either way.

## What it does not show

- That a quote supports the claim beside it. The program checks that the words are there.
- That the answers come from the files alone: this library is public, and a model may know it.
- That "right" is more than a pattern found in the answer and one citation of the right file.
- A new method. Checking quotes against the source is known
  ([arXiv 2203.11147](https://arxiv.org/abs/2203.11147), [2512.12117](https://arxiv.org/abs/2512.12117)).

- That no agent needs the check. This is one small model with one prompt that asks for quotes, on two tidy
  Python libraries, reading files through tools that number the lines. A weaker model, or one that quotes from
  memory, may misquote; none was tried.

It ends here, for good. Not done: a person's reading of a sample of citations.
