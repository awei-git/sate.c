"""Checks of reply.txt against ticket.json, orders.json and policy.md.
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
