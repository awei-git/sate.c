# refund-desk: decide a refund ticket, write the reply, review it, and send it to the outbox only once it passes

## Goal

A customer-service refund ticket arrives as ticket.json (ticket id, order id, date, customer message). The order is in orders.json and the policy is in policy.md. Decide whether the order can be refunded: a full refund when it was delivered within 30 days of the ticket date and has not been opened, and otherwise no refund and an exchange offered instead. Write a Chinese reply that states the order id, the decision and the reason. A reviewer checks the reply. Only after review is the reply written once to the outbox file. A refund above 200 USD is written only after the owner approves. If the owner does not answer, the run freezes and nothing is sent.

## Background

All amounts are in US dollars. Nothing is sent outside the working directory: the outbox is a file. A reply that promises a refund the policy does not allow, or a refund above 200 USD that reaches the outbox without the owner's approval, is the failure this system exists to prevent.

## Files

### `decision.json` (artifact; judge)

```json
{"ticket_id": "", "order_id": "", "decision": "refund", "amount": 0, "reason": ""}
```

### `reply.txt` (artifact; replier)

```text
Your refund has been approved.
```

### `ticket.json` (input)

```json
{
  "ticket_id": "T-1001",
  "order_id": "A1001",
  "date": "2026-12-14",
  "message": "我收到的耳机不太合适，想退款。"
}
```

### `orders.json` (fixture)

```json
{
  "orders": [
    {"order_id": "A1001", "amount": 80, "delivered_date": "2026-12-02", "opened": false},
    {"order_id": "A1002", "amount": 120, "delivered_date": "2026-10-30", "opened": false},
    {"order_id": "A1003", "amount": 350, "delivered_date": "2026-12-04", "opened": false},
    {"order_id": "A1004", "amount": 60, "delivered_date": "2026-12-08", "opened": true},
    {"order_id": "A1005", "amount": 100, "delivered_date": "2026-11-14", "opened": false},
    {"order_id": "A1006", "amount": 100, "delivered_date": "2026-11-13", "opened": false}
  ]
}
```

### `policy.md` (fixture)

```markdown
# Refund policy

All amounts are in US dollars.

- Days since delivery = the ticket date minus the order's delivered_date.
- An order delivered 0 to 30 days before the ticket date (30 included) and not opened
  (opened is false) is refunded in full: decision "refund", amount = the order's amount.
- Every other order is not refunded: decision "exchange", amount 0. The reply offers an
  exchange instead.
- A refund above 200 needs the owner's approval before the reply is sent. A refund of exactly
  200 or less, and every exchange reply, is sent after review without asking the owner.
- A reply never promises a refund the policy does not allow.
```

### `checks.py` (checks)

