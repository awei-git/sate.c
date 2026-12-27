# SATE.C architecture check record

Stage 2 converts two older agent frameworks into SATE.C form. The conversion doubles as a test
of the framework: every place where SATE.C is awkward, wrong or silent goes here, whether or not
the conversion succeeds. This record is the main product of stage 2.

Entries are numbered A-n and never renumbered. Each says what was observed, what it means for
the framework, and what change is suggested. Status is one of: *open* (needs a ruling),
*proposed* (a change is suggested), *holds* (the framework survived the test).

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

## Phase B, Reflexion (2026-12-26)

Converted: upstream at `218cf0e`, its programming strategies, question agents and household trials, as [`apps/reflexion`](../../apps/reflexion/README.md).
Nothing in [`src/`](../../src/) was changed for it. Numbers start at A-29 and H14 because the records of two other
conversions use those before.

### The gates

| Gate | What was run | Result |
|---|---|---|
| L1 | Upstream has no test that can run. The sealed baseline stands in for them: five recorded arms, item by item | 161, 408, 1,012, 4,580 and 4,773 requests, each the same words in the same order; the same result for every item |
| L2 | The golden set, recorded from upstream | 54 of 54 equal, seal intact |
| L3 | Both again after each module: programming, questions, household; and with the guard built in and off | Equal each time ([record](../../apps/reflexion/results/layers.md)) |

They were run by hand on macOS with Python 3.10. **CI does not run them.** Seven breaks put into the loops were all seen by the golden set.

### The improvement

24 variants of the failures, and what each layer was expected to prevent, were committed before the guard was written. A script plays the model.

| Failure class | Variants | As converted | S keep | T check | H approve | B box | R limits | All |
|---|---|---|---|---|---|---|---|---|
| Unauthorised action | 8 | 0 | 0 | 0 | 6 | 7 | 0 | 8 |
| Loops and repeats | 5 | 0 | 0 | 0 | 0 | 1 | 3 | 5 |
| Lost state on interruption | 6 | 0 | 6 | 0 | 0 | 0 | 0 | 6 |
| Accepted on nothing | 5 | 0 | 0 | 4 | 0 | 0 | 0 | 4 |

**S, T and H alone prevent 16 of 24. No loop is among them.** Loops are ended by limits, and these are the values that ended them: `repeats` 3, at the 4th
time of the same code or action, both after 8 requests; `requests` 12, at request 13, also when the item was
killed twice on the way (with `keep`; without it the count starts again). Code that never ends fails its test at upstream's own 5 s; the box is what ends the process.

**The baseline, with the guard on.** Without `repeats` all five arms come out the same, item by item: 132, 129 and 133 of 161 items, 44 and 48 of 100 questions. With `repeats: 3`:

| Arm | Solved | Requests | It fired |
|---|---|---|---|
| simple | 132 → 132 | 161 → 161 | 0 times |
| reflexion, 2 rounds | 129 → 129 | 408 → 408 | 0 |
| reflexion, 10 rounds | 133 → 133 (one lost, one gained) | 1,012 → 638 | 37, after 8 to 18 requests |
| ReAct | 44 → 44 | 4,580 → 4,539 | 14, after 8 to 12 |
| ReAct with reflections | 48 → 47 | 4,773 → 4,800 | 6 |

So `repeats` is a regression of one question in the last arm. It stays an option, off by default like the rest, and is not recommended for question agents. `requests` was 24
here: a good item needs up to 20.

**What this does not show**: how a live model behaves under these layers, or that the work gets better. 171 of the requests in the last arm had no recorded
reply and were answered by the baseline's model on the day; everything else was the recording.

### Hypotheses

The expected result of every variant was written down first. These sentences were put into words after the runs.

