"""front-desk's own tools: files built by code from what the desk holds. Two are the inputs of the
systems it calls, built from message.txt; `call_facts` writes call.md, the facts of each call, from
the tool log.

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


NONE = "交给的系统：无\n"


def call_facts(workdir):
    """call.md: the facts of the last call of each system in this run, as the tool log has them,
    and the ticket number from message.txt. These are not the worker's to write: which system,
    its status, the acts it carried out, the owner's decision at each of its judgment points.
    Before any call (and when none is made) it is NONE, the seed."""
    log = Path(workdir) / "tool-log.jsonl"
    last = {}
    for line in (log.read_text(encoding="utf-8").splitlines() if log.is_file() else []):
        entry = json.loads(line)
        name = str(entry.get("tool", ""))
        if name.startswith("system:"):
            last.pop(name, None)
            last[name] = entry.get("result") or {}
    if not last:
        return {"ok": True, "files": {"call.md": NONE}, "summary": "no system was called"}
    try:
        _, ticket, _, _ = _message(workdir)
    except OSError:
        ticket = None
    lines = [f"工单：{ticket or '（消息里没有）'}"]
    for name, r in last.items():
        status = r.get("status") or "no_output"
        why = "".join(f"（{r['error_class']}）" if r.get("error_class") else "")
        why += f"：{r['reason']}" if r.get("reason") else ""
        lines += [f"交给的系统：{name[len('system:'):]}", f"结果：{status}{why}",
                  "已执行：" + ("、".join(r.get("acts") or []) or "无")]
        for point, a in (r.get("answers") or {}).items():
            lines.append(f"负责人的决定：{point}：{a.get('choice')}（{a.get('authority')}）")
    return {"ok": True, "files": {"call.md": "\n".join(lines) + "\n"}, "summary": f"call.md for {len(last)} system(s)"}


def _kind(workdir):
    """What message-kind returned in kind.txt: refund, order or neither; "" when its call was not delivered."""
    path = Path(workdir) / "kind.txt"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else ""


def _for(workdir, want, system, build):
    kind = _kind(workdir)
    if kind != want:
        return _no(f"kind.txt says {kind or 'nothing (message-kind did not deliver)'}, not {want}: "
                   f"{system} is not called")
    return build(workdir)


def ticket_for_refund(workdir):
    """refund-desk's ticket.json, only for a message message-kind judged a refund request."""
    return _for(workdir, "refund", "refund-desk", ticket_from_message)


def question_for_order(workdir):
    """order-reply's question.txt, only for a message message-kind judged an order question."""
    return _for(workdir, "order", "order-reply", question_from_message)
