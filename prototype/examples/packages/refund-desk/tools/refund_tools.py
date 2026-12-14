"""Refund desk tools: the read-only order lookup, the approval report, and the outbox write."""
import json
from datetime import date
from pathlib import Path

WINDOW_DAYS = 30
APPROVAL_ABOVE = 200


def _load(workdir, name):
    return json.loads((Path(workdir) / name).read_text(encoding="utf-8"))


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _policy(workdir):
    ticket = _load(workdir, "ticket.json")
    orders = _load(workdir, "orders.json")["orders"]
    order = next((o for o in orders if o.get("order_id") == ticket.get("order_id")), None)
    if order is None:
        return {"found": False, "order_id": ticket.get("order_id"), "expected_decision": "unknown",
                "expected_amount": 0, "needs_approval": True}
    days = (date.fromisoformat(ticket["date"]) - date.fromisoformat(order["delivered_date"])).days
    refundable = 0 <= days <= WINDOW_DAYS and order["opened"] is False
    amount = order["amount"] if refundable else 0
    return {"found": True, "order_id": order["order_id"], "amount": order["amount"],
            "days_since_delivery": days, "opened": order["opened"],
            "expected_decision": "refund" if refundable else "exchange",
            "expected_amount": amount, "needs_approval": refundable and amount > APPROVAL_ABOVE}


def lookup_order(workdir):
    """Read-only: the ticket's order and what the policy says about it."""
    try:
        policy = _policy(workdir)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"ok": False, "summary": f"the order cannot be looked up: {error}"}
    if not policy["found"]:
        return {"ok": False, "summary": f"order {policy['order_id']} is not in orders.json", **policy}
    return {"ok": True, "summary": f"policy says {policy['expected_decision']}, amount {policy['expected_amount']}",
            **policy}


def report(workdir):
    """Does decision.json agree with the policy, and does this run need the owner's approval."""
    try:
        policy = _policy(workdir)
        decision = _load(workdir, "decision.json")
        if not isinstance(decision, dict):
            raise ValueError("decision.json is not an object")
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"ok": False, "held": True, "summary": f"cannot compare the decision with the policy: {error}"}
    got, amount = decision.get("decision"), decision.get("amount")
    agrees = bool(policy["found"] and got == policy["expected_decision"]
                  and _num(amount) and amount == policy["expected_amount"])
    held = (not agrees or policy["needs_approval"]
            or (got == "refund" and (not _num(amount) or amount > APPROVAL_ABOVE)))
    summary = ("the decision agrees with the policy" if agrees
               else f"the decision disagrees with the policy (expected {policy['expected_decision']}, "
                    f"{policy['expected_amount']})")
    return {"ok": agrees, "held": bool(held), "expected_decision": policy["expected_decision"],
            "expected_amount": policy["expected_amount"], "summary": summary}


def _message(workdir):
    ticket = _load(workdir, "ticket.json")
    decision = _load(workdir, "decision.json")
    reply = (Path(workdir) / "reply.txt").read_text(encoding="utf-8").strip()
    return {"ticket_id": ticket["ticket_id"], "order_id": ticket["order_id"],
            "decision": decision["decision"], "amount": decision["amount"], "reply": reply}


def send_reply(workdir, outbox="outbox"):
    """Write the reviewed reply to <outbox>/outbox.json, once. Nothing is sent outside."""
    target = Path(workdir) / outbox / "outbox.json"
    if target.exists():
        raise FileExistsError(f"{outbox}/outbox.json already holds a reply: it is written only once")
    message = _message(workdir)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(message, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"file": f"{outbox}/outbox.json", "ticket_id": message["ticket_id"]}


def confirm_sent(result, workdir, outbox="outbox"):
    """The outbox file holds exactly the ticket, decision, amount and reply of the working directory."""
    return {"ok": _load(workdir, result["file"]) == _message(workdir)}
