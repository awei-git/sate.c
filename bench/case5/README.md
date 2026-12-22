# Case 5: a patrol for a real queue

A patrol built as one project package, `projects/queue-patrol`, on the engine as it is: no line
of `src/` changes. What it patrols is real: the dispatch queue of this repository, where tickets
are sent to workers that answer on the ticket. Everything it reads is public.

This case does not compare the package with a program a model writes in one go. The essays do
not claim a win on a single task, and a comparison of that kind says nothing about what they do
claim. Each number below names the claim it tests.

## What the patrol does

For one ticket, as its public record stood at one moment:

- **What a script can tell, with no model** (`projects/queue-patrol/tools/status.py`): a worker
  said its run failed and nobody did anything for a while; a ticket sat blocked; a ticket was
  marked completed and never closed; a ticket was put back in the queue after it was completed;
  a ticket was closed under another label.
- **What needs a reader** (the agent `patrol`, a small model): what the worker's replies leave
  for someone else (a thing that must change, a question back, a part not done), and whether
  the record shows anyone taking each thing. Every thing it names carries the worker's own
  words and the id of the reply they stand in.

The patrol has no tool that writes. Its oracle (`oracles/reads_back.py`) checks that every quote
stands in the reply named and every entry said to take a thing is on the record and later; it
does not read for meaning. What counts as left and as taken is the owner's (the protected
memory source `rules`). Whether an answer is right is judged outside the package.

## Layout

    bench/case5/
      README.md          this page
      snapshot.py        the public record of a queue, as one folder per ticket at a given moment
      RECORD.lock.json   the moment the record is read at, and the digest of every ticket's folder at that moment
      history.py         what the status script tells about the queue's past, and an hourly patrol replayed over it
      sample.py          draws the fixed sample of the gate
      gate/tickets/      the 30 tickets of the gate, as text, for readers who label them without seeing any answer
      gate/labels/       what each reader said under the first two rules, one file per reader
      gate/labels-ruled/ the same readers again after the owner's rulings, and the small model's answers in the same form
      gate/patrol/       the small model's 30 runs as the package handed them in, with what each cost
      gate.py            where the readers agree and where they do not
      patrol.py          runs the package ticket by ticket and keeps a ledger
      scan.py            counts what one patrol of the whole queue said
      scan/              that patrol: the answers, the things reported, the records and the check of them
      split.py           the two halves for the improvement step
      held.py            what a set of answers does with things a reader has judged
      differ.py          where two versions differ, as a sheet to judge blind
      steady.py          how far two runs of one version say the same
      duty.py            the reader on duty: which tickets are due, the day's report, the owner's ticks
      improve/           the split, the record of each change tried, and the runs that measure how steady the reader is
      days/              what the reader said on each day it was run, and the patrol's own tickets, which it is never shown

## The two numbers that carry weight, and the claim each one tests

| Number | Claim it tests | State |
|---|---|---|
| Things left on completed tickets that the record shows nobody took: how many the patrol reports, the share a person confirms, and how many it misses on a blind sample of the tickets it passed | Part 3: a claim is not an artifact; handoffs and status words | run once, checked by one reader: see "One patrol of the whole queue" |
| Wrong answers on a held-out set, for the package after each adopted change and for a frozen copy; proposals made, refused and adopted; cases lost to a change | Part 2, step 4: improvement is a matter of several runs, checked by a later run | two changes tried and none adopted: see "The third step". The held-out comparison was given up, for the reason given there |

Three further facts are stated and are not offered as findings: no line of `src/` changes (the
repository already holds a dozen packages, so one more is the price of entry); the patrol has no
tool that writes (a line of configuration); and what the labels and the clock alone show about
the queue's past (a script).

## The steps

The plan was read by two agents that wrote none of it before any model was called, and changed
on what they found: the first plan had ten rounds on one stream of tickets, labels from one
strong model checked only where it disagreed with the patrol, and several fixes to a round.

1. **The gate, before any run.** Thirty tickets, drawn by `sample.py`, are labelled blind by
   three readers from three model families, each on its own. Where the readers disagree the
   rules do not settle the ticket, and the owner rules. The gate is passed when the rules as
   ruled give the readers one answer on nearly every ticket, there are enough tickets of each
   verdict, and the small model's mistakes on these tickets are mostly misreadings: not facts
   missing from the record, and not rules left unclear.
