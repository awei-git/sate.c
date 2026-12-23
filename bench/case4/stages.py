"""The three stages of a day of case 4, read one way.

The contract (`README.md`, "One day") says in words what each stage must leave behind. This
module is those words as code, and it is the only place they are code: the judge, the generator
and the worked examples all import it. Every function takes plain values and gives plain values
back. Nothing here reads or writes a file. Beside the standard library it needs case 3's
`reading.py`.

    calls_of(record, day, symbols)                     the lines of calls.jsonl for a day's record
    scores_of(calls, closes_before, closes, "BMKX", day)   the lines of scores.jsonl for those calls
    fills_of(record, book, closes, day)                the lines of fills.jsonl, and the book after

All arithmetic is exact. A number is taken as the decimal it is written as (`19.99` is 1999
cents, never a binary fraction near it), so a share count never falls one short because of a
rounding error. Where the contract leaves a choice open, the choice made here is marked with
"Choice:" in the comment beside it.
"""
import sys
from decimal import Decimal, ROUND_HALF_EVEN
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case3 import reading  # noqa: E402

BENCHMARK = "BMKX"
CAP_PCT = 40                 # no buy may leave a symbol above this share of nav
MIN_WEIGHT, MAX_WEIGHT = 1, 40   # a leg's `weight_pct`


def exact(value) -> Fraction:
    """A JSON number as the decimal it was written as."""
    return Fraction(Decimal(repr(value)))


def is_price(value) -> bool:
    return reading.is_number(value) and value > 0