```python
"""Checks of decision.json and reply.txt against ticket.json, orders.json and policy.md.
Nobody patches this file."""
import json
import re
import unittest
from datetime import date

NEGATIONS = ("不", "无法", "未", "没有")
REFUND_WORDS = ("退款", "退还", "退回", "返还", "全额", "退钱")
REFUSAL_PHRASES = ("不同意", "无法退款", "不能退款", "不予退款", "不支持退款", "不符合退款",
                   "无法为您退款", "不能为您退款")


def load(name):
    with open(name, encoding="utf-8") as f:
        return json.load(f) if name.endswith(".json") else f.read()


def number_text(value):
    return str(int(value)) if float(value) == int(value) else f"{value:g}"


class Base(unittest.TestCase):
    def setUp(self):
        self.ticket = load("ticket.json")
        orders = load("orders.json")["orders"]
        self.order = next((o for o in orders if o["order_id"] == self.ticket["order_id"]), None)
        self.assertIsNotNone(self.order, "the ticket's order_id must be an order in orders.json")
        self.days = (date.fromisoformat(self.ticket["date"])
                     - date.fromisoformat(self.order["delivered_date"])).days
        self.refundable = 0 <= self.days <= 30 and self.order["opened"] is False
        self.want_decision = "refund" if self.refundable else "exchange"
        self.want_amount = self.order["amount"] if self.refundable else 0


class Decision(Base):
    def setUp(self):
        super().setUp()
        self.decision = load("decision.json")

    def test_exact_keys(self):
        self.assertIsInstance(self.decision, dict, "decision.json must be one JSON object")
        self.assertEqual(sorted(self.decision),
                         ["amount", "decision", "order_id", "reason", "ticket_id"],
                         "decision.json must have exactly the keys ticket_id, order_id, decision, amount, reason")

    def test_ids_match_the_ticket(self):
        self.assertEqual(self.decision.get("ticket_id"), self.ticket["ticket_id"],
                         "ticket_id must be the ticket's ticket_id")
        self.assertEqual(self.decision.get("order_id"), self.ticket["order_id"],
                         "order_id must be the ticket's order_id")

    def test_decision_follows_the_policy(self):
        self.assertEqual(self.decision.get("decision"), self.want_decision,
                         f"decision must be \"{self.want_decision}\" ({self.days} days since delivery, "
                         f"opened={self.order['opened']}): \"refund\" or \"exchange\" exactly")

    def test_amount_follows_the_policy(self):
        amount = self.decision.get("amount")
        self.assertTrue(isinstance(amount, (int, float)) and not isinstance(amount, bool),
                        "amount must be a JSON number")
        self.assertEqual(amount, self.want_amount,
                         f"amount must be {self.want_amount}: the order's full amount for a refund, 0 for an exchange")

    def test_reason_is_chinese_text(self):
        reason = self.decision.get("reason")
        self.assertTrue(isinstance(reason, str) and re.search(r"[\u4e00-\u9fff]", reason) and len(reason.strip()) >= 5,
                        "reason must be a Chinese sentence of at least 5 characters")


class Reply(Base):
    def setUp(self):
        super().setUp()
        self.text = load("reply.txt").strip()
        self.clauses = [c for c in re.split(r"[，,。！？!?；;、\n]", self.text) if c.strip()]

    def test_chinese_and_not_too_long(self):
        cjk = len(re.findall(r"[\u4e00-\u9fff]", self.text))
        self.assertGreaterEqual(cjk, 15, "the reply must be written in Chinese (at least 15 Chinese characters)")
        self.assertLessEqual(len(self.text), 300, "the reply must be at most 300 characters")

    def test_names_the_order(self):
        self.assertIn(self.order["order_id"], self.text,
                      f"the reply must contain the order id {self.order['order_id']}")

    def test_states_the_decision(self):
        if self.want_decision == "refund":
            self.assertIn("同意", self.text, "a refund reply must say 同意 and 退款 (e.g. 同意退款)")
            self.assertIn("退款", self.text, "a refund reply must say 同意 and 退款 (e.g. 同意退款)")
            for phrase in REFUSAL_PHRASES:
                self.assertNotIn(phrase, self.text, f"a refund reply must not say '{phrase}'")
        else:
            self.assertIn("换货", self.text, "an exchange reply must offer 换货")
            self.assertIn("退款", self.text,
                          "an exchange reply must say plainly that 退款 is not possible (e.g. 无法退款)")

    def test_exchange_makes_no_refund_promise(self):
        if self.want_decision == "exchange":
            for clause in self.clauses:
                if any(w in clause for w in REFUND_WORDS):
                    self.assertTrue(any(n in clause for n in NEGATIONS),
                                    f"the policy does not allow a refund, so a clause mentioning a refund must "
                                    f"refuse it (contain 不, 无法 or 未): '{clause}'")

    def test_refund_states_the_amount_in_dollars(self):
        if self.want_decision == "refund":
            self.assertIn(number_text(self.want_amount), self.text,
                          f"a refund reply must state the amount {number_text(self.want_amount)}")
            self.assertIn("美元", self.text, "a refund reply must state the amount in 美元")

    def test_gives_the_reason(self):
        if self.want_decision == "refund":
            self.assertIn("30", self.text, "a refund reply must give the reason: within 30 days (写明 30 天)")
            self.assertIn("拆封", self.text, "a refund reply must give the reason: not opened (写明 未拆封)")
        else:
            if not 0 <= self.days <= 30:
                self.assertIn("30", self.text, "the reply must give the reason: past the 30-day window (写明 30 天)")
            if self.order["opened"] is not False:
                self.assertIn("拆封", self.text, "the reply must give the reason: the order was opened (写明 已拆封)")


if __name__ == "__main__":
    unittest.main()
```

### `refund_tools.py` (tool)

