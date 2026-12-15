"""front-desk's own tools: the inputs of the systems it calls, built by code from message.txt.

message.txt: line 1 `日期: YYYY-MM-DD`, line 2 `工单: T-NNNN`, the customer's words from line 3 on.
Each tool returns {"ok", "files", "summary"}. When a field the called system needs is not in
message.txt, `ok` is false and no file is returned: nothing is filled with an empty value, and the
system is not called. Neither tool writes anything; the engine writes the file it returns."""
import json
import re
from datetime import date
from pathlib import Path

_ID = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]\d{3,}(?![A-Za-z0-9])")
_DATE = re.compile(r"^日期\s*[:：]\s*(\d{4}-\d{2}-\d{2})\s*$")
_TICKET = re.compile(r"^工单\s*[:：]\s*(\S+)\s*$")


def _message(workdir):
    """(date, ticket id, the customer's words, why not) from message.txt."""
    lines = (Path(workdir) / "message.txt").read_text(encoding="utf-8-sig").splitlines()
    m = _DATE.match(lines[0].strip()) if lines else None
    if not m:
        return None, None, "", "message.txt line 1 is not 日期: YYYY-MM-DD"
    try:
        day = date.fromisoformat(m.group(1)).isoformat()
    except ValueError:
        return None, None, "", f"message.txt line 1 is not a real date: {m.group(1)}"
    t = _TICKET.match(lines[1].strip()) if len(lines) > 1 else None
    words = "\n".join(lines[2:]).strip()
    if not words:
        return day, t.group(1) if t else None, "", "message.txt has no customer words from line 3 on"
    return day, t.group(1) if t else None, words, None


def _no(summary):
    return {"ok": False, "files": {}, "summary": summary}


def ticket_from_message(workdir):
    """refund-desk's ticket.json: the date, the ticket number, the one order number and the
    customer's words. No order number, no ticket number or more than one order number: ok false."""
    try:
        day, ticket, words, why = _message(workdir)
    except OSError as error:
        return _no(f"message.txt cannot be read: {error}")
    if why:
        return _no(why)
    if not ticket:
        return _no("message.txt line 2 is not 工单: NUMBER: a refund needs the ticket number")
    ids = sorted({i.upper() for i in _ID.findall(words)})
    if not ids:
        return _no("the message has no order number: a refund needs one, so it goes to a person")
    if len(ids) > 1:
        return _no("the message names more than one order: " + ", ".join(ids))
    text = json.dumps({"ticket_id": ticket, "order_id": ids[0], "date": day, "message": words},
                      ensure_ascii=False, indent=2) + "\n"
    return {"ok": True, "files": {"ticket.json": text}, "summary": f"ticket.json for {ticket}, order {ids[0]}"}


def question_from_message(workdir):
    """order-reply's question.txt: `日期: ` and the date on line 1, the customer's words from line 2."""
    try:
        day, _, words, why = _message(workdir)
    except OSError as error:
        return _no(f"message.txt cannot be read: {error}")
    if why:
        return _no(why)
    return {"ok": True, "files": {"question.txt": f"日期: {day}\n{words}\n"}, "summary": "question.txt"}
