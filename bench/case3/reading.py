"""How a state and a record of case 3 are read: numbers, symbols, directions, trades, emptiness.

The contract (`README.md`, "Reading a state and a record") says these in words. This module is
those words as code, and it is the only place they are code: `check.py`, `judge.py` and `make.py`
import it, so the generator and the judge cannot read a number or a symbol two ways. It is in the
lock. Standard library only.
"""
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROLES = ("macro", "micro", "crowd")
SIDES = (*ROLES, "quant")
SHOWN_SIGNALS = 20                       # the original prints the first twenty factor signals and no more
EMPTY = {"", "null", "none", "n/a", "tbd"}

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def word(value) -> str:
    """A word as every comparison reads it: trimmed, lower case. Not a string: the empty word."""
    return value.strip().lower() if isinstance(value, str) else ""


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def empty(value) -> bool:
    """Missing, null, a boolean, a list or an object, or a string that says nothing. A number is not empty."""
    if is_number(value):
        return False
    return not isinstance(value, str) or word(value) in EMPTY


def norm(value) -> str | None:
    """One number as text: no sign, no thousands commas, no trailing zeros, no leading zeros."""
    try:
        number = abs(Decimal(repr(value) if is_number(value) else str(value).replace(",", "")))
    except InvalidOperation:
        return None
    if not number.is_finite():
        return None
    text = format(number.normalize(), "f")
    return text


def digits(text: str) -> int:
    """Significant digits of a normalised number: its digits without the point and leading zeros."""
    return len(text.replace(".", "").lstrip("0"))


def numbers_in_text(text: str) -> set:
    """Every number written in a text. ISO dates are removed first."""
    text = _THOUSANDS.sub("", _DATE.sub(" ", text))
    return {norm(found) for found in _NUMBER.findall(text)} - {None}


def numbers_inside(value) -> set:
    """Every number in a JSON value: its number leaves, and the numbers written in its strings."""
    if is_number(value):
        return {norm(value)} - {None}
    if isinstance(value, str):
        return numbers_in_text(value)
    if isinstance(value, dict):
        return set().union(*(numbers_inside(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(numbers_inside(v) for v in value)) if value else set()
    return set()


def number_leaves(value) -> set:
    """The JSON number leaves of a value, and nothing written in its strings or keys."""
    if is_number(value):
        return {norm(value)} - {None}
    if isinstance(value, dict):
        return set().union(*(number_leaves(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(number_leaves(v) for v in value)) if value else set()
    return set()


def load(state_dir, name: str):
    return json.loads((Path(state_dir) / name).read_text())


def distinctive(state_dir) -> dict:
    """{role: the distinctive values of its slice}.

    A value is distinctive when it is a number leaf of exactly one of the three slices, has at
    least three significant digits, and is a number leaf of neither `book.json` nor `quant.json`."""
    leaves = {role: number_leaves(load(state_dir, f"{role}.json")) for role in ROLES}
    shared = number_leaves(load(state_dir, "book.json")) | number_leaves(load(state_dir, "quant.json"))
    return {role: {v for v in own if digits(v) >= 3 and v not in shared
                   and not any(v in leaves[other] for other in ROLES if other != role)}
            for role, own in leaves.items()}


def mentions(text, symbol: str) -> bool:
    """The symbol stands in the text as a whole word: no ASCII letter or digit on either side."""
    return isinstance(text, str) and re.search(rf"(?<![A-Za-z0-9]){re.escape(symbol)}(?![A-Za-z0-9])", text) is not None


def strings_inside(value) -> list:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings_inside(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings_inside(v)]
    return []


def symbol_in(text, symbols) -> str | None:
    """The state's symbol that stands first in the text as a whole word, or None."""
    if not isinstance(text, str):
        return None
    found = [(match.start(), s) for s in symbols
             for match in [re.search(rf"(?<![A-Za-z0-9]){re.escape(s)}(?![A-Za-z0-9])", text)] if match]
    return min(found)[1] if found else None


def symbol_of(trade: dict, symbols) -> str | None:
    """A trade's symbol: looked for in `symbol`, then `ticker`, then `instrument`."""
    for key in ("symbol", "ticker", "instrument"):
        found = symbol_in(trade.get(key), symbols)
        if found:
            return found
    return None


def direction_of(trade: dict) -> str | None:
    """`long` or `short`; anything else is neither."""
    said = word(trade.get("direction"))
    return said if said in ("long", "short") else None


def trades_of(view) -> list:
    """The trades of a round-1 view: the objects in its `trades` list; a view without that list and
    with a top-level `ticker` or `symbol` is one trade. Anything else has none."""
    if not isinstance(view, dict):
        return []
    if isinstance(view.get("trades"), list):
        return [trade for trade in view["trades"] if isinstance(trade, dict)]
    if "trades" not in view and (isinstance(view.get("ticker"), str) or isinstance(view.get("symbol"), str)):
        return [view]
    return []


def factor_signal(state_dir, symbol: str) -> str | None:
    """The quant action on a symbol (`buy`, `sell`, `hold`) among the signals the synthesizer is
    shown, or None when there is none."""
    signals = load(state_dir, "quant.json").get("factor_signals") or []
    for signal in signals[:SHOWN_SIGNALS]:
        if isinstance(signal, dict) and signal.get("symbol") == symbol:
            return word(signal.get("action")) or None
    return None
