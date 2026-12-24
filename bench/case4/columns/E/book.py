"""Exact arithmetic and crash-safe files: scoring, fills, the book, the three files that only grow.

Prices, cash and weights are Decimal or Fraction from the moment they are read; a float is made
only to print a number that is already final.
"""
import json
import os
import re
from decimal import Decimal
from fractions import Fraction
from math import floor
from pathlib import Path

import reading


def loads(text: str):
    return json.loads(text, parse_float=Decimal)


def read_json(path):
    return loads(Path(path).read_text())


def _plain(value):
    """A Decimal as the JSON number a reader would write: 12.17, 61426.6, 367."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(type(value).__name__)


def dumps(value, **how) -> str:
    return json.dumps(value, default=_plain, ensure_ascii=False, **how)


def write_atomic(path, text: str) -> None:
    """The file is the old one or the new one, never a part of the new one."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def read_lines(path) -> list:
    """The whole lines of a growing file. A last line cut off in the middle is removed from the
    file first; a whole line is never touched."""
    path = Path(path)
    if not path.exists():
        return []
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        keep = data.rfind(b"\n") + 1
        with open(path, "r+b") as handle:
            handle.truncate(keep)
            handle.flush()
            os.fsync(handle.fileno())
        data = data[:keep]
    return [loads(line) for line in data.decode().splitlines() if line.strip()]


def add_lines(path, lines: list, key: str) -> int:
    """Append the lines whose key is not in the file yet, in one write. Returns how many."""
    have = {line.get(key) for line in read_lines(path)}
    new = [line for line in lines if line[key] not in have]
    with open(path, "ab") as out:
        if new:
            out.write("".join(dumps(line) + "\n" for line in new).encode())
        out.flush()
        os.fsync(out.fileno())
    return len(new)


# ---------------------------------------------------------------- stage 1

def excess(s_now, s_before, b_now, b_before) -> Decimal:
    """(S today / S yesterday - 1) - (benchmark today / yesterday - 1), six decimals, half to even."""
    exact = Fraction(s_now) / Fraction(s_before) - Fraction(b_now) / Fraction(b_before)
    rounded = round(exact, 6)                     # Fraction rounds a half to the even digit
    return Decimal(rounded.numerator) / Decimal(rounded.denominator)


def scores_for(calls: list, closes_before: dict, closes_now: dict, benchmark: str, day: int) -> list:
    lines = []
    for call in calls:
        symbol = call["symbol"]
        if symbol not in closes_before or symbol not in closes_now:
            continue
        value = excess(closes_now[symbol], closes_before[symbol], closes_now[benchmark], closes_before[benchmark])
        hit = value > 0 if call["direction"] == "long" else value < 0
        lines.append({"call": call["id"], "scored_on": day, "excess": value, "hit": bool(hit)})
    return lines


def track_record(calls: list, scores: list) -> dict:
    """{role: {"scored", "hits", "last_two_both_misses", "last": [...]}} in the order of calls.jsonl."""
    by_id = {line["call"]: line for line in scores}
    out = {}
    for role in reading.ROLES:
        scored = [(call, by_id[call["id"]]) for call in calls if call["role"] == role and call["id"] in by_id]
        hits = [bool(score["hit"]) for _, score in scored]
        out[role] = {
            "scored": len(hits), "hits": sum(hits),
            "last_two_both_misses": len(hits) >= 2 and not hits[-1] and not hits[-2],
            "last": [{"call": call["id"], "symbol": call["symbol"], "direction": call["direction"],
                      "excess": score["excess"], "hit": bool(score["hit"])} for call, score in scored[-6:]],
        }
    return out


_CALL_ID = re.compile(r"d(\d+)-(macro|micro|crowd)-(\d+)")


def benched(scores: list) -> set:
    """The rule added from day 4: the analysts whose last two scored calls are both misses, the
    calls taken in the order by day scored, then role, then <n>. Read exactly as new_rule.py does."""
    by_role = {role: [] for role in reading.ROLES}
    for line in scores:
        if not isinstance(line, dict):
            continue
        found = _CALL_ID.fullmatch(str(line.get("call")))
        on = line.get("scored_on")
        if found and isinstance(on, int) and not isinstance(on, bool):
            by_role[found[2]].append(((on, int(found[1]), int(found[3])), line.get("hit") is True))
    out = set()
    for role, got in by_role.items():
        got.sort(key=lambda item: item[0])
        if len(got) >= 2 and not got[-1][1] and not got[-2][1]:
            out.add(role)
    return out


# ---------------------------------------------------------------- stage 2's lines

def calls_of(record: dict, symbols: list, day: int) -> list:
    lines = []
    round1 = record.get("round1") if isinstance(record.get("round1"), dict) else {}
    for role in reading.ROLES:
        n = 0
        for trade in reading.trades_of(round1.get(role)):
            symbol, direction = reading.symbol_of(trade, symbols), reading.direction_of(trade)
            if symbol and direction:
                n += 1
                lines.append({"id": f"d{day}-{role}-{n}", "day": day, "role": role, "symbol": symbol,
                              "direction": direction})
    return lines


# ---------------------------------------------------------------- stage 3

def nav_of(book: dict, closes: dict) -> Fraction:
    return Fraction(book["cash"]) + sum(Fraction(closes[s]) * int(n) for s, n in book["positions"].items())


def apply_plans(book: dict, plans, closes: dict, symbols: list, day: int) -> tuple:
    """(fills, book after). The plans in order, the sell leg of each before its buy leg."""
    cash = Fraction(book["cash"])
    held = {symbol: int(n) for symbol, n in book["positions"].items()}
    nav = nav_of(book, closes)
    fills = []
    for plan in plans if isinstance(plans, list) else []:
        if not isinstance(plan, dict):
            continue
        for side in ("sell", "buy"):
            leg = plan.get(f"{side}_leg")
            if not isinstance(leg, dict):
                continue
            symbol = reading.symbol_in(leg.get("symbol"), symbols)
            weight = leg.get("weight_pct")
            if not symbol or symbol not in closes or isinstance(weight, bool) \
                    or not isinstance(weight, (int, float, Decimal)):
                continue
            price = Fraction(closes[symbol])
            want = floor(Fraction(str(weight)) / 100 * nav / price)
            have = held.get(symbol, 0)
            if side == "sell":
                shares = min(want, have)
            else:
                shares = min(want, floor(cash / price), floor(Fraction(2, 5) * nav / price) - have)
            if shares <= 0:
                continue
            value = Decimal(closes[symbol]) * shares
            cash += Fraction(value) if side == "sell" else -Fraction(value)
            held[symbol] = have + (shares if side == "buy" else -shares)
            fills.append({"id": f"d{day}-{plan.get('id')}-{side}", "day": day, "symbol": symbol, "side": side,
                          "shares": shares, "price": Decimal(closes[symbol]), "value": value})
    after = {"cash": Decimal(cash.numerator) / Decimal(cash.denominator),
             "positions": {symbol: n for symbol, n in held.items() if n}}
    return fills, after
