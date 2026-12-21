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
      README.md       this page
      snapshot.py     the public record of a queue, as one folder per ticket at a given moment
      history.py      what the status script tells about the queue's past, and an hourly patrol replayed over it

## The numbers, and the claim each one tests

| Number | Claim it tests | State |
|---|---|---|
| What adding the system took: lines of the package, lines of `src/` changed (0), the existing tests still pass | Part 2: after the core, a new system is a project file away | measured, below |
| Failed runs on the real queue: how long each waited before anyone acted, and when an hourly patrol would have reported it | Part 3: alive is not working; handoffs and status words | measured, below |
| Things left on completed tickets that the record shows nobody took; share of them a person confirms | Part 3: a claim is not an artifact | not run yet |
| Wrong answers per round, for the package that changes and for a frozen copy of it; whether each adopted change holds on later tickets; cases lost to a change | Part 2, step 4: improvement is a matter of several runs, checked by a later run | not run yet |
| What the structure refuses: writes (no tool), quotes that do not read back | Part 4: structural mechanisms | tests, below |

## What is measured so far (no model was called)

The record: every ticket of this repository's queue from 2026-12-12 to 2026-12-21, 135 tickets,
122 of them with a reply from the worker.

**Adding the system.** `projects/queue-patrol` is eight YAML files and two scripts, 638 lines with its two cases.
`git diff --stat main -- src` is empty. `tests/test_queue_patrol.py` runs the package on replies
written by hand.

**Failed runs.** Sixteen times a worker said on the ticket that its run had failed. Fourteen of
those were sent again or taken away within 30 minutes. Two, both on one ticket, waited 194 and
383 minutes. An hourly patrol that reports a failed run once it has waited 30 minutes, replayed
over the whole record, reports exactly those two: 68 and 33 minutes after the failure. It
reports none of the other fourteen.

**Status words.** 66 tickets are marked completed and still open, half of them for more than 35
hours. Whether what their replies asked for was taken is not something the labels show; that is
the reader's part, and it has not been run yet.

Reproduce (needs `gh` signed in; reads only):

    python bench/case5/snapshot.py fetch RAW
    python bench/case5/history.py RAW --replay

## What this does not show

- One repository, nine days: a small sample. Two failed runs waited long, on one ticket.
- The patrol was replayed over the past; it was not running at the time, and nobody was woken.
- There is no scheduler apart from the queue's own, so a missed patrol is not itself reported.
- The reader's part and the improvement over rounds have not been run. Until they are, this
  case shows a script and a package that builds, and nothing about improvement.
- A change the engine adopts is a new text for one prompt. It does not write code.
