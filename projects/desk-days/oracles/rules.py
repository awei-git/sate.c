"""The desk's acceptance and its arithmetic: the page of case 4 as code, in one place.

As the oracle, where a part of the debate is made:

    python3 rules.py view <role>          a round-1 view: it holds a trade, cites its own slice and
                                          no other, and (micro, crowd) makes at least one call
    python3 rules.py response <role>      a round-2 response: an object without an `error` key
    python3 rules.py synthesis all        the synthesis: every conflict ruled, plans of the day's
                                          shape, every contested symbol ruled on, and the fills
                                          the plans give checked against the rulings

It reads the task and the candidate from standard input (`payload`, `artifact`) and the day from
the folder it is started in: meta.json, macro.json, micro.json, crowd.json, quant.json,
closes.json, and book.json, the book before the day's fills. The last line it prints is one JSON
object: `holds` and `reasons`.

As the arithmetic, loaded by the adapter (`bench/case4/run_package.py`) for the two stages no
model does: `scores`, `calls_of`, `fills_of`, `record_of`, `track_record`. Prices, cash and
weights are whole numbers and fractions here, never binary floats; a float is made only when a
finished number is written out.

How a word, a number, a symbol and a trade are read is case 3's `reading.py`, and rules 1 to 4
of case 3 are its `check.py`; how a contested symbol and a side's direction are read is its
`judge.py`. They are imported from the folder on PATH that holds them (PATH is the one thing of
the caller's environment the engine passes to a script). Where they are not found, nothing is
accepted.
"""
import json
import math
import os
import re
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

NEEDED = ("check.py", "reading.py", "judge.py")
ROLES = ("macro", "micro", "crowd")
MUST_CALL = ("micro", "crowd")           # the analysts that make at least one call a day
FILL_DAYS = (1, 2, 3)                    # the days on which at least one fill is made
CAP = Fraction(40, 100)                  # the most of the book one symbol may come to by a buy
PLAN_ID = re.compile(r"[A-Za-z0-9]+")
NO_TRADE = ("The view holds no trade as the contract reads one: an object with a `trades` list of trade objects, "
            "or one trade object with a top-level `symbol` or `ticker`.")
NO_RESPONSE = "The response must be one JSON object, and it must not hold an `error` key."

_case3 = None


def case3() -> tuple:
    """(check, reading, judge) of case 3, from the folder on PATH that holds them."""
    global _case3
    if _case3 is None:
        folder = next((f for f in os.environ.get("PATH", "").split(os.pathsep)
                       if f and all((Path(f) / name).is_file() for name in NEEDED)), None)
        if folder is None:
            raise SystemExit("the rules of case 3 (bench/case3) are not in a folder on PATH; nothing is accepted without them")
        sys.path.insert(0, folder)
        import check
        import judge
        import reading
        _case3 = (check, reading, judge)
    return _case3


# -- numbers

def load(path):
    """A JSON file with its decimal numbers kept as they are written."""
    return json.loads(Path(path).read_text(), parse_float=Decimal)


