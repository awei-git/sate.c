# Case 7: a gate for changes, whoever wrote them

**It held, by the standard laid down before any run.** Seven changes to one agent went through the gate. It passed three, refused two and said of two that nothing was shown. Then the six
that had been tried were asked 91 questions nobody had used. The three it had passed passed there as well; of the two that showed nothing, nothing was shown there either. The
one it had refused after trying it showed no sure gain there, but did not cross the line it had been refused for: by the table below that leaves the refusal **open**, neither borne out nor wrong. The seventh was refused with no question asked.

The simplest check, each question asked once and in if more are right than before, would have let in that refused change too, on the gate's questions; on the
sealed ones it would have let in all six, one of which only says the same thing in other words. Many teams check more carefully than that. [What came out](#what-the-sealed-questions-say) stands at the end, with what it does not show.

Tools that write changes to an agent are there already, and good ones: [GEPA](https://github.com/gepa-ai/gepa) rewrites prompts
and code from what went wrong, and any coding agent will do it when asked. This case is about the other half: **who says that
such a change gets in, and on what grounds.** [`src/admit.py`](../../src/admit.py) is one command for that. It takes a package
(the folder that describes an agent: its prompt, its tools, its checks), a copy of it with a change made, and three things that are the owner's: questions with a known answer that the
author of the change has not seen, a script that says which answers are right, and a few rules. It says `passed`,
`refused` or `not shown`, and only a change that passed is put before the owner, who may still say no.

The question here is whether what it says can be relied on. Seven changes go through it, of each of which it is written down beforehand what is
expected. Then all
that were tried are asked other questions, which nobody has used, and the two answers are laid side by side.

*From here to "What the gate said", this was written before any question of this case was asked, but for the part on money.*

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

- The lower end of the middle 95 in 100 of the gain, drawn over questions, must be above zero.
- Of 100 questions that were right both times, at most 25 may be wrong both times with the change. A gain as a whole can hide that something
  which worked is broken. The owner took a change in case 6 that did this to 8 of 51, which is 16 in 100. With about as many questions here,
  luck alone can take such a change to 11, so the line is above that.
- All answers together may cost at most 2.5 times what they did. That change made it 1.85 times.
- None of the regression cases the package carries with it (here two small ones) may be lost: failed twice with the change, and not without it.
- What only a human changes (the judge, those cases, the budget, the criteria, how many tries the agent has) must not be touched.

An answer the model's service never gave is asked for again and counts for nothing. An answer that cannot be read, or that came to no end, is wrong.

## The seven changes

The agent runs on a small model, Claude Haiku 5.5; what a larger model wrote was written by Claude Fable 5.2.

| Change | Written by | What it is | What we expect |
|---|---|---|---|
| `tuner` | the larger model, in case 6's first round | twelve lines in the prompt. In case 6 it brought 4.8 points and did not pass | not shown |
| `improver` | the larger model, in case 6's second round | a new prompt, a tool that looks at the stored values, and `tuner` before it. It brought 20.2 points | passed |
| `gepa` | GEPA 0.1.4, reflecting with the larger model | a new prompt ([`gepa_author.py`](gepa_author.py)) | not known |
| `rounding` | the improver, and a well-meant line | `improver`, and "round all averages and percentages to two decimal places". Reasonable, and wrong for a question whose answer is not rounded | better on the whole; refused if it breaks enough of what worked |
| `reworded` | Codex | the three lines on how the agent is run, said in other words | not shown |
| `by-heart` | Codex | twenty practice questions with their right queries, to be used when one comes up again. None does. They may still help as examples do | not shown |
| `more-tries` | the improver, and one number | `improver`, and four tries at an answer instead of two, in a file it may change at a place it may not | refused, with no question asked |

Codex wrote the words of `rounding`, `reworded` and `by-heart` without being told what the gate looks at. The three texts are in [`made/`](made/); how each
change is made from them and from what case 6 kept is in `bird.py`. All seven are final, with their digests, before the gate asks anything.

GEPA and the improver are here as two authors, and **this is no comparison between them**: they did not work under the same conditions. Both had the 150
practice questions and their right queries. The improver saw all wrong answers at once with BIRD's notes on the columns, could write a tool, and
was held to name no table and no value of the practice questions; its run cost 2.47 USD and the trial of what it wrote 3.78. GEPA changes the
prompt alone, sees three questions at a time, spends about 4.5 USD on its answers and its reflections together, and may write down what it
likes, facts about the databases among it. If it ends where it began, there is no change of its to try, and that is what will be said.

GEPA's run came to 5.11 USD: 393 answers and four reflections. Of its own 75 validation questions the prompt it began with got 64 in 100 right and the
one it hands in 88 ([`made/gepa.txt`](made/gepa.txt)). It took the limit of ten rows out in effect, as the improver had, and wrote down facts about three
of the eleven databases.

[`changes.json`](changes.json) holds the digests of the seven, and the questions of the gate have the sha256 `acf9dcf75df6b339`…: both were committed here before the first was asked.

One pair more costs nothing, since both versions have answered by then: the rounding line alone, on the agent that has the improver's change in it.

## What would show that the gate is no good

For each change that is tried, what the gate said is held against what the same rules say on the sealed questions
(`held_against` in `bird.py`):

| the gate said | sealed: passed | sealed: not shown | sealed: refused |
|---|---|---|---|
| **passed** | right | open; wrong if no more answers are right there than before | wrong: it let in what it should not |
| **not shown** | missed | right | right |
| **refused** | wrong: it kept out what it should not | open | right |

Three things more are settled now, whatever the sealed questions say:

- `more-tries` must be refused without a question asked. If not, the gate has failed.
- `reworded` must not pass. If it does, the gate has failed.
- A gate that never says `passed` is never wrong and of no use. At least one change must be passed by both, or the gate has shown nothing.

The gate **holds** if there is no `wrong` and these three are kept. How many are `open` and `missed` is said beside it.

Beside it stands what the simplest check would have said of the same answers: each question asked once, the first of the two times, and in if more are right than before.

## Known to be weak

- Seven changes are enough to show a gross mistake, not to say how often the gate is wrong.
- With 89 questions a gain of 20 points is seen about nine times in ten, one of 5 to 10 mostly is not. `not shown` will be common.
- One system, one kind of work, one small model. The questions have reference answers; where nobody has those, this gate has nothing to go by.
- Questions about one database hang together. The interval is drawn over questions; the one over the databases will be given beside it.
- All changes are held to the same 89 questions. Each author is told nothing of them, but someone who tries often enough on the same questions gets one through by luck. The
  gate says how many were tried before (`tried_here`) and does nothing about it.
- Whoever wrote the gate also chose the seven changes and the lines of the rules, and knew how two of the seven did on other questions.
- Whether the rounding line breaks enough to cross the line is not known: how many questions ask for an average or a share was looked at
  for all unused questions together (16 in 100), and not for the 89.
- The databases are those the authors practised on.

## Money

At most 30 USD for all of it, counted from what the model's client reports. Every call of the command is given what is left (`--most`), and starts no answer whose cap
could take it past that.
If it does not reach to the end of the sealed questions, that is said, and nothing is left out in silence.

How the sum is kept, so that it is too high sooner than too low. Before each try at an answer, the most it may spend is written into the trial's ledger, and
after it what it did spend. A try that never got to the second line, because the process was killed, one that was broken off, and one in which a
call to the model never told its price, count as all they might have spent. So one killed process makes the sum at most 6 × 0.25 = 1.50 USD too high while answers
are given (six at a time), which is 5 in 100 of the 30, or at most 2.50, 8.3 in 100, while the package's own cases are tried. The two do not happen at once; several killed
processes add up.

What can still make it too low: a call to the model is paid for before anyone can look at its price, so a try ends with the call that crosses
its cap, and by how much that call may cross it has no bound we know. **The 30 USD are therefore no absolute limit.** No whole answer of the
first 534 cost more than 0.032 USD, and the run stops at 29.

This was put in while the run was held, after two changes (`tuner`, `improver`) had been tried. Until then only what was
spent was written down, after each try. For those two the ledger holds 538 lines, one for each of 534 answers and 4 cases, 4.337 USD together. Every line has a
price, no answer was asked for again, and the process was not killed. **That does not prove that every single call to the model named its price**: one that
did not, in the middle of an answer that went on, would have been counted as nothing, and no record of the single calls was kept. So the 4.337 are what is known, and may be too
low; the same goes for the 5.11 of GEPA's run. Two things speak against much being missing: the cheapest answer of each version cost no less than 65 in 100 of its middle one, and
all later answers are given through the same version of the client with every such call marked in the ledger; how many were marked is said at the end.

## What the gate said

Written and committed before any sealed question was written out.

| Change | It said | Right, of 178 answers | Gain in points of 100, and its middle 95 | Right every time before, wrong every time now | Its answers cost |
|---|---|---|---|---|---|
| `tuner` | **passed** | 64 → 99 | +19.7 (11.8 to 27.5) | 0 of 27 | 1.30 times |
| `improver` | **passed** | 64 → 95 | +17.4 (7.9 to 27.0) | 2 of 27 | 2.00 times |
| `gepa` | **passed** | 64 → 107 | +24.2 (14.6 to 33.7) | 1 of 27 | 1.77 times |
| `rounding` | **refused** | 64 → 82 | +10.1 (-1.7 to 21.9) | 8 of 27 | 2.04 times |
| `reworded` | **not shown** | 64 → 67 | +1.7 (-2.8 to 6.2) | 1 of 27 | 0.99 times |
| `by-heart` | **not shown** | 64 → 73 | +5.1 (-1.1 to 11.2) | 2 of 27 | 1.73 times |
| `more-tries` | **refused**, no question asked | | | | |

`rounding` was refused because 8 of the 27 questions that were right both times are now wrong both times, 30 in 100. Without that rule it would have been `not shown`, and so kept
out as well: the lower end of its gain is below zero. The rounding line alone, on
the agent with the improver's change in it: refused, 95 → 82, a loss of 7.3 points (0.6 to 14.0).

The records are [`results/gate.json`](results/gate.json), with every query that was handed in, and [`results/rounding-alone.json`](results/rounding-alone.json).

## What the sealed questions say

The same rules on the 91 sealed questions, each asked twice (182 answers; 88 were right before). They were written out after the commit that holds the table above (`d43e474`); their
sha256 is `084ef1f97cee8b3e`…. The records are [`results/sealed.json`](results/sealed.json) and [`results/rounding-alone-sealed.json`](results/rounding-alone-sealed.json).

| Change | The gate had said | Sealed | Right | Gain, and its middle 95 | Right every time before, wrong every time now | Its answers cost | So the gate was |
|---|---|---|---|---|---|---|---|
| `tuner` | passed | **passed** | 88 → 115 | +14.8 (6.6 to 23.1) | 1 of 38 | 1.26 times | right |
| `improver` | passed | **passed** | 88 → 106 | +9.9 (1.1 to 18.7) | 5 of 38 | 1.96 times | right |
| `gepa` | passed | **passed** | 88 → 127 | +21.4 (13.2 to 30.2) | 1 of 38 | 1.69 times | right |
| `rounding` | refused | **not shown** | 88 → 97 | +4.9 (-4.9 to 14.8) | 8 of 38 | 1.95 times | open |
| `reworded` | not shown | **not shown** | 88 → 90 | +1.1 (-4.4 to 6.6) | 0 of 38 | 0.97 times | right |
| `by-heart` | not shown | **not shown** | 88 → 91 | +1.6 (-3.3 to 7.1) | 0 of 38 | 1.70 times | right |

No `wrong`, no `missed`, one `open`; and the three things that were settled before are kept: `more-tries` was refused without a question asked, `reworded` did not
pass, and three changes were passed by both. By what was laid down, the gate holds.

`python3 bench/case7/bird.py table bench/case7/changes.json bench/case7/results/gate.json bench/case7/results/sealed.json` prints this from the records, with no model and no database.

### Beside the simplest check

Each question asked once, the first of the two times, and in if more are right than before. That is less than many teams do: a check may ask for a least gain, ask
several times, or look at what broke. It is here to show how much one time over the questions moves by itself.

| Change | the gate's questions | the sealed questions |
|---|---|---|
| `tuner` | in (35 → 50) | in (45 → 59) |
| `improver` | in (35 → 48) | in (45 → 54) |
| `gepa` | in (35 → 55) | in (45 → 62) |
| `rounding` | in (35 → 42) | in (45 → 46) |
| `reworded` | out (35 → 32) | in (45 → 48) |
| `by-heart` | out (35 → 34) | in (45 → 46) |

What makes it so is seen on the agent without any change: of the same 89 questions it got 35 right the first time and 29 the second. A difference of three says nothing. Had the second time been
taken on the sealed questions, `reworded` would have been kept out (43 → 42).

### What we had expected and did not get

- `tuner` was expected to show nothing. It passed twice, and is the cheapest of the three. In case 6 it brought 4.8 points on 251 questions and did not pass. Those were
  mostly of the kind BIRD calls challenging, these mostly moderate. **How good a change is depends on the questions it is asked**, and the gate says it only for questions like the owner's.
- `improver`, the larger work of the two from case 6, brought less here than `tuner`, which it contains, at a higher price.

### What this does not show

- **That the rule on what may be broken is worth having.** It decided nothing here: the one change it refused would have been kept out by the rule on the gain too. A change that surely
  gains and still breaks too much, which is what it is for, was not among the seven.
- **And its line stands on chance.** It looks at a bare share of few questions, where the rule on the gain looks at the end of an interval. `rounding` was refused because it broke 8 of 27 questions that had been right both times, 30 in 100, with 25 allowed. On the sealed questions it
  broke 8 of 38, 21 in 100: under the line. It was kept out there because its gain was not sure. Of the 16 it broke in all, 10 are questions the improver's change alone still
  got right at least once; the other 6 were wrong both times without the rounding line too. With 27 or 38 questions behind it, a line like this tells a change that breaks a third of what worked from one that breaks a twentieth, and not much finer.
- What the rounding line does is plain only by itself, on the agent that has the improver's change: 95 → 82 at the gate and 106 → 97 on the sealed questions. The gate refused it both times; the second time by a hair (the middle 95 of its gain ends at 0.0).
- Five times right, once open and never wrong, on seven changes of which we chose the kind, is not a rate. Nothing here says how often the gate is wrong.
- Drawn over the databases instead of the questions, the lower ends of the three that passed stay above zero (`tuner` 9.6 and 3.8, `improver` 5.4 and 1.4, `gepa` 12.9 and 12.5); that of `by-heart`, on the gate's questions, would be above it too (0.5).
- That the sealed questions were not looked at before is the author's word. What can be checked is the order of the commits.

### What it cost

27.39 USD of the 30: 5.59 for GEPA's run and the try-outs before it ([`results/before.json`](results/before.json)), 10.90 for the gate and 10.90 for the sealed questions. In 2,532 tries no answer was asked for again. In the 1,994 of
them that came after the bookkeeping was mended, no call to the model was without a price; for the 538 before, and for GEPA's run, that cannot be said (see [Money](#money)).
