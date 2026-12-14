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
