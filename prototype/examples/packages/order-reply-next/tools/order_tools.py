"""Order-desk tools: the input check, and the order lookup that code runs before the replier starts."""
import json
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


def lookup_file(workdir):
    """lookup.json, written before the replier runs: lookup_order's result for the order number in
    question.txt (the first one the pattern finds; the input check has refused a question with more
    than one). With none, its rule is no_id; with one not in the table, not_found. ok false, with no
    file, only when the input files cannot be read."""
    r = lookup_order(workdir)
    if not r.get("ok"):
        return {"ok": False, "files": {}, "summary": r.get("summary", "")}
    return {"ok": True, "files": {"lookup.json": json.dumps(r, ensure_ascii=False, indent=2) + "\n"},
            "summary": r["summary"]}
