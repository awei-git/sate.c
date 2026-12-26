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
