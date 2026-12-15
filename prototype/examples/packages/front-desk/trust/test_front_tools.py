import json
import tempfile
import unittest
from pathlib import Path

import front_tools


class FrontTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def message(self, text):
        (self.dir / "message.txt").write_text(text)

    def test_a_refund_message_gives_the_ticket(self):
        self.message("日期: 2026-12-14\n工单: T-1001\n订单 A1001 的耳机不太合适，想退款。\n")
        got = front_tools.ticket_from_message(self.dir)
        self.assertTrue(got["ok"])
        self.assertEqual(json.loads(got["files"]["ticket.json"]), {
            "ticket_id": "T-1001", "order_id": "A1001", "date": "2026-12-14", "message": "订单 A1001 的耳机不太合适，想退款。"})

    def test_no_order_number_is_not_filled_with_an_empty_value(self):
        self.message("日期: 2026-12-14\n工单: T-1002\n我想退款。\n")
        got = front_tools.ticket_from_message(self.dir)
        self.assertFalse(got["ok"])
        self.assertEqual(got["files"], {})
        self.assertIn("no order number", got["summary"])

    def test_two_order_numbers_or_no_ticket_line_give_no_ticket(self):
        self.message("日期: 2026-12-14\n工单: T-1003\n订单 A1001 和 A1002 都想退。\n")
        self.assertFalse(front_tools.ticket_from_message(self.dir)["ok"])
        self.message("日期: 2026-12-14\n订单 A1001 想退款。\n")
        self.assertFalse(front_tools.ticket_from_message(self.dir)["ok"])

    def test_an_order_question_gives_the_question(self):
        self.message("日期: 2026-12-14\n工单: T-1004\n订单 A1023 发货了吗\n")
        got = front_tools.question_from_message(self.dir)
        self.assertEqual(got["files"]["question.txt"], "日期: 2026-12-14\n订单 A1023 发货了吗\n")

    def test_no_date_line_gives_nothing(self):
        self.message("工单: T-1005\n订单 A1001 想退款。\n")
        self.assertFalse(front_tools.ticket_from_message(self.dir)["ok"])
        self.assertFalse(front_tools.question_from_message(self.dir)["ok"])


if __name__ == "__main__":
    unittest.main()
