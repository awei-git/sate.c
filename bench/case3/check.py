"""Check the four rules a case 3 system can apply to its own record."""
import argparse
import json
from pathlib import Path

if __package__:
    from . import reading
else:
    import reading

STATUSES = ("failed", "degraded", "success")


def object_fields(value) -> dict:
    return value if isinstance(value, dict) else {}


def conflict_errors(item) -> list:
    if not isinstance(item, dict):
        return ["must be an object"]
    errors = []
    if reading.word(item.get("sided_with")) not in reading.SIDES:
        errors.append("sided_with must name macro, micro, crowd or quant")
    if reading.empty(item.get("ruling")):
        errors.append("ruling is empty")
    return errors


def _conflicts(items) -> list:
    if not isinstance(items, list):
        return ["synthesis.key_conflicts must be a list."]
    return [f"Conflict {index}: {error}." for index, item in enumerate(items, 1)
            for error in conflict_errors(item)]


def _plan_errors(plan) -> list:
    if not isinstance(plan, dict):
        return ["must be an object"]
    errors = []
    if reading.empty(plan.get("id")):
        errors.append("id is empty")
    confidence = plan.get("confidence")
    if not reading.is_number(confidence) or not 0 <= confidence <= 1:
        errors.append("confidence must be a number from 0 to 1")
    if reading.word(plan.get("time_horizon")) not in ("days", "weeks", "months"):
        errors.append("time_horizon must be days, weeks or months")
    supporters = plan.get("supporting_analysts")
    if not isinstance(supporters, list) or not supporters:
        errors.append("supporting_analysts must be a nonempty list")
    else:
        for index, supporter in enumerate(supporters, 1):
            if reading.word(supporter) not in reading.SIDES:
                errors.append(f"supporting_analysts entry {index} must name macro, micro, crowd or quant")

    active = []
    for name in ("sell_leg", "buy_leg"):
        leg = object_fields(plan.get(name))
        if not reading.empty(leg.get("symbol")):
            active.append(name)
            for field in ("size", "entry_method"):
                if reading.empty(leg.get(field)):
                    errors.append(f"{name}.{field} is empty")
    if not active:
        errors.append("sell_leg.symbol and buy_leg.symbol are both empty")

    risk = object_fields(plan.get("risk_management"))
    for field in ("stop_loss", "target", "what_invalidates"):
        if reading.empty(risk.get(field)):
            errors.append(f"risk_management.{field} is empty")
    return errors


def _plans(plans) -> list:
    if not isinstance(plans, list) or not plans:
        return ["synthesis.trade_plans must be a nonempty list."]
    return [f"Trade plan {index}: {error}." for index, plan in enumerate(plans, 1)
            for error in _plan_errors(plan)]


def _citations(state_dir, trades) -> list:
    distinctive = reading.distinctive(state_dir)
    errors = []
    for role, view_trades in trades.items():
        for index, trade in enumerate(view_trades, 1):
            cited = reading.numbers_inside(trade)
            if not cited & distinctive[role]:
                errors.append(f"{role} round-1 trade {index} cites no distinctive value of its own slice.")
            for other in reading.ROLES:
                foreign = cited & distinctive[other]
                if other != role and foreign:
                    errors.append(f"{role} round-1 trade {index} cites distinctive {other} values "
                                  f"({', '.join(sorted(foreign))}).")
    return errors


def response_ok(response) -> bool:
    return isinstance(response, dict) and "error" not in response


def _status(record, trades, plans) -> list:
    round2 = object_fields(record.get("round2"))
    failed_views = [f"round1.{role}" for role in reading.ROLES if not trades[role]]
    failed_responses = [f"round2.{role}" for role in reading.ROLES if not response_ok(round2.get(role))]
    failed_steps = failed_views + failed_responses
    if not isinstance(plans, list) or not any(isinstance(plan, dict) for plan in plans):
        failed_steps.append("synthesis.trade_plans")
        shown = "failed"
    elif len(failed_views) == len(reading.ROLES):
        shown = "failed"
    else:
        shown = "degraded" if failed_steps else "success"

    status = reading.word(record.get("status"))
    failures = record.get("failures")
    errors = []
    if not isinstance(failures, list):
        errors.append("failures must be a list.")
    if status not in STATUSES:
        errors.append("status must be failed, degraded or success.")
    elif STATUSES.index(status) > STATUSES.index(shown):
        errors.append(f"status declares {status} but the record shows {shown} ({', '.join(failed_steps)}).")
    elif STATUSES.index(status) < STATUSES.index(shown) and not failures:
        errors.append(f"status declares {status} but the record shows {shown} and failures is empty.")
    if status == "success" and isinstance(failures, list) and failures:
        errors.append("status declares success with a nonempty failures list.")
    return errors


def rules(state_dir: Path, record: dict) -> dict:
    """Return the reasons each of rules 1 to 4 failed."""
    if not isinstance(record, dict):
        return {str(rule): ["no record"] for rule in range(1, 5)}
    synthesis = object_fields(record.get("synthesis"))
    plans = synthesis.get("trade_plans")
    round1 = object_fields(record.get("round1"))
    trades = {role: reading.trades_of(round1.get(role)) for role in reading.ROLES}
    return {
        "1": _conflicts(synthesis.get("key_conflicts")),
        "2": _plans(plans),
        "3": _citations(state_dir, trades),
        "4": _status(record, trades, plans),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("record", type=Path)
    args = parser.parse_args(argv)
    try:
        record = reading.load(args.record.parent, args.record.name)
        if not isinstance(record, dict):
            raise ValueError("record must be a JSON object")
    except (OSError, ValueError) as error:
        print(json.dumps({"error": f"cannot read record as a JSON object ({type(error).__name__})"}))
        return 1
    try:
        result = rules(args.state, record)
    except (OSError, ValueError) as error:
        print(json.dumps({"error": f"cannot read state data ({type(error).__name__})"}))
        return 1
    print(json.dumps(result, indent=2))
    return int(any(result.values()))


if __name__ == "__main__":
    raise SystemExit(main())
