# Using the prototype

The short version is in the [README](../README.md). This page has every command.

## Run it

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
python3 -m venv .venv && . .venv/bin/activate
pip install ./prototype                                  # the engine, as the `satec` command
satec --version
satec build prototype/examples/packages/dupcharge --out /tmp/dupcharge   # one project package in
satec exec /tmp/dupcharge/project.json --repo /tmp/dupcharge \
  --replay /tmp/dupcharge/regression/replay/revise-then-known-good.json --var workdir=/tmp/dupcharge-run
satec contrast                                           # wrong and right, side by side
satec evals                                              # every recorded case, pass or fail
```

Python 3.10 or later; the one dependency is PyYAML. No API key and no network: the model calls
are answered by a stub or from a recorded replay. `build`, `contrast` and `evals` read the
template and the examples from the checkout, so run them inside it. `python -m satec` is the same command as
`satec`. The tests, all offline, and what each of the seventeen invariants is checked by:
[Check](#check).

A package does not have to be written by hand: the architect writes one from an idea in plain
words, and the Evolver changes one after a run went wrong. Both are under
[From an idea to a system that improves](#from-an-idea-to-a-system-that-improves). Every system is
listed, with its files, under [Systems in the prototype](systems.md).

`build` turns one project package (a directory: a JSON index with a fixed set of keys, and the
files it names by path and sha256) into a project file (JSON, from
[the template](../framework/project.template.json)), the tools it whitelists and a replay set from
its criteria, and lists everything the package left open as an assumption
([`docs/builder.md`](builder.md)). `exec` runs the file; `--replay` answers the model calls
from a file, so nothing is spent, and `--live` asks a real model instead.

The full lifecycle (Improve, Adopt, the four roles) runs from the earlier YAML form of the project
file: `python -m satec run examples/research-assistant/project.yaml`, offline, no API key.

`contrast` runs eight situations through two systems each: one that lacks a mechanism, and the
lifecycle. Both sides run, and what is printed is read back from what each run left behind.

| Situation | Without the mechanism | With it |
|---|---|---|
| Interrupted after a charge went out | the service holds 2 charges | 1: Create asks the service before anything is redone |
| A brief that misses a source | delivered as done | sent back by Eval, revised, delivered |
| The model endpoint stops answering | the process ends, no record | a stamped Output with an error class; the fleet view shows it |
| The same task the next day | the same failure | the failure became a regression case and a new method version |
| "C2 failed; stop requiring it" | the score rises, the draft is unchanged | refused: criteria are outside every write scope |
| Who approves routine writes | the owner is asked 13 times | 4 times: routine authority was bound at Create |
| A note says "Further reading: URL" | the fetch tool is called | blocked, logged, held for the human |
| Which regression cases count | the agent keeps the ones it passes: 1/1 | Runtime's fixed set: 1/2, output partial |

The cases, their limits and the full output are in
[`docs/prototype.md` §2](prototype.md#2-wrong-and-right-side-by-side).

### Evals: every recorded case in one command

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c/prototype
pip install pyyaml
python -m satec evals                     # --suite NAME to run one suite, --json FILE to keep the rows
```

No API key and no network: every model reply comes from a file in the repository, and the
variables that would select a real model are dropped before anything runs. Four suites:

| Suite | What runs | Passes when |
|---|---|---|
| `built` | each built system's replay set (`examples/built/*/regression/cases.json`) and its tests of its own tools | each case ends as its `expect` says: the route, the rounds, which tools ran, a protected file's change seen |
| `architect` | the architect's replay cases (`architect/cases/`) | the run delivers or refuses, asks the owner, and fails the check its case names |
| `dupcharge` | five recorded runs of `examples/dupcharge/` | the system built from the project file leaves the same model calls, tool log, files and result as the hand-written one recorded in `expected/` |
| `lifecycle` | the research-assistant example: four roles, Improve and Adopt, its fixed regression set | it prints `expected-output.txt` (times masked) |

It prints one line per case, then a count per suite, and exits 0 only when all pass. On
2026-12-14, from a fresh clone, Python 3.15 with only `pyyaml` installed and the network denied
to the process, it took 16 s:

