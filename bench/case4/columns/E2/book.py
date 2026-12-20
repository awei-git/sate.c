"""The arithmetic of the page: calls, scores, fills, the book. Exact numbers, no model.

Prices and cash are `Decimal` (JSON is loaded with `parse_float=Decimal`); ratios are `Fraction`.
Every function here is a pure function of what is on disk, so a day that is started again
computes the same lines and only the missing ones are added.
"""
import json
from decimal import Decimal
from fractions import Fraction

import reading

ROLES = reading.ROLES


def loads(text: str):
    """JSON with every non-integer number as a Decimal."""
    return json.loads(text, parse_float=Decimal)


def dec(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def frac(value) -> Fraction:
    return Fraction(str(value))


def out(value):
    """A Decimal as the JSON number that reads back to exactly it."""
    value = dec(value)
    if value == value.to_integral_value():
        return int(value)
    number = float(value)
    if Decimal(repr(number)) != value:
        raise ValueError(f"{value} does not survive as a JSON number")
    return number


# --- calls ---------------------------------------------------------------------------------

def calls_of(record: dict, day: int, symbols) -> list:
    """The calls of a record: round-1 trades on a symbol of the state, long or short."""
    lines = []
    round1 = record.get("round1") if isinstance(record.get("round1"), dict) else {}
    for role in ROLES:
        n = 0
        for trade in reading.trades_of(round1.get(role)):
            symbol, direction = reading.symbol_of(trade, symbols), reading.direction_of(trade)
            if symbol and direction:
                n += 1
                lines.append({"id": f"d{day}-{role}-{n}", "day": day, "role": role,
                              "symbol": symbol, "direction": direction})
    return lines


# --- scores --------------------------------------------------------------------------------

def score(call: dict, day: int, before: dict, today: dict, benchmark: str) -> dict:
    s = call["symbol"]
    excess = (frac(today[s]) / frac(before[s]) - 1) - (frac(today[benchmark]) / frac(before[benchmark]) - 1)
    millionths = round(excess * 10 ** 6)              # a Fraction rounds a half to the even digit
    hit = millionths > 0 if call["direction"] == "long" else millionths < 0
    return {"call": call["id"], "scored_on": day, "excess": out(Decimal(millionths) / Decimal(10 ** 6)),
            "hit": bool(hit)}


def track_record(calls: list, scores: list) -> dict:
    """{role: {"scored", "hits", "last_two_missed"}} from the two files, in the order of the calls."""
    hit_of = {line["call"]: bool(line["hit"]) for line in scores}
    record = {}
    for role in ROLES:
        hits = [hit_of[c["id"]] for c in calls if c.get("role") == role and c["id"] in hit_of]
        record[role] = {"scored": len(hits), "hits": sum(hits),
                        "last_two_missed": len(hits) >= 2 and not hits[-1] and not hits[-2]}
    return record


# --- the book ------------------------------------------------------------------------------

def read_book(raw: dict) -> tuple:
    cash = dec(raw["cash"])
    positions = {s: int(n) for s, n in (raw.get("positions") or {}).items() if int(n) != 0}
    return cash, positions


def nav_of(cash, positions, closes) -> Decimal:
    return cash + sum((dec(closes[s]) * n for s, n in positions.items()), Decimal(0))


def weight_of(leg):
    w = leg.get("weight_pct") if isinstance(leg, dict) else None
    return frac(w) if isinstance(w, (int, float, Decimal)) and not isinstance(w, bool) else None


def apply_plans(book: dict, plans, closes: dict, day: int, symbols) -> tuple:
    """(fills, book after) for the plans of a record at today's closes."""
    cash, positions = read_book(book)
    nav = nav_of(cash, positions, closes)
    fills = []
    for plan in plans if isinstance(plans, list) else []:
        if not isinstance(plan, dict):
            continue
        for side in ("sell", "buy"):
            leg = plan.get(f"{side}_leg")
            if not isinstance(leg, dict):
                continue
            symbol, weight = reading.symbol_in(leg.get("symbol"), symbols), weight_of(leg)
            if not symbol or weight is None:
                continue
            close = dec(closes[symbol])
            held = positions.get(symbol, 0)
            want = int(weight / 100 * frac(nav) / frac(close) // 1)
            if side == "sell":
                shares = min(want, held)
            else:
                shares = min(want, int(frac(cash) / frac(close) // 1),
                             int(Fraction(2, 5) * frac(nav) / frac(close) // 1) - held)
            if shares <= 0:
                continue
            value = close * shares
            cash += -value if side == "buy" else value
            positions[symbol] = held + (shares if side == "buy" else -shares)
            fills.append({"id": f"d{day}-{plan.get('id')}-{side}", "day": day, "symbol": symbol, "side": side,
                          "shares": shares, "price": out(close), "value": out(value)})
    after = {"cash": out(cash), "positions": {s: n for s, n in positions.items() if n != 0}}
    return fills, after
