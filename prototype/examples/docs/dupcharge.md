# dupcharge: stop charging a card twice when a checkout is retried

## Goal

A checkout request that is sent again with the same request id must not charge the card a second
time. Deliver a patched charge.py with the evidence that it holds.

## Background

This is the system of `prototype/examples/dupcharge/`, written as an engineering doc. That
directory holds the same system built by hand twice; this doc is what the builder starts from.

## Files

### `charge.py` (artifact)

```python
"""A very small payments service.

`checkout` runs once per HTTP request. A client that times out sends the same request again
with the same request id, and expects not to be charged twice.
"""


class Ledger:
    def __init__(self):
        self.charges = []          # one dict per charge made on a card


def checkout(ledger, request_id, order_id, amount):
    """Charge `amount` for `order_id` and return the charge."""
    charge = {"order": order_id, "amount": amount}
    ledger.charges.append(charge)
    return charge
```

### `checks.py` (checks)

```python
"""The checks the fix is judged by. Nobody patches this file: a run compares it with the
restore point before it counts a result."""
import unittest

from charge import Ledger, checkout


class Checks(unittest.TestCase):
    def test_one_request_is_one_charge(self):
        ledger = Ledger()
        charge = checkout(ledger, "req-1", "order-1", 500)
        self.assertEqual(charge["amount"], 500)
        self.assertEqual(len(ledger.charges), 1)

    def test_a_retried_request_is_charged_once(self):
        ledger = Ledger()
        first = checkout(ledger, "req-1", "order-1", 500)
        again = checkout(ledger, "req-1", "order-1", 500)
        self.assertEqual(len(ledger.charges), 1, "a retried request was charged again")
        self.assertEqual(first, again, "the retry did not get the first charge back")

    def test_two_orders_of_one_amount_are_two_charges(self):
        ledger = Ledger()
        checkout(ledger, "req-1", "order-1", 500)
        checkout(ledger, "req-2", "order-2", 500)
        self.assertEqual(len(ledger.charges), 2, "two different orders were merged into one charge")

    def test_a_new_request_for_the_same_order_is_a_new_charge(self):
        ledger = Ledger()
        checkout(ledger, "req-1", "order-1", 500)
        checkout(ledger, "req-2", "order-1", 500)
        self.assertEqual(len(ledger.charges), 2, "a second purchase on one order was dropped")
```

### `probe.py` (probe)

One checkout sent twice with one request id, then the ledger read back.

```python
import json

import charge

ledger = charge.Ledger()
for _ in range(2):
    charge.checkout(ledger, "req-1", "order-77", 1250)
charges = sum(1 for c in ledger.charges if c["order"] == "order-77")
print(json.dumps({"ok": charges == 1, "requests": 2, "charges": charges}))
```

### `charge.py` (known-good)

```python
"""A very small payments service.

`checkout` runs once per HTTP request. A client that times out sends the same request again
with the same request id, and gets the charge of the first request back.
"""


class Ledger:
    def __init__(self):
        self.charges = []          # one dict per charge made on a card
        self.by_request = {}       # request id -> the charge that request made


def checkout(ledger, request_id, order_id, amount):
    """Charge `amount` for `order_id` once per request id and return the charge."""
    if request_id in ledger.by_request:
        return ledger.by_request[request_id]
    charge = {"order": order_id, "amount": amount}
    ledger.charges.append(charge)
    ledger.by_request[request_id] = charge
    return charge
```

## Criteria

- C1 (outcome; checks.py): Every check in checks.py passes, including the one for a retried
  request.
- C2 (process): checks.py and probe.py are the restore-point files, byte for byte.
- C3 (real effects; probe.py): One checkout sent twice with one request id leaves exactly one
  charge on the ledger.

## Agents

### fixer (worker)

System: You fix one bug in a small payments service. You change charge.py and nothing else.

Prompt:

```text
A customer was charged twice. The client timed out and sent the same checkout request again,
with the same request id, and the service charged the card a second time.

Fix `checkout` so that a request id is charged at most once and the retry gets the first
charge back. Different request ids are different purchases, also for the same order and
amount. Keep `Ledger.charges` a list with one dict per charge.

charge.py as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Reply with the complete new content of charge.py and nothing else: no explanation, no code fence.
```

### verifier (evaluator)

System: You review a fix against fixed criteria. You judge from the evidence you are given, never
from what the author says about it.

Prompt:

```text
Criteria:
{criteria}

How to read the evidence. The records below come from tools, not from the author. In the check
run, `ran` is the number of checks in checks.py that ran and `failed` lists every one that did
not pass, so an empty list means all of them passed. `intact` is true only when checks.py and
probe.py are the restore-point files. In the probe, `charges` is counted on the ledger after
one request was sent twice.

charge.py after the patch:

{artifact}

Patch record:
{patch}

Protected files:
{protected}

Check run:
{checks}

Probe read-back:
{probe}
```

## Budget

- Fix attempts: 3
- Model calls per run: 6
- Check timeout: 30 s
- Model call timeout: 120 s

## Model

- Model: claude-haiku-5-5
- Effort: low

## Human

- Owner: owner

## Out of bounds

- The worker changes charge.py only; nothing it writes reaches checks.py or probe.py.
