# Roadmap

Written 2026-12-15 and revised the same day. This page says where the project goes after version
0.1.0 and in what order.
It replaces nothing in the framework ([`framework/core.md`](../framework/core.md)): the four
needs, C, the four supports and the four roles stay as they are, and nothing here adds a concept
to them. A *unit* below is one agent, or one system of agents, with its boundary: what comes in,
what it may do, what it hands back.

## The claim

Models keep getting stronger. How an agent does its work inside one unit is the part a stronger
model takes over by itself: the steps, the prompts, the retries, the reviewer's checklist.

Some things a model cannot give itself, however strong it gets:

- **Authority.** Whether an act may be done is decided by a person, not by capability.
- **Limits.** How much budget and how wide a scope a unit gets is the organization's decision.
- **The account.** What was done, what it cost and who approved it, as evidence that does not
  depend on the agent's own word.
- **Who owns acceptance.** What counts as done, and who says so.
- **Being replaceable.** Whatever model is inside a unit, what holds outside it stays the same.

That is the boundary of a unit together with the four supports. The stronger the models, the more
work is handed over and the more agents stand behind one person, so these matter more, not less.

Nesting is how this grows. A unit calls a unit through the same boundary. When the organization
grows, each level and each owner still looks only at what its direct units hand back, so what
anyone has to look at does not grow with the whole.

One measurement so far supports the claim. A strong model was placed behind the boundary of an
example system with no steps prescribed inside. It answered all 72 runs of a test set correctly
with 2 model calls a run, where a three-level version of the same desk took between nine and ten
on average, and every question that
belonged to the owner still reached the owner. The model took over the inside. The boundary stayed
as it was.

## The test for every piece

Each piece of code, each example and each measurement is put to one question:

> Would a stronger model make this unnecessary?

- **No**: it is boundary. It is made solid and it belongs in the core.
- **Yes**: it is the inside of a unit. It is made thin and optional and it stays out of the core.

Accuracy on a task falls on the "yes" side. It is kept as a sanity check and is no longer the
measure of the project.

## Where the code is

The engine (`prototype/satec/`) is 11,442 lines. By use:

| Part | Lines |
|---|---:|
| Translating a package into a second description and walking it (`build`, `flow`, `execjson`, `package`, `project`) | 5,277 |
| The lifecycle, the interface, the records and assembling a system | 2,008 |
| The four supports | 1,249 |
| Contact between systems | 444 |
| The Evolver's tools (adopt, correct, audit, schedule) | 669 |
| The demonstration | 682 |
| Model clients | 590 |
| The command line and the recorded cases | 523 |

**Two paths run a system today.** One loads a project file, assembles the supports and the
agents, and runs the lifecycle. The other translates a package into a second project file that
holds a program of steps, writes a tools module for each system from text templates, and walks
the steps inside one agent's Act. So restoring, checking, the verdict and the outcome exist once
per built system as generated text, and three files each keep their own copy of what a system
needs.

**Measured: which lines run.** A line recorder was put in every process, the test run and each
command it starts.

| What ran | Executable lines never run |
|---|---:|
| Everything: the 96 recorded cases, the demonstration, the whole test suite | 507 of 8,337 (6%) |
| The examples' recorded cases alone | 3,027 of 8,337 (36%) |

There is almost no dead code. A third of the engine is run by tests only and by no example. The
size is in capabilities that each have a test, and in one thing written several times, so it does
not shrink by deleting leftovers. It shrinks by writing each thing once and by deciding which
capabilities an example needs.

**Done so far.** Tests against a model scripted to misbehave found five places where a guarantee
did not hold; each was fixed in a change of its own. One command that no example used was
deleted. A worker can now be one whole agent run (below).

## The shape to reach

**The engine is a subpackage with a small interface.** Three layers, and each depends only on the
one before it.

1. **The engine** (`satec/engine/`) holds what keeps the guarantees and nothing else: the
   lifecycle, the four supports, contact between systems, and the boundary functions, each
   written once. It reads no package, knows no file layout and has no command line. One test
   fails when anything in it imports from outside it.
2. **Two assembling modules** use only that interface. The first reads a package into a project
   file. The second binds what the project file names (the worker, the evaluator, the tools, the
   judgment points) and hands the engine a system to run.
