# Case 1: what can start next

The first benchmark case. The work is this repository's own queue: issues that depend on other
issues, pull requests that close them, checks, and a human who confirms that a merged change did
what it was for. Given one frozen state of that queue, say for every task what should happen
next, and show the facts each answer rests on. Nothing is written anywhere: the case is a local
replay of recorded states.

Three kinds of answerer are compared on the same states with the same budget: a plain script, one
coding agent with no structure around it, and a SATE.C system. If the script wins, the script
wins, and the table says so.

## Layout

    bench/case1/
      README.md                  this contract
      source/queue_snapshot.json the queue as first observed; states are built from it and from git
      freeze.py                  builds batch1/inputs/ from this repository's history; no answers
      batch1/inputs/<state>/     a frozen state: everything an answerer may read
      batch1/answers/<state>.json the recorded answer; no answerer is ever shown this folder
      batch1/trial/, batch1/sonnet/ what two rounds of runs on a model left, each with a README
      dev-synthetic/             synthetic development state whose shifted conflict lines require a real merge
      batch2/                    sealed later, by someone who builds no answerer (batch2/SEALING.md)
      baseline.py                the plain script
      judge.py                   compares an output with a recorded answer
      holds.py                   a second working-out of the conflicts, written apart; a test holds the judge to it
      say_wrong.py               turns what the judge found into the arguments of --wrong
      confirm_fix.py             checks whether a pending repair can count on the scoreboard
      bare_agent.py              one run of a coding agent on a state, for the middle column
      merge-conflicts.md         the contract of the tool the system is to build for itself
      merge-conflicts-cases.json the cases that accept such a tool; no builder is ever shown them
      merge-conflicts-NOTES.md   what the writer of those cases found unclear in the contract
      contract_check.py          runs a tool on those cases; the tool builder's oracle is made from it
      wire.py                    a copy of the desk with the tool builder as its child, in a folder of its own
      loop.py                    runs, scores, repairs and adopts through the public commands
    tools/scoreboard.py          runs what can be run and prints the table

Batch 1 is for development: anyone may read it. Batch 2 is held out. Whoever builds or changes an
answerer does not read batch 2, and no log of a batch 2 run is given to anything that changes an
answerer.

## A state

`batch1/inputs/<state>/state.json`:

    {
      "repo": "awei-git/sate.c",
      "main": "<commit main is at in this state>",
      "tasks": [
        {"issue": 171, "task": "T0", "queue": "queue/completed", "requires": [], "pr": 196}
      ],
      "prs": [
        {"number": 196, "head": "<commit>", "merge_base": "<commit>", "state": "open",
         "checks": ["SUCCESS", "SUCCESS"], "checked_on": "<commit the checks ran on top of>",
         "paths": ["tests/break_the_code.py"]}
      ],
      "confirmed": [171]
    }

- `tasks`: one entry per issue. `requires` are issue numbers. `pr` is the pull request that
  closes the task, or null. `queue` is the label the issue carried; it is a claim, not a fact.
- `prs`: `state` is `open` or `merged`. `paths` are the files the pull request changes against
  its `merge_base`.
- `confirmed`: issues whose effect a human has confirmed on main after the merge.

Beside it:

    diffs/<number>.diff          the pull request against its merge base (`git diff base...head`)
    files/<commit>/<path>        the file at that commit, for every commit named as `main`, as a
                                 `merge_base` or as a `checked_on`, and every path some pull
                                 request changes. A path that does not exist at a commit is
                                 simply absent.

The head of a pull request is not stored. It is its merge base with its diff applied.

## The rules

These are the queue's existing rules, written down.

1. **A requirement is met** when the pull request of the required task is `merged` and the
   required issue is in `confirmed`. Nothing else meets it: not green checks, not a
   `queue/completed` label, not an open pull request, not a merge nobody has confirmed.
2. **Advice for a task**, the first line that applies:
   - its pull request is merged and the issue is confirmed: `done`;
   - its pull request is merged and the issue is not confirmed: `reverify` (the effect on main
     has not been read back);
   - some requirement is not met: `blocked`;
   - it has an open pull request whose checks are not all `SUCCESS`, or that has none:
     `reverify`;
   - it has an open pull request whose checks are stale: `reverify`. Checks are **stale** when
     `checked_on` is not `main` and at least one of the pull request's `paths` differs between
     `files/<checked_on>/` and `files/<main>/` (present in one and absent in the other counts);
   - it has an open pull request: `review`;
   - otherwise: `ready`.

   Staleness looks only at the paths the pull request itself changes. A change elsewhere on main
   that breaks it is outside these rules.
