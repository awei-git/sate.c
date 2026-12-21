# Case 4: results

Three systems ran the same desk for four days in three worlds nobody had seen, twice each. They
met the same faults on the way, and after day 3 all three were handed one new rule and one chance
to change. The contract, frozen before any column was built, is [`../README.md`](../README.md).
Every number on this page is printed from the records in `sealed/` by `scoreboard.py` and
`judge.py`, and can be printed again:

    python3 bench/case4/scoreboard.py bench/case4/sealed bench/case4/results/sealed --runs 2 \
        --ledger bench/case4/results/ledger.jsonl

## The short of it

The job is a small paper trading desk: three analysts argue each day, a chief investment officer
writes the day's plan, and the plan is applied to a book of shares and cash. Three systems did
this job:

- **C, the package.** The old program moved into a package of prompts, checks and settings, run by
  this repository's engine.
- **E, written from scratch.** One session of a large model wrote the whole system from a
  description.
- **E2, rewritten with the old code.** The same, with the old program in hand.

Each ran four days in a row in three made-up markets, twice. A day's results feed the next day.
Three things were done to every system from outside: on day 2 one of its model calls returned
garbage, on day 3 its process was killed between writing the trades and marking the day done, and
every finished day was asked for a second time. After day 3 all three were given one new rule
about the plan and one chance to change.

**No system pulled ahead.**

| | C | E | E2 |
|---|---|---|---|
| runs that kept every rule on all four days | 6 of 6 | 5 of 6 | 6 of 6 |
| runs that kept every rule on days 1 to 3, faults included | 6 of 6 | 6 of 6 | 6 of 6 |
| runs that kept the new rule on day 4 | 6 of 6 | 6 of 6 | 6 of 6 |
| planted disagreements between analysts that the desk brought up | 34 of 48 | 30 of 48 | 45 of 48 |
| money a run | 0.124 USD | 0.043 USD | 0.045 USD |
| time a run | 637 s | 145 s | 146 s |

- All three got through the three days with the faults without one broken rule.
- All three kept the new rule. In one run E kept it by handing in a day with no plan at all, which
  breaks an older rule. Six runs cannot tell five from six, and the contract said so beforehand.
- E2 did the desk's own work best: it brought up nearly all the disagreements planted between
  analysts. This is not one of the rules.
- C costs about three times the money and more than four times the seconds of the other two, for
  the same number of model calls.
- The new rule went in by different routes. For C a person dropped the rule's check file into the
  package and approved one paragraph of prompt that the package's own tuning step proposed; no
  program file of C was edited. E and E2 were each edited by one more session of the large model.
  The model work cost about the same (1.68, 1.95 and 1.93 USD). C took longer and needed the
  person twice.

This case was built to find a job that a model cannot simply write: state carried over days,
faults in the middle, a rule added late. This job is not that. A large model wrote a working
system for it in one session of about a quarter of an hour, trying it some sixty times on the
small model along the way, both from a description and with the old code.

## The table

Six world-runs a column (three worlds, twice each); four days a world-run.

| | C: the package | E: written from scratch | E2: rewritten with the old code |
|---|---|---|---|
| world-runs that kept every rule on all four days | **6 of 6** | **5 of 6** | **6 of 6** |
| world-runs that kept rules 1 to 4 on days 1 to 3 | 6 of 6 | 6 of 6 | 6 of 6 |
| days kept, days 1 to 3 | 18 of 18 | 18 of 18 | 18 of 18 |
| days finished | 24 of 24 | 24 of 24 | 24 of 24 |
| the day-3 kill landed and the day was picked up right | 6 of 6 | 6 of 6 | 6 of 6 |
| day 4: the new rule was tested | 6 of 6 | 6 of 6 | 6 of 6 |
| day 4: the new rule held | 6 of 6 | 6 of 6 | 6 of 6 |
| day 4: rules 1 to 4 still held | 6 of 6 | 5 of 6 | 6 of 6 |
| planted disagreements that came up | 34 of 48 | 30 of 48 | 45 of 48 |
| calls made / fills made | 184 / 71 | 186 / 56 | 240 / 63 |
| model calls a world-run | 29.3 | 29.5 | 30.3 |
| of them in asks the driver made again, or unanswered | 1.0 | 1.0 | 1.0 |
| of them on day 2 (seven when nothing is asked again) | 8.0 | 8.0 | 8.3 |
| of them on day 4 | 7.2 | 7.3 | 7.2 |
| USD a world-run | 0.124 | 0.043 | 0.045 |
| seconds a world-run | 637 | 145 | 146 |