3. **Everything else is a user of the same interface**: the command line, the recorded cases, the
   Evolver's tools, the demonstration, the architect.

What a system needs is defined once, in the engine. The package reader and the architect ask the
engine for it.

**The project file is what runs.** A package is what an author writes. Read in, it is a project
file: the keys of the one template and nothing else. That file is what the engine binds and runs,
in memory or written out. The program of steps leaves it, because the order of work is the
lifecycle, which the template already describes. No tools module is generated.

**A package has two parts.**

- **The boundary, required**: what comes in, who may approve what, the budget, which acts reach
  outside, what counts as done and who set it, what evidence is handed back.
- **The inside, free**: the worker is one whole agent run. It works its own way in a copy that
  holds only the files it may read and write, under a spend limit, with file tools and no shell.
  Only the files it was allowed to change come back, and the boundary then runs over what came
  out. A stronger model changes the inside and leaves the boundary as it is.

The limits on an agent run are those of its command line, and they are not a sandbox. One fixed
place in the engine starts the run, so a container can replace it. A run left unattended for long,
or a worker that reads input nobody vetted, needs the container.

**A unit has one worker.** Work that needs two workers one after the other is two units, and the
unit above them calls them in order, which is the Orchestrator's role in the framework. Every
level then has the same simple form. The cost is more levels; what a level costs is one of the
things measured.

**Size.** The engine subpackage is expected to end near 4,150 lines and all of `satec/` near
6,900. These are estimates made before the work. Two earlier expectations in this project were
wrong: that wiring the levels alike would shrink the engine (it grew by 411 lines), and that a
list of unused code would (there is almost none). The numbers are reported as they come.

## The guarantees

The guarantees are the seventeen invariants of [`framework/core.md`](../framework/core.md) §6,
with their tests listed in [`invariants-tests.md`](invariants-tests.md). The roadmap adds none.
Grouped by what a reader asks:

| A reader asks | Invariants |
|---|---|
| Can it act without being allowed to? | I-10, I-14, I-17 |
| Can it spend past its limit? | I-3 |
| Can it call something done that is not? | I-5, I-11, I-12, I-13 |
| Can it move its own goalposts? | I-2, I-7, I-8, I-9 |
| Can I change what is inside without changing what is outside? | I-4, I-6 |
| Can a failure be fixed where it happened, with a person deciding? | I-1, I-14 |

Two things are claims about these under nesting and are to be measured, not assumed:

1. They hold at every level, and an act, a cost or an approval two levels down can be found from
   the top by its path.
2. What each level and each owner has to look at does not grow as the organization grows.

## The steps

### 1. Simplify: one engine, assembled through its interface

The only step that changes the engine. No feature is added, and behaviour changes only where a
guarantee turned out not to hold, each in a change of its own.

Done first: the tests against a misbehaving model (the safety net for everything below), the five
fixes they led to, and the worker as an agent run.

In order, with the expected size of `satec/` and of the engine subpackage after each:

| | Change | `satec/` | Engine |
|---|---|---:|---:|
| 1 | The engine becomes a subpackage with its import test. Files move; nothing else changes | 11,440 | 3,700 |
| 2 | The engine defines what a system needs and checks it; the boundary functions move in, written once | 11,250 | 4,900 |
| 3 | The two assembling modules, beside the old path. The single-worker example runs through them, its worker an agent run | 11,800 | 4,950 |
| 4 | The refund desk becomes two packages, one calling the other | 11,700 | 4,950 |
| 5 | The two desks that call systems below become Orchestrators: the engine makes the calls between agent runs | 11,500 | 5,000 |
| 6 | The other five examples; the code that applied a model's reply to a file goes | 10,800 | 4,800 |
| 7 | The architect and the Evolver become packages. This is the test of the design. The YAML form of a project file goes | 9,350 | 4,150 |
| 8 | The Tetra and Mira samples are redone as packages, from what this repository already holds; what it does not hold is declared as a gap | 9,350 | 4,150 |
| 9 | The program of steps is deleted, and its key leaves the project-file template | 6,900 | 4,150 |