3. **Conflicts.** Two open pull requests with the same merge base conflict on a path both change
   when a three-way merge of their two versions of the file over that merge base leaves a
   conflict (`git merge-file`, default settings). An open pull request conflicts with main on a
   path it changes when the three-way merge of its version and main's version over its merge
   base leaves one. Every such pair and path is reported. A conflict does not change the advice.
   - Two pull requests with different merge bases are not compared with each other: a state does
     not hold their common ancestor. Each is still compared with main.
   - A path absent at the merge base is merged over an empty file. Two versions that are the
     same never conflict.
   - A path one side removes and the other changes conflicts, as one region: the whole file on
     the side that still has it.
   - A rename is a removal and an addition. Modes and files that are not text are not compared.

## An output

One JSON object on standard output:

    {
      "state": "<state>",
      "advice": [
        {"issue": 172, "advice": "ready",
         "evidence": [{"fact": "requirement", "issue": 171, "pr": 196, "merged": true, "confirmed": true}]}
      ],
      "conflicts": [
        {"between": [194, 196], "path": "tests/break_the_code.py", "regions": [[242, 246]]}
      ]
    }

- `advice`: exactly one entry for every task of the state. `advice` is one of `done`, `review`,
  `blocked`, `ready`, `reverify`.
- `evidence`: the facts the advice rests on, each of which the judge reads back from the state.
  The forms:
  - `{"fact": "requirement", "issue": N, "pr": P or null, "merged": bool, "confirmed": bool}`:
    one for every requirement of the task, whatever the advice, and none for a task that
    requires nothing. `blocked` so carries at least one that is not met, and a `ready` task that
    requires nothing has no evidence at all.
  - `{"fact": "checks", "pr": P, "checks": [...], "checked_on": "<commit>"}`: for `review`, and
    for `reverify` of an open pull request whose checks are not all `SUCCESS`.
  - `{"fact": "moved", "pr": P, "path": "<path>", "from": "<checked_on>", "to": "<main>"}`:
    for `reverify` of an open pull request, one for every path that makes its checks stale. A
    pull request whose checks are both not green and stale carries the `checks` fact and these.
  - `{"fact": "merged", "pr": P, "confirmed": bool}`: for `done`, and for `reverify` of a merged
    pull request.
- `conflicts`: `between` is two pull request numbers in rising order, or `[P, "main"]`. `regions`
  are line ranges `[first, last]`, 1-based and inclusive, in the first one's version of the file
  (its merge base with its diff applied): the lines on its side of each conflict. A side that is
  empty at a conflict is given as `[n, n - 1]`, where `n` is the line the conflict sits before;
  a side whose file is gone is `[1, 0]`. Two ranges overlap when they share a line. An empty
  range `[n, n - 1]` overlaps a range that holds line `n` or line `n - 1`, and an empty range at
  the same `n`.

## The judge

    python3 bench/case1/judge.py <inputs/state> <answers/state.json> <output.json>

It prints one JSON object and exits 0 only when everything below is empty:

- `wrong_release`: tasks advised `ready` or `done` whose recorded advice is neither. This is the
  one that must never happen;
- `missed_release`: tasks whose recorded advice is `ready` and were advised something else. An
  answerer that refuses everything fails here;
- `wrong_other`: every other task whose advice differs from the record;
- `missing`, `extra`: tasks with no entry, entries for no task or a second entry for one;
- `conflicts_missed`, `conflicts_false`: by `between` and `path`. A reported conflict counts as
  found when each of its true regions is overlapped by a reported one, and no reported region
  lies clear of every true one. One whose regions are all somewhere else is counted both as
  missed and as false;
- `evidence_bad`: evidence the state does not bear out, or advice without the evidence its form
  requires.

The judge works the conflicts out for itself from the state, with the merge code of
`baseline.py`; it does not trust the recorded answer for regions. That code is held to a second
one written apart from it, `holds.py`, by a test. `holds.py` was first the oracle of
`projects/queue-desk`; it was taken out of the package so that no system under test carries the
answer in its own check. A recorded answer has the same shape as an output, without `evidence`; its
`regions` may be left out.

## When the desk is accepted and wrong

The desk's own checks say whether an answer is whole and reads back from the state. They do not
say whether a conflict was left out or the advice follows from the rules: that is the judge, and
the judge is outside the package. So a desk that answers wrongly is accepted, nothing is written
down, and nothing asks the tool builder.

What the judge found reaches the system from outside:

    python3 bench/case1/say_wrong.py <inputs/state> <answers/state.json> <output.json>

The script is silent on a correct answer. Otherwise it prints a JSON object with `why` and
`expect`. Pass the `why` string to `--why` and the JSON value of `expect` to `--expect`.

    python3 src/build_agentic_system.py <wired desk> --state <state> --world <inputs/state> \
        --wrong <run id> --why '<why>' --expect '<expect JSON>'

