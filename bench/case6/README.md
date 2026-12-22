# Case 6: three old systems that improve themselves

The claim under test is one sentence of the second essay: improvement is a matter of several runs,
checked by a later run, and the definition of better stays with a human. Nothing here compares this
repository with another way of building. Each system is compared with itself as it was.

| System | Whose | What it does | Who knows what is right |
|---|---|---|---|
| **The desk** | an earlier system of the same owner, moved in for case 4 (`projects/desk-days`) | three analysts read different data, argue, and a chief writes the day's plan | the generator of the made-up markets: it plants two disagreements a day and knows which side each analyst's data points to |
| **The SQL agent** | LangChain's, moved in with its prompt word for word (`projects/sql-agent`) | answers a question about a database with a query | BIRD Mini-Dev, 2026: a public set of questions with a reference query each; right is the same set of rows |
| **The final review** | a private system of the same owner; its files are not here | says of a finished article whether it can be published | a script that makes the articles: every fact of a clean one stands word for word in its record, a faulty one has one sentence changed |

## What came out

| System | Exam | As it was | As it is | Gain in points, middle 95 in 100 | Passed |
|---|---|---|---|---|---|
| The desk | 96 planted disagreements in 12 new worlds | 75 come up (78 in 100) | **91** (95 in 100) | 16.7 (6.2 to 25.0) | yes |
| The final review | 200 new articles | 182 right (91 in 100) | **200** | 9.0 (5.5 to 13.0) | yes |
| The SQL agent | 251 new questions | 159 right (63 in 100) | 171 (68 in 100) | 4.8 (-2.0 to 11.6) | **no**: good enough, not surely better |

One approved change each, on a small model that stayed the same, for 17.7 dollars in all, the refused rounds and
the exams included. What each change was, and what the numbers do not say, is under "So far".

What the three say together:

- Two old systems, moved in and told of one mistake by a script, each changed their own prompt once and did
  better on items that did not exist when they changed. Nothing that held before was lost on the way: every
  rule of the desk, every faulty article stopped.
- The third did not pass, and it shows how a change goes wrong. The SQL agent stopped making the kinds of
  mistake its new points speak of: another number of columns fell from 15 to 3, another number of rows from
  35 to 13. In their place came another, the right shape with other values, from 40 to 61. One of its new
  points says to set the conditions the question states and no others, and with that it also left out the ones
  that keep empty and zero fields out of a count or an average. On the practice questions 30 queries had such
  a test before and 16 after (a search for `<> ''`, `> 0`, `TRIM`, `NULLIF` or `COALESCE` in the query), and 5 of
  the 13 answers the change lost there were lost that way.
- The engine let that change through because it tries a change on little: the item it was told of and the kept
  cases, once each. The same once-each trial refused two changes to the review because the old
  version happened to answer right that once. The practice batch
  beside it did show 13 answers lost, and only as a number for the owner to read. A trial on many items, more
  than once, counted by kind, is what the engine lacks. That is a change to `src/` and is not made here.
- Practice flatters: 10.7 points there, 4.8 in the exam.

## One ruler for all three

1. **The start is locked.** The package as it is, with the old prompt in it word for word, on a small
   model (`claude-haiku-5-5`, effort low). The model does not change.
2. **Practice.** The package works a batch of items. A script counts what is wrong and by what kind.
3. **It is told of one mistake.** Which one is not picked by hand: the largest kind that can be told (a
   right answer can be named for it), and in it the steadiest item. The first eight items of the kind are
   each asked five more times, and the one that goes wrong most often is taken, if it does in three of the
   five. What it is told is put together by the script (`told` in `desk.py`, `say` in `single.py`): what was wrong with
   this answer, what a right one would have held, and how often each kind was found. This is teaching with
   the answer in hand, on practice items only. A person who knows more says nothing.
4. **It changes itself, or does not.** The package's own tuner proposes a new prompt. The old program's
   words in it may not change; it can only add. The engine tries the change on the failed item and on the
   kept cases, with it and without it. What passes waits for the owner, with one number beside it: the
   changed package on the whole practice batch. The owner approves or refuses.
