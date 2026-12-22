# The SQL agent, round two: rules written before any run

The SQL agent is the one of the three systems that did not pass ([README](README.md)): 159 of 251 right as it was
moved in, 171 with the change its tuner found. This round asks whether the system finds a better change when it is
shown more, may change more, and has its change tried more.

## What was wrong with round one

- The tuner was told of one wrong answer out of 66, and only that its rows differ from the right ones.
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

## The three packages of the exam, written before the closed questions were opened

One round was made. Its change was taken ([the change](results/sql/round2/proposal.diff),
[what it won and lost](results/sql/round2/round.json)): of 300 practice answers 200 were right before it and 254 with it,
18.0 points more, middle 95 in 100 from 10.0 to 26.3, no kept case lost. No second round was made. A round had cost 6.4 USD,
more than the 5.56 left before the line of 13. The owner was given the whole difference and said yes to it, and to the exam.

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
