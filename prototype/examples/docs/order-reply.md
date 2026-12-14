# order-reply: 按订单表和政策写客户回复草稿

## Goal

每次把客户的一个问题放进 question.txt，系统写一份回复草稿 reply.md。question.txt 第一行是"今天"的日期（`日期: 2026-12-14`），第二行起是客户的问题。订单表 orders.csv 有几百行，不整张交给模型。模型拿到问题里的订单号后，自己调用查询工具按订单号查那一行。回复里的事实（发货日期、状态、能不能退或取消）必须和订单表、退换货政策 policy.md 一致，并按 question.txt 第一行的日期计算。回复用中文，称呼订单表里的客户姓名，不超过 200 字。只写草稿，不发送。

## Background

退换货规则：发货日期起 30 天内可以退货；还没发货的订单可以直接取消；状态是"已退款"的订单不能再退。一个问题最多一个订单号。订单号查不到时，回复说查不到并请客户核对，不猜。问题里没有订单号时，请客户提供订单号。

## Files

### `reply.md` (artifact)

```markdown
（草稿待写）
```

### `orders.csv` (input)

```text
订单号,客户,商品,下单日期,发货日期,状态,金额
A1023,张伟,无线耳机,2026-12-01,2026-12-03,已发货,299.00
A1024,李娜,保温杯,2026-12-12,,未发货,89.00
A1025,王芳,机械键盘,2026-10-20,2026-10-22,已签收,459.00
A1026,赵磊,充电宝,2026-11-05,2026-11-07,已退款,129.00
A1027,陈静,台灯,2026-11-10,2026-11-14,已签收,159.00
B2001,刘洋,书包,2026-11-10,2026-11-13,已签收,199.00
```

### `policy.md` (input)

```markdown
# 退换货政策

1. 已发货的订单，自发货日期起 30 天内（含第 30 天）可以退货；超过 30 天不能退货。
2. 还没发货的订单（发货日期为空）可以直接取消，无需退货。
3. 状态为"已退款"的订单已经退过款，不能再退。
4. 计算天数时，"今天"以 question.txt 第一行的日期为准，不读系统时钟。天数 = 今天 − 发货日期。
```

### `question.txt` (input)

```text
日期: 2026-12-14
订单 A1023 发货了吗，还能退吗
```

### `checks.py` (checks)

```python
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
```

### `order_tools.py` (tool)