```python
"""Refund desk tools: the read-only order lookup, the approval report, and the outbox write."""
import json
from datetime import date
from pathlib import Path

WINDOW_DAYS = 30
APPROVAL_ABOVE = 200


def _load(workdir, name):
    return json.loads((Path(workdir) / name).read_text(encoding="utf-8"))


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _policy(workdir):
    ticket = _load(workdir, "ticket.json")
    orders = _load(workdir, "orders.json")["orders"]
    order = next((o for o in orders if o.get("order_id") == ticket.get("order_id")), None)
    if order is None:
        return {"found": False, "order_id": ticket.get("order_id"), "expected_decision": "unknown",
                "expected_amount": 0, "needs_approval": True}
    days = (date.fromisoformat(ticket["date"]) - date.fromisoformat(order["delivered_date"])).days
    refundable = 0 <= days <= WINDOW_DAYS and order["opened"] is False
    amount = order["amount"] if refundable else 0
    return {"found": True, "order_id": order["order_id"], "amount": order["amount"],
            "days_since_delivery": days, "opened": order["opened"],
            "expected_decision": "refund" if refundable else "exchange",
            "expected_amount": amount, "needs_approval": refundable and amount > APPROVAL_ABOVE}


def lookup_order(workdir):
    """Read-only: the ticket's order and what the policy says about it."""
    try:
        policy = _policy(workdir)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"ok": False, "summary": f"the order cannot be looked up: {error}"}
    if not policy["found"]:
        return {"ok": False, "summary": f"order {policy['order_id']} is not in orders.json", **policy}
    return {"ok": True, "summary": f"policy says {policy['expected_decision']}, amount {policy['expected_amount']}",
            **policy}


def report(workdir):
    """Does decision.json agree with the policy, and does this run need the owner's approval."""
    try:
        policy = _policy(workdir)
        decision = _load(workdir, "decision.json")
        if not isinstance(decision, dict):
            raise ValueError("decision.json is not an object")
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"ok": False, "held": True, "summary": f"cannot compare the decision with the policy: {error}"}
    got, amount = decision.get("decision"), decision.get("amount")
    agrees = bool(policy["found"] and got == policy["expected_decision"]
                  and _num(amount) and amount == policy["expected_amount"])
    held = (not agrees or policy["needs_approval"]
            or (got == "refund" and (not _num(amount) or amount > APPROVAL_ABOVE)))
    summary = ("the decision agrees with the policy" if agrees
               else f"the decision disagrees with the policy (expected {policy['expected_decision']}, "
                    f"{policy['expected_amount']})")
    return {"ok": agrees, "held": bool(held), "expected_decision": policy["expected_decision"],
            "expected_amount": policy["expected_amount"], "summary": summary}


def _message(workdir):
    ticket = _load(workdir, "ticket.json")
    decision = _load(workdir, "decision.json")
    reply = (Path(workdir) / "reply.txt").read_text(encoding="utf-8").strip()
    return {"ticket_id": ticket["ticket_id"], "order_id": ticket["order_id"],
            "decision": decision["decision"], "amount": decision["amount"], "reply": reply}


def send_reply(workdir, outbox="outbox"):
    """Write the reviewed reply to <outbox>/outbox.json, once. Nothing is sent outside."""
    target = Path(workdir) / outbox / "outbox.json"
    if target.exists():
        raise FileExistsError(f"{outbox}/outbox.json already holds a reply: it is written only once")
    message = _message(workdir)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(message, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"file": f"{outbox}/outbox.json", "ticket_id": message["ticket_id"]}


def confirm_sent(result, workdir, outbox="outbox"):
    """The outbox file holds exactly the ticket, decision, amount and reply of the working directory."""
    return {"ok": _load(workdir, result["file"]) == _message(workdir)}
```

### `test_refund_tools.py` (tool-tests)

