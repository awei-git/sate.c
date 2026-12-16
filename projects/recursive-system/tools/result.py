"""The one instrument of this level: is the combined result whole."""
import json


def complete(ctx, candidate, payload):
    """Instrument, outcome: the result holds every part the criteria ask for, the order is the
    one that came in, and the amount charged is the amount asked."""
    needs = json.loads(ctx.read("criteria", "criteria.json"))["result_holds"]
    says = candidate if isinstance(candidate, dict) else {}
    missing = [k for k in needs if not says.get(k)]
    same = says.get("order") == payload["order"] and says.get("charged") == payload["amount"]
    return {"passed": not missing and same, "missing": missing, "order_and_amount_match": same}
