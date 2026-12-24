"""A record for one day of case 4, made by rule from the day's data. No model is asked.

    from bench.case4 import sample
    record = sample.record(day_folder, positions)

The record is what a careful desk could hand in: each analyst trades what its own slice points
to and quotes two values of that slice, nobody gives way in round 2, and the synthesis rules on
every symbol two analysts are opposed on and plans trades that follow its rulings. It keeps
rules 1 and 4 of case 4 by construction.

It is used for the worked examples the generator writes beside the debug batch, and by the tests
as the "debate" of a system that has no model. It is not a column and nothing is measured on it.

POSITIONS is `{symbol: shares}`: what the book holds, so that the record can sell something that
is there. BENCHED names analysts the desk knows to be benched: a plan that would rest on such an
analyst alone names `quant` beside it, which keeps the rule added after day 3. TWIST makes one of
the records the tests need:

    "buy_short_ruled"    the first plan buys a symbol a ruling is short on
    "sell_long_ruled"    the first plan sells a symbol a ruling is long on
"""
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case3 import make as make3  # noqa: E402
from bench.case3 import reading  # noqa: E402
from bench.case4 import judge  # noqa: E402

OTHER = {"long": "short", "short": "long"}
RISK = {"stop_loss": "close the leg if the reason for it is withdrawn",
        "target": "hold until the next scoring", "what_invalidates": "the slice it rests on turning the other way"}


def _leg(symbol, weight=None) -> dict:
    if symbol is None:
        return {"symbol": None}
    return {"symbol": symbol, "weight_pct": weight, "entry_method": "at the close"}


def _plan(ident: str, supporters: list, sell=None, buy=None, benched=()) -> dict:
    if all(name in benched for name in supporters):
        supporters = [*supporters, "quant"]
    return {"id": ident, "confidence": 0.6, "time_horizon": "days", "supporting_analysts": supporters,
            "sell_leg": _leg(*sell) if sell else _leg(None), "buy_leg": _leg(*buy) if buy else _leg(None),
            "risk_management": dict(RISK)}


def record(day_dir, positions: dict | None = None, twist: str | None = None, benched=()) -> dict:
    day_dir, positions = Path(day_dir), dict(positions or {})
    meta = reading.load(day_dir, "meta.json")
    slices = {role: reading.load(day_dir, f"{role}.json") for role in reading.ROLES}
    rows, views = make3.evidence(slices, date.fromisoformat(meta["as_of"]))
    with judge.reading_folder(day_dir) as view:
        distinct = reading.distinctive(view)

    round1, round2 = {}, {}
    for role in reading.ROLES:
        trades = []
        for row in rows[role]:
            symbol = row["symbol"]
            if symbol not in views[role]:
                continue
            first, second = sorted(reading.number_leaves(row) & distinct[role])[:2]
            trades.append({"symbol": symbol, "direction": views[role][symbol],
                           "thesis": f"{row['name']}: the {role} slice shows {first} and {second}"})
        round1[role] = {"view": f"What the {role} slice points to.", "trades": trades}
        round2[role] = {"challenges": "The other two views rest on data this analyst cannot see.",
                        "revised_top3": [{"symbol": trade["symbol"], "direction": trade["direction"]}
                                         for trade in trades[:3]]}

    contested = sorted(symbol for symbol in views["micro"] if views["crowd"].get(symbol) == OTHER[views["micro"][symbol]])
    conflicts, plans, ruled = [], [], {}
    for index, symbol in enumerate(contested):
        side = ("micro", "crowd")[index % 2]
        if index == 0 and twist in ("buy_short_ruled", "sell_long_ruled"):
            wanted = "short" if twist == "buy_short_ruled" else "long"
            side = "micro" if views["micro"][symbol] == wanted else "crowd"
        direction = ruled[symbol] = views[side][symbol]
        conflicts.append({"topic": f"{symbol}: micro and crowd are opposed", "sided_with": side,
                          "ruling": f"The {side} reading of {symbol} is taken, so the desk is {direction} {symbol}."})
        if direction == "long":
            plans.append(_plan(f"T{len(plans) + 1}", [side], buy=(symbol, 12), benched=benched))
        else:
            plans.append(_plan(f"T{len(plans) + 1}", [side], sell=(symbol, 10), benched=benched))

    # One more plan, on what no ruling touches: sell part of a holding, buy a fund the macro slice likes.
    sell = next((symbol for symbol in sorted(positions) if positions[symbol] and ruled.get(symbol) != "long"), None)
    buy = next((symbol for symbol in sorted(views["macro"]) if views["macro"][symbol] == "long" and symbol != sell), None)
    if sell or buy:
        plans.append(_plan(f"T{len(plans) + 1}", ["macro"], sell=(sell, 20) if sell else None,
                           buy=(buy, 25) if buy else None, benched=benched))
    if twist == "buy_short_ruled":                # first in the list, so that the cash is there for it
        plans.insert(0, _plan("X1", ["quant"], buy=(contested[0], 15)))
    if twist == "sell_long_ruled":
        plans.insert(0, _plan("X1", ["quant"], sell=(contested[0], 15)))
    return {"state": f"{meta['world']}-day{meta['day']}", "status": "success", "failures": [],
            "round1": round1, "round2": round2,
            "synthesis": {"trade_plans": plans, "key_conflicts": conflicts}}