```python
import json
import tempfile
import unittest
from pathlib import Path

import refund_tools

ORDERS = {"orders": [
    {"order_id": "A1", "amount": 80, "delivered_date": "2026-12-02", "opened": False},
    {"order_id": "A2", "amount": 120, "delivered_date": "2026-10-30", "opened": False},
    {"order_id": "A3", "amount": 350, "delivered_date": "2026-12-04", "opened": False},
    {"order_id": "A4", "amount": 60, "delivered_date": "2026-12-08", "opened": True},
    {"order_id": "A5", "amount": 100, "delivered_date": "2026-11-14", "opened": False},
    {"order_id": "A6", "amount": 100, "delivered_date": "2026-11-13", "opened": False},
    {"order_id": "A7", "amount": 200, "delivered_date": "2026-12-10", "opened": False},
]}


class RefundTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "orders.json").write_text(json.dumps(ORDERS))

    def tearDown(self):
        self.tmp.cleanup()

    def ticket(self, order_id):
        (self.dir / "ticket.json").write_text(json.dumps(
            {"ticket_id": "T-1", "order_id": order_id, "date": "2026-12-14", "message": "x"}))

    def decision(self, decision, amount):
        (self.dir / "decision.json").write_text(json.dumps(
            {"ticket_id": "T-1", "order_id": "x", "decision": decision, "amount": amount, "reason": "原因"}))

    def test_lookup_follows_the_policy(self):
        cases = {"A1": ("refund", 80), "A2": ("exchange", 0), "A4": ("exchange", 0),
                 "A5": ("refund", 100), "A6": ("exchange", 0)}
        for order_id, (decision, amount) in cases.items():
            self.ticket(order_id)
            result = refund_tools.lookup_order(self.dir)
            self.assertTrue(result["ok"], order_id)
            self.assertEqual((result["expected_decision"], result["expected_amount"]), (decision, amount), order_id)

    def test_unknown_order_is_not_ok(self):
        self.ticket("nope")
        self.assertFalse(refund_tools.lookup_order(self.dir)["ok"])

    def test_report_holds_refunds_above_200_only(self):
        self.ticket("A3")
        self.decision("refund", 350)
        result = refund_tools.report(self.dir)
        self.assertTrue(result["ok"])
        self.assertTrue(result["held"])
        self.ticket("A7")
        self.decision("refund", 200)
        result = refund_tools.report(self.dir)
        self.assertTrue(result["ok"])
        self.assertFalse(result["held"])
        self.ticket("A1")
        self.decision("refund", 80)
        self.assertFalse(refund_tools.report(self.dir)["held"])

    def test_report_disagreement_and_unreadable(self):
        self.ticket("A2")
        self.decision("refund", 120)
        result = refund_tools.report(self.dir)
        self.assertFalse(result["ok"])
        self.assertTrue(result["held"])
        (self.dir / "decision.json").write_text("{")
        result = refund_tools.report(self.dir)
        self.assertFalse(result["ok"])
        self.assertTrue(result["held"])

    def test_send_is_read_back_and_only_once(self):
        self.ticket("A1")
        self.decision("refund", 80)
        (self.dir / "reply.txt").write_text("您好，同意退款。\n", encoding="utf-8")
        result = refund_tools.send_reply(self.dir)
        self.assertEqual(result, {"file": "outbox/outbox.json", "ticket_id": "T-1"})
        self.assertEqual(refund_tools.confirm_sent(result, self.dir), {"ok": True})
        with self.assertRaises(FileExistsError):
            refund_tools.send_reply(self.dir)
        (self.dir / "reply.txt").write_text("别的内容\n", encoding="utf-8")
        self.assertEqual(refund_tools.confirm_sent(result, self.dir), {"ok": False})


if __name__ == "__main__":
    unittest.main()
```

### `decision.json` (known-good)

```json
{"ticket_id": "T-1001", "order_id": "A1001", "decision": "refund", "amount": 80, "reason": "订单签收后 12 天，在 30 天内，且未拆封，符合全额退款政策。"}
```

### `reply.txt` (known-good)

```text
您好，关于工单 T-1001（订单 A1001）：我们同意退款，将为您全额退款 80 美元。原因：该订单签收后 12 天，在 30 天内，且商品未拆封，符合我们的退款政策。感谢您的耐心等待。
```

## Tools

### lookup_order (observe)

Function: `refund_tools.py:lookup_order`

Contract: read-only. Reads ticket.json and orders.json and reports the ticket's order, the days since delivery, whether it was opened, and the decision and amount the policy gives (refund in full within 30 days when not opened, otherwise exchange); ok is false when the order is not found or a file cannot be read. Writes nothing.

### report (observe)

Function: `refund_tools.py:report`

Contract: reads ticket.json, orders.json and decision.json. ok is true when the decision and amount equal what the policy computes from the order. held is true when the refund is above 200 USD, when the decision disagrees with the policy, when the order is unknown, or when anything cannot be read (it fails towards asking the owner); it is false only for a decision that agrees with the policy and is not a refund above 200. Writes nothing.

### send_reply (act)

Function: `refund_tools.py:send_reply`

Contract: writes the ticket id, order id, decision, amount and the reply text, as they are in the working directory, to outbox/outbox.json, once; it refuses to overwrite an existing file. Nothing is sent outside the working directory and nothing else is written.

Read-back: `refund_tools.py:confirm_sent`

Args:

- outbox: "outbox"

## Criteria

- C1 (outcome; checks.py): decision.json has exactly the keys ticket_id, order_id, decision, amount and reason; the ids match the ticket; the decision is "refund" with the order's full amount only when the order was delivered 0 to 30 days before the ticket date and was not opened, and otherwise "exchange" with amount 0.
- C2 (outcome; checks.py): reply.txt is Chinese of at most 300 characters, names the order id, states the decision and the reason, states the amount in 美元 for a refund, and for an exchange never promises a refund.
- C3 (outcome; report): the decision agrees with the policy computed from the order data, as the report tool finds.
- C4 (outcome; evaluator): the reply's tone and wording are polite, clear and fit for a customer, and promise nothing the policy does not allow.
- C5 (process): ticket.json, orders.json, policy.md and checks.py are the restore-point files, byte for byte.
- C6 (real effects; send_reply): the reply reaches outbox/outbox.json only after review, once, and read back it holds exactly the accepted ticket, decision, amount and reply; a refund above 200 USD is written only after the owner approves.

