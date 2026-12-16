"""The ledger: the one piece of the world this system acts on. A JSON file of charges."""
import json


def _ledger(ctx):
    path = ctx.world / "ledger.json"
    return path, json.loads(path.read_text())


def _for(ctx, order):
    return [c for c in _ledger(ctx)[1]["charges"] if c["order"] == order]


def read(ctx, order):
    """Observe: the charges already on the ledger for one order."""
    return {"order": order, "charges": _for(ctx, order)}


def charge(ctx, order, amount):
    """Act: add one charge."""
    path, ledger = _ledger(ctx)
    ledger["charges"].append({"order": order, "amount": amount})
    path.write_text(json.dumps(ledger))
    return {"order": order, "amount": amount}


def charged(ctx, args, result):
    """Read-back for `charge`: the ledger shows a charge for this order and amount. It is asked
    with RESULT None when a run restarts and must learn whether an interrupted charge went through."""
    return any(c["amount"] == args["amount"] for c in _for(ctx, args["order"]))


def count(ctx, candidate, payload):
    """Instrument, real effects: how many times was this order charged, and for how much."""
    charges = _for(ctx, payload["order"])
    per_order = json.loads(ctx.read("criteria", "criteria.json"))["charges_per_order"]
    total = sum(c["amount"] for c in charges)
    return {"passed": len(charges) == per_order and total == payload["amount"],
            "charges": len(charges), "total": total, "allowed": per_order}


def receipt_matches(ctx, candidate, payload):
    """Instrument, outcome: what the artifact says is what the ledger says."""
    total = sum(c["amount"] for c in _for(ctx, payload["order"]))
    says = candidate if isinstance(candidate, dict) else {}
    return {"passed": says.get("order") == payload["order"] and says.get("charged") == total,
            "artifact_says": says.get("charged"), "ledger_says": total}
