import json
import tempfile
import unittest
from pathlib import Path

import decision_tools

ORDERS = {"orders": [
    {"order_id": "A1", "amount": 80, "delivered_date": "2026-12-02", "opened": False},
    {"order_id": "A2", "amount": 120, "delivered_date": "2026-10-30", "opened": False},
    {"order_id": "A3", "amount": 350, "delivered_date": "2026-12-04", "opened": False},
    {"order_id": "A4", "amount": 60, "delivered_date": "2026-12-08", "opened": True},
    {"order_id": "A5", "amount": 100, "delivered_date": "2026-11-14", "opened": False},
    {"order_id": "A6", "amount": 100, "delivered_date": "2026-11-13", "opened": False},
    {"order_id": "A7", "amount": 200, "delivered_date": "2026-12-10", "opened": False},
]}


class DecisionTools(unittest.TestCase):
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
            result = decision_tools.lookup_order(self.dir)
            self.assertTrue(result["ok"], order_id)
            self.assertEqual((result["expected_decision"], result["expected_amount"]), (decision, amount), order_id)

    def test_unknown_order_is_not_ok(self):
        self.ticket("nope")
        self.assertFalse(decision_tools.lookup_order(self.dir)["ok"])

    def test_report_holds_refunds_above_200_only(self):
        self.ticket("A3")
        self.decision("refund", 350)
        result = decision_tools.report(self.dir)
        self.assertTrue(result["ok"])
        self.assertTrue(result["held"])
        self.ticket("A7")
        self.decision("refund", 200)
        result = decision_tools.report(self.dir)
        self.assertTrue(result["ok"])
        self.assertFalse(result["held"])
        self.ticket("A1")
        self.decision("refund", 80)
        self.assertFalse(decision_tools.report(self.dir)["held"])

    def test_report_disagreement_and_unreadable(self):
        self.ticket("A2")
        self.decision("refund", 120)
        result = decision_tools.report(self.dir)
        self.assertFalse(result["ok"])
        self.assertTrue(result["held"])
        (self.dir / "decision.json").write_text("{")
        result = decision_tools.report(self.dir)
        self.assertFalse(result["ok"])
        self.assertTrue(result["held"])


if __name__ == "__main__":
    unittest.main()
