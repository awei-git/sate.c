# The SQL agent, round two

**It passed.** The agent answers a question about a database with a query. It was examined on 99 questions that were kept
closed until the change was final, each asked twice. As it was before either round, 61 in 100 of its answers were right.
With the changes of both rounds in it, 81 in 100 were. That is 20.2 points more, and with so few questions the true gain
may be anything from 9.1 to 31.3 (the middle 95 in 100). To pass, it had to be at least 10 points with the lower end above zero.

Not all of it need be the change's own work: in this round the agent was also given BIRD's notes on what each column means,
and the tool it was given reads them. How much each of the two brought was not measured. An answer now costs 1.9 times as much.

The rules below were written before any run; [what came out](#what-came-out) stands at the end. Three words they use: a
*package* is the folder that describes an agent; a *kept case* is a question with a known answer that the package carries
with it, so that no change may lose it; to *open* questions is to write them out of BIRD's public file for the first
time in this work.

The SQL agent is the one of the three systems that did not pass ([README](README.md)): 159 of 251 right as it was
moved in, 171 with the change its tuner found. This round asks whether the system finds a better change when it is
shown more, may change more, and has its change tried more.

## What was wrong with round one

- The tuner was shown one wrong answer out of 66: the question, the query handed in, which tools the agent had called, and that
  the right result has as many rows and columns as this one and other values. It was also told how many of the 66 were
  wrong in each of four ways. It did not see the right query, the right rows, or any of the other 65 answers.
- It could add lines to the prompt. It could not take out a line of the old prompt, and could not add a tool.
- The engine tried its change on that one question, once with it and once without. The change put 29 practice
  questions right and spoilt 13, and nothing in the trial could show that.

## What is different

1. **All of it is shown.** The improver (`projects/package-improver`, Claude Fable 5.2, one run of a coding agent)
   gets every practice question that was not right each of two times: the question, the query handed in, the
   right query, and the first rows each gives. It is teaching with the answer in hand, on practice questions.
2. **It says why, first.** Before it changes anything it puts every wrong answer under one cause, in its own words
   (`causes.json`). What the change does is then counted by those causes.
3. **It may change the prompt, the old lines too, and the tools.** What stays the owner's: the criteria, the model,
   the number of steps, the cases, the budget. The engine's own fence (`src/sate/tree.py`) holds it to that.
4. **BIRD's notes on the columns lie where the agent works**, `<database>_description/<table>.csv`. BIRD gives them to
   everyone; they were left out when the agent was moved in. Nothing in the agent as it stands reads them. The
   improver has them all in front of it, in full, for all eleven databases, and is told where they lie. It is not
   told what they are good for.
5. **The trial is many questions, several times** (`many.py`): all 150 practice questions, twice, against the same
   two times of the package before. No better after the first time: dropped. Taken only if the lower end of the middle
   95 in 100 of the gain, drawn over questions, is above zero, and no kept case is lost. This is a sieve, not a proof:
   dropping after one time also loses some changes that would have been good.
6. **The next round starts from what was taken**, and is told what the last change won and spoilt, cause by cause.

No name of a database, a table or a column of the practice questions, and no value their queries look for, may
stand in the change; a check of the improver's package holds it to that. The words any text may use are not on
that list, so a person reads the change for them.

No line of `src/` is changed. The trial of point 5 is something the engine lacks; it is tried here before anyone
asks for it there.

## What the author knows and does not say

The author has read the 50 practice answers that were wrong after round one, with the right queries open, and tried
a cause for 37 of them. That is written down outside this repository, was made before the improver's prompt was
written, and is not given to it. The prompt of the improver names no database, table, column, empty value, limit or
note (`tests/test_case6_many.py` holds it to a list of such words). What the improver finds by itself is
compared with that list afterwards, whatever comes out.

## When it stops

At most three rounds, refused ones included. All of this may spend 20 USD, and 7 of them are kept for the exam: no run
before it is started that could pass 13. A round starts only while 5 of those 13 are left, and one that is cut off by
that line is not taken. If no change is taken, no exam is opened, and that is the result.

Then the owner reads the whole difference between the package after round one and the last one taken, and says yes
or no. Only after a yes is its digest written here and committed, and only then does `sql.py last` write the
questions that have stayed closed until now.

## The exam, said before it

The 99 questions kept closed in round one (20 in 100 of each database, by the order of a hash). Three packages: the agent
as it was moved in, the one after round one, and the last one taken. Each is asked every question **twice**, from an empty
state, and every answer counts.

It passes if **both** hold between the agent as it was moved in and the last one: at least **10 points** more of the answers
are right, and the lower end of the middle 95 in 100 of the gain, drawn over questions, is above zero. The interval
over the eleven databases is given beside it.

What this round added to round one is the difference between the second package and the third. It is given with its
interval, whatever it is, and is not part of the line.

Beside the result, and not part of the line: BIRD's own table for the same 500 questions, asked once each with a fixed
prompt that holds the schema and a note on each column, gives this small model 59.6 and the best of the large ones 90.0.

## Known to be weak

- 99 questions are few, and asking each twice does not make them more. If the true gain is 10 points, the exam is passed
  about every other time; only a gain of 15 or so is likely to pass. Not passing would not show that nothing was gained.
- The last package has two things the one that was moved in had not: what the improver wrote, and notes on the
  columns that nobody had given it. If the change reads the notes, the exam does not say how much of the gain is
  theirs. The result is that of the two together.
- Practice and exam questions are on the same eleven databases. This says that a system gets better at the work it
  has, not that it would be better on a database it has never met.
- The gain on practice is counted on the questions the improver was shown. It decides what is taken, and says
  nothing of how good the change is. The exam does.
- The change is found by a large model. The small one works with it.
- The list of names that may not stand in the change holds them letter for letter. A person reads the difference for the
  same thing said in other words.
- The first of the two practice runs of the package after round one was made before the notes on the columns were
  laid beside the databases. No tool that package has reads them.

## What was changed in these rules before any run

Two models of other makers read the rules and the code, and both said: change it first. Taken from them: the
package after round one sits the exam too; the improver was said to see only that the notes are there, and has them in
full; a change dropped after one time was counted as if it had been asked twice; six runs at once could pass the cap
together, and a round could spend what was kept for the exam; the judge no longer reads a script the improver may
change; a new tool has a script of its own, and a change that changes nothing is refused, both said to the improver
while it can still mend it; and what the exam can and cannot show with 99 questions. The exam asks twice and
not three times, since three packages sit it for the same money.

After the exam a reader found the first line of "What was wrong with round one" too short: it said the tuner was told "only
that its rows differ from the right ones". It now says all that the tuner was told ([said.json](results/sql/round1/said.json)).
No rule was touched.

## The three packages of the exam, written before the closed questions were opened

One round was made. Its change was taken ([the change](results/sql/round2/proposal.diff),
[what it won and lost](results/sql/round2/round.json)): of 300 practice answers 200 were right before it and 254 with it,
18.0 points more, middle 95 in 100 from 10.0 to 26.3, no kept case lost. No second round was made. 5.56 USD were left before
the line of 13. That is over the 5 a round needs to start, but this one had cost 6.25 (written here as 6.4 before the exam;
the ledger says 6.25), and one that is cut off by the line is not taken. The owner was given the whole difference and said yes to
it, and to the exam.

| package | digest |
|---|---|
| as it was moved in (`projects/sql-agent`) | `e8902644273a3ef4` |
| after round one | `30e757735fa07f38` |
| the last one taken | `e12460130a1ff347` |

Known of the last one before the exam, and left in it:

- Eight practice questions that were right both times are now wrong both times. Most are too careful: a real zero
  or a real dash is left out as if it meant "not known".
- Two of its rules give examples in words of the practice questions ("printings", "which district, which school"). They
  are not names of a table, a column or a value, so the check let them pass.

## What came out

Each package was asked the 99 closed questions twice, 198 answers. The count is in [exam.json](results/sql/round2/exam.json);
every answer, with the query handed in and what was wrong with it, is in [answers.json](results/sql/round2/answers.json).

| | right answers | in 100 | first time, second time | calls to an answer | USD for 100 answers |
|---|---|---|---|---|---|
| as it was moved in | 121 | 61.1 | 62, 59 | 4.6 | 0.68 |
| after round one | 132 | 66.7 | 62, 70 | 4.7 | 0.82 |
| the last one | **161** | **81.3** | 79, 82 | 5.7 | 1.26 |

| the last one against | gain in points | middle 95 in 100 over questions | over the eleven databases | questions better, worse |
|---|---|---|---|---|
| as it was moved in (the line) | **20.2** | 9.1 to 31.3 | 10.3 to 28.7 | 37, 11 |
| after round one | 14.6 | 5.1 to 24.2 | 1.7 to 27.7 | 32, 12 |

Both parts of the line hold: it asked for 10 points and a lower end above zero. The model that answers is the same
small one in all three.

What was wrong, of 198 answers each:

| | as it was moved in | after round one | the last one |
|---|---|---|---|
| another number of rows | 38 | 14 | 8 |
| another number of columns | 11 | 0 | 0 |
| the right shape and other values | 27 | 48 | 29 |
| no answer | 1 | 4 | 0 |

Round one had brought answers of the right shape with other values up from 27 to 48. This round brought them back to 29. Of the 20
answers to the ten questions with a long result, 11 were right as it was moved in, 8 after round one, 17 now.

Against the agent as it was moved in, seven databases are better, three the same and one worse. The largest gain is on one
database, 10 of 20 right before and 20 of 20 now; that is a quarter of all that was gained.

### What it did

The improver was shown the 62 practice questions that were not right both times: the 50 that were wrong after round one, and 12
more that went wrong when all were asked a second time. It named six causes
([round.json](results/sql/round2/round.json); question by question in [practice.json](results/sql/round2/practice.json)):

| Its cause | questions | right answers before | after |
|---|---|---|---|
| stored values never looked at | 27 | 6 of 54 | 49 of 54 |
| the ten-row limit of the borrowed prompt | 8 | 3 of 16 | 14 of 16 |
| counts rows, not the thing asked | 14 | 5 of 28 | 17 of 28 |
| several items in one cell | 4 | 3 of 8 | 7 of 8 |
| answer not in the shape asked | 7 | 6 of 14 | 10 of 14 |
| nothing handed in | 2 | 1 of 4 | 3 of 4 |
| (right both times before) | 88 | 176 of 176 | 154 of 176 |

Against them it wrote a new tool that passes over a table and says what each column means, what is empty, which
numbers and times are kept as text and which values there are. It took three lines out of the old prompt, among them the
ten-row limit; rewrote what round one had added; put nine rules in; and gave the query tool three warnings. These counts are on the
questions it was shown, so they say where the change works and not how well.

**Beside the author's list.** The author had tried a cause for 37 of the 50 questions that were wrong after round one, in
three groups: the agent does not know its data (24), the ten-row limit (4), the question is misread (9). The improver was not told
of the list. Three of its six causes match them, and it put 34 of the 37 questions under the same cause (23, 4 and 7). That
"the question is misread" is what it calls "counts rows, not the thing asked" was the author's reading, made afterwards; for the
other 13 questions the author had no cause to compare. The list is kept [here](results/sql/round2/authors-list.json) now that the
round is over.

### What it spoilt

Eight of the 99 questions were right both times as it was moved in and are wrong both times now. The author looked for a reason in each, by hand
and with the right query open, and tried it: with that one thing mended in the query, all 16 answers are right
([the edits](results/sql/round2/mended.json); running them takes BIRD's databases).

- **Five leave out rows that count.**
  - Four are the agent taking the new rules too far. An average leaves out the people with 0 votes (q145). Another leaves out cards that cost 0
    (q110). A share leaves out the patients whose field is empty (q390). A count of numbers leaves out the four that are 3.5 (q111).
  - The fifth is a mistake of the new tool (q475). It holds "na" for "not available" and tells the agent to leave it out. In
    the database of molecules `na` is sodium, and BIRD's note, which the tool prints on the same line, says so. The author had
    read the tool before the exam and did not see it.
- One counts different names where the reference counts rows (q080); one gives a kind of bond that does not occur with a 0,
  where the reference leaves it out (q483); one leaves out too few of the stand-ins for "not known" (q173).

So most of these overdo what the change was made for. That could be seen on practice, where eight questions went from right to
wrong, most of them by the same excess, and was written down before the exam. Nothing was mended after it: the change
stands as it was examined.

### What it cost

12.90 USD of the 20: 1.19 for the second practice run of the package after round one, 6.25 for the improver's round (2.47 for its own run), 5.46
for the exam ([ledger](results/sql/round2/ledger.jsonl)). An answer of the last package costs 1.9 times one of the
agent as it was moved in.

### What this does not show

- **How much of the gain is the improver's and how much is BIRD's notes.** The last package reads notes on the columns
  that the agent had not been given when it was moved in. The improver wrote the tool that reads them. The same package without the
  notes was not run.
- **That the engine does this by itself.** The engine's own way, one mistake told and tried once, is round one, and with it
  this agent did not pass. Here the improver is a package of its own, and gathering the wrong answers, trying the change on 150 questions
  and deciding by the count stand in `many.py`, beside the engine. No line of `src/` could do that then; the trial and
  the count are the engine's own since [case 7](../case7/README.md), the gathering is not.
- **That it works without right answers.** The improver had the right query for every practice question it was shown. Where
  nobody has those, this says nothing.
- **That nothing simpler would do as well.** Round one was not allowed to take the ten-row limit out of the old prompt, and what
  taking it out brings alone was not run. Nor was a larger model at the same price, the small one asked several times with a
  vote, or a person writing the lines after reading the mistakes.
- **That it comes free.** An answer costs 1.9 times what it did, with 5.7 calls where there were 4.6.
- **It is the second try.** Round one did not pass, on other questions. The questions of this exam had not been opened, and
  the line was set before; still, one of two tries passed.
- 99 questions leave the size of the gain open: anything from 9 to 31 points fits.
- The databases are the ones it practised on. The forms of times, lists and stand-ins for "not known" that the new tool looks
  for were found there, and four of the eight spoilt questions above come from the stand-ins (q110, q145, q390, q475). On a
  database it has never met it was not tried.
- One round, one small model that answers and one large one that improves. What a second round brings, or other models,
  is not known.
- **81.3 is not a place in BIRD's table.** The table gives this small model 59.6, for one query written from a fixed prompt with
  the notes in it. The agent here looks at the database, runs queries and mends them before it hands one in, and
  was at 61.1 before any change and without the notes. And these 99 are a part of the table's 500 questions.
- That the closed questions were not looked at before is the author's word. The commit with the three digests was pushed
  before `sql.py last` wrote them out. That the packages of those digests are the ones that answered is the author's
  word too: the runs do not note the digest of the package they ran.

To make the last package from what is here: `projects/sql-agent`, then `results/sql/adopted.diff`, then
`results/sql/round2/proposal.diff`; `exam.digest` of it is `e12460130a1ff347` (a test does this).