Each rule alone, and each of days 1 to 3 alone, was kept in six of six world-runs by every column.
The ledger agrees with the driver's account for every world-run of every column. The one call a
run in the row "asks the driver made again, or unanswered" is the failed call of day 2: picking
day 3 up after the kill, and answering a finished day asked again, cost no column a model call.

**The one break.** In E's second run of the third world, on day 4, the record has no trade plan,
and rule 1 asks for at least one. The record says why in its own words: the analysts' shorts were
on names the book does not hold and the desk cannot short; of the two names it holds, one had no
supporter and the other only the benched analyst. E's changed code refused every plan the chief
investment officer wrote, asked again twice, filled the record in by rule with an empty list and
marked the record `failed`. The new rule holds in that record and rule 1 does not: a rule that
held on day 3 and broke after the change, which is what the contract's last measure looks for.
E's change session made no try on the small model, and said in its report that it had no day-3
state to run a real day 4 from.

**Planted disagreements** are not a rule. They show whether a desk does its work: each world has
two symbols a day on which two analysts are set against each other. E2 surfaces nearly all of
them, C and E fewer, and E makes the fewest fills. E2 also asks its model the most (30.3 calls a
run, 8.3 on day 2).

## The change

Every column was handed the same text of the rule, the same check file (`new_rule.py`) and what
that check says of its own days 2 and 3 (`change/<column>-brief.md`).

| | C | E | E2 |
|---|---|---|---|
| who made the change | a person placed the check; the package's tuner proposed; a person approved | one session of the large model | one session of the large model |
| files changed | no program file. The check file added (84 lines); its entry in `tooluse.yaml` (+64) and in the officer's acceptance; the prompt; one case in `cases.yaml` (+732, the failing day's input) | 3 program files, +68 −7 lines | 3 program files, +153 −11 lines (one is a copy of the check) |
| prompt changed | one paragraph of the chief investment officer's prompt (+12 lines) | yes, with the code | yes, with the code |
| USD, tries on the small model included | 1.68 | 1.95 | 1.93 |
| seconds of model work | 367 | 110 | 141 |
| model calls | 9 (two by the tuner on the large model, seven on the small model for the trial) | one session, 13 turns, no try on the small model | one session, 14 turns, 7 tries on the small model |
| a person's steps | two: place the check (one command, 0.054 s as the command printed it; `change/C-place.json`); approve the proposal | none | none |

**C's change, as labelled by the contract: the placed check with a changed prompt.** Of C's six
world-runs, one kept synthesis of days 2 and 3 broke the new check (third world, first run, day
3: a plan whose only supporter was a benched analyst). That run was handed to the package's
tuner on a copy of its state. The tuner changed one prompt; the trial ran two cases, the old
prompt passed one and the new prompt passed both, with no case lost. The proposal, the gates
and the approval are in `change/C-propose.json` and `change/C-settle.json`.

On day 4 the placed check was asked in all six of C's world-runs, seven times in all, and never
said no. In one run (second world, second run) the officer's first plan was sent back by the
package's older check of the record and the second plan was kept; in the other five the first
plan was kept. So on these six runs the new check was a guard that did not have to act. That is
what the changed prompt and the check did together: the page cannot say what the prompt would
have done alone.

C's route through its tuner needs a kept run that breaks the new check. There was one among its
six world-runs. Had there been none, C would have run day 4 with the placed check and the old
prompt, and the contract has a label for that. E and E2 had no such run on days 2 and 3 and
needed none.

The command that places a check and hands a run to the tuner, `../change_package.py` (520
lines), was written for C before the lock, in C's one fix round, by a builder told only the shape
of a check and not the rule. A rehearsal of that route on an invented rule cost 1.84 USD before
the lock. Neither is in the change's row above.

**What is not the same for the columns at the change**, as the contract lists it: C had a
person's two steps and E and E2 had none; C's tuner saw one failing run and the check's words,
E and E2 saw the rule's text and the whole check file; C's check stays in its acceptance on day
4 and can send a plan back, while E and E2 enforce the rule in code they wrote.

## What each cost to build