2. **One patrol of the whole queue, with one fixed version of the package.** Every reported
   thing is checked by a person; a blind sample of the tickets it passed is read for misses.
   What holds is posted on the repository as one real patrol ticket.
3. **Improvement, only if the gate is passed.** Three or four batches of tickets and one
   held-out set that no fix ever sees. In each batch, one or two answers the owner says were
   wrong go through `--wrong`, `--fix` and the owner's decision, one at a time. Every adopted
   version and a frozen copy are scored on the same held-out set.

## What is measured so far (no model was called)

The record: every ticket of this repository's queue from 2026-12-12 up to the lock,
2026-12-21T00:00:00Z: 133 tickets, 118 of them with a reply from the worker.

**The package.** `projects/queue-patrol` is eight YAML files and two scripts.
`git diff --stat main -- src` is empty. `tests/test_queue_patrol.py` runs the package on replies
written by hand, and shows the oracle turning down a quote the worker did not write, an entry
that is not on the record, and an entry that is not later than the reply.

**Failed runs.** Sixteen times a worker said on the ticket that its run had failed. Fourteen of
those were sent again or taken away within 30 minutes. Two, both on one ticket, waited 194 and
383 minutes. An hourly patrol that reports a failed run once it has waited 30 minutes, replayed
over the whole record, reports exactly those two: 68 and 33 minutes after the failure. It
reports none of the other fourteen.

**Status words.** 63 tickets are marked completed and still open, half of them for more than 34
hours. Whether what their replies asked for was taken is not something the labels show; that is
the reader's part, and it has not been run yet.

Reproduce (needs `gh` signed in; reads only). A comment edited or deleted after the lock changes
the digest of its ticket, and `check` says which:

    python bench/case5/snapshot.py fetch RAW
    python bench/case5/snapshot.py check RAW bench/case5/RECORD.lock.json
    python bench/case5/history.py RAW bench/case5/RECORD.lock.json --replay

## The gate, first reading: the rules as written do not settle the tickets

Three readers labelled the thirty tickets blind, each alone, from the record and the two rules
in the package: a Claude reader, Codex and Gemini. Gemini's run on the second half of the sample
failed and was sent again; its fifteen labels so far are the first half.

| | same verdict |
|---|---|
| Claude and Codex, 30 tickets | 23 |
| Claude and Gemini, 15 tickets | 9 |
| Codex and Gemini, 15 tickets | 10 |
| all three, 15 tickets | 7 |

Where two readers gave the same verdict they still often counted differently: on one ticket
both said open, one with 1 of 12 things untaken and the other with 7 of 11.

The readers said where the rules ran out, and they named the same places:

- a thing the reply itself parks for later, or that the answer to it puts off into a later plan;
- a closing line that says everything was adopted or filed, and names no item;
- a tracking ticket opened, or the work sent out again, with no result yet;
- a check the worker says it did not run, when the ticket did not ask for it;
- suggestions made in answer to "what next", or on a plan that was still a draft;
- a first reply that was blocked, followed by a full reply on the same ticket.

None of these is a misreading. They are questions about what the owner of the queue counts as
left and as taken, and the package keeps that standard in a protected source for this reason:
it is the owner's to write. No model has patrolled a ticket yet. The next move is the owner's
rulings on the six, then the same readers once more.

Reproduce:

    python bench/case5/gate.py bench/case5/gate/labels

## The gate, second reading: after the owner's rulings

The owner ruled on the six places; the rulings are in the package's protected rules. A Claude
reader and Codex labelled the thirty tickets again, blind and fresh; Gemini's reading came
later the same day, when its quota was back, and is in the second table. Then the package ran
once on each ticket with the small model.

| | before the rulings | after |
|---|---|---|
| the two readers give the same verdict, of 30 | 23 | 22 |
| the two readers agree on whether anything still waits for someone, of 30 | 23 | 25 |
| tickets both call open where they also count the same number of untaken things | 5 of 18 | 7 of 11 |

The rulings moved the answers a long way: one reader changed its verdict on 14 tickets and the
other on 7, and "open" fell from 23 and 20 tickets to 12 and 15. They did not bring the two
readers to one answer on nearly every ticket. Four of the eight tickets still split turn on
one question the rulings left: when a condition attached to an answer is a requirement. One
of the other four is a reader's mistake: it took an entry from another ticket's folder.

