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

    def log(self, *results):
        (self.dir / "tool-log.jsonl").write_text("".join(
            json.dumps({"tool": tool, "result": r}, ensure_ascii=False) + "\n" for tool, r in results))

    def test_before_any_call_the_facts_are_the_seed(self):
        self.message("日期: 2026-12-14\n工单: T-1001\n订单 A1001 想退款。\n")
        got = front_tools.call_facts(self.dir)
        self.assertEqual(got["files"]["call.md"], front_tools.NONE)
        self.log(("restore", {"files": {}}))
        self.assertEqual(front_tools.call_facts(self.dir)["files"]["call.md"], front_tools.NONE)

    def test_the_facts_are_the_last_call_s_as_the_tool_log_has_them(self):
        self.message("日期: 2026-12-14\n工单: T-1001\n订单 A1001 想退款。\n")
        self.log(("system:refund-desk", {"status": "no_output", "error_class": "input.refused", "reason": "x"}),
                 ("system:refund-desk", {"status": "delivered", "error_class": None, "acts": ["send_reply"],
                                         "answers": {"approve_large_refund": {"choice": "approve", "authority": "owner"}}}))
        self.assertEqual(front_tools.call_facts(self.dir)["files"]["call.md"],
                         "工单：T-1001\n交给的系统：refund-desk\n结果：delivered\n已执行：send_reply\n"
                         "负责人的决定：approve_large_refund：approve（owner）\n")

    def test_a_call_not_made_says_why(self):
        self.message("日期: 2026-12-14\n工单: T-1002\n我想退款。\n")
        self.log(("system:refund-desk", {"status": "no_output", "error_class": "input.refused",
                                         "reason": "no order number"}))
        self.assertEqual(front_tools.call_facts(self.dir)["files"]["call.md"],
                         "工单：T-1002\n交给的系统：refund-desk\n结果：no_output（input.refused）：no order number\n已执行：无\n")


class Routing(unittest.TestCase):
    """The inputs of the two systems are built only for the kind message-kind returned."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "message.txt").write_text("日期: 2026-12-14\n工单: T-1001\n订单 A1001 想退款。\n")

    def tearDown(self):
        self.tmp.cleanup()

    def kind(self, word):
        (self.dir / "kind.txt").write_text(word)

    def test_a_refund_request_goes_to_refund_desk_only(self):
        self.kind("refund\n")
        self.assertEqual(front_tools.ticket_for_refund(self.dir), front_tools.ticket_from_message(self.dir))
        got = front_tools.question_for_order(self.dir)
        self.assertEqual((got["ok"], got["files"]), (False, {}))
        self.assertIn("order-reply is not called", got["summary"])

    def test_an_order_question_goes_to_order_reply_only(self):
        self.kind("order\n")
        self.assertEqual(front_tools.question_for_order(self.dir), front_tools.question_from_message(self.dir))
        self.assertFalse(front_tools.ticket_for_refund(self.dir)["ok"])

    def test_neither_goes_nowhere(self):
        self.kind("neither\n")
        self.assertFalse(front_tools.ticket_for_refund(self.dir)["ok"])
        self.assertFalse(front_tools.question_for_order(self.dir)["ok"])

    def test_no_kind(self):
        self.kind("")
        self.assertFalse(front_tools.ticket_for_refund(self.dir)["ok"])
        self.assertFalse(front_tools.question_for_order(self.dir)["ok"])


if __name__ == "__main__":
    unittest.main()