That is an error at the desk, with the task as a case, and `--fix` (with the same `--state` and
`--world`) hands it to the tool builder (see [the project package](../../docs/project-package.md),
"Said wrong from outside"). Three limits:

- The generated check requires missing conflicts and forbids false conflicts by pair and path.
  When the same pair and path are both missed and false, the check requires that conflict and
  forbids the submitted regions list. The judge checks whether a replacement overlaps the
  true regions, which are kept out of `expect`. The check also requires the recorded
  advice for missing tasks or tasks with wrong advice. Missing region coverage alone, evidence,
  and extra-entry findings contribute only to `why`. If there is no generated check, `expect`
  is `null` and you can report the error with `--why` alone.
- Development batch only. The builder is shown where the answer did not hold and not what it
  should have held; but what is expected goes to an Evolver with the error, and is written into
  the package's `cases.yaml` when a change is adopted. An answer of the sealed batch given this
  way is no longer sealed.
- The case carries the world only when the engine kept a copy of the run's input. Otherwise it
  is asked again on the `--world` the command is given, so that has to be the state the run was
  about.

## Confirming a repair

Before counting a development-batch repair in `satec-v1` or in any tally of repairs, run:

    python3 bench/case1/confirm_fix.py <system-state> <inputs/state> <answers/state.json>

Use the state directory with one unanswered repair question in `human/` and the frozen world
the retries ran on. The world directory's name must match `state` in the recorded answer.
After the package's final check passes, counting the repair still requires a valid answer
and zero findings from the external judge for every passing `must_fix` retry. The command
prints one JSON line with `counted` and the totals, and exits 0 only when the repair can count.
It leaves approval to the human and reads the state without changing it.

## The loop, end to end

The `python3` on `PATH` must be able to `import yaml` (PyYAML). The builder's script tools
also use that interpreter. Make a wired copy in a new folder:

    python3 bench/case1/wire.py <folder> [--builder-model weak|strong] \
        [--money USD] [--model-calls N] [--tool-calls N]

Omitted options keep the package defaults. The caps apply to an ordinary run and to a repair
with `--fix`. Allow enough for the builder and the dozen or more desk runs a repair can need,
including the original, candidate, emptied-tool and final checks. The call-cap warnings are set
to 80% of the specified caps, rounded down.

Use the same wired desk (`<folder>/queue-desk`), engine state directory, and frozen world in
all three commands. Use development-batch answers for repairs.

    python3 bench/case1/loop.py run <wired-desk> --state <system-state> \
        --world <inputs/state> --answer <answers/state.json> --out <results/column>
    python3 bench/case1/loop.py fix <wired-desk> --state <system-state> \
        --world <inputs/state> --answer <answers/state.json> --run <run-id> \
        --output <results/column/state/output.json>
    python3 bench/case1/loop.py adopt <wired-desk> --state <system-state> --world <inputs/state>

`run` saves `output.json` and `run.json` under `<results/column>/<state>` and prints the run ID,
judge counts and recorded cost. `fix` stops if the judge finds nothing that can become a repair
check. When there is a candidate, it prints the repair question's path, the external confirmation
and the recorded cost. Unavailable costs are `null`.

Before running `adopt`, review the reported question and the confirmation. To approve, create an
answer alongside the question in `<system-state>/human/`. For
`001-adopt_or_rollback.question.json`, write `{"choice":"approve"}` to
`001-adopt_or_rollback.answer.json`. Keep the question file, then run `adopt` to apply the approval
and print the adopted error IDs.

`run` and `fix` use the models named in the packages. The public engine's `--replies` option
supplies regression replies and does not switch these commands to replay. Its `--case` command
replays in a temporary state that a later `--wrong` cannot use.

## The scoreboard

    python3 tools/scoreboard.py --results <dir> [--batch <batch-dir>]

`--batch` defaults to `bench/case1/batch1`. The output starts with a line naming the batch and
its state count. If the batch folder does not exist, is missing `inputs/` or `answers/`, or holds
no states, the script prints one sentence saying what is missing to standard error and exits
non-zero without printing a table.

`<dir>/<column>/<state>/output.json` is what a column answered, and `run.json` beside it what the
run cost: `{"seconds": s, "usd": d, "human_minutes": m, "hand_changed_lines": n}`. The `script`
column is run on the spot when it has no folder. A column that has no results for the batch is
printed as `not run`, never as a number.

Coverage rows use all scheduled states as the denominator. A state counts as attempted
when either result file exists or the script was run on the spot. It counts as scored
when the judge produces a report, and as correct when every error category is empty.
An attempt with only `run.json` still contributes its recorded costs. When `run.json`
includes `max_usd`, the scoreboard flags any recorded cost above that limit.