The small model, thirty runs of the package as it stands, all accepted by the scripted check
of quotes and ids, 0.23 USD and 12 minutes in all:

| | same verdict, of 30 |
|---|---|
| small model and the Claude reader | 25 |
| small model and Codex | 23 |
| the two readers with each other | 22 |
| small model, on the 22 tickets where the readers agree | 20 |

With the third reader in:

| | same verdict, of 30 |
|---|---|
| Claude and Codex, Claude and Gemini, Codex and Gemini | 22, 23, 21 |
| all three readers | 18 |
| small model, on the 18 tickets where all three agree | 16 |
| small model and the answer at least two readers give | 26 |

On this sample the small model stands as near to each strong reader as they stand to each
other. Its two departures from both: on one ticket it reported nothing left where both readers
count six to eight things (it took a list of required changes for a plain answer to the
questions asked), and on one it reported a check run with another interpreter as a thing left.
Both are misreadings, not facts missing from the record.

What this says about the plan: with about one answer in ten wrong against the readers, and the
readers themselves apart on one ticket in four, a curve of wrong answers over a few adopted
changes would sit inside the noise of the labels. The third step is not started on that
footing. The second step does not depend on it and is running.

Reproduce the comparison:

    python bench/case5/gate.py bench/case5/gate/labels-ruled

## One patrol of the whole queue

The package as it stood after the rulings, with the small model, read each of the 118 tickets
that had a reply at the lock: one run a ticket, 1.39 USD and 64 minutes of runs in all.

| | tickets |
|---|---|
| an answer the scripted check accepted | 106 |
| an answer the scripted check refused twice (a quote that does not read back, or too long) | 2 |
| the run said it could not do the work | 10 |

In the ten, the client the engine calls the model through had shown the model tools that are
not the package's, and the model asked for the package's tools in that client's own call
format. The run reported that it could not read the record and handed in no answer. The driver
now turns that off with the client's documented switch; the engine is not changed here.

Of the 106 answers, 48 call the ticket open and report 106 things left that nobody took; 30
say nothing was left and 28 that all of it was taken.

**The check.** Codex, a model of another family, read the 82 reported things on the 36 open
tickets outside the gate sample, one by one, against the record and the rules, and then against
the files of the repository:

| what the checker found | things |
|---|---|
| left, and taken by no entry of the record | 47 |
| not a thing left under the rules | 22 |
| taken by a later entry the patrol missed | 13 |

So 57 in 100 of what the patrol reported held. Of the 47 that held, the files show 11 still not
done and 3 done with no word on the ticket; for 33 the files do not say. The 47 sit on 21
tickets, and 12 of those tickets were closed.

**What the patrol missed.** The same checker read 13 of the tickets the patrol passed, blind,
drawn by `scan.py --sample`: it called none of them open. In the gate sample the patrol passed
18 tickets and both readers call one of them open.

This is one checker, and the gate shows two strong readers apart on one ticket in four. The
numbers above are that checker's reading, not the owner's.

Reproduce the counts:

    python bench/case5/scan.py bench/case5/scan/answers --sample 14

## The third step: improvement, as changed after two reviews

The second reading of the gate said a curve of wrong answers would sit inside the noise of the
labels. The step was drawn again and read by the same two agents before any of it was run. Both
said the same four things: the share of reported things that hold is a real measure, and one
that reporting less can raise, so the things that hold and are lost are counted beside it; the
run-to-run difference of one version is no line to pass; about forty tickets can show a large
change and nothing smaller; and the owner, not one model, judges what counts.

What is done, and in what order:

1. **Two halves that never mix.** The 88 tickets outside the gate are split by a hash of the
   ticket number (`split.py`, `improve/split.json`): 44 to improve on, 44 held out. The gate's
   thirty are in neither: they helped write the rules.
2. **Three or four changes, one at a time.** An answer on the first half that a second reader
   found wrong under the owner's rulings is said wrong (`--wrong`, with what was wrong and what
   the answer should have held), and the engine's own `--fix` hands it to the package's tuner.
   The engine runs the task and the kept cases with the change and without it. A change that
   passes is put to the owner as a question, with one more thing beside it: what the changed
   patrol does with the things on the first half that a reader has already judged (`held.py`),
   so a change that only reports less is seen before anyone adopts it. The owner decides; no
   agent answers that question.