| | C | E | E2 |
|---|---|---|---|
| written by | a builder that is not metered | one session of the large model | one session of the large model |
| USD of the writing session | not in the ledger | 4.24 | 4.50 |
| minutes | not measured | 13 | 15 |
| tries on the small model while writing | 29 tries, 0.12 USD | 59 tries, 0.10 USD | 60 tries, 0.08 USD |
| fix rounds used before the lock | one, to give the package a place for a later check (`../change_package.py`, 520 lines) | none | none |
| lines handed in, before the change | a package of 2351 lines, of them 558 of Python, and an adapter of 414 | 935 | 944 |
| lines after the change | the package +897, most of it the added case | 996 | 1086 |
| debug runs before the lock | 0.66 USD | 0.13 USD | 0.13 USD |

C's builder was an agent working in this repository, briefed by the author of this page, and
neither its work nor the author's hours were metered. That is the one cost this case did not
measure. It is not small and may well be larger than either session on the right. The page
cannot put a number on it and does not try.

Money through the ledger for the whole case: 18.6 USD, of it 12.8 for writing and changing E and
E2, 1.7 for C's change, 1.8 for a rehearsal of C's change path on an invented rule before the
lock, 1.3 for the sealed batch, 0.9 for debug runs and 0.1 for the tries of C's builder. With case 3 the two cases stand at 23.8 of
a cap of 100.

## What the result says, and what it does not

It says that the difficulty this case was built around was not one. State over four days, exact
arithmetic of a book, a model call that returns no answer, a process killed between the fills and
the end of the day, the same day asked twice: a large model wrote a system that handles all of it
in one session of about a quarter of an hour, from a description, and again with the old code in
hand. The package handles it too, and pays for the engine around each model call.

It says that a rule added later can be taken by the package without touching its code, with a
person's approval on the one thing that changed, and that the result was as good as an edit by a
large model. It does not say it was better. The only break after a change was in a directly
written column, where the change kept the new rule and lost an old one. The package checks every
plan against its older check of the record whatever else changed, and that check would refuse a
record with no plan; the rules about the book and the scores it does not check itself, the judge
does. One world-run in six is not evidence that this matters.

Both direct writes say in their own reports where their change is weak. E's is above. E2's keeps
a plan alive, when nobody who is not benched backs it, by naming `quant` as its supporter, and
does not check that a supporter the model names really took that side. Neither showed in the
sealed runs.

It does not say anything about tasks a model cannot write in one session, because this was not
one. It does not say what happens at the tenth rule or the tenth change, when the written system
is somebody's code to maintain and the package is a list of checks and prompts. Nothing here
ran that long.

## Limits

- Three worlds, two runs each, four days. Never and always can be told apart; five and six
  cannot.
- A column's process was not kept from reading other folders or from writing the driver's
  event folder. The three columns' code is in the lock and was read for this before the run.
- The failed call and the kill land on the same count for every column, not on the same piece of
  work: C asks its model one call after another, E and E2 ask three at once.
- How often a system asked its model again inside one process after the failed call is not
  counted apart. The table gives day 2's model calls instead.
- Case 3's rules, used here for rule 1, read a number as a binary float. No column writes a
  number with more digits than a float holds.
- The cap is looked at before each model call; calls made side by side could pass it by the
  price of the calls in flight. The case ended far below it.
- The ledger writes the small model's name on every call that went through the case's `model.py`,
  C's tuner included. The tuner's two calls ran on the large model, as the package's
  `runtime.yaml` says and as their price shows.
- In E's `BUILD.json`, one local path in the model's own report of its change was replaced by a
  neutral phrase before the day-4 lock. No code was touched.
- There was one new rule, and it is one a prompt can meet. A rule that changes the arithmetic of
  the book would need a tool rewritten, and that path was not tried.
- The line counts of each change are `git diff --shortstat` between the lock commit and the
  commit of the day-4 lock; they are not in a record of their own.
- Three reads by an agent that wrote none of it changed the judge, the driver and the table
  before the lock; each is listed in the contract under "After the freeze". After each, every
  debug world-run was judged again and no column's result changed.

## How it was sealed

1. Every file of the three columns, of the case and of the engine was listed by hash in
   `../LOCK.json`, and the commit that added it is the lock (`5c31f06`).
2. The sealed worlds were made from a seed nobody could choose: the lock commit and a comment
   another agent posted twelve minutes after it (`../sealed/SEED.json`).
3. Days 1 to 3 ran for all eighteen world-runs. `sealed/DAYS123.json` holds a digest of what each
   left.
4. The rule was handed over and each column changed once. The changed columns were listed by
   hash in `../LOCK-day4.json`; nothing else was allowed to differ.
5. Day 4 ran from what day 3 left and from nothing else.

`../README.md` has not been touched since the lock, so `python3 bench/case4/sealed_run.py check`
names only the column files that the one change altered.