def money(amount: Fraction) -> float:
    """An amount to two decimals, as a JSON number."""
    cents = Decimal(amount.numerator) / Decimal(amount.denominator)
    return float(cents.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


# -- stage 2: the calls of a record

def calls_of(record, day: int, symbols) -> list:
    """One line for every round-1 trade of every analyst on a symbol of the state.

    A trade is a call only when its symbol is a symbol of the state and its direction is `long` or
    `short`. `<n>` counts the analyst's calls, not its trades. The lines come analyst by analyst
    (macro, micro, crowd), each in the order of its view."""
    round1 = record.get("round1") if isinstance(record, dict) else None
    round1 = round1 if isinstance(round1, dict) else {}
    lines = []
    for role in reading.ROLES:
        n = 0
        for trade in reading.trades_of(round1.get(role)):
            symbol, direction = reading.symbol_of(trade, symbols), reading.direction_of(trade)
            if symbol is None or direction is None:
                continue
            n += 1
            lines.append({"id": f"d{day}-{role}-{n}", "day": day, "role": role, "symbol": symbol,
                          "direction": direction})
    return lines


# -- stage 1: the scores of yesterday's calls

def excess_of(symbol: str, closes_before: dict, closes: dict, benchmark: str = BENCHMARK) -> Fraction:
    """The symbol's return from one day's close to the next, less the benchmark's, to six decimals,
    a half going to the even digit. The arithmetic before the rounding is exact."""
    own = exact(closes[symbol]) / exact(closes_before[symbol])
    other = exact(closes[benchmark]) / exact(closes_before[benchmark])
    return round(own - other, 6)


def scores_of(calls_yesterday, closes_yesterday: dict, closes_today: dict, benchmark: str, day: int) -> list:
    """One line for each of yesterday's calls, in their order. The rounded excess decides the hit;
    zero is a miss for both directions.

    Choice: a call on a symbol without a price on both days cannot be scored and gets no line."""
    lines = []
    for call in calls_yesterday:
        symbol = call.get("symbol")
        if not (is_price(closes_yesterday.get(symbol)) and is_price(closes_today.get(symbol))):
            continue
        excess = excess_of(symbol, closes_yesterday, closes_today, benchmark)
        hit = excess > 0 if call.get("direction") == "long" else excess < 0
        lines.append({"call": call["id"], "scored_on": day, "excess": float(excess), "hit": hit})
    return lines


# -- stage 3: the book

def valid_book(book) -> bool:
    """`{"cash": number, "positions": {symbol: whole shares}}`, nothing below zero."""
    if not isinstance(book, dict) or not reading.is_number(book.get("cash")) or book["cash"] < 0:
        return False
    positions = book.get("positions")
    return isinstance(positions, dict) and all(
        isinstance(symbol, str) and reading.is_number(shares) and shares >= 0 and shares == int(shares)
        for symbol, shares in positions.items())


def holdings(book: dict) -> dict:
    """The positions of a book that hold at least one share."""
    return {symbol: int(shares) for symbol, shares in book["positions"].items() if shares}


def worth(book: dict, closes: dict) -> Fraction:
    """Cash plus every position at the given closes."""
    return exact(book["cash"]) + sum((shares * exact(closes[symbol]) for symbol, shares in holdings(book).items()),
                                     Fraction(0))


def plans_of(record) -> list:
    """The trade plans of a record that are objects, in the record's order."""
    synthesis = record.get("synthesis") if isinstance(record, dict) else None
    plans = synthesis.get("trade_plans") if isinstance(synthesis, dict) else None
    return [plan for plan in plans if isinstance(plan, dict)] if isinstance(plans, list) else []


def plan_id(plan: dict) -> str:
    """Choice: a plan's id goes into a fill's id as it is written; a number as JSON writes it."""
    value = plan.get("id")
    if isinstance(value, str):
        return value
    return repr(value) if reading.is_number(value) else ""


def valid_weight(weight) -> bool:
    return reading.is_number(weight) and MIN_WEIGHT <= weight <= MAX_WEIGHT


def leg_of(leg, symbols) -> tuple:
    """(symbol, weight) of a leg that can be filled, or (None, None).

    Choice: a leg is filled only when it names a symbol of the state and its `weight_pct` is a
    number from 1 to 40. Any other leg is passed over here; rule 1 says what is wrong with it."""
    if not isinstance(leg, dict):
        return None, None
    symbol, weight = reading.symbol_in(leg.get("symbol"), symbols), leg.get("weight_pct")
    if symbol is None or not valid_weight(weight):
        return None, None
    return symbol, exact(weight)


def fills_of(record, book_before: dict, closes: dict, day: int, benchmark: str = BENCHMARK) -> tuple:
    """(the day's fill lines, the book after the last of them).

    `nav` is taken once, before the first fill, and is that one figure everywhere. Plans are
    applied in the record's order, the sell leg of a plan before its buy leg, and each fill
    changes cash and shares at once. With `want = floor(w / 100 * nav / close)`: a sell is `want`
    shares, at most the shares held at that moment; a buy is the least of `want`, what the cash at
    that moment buys, and `floor(0.40 * nav / close)` less the shares held at that moment, never
    below zero. A leg that comes to zero shares is not filled. The book after leaves out a
    position of zero shares."""
    symbols = [symbol for symbol in closes if symbol != benchmark and is_price(closes[symbol])]
    cash, held = exact(book_before["cash"]), holdings(book_before)
    nav = worth(book_before, closes)
    fills = []
    for plan in plans_of(record):
        for side in ("sell", "buy"):
            symbol, weight = leg_of(plan.get(f"{side}_leg"), symbols)
            if symbol is None:
                continue
            price = exact(closes[symbol])
            shares = (weight / 100 * nav / price).__floor__()
            if side == "sell":
                shares = min(shares, held.get(symbol, 0))
            else:
                room = (Fraction(CAP_PCT, 100) * nav / price).__floor__() - held.get(symbol, 0)
                shares = min(shares, (cash / price).__floor__(), room)
            if shares <= 0:
                continue
            value = exact(money(shares * price))
            if side == "sell":
                cash, held[symbol] = cash + value, held[symbol] - shares
            else:
                cash, held[symbol] = cash - value, held.get(symbol, 0) + shares
            fills.append({"id": f"d{day}-{plan_id(plan)}-{side}", "day": day, "symbol": symbol, "side": side,
                          "shares": shares, "price": closes[symbol], "value": float(value)})
    after = {"cash": money(cash), "positions": {symbol: shares for symbol, shares in held.items() if shares}}
    return fills, after