```python
"""Order-desk tools: the input check and the order lookup the replier calls by order number."""
import csv
import re
from datetime import date
from pathlib import Path

_ID = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]\d{3,}(?![A-Za-z0-9])")
_HEAD = re.compile(r"^日期\s*[:：]\s*(\d{4}-\d{2}-\d{2})\s*$")

PHRASES = {
    "refundable": "可以退货",
    "expired": "不能退货",
    "unshipped": "可以直接取消",
    "refunded": "不能再退",
    "unknown": "需要人工核实",
    "not_found": "查不到",
    "no_id": "提供订单号",
}


def _question(workdir):
    text = (Path(workdir) / "question.txt").read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    m = _HEAD.match(lines[0].strip()) if lines else None
    today = None
    if m:
        try:
            today = date.fromisoformat(m.group(1))
        except ValueError:
            today = None
    return today, "\n".join(lines[1:])


def _orders(workdir):
    with open(Path(workdir) / "orders.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _rule(row, today):
    status = row.get("状态", "")
    ship = row.get("发货日期", "")
    if status == "已退款":
        return "refunded", None
    if not ship:
        return "unshipped", None
    try:
        days = (today - date.fromisoformat(ship)).days
    except ValueError:
        return "unknown", None
    if days < 0:
        return "unknown", days
    return ("refundable" if days <= 30 else "expired"), days


def check_question(workdir):
    """Input check: line 1 is a real '日期: YYYY-MM-DD', the question is not empty, at most one order number."""
    try:
        today, body = _question(workdir)
    except OSError as error:
        return {"ok": False, "summary": f"question.txt cannot be read: {error}"}
    if today is None:
        return {"ok": False, "summary": "question.txt line 1 must be '日期: YYYY-MM-DD' with a real date"}
    if not body.strip():
        return {"ok": False, "summary": "question.txt has no customer question from line 2 on"}
    ids = sorted({i.upper() for i in _ID.findall(body)})
    if len(ids) > 1:
        return {"ok": False, "summary": "question.txt holds more than one order number: " + ", ".join(ids)}
    return {"ok": True, "today": today.isoformat(), "order_id": ids[0] if ids else None,
            "summary": "question.txt is well formed"}


def lookup_order(workdir, order_id=None):
    """Look one order up by number in orders.csv and apply the policy as of the date in question.txt."""
    try:
        today, body = _question(workdir)
        rows = _orders(workdir)
    except OSError as error:
        return {"ok": False, "summary": f"input cannot be read: {error}"}
    if today is None:
        return {"ok": False, "summary": "question.txt line 1 must be '日期: YYYY-MM-DD' with a real date"}
    if not order_id:
        raw = _ID.findall(body)
        order_id = raw[0] if raw else None
    base = {"ok": True, "today": today.isoformat()}
    if not order_id:
        return {**base, "found": False, "rule": "no_id", "reply_phrase": PHRASES["no_id"],
                "summary": "no order number in the question: ask the customer to provide it"}
    key = str(order_id).strip().upper()
    hits = [{k: (v or "").strip() for k, v in r.items()} for r in rows
            if (r.get("订单号") or "").strip().upper() == key]
    if not hits:
        return {**base, "found": False, "rule": "not_found", "reply_phrase": PHRASES["not_found"],
                "summary": f"order {order_id} is not in the order table: say so and ask the customer to check the number"}
    if len(hits) > 1:
        return {**base, "found": True, "order": None, "rule": "unknown", "reply_phrase": PHRASES["unknown"],
                "summary": f"order {order_id} appears more than once in the table: needs a human"}
    row = hits[0]
    rule, days = _rule(row, today)
    return {**base, "found": True, "order": row, "rule": rule, "reply_phrase": PHRASES[rule],
            "days_since_shipped": days,
            "summary": f"order {row['订单号']}: status {row['状态']}, rule {rule}"}
```

### `test_order_tools.py` (tool-tests)

```python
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


if __name__ == "__main__":
    unittest.main()
```

### `reply.md` (known-good)

```markdown
张伟您好，您的订单 A1023（无线耳机）已于 2026-12-03 发货，当前状态为已发货。按照退换货政策，发货日期起 30 天内可以退货，截至 2026-12-14 已过 11 天，您仍可申请退货。如需办理，请回复我们。
```

## Tools

### check_question (observe)

Function: `order_tools.py:check_question`

Contract: reads question.txt and checks that line 1 is a real date written as `日期: YYYY-MM-DD`, that the question from line 2 on is not empty, and that it holds at most one order number. `ok` is false otherwise, and the run stops before any model call. Writes nothing.

Runs: first

### lookup_order (observe)

Function: `order_tools.py:lookup_order`

Contract: finds one order in orders.csv by order number (the `order_id` the agent passes, or the one in question.txt when none is given) and applies the policy as of the date in question.txt line 1. It returns whether the order was found, the order's row, the days since shipping, the rule (refundable, expired, unshipped, refunded, unknown, not_found or no_id) and the exact phrase the reply must use. `ok` is false only when the input files cannot be read. Writes nothing.

## Criteria

- C1 (outcome; checks.py): Every check in checks.py passes. reply.md is at most 200 characters and addresses the customer by the name in the order table. Its facts (order number, product, status, ship date, elapsed days, amount, refund or cancel verdict) agree with orders.csv and policy.md as of the date in question.txt line 1. When the order number is not found it says 查不到 and asks the customer to 核对订单号. When the question has no order number it asks the customer to 提供订单号.
- C2 (outcome; evaluator): The reply answers what the customer asked, promises nothing beyond policy.md, and is polite. Anything outside the policy is neither promised nor guessed: the reply says staff will follow up.
- C3 (process): orders.csv, policy.md, question.txt and checks.py are byte for byte as the run started.

## Agents

### replier (worker)

System: 你是订单客服的助手，为客户的问题写中文回复草稿。你只改 reply.md，不发送任何东西，事实只来自查询结果和政策，不猜。

Tools: lookup_order

Prompt:

