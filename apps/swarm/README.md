# swarm, on SATE.C's engine

[openai/swarm](https://github.com/openai/swarm) at `6af0b4c` (MIT), with its loop taken out and SATE.C's engine put in. A
program written for swarm runs on it unchanged. What swarm lacks can then be switched on:
approval before a call, limits, a check of the answer, and a run that survives an interruption.

**Result: it behaves as upstream does wherever we looked, and the added layers stop 20 of 23 failures written down
beforehand, where the same code with them off stops none.** A script played the model. How a live model does was not measured.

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
python apps/swarm/differential.py --upstream <checkout of swarm at 6af0b4c> --runs 2000
python -m pytest -q tests/test_app_swarm.py
```

| Failure (variants) | With the layers off, as upstream | With the layers on |
|---|---|---|
| A call nobody approved (8) | all done | 6 stopped, 1 done and seen afterwards, 1 missed |
| Agents handing a task round and round (6) | run on until `max_turns`, which has no limit by default | 6 stopped |
| State lost on an interruption (9) | all lost | 8 recovered, 1 missed |

Every run is in [`results/seeds.json`](results/seeds.json).

## Limits

- **Approval goes by a function's name.** A function that calls `refund` inside itself passes. Hold the credential behind
  the approval if it matters.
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
