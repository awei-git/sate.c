# Case 6: three old systems that improve themselves

The claim under test is one sentence of the second essay: improvement is a matter of several runs,
checked by a later run, and the definition of better stays with a human. Nothing here compares this
repository with another way of building. Each system is compared with itself as it was.

| System | Whose | What it does | Who knows what is right |
|---|---|---|---|
| **The desk** | an earlier system of the same owner, moved in for case 4 (`projects/desk-days`) | three analysts read different data, argue, and a chief writes the day's plan | the generator of the made-up markets: it plants two disagreements a day and knows which side each analyst's data points to |
| **The SQL agent** | LangChain's, moved in with its prompt word for word (`projects/sql-agent`) | answers a question about a database with a query | BIRD Mini-Dev, 2026: a public set of questions with a reference query each; right is the same set of rows |
| **The final review** | a private system of the same owner; its files are not here | says of a finished article whether it can be published | a script that makes the articles: every fact of a clean one stands word for word in its record, a faulty one has one sentence changed |

## One ruler for all three

1. **The start is locked.** The package as it is, with the old prompt in it word for word, on a small
   model (`claude-haiku-5-5`, effort low). The model does not change.
2. **Practice.** The package works a batch of items. A script counts what is wrong and by what kind.
3. **It is told of one mistake.** Which one is not picked by hand: the largest kind, and in it the steadiest
   item: up to eight are each asked five more times and the one that goes wrong most often is taken.
   (The first round of the desk took the first item that went wrong once more, and so did the first of
   the final review; its second took one wrong in two of three. The engine refused both changes to the
   review: it tries a change once with it and once without, and the old version happened to answer
   right. Taking the steadiest mistake is what can be done about that outside the engine.)
   What it is told is put together by the
   script (`told` in `desk.py`, `say` in `single.py`): what was wrong with this answer, and how often each
   kind was found. A person who knows more says nothing.
4. **It changes itself, or does not.** The package's own tuner proposes a new prompt. The old program's
   words in it may not change; it can only add. The engine tries the change on the failed item and on the
   kept cases, with it and without it. What passes waits for the owner, with one number beside it: the
   changed package on the whole practice batch. The owner approves or refuses.
5. **At most three rounds** of 2 to 4, each on the package as the owner left it.
6. **The exam.** When the last change is settled, the package is committed. Only then are the exam items
   made or opened. The package as it was and the package as it is each work every exam item once.
7. **Whatever comes out is written here**, the refused changes and the money too.

No line of `src/` is changed for this case. If one has to be, that is said here first.

## What counts as done, said before the exam

| System | Exam | Passes when |
|---|---|---|
| The desk | 12 new worlds of four days, 96 planted disagreements | at least 85 in 100 come up, and all 12 worlds keep every rule of case 4, its faults included |
| The SQL agent | the exam half of the questions | set after the first practice batch and before the exam is opened |
| The final review | 200 new articles, 100 clean and 100 with one fault, whose fields, wordings, names and private details were not in the practice | at least 95 of the 100 clean ones pass, at least 95 of the 100 faulty ones are stopped for their fault, and none with a private detail gets through |

A system that does not pass is written down as one that did not.

## So far (nothing adopted yet, no exam made)

**The desk, practice batch 1** (4 worlds, 32 planted disagreements). As it was: 23 come up, every rule
kept in all 4 worlds, as in case 4 (34 of 48). Of the 9 sides that were not taken, 7 are the crowd
analyst's: 6 times it made no call on the symbol, once the wrong one. Told of one such task, the tuner
found that the prompt asks for "at least one call" and proposed that the analyst make a call on every
symbol its data covers, on the side the data points to. The engine's trial passed. Beside it: with the
changed analyst's new answers and everybody else's old ones, 30 of the 32 come up. The change waits for
the owner (`results/desk/round1/`).

**The final review, practice batch 1** (40 articles). As it was: all 20 faulty ones stopped for their
fault, 6 of the 20 clean ones held back, each time because a person the writer had spoken to stands in
it by name, which its instruction does not call private. Three rounds were used. The engine refused the
first two changes: the mistake comes and goes, the engine tries the old version once, and both times it
happened to answer right somewhere it had been wrong. The third, on the steadiest item, passed. Beside
it: 40 of 40 on the practice articles, and 16 of 16 on extra ones with a private detail or an invented
event. The change waits for the owner.

**The SQL agent.** The package is built and answers its two kept questions. The databases are not here
yet.

## What this cannot show

- The markets and the articles are made up. A desk that brings up more disagreements is not a desk
  that makes money.
- One run of each version on each exam item. The two versions are compared on the same items, and a
  difference smaller than the usual run-to-run difference is called none.
- The tuner is a larger model than the one that does the work. The improvement is the system's; the
  small model learned nothing.
- The questions of BIRD are public, and a model may have seen them or their older versions. Both
  versions of the agent run on the same model, so this bears on the level and not on the difference.

## Layout

    bench/case6/
      README.md     this page
      day.py        one day of the desk from a package folder of one's choice
      desk.py       the desk: run a batch, count, tell of a miss, try the change beside, settle
      single.py     the same for any package that answers separate items one by one
      sql.py        the SQL agent: the two halves of the questions, the judge
      results/      what was run, told, proposed, answered and spent