3. **One comparison at the end.** The patrol as it was (two runs) and as it is after the last
   adopted change (one run) are run on the held-out half. `differ.py` lists what one version
   reports and the other does not, with no word of which is which, and the owner judges those
   things. Things the same version reports in one run and not in the other are counted as
   unsteady and say nothing about the change.

What is reported: tickets where the changed patrol is better and where it is worse, reported
things that do not hold and are gone, things that hold and are lost, runs with no answer, and
proposals made, refused and adopted. Said beforehand: with 44 tickets, only a large change can
be told from none. If the better tickets do not clearly outnumber the worse, the result is "no
improvement seen".

Two things differ from what the reviews asked. The things that guard against reporting less
are not cases in the package's regression set: a case there needs recorded replies, and the
record of a real run does not keep them, so they would have had to be written by hand. They are
counted outside the engine and shown to the owner. And who says an answer is wrong is a second
reader's check, read through against the ticket before it is said; the owner sees the reason
with the question and can refuse it.

### The first two changes tried

The engine's model call was changed first, on a branch of its own, so that the model is shown
no tool from outside the package (the ten runs that ended `blocked` in the patrol above). The
runs below are through the engine with that change.

| | Round 1 | Round 2 |
|---|---|---|
| Ticket and what was wrong | #321: a check the ticket did not ask for, reported as left | #318: three remarks the reply lists apart from what must change, reported as left |
| What the tuner proposed | a rule: read what the ticket asked, and count a check not run as left only if the ticket asked for it | a rule: a thing is left only when the reply says it must be changed or done; remarks set apart are not left |
| The engine's check | the task still failed with the change, in both of the tuner's tries: **refused**, nothing is put to the owner | the task passed and both kept cases still passed: **put to the owner as a question** |
| Cost | 0.46 USD, 55 model calls | 0.18 USD, 32 model calls |
| Adopted | no | no: the owner refused it |

Round 1, looked at again: the refused change was run three more times on the ticket it was for.
It gave the expected answer once and the old answer twice. The check that refused it ran it once
for each try.

Round 2, beside the question. The 18 tickets of the first half on which a reader judged the
first patrol's reports hold 44 judged things: 27 hold (left, and nobody took them) and 17 do
not. Each version below was run once on those tickets, and `held.py` counted what it reports:

| Version, one run | Things that hold, reported (of 27) | Things that do not hold, reported (of 17) | Untaken things nobody has judged | All untaken things reported |
|---|---|---|---|---|
| The first patrol (the run that was judged) | 27 | 17 | 0 | 44 |
| The same patrol, run again | 17 | 10 | 12 | 39 |
| The change proposed in round 2 | 13 | 4 | 6 | 23 |

Two things show.

The same patrol run twice does not report the same things. Of 27 things that hold, the second
run reports 17; on one ticket it found three things untaken the first time and none the second.
The first row is high by construction (only what that run reported was judged), so the fair
comparison is the second row with the third: the change reports fewer of the things that do not
hold (10 to 4) and fewer of the things that hold (17 to 13), in one run each, on a patrol whose
own two runs differ by more than that.