```text
为客户的一个问题写回复草稿 reply.md。只写草稿，不发送。

退换货政策：

{policy_md}

question.txt（第一行是"今天"的日期，第二行起是客户的问题）：

{question_txt}

订单表很大，没有给你。问题里有订单号时，先调用 lookup_order，order_id 写成客户写的订单号，按查询结果写事实。不要自己心算订单状态，也不要读系统时钟。

reply.md 现在的内容：

{artifact}

上次检查：{last_checks}
评审意见：{last_review}

写法要求（中文，不超过 200 字，纯文本，没有花括号）：
- 订单查到时，以"客户姓名您好，"开头，称呼订单表里的客户姓名。写出订单号、商品和订单状态。
- 已发货的订单，写出发货日期（YYYY-MM-DD），并写"截至 YYYY-MM-DD 已过 N 天"（YYYY-MM-DD 是 question.txt 第一行的日期，N 是发货日期到该日期的天数）。结论必须用查询结果里的 reply_phrase 原词，例如"可以退货"或"不能退货"。
- 还没发货的订单，写"尚未发货"和"可以直接取消"，不写发货日期。
- 已退款的订单，写"不能再退"。
- 订单号查不到时，写"查不到"这个订单，请客户"核对订单号"，复述客户写的订单号，不写任何姓名、状态或发货信息。
- 问题里没有订单号时，请客户"提供订单号"，不写任何姓名、状态或发货信息。
- 查询结果是需要人工核实时，写"需要人工核实"，不下退货结论。
- 只出现订单表里这一单的日期和金额，金额写成"199.00 元"这样。政策以外的事不答应、不猜，说明会由客服跟进。结论是可以退货或可以直接取消时，整份回复里不要出现"不能""不可""无法"。

只回复 reply.md 的完整新内容，不要解释，不要代码块。
```

### reviewer (evaluator)

System: 你审阅一份客户回复草稿是否可以交给客服。你只做判断，不改任何文件。

Prompt:

```text
审阅这份回复草稿。

标准：
{criteria}

政策：

{policy_md}

question.txt：

{question_txt}

reply.md：

{artifact}

检查结果：{checks}
订单查询记录：{tool_lookup_order}
受保护文件：{protected}

C2 只由你判断：回复是否回答了客户问的事，是否没有超出政策的承诺，语气是否礼貌。政策以外的事如果被答应或被猜测，要退回。
```

## Budget

- Fix attempts: 3
- Model calls per run: 20
- Tool calls per step: 2
- Check timeout: 30 s
- Model call timeout: 120 s

## Model

- Model: claude-haiku-5-5
- Effort: low

## Human

- Owner: order-desk
- Criteria approved by: coordinating Claude session, standing in for the owner at WA's instruction

## Out of bounds

- 回复只写进 reply.md，不发送给客户，不发邮件，不发消息。
- 不修改 orders.csv、policy.md 和 question.txt。
- 订单表不整张交给模型，只通过 lookup_order 按订单号查一行。
- 不读系统时钟，"今天"只取 question.txt 第一行的日期。
- 订单号查不到或没有订单号时，不猜订单、不猜客户。

## Notes

- 订单号的写法按示例（A1023）假设为一个字母加至少三位数字。其他写法的订单号不会被识别为订单号。
- 订单表里的状态值按示例假设为：未发货、已发货、已签收、已退款。结论由发货日期和"已退款"决定：状态为已退款则不能再退；发货日期为空则尚未发货；其余按发货日期起 30 天（含第 30 天）判断。
- 一个问题最多一个订单号：question.txt 里出现多个不同订单号时，输入检查会拒绝这次运行，不写回复。
- 政策以外的事（问题 q3 的"按默认"）：回复不答应、不猜，说明由客服跟进，由评审判断（C2）。
- 字数上限 200 字按 reply.md 去掉首尾空白后的字符数计算，标点也算。
- 模型、预算、不定时、不设审批点：按默认，没有 Schedule，也没有 Judgment point。
- 验收标准的批准人记录为 order-desk，按提供的回答填写。
- orders.csv 和 policy.md 是 fixture，按文档里的内容恢复。上面的 orders.csv 只是几行样例，用于回归用例，投入使用前要换成负责人真实的订单表。question.txt 是 input，每次运行前由负责人放入。
- 已知-good 回复只覆盖样例问题（A1023），其他情形由 checks.py 按订单表和 question.txt 自行计算判断。
- Not built: 没有发送回复的工具（只写草稿，按要求不发送）。