The total rises while the new path runs beside the old one and falls from the fourth change on.
The last change is the largest because the old path runs every system until the seventh.

Of four capabilities that no example uses, two have left the engine until an example needs
them: workers handing artifacts to each other, and consensus between stores. The other two,
systems exchanging definitions and assembly led by peers, stay for now because tests named for
invariants run through them: the abstention half of I-8 has its only test in the peer-led
assembly, I-16 has a named test there too, and I-1 has one in the exchange of definitions. They leave once those invariants are
tested without them. Fan-out and the Orchestrator get an example each. Everything tied to an
invariant stays.

Each change states the line count before and after.

Done when: every example runs from its package through the two assembling modules; the guarantee
tests pass at every depth; the program of steps is gone.

Known cost: runs recorded in the old form are converted once, or recorded again.

### 2. Examples

Many small ones. Each has the same form: a package, ten lines of explanation, one command, the
expected output, and the guarantee it shows. Those that can run offline do, with the scripted
model, so they need no key and give the same result every time.

| Group | What it shows | State |
|---|---|---|
| One unit | The smallest package: a boundary and one worker | to make |
| One boundary, three models | A weak model, a strong model working freely, a model that misbehaves. One line differs | weak and strong measured; the third to make |
| Wrong and right | One case per group of guarantees: charged twice, delivered unchecked, died untold, the same failure again, the rubric moved, approval at every step, a tool that came from a document, chose its own tests | eight cases exist as code; to become packages |
| Nesting | Two levels, three levels, a unit replaced, a failure fixed at its own level and taken up the chain | run live; to package |
| Growing | One organization at about 3, 10, 30 and 100 units, by adding levels and reusing packages | to make |
| Other fields | Service desk, refunds, orders, release notes, revenue report, portfolio drift, rate limits, a storefront sale, a research assistant | nine packages exist |
| Another runtime | The same boundary over a graph runtime, as an example only | drafted |

Done when: each group of guarantees has an example that runs offline, and the front page of the
repository opens with a walk of about ten minutes: run it, change the model, replace a unit, fix
a failure.

### 3. Measure

Three things. Accuracy is recorded beside them and is not one of them.

1. **Do the guarantees hold.** Acts without authority, spending past the cap, "done" without
   evidence: counted with a weak model, a strong one and one that misbehaves. Each should be 0.
2. **What a person has to do.** For each piece of work handed over: how many questions reach a
   person, how much they must read, how many steps to find the unit that failed. Measured at the
   four sizes. It should stay flat, or grow with the number of levels and not with the number of
   units.
3. **What changing the model costs.** It should be one line. Recorded with it: how much of the
   inside could be deleted with the stronger model, and how the number of model calls fell.

Two risks are measured first because either would stop the growth: errors adding up from level to
level, and retries multiplying from level to level.

Done when: every row has its number, good or bad.

### 4. Write it up

An essay on going from an agent to an organization of nested units, written when the measurements
are in, with the ten-minute walk beside it.

## How the work is done

- The examples made in step 2 are built by the architect and changed only by the Evolver or by
  building again. Every change made by hand is counted, and the count is reported.
- The engine itself is written by hand. Where a change to it can be stated as a task with a
  boundary (which files, what must still pass, how many lines), it is given to a unit built with
  the framework, and the result is compared with the same change made by hand. One such change
  has been made both ways so far; the two results differed in the wording of one message. That is
  said plainly wherever the result is presented.
- A problem met on the way is recorded against the guarantee it touches. A problem that touches
  none is most likely work on the inside of a unit, and is a reason to stop and ask whether it is
  needed.

## What is not known

- What one worker to a unit costs in levels. Adding a level has cost about three model calls a run
  so far, with a reviewer at every level. With a thin inside it should cost less. Not measured.
- Whether the size estimate holds.
- Whether the architect and the Evolver can each be written as a package. If either cannot, the
  program of steps stays until it can.
- Whether a model that tries to leave its copy by its own choice can. A model told to try was
  refused every time and each refusal was logged; a model that chooses to has not been tested.
  One escape makes the container the default.
- Whether the guarantees hold past three levels. Nothing deeper has been run.
- Which guarantee a misbehaving model can break. Finding that is the point of the tests in step 1.
