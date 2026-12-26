# SATE.C architecture check record

Stage 2 converts two older agent frameworks into SATE.C form. The conversion doubles as a test
of the framework: every place where SATE.C is awkward, wrong or silent goes here, whether or not
the conversion succeeds. This record is the main product of stage 2.

Entries are numbered A-n and never renumbered. Each says what was observed, what it means for
the framework, and what change is suggested. Status is one of: *open* (needs a ruling),
*proposed* (a change is suggested), *ruled* (decided), *holds* (the framework survived the test).
Where swarm's entries stand now is in [Phase B, swarm](#phase-b-swarm-2026-12-25).

## Phase A (archaeology, 2026-12-15)

Sources: [`swarm-archaeology.md`](swarm-archaeology.md),
[`gpt-engineer-archaeology.md`](gpt-engineer-archaeology.md). Framework references are to the
layout of that day, at `a35d437`: [`framework/core.md`](https://github.com/awei-git/sate.c/blob/a35d437/framework/core.md),
[`framework/bindings.md`](https://github.com/awei-git/sate.c/blob/a35d437/framework/bindings.md) and
[`prototype/satec/system.py`](https://github.com/awei-git/sate.c/blob/a35d437/prototype/satec/system.py). That
layout is gone. The entries below are kept as they were written; what each one means for the code
of today is in [the reading against 0.2.0](#read-against-the-layout-of-020-2026-12-25).

### Hypotheses going in

| # | Hypothesis | Result |
|---|---|---|
| H1 | Both frameworks lack the Eval layer, and lacking it shows | **Holds**, in two different shapes: swarm has no judgment at all (its evals are outside pytest scripts against a live model); gpt-engineer has a form check (does the diff apply) that it treats as success, and returns partial work silently when that check keeps failing (G-06, G-07) |
| H2 | swarm's upstream tests give a strong behaviour baseline | **Falsified.** 6 tests. The baseline is carried by our own golden set (27 cases), recorded before any conversion and sealed |
| H3 | swarm's conversion depends on the stage 1 *parent* shape | **Falsified.** swarm's peer handoff has no return path and must not map to parent. It depends on the handoff assembly instead (A-1 to A-4) |
| H4 | gpt-engineer's old dependencies have rotted | **Falsified.** Installs from its lock file on Python 3.12 and resolves on 3.15; 127 of 127 non-install tests pass in both |
| H5 | L1 (upstream tests, unchanged) is the main equivalence gate | **Half.** True for gpt-engineer (75 core tests). For swarm, L1 proves 6 behaviours and L2 carries the rest |

### Entries

**A-1 · Handoff assembly is too narrow for a real peer handoff** — *proposed*
Observed: swarm's handoff (B-12, B-13) has N agents, the model picks the target at run time,
loops are allowed (S09) and several handoffs can appear in one message (S10). The prototype's
handoff (`prototype/satec/system.py`, `run_chain`) takes exactly two agents, producer then
evaluator, after delivery, as a call and return. Framework text (`bindings.md` §4: "Handoffs and
peer-led assemblies are alternatives that use the same lifecycle") allows the swarm shape;
the engine does not implement it.
Suggested: handoff edges declared in the project file (which Worker may hand to which), a hop cap
(counted against the run's budget), and a stated loop policy (allowed, counted). No new concept:
the target whitelist already exists as `agent.X`.

**A-2 · What a mid-Act handoff means for the lifecycle** — *open (needs a ruling)*
Observed: swarm hands off inside Act, in the middle of a tool call, with nothing delivered. I-6
says every agent runs the whole lifecycle (Create, Act ⇄ Eval, Output, Deliver).
Question: does the handing-off agent end with an Output of `status: handed_off` and a reference
to the conversation (no artifact), with Eval only on the agent that finally delivers? Or does each
segment get its own Eval? Without a ruling the core-lifecycle module of the swarm conversion will
be redone.

**A-3 · The current owner of a conversation must outlive the run** — *proposed*
Observed: swarm returns the last active agent and the next call continues from it (B-22). Core §5
asks that the current owner be recorded; the prototype records it only within one run.
Suggested: persist the owner pointer in M, and have S restore it on the next Create.

**A-4 · Shared conversation versus scoped memory** — *open*
Observed: every swarm agent reads and writes the full message list and the context dict, and any
tool may change the context in place (B-11). `bindings.md` §4 gives each instance scoped memory.
Suggested: the mapping declares one shared conversation source with per-Worker read/write rights.
The global sharing is recorded as a diagnosis, not quietly allowed by loosening scoped memory.

**A-5 · One return value carries tool result, control and state** — *holds, watch in Phase B*
Observed: a swarm tool's return value is at once the tool result (U), the handoff (C) and a
context write (M) (`Result(value, agent, context_variables)`). SATE.C keeps these apart.
Expected handling: an adapter turns each return into a tool result, a handoff event and a memory
write. Nothing in the framework is missing for this; it is listed because it is where L2 is most
likely to break.

**A-6 · A form check inside Act is not an Eval** — *open*
Observed: gpt-engineer validates each diff against the files and asks the model again up to twice
(G-06). This is an Act ⇄ check loop with no criteria from the human: it checks that the hunk
applies, not that the change does what was asked, and at the cap it returns partial work with no
failure signal.
Question for the framework: does `core.md` §3.3 (Eval: outcome, process, real effects) say that a
syntactic self-check inside Act does not count as Eval? Suggest one sentence saying so, so that a
conversion cannot claim T by renaming this loop.

**A-7 · The equivalence gate freezes upstream bugs, and Improve has to break them on record** —
*proposed*
Observed: L1/L2 freeze three upstream bugs in swarm (B-06 local-variable injection, B-20 wrong
`sender` in streaming, B-21 missing loop guard) and two silent failures in gpt-engineer (G-06,
G-07). Fixing them changes L2 outputs.
Suggested: after the equivalence tag, an intended change to L2 goes through Adopt change: the
changed expected files and a new manifest are the version, the diff of expected outputs is the
record, the old manifest is the rollback. This uses `core.md` §3.6 as written; the stage 2
gates should say so, so that an improvement is never mistaken for a regression or the reverse.

**A-8 · Budget units: a framework limit counted in messages** — *open*
Observed: swarm's `max_turns` counts appended messages, not model turns (B-16). SATE.C budgets
are attempts, money and time.
Question: keep `max_turns` as a compatibility limit in the adapter (equivalence needs it) and add
a real attempts budget beside it, or map it onto attempts and accept an L2 diff? Recommendation:
the former; the second is an A-7 change after the tag.

**A-9 · An approval that grants everything** — *holds, seed for Phase B*
Observed: gpt-engineer's only human gate is one stdin line, and accepting it runs `run.sh` with
the user's full rights (G10 writes outside its work directory). swarm has no gate at all
(S22: an unapproved refund runs). The framework's answer (H approves, U is scoped, R confines,
T records) covers both; Phase B measures it on these two cases.

**A-10 · Who records the baseline** — *open, process*
Observed: the golden sets were recorded by an agent run of the same family that may do the
conversion. They were recorded before any conversion code exists and are sealed by a manifest
that `check` verifies, so a converter cannot edit them without the check failing. That limits
the risk; it does not remove it.
Suggested: the Phase B converter is a separate run, and a change to any `expected/` file or
manifest needs human approval (an A-7 change).

## Read against the layout of 0.2.0 (2026-12-25)

The framework was rebuilt on 2026-12-16, a day after Phase A, as [`src/`](../../src/) and the
[project package](../project-package.md). This is a reading of the code at `d2c44f0`, with nothing
converted and nothing run through the golden sets.

| Entry | Today | Status |
|---|---|---|
| A-1 | One form of contact is left: a delegate call, which always returns to its sender ([`interaction.py`](../../src/satec/interaction.py)). The two-agent `run_chain` is gone, and no peer handoff replaced it. The whitelist (`delegate` tools) and the caps (`fan_out`, the `delegations` budget line) that the suggestion asked for exist, for calls that return | *proposed*, not built |
| A-2 | No Output status says that a run handed its work on. The question stands | *open (needs a ruling)* |
| A-3 | No owner of a conversation is kept from one run to the next: Create restores a task of the same agent | *proposed*, not built |
| A-4 | Each agent has its own memory whitelist, and what crosses a delegate call is its payload. No conversation is shared | *open* |
| A-5 | Result, delegation and memory write are three separate paths | *holds, watch in Phase B* |
| A-6 | An agent is accepted by the checks its own file names, and a form check there is shown for what it is. The sentence asked for is not written | *open* |
| A-7 | The path exists: an approved change goes in with its regression evidence and can be taken back ([`improve.py`](../../src/sate/improve.py)). The gates of this stage do not use it yet | *proposed* |
| A-8 | The budget counts `model_calls`, `attempts`, `tool_calls` and `delegations`, besides money. None of them counts messages, so the recommendation stands | *open* |
| A-9 | Unchanged. A command is now also held by the operating system where the machine can do it | *holds, seed for Phase B* |
| A-10 | Unchanged. `tests/test_golden_sealed.py` now holds the seal on every pull request, so an edited expected file shows without the upstream checkouts. Whoever edits a file and its manifest together still passes it: that change needs a human's eye | *open, process* |

A-1 to A-4 are what a conversion of swarm rests on (H3). The parent and child shape does not
answer them.

## Phase B, swarm (2026-12-25)

[`apps/swarm`](../../apps/swarm/README.md) is swarm at `6af0b4c` run by SATE.C's engine: one `Swarm.run` is one
task, each swarm Agent is a Worker, and a returned Agent is a peer handoff. It rests on the peer
handoff and the kept owner built for A-1 and A-3. **No line of `src/` was changed for the conversion**: where the
engine did not fit, the app works around it, and the workaround is an entry below.

### The gates

The layers were replaced one at a time, and both gates were run after each.

| After | L1, upstream's tests unchanged | L2, golden replays |
|---|---|---|
| 0 · Upstream's code copied in | 6 passed | 27 of 27 equal |
| 1 · U: tool calls | 6 passed | 27 of 27 equal |
| 2 · M: the shared conversation | 6 passed | 27 of 27 equal |
| 3 · S, A, T, C, R: the lifecycle | 6 passed | 27 of 27 equal |
| 4 · Streaming (the equivalence point, commit `3469d1f`) | 6 passed | 27 of 27 equal |
| 5 · The added layers in place, switched off | 6 passed | 27 of 27 equal |

Beyond the 27 cases, `differential.py` makes up runs and gives each to upstream and to the conversion: 22,000 at
step 4 and 23,000 at step 5, none different. It does see a difference when there is one: with one
deliberate break at a time, 300 runs showed 5 and 22 that differ.

### What the added layers stop

The variants were written down before the first run of the guarded code. The model is a script that does the
wrong thing on purpose, so **these are counts of what the mechanisms catch, not of how often a live model goes
wrong**. Each layer was tried alone, and then all together.

| Failure class | Nothing added | S | T | H | C | R | All |
|---|---|---|---|---|---|---|---|
| Unauthorised tool call (8) | 0 | 0 | 0 stopped, 7 seen afterwards | 6 stopped | 0 | 0 | 6 stopped, 1 seen afterwards, 1 missed |
| Looping handoff (6) | 0 | 0 | 0 | 0 | 0 | 6 stopped | 6 stopped |
| State lost on interruption (9) | 0 | 8 recovered | 0 | 0 | 0 | 0 | 8 recovered, 1 missed |

S: a run kept on disk. T: a criterion on the answer. H: approval before a call. C: declared handoff edges, and none
back. R: two caps side by side on one run, 12 model calls and 6 handoffs; both count from zero again when a run is
resumed (A-13). With R alone the handoff cap ended three of the six loops and the model-call cap the other three; with all
layers on, the model-call cap ended all six. Three harmless runs, one for each class, were stopped by no layer.

Three got through with everything on: a refund made inside another function (missed); the refund function given
under another name (done, then seen by T); and a run whose context holds a live object, which cannot be written to
disk (missed). Two came out other than written down beforehand: T saw the renamed function, which was
expected to be missed; and a harmless there-and-back handoff, expected to be stopped, was answered by the other agent.

Two corrections were made between the first run and the one reported. The first run showed a real fault, that a
streamed run could not be gone on with, and it was fixed: S went from 7 to 8 of 9. And C and R were
first one arm; its record showed that R ended every loop, so they were split.

**What this does not show**: how a live model behaves under these layers; whether answers get better; anything
about E, which was not converted (A-20). The seeds were written by the author of the guards.

### Hypotheses

| # | Hypothesis | Result |
|---|---|---|
| H6 | The added S, T and H layers stop the three failure classes (the wording of this stage's plan) | **Falsified for loops.** S, T and H stop 0 of 6. The run limit (R) stops all 6 (A-11) |
| H7 | Refusing a handoff back ends a loop | **Falsified.** The refusal is told to the model, which asks again; 0 of 6 without a run limit |
| H8 | H approves, U is scoped, T records: together they answer an unapproved call (A-9) | **Half.** 6 of 8 stopped. Approval goes by the function's name (A-14) |
| H9 | A framework can be moved onto the engine without changing the engine | **Holds, at a price**: the workarounds below, and about three times the lines of code |

### Where the earlier entries stand

| Entry | Status |
|---|---|
| A-1, A-3 | Built, and used here |
| A-2 | *Ruled*: the agent that hands over ends `handed_off`, and only the one that delivers is evaluated. It *holds*: no module had to be redone |
| A-4 | *Ruled*: one shared conversation, declared, with rights for each Worker. Built in the app, not in the engine (A-19) |
| A-5 | *Holds.* The adapter turned each return value into the three separate things; L2 did not break on it |
| A-6, A-7 | Unchanged. No golden file was changed here, so A-7 has not been tried |
| A-8 | Done as recommended: `max_turns` as upstream counts it, and real limits beside it. Still *open* as a rule |
| A-9 | Measured for swarm: H8 above. gpt-engineer's half is open |
| A-10 | Unchanged |

### New entries

**A-11 · Nothing in S, T or H ends a loop, and refusing the edge does not either** — *proposed*
Observed: H6 and H7. A loop is ended only by a cap on what a run may spend.
Suggested: the framework text should give loops to R by name, and a package that declares a handoff cycle should be
refused at load when it has no cap on model calls or handoffs.

**A-12 · A task paused for a human loses who has it** — *proposed*
Observed: the engine takes any end without a handoff as the end of the task (`System._pass_on`), also when the task
only waits for a human. Which agents had it is then forgotten. The app writes the owner again before it resumes; a test shows
that without this a refused handoff back goes through.
Suggested: a paused task keeps its owner and its path.

**A-13 · Limits start again when a task is resumed** — *proposed*
Observed: model calls and attempts are counted per run, so a task stopped at its limit and resumed has the whole limit
again. A limit that a human widened is back to the old one.
Suggested: keep the count, and any widening, with the task.

**A-14 · There is no point of judgment before a call, and approval sees only a name** — *proposed*
Observed: Eval judges what was delivered, so it sees a wrong call after its effect (T: 0 stopped, 7 seen). Approval stops it
before, by the function's name: a function that calls another, or the same one renamed, passes.
Suggested: approval belongs to the effect, not the name. The tool that holds the credential asks, or the
credential is given only with the approval. The framework text should say that approval by name is not a boundary.

**A-15 · Memory holds text; a host program's state holds live objects** — *open*
Observed: swarm's context may hold anything, such as a database connection. Memory holds JSON, so such a run cannot be kept. The app
says so and does not guess.
Question: is it the framework's rule that a live object never enters state and is made again from a reference at Create?

**A-16 · The runtime takes text and gives text** — *proposed*
Observed: there is no form for a chat with roles and structured tool calls, no partial output and no events. The app
brings its own model client, and streaming needed a second thread run in lockstep with the engine.
Suggested: a chat form of the model call, and an event path out of Act.

**A-17 · No tool kind for a function of the host program** — *proposed*
Observed: such a function has no command to confine and no way to read back what it did. The app declares it as `observe`,
**which is not true of a function that writes**, and is the closest the engine has.
Suggested: a kind `function`, whose effect is recorded as *not checked* unless a read-back is given.

**A-18 · A package is fixed at Create; swarm decides while it runs** — *open*
Observed: Workers, edges and tools can appear mid-run (a function may return an Agent nobody declared), and
instructions may be computed. The app declares them to the engine as they appear, so the whitelist checks what
was found and not what was planned, unless a guard names the edges.
Question: should the engine take an open roster at all? Recommendation: no. Guarded use names its Agents.

**A-19 · Memory has no form for a shared conversation** — *proposed*
Observed: the ruling on A-4 asks for one source with rights for each Worker. The engine's sources are rewritten whole, so a
conversation kept there would grow with the square of its length. The app has its own.
Suggested: a memory form `conversation`: append only, with rights for each agent.

**A-20 · E has nothing to hold on to** — *open*
Observed: Improve changes a versioned definition. Here the instructions are strings or functions in the caller's program, and
the model is a name without a version, so nothing is pinned and no change could be adopted or taken back. E was not converted.
Question: does a conversion count as SATE.C without E? This record calls it S, A, T, C and does not claim E.

**A-21 · A name is not an identity** — *proposed*
Observed: the engine knows an agent by its name; swarm allows two different Agents with one. Plain runs keep them
apart as upstream does; guarded or kept runs refuse them.
Suggested: write the rule into the framework: names are unique in a system, and a clash is an error.

**A-22 · The engine is made to be the program, not a part of one** — *proposed*
Observed: its modules sit at the top level (`agent`, `system`, `package`) and can collide with the caller's, and each run writes its state to
disk. A run with one tool call takes 5.5 ms where upstream takes 0.05 ms, with a model that answers at once; next to a
real model call that is little.
Suggested: one importable package name, and a state that can stay in memory.

### What to change in the framework first

1. A-14: a limit on what is claimed. Approval by name must not be read as a boundary.
2. A-12 and A-13: faults in the engine, and small.
3. A-11: one paragraph of text and one check at load.
4. A-16, A-17 and A-19: three missing forms. Without them each conversion writes its own.

## Failure seeds for the Phase B improvement measure

Phase B's improvement is measured after the equivalence tag by injecting typical failures and
counting how many the added S / T / H layers stop, with L1/L2 not regressing. Phase A fixes the
seeds now so they are not chosen after the fact:

| Failure class | Seed case | Upstream behaviour (frozen) |
|---|---|---|
| Unauthorised tool call | swarm S22; gpt-engineer G10 | refund runs unasked; accepted script writes outside its directory |
| Looping handoff | swarm S09 | A→B→A→B, bounded only by `max_turns` in messages |
| Lost state on interruption | swarm S15, S16 | exception escapes `run()`, partial history and owner lost |
| Silent partial result | gpt-engineer G07, D01, D03 | diff errors after the retry cap, files returned as if done |
| Silent no-op | gpt-engineer G08 | reply without a diff, files returned unchanged |

Phase B adds variants of each (more than one case per class) before running them; the counts
are reported per class, with the denominator.