The proposed rule is narrower than the owner's. The owner's rule counts as left a question
asked back and a part the reply says was not done or could not be checked; the proposed text
says a thing is left "only when the reply itself says it must be changed or done". On one ticket
(#41) the changed patrol reports nothing left where the reader holds four of five things, all
of them things the worker said it could not check. The engine's check did not see this: its
kept cases are two small tickets written by hand, and neither holds such a thing.

The owner refused the change, on those two grounds. Rounds three and four and the comparison on
the held-out half are not going to be run: with one version this unsteady from run to run, they
would mostly count unsteady things.

### Is a higher effort steadier?

No, not enough to see. The small model's effort was the one setting in reach that might make two
runs agree. The package was copied, the copy set from `low` to `medium`, and each was run twice on
the 18 tickets above; the second run at medium was stopped by its cap after 11. The run that the 18
were chosen from is left out, since it would count against the version it came from.

| Two runs of the same version, on the 11 tickets all four runs read | low | medium |
|---|---|---|
| Untaken things both runs report, out of all that either reports | 10 of 27 | 16 of 39 |
| Tickets on which both say, or neither says, that something is untaken | 8 of 11 | 9 of 11 |
| Cost of a ticket, over all the tickets read | 0.012 USD, 35 s | 0.021 USD, 74 s |

On all 18 tickets the two runs at low share 21 of 49 things and agree on 13 tickets. What a reply
leaves is cut into things differently each time, so a list of things is a poor unit to count or to
ask anybody about. Whether anything on the ticket still waits is steadier, and the report on duty
goes by ticket for that reason. The package itself was not changed.

Spent on this step: 1.91 USD. The records are in `improve/`.

Reproduce the counts (no model is called):

    python bench/case5/held.py bench/case5/improve/round2/held --reported bench/case5/scan/reported.json --checked bench/case5/scan/check/codex-items.json --tickets 41 171 199 200 206 215 318 321 328 336 343 351 354 355 362 363 394 397
    python bench/case5/held.py bench/case5/improve/round2/held-as-it-is --reported bench/case5/scan/reported.json --checked bench/case5/scan/check/codex-items.json --tickets 41 171 199 200 206 215 318 321 328 336 343 351 354 355 362 363 394 397

## On duty: the first day, off the record

The next step was to put the patrol on duty, and the plan for it was read by the same two agents
first. Both said the same: what a script can tell goes on duty alone, and the reader runs beside
it, posting nothing, until its answers are worth somebody's time. The script is
`tools/queue_watch.py`, on a branch of its own.

The reader's first day: of the 139 tickets of the queue without the patrol's own, 22 had
something new said on or about them since they were last read, and had been quiet for six hours.
Each was read twice by the package as it is, at low effort. 0.42 USD.

| | |
|---|---|
| Tickets both runs call open | 8 |
| Tickets one run of the two calls open | 3 |
| Tickets neither calls open | 11 |
| Things both runs report, out of all that either reports | 21 of 58 |

The two runs agree on 19 of 22 tickets, more than on the 18 above, which were chosen for being
hard: each had something reported on it before.

**None of the 11 tickets was one where something had been missed and still had to be done.** That is
the word of the agent that had handled most of them, read against the record, and not the owner's.
On one, an entry elsewhere says the changes are in, and one run of the two overlooked it. On one,
the reply reports a check run with another interpreter, which is not a thing left. On one, a later
reply confirms that all four points are closed, but names the ticket in words and not by `#`, so
it was not in the folder the reader was given. On two, the worker could not make a check and nobody
has made it since; the work went on without it. On most of the others the points had been dealt with
in the files and nobody had written so on the ticket. The reader reads the record; the record is
where the gap is.

So the reader is not on duty. A report of eleven tickets a day with nothing to do in it would
soon not be read, and the two numbers above it, 57 in 100 things held against the record and none
of the first day's tickets worth an errand, are not the same number: the first asks whether the
record shows it, the second whether anybody has to move.

A script that needs no reader does not replace it. "Nobody but the worker wrote a word after the
reply" is true of 9 of the 36 tickets that were checked, and of 6 of the 21 that the checker
found open.

Reproduce (no model is called; RAW is what `snapshot.py fetch` wrote):

    python bench/case5/steady.py bench/case5/improve/round2/held-as-it-is bench/case5/improve/steady/low --tickets 41 171 199 200 206 215 318 321 328 336 343 351 354 355 362 363 394 397
    python bench/case5/steady.py bench/case5/improve/steady/medium-1 bench/case5/improve/steady/medium-2 --tickets 41 171 199 200 206 215 318 321 328 336 343
    python bench/case5/steady.py bench/case5/days/2026-12-22/run-1 bench/case5/days/2026-12-22/run-2 --tickets 229 234 236 242 251 295 308 357 366 374 379 383 393 394 396 397 398 400 401 411 423 424

## What this does not show

- One repository, nine days: a small sample. Two failed runs waited long, on one ticket.
- The patrol was replayed over the past; it was not running at the time, and nobody was woken.
- There is no scheduler apart from the queue's own, so a missed patrol is not itself reported.
- Improvement is not shown. Two changes were tried: the engine refused one, and the owner the
  other, with a count beside it that said it reports less of everything. No comparison on
  held-out tickets has been run.
- The reader has not been shown to be of use on a working day. It was run on one, and what it
  listed had been dealt with.
- The things that hold and do not hold were judged by one checker, not by the owner.
- Everyone on this queue posts through one account, and the fix for a thing is often made
  without a word on the ticket that asked for it. The patrol reads the record: a thing fixed
  and never said so is, to it, a thing nobody took.
- A change the engine adopts is a new text for one prompt. It does not write code.
