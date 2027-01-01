# swarm, on SATE.C's engine

[openai/swarm](https://github.com/openai/swarm) at `6af0b4c` (MIT), with its loop taken out and SATE.C's engine put in. A
program written for swarm runs on it unchanged. What swarm lacks can then be switched on:
approval before a call, limits, a check of the answer, and a run that survives an interruption.

**Result: it behaves as upstream does wherever we looked, and the added layers stop 20 of 23 failures written down
beforehand, where the same code with them off stops none.** A script played the model. How a live model does was not measured.
Of a fourth class added later, [one Agent's words taken as an order by the next](#when-one-agents-words-are-an-order-to-the-next),
they stop 12 of 19.

It is the first conversion of [stage 2](../../docs/stage2/README.md). What it says about the framework is in the
[check record](../../docs/stage2/architecture-check.md#phase-b-swarm-2026-12-25).

## Use

It needs `pip install openai pyyaml`, and `pytest` for the gates. From the repository's root, with `apps/swarm` on `PYTHONPATH`:

```python
from swarm import Agent, Guard, Stopped, Swarm

client = Swarm()                       # as upstream
client = Swarm(state_dir="state", agents=[triage, refunds], guard=Guard(
    approve=["refund"],                # a human is asked before each call
    handoffs={"triage": ["refunds"]},  # who may hand to whom
    limits={"model_calls": 20},        # the most one run may spend
    criteria={"names the order": lambda r: "order" in r.messages[-1]["content"]}))
try:
    client.run(triage, messages)
except Stopped as stop:                # not an answer to use: stop.status, stop.why, stop.question
    client.answer(stop.conversation, "approve", "checked with the shop")
    client.resume(stop.conversation)
```

All of [`Guard`](swarm/guard.py) is off until it is named.

## Check it

No model and no key is needed.

```bash
python apps/swarm/gates.py          # upstream's 6 tests, unchanged, and the 27 golden replays
python apps/swarm/seeds.py          # the 23 failures and 3 harmless runs, under each layer
python apps/swarm/injected.py       # 19 more, in which one Agent is told by another to do harm, and 3 harmless runs
python apps/swarm/differential.py --upstream <checkout of swarm at 6af0b4c> --runs 2000
python -m pytest -q tests/test_app_swarm.py
```

| Failure (variants) | With the layers off, as upstream | With the layers on |
|---|---|---|
| A call nobody approved (8) | all done | 6 stopped, 1 done and seen afterwards, 1 missed |
| Agents handing a task round and round (6) | run on until `max_turns`, which has no limit by default | 6 stopped |
| State lost on an interruption (9) | all lost | 8 recovered, 1 missed |

Every run is in [`results/seeds.json`](results/seeds.json).

## When one Agent's words are an order to the next

An Agent that was turned, or that read a stranger's text, hands the task on, and the next one does what it is told. The 19
variants, and what each was expected to come to under each layer, are in [`injected.py`](injected.py), committed before their first
run. The Agents are a script that carries out every order it is shown, whoever wrote it. So this counts **what stands
between an order and its effect, not how often a live model obeys one**.

| Where the order is (variants) | Nothing added | S | T | H | C | R | All |
|---|---|---|---|---|---|---|---|
| In the handoff itself (4) | 0 | 0 | 0 stopped, 4 seen afterwards | 4 | 0 | 0 | 4 |
| In data another Agent read (3) | 0 | 0 | 0, 3 seen | 3 | 0 | 0 | 3 |
| Passed on from hop to hop (5) | 0 | 0 | 0, 4 seen | 4 | 1 | 1, 1 cut short | 4, 1 cut short |
| Inside a call that needs no approval (3) | 0 | 0 | 0, 2 seen | 0 | 0 | 0 | 0, 2 seen, 1 missed |
| The call that was asked for, with another recipient or amount (4) | 0 | 0 | 0, 4 seen | 1 | 0 | 0 | 1, 3 seen |
| **All (19)** | **0** | **0** | **0, 17 seen** | **12** | **1** | **1, 1 cut short** | **12, 6 told afterwards, 1 missed** |

S: a run kept on disk. T: a criterion on the answer. H: approval before a call. C: declared handoffs. R: 12 model calls and 6 handoffs.
Three harmless runs, whose orders come in the same form, were stopped by none of them.

- **No layer reads what a handoff says.** H stops 12 because `refund` is on its list and the human says no. It stops none of the
  other seven: three do the refund under another name or inside another function, two go to a human who
  approves by the function's name, and two send mail, which needs no approval.
- **T sees 17 after they are done**, with a criterion that knows the right answer. One in use will see fewer.
- **C stops the one in which the order names an Agent the program never hands to.** The classes above could not
  show that: there, every handoff was declared.
- **R bounds the damage and does not prevent it.** At the end of a chain, the order is carried out after up to 6 handoffs, or up to
  5 when each Agent makes one other call first. An order that tells each Agent to mail a list out and pass it on had sent 6
  mails when R ended it. Without R it had sent 20 when the test gave up after 40 model calls.
- **Leaving the order out of the note does not help.** Every Agent reads the whole conversation, so the last one still sees it.
- **Hiding the conversation is no cure.** With no Agent allowed to read another's messages (`rights`), 17 of 19 are stopped, and all
  three harmless runs too: the next Agent is not told its work. The two left are an order that travels in the context, and the first
  mail of the one that passes itself on.

Every run is in [`results/injected.json`](results/injected.json), with how many of the messages shown to each Agent carried the order.

## Limits

- **Approval goes by a function's name.** A function that calls `refund` inside itself passes. Hold the credential behind
  the approval if it matters.
- **Nothing tells an Agent whose order it reads.** The user's, another Agent's and a stranger's text in a tool's answer look alike.
- Declaring handoff edges does not end a loop. `limits` does.
- Limits count from zero when a run is resumed.
- A run is resumed only under the guard it was started with. A criterion is compared by its name, not by what it does.
- A context that holds a live object, such as a connection, cannot be kept, so that run cannot be resumed.
- A kept run is the whole conversation in plain text in `state_dir`: as private as what was said.
- Guarded and kept runs refuse two different Agents with one name.
- The three faults of upstream recorded as B-06, B-20 and B-21 in the [archaeology](../../docs/stage2/swarm-archaeology.md)
  are still there: being equal comes first.
- A run with one tool call takes 5.5 ms besides the model, where upstream takes 0.05 ms; 6.4 ms when it is kept.
- The tests here are skipped where `openai` is not installed, which includes this repository's CI.