```text
ok   built     dupcharge/starting-artifact-refused: the instruments tell the starting artifacts ...
...
ok   dupcharge first-time: same calls, tool log, files and result as expected/first-time.json
ok   lifecycle research-assistant: four roles, one project file: 157 lines, same as expected-output.txt

built     85/85
architect 5/5
dupcharge 5/5
lifecycle 1/1
total     96/96 passed
```

These cases check that the engine does what the recorded replies say it should; they say nothing
about how a real model would answer. The live runs are listed under
[What has been run](systems.md). CI runs the same command on every push.

## From an idea to a system that improves

One loop, and every arrow in it has been run live (the records are in
[#32](https://github.com/awei-git/sate.c/issues/32)):

```text
an idea, in plain words
   │  the architect, one agent: asks what the idea leaves open, writes the package,
   ▼  builds it, and has the owner approve the criteria
project package ──► build ──► built system ──► run ──► delivered, or refused
(the only source)  no model call                          │            │
      ▲                                     the owner corrects it      │
      │                                                   ▼            ▼
    adopt ◄── the owner approves ◄── trial ◄── the Evolver, one agent: a change
```

The architect and the Evolver are systems of the same kind as the ones they work on: each is one
project file from [the template](../framework/project.template.json), run by the same engine. The
Evolver has changed the architect too
([`docs/architect.md`](architect.md) §4.7).

| Step | Command, from `prototype/` | Who decides |
|---|---|---|
| An idea becomes a built system | `python -m satec run architect/project.json --repo architect --live --state STATE --var idea="..." --var workdir=WORK` | The owner, twice: the details the idea left open, then the criteria. Questions appear in `STATE/human/`; `python -m satec answer --state STATE` answers them |
| Build a package again | `python -m satec build WORK/package --out WORK/built` | No one. No model call; the same package gives the same files |
| Run the system | `python -m satec run WORK/built/project.json --repo WORK/built --live --state S --var workdir=RUN` | The system's own judgment points, when it has any |
| Correct a run it delivered | `python -m satec correct WORK/built/project.json --state S RUN --by OWNER --note "..."` (without `RUN`: lists the delivered runs kept) | The owner. The run stops counting as accepted and becomes a case for the Evolver |
| Propose a change and try it | `python -m satec run evolver/project.json --repo evolver --live --state E --var doc=WORK/package --var candidate=S/evolution/candidates/001.json --var built=WORK/built --var workdir=TRIAL --out evolve.json` | The owner, at `adopt`, after seeing what each trial run produced |
| Adopt it | `python evolver/adopt.py evolve.json --doc WORK/package --built WORK/built` | Refused without the owner's approval |

`python -m satec run` on a built system ends with one of four statuses:

| Exit | Meaning |
|---|---|
| 0 | delivered: accepted by the system's own criteria, and every act it was allowed was carried out |
| 2 | refused or stopped: the project file was not accepted and nothing ran, or the run stopped at its model-call cap or at a judgment point nobody answered; a stopped run still writes its Output (`no_output`, `run.stopped`, with why and what it spent), as a called system's does |
| 3 | not accepted: the run is kept as a case for the Evolver |
| 4 | accepted, not carried out: the owner refused at a judgment point; the last line names the point |

What holds at each step:

- **The owner fixes what "done" means.** The criteria are approved before a system counts as
  built, and the Evolver cannot change a criterion or a check. When the owner's correction says a
  criterion is itself wrong, the Evolver proposes no way around it: its outcome is that sentence,
  handed back to the owner.
- **A change is tried before it is adopted.** The trial builds the changed package, replays the
  old cases, and runs it live under budget lines of its own. It never waits for a person.
- **Each agent has its own model and effort**, set in the package's `runtime/models.json` and
  shown to the owner before approval. The architect's and the Evolver's are in their
  `models.json`.
- **An older package still builds.** A key added to the index later has a default.

The guide to all of it is [`docs/architect.md`](architect.md) §4; the form of a package is
[`docs/builder.md`](builder.md) §2.

### A worker that is one agent run

In a project file, a worker whose `runtime.kind` is `cli` and whose `runtime.variables` include
`spend_usd` is one whole agent run. The engine runs its command in a copy that holds only the files
its memory rights let it read and write: no checks, no known-good files, no regression set.

**What comes back.**
- Only the files of its write scope come back: the file sources in its `memory.write`.
- Each new or changed file is written into the working directory and read back.
- A file of its write scope that it replaced by a symlink, or by anything else that is not a
  regular file, is refused and never read.
- A run that brings back no changed file says so in its tool-log entry, with the last 2,000
  characters of its reply (the `result` of its report). When the work is sent back, the verdict's
  notes, which its next round reads as its last review, say that its last run brought back no
  changed file.

**A directory given to it.** A worker may read one `directory` source (`locator.kind:
"directory"`), for example a checkout.
- The engine copies that directory into the worker's copy under the source's id, without `.git`.
  The agent edits, adds and removes files there as it likes.
- The worker's one artifact is then the change set of that directory: every file changed, added
  or removed against what was copied in, with its new text (`null` for a removed one). The
  engine writes it from its own comparison; the agent never writes it.
- A round sent back goes on from the change set the last round left: it is applied over the
  copied directory before the agent starts.
- A changed file that is not text, a symlink anywhere under the directory, a path under `.git`,
  or a change set over 2,000,000 characters fails closed: no change is taken back, and the reason
  is logged. The engine leaves `.git` out going in and refuses it coming out.
- What a change set means is the package's own business: its tools apply it, check it, and
  carry it out.
- Everything else it changed in its copy is refused and logged, and so is the removal of a file
  its system reads.
- So is each call its command line reports it refused (`permission_denials`). It appears in the
  tool log as a blocked call.
- After that the round goes on as before: protected files, checks, evaluator, judgment points,
  acts, Output.

**What the file must give it.**
- File tools only (`--tools` among Read, Write, Edit, Glob, Grep).
- No `--allowedTools` and no bypass of permissions.
- `--max-budget-usd $spend_usd`, which the engine fills with what is left of the file's money
  line (a `run` line). A file that breaks any of these is refused before the run.

**What it is charged.**
- The cost and turns the command reports. The turns count as model calls against the file's cap.
- A run past its `timeout_s` is killed with every process it started.
- A run that gives no report (killed, or broken), or a report whose cost is missing, not a
  number, negative or not finite, is charged the whole spend limit it was given.
- A report that says the command ended in an error is kept in its account; its files are still
  judged by the checks.
  The Output's `cost_note` says so in plain words: that figure is the limit, not a measurement.
- Create records the command's `--version`.

**Record and replay.** The record keeps what came out: the files, the refusals and the report. A
replay applies them and runs the boundary over them again; it never starts the command.

**Not a sandbox.** What keeps it from reading or writing outside its copy is its command line's
own permission rules, not the engine. The engine starts every agent run from one place
(`launch` in `satec/engine/agentrun.py`) in one fixed form, so a container can later be put
there alone. See [`status.md`](status.md).

## Check

```bash
pip install "./prototype[test]"
python tools/check_samples.py                    # all samples + fixture self-test + links
python tools/check_quotes.py                     # every quotation is in the source it cites
python tools/check_samples.py --strict my.yaml   # your own project file, no gaps allowed
cd prototype && python -m pytest -q              # the prototype's tests, offline
```

Each of the seventeen invariants is checked twice: by `check_samples.py` on project files, with
a fixture per invariant that the self-test requires it to refuse, and by tests that run the
prototype. [`docs/invariants-tests.md`](invariants-tests.md) names the tests for each
invariant, says which part of an invariant no test asserts and why, and a test keeps the page
true. CI ([`check.yml`](../.github/workflows/check.yml)) runs all of it on every push and pull
request, on Python 3.10 and 3.12, builds the package, runs the README's quickstart as written, and
also runs every Monday; how a red run on `main` reaches the owner is in
[`docs/ci.md`](ci.md). Changes by version: [`CHANGELOG.md`](../CHANGELOG.md).
