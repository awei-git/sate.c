"""Checks of decision.json against ticket.json, orders.json and policy.md.
Nobody patches this file."""
import json
import re
import unittest
from datetime import date


def load(name):
    with open(name, encoding="utf-8") as f:
        return json.load(f) if name.endswith(".json") else f.read()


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


if __name__ == "__main__":
    unittest.main()
