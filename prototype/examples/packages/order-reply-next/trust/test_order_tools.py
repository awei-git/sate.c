import json
import tempfile
import unittest
from pathlib import Path

import order_tools

CSV = """订单号,客户,商品,下单日期,发货日期,状态,金额
A1001,张伟,耳机,2026-12-01,2026-12-03,已发货,299.00
A1002,李娜,水杯,2026-12-12,,未发货,89.00
A1003,陈静,台灯,2026-11-10,2026-11-14,已签收,159.00
A1004,刘洋,书包,2026-11-10,2026-11-13,已签收,199.00
A1005,赵磊,充电宝,2026-11-05,2026-11-07,已退款,129.00
"""


class OrderTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "orders.csv").write_text(CSV, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def question(self, text):
        (self.dir / "question.txt").write_text(text, encoding="utf-8")

    def rule(self, order_id):
        self.question("日期: 2026-12-14\n问一下订单\n")
        return order_tools.lookup_order(self.dir, order_id)

    def test_refundable_and_boundary(self):
        r = self.rule("A1001")
        self.assertEqual((r["rule"], r["days_since_shipped"]), ("refundable", 11))
        self.assertEqual(self.rule("A1003")["rule"], "refundable")
        self.assertEqual(self.rule("A1004")["rule"], "expired")

    def test_unshipped_and_refunded(self):
        self.assertEqual(self.rule("A1002")["rule"], "unshipped")
        self.assertEqual(self.rule("A1005")["rule"], "refunded")

    def test_not_found_and_no_id(self):
        r = self.rule("A9999")
        self.assertTrue(r["ok"] and not r["found"])
        self.assertEqual(r["rule"], "not_found")
        self.question("日期: 2026-12-14\n我的包裹呢\n")
        self.assertEqual(order_tools.lookup_order(self.dir)["rule"], "no_id")

    def test_order_id_is_taken_from_the_question(self):
        self.question("日期: 2026-12-14\n订单 a1002 发货了吗\n")
        self.assertEqual(order_tools.lookup_order(self.dir)["rule"], "unshipped")

    def test_input_check(self):
        self.question("日期: 2026-12-14\n订单 A1001 能退吗\n")
        self.assertTrue(order_tools.check_question(self.dir)["ok"])
        self.question("订单 A1001 能退吗\n")
        self.assertFalse(order_tools.check_question(self.dir)["ok"])
        self.question("日期: 2026-13-45\n订单 A1001 能退吗\n")
        self.assertFalse(order_tools.check_question(self.dir)["ok"])
        self.question("日期: 2026-12-14\n订单 A1001 和 A1002 都想退\n")
        self.assertFalse(order_tools.check_question(self.dir)["ok"])
        self.question("日期: 2026-12-14\n")
        self.assertFalse(order_tools.check_question(self.dir)["ok"])


class LookupFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "orders.csv").write_text(CSV, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def file(self, text):
        (self.dir / "question.txt").write_text(text, encoding="utf-8")
        got = order_tools.lookup_file(self.dir)
        return got, (json.loads(got["files"]["lookup.json"]) if got["ok"] else None)

    def test_the_file_is_the_lookup_of_the_order_in_the_question(self):
        got, data = self.file("日期: 2026-12-14\n订单 A1001 还能退吗\n")
        self.assertEqual(data, order_tools.lookup_order(self.dir))
        self.assertEqual((data["rule"], data["order"]["客户"]), ("refundable", "张伟"))

    def test_not_found_and_no_id_are_files_too(self):
        self.assertEqual(self.file("日期: 2026-12-14\n订单 A9999 到哪了\n")[1]["rule"], "not_found")
        self.assertEqual(self.file("日期: 2026-12-14\n我的包裹呢\n")[1]["rule"], "no_id")

    def test_unreadable_input_gives_no_file(self):
        (self.dir / "orders.csv").unlink()
        got, _ = self.file("日期: 2026-12-14\n订单 A1001 还能退吗\n")
        self.assertEqual((got["ok"], got["files"]), (False, {}))


if __name__ == "__main__":
    unittest.main()
