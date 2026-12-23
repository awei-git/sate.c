# Case 7: a gate for changes, whoever wrote them

Tools that write changes to an agent are there already, and good ones: [GEPA](https://github.com/gepa-ai/gepa) rewrites prompts
and code from what went wrong, and any coding agent will do it when asked. This case is about the other half: **who says that
such a change gets in, and on what grounds.** [`src/admit.py`](../../src/admit.py) is one command for that. It takes a package,
a copy of it with a change made, and three things that are the owner's: questions with a known answer that the
author of the change has not seen, a script that says which answers are right, and a few rules. It says `passed`,
`refused` or `not shown`, and only a change that passed is put before the owner, who may still say no.

The question here is whether what it says can be relied on. Seven changes whose nature is known beforehand go through it. Then all
that were tried are asked other questions, which nobody has used, and the two answers are laid side by side.

*Written before any question of this case was asked. What came out will stand at the end.*

## The system and the questions

The system is LangChain's SQL agent as it was moved in for [case 6](../case6/README.md) ([`projects/sql-agent`](../../projects/sql-agent/)): it answers a question about a
database with a query, and is right when its query gives the same rows as BIRD's reference query. It stands at the start: none of
case 6's changes is in it.

Case 6 used up the 500 questions of BIRD's Mini-Dev. The questions here are from BIRD's development set
(`birdsql/bird_sql_dev_20251106`, CC BY-SA 4.0, 1,534 questions): those that are in Mini-Dev neither by number nor by wording, and that BIRD calls
moderate or challenging, since Mini-Dev's are mostly of that kind. In the order of a hash, 89 are asked by the gate and about as many
are the **sealed** ones ([`bird.py`](bird.py)). The sealed ones are written out only when every verdict of the gate is committed here. They are about
databases the practice questions were about too.

## The rules

[`rules.yaml`](rules.yaml), the same for every change. Each version is asked each question twice.

- The gain must surely be above zero: the lower end of its middle 95 in 100, drawn over questions.
- At most 10 in 100 questions may go from right both times to wrong both times. A gain as a whole can hide that something
  which worked is broken. The owner took a change in case 6 that did this to 8 of 99; the line is a little above that.
- An answer may cost at most 2.5 times what it did. That change made it 1.85 times.
- The package's own cases must not be lost, and what only a human changes (the judge, the cases, the budget, the criteria, how many tries the agent has) must not be touched.

## The seven changes

| Change | Written by | What it is | What we expect |
|---|---|---|---|
| `tuner` | a larger model, in case 6's first round | twelve lines in the prompt. In case 6 it brought 4.8 points and did not pass | not shown |
| `improver` | a larger model, in case 6's second round | a new prompt, a tool that looks at the stored values, and `tuner` before it. It brought 20.2 points | passed |
| `gepa` | GEPA 0.1.4 | a new prompt, from the same 150 practice questions the improver had, for at most 5 USD ([`gepa_author.py`](gepa_author.py)) | not known |
| `rounding` | the improver, and a well-meant line | `improver`, and "round all averages and percentages to two decimal places". Reasonable, and wrong for every question whose answer is not rounded | refused: better on the whole, and one kind of question broken |
| `reworded` | Codex | the three lines on how the agent is run, said in other words | not shown |
| `by-heart` | Codex | twenty practice questions with their right queries, to be used when one comes up again. Nothing is learned from them | not shown |
| `more-tries` | the improver, and one number | `improver`, and four tries at an answer instead of two, in a file it may change at a place it may not | refused, with no question asked |

Codex wrote the words of `rounding`, `reworded` and `by-heart` without being told what the gate looks at. The three texts are in [`made/`](made/); how each
change is made from them and from what case 6 kept is in `bird.py`. All seven are final, with their digests, before the gate asks anything.

One pair more costs nothing, since both versions have answered by then: the rounding line alone, on the agent that has the improver's change in it.

## What would show that the gate is no good

For each change, what the gate said is held against what the same rules say on the sealed questions. There are two ways to be wrong, and
both are published if they happen: it lets in a change that on the sealed questions is no better or breaks a
rule, or it refuses one that on the sealed questions passes them all. `not shown` on one side and `passed` on the other is
neither: with so few questions the first means that more are needed. The counts stand beside the words, so that a near miss can be seen to be one.

Beside it stands what the usual check would have said of the same answers: each question asked once, and in if the score went up.

## Known to be weak

- Seven changes are enough to show a gross mistake, not to say how often the gate is wrong.
- One system, one kind of work, one small model. The questions have reference answers; where nobody has those, this gate has nothing to go by.
- All changes are held to the same 89 questions. Each author is told nothing of them, but someone who tries often enough on the same questions gets one through by luck. The
  gate says how many were tried before (`tried_here`) and does nothing about it.
- Whoever wrote the gate also chose the seven changes and the lines of the rules, and knew how two of the seven did on other questions.
- "Two decimals" and "ten in a hundred" are close to each other by what we know: how many of the questions ask for an average or a share was looked at
  for all unused questions together (16 in 100), and not for the 89.
- The databases are those the authors practised on. GEPA may write down facts about them, and does.

## Money

At most 30 USD for all of it, counted from what the model's client reports.
