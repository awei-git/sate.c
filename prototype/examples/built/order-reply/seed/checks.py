"""Checks of reply.md against orders.csv, policy.md and question.txt. Nobody patches this file."""
import csv
import re
import unittest
from datetime import date

ID_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]\d{3,}(?![A-Za-z0-9])")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
HEAD_RE = re.compile(r"^日期\s*[:：]\s*(\d{4}-\d{2}-\d{2})\s*$")

PHRASE = {
    "refundable": "可以退货",
    "expired": "不能退货",
    "unshipped": "可以直接取消",
    "refunded": "不能再退",
    "unknown": "需要人工核实",
    "not_found": "查不到",
    "no_id": "提供订单号",
}
VERDICTS = ["可以退货", "不能退货", "可以直接取消", "不能再退"]
FACT_WORDS = ["已发货", "尚未发货", "未发货", "已退款", "已签收"]


def read(name):
    with open(name, encoding="utf-8-sig") as f:
        return f.read()


def load_orders():
    with open("orders.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def situation():
    lines = read("question.txt").splitlines()
    m = HEAD_RE.match(lines[0].strip()) if lines else None
    today = None
    if m:
        try:
            today = date.fromisoformat(m.group(1))
        except ValueError:
            today = None
    body = "\n".join(lines[1:])
    raw = ID_RE.findall(body)
    s = {"today": today, "kind": None, "row": None, "qid": None, "days": None}
    if not raw:
        s["kind"] = "no_id"
        return s
    qid = raw[0]
    s["qid"] = qid
    rows = [r for r in load_orders() if (r.get("订单号") or "").strip().upper() == qid.upper()]
    if not rows:
        s["kind"] = "not_found"
        return s
    if len(rows) > 1:
        s["kind"] = "unknown"
        return s
    row = {k: (v or "").strip() for k, v in rows[0].items()}
    s["row"] = row
    ship = row.get("发货日期", "")
    if row.get("状态") == "已退款":
        s["kind"] = "refunded"
    elif not ship:
        s["kind"] = "unshipped"
    else:
        try:
            days = (today - date.fromisoformat(ship)).days
        except (ValueError, TypeError):
            s["kind"] = "unknown"
            return s
        s["days"] = days
        if days < 0:
            s["kind"] = "unknown"
        else:
            s["kind"] = "refundable" if days <= 30 else "expired"
    return s


class Reply(unittest.TestCase):
    def setUp(self):
        self.text = read("reply.md").strip()
        self.s = situation()
        self.kind = self.s["kind"]
        self.row = self.s["row"]
        self.names = {(r.get("客户") or "").strip() for r in load_orders()} - {""}

    def test_question_has_date_line(self):
        self.assertIsNotNone(self.s["today"], "question.txt line 1 must be '日期: YYYY-MM-DD' with a real date")

    def test_length_and_plain_text(self):
        self.assertTrue(0 < len(self.text) <= 200, f"reply.md must be 1 to 200 characters, it has {len(self.text)}")
        self.assertIsNone(re.search(r"[{}]|待写|TODO", self.text), "reply.md must be a finished plain-text reply: no braces, no placeholder such as '待写' or 'TODO'")

    def test_customer_name(self):
        if self.row:
            name = self.row["客户"]
            self.assertIn(name, self.text, f"the reply must address the customer by the name in the order table, e.g. '{name}您好，'")
        else:
            leaked = sorted(n for n in self.names if n in self.text)
            self.assertEqual(leaked, [], "when no single order row was found the reply must not contain any customer name from the order table")

    def test_order_numbers(self):
        found = {i.upper() for i in ID_RE.findall(self.text)}
        if self.row:
            oid = self.row["订单号"]
            self.assertIn(oid, self.text, f"the reply must name the order number as in the order table: '{oid}'")
            allowed = {oid.upper()}
        elif self.s["qid"]:
            self.assertIn(self.s["qid"], self.text, f"the reply must repeat the order number the customer wrote: '{self.s['qid']}'")
            allowed = {self.s["qid"].upper()}
        else:
            allowed = set()
        self.assertLessEqual(found, allowed, "the reply must mention only the customer's own order number, no other order number")

    def test_order_facts(self):
        if not self.row:
            return
        row = self.row
        self.assertIn(row["状态"], self.text, f"the reply must state the order status from the table, '{row['状态']}'")
        self.assertIn(row["商品"], self.text, f"the reply must name the product from the table, '{row['商品']}'")
        if self.kind in ("refundable", "expired"):
            self.assertIn(row["发货日期"], self.text, f"the reply must state the ship date as YYYY-MM-DD: '{row['发货日期']}'")
        if self.kind == "unshipped":
            self.assertIn("尚未发货", self.text, "for an unshipped order the reply must say '尚未发货'")
            self.assertNotIn("已发货", self.text, "for an unshipped order the reply must not say '已发货'")

    def test_verdict(self):
        kind = self.kind
        required = PHRASE[kind]
        self.assertIn(required, self.text, f"for this question the reply must contain the exact phrase '{required}'")
        if kind == "not_found":
            self.assertIn("核对订单号", self.text, "the reply must ask the customer to check the order number: contain '核对订单号'")
        if kind == "unshipped":
            self.assertIn("尚未发货", self.text, "the reply must say '尚未发货'")
        forbidden = [p for p in VERDICTS if p != required]
        if kind in ("not_found", "no_id"):
            forbidden += FACT_WORDS
        if kind in ("refundable", "unshipped"):
            forbidden += ["不能", "不可", "无法"]
        if kind in ("expired", "refunded"):
            forbidden += ["可以申请退货", "可退货", "可以退款"]
        wrong = [p for p in forbidden if p in self.text]
        self.assertEqual(wrong, [], f"the reply must not contain {wrong}: it contradicts the order table and policy (required phrase: '{required}')")

    def test_elapsed_days(self):
        days = self.s["days"]
        if self.kind not in ("refundable", "expired"):
            return
        today = self.s["today"].isoformat()
        stated = re.findall(r"已过\s*(\d+)\s*天", self.text)
        self.assertTrue(stated and all(x == str(days) for x in stated),
                        f"the reply must state the elapsed days as '截至 {today} 已过 {days} 天' (days from ship date to the date in question.txt)")

    def test_dates(self):
        allowed = set()
        if self.s["today"]:
            allowed.add(self.s["today"].isoformat())
        if self.row:
            allowed |= {self.row["下单日期"], self.row["发货日期"]} - {""}
        extra = sorted(set(DATE_RE.findall(self.text)) - allowed)
        self.assertEqual(extra, [], f"the reply may contain only dates from the order row or the question's date, as YYYY-MM-DD; remove {extra}")

    def test_amount(self):
        amounts = re.findall(r"(\d+(?:\.\d+)?)\s*元", self.text)
        if not amounts:
            return
        self.assertIsNotNone(self.row, "the reply must not state an amount when there is no order row")
        want = float(self.row["金额"])
        self.assertTrue(all(float(a) == want for a in amounts), f"an amount in the reply must equal the order table's amount {self.row['金额']} 元")


if __name__ == "__main__":
    unittest.main()