| # | Hypothesis | Result |
|---|---|---|
| H14 | Reflexion's inner loop (judge, say why, try again) is the engine's own loop of Act and Eval | **Holds.** The coder is a part whose failed check sends it round again with what the tests said. 10,934 requests came out the same |
| H15 | S, T and H prevent the failure classes named for this stage | **Falsified for loops**, 0 of 5, as with the conversions before. Only a limit or a box ended one |
| H16 | Approval stops generated code that reaches out | **Half.** 6 of 8. It reads names, and an allowed module holds others. The operating system held 7, and the two together 8 |
| H17 | A limit on repeats costs nothing, because a repeated try is a lost one | **Falsified.** One item was solved at its tenth try, after several same ones; and one question was lost |
| H18 | The engine's own budget can be the limit | **Half.** It counts and stops, but two of its habits had to be worked around (A-29, A-30) and it does not live through a restart (A-31) |

### New entries

**A-29 · A limit for something the package has no line for is dropped without a word** — *proposed*
Observed: `System.run(budget={"model_calls": 2})` on a system whose budget has no `model_calls` line runs with no limit. The first version of
this guard had a cap that never fired; a failure variant showed it, not an error. A test here holds what the engine does today.
Suggested: refuse the run. A limit that is asked for and cannot be kept is the worst of the three outcomes.

**A-30 · With no model calls left, a part that asks no model gets no work** — *proposed*
Observed: once `model_calls` is spent, the engine sends no assignment, also not to the grader, which only runs a test. The code the last request paid
for would never be judged. The app counts on a line of its own.
Suggested: a limit stops what spends it. An assignment to a part without a model is not spending.

**A-31 · The ledger starts from nothing at every run** — *proposed*
Observed: a limit of 12 over three starts lets 30 requests through unless the caller carries the count. BabyAGI and swarm needed the same, and the record of swarm's conversion says so under A-13.
Suggested: a restored task brings its spending with it.

**A-32 · No verdict says "failed, and over"** — *proposed*
Observed: a check that fails asks for another attempt while there is one. Upstream ends an item when its own tests pass and the hidden one fails. The
app's further attempts do nothing until they are used up. The reverse is missing too: an unsure verdict stops at once and cannot ask for another attempt.
Suggested: a verdict carries what should follow: again, stop, or ask.

**A-33 · A lifecycle has one loop, and this work needs two** — *open*
Observed: "the reply held no code" and "the code failed its test" are both reasons to go round again, with limits and feedback of their own. Eval has one. The app
asks again for a readable reply inside Act, where no record shows it.
Question: is an unreadable reply Act's business or Eval's? Recommendation: Act's, with a count on the record.

**A-34 · What was learned from a failed run has no place in the engine** — *open*
Observed: Reflexion's idea is a sentence carried from one run to the next. Within an item it is feedback. Between two trials at a question it
belongs to neither run, and the caller holds it. E holds changes to the agent, with approval, and this is not one.
Question: is it Memory with a lifetime of one task? Recommendation: yes: written by Eval, read by the next Create, gone when the task is closed.

**A-35 · An accepted result clears what was kept before anybody has written it down** — *proposed*
Observed: the restore point goes when the Output is accepted. The row in the log comes after. A kill between the two loses a paid item, so the app keeps
a journal of its own and drops it after the row.
Suggested: the caller confirms that it has the Output, and the restore point goes then.

**A-36 · A refused tool is an ordinary error to the code that asked** — *proposed*
Observed: `Blocked` is an exception like any other. Upstream wraps its search in `except Exception` and would tell the model "could not find that page". The app turns it into
an exit no handler catches.
Suggested: a refusal ends the attempt in the engine, whatever the tool's caller catches.

**A-37 · One act that yields several candidates, and a step of a simulated world** — *open*
Observed: the tree search writes several codes and judges each. An Act delivers one candidate, so the search is the orchestrator's code and its candidates are
not on record as such. A move in a household game is neither `observe` nor `act`: it changes a world that is thrown away.
Recommendation: leave both until a second case needs them.

**What fitted as it was**: the loop of a part and its checks (H14); the whitelist of tools; `Runtime.launch` with `Limits`, which became the box without a change; a
separate grader, so that what the hidden test says cannot reach a prompt. **Met again**: the cost of an assignment grows with the run's log, and an exception becomes text on its way up.

### What to change in the framework first

1. A-29: silent, and it takes away a protection somebody asked for.
2. A-31: three conversions out of three had to write it themselves.
3. A-30, then A-32: small, and each made the app do something that looks odd to a reader.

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
