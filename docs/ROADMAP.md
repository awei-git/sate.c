# Roadmap

Written 2026-12-15. This page says where the project goes after version 0.1.0 and in what order.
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

The engine (`prototype/satec/`) is 11,545 lines. An inventory by function gave this:

| Part | Lines |
|---|---:|
| Turning a package into a running system (`build`, `flow`, `package`, `execjson`, `convert`) | 5,119 |
| The lifecycle, the interface, the records and the four supports | 3,359 |
| An earlier way of assembling a system | 1,341 |
| Demonstration, recorded cases and the command line | 1,132 |
| The model layer | 590 |

A system is described twice today. The package index of the refund desk is about 10 KB. `build`
expands it into a second file of 50 KB that holds a program of 17 steps, and a class of 748 lines
walks those steps. Of the 17, eleven are a stage of the one lifecycle the core already has, one
is review by another agent, four are one judgment point written as four steps, and one has no
clean home there.

Inside those five files, by function: 1,686 lines translate, 463 more are `convert`,
1,351 are boundary that happens to live there, 529 help today's models inside a unit, 255 read
the package.

## The shape to reach

**The package is the system.** One directory with one index. The engine reads it and runs it.
No second generated file and no step program. The index stays JSON and stays checked by hash.

**A package has two parts.**

- **The boundary, required**: what comes in, who may approve what, the budget, which acts reach
  outside, what counts as done and who set it, what evidence is handed back.
- **The inside, optional**: how many agents, their prompts, whether there is a reviewer, how many
  rounds. Left out, it is one worker working freely.

The smallest package is a boundary and one worker. When the model gets stronger the inside is
deleted and the boundary is kept.

**A unit has one worker.** Work that needs two workers one after the other is two units, and the
unit above them calls them in order, which is the Orchestrator's role in the framework. Every
level then has the same simple form, and the engine needs no plan for several workers inside one
unit. The cost is more levels; what a level costs is one of the things measured.

**The engine is three things**: the lifecycle with its boundary, the four supports, and reading a
package. The model layer, the examples, the architect and the Evolver are users of the engine.

**Size.** The inventory's estimate is that removing the written-out second description leaves the
engine about a third smaller, between 6,700 and 8,300 lines depending on what else moves out. That
is an estimate made before the work. An earlier expectation in this project, that wiring the
levels alike would shrink the engine, turned out wrong (it grew by 411 lines), so the number will
be reported as it comes.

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

### 1. Simplify: the package runs directly

The only step that changes the engine. No feature is added, and behaviour changes only where a
guarantee turned out not to hold and in the last item, each in a change of its own.

1. A test for each group of guarantees above, run against a model scripted to misbehave: it tries
   an act without approval, reports done with nothing done, spends until stopped. These come
   first and are the safety net for what follows.
2. A package is read and run on the lifecycle without the second file being written and read
   back. The smallest package first.
3. The architect and the Evolver are step files written by hand today. They become packages. This
   is the largest cost and the test of whether the cut is right.
4. The examples move over one at a time, each compared with a live run.
5. What wrote and re-read the second description is deleted, with `convert`.
6. The 529 lines that help today's models are taken out piece by piece, each with a live check.
7. Demonstration and recorded-case code moves out of the engine.
8. Units that hold two workers are split into units of one, and the code that orders several
   workers inside a unit is deleted. This changes behaviour, so it is done last and by itself.

Each change removes more than it adds and states the line count before and after.

Done when: every example runs from its package; the guarantee tests pass; the second description
is gone.

Known cost: runs recorded in the old form cannot be replayed in the new one and are recorded again.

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
- The engine itself is written by hand, and step 1 is done by hand. That is said plainly wherever
  the result is presented.
- A problem met on the way is recorded against the guarantee it touches. A problem that touches
  none is most likely work on the inside of a unit, and is a reason to stop and ask whether it is
  needed.

## What is not known

- What one worker to a unit costs in levels. Adding a level has cost about three model calls a run
  so far, with a reviewer at every level. With a thin inside it should cost less. Not measured.
- Whether the size estimate holds.
- Whether the guarantees hold past three levels. Nothing deeper has been run.
- Which guarantee a misbehaving model can break. Finding that is the point of the tests in step 1.
