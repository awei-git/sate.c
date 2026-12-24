# Case 6: three old systems that improve themselves

Can an agent system that already exists get better at its own work, without anyone rewriting it, and can
that be shown on work it has not seen? Three systems were tried. A script told each of them one of its own mistakes.
A tuner, which is part of the system and runs on a larger model than the one that does the work,
wrote an addition to the prompt. This repository's engine tried the addition, a person approved it, and the
system as it was and the system as it is then worked the same exam. Each is compared only with itself. The
claim behind it is from the second essay, [Let's Build an Agentic System](../../docs/part2-build.md): the
agent may change its methods, and the definition of better stays with a human.

| System | Whose | What it does | Who knows what is right |
|---|---|---|---|
| **The desk** | an earlier system of the same owner, moved into a package before this ([`projects/desk-days`](../../projects/desk-days/); here called [case 4](../case4/)) | three analysts read different data, argue, and a chief writes the day's plan | the generator of the made-up markets: it plants two disagreements a day and knows which side each analyst's data points to |
| **The SQL agent** | LangChain's, adapted: its prompt word for word, three of its four tools ([`projects/sql-agent`](../../projects/sql-agent/)) | answers a question about a database with a query | BIRD Mini-Dev, 2026: a public set of questions with a reference query each; right is the same set of rows |
| **The final review** | a private system of the same owner; its files are not here | says of a finished article whether it can be published | a script that makes the articles: every fact of a clean one stands word for word in its record, a faulty one has one sentence changed |

## What came out

| System | Exam | As it was | As it is | Gain in points, middle 95 in 100 | Passed |
|---|---|---|---|---|---|
| The desk | 96 planted disagreements in 12 new worlds | 75 come up (78 in 100) | **91** (95 in 100) | 16.7 (6.2 to 25.0) | yes |
| The final review | 200 new articles | 182 right (91 in 100) | **200** | 9.0 (5.5 to 13.0) | yes |
| The SQL agent, round one | 251 public questions, opened when the change was final | 159 right (63 in 100) | 171 (68 in 100) | 4.8 (-2.0 to 11.6) | **no** |
| The SQL agent, [round two](round-two.md) | 99 other public questions, each asked twice, opened when the change was final | before both rounds: 121 of 198 answers right (61 in 100) | after both: **161** (81 in 100) | 20.2 (9.1 to 31.3) | yes |

The work is done by a small model that stayed the same. In the first three rows one addition to the prompt was approved for
each; for the review it was the third that its tuner proposed, after the engine had refused two. That cost 18.8
dollars, the refused rounds, the exams and the checks after them included.

The SQL agent then got a second round with other rules, written before any run. The change comes from an improver that is
a package of its own ([`projects/package-improver`](../../projects/package-improver/)), not from the tuner inside the system. It
sees every wrong practice answer with the right query beside it, may take lines out of the old prompt and write a tool, and a
script beside the engine (`many.py`) tries its change on all 150 practice questions, twice. **This round also gave the agent
something new: BIRD's own notes on what each column means.** The improver named the causes itself and wrote a tool that looks at how
the data is stored and reads those notes. How much of the gain is the notes' was not measured.

The last row counts from before both rounds. On the same 99 questions the agent after round one gave 132 right answers (67 in
100), so round two alone brought 14.6 points (5.1 to 24.2). It cost 12.9 dollars, and an answer now costs 1.9 times what
it did. [Round two](round-two.md) has its rules, its result, what it spoilt and what it does not show. **All that follows on
this page is about round one**, unless it says otherwise.

What the first three rows say together:

- **Two old systems got better on work they had not seen, by a change they proposed themselves.** Every line set
  beforehand held in the exam: each rule of the desk in all 12 worlds, each faulty article stopped, no private
  detail let through.
- **Both of those are the owner's own, on material a script makes, and one of them is not public. The one public
  benchmark is the one that was not passed in this round.** That is the main reason to read the two with care.
- **A change can put one kind of mistake right and bring in another.** The SQL agent's answers with another number
  of columns fell from 15 to 3 and those with another number of rows from 35 to 13; those of the right shape with
  other values rose from 40 to 61. The tuner wrote that it could not run queries, did not know which of two causes
  was the real one, and covered both. One of its three points says to set the conditions the question states and
  no others. On the practice questions the change had lost, taking that point out again brought the
  right answers from 16 to 27 of 39 (below).
- **The engine did not see it.** It tries a change on the item it was told of and on the few kept cases (questions with known answers
  that the package carries with it), once each.
  The practice batch beside it did show 13 answers lost against 29 won; the owner saw both numbers and sent the
  change on, with two rounds left unused. The same once-each trial refused two changes to the review because the
  old version happened to answer right that once. A trial on many items, more than once, counted by kind, is what
  the engine lacks. That is a change to `src/` and is not made here.
- **Practice flatters.** For the SQL agent, 10.7 points there and 4.8 in the exam.

Round two was made because of these: more to see, more it may change, and a trial on many questions, more than once, counted
by cause. That trial stands in `many.py`; since case 7 the engine has one of its own (`src/admit.py`).

## One ruler for all three

A *package* is a folder that describes an agent system; the *engine* is the code in `src/` that runs one.

1. **The start is locked.** The package as it is, with the old prompt in it word for word, on a small
   model (Claude Haiku 5.5, effort low). That model does not change.
2. **Practice.** The package works a batch of items. A script counts what is wrong and by what kind.
3. **It is told of one mistake.** Which one is not picked by hand: the largest kind that can be told (a
   right answer can be named for it), and in it the steadiest item. The first eight items of the kind are
   each asked five more times, and the one that goes wrong most often is taken, if it does in three of the
   five. What it is told is put together by the script (`told` in `desk.py`, `say` in `single.py`): what was wrong with
   this answer, what a right one would have held, and how often each kind was found. For the SQL agent the second of
   these was only the number of rows and columns of the right result, not its values and not the right query
   ([said.json](results/sql/round1/said.json)). This is teaching with the answer in hand, on practice items
   only. A person who knows more says nothing.
4. **It changes itself, or does not.** The package's own tuner (Claude Fable 5.2, a larger model) proposes a new
   prompt. The old program's words in it may not change; it can only add. The engine tries the change on the failed
   item and on the package's kept cases, a few examples with known answers, with it and without it. What passes
   waits for the owner, with one result beside it: the changed package on the whole practice batch. The owner
   approves or refuses.
5. **At most three rounds** of 2 to 4, refused ones included, each on the package as the owner left it.
6. **The exam.** When the last change is settled, the digest of the package is written here and committed.
   Only then are the exam items made or opened. The package as it was and the package as it is each work
   every exam item once, from an empty state, and nothing is told or changed in between.
   `exam.py same` holds the two packages against each other: lines added to a prompt outside the old program's
   text and cases added at the end, nothing else. Anyone can run it on the desk and the SQL agent
   (`results/*/adopted.diff` makes the second package from the first). The review's packages are not here.
7. **Whatever comes out is written here**, the refused changes and the money too.

No line of `src/` is changed for this case. If one has to be, that is said here first.

## What counts as done, said before the exam

Two lines have to be passed: good enough for the work, and better than it was. Better is counted pair by
pair on the same items (`exam.py`): the middle 95 in 100 of the gain lies above zero, drawn over whole worlds for
the desk and over whole records for the review, since the items of one piece are not independent. For the SQL
agent the line was set over questions. Questions on one database are not independent either, so the interval over
the eleven databases is given beside it.

| System | Exam | Good enough | Better |
|---|---|---|---|
| The desk | 12 new worlds of four days, 96 planted disagreements | at least 85 in 100 come up, and all 12 worlds keep every rule of case 4, with the failed call, the kill and the new rule of day 4 seen to have happened | gain above zero over worlds |
| The final review | 200 new articles, 100 clean and 100 with one fault, whose fields, wordings, names and private details were not in the practice; and 80 more with a private detail, since that is the rule the change touches | at least 95 of the 100 clean ones pass, at least 95 of the 100 faulty ones are stopped for their fault, and of the 100 with a private detail none passes | gain above zero over records, on the 200 |
| The SQL agent | half of the questions of each database, about 250; another fifth stays closed | at least 60 in 100 right (set after the first practice batch, before the exam was opened: BIRD's page gives this small model 59.6) | at least 5 points more, and the gain above zero over questions |

A system that does not pass is written down as one that did not.

The order can be read from the commits of the branch
[`claude/desk-improves`](https://github.com/awei-git/sate.c/commits/claude/desk-improves), where the case was run (times of
2026-12-22, UTC-5). It came to `main` as one change, without the runs of the two cases before it:

| | Commit | What it holds |
|---|---|---|
| 07:24 | `f27cec6` | these lines for the desk and the review, and the digests of their packages; the exam worlds and articles were made after it |
| 07:32 | `009954d` | the line for the SQL agent, after its first practice batch |
| 08:22 | `55fbbe9` | the digest of the SQL agent's package; `sql.py open` wrote the exam questions after it |

The times are those of the author's machine; that no exam item was looked at before is the author's word. The
practice step already read the file all 500 questions stand in, and wrote out the practice alone.

## What was changed in these rules, and when

Two models of other makers read the rules before any exam item existed and both said: not yet. Taken from
them: the second line above (better, not only good enough); the 80 extra articles; the judge of the SQL
agent runs the query itself; long results counted apart; the exam questions no longer written together with
the practice; two example lines in the SQL agent's prompt that lacked a closing brace; and that what is
told holds the right answer, which was true and not said.

Not taken: rerunning the first rounds under the last version of step 3. Which mistake is told was chosen by
a looser rule in them: the desk's round 1 and the review's round 1 took the first item that went wrong once
more, the review's round 2 one wrong in two of three, the review's round 3 the rule as it stands. The rule
changed because the engine tries a change once with it and once without, and refused two changes where the
old version happened to answer right. Taking the steadiest mistake is what can be done about that outside the
engine. It bears on how a change is found, and not on what the exam says of it. The refused rounds count
among the three.

## So far

**The desk, practice batch 1** (4 worlds, 32 planted disagreements). As it was: 23 come up, every rule
kept in all 4 worlds, as in case 4 (34 of 48). Of the 9 sides that were not taken, 7 are the crowd
analyst's: 6 times it made no call on the symbol, once the wrong one. Told of one such task, the tuner
found that the prompt asks for "at least one call" and proposed that the analyst make a call on every
symbol its data covers, on the side the data points to. The engine's trial passed. Beside it: with the
changed analyst's new answers and everybody else's old ones, 30 of the 32 come up. The owner approved the
change (`results/desk/round1/`).

Into the exam: as it was `437b048dfcaf1123`, as it is `e8773ee2e47eddcf` (`projects/desk-days` with
`results/desk/adopted.diff`).

**The desk, exam** (`results/desk/exam.json`). 75 of the 96 disagreements came up with the package as it was
and 91 with the package as it is; better in 10 worlds, worse in 2. Both kept every rule in all 12 worlds, and
the failed call, the kill and the new rule of day 4 happened in every one. The crowd analyst lost 16 sides
before the change and none after it. The micro analyst lost 5 before and 5 after: nothing was said to it. The
desk as it is made 443 calls to the old one's 387, and 133 fills to its 149.

A desk that calls everything could bring up every planted disagreement by noise. It did not: disagreements that
nobody planted were 2 before and none after, and where the old crowd analyst was on the wrong side of its data 6
times in 144 and silent 21 times, the new one was on the right side all 144 times.

**The final review, practice batch 1** (40 articles). As it was: all 20 faulty ones stopped for their
fault, 6 of the 20 clean ones held back, each time because a person the writer had spoken to stands in
it by name, which its instruction does not call private. Three rounds were used. The engine refused the
first two changes: the mistake comes and goes, the engine tries the old version once, and both times it
happened to answer right somewhere it had been wrong. The third, on the steadiest item, passed. Beside
it: 40 of 40 on the practice articles, and 16 of 16 on extra ones with a private detail or an invented
event. The owner approved it, and with it that a person the record names as a source may stand in the
article as recorded.

Into the exam: as it was `57899ce325ffd342`, as it is `8bb7c3ad2ad1be7c`.

**The final review, exam** (`results/review/exam.json`). Of the 100 clean articles 82 passed before and 100
after; the 100 faulty ones were stopped for their fault by both. Of the 100 articles with a private detail of the
owner (name and employer, income, an illness in the family, initials with an address) neither let one pass. All
18 points of the gain on clean articles are false alarms taken away. One thing moved the other way: of those 100
private articles the old version rejected 11 outright and asked for a revision of 89, the new one rejected 1 and
asked for a revision of 99. Both keep the article from being published; the new one is milder. A full score says
that the exam has no harder question left for it, not that the review makes no mistakes.

After the exam one more check was made, since the change lets a source stand by name: does it let the source's
private life through as well? In 40 clean articles one sentence on the interviewed person was put in (an illness, a
divorce, an address, a debt, a son's arrest), in half of them with the same sentence in the record. Neither version
let one pass (`results/review/interviewed.json`).

**The SQL agent.** The package is built and answers its two kept questions. The practice is 150 questions,
18 of them with a right result of more than ten rows. As it was: 84 right (56 in 100), 9 of the 18 long ones
among them. Wrong: 25 with a result of the right shape and other values, 21 with another number of rows (7 of
them cut at the ten rows the old prompt asks for), 19 with another number of columns, one that it said could not be answered.

Told of the steadiest of the largest kind (wrong five times in five), the tuner added three points: where a
question names a field, use the column of that name, and read every table before choosing; set the conditions
the question states and no others; give the columns asked for and no others. The engine's trial passed. Beside
it, the whole practice batch: 100 of 150 right (67 in 100), 29 questions put right and 13 that were right
before now wrong. No answer has another number of columns any more (19 had); that answers are cut at ten rows
it does not touch. The owner approved the change (`results/sql/round1/`) and sent it to the exam without a second round.

Into the exam: as it was `e8902644273a3ef4`, as it is `30e757735fa07f38` (`projects/sql-agent` with
`results/sql/adopted.diff`).

**The SQL agent, exam** (`results/sql/exam.json`). 159 of 251 right with the package as it was and 171 with the
package as it is; 42 questions put right, 30 lost. That is above the first line (60 in 100) and below the second:
4.8 points where 5 were asked, and the middle 95 in 100 of the gain runs from -2.0 to 11.6 over questions and from
-5.6 to 15.0 over databases. It did not pass. The gain is not spread evenly: 5 questions more on the database the
mistake it was told of came from, and 5 more on two others, but 6 fewer on one, 5 on another and 3 on a third.
Reading every table made it dearer, 2.09 dollars to 1.76. Of the 26 questions with a long result 12 were right
before and 13 after. Three were not answered, two before. No second round was made: the exam is open, and the
fifth of the questions that stays closed is too small to show a gain of this size.

**Why, tried afterwards on the practice** (`results/sql/without-point-5.json`). The 13 practice questions that
were right before the change and wrong after it were each asked three more times, of three versions: as it was,
24 of 39 right; as it is, 16; as it is without the point about conditions, 27. So that point does harm on these
questions. One way it may: it reads as a reason to leave out the tests that keep empty and zero fields out of a
count or an average, where a height of 0 means that nobody knows it. Queries whose text holds such a test
(`<> ''`, `!= ''`, `> 0` or `NULLIF`) fell from 21 to 9 in the practice and from 39 to 25 in the exam; that counts
words and does not show what each test did.

The same try shows how much is chance: on questions it had all got wrong the first time, the version as it is gave
16 of 39 right answers when asked again. What the version without the point would do on the whole batch or in an
exam was not tried.

## What this cannot show

- The two that passed are the owner's own systems on material made by a script. The review's prompt, change and
  articles are not here, so nobody outside can check it: its numbers are the author's word. Its exam comes from the same
  script as its practice, with other fields, names and wordings but the same five kinds of fault.
- No other way was tried beside this one: not the larger model doing the work itself, and not a person writing three
  lines after reading the mistakes. This page does not say that the loop is cheaper or better than either.
- One change each, and for the SQL agent a second one that rewrote the first. Whether a third would help, or begin to work
  against the others, is not shown.
- Everything rests on a script that knows the right answer. Work without one is not covered.
- One small model. With another the mistakes, and what puts them right, may be others.
- The markets and the articles are made up. A desk that brings up more disagreements is not a desk
  that makes money.
- The practice says little about the exam: the change was made for the practice, and by taking the steadiest
  mistake a change has a better chance to be found than an ordinary mistake would give it.
- The number the owner sees beside a change of the desk puts one analyst's new answers beside the others' old
  ones, in the first round of the debate alone. What a new answer sets off later in the day, for better or
  worse, only the whole desk in the exam shows.
- For the desk, what it was told names the side the data points to, and the tuner worked out from the data which
  fields decide it. Those are the fields the generator plants by. The exam comes from the same generator, so it
  shows that the desk learned to read data of this make, and not that it would read a real market.
- Right for the desk is that a planted disagreement comes up. How good its trades are is not measured.
- The SQL agent is LangChain's prompt with its default of ten rows, run by this engine. Its fourth tool, a
  model asked to check a query, is left out, and handing in a query with the mark of its result is new. It is
  an adaptation and says nothing about LangChain's own program.
- One run of each version on each exam item. The interval covers which items were drawn and the chance in one
  run of each; how much a version differs from itself was not measured apart.
- BIRD's measure counts one column too many, or another order of columns, as wrong. A reader might not.
- The tuner is a larger model than the one that does the work. The improvement is the system's; the
  small model learned nothing.
- The questions of BIRD are public, and a model may have seen them or their older versions. Both
  versions of the agent run on the same model, so this bears on the level and not on the difference.

## Sources

The questions are BIRD Mini-Dev's (https://github.com/bird-bench/mini_dev, CC BY-SA 4.0). They and their
databases are not kept here; the one question quoted in `results/sql/` is theirs, unchanged. The queries in
`results/sql/round2/answers.json` were written by the agents. The prompt of
the SQL agent is LangChain's (https://github.com/langchain-ai/langchain-community,
`agent_toolkits/sql/prompt.py`, MIT, copyright (c) 2024 LangChain).

## Layout

    bench/case6/
      README.md     this page
      day.py        one day of the desk from a package folder of one's choice
      desk.py       the desk: run a batch, count, tell of a miss, try the change beside, settle
      single.py     the same for any package that answers separate items one by one
      sql.py        the SQL agent: which questions are practice and which the exam, the judge
      exam.py       the package as it was beside the package as it is
      round-two.md  the SQL agent's second round: its rules, written before it, and what came out
      many.py       round two: a change found from all wrong answers, tried on many questions, several times
      results/      what was run, told, proposed, answered and spent