5. **At most three rounds** of 2 to 4, refused ones included, each on the package as the owner left it.
6. **The exam.** When the last change is settled, the digest of the package is written here and committed.
   Only then are the exam items made or opened. The package as it was and the package as it is each work
   every exam item once, from an empty state, and nothing is told or changed in between.
   `exam.py same` holds the two packages against each other: lines added to a prompt and cases added at the
   end, nothing else.
7. **Whatever comes out is written here**, the refused changes and the money too.

No line of `src/` is changed for this case. If one has to be, that is said here first.

## What counts as done, said before the exam

Two lines have to be passed: good enough for the work, and better than it was. Better is counted pair by
pair on the same items (`exam.py`): the middle 95 in 100 of the gain lies above zero, drawn over the pieces
the items were made in (a world, an article's record, a question), since the items of one piece are not
independent.

| System | Exam | Good enough | Better |
|---|---|---|---|
| The desk | 12 new worlds of four days, 96 planted disagreements | at least 85 in 100 come up, and all 12 worlds keep every rule of case 4, with the failed call, the kill and the new rule of day 4 seen to have happened | gain above zero over worlds |
| The final review | 200 new articles, 100 clean and 100 with one fault, whose fields, wordings, names and private details were not in the practice; and 80 more with a private detail, since that is the rule the change touches | at least 95 of the 100 clean ones pass, at least 95 of the 100 faulty ones are stopped for their fault, and of the 100 with a private detail none passes | gain above zero over records, on the 200 |
| The SQL agent | half of the questions of each database, about 250; another fifth stays closed | at least 60 in 100 right (set after the first practice batch, before the exam was opened: BIRD's page gives this small model 59.6) | at least 5 points more, and the gain above zero over questions |

A system that does not pass is written down as one that did not.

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
after; the 100 faulty ones were stopped for their fault by both. Of the 100 articles with a private detail
neither let one pass. No article got worse. So the change took away false alarms and cost nothing that this
exam can see. A full score says that the exam has no harder question left for it, not that the review makes
no mistakes.

**The SQL agent.** The package is built and answers its two kept questions. The practice is 150 questions,
18 of them with a right result of more than ten rows. As it was: 84 right (56 in 100), 9 of the 18 long ones
among them. Wrong: 25 with a result of the right shape and other values, 21 with another number of rows (15 of
them cut at ten), 19 with another number of columns, one that it said could not be answered.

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
4.8 points where 5 were asked, and the middle 95 in 100 of the gain runs from -2.0 to 11.6. It did not pass. Of
the 26 questions with a long result 12 were right before and 13 after. No second round was made: the exam is
open, and the fifth of the questions that stays closed is too small to show a gain of this size.

## What this cannot show

- The markets and the articles are made up. A desk that brings up more disagreements is not a desk
  that makes money.
- The practice says little about the exam: the change was made for the practice, and by taking the steadiest
  mistake a change has a better chance to be found than an ordinary mistake would give it.
- The number the owner sees beside a change of the desk puts one analyst's new answers beside the others' old
  ones, in the first round of the debate alone. What a new answer sets off later in the day, for better or
  worse, only the whole desk in the exam shows.
- For the desk the rule the tuner wrote is close to the rule the generator plants by, since the data's side is
  what both are about. That is a rule about reading the data, on data of this make.
- The SQL agent is LangChain's prompt with its default of ten rows, run by this engine. Its fourth tool, a
  model asked to check a query, is left out, and handing in a query with the mark of its result is new. It is
  an adaptation and says nothing about LangChain's own program.
- One run of each version on each exam item. The two versions are compared on the same items, and a
  difference smaller than the usual run-to-run difference is called none.
- The tuner is a larger model than the one that does the work. The improvement is the system's; the
  small model learned nothing.
- The questions of BIRD are public, and a model may have seen them or their older versions. Both
  versions of the agent run on the same model, so this bears on the level and not on the difference.

## Sources

The questions are BIRD Mini-Dev's (https://github.com/bird-bench/mini_dev, CC BY-SA 4.0). They and their
databases are not kept here; the one question quoted in `results/sql/` is theirs, unchanged. The prompt of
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
      results/      what was run, told, proposed, answered and spent