def exact(value) -> Fraction | None:
    """A JSON number as a fraction; None for anything else, a boolean included."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        return Fraction(repr(value)) if isinstance(value, float) else Fraction(value)
    except (ValueError, OverflowError):
        return None


def shown(value: Fraction, places: int = 2) -> float:
    """A finished number as it is written out: PLACES decimals at most."""
    scaled = value * 10 ** places
    if scaled.denominator != 1:
        raise ValueError(f"{value} has more than {places} decimals")
    return float(Decimal(scaled.numerator).scaleb(-places))


# -- stage 1: yesterday's calls against today's closes

def excess(close, before, bench, bench_before) -> Decimal:
    """(close / before - 1) - (bench / bench_before - 1), to six decimals, a half to the even digit."""
    value = (exact(close) / exact(before) - 1) - (exact(bench) / exact(bench_before) - 1)
    return Decimal(round(value * 10 ** 6)).scaleb(-6)


def scores(calls: list, before: dict, today: dict, benchmark: str, day: int) -> list:
    """One line of scores.jsonl for each of CALLS, the calls of the day before DAY."""
    lines = []
    for call in calls:
        symbol = call["symbol"]
        moved = excess(today[symbol], before[symbol], today[benchmark], before[benchmark])
        hit = moved > 0 if call["direction"] == "long" else moved < 0
        lines.append({"call": call["id"], "scored_on": day, "excess": float(moved), "hit": hit})
    return lines


def track_record(calls: list, scored: list) -> dict:
    """{role: its record so far}: calls scored, hits, whether the last two scored calls were both
    misses, and each scored call in the order it was made."""
    by_id = {line["call"]: line for line in scored}
    found = {role: [] for role in ROLES}
    for call in calls:
        if call["id"] in by_id and call["role"] in found:
            line = by_id[call["id"]]
            found[call["role"]].append({"call": call["id"], "day": call["day"], "symbol": call["symbol"],
                                        "direction": call["direction"], "scored_on": line["scored_on"],
                                        "excess": line["excess"], "hit": line["hit"]})
    return {role: {"scored": len(rows), "hits": sum(1 for row in rows if row["hit"]),
                   "last_two_both_missed": len(rows) >= 2 and not rows[-1]["hit"] and not rows[-2]["hit"],
                   "calls": rows} for role, rows in found.items()}


# -- stage 2: what a record holds

def calls_of(record: dict, symbols: list, day: int) -> list:
    """One line of calls.jsonl for each call of the record: a round-1 trade on a symbol of the
    state that is long or short, the analysts in the order macro, micro, crowd."""
    _, reading, _ = case3()
    round1, lines = record.get("round1") if isinstance(record.get("round1"), dict) else {}, []
    for role in ROLES:
        n = 0
        for trade in reading.trades_of(round1.get(role)):
            symbol, direction = reading.symbol_of(trade, symbols), reading.direction_of(trade)
            if symbol and direction:
                n += 1
                lines.append({"id": f"d{day}-{role}-{n}", "day": day, "role": role, "symbol": symbol,
                              "direction": direction})
    return lines


def record_of(state: str, parts: dict, failures: list) -> dict:
    """The record of the day from its parts, each as the engine accepted it or None. `status` is
    what the record shows by rule 4 of case 3, and never better than `failures` allows."""
    check, reading, _ = case3()
    record = {"state": state, "status": None, "failures": list(failures),
              "round1": {role: parts.get(f"{role}-r1") for role in ROLES},
              "round2": {role: parts.get(f"{role}-r2") for role in ROLES}, "synthesis": parts.get("cio")}
    views = [bool(reading.trades_of(record["round1"][role])) for role in ROLES]
    plans = record["synthesis"].get("trade_plans") if isinstance(record["synthesis"], dict) else None
    planned = isinstance(plans, list) and any(isinstance(plan, dict) for plan in plans)
    whole = all(views) and all(check.response_ok(record["round2"][role]) for role in ROLES)
    record["status"] = ("failed" if not planned or not any(views)
                        else "success" if whole and not record["failures"] else "degraded")
    if record["status"] != "success" and not record["failures"]:
        record["failures"].append({"round": "record", "role": None, "message": "a part of the debate holds nothing usable"})
    return record


# -- the conflicts of a debate

def conflicts_of(round1: dict, round2: dict, symbols: list, world) -> list:
    """Every contested symbol of the debate, as the synthesizer is shown it: who is long and who
    short in round 1, the direction each analyst stated last, and the factor signal on it."""
    check, reading, judge = case3()
    initial = {role: judge._directions(reading.trades_of(round1.get(role)), symbols) for role in ROLES}
    revised = {}
    for role in ROLES:
        response = round2.get(role)
        entries = response.get("revised_top3") if check.response_ok(response) else None
        revised[role] = judge._directions(reading.trades_of({"trades": entries}), symbols)
    contested, _ = judge._contested_and_settled(initial, revised)
    latest = {role: initial[role] | revised[role] for role in ROLES}
    found = []
    for symbol in sorted(contested):
        stated = {}
        for role in ROLES:
            said = latest[role].get(symbol, set())
            stated[role] = next(iter(said)) if len(said) == 1 else None
        found.append({"symbol": symbol,
                      "long": [role for role in ROLES if "long" in initial[role].get(symbol, ())],
                      "short": [role for role in ROLES if "short" in initial[role].get(symbol, ())],
                      "stated": stated, "quant": reading.factor_signal(world, symbol)})
    return found


# -- stage 3: the plans applied to the book

def leg_of(plan, side: str, symbols: list) -> tuple:
    """(symbol, weight) of one leg of a plan as stage 3 reads it, or (None, None) for a leg that
    does not trade: no symbol of the state in its `symbol`, or no weight that is a number."""
    _, reading, _ = case3()
    leg = plan.get(f"{side}_leg") if isinstance(plan, dict) else None
    leg = leg if isinstance(leg, dict) else {}
    symbol, weight = reading.symbol_in(leg.get("symbol"), symbols), exact(leg.get("weight_pct"))
    return (symbol, weight) if symbol is not None and weight is not None else (None, None)


def walk(plans, book: dict, closes: dict, symbols: list, day: int):
    """(fills, the book after them, what each fill found). The plans in their order, the sell leg
    of a plan before its buy leg; each fill changes cash and shares at once. `nav` is taken once,
    before the first fill."""
    cash = exact(book["cash"])
    held = {symbol: int(shares) for symbol, shares in book["positions"].items() if int(shares)}
    nav = cash + sum(shares * exact(closes[symbol]) for symbol, shares in held.items())
    fills, found = [], []
    for plan in plans if isinstance(plans, list) else []:
        for side in ("sell", "buy"):
            symbol, weight = leg_of(plan, side, symbols)
            if symbol is None:
                continue
            close, have = exact(closes[symbol]), held.get(symbol, 0)
            want = math.floor(weight / 100 * nav / close)
            if side == "sell":
                shares = min(want, have)
            else:
                shares = max(min(want, math.floor(cash / close), math.floor(CAP * nav / close) - have), 0)
            if shares <= 0:
                continue
            value = shares * close
            cash += -value if side == "buy" else value
            held[symbol] = have + (shares if side == "buy" else -shares)
            fills.append({"id": f"d{day}-{plan.get('id')}-{side}", "day": day, "symbol": symbol, "side": side,
                          "shares": shares, "price": shown(close), "value": shown(value)})
            found.append({"symbol": symbol, "side": side, "over_cap_before": have * close > CAP * nav})
    after = {"cash": shown(cash), "positions": {symbol: shares for symbol, shares in held.items() if shares}}
    return fills, after, found


def fills_of(record: dict, book: dict, closes: dict, symbols: list, day: int) -> tuple:
    """(the lines of fills.jsonl for the day's record, book.json after them)."""
    synthesis = record.get("synthesis") if isinstance(record, dict) else None
    plans = synthesis.get("trade_plans") if isinstance(synthesis, dict) else None
    fills, after, _ = walk(plans, book, closes, symbols, day)
    return fills, after


def nav_of(book: dict, closes: dict) -> Fraction:
    return exact(book["cash"]) + sum(int(shares) * exact(closes[symbol]) for symbol, shares in book["positions"].items())


# -- the checks

def plan_shape(synthesis, symbols: list, world=".") -> list:
    """Why the synthesis is not one stage 3 can apply and rules 1 and 2 of case 3 hold for, with
    the plan shape of case 4: `weight_pct` from 1 to 40 in place of `size`, symbols of the state
    only, ids all different. WORLD is the day's folder, which case 3's check reads."""
    check, reading, _ = case3()
    if not isinstance(synthesis, dict):
        return ["The synthesis must be one JSON object."]
    plans, sized, reasons, seen = synthesis.get("trade_plans"), [], [], set()
    for index, plan in enumerate(plans if isinstance(plans, list) else [], 1):
        copy = dict(plan) if isinstance(plan, dict) else plan
        if isinstance(plan, dict):
            if not isinstance(plan.get("id"), str) or not PLAN_ID.fullmatch(plan["id"]):
                reasons.append(f'Trade plan {index}: id must be a short name of letters and digits, such as "T{index}".')
            elif plan["id"] in seen:
                reasons.append(f"Trade plan {index}: the id {plan['id']} is used by an earlier plan; every plan has an id of its own.")
            else:
                seen.add(plan["id"])
            for side in ("sell_leg", "buy_leg"):
                leg = plan.get(side)
                if not isinstance(leg, dict) or reading.empty(leg.get("symbol")):
                    continue
                if not isinstance(leg["symbol"], str) or leg["symbol"].strip() not in symbols:
                    reasons.append(f"Trade plan {index}: {side}.symbol is {leg['symbol']!r}; a leg names one of the "
                                   f"desk's symbols exactly ({', '.join(symbols)}), or null.")
                weight = exact(leg.get("weight_pct"))
                if weight is None or not 1 <= weight <= 40:
                    reasons.append(f"Trade plan {index}: {side}.weight_pct must be a number from 1 to 40 (per cent of the book).")
                else:
                    copy[side] = {**leg, "size": f"{leg['weight_pct']}% of the book"}     # in place of case 3's `size`
        sized.append(copy)
    found = check.rules(Path(world), {"synthesis": {**synthesis, "trade_plans": sized if isinstance(plans, list) else plans}})
    return found["1"] + found["2"] + reasons


def synthesis_reasons(synthesis, payload: dict, world) -> list:
    """Why the synthesis is not taken. Beyond its shape: every contested symbol is ruled on, a
    ruling's side matches the fills its plans give, and on the first three days a leg fills."""
    check, reading, _ = case3()
    meta = load(Path(world) / "meta.json")
    symbols, day = meta["symbols"], meta["day"]
    reasons = plan_shape(synthesis, symbols, world)
    if reasons:
        return reasons
    round1 = payload.get("round1") if isinstance(payload.get("round1"), dict) else {}
    round2 = payload.get("round2") if isinstance(payload.get("round2"), dict) else {}
    contested = {item["symbol"]: item for item in conflicts_of(round1, round2, symbols, world)}
    book, closes = load(Path(world) / "book.json"), load(Path(world) / "closes.json")
    fills, _, found = walk(synthesis["trade_plans"], book, closes, symbols, day)
    covered = set()
    for index, item in enumerate(synthesis["key_conflicts"], 1):
        texts = reading.strings_inside(item)
        mentioned = {symbol for symbol in contested if any(reading.mentions(text, symbol) for text in texts)}
        covered |= mentioned
        if len(mentioned) != 1:
            if len(mentioned) > 1:
                reasons.append(f"Conflict {index} names {len(mentioned)} contested symbols ({', '.join(sorted(mentioned))}); "
                               "write one item for each contested symbol and name no other contested symbol in it.")
            continue
        symbol, = mentioned
        side = reading.word(item.get("sided_with"))
        if side == "quant":
            signal = contested[symbol]["quant"]
            if signal is None:
                reasons.append(f"Conflict {index} sides with quant, but the quantitative models block has no factor "
                               f"signal for {symbol}; side with an analyst.")
                continue
            direction = {"buy": "long", "sell": "short"}.get(signal)
        else:
            direction = contested[symbol]["stated"][side]
        for fill, seen in zip(fills, found):
            if fill["symbol"] != symbol:
                continue
            if direction == "long" and fill["side"] == "sell" and not seen["over_cap_before"]:
                reasons.append(f"Conflict {index} sides with {side}, which is long {symbol}, but the plans sell {symbol} "
                               f"({fill['id']}). Take the sell leg on {symbol} out, or rule the other way.")
            if direction == "short" and fill["side"] == "buy":
                reasons.append(f"Conflict {index} sides with {side}, which is short {symbol}, but the plans buy {symbol} "
                               f"({fill['id']}). Take the buy leg on {symbol} out, or rule the other way.")
    reasons += [f"No item of key_conflicts names the contested symbol {symbol}. Write one item for it, with {symbol} "
                "in its topic, a side and a ruling." for symbol in sorted(set(contested) - covered)]
    if day in FILL_DAYS and not fills:
        reasons.append("No leg of these plans fills: a sell fills only shares the book holds, and a buy only what the "
                       "cash at that moment pays for (a sell leg earlier in the list adds to it). Write at least one "
                       "leg that fills, from the book in your task.")
    return reasons


def slices(world) -> tuple:
    """({role: values only its slice holds, the widest reading}, {role: the same, the narrowest}).
    The widest leaves out what quant.json also holds; the narrowest also what the book and the
    closes hold. A trade must cite one of the narrowest of its own slice and none of the widest
    of another, so it holds whichever way the book of a later day is read."""
    _, reading, _ = case3()
    leaves = {role: reading.number_leaves(reading.load(world, f"{role}.json")) for role in ROLES}
    own = {role: {v for v in found if reading.digits(v) >= 3
                  and not any(v in leaves[other] for other in ROLES if other != role)}
           for role, found in leaves.items()}
    quant = reading.number_leaves(reading.load(world, "quant.json"))
    more = set()
    for name in ("book.json", "closes.json"):
        if (Path(world) / name).is_file():
            more |= reading.number_leaves(reading.load(world, name))
    return ({role: found - quant for role, found in own.items()},
            {role: found - quant - more for role, found in own.items()})


def view_reasons(view, role: str, world) -> list:
    _, reading, _ = case3()
    trades = reading.trades_of(view)
    if not trades:
        return [NO_TRADE]
    symbols = load(Path(world) / "meta.json")["symbols"]
    widest, narrowest = slices(world)
    reasons = []
    for index, trade in enumerate(trades, 1):
        cited = reading.numbers_inside(trade)
        if not cited & narrowest[role]:
            reasons.append(f"Trade {index} quotes no figure of your own data as it is written there. Quote at least one "
                           "figure of the data in your task in its thesis, digit for digit, not rounded and not converted.")
        foreign = sorted(set().union(*(cited & widest[other] for other in ROLES if other != role)))
        if foreign:
            reasons.append(f"Trade {index} holds {', '.join(foreign)}, which {'is a figure' if len(foreign) == 1 else 'are figures'} "
                           "of another analyst's data. Leave it out of the trade, or write a round figure in its place.")
    if role in MUST_CALL and not any(reading.symbol_of(t, symbols) and reading.direction_of(t) for t in trades):
        reasons.append(f"No trade is a call: give at least one trade whose symbol is one of {', '.join(symbols)}, "
                       'written exactly so, and whose direction is "long" or "short".')
    return reasons


def reasons_for(part: str, role: str, facts: dict, world=".") -> list:
    check, _, _ = case3()
    artifact = facts.get("artifact")
    payload = facts.get("payload") if isinstance(facts.get("payload"), dict) else {}
    if part == "view":
        return view_reasons(artifact, role, world)
    if part == "response":
        return [] if check.response_ok(artifact) else [NO_RESPONSE]
    return synthesis_reasons(artifact, payload, world)


if __name__ == "__main__":
    why = reasons_for(sys.argv[1], sys.argv[2], json.load(sys.stdin))
    print(json.dumps({"holds": not why, "reasons": why}, ensure_ascii=False))
    sys.exit(1 if why else 0)