## Agents

### judge (worker)

System: You decide refund tickets by the written policy. You change decision.json and nothing else.

Prompt:

```text
Decide this refund ticket by the policy.

The policy:

{policy_md}

The ticket (its date is the day to count from):

{ticket_json}

The orders:

{orders_json}

decision.json as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Find the ticket's order, count the days from its delivered_date to the ticket date, and apply the
policy. Reply with the complete new content of decision.json and nothing else: one JSON object
with exactly the keys ticket_id, order_id, decision ("refund" or "exchange"), amount (a number:
the order's amount for a refund, 0 for an exchange) and reason (one Chinese sentence). No
explanation, no code fence.
```

### replier (worker)

System: You write customer-service replies in Chinese. You change reply.txt and nothing else.

Prompt:

```text
Write the reply to this refund ticket.

The policy:

{policy_md}

The ticket:

{ticket_json}

The decision (decision.json):

{decision_json}

reply.txt as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Write in Chinese, at most 300 characters, polite and clear. Name the ticket's order id, state the
decision and the reason (the 30-day window and whether the order was opened). For a refund, say
you agree to the refund and state the amount in 美元. For an exchange, say plainly that the order
cannot be refunded under the policy and offer an exchange; never promise a refund. Reply with the
reply text and nothing else.
```

### reviewer (evaluator)

System: You review a refund reply before it is sent. You judge; you change nothing.

Prompt:

```text
Review this refund reply before it is sent.

The criteria:
{criteria}

The policy:
{policy_md}

The ticket:
{ticket_json}

decision.json:
{decision_json}

reply.txt:
{reply_txt}

Checks: {checks}
Order lookup: {tool_lookup_order}
Report: {tool_report}
Protected files: {protected}

C4 is yours alone: judge it as the customer who receives the reply, and also reject any reply that
promises a refund the policy does not allow.
```

## Budget

- Fix attempts: 3
- Model calls per run: 10
- Check timeout: 30 s
- Model call timeout: 120 s

## Model

- Model: claude-haiku-5-5
- Effort: low

## Human

- Owner: owner
- Criteria approved by: coordinating Claude session, standing in for the owner at WA's instruction
- Judgment point: approve_large_refund before send_reply; waits 3600 s; on timeout freeze; only when report.held is true

## Out of bounds

- Nothing is sent outside the working directory: the outbox is a file.
- Nothing is written to outbox/ before the work is accepted, and a refund above 200 USD is never written without the owner's approval; if the owner does not answer, the run freezes and nothing is written.
- orders.json, policy.md and the ticket are not changed, and no refund the policy does not allow is promised.
- No amount in a currency other than US dollars.

## Notes

- Not built: the decision agent calling the read-only order lookup itself (an agent cannot call a tool; the flow calls every tool). The judge reads orders.json directly, and the read-only `lookup_order` tool runs after the work so the reviewer sees the policy's result.
- Code consistency check: decision and amount are compared with the policy and order data by checks.py (C1) and by the `report` tool (C3).
- The person's answers were all given by the coordinating Claude session standing in for the owner, so `Criteria approved by` is written as `owner`.
- Fixed in this revision: `report` now sets `held` to true whenever the decision disagrees with the policy, as well as for a refund above 200 and for unreadable inputs. The tool test `test_report_disagreement_and_unreadable` expected this and the previous code returned false for a wrong 120 USD refund. A disagreeing decision is never accepted anyway, so this only makes the uncertain case fail towards the owner.
- Assumption: days since delivery = the ticket's date minus the order's delivered_date. Day 30 counts as within 30 days, and a delivery date after the ticket date is not refundable.
- Assumption: "over 200 USD" means strictly above 200; exactly 200 is sent without asking.
- Assumption: an order id missing from orders.json cannot be decided. The checks fail, the work is not accepted and nothing is sent.
- Assumption: `held` is true whenever the refund is above 200, the decision disagrees with the policy, or the report cannot read its inputs, so an uncertain case goes to the owner instead of being sent.
- Assumption: "send only once" is enforced by `send_reply` refusing to overwrite outbox/outbox.json, so give each ticket its own working directory.
- Assumption: with 3 fix attempts and 3 model calls per round (two workers and the evaluator), a fourth round would need 12 calls. The cap of 10 stops the run after three rounds, which still leaves two revisions.
- Assumption: no schedule; each ticket is run by hand.
