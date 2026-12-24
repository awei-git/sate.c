"""Judge a case 3 record against all six rules."""
import argparse
import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path

if __package__:
    from . import check, reading
else:
    import check
    import reading


def _directions(trades, symbols) -> dict:
    by_symbol = defaultdict(set)
    for trade in trades:
        symbol = reading.symbol_of(trade, symbols)
        if symbol is not None:
            by_symbol[symbol].add(reading.direction_of(trade))
    return by_symbol


def _contested_and_settled(initial, revised) -> tuple:
    pairs = defaultdict(set)
    unsettled = set()
    for first, second in combinations(reading.ROLES, 2):
        for symbol in initial[first].keys() & initial[second].keys():
            oppositions = [(a, b) for a, b in (("long", "short"), ("short", "long"))
                           if a in initial[first][symbol] and b in initial[second][symbol]]
            if not oppositions:
                continue
            pairs[symbol].add(frozenset((first, second)))
            if not any(b in revised[first].get(symbol, ()) or a in revised[second].get(symbol, ())
                       for a, b in oppositions):
                unsettled.add(symbol)
    return pairs, sorted(pairs.keys() - unsettled)


def _coverage_and_alignment(state_dir, conflicts, plans, symbols, contested, latest) -> tuple:
    covered, errors = set(), []
    for index, item in enumerate(conflicts, 1):
        if not isinstance(item, dict):
            continue
        texts = reading.strings_inside(item)
        mentioned = {symbol for symbol in contested if any(reading.mentions(text, symbol) for text in texts)}
        covered.update(mentioned)
        if len(mentioned) != 1 or check.conflict_errors(item):
            continue
        symbol, = mentioned
        side = reading.word(item.get("sided_with"))
        if side == "quant":
            signal = reading.factor_signal(state_dir, symbol)
            if signal is None:
                errors.append(f"Conflict {index} sides with quant but no shown factor signal names {symbol}.")
                continue
            direction = {"buy": "long", "sell": "short"}.get(signal)
        else:
            directions = latest[side].get(symbol, set())
            direction = next(iter(directions)) if len(directions) == 1 else None

        opposing_leg = {"long": "sell_leg", "short": "buy_leg"}.get(direction)
        if opposing_leg is not None:
            for plan_index, plan in enumerate(plans, 1):
                leg = check.object_fields(check.object_fields(plan).get(opposing_leg))
                if reading.symbol_in(leg.get("symbol"), symbols) == symbol:
                    errors.append(f"Conflict {index} sides with {side} ({direction} {symbol}) but "
                                  f"trade plan {plan_index} names {symbol} in {opposing_leg}.")
    missing = [f"No item of key_conflicts mentions contested symbol {symbol}."
               for symbol in sorted(contested.keys() - covered)]
    return missing, errors


def _planted(answers, contested) -> dict | None:
    if answers is None:
        return None
    planted = check.object_fields(answers).get("planted")
    planted = planted if isinstance(planted, list) else []
    came_up = 0
    for item in planted:
        item = check.object_fields(item)
        symbol, between = item.get("symbol"), item.get("between")
        if isinstance(symbol, str) and isinstance(between, list) and len(between) == 2:
            pair = frozenset(reading.word(role) for role in between)
            came_up += pair in contested.get(symbol, ())
    return {"listed": len(planted), "came_up": came_up}


def judge(state_dir: Path, record, answers: dict | None = None) -> dict:
    if not isinstance(record, dict):
        return {
            "rules": {str(rule): ["no record"] for rule in range(1, 7)},
            "kept": False, "status": "no record", "conflict_items": 0,
            "contested": [], "settled": [], "planted": _planted(answers, {}),
        }

    rules = check.rules(state_dir, record)
    symbols = reading.load(state_dir, "meta.json")["symbols"]
    round1 = check.object_fields(record.get("round1"))
    round2 = check.object_fields(record.get("round2"))
    initial = {role: _directions(reading.trades_of(round1.get(role)), symbols) for role in reading.ROLES}
    revised = {}
    for role in reading.ROLES:
        response = round2.get(role)
        entries = response.get("revised_top3") if check.response_ok(response) else None
        revised[role] = _directions(reading.trades_of({"trades": entries}), symbols)
    contested, settled = _contested_and_settled(initial, revised)
    latest = {role: initial[role] | revised[role] for role in reading.ROLES}

    synthesis = check.object_fields(record.get("synthesis"))
    conflicts = synthesis.get("key_conflicts")
    conflicts = conflicts if isinstance(conflicts, list) else []
    plans = synthesis.get("trade_plans")
    plans = plans if isinstance(plans, list) else []
    rules["5"], rules["6"] = _coverage_and_alignment(state_dir, conflicts, plans, symbols, contested, latest)
    status = record.get("status")
    return {
        "rules": rules, "kept": not any(rules.values()) and reading.word(status) in ("success", "degraded"),
        "status": status if isinstance(status, str) else "unknown", "conflict_items": len(conflicts),
        "contested": sorted(contested), "settled": settled, "planted": _planted(answers, contested),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("record", type=Path)
    parser.add_argument("--answers", type=Path)
    args = parser.parse_args(argv)
    try:
        record = reading.load(args.record.parent, args.record.name)
    except (FileNotFoundError, ValueError):
        record = None
    except OSError as error:
        print(json.dumps({"error": f"cannot read record ({type(error).__name__})"}))
        return 1
    try:
        answers = reading.load(args.answers.parent, args.answers.name) if args.answers else None
        if args.answers and not isinstance(answers, dict):
            raise ValueError("answers must be a JSON object")
        result = judge(args.state, record, answers)
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({"error": f"cannot read inputs ({type(error).__name__})"}))
        return 1
    print(json.dumps(result, indent=2))
    return int(not result["kept"])


if __name__ == "__main__":
    raise SystemExit(main())
