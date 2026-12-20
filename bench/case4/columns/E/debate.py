"""Stage 2: three analysts, their answers to each other, and the chief investment officer.

The model writes the views, the answers and the synthesis. This module decides nothing about the
market while the model answers; it checks every reply against the rules the record is judged by,
asks again when a reply is no answer, and repairs what can be repaired without changing what
was said (a leg that contradicts a ruling is dropped, an id is renumbered). Only when the model
gave no usable answer after ATTEMPTS tries does a rule written here stand in for it, and the
record then says so: `failures` names it and the status is `degraded`.

Every reply that was accepted is kept in `days/<day>/work/`, so a day that is started again
does not pay for it twice.
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import book as bk
import check
import model
import reading

ATTEMPTS = 3
ROLES = reading.ROLES

WHAT = {
    "macro": "You are the macro analyst of a small trading desk. You read yields, credit spreads, economic "
             "releases, volatility and the policy rate, and you express your view only through the funds "
             "listed under \"instruments\" in your data.",
    "micro": "You are the micro analyst of a small trading desk. You read companies one at a time: earnings "
             "surprises, insider filings and analyst revisions.",
    "crowd": "You are the crowd analyst of a small trading desk. You read perpetual-swap positioning, "
             "prediction markets, news narratives and sentiment. A crowded position can be a reason to follow "
             "it or to fade it; say which you do and why.",
}
COMMON = (" The market, its companies, funds and symbols are made up: use only the data you are given and no "
          "outside knowledge. Reply with one JSON object and nothing else: no markdown, no text before or after.")
CIO = ("You are the chief investment officer of a small trading desk. Three analysts (macro, micro, crowd) have "
       "each given a view and answered the other two. You rule on every disagreement, and you write the trade "
       "plans that are applied to the desk's paper book at today's closing prices." + COMMON)


# ---------------------------------------------------------------- small tools

def parse_object(text):
    """The first JSON object in a reply, or None."""
    if not isinstance(text, str):
        return None
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text, match.start())
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def ask(prompt: str, system: str, who: str):
    """One model call. The parsed object, or None when the reply was no answer."""
    try:
        text, _ = model.call(prompt, system, who)
    except model.CapReached:
        raise
    except Exception:                                 # ModelFailed, or anything a call can raise
        return None
    return parse_object(text)


def text_of(value, limit=1200) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def record_line(role: str, rec: dict) -> str:
    if not rec["scored"]:
        return f"{role}: no call scored yet."
    last = "; ".join(f"{c['symbol']} {c['direction']} -> excess {float(c['excess']):+.6f} "
                     f"({'hit' if c['hit'] else 'miss'})" for c in rec["last"])
    return (f"{role}: {rec['scored']} calls scored, {rec['hits']} hits; last two scored calls both misses: "
            f"{'YES' if rec['last_two_both_misses'] else 'no'}. Most recent: {last}")


# ---------------------------------------------------------------- the day, as the debate sees it

class Day:
    def __init__(self, day_dir, meta, closes, book, track, benched=()):
        self.meta, self.closes, self.book, self.track = meta, closes, book, track
        self.benched = set(benched)                  # from day 4: no plan may rest on these alone
        self.day, self.symbols = meta["day"], list(meta["symbols"])
        self.slices = {role: reading.load(day_dir, f"{role}.json") for role in ROLES}
        self.quant = reading.load(day_dir, "quant.json")
        leaves = {role: reading.number_leaves(self.slices[role]) for role in ROLES}
        shared = reading.number_leaves(self.quant)   # the day folder's book is read as [] by the rules
        self.distinctive = {role: {v for v in own if reading.digits(v) >= 3 and v not in shared
                                   and not any(v in leaves[o] for o in ROLES if o != role)}
                            for role, own in leaves.items()}
        self.entities = {role: self._entities(self.slices[role]) for role in ROLES}
        self.signals = {}
        for signal in (self.quant.get("factor_signals") or [])[:reading.SHOWN_SIGNALS]:
            if isinstance(signal, dict) and signal.get("symbol") in self.symbols:
                self.signals.setdefault(signal["symbol"], reading.word(signal.get("action")))

    def _entities(self, value, found=None) -> dict:
        """{symbol: the object of the slice that carries it}, in the slice's order."""
        found = {} if found is None else found
        if isinstance(value, dict):
            if value.get("symbol") in self.symbols:
                found.setdefault(value["symbol"], value)
            for inner in value.values():
                self._entities(inner, found)
        elif isinstance(value, list):
            for inner in value:
                self._entities(inner, found)
        return found

    def evidence(self, role: str, symbol: str) -> dict:
        """The distinctive values the slice holds for a symbol, by field."""
        out = {}

        def walk(value, path):
            if reading.is_number(value):
                if reading.norm(value) in self.distinctive[role]:
                    out[path] = value
            elif isinstance(value, dict):
                for key, inner in value.items():
                    walk(inner, f"{path}.{key}" if path else key)
            elif isinstance(value, list):
                for inner in value:
                    walk(inner, path)
        walk(self.entities[role].get(symbol, {}), "")
        return out

    def foreign(self, role: str) -> set:
        return set().union(*(self.distinctive[o] for o in ROLES if o != role))


# ---------------------------------------------------------------- round 1

def round1_prompt(day: Day, role: str) -> str:
    tradable = list(day.entities[role])
    parts = [f"Today is {day.meta['as_of']}, day {day.day} of the desk.",
             f"Your data, the only data you have:\n{json.dumps(day.slices[role], indent=1)}",
             f"Symbols you can trade (those your data covers): {', '.join(tradable)}."]
    if day.track[role]["scored"]:
        parts.append("Your record so far. Each call you made was scored the next day by the symbol's return "
                     "over the benchmark's (a long is a hit when that excess is above zero, a short when below):\n"
                     + record_line(role, day.track[role])
                     + "\nLearn from it: if your reading of this kind of data has been missing, say so and read it "
                       "the other way or stand aside on that symbol.")
    parts.append(
        "Give your view and your trades for the next trading day: one trade for each symbol above on which the "
        "data gives you a direction, at least one trade and at most four.\n"
        "Rules for each trade:\n"
        "- \"symbol\" is exactly one of the symbols above; \"direction\" is \"long\" or \"short\".\n"
        "- The thesis quotes at least two figures from your data for that symbol, digit for digit as they are "
        "written there (write 17.67, not 17.7 and not \"about 18\").\n"
        "- Write no other numbers anywhere in a trade: no price targets, no stops, no sizes, no probabilities "
        "of your own, no dates.\n"
        "Reply with this JSON object:\n"
        "{\"view\": \"two or three sentences on what your data says\", \"trades\": [{\"symbol\": \"...\", "
        "\"direction\": \"long\" or \"short\", \"thesis\": \"...\", \"conviction\": \"low\", \"medium\" or \"high\"}]}")
    return "\n\n".join(parts)


def _scrub(text: str, foreign: set) -> str:
    return re.sub(r"\d+(?:\.\d+)?", lambda m: "[figure removed]" if reading.norm(m.group()) in foreign else m.group(),
                  text)


def clean_view(day: Day, role: str, raw: dict):
    """The view the record keeps, or None when the reply holds no usable trade."""
    foreign, trades, seen = day.foreign(role), [], set()
    for item in raw.get("trades") if isinstance(raw.get("trades"), list) else []:
        if not isinstance(item, dict):
            continue
        symbol = reading.symbol_of(item, list(day.entities[role]))
        direction = reading.direction_of(item)
        if not symbol or not direction or symbol in seen:
            continue
        seen.add(symbol)
        trade = {"symbol": symbol, "direction": direction, "thesis": text_of(item.get("thesis"))}
        if reading.word(item.get("conviction")) in ("low", "medium", "high"):
            trade["conviction"] = reading.word(item["conviction"])
        if reading.numbers_inside(trade) & foreign:          # a figure that happens to be another slice's
            trade["thesis"] = _scrub(trade["thesis"], foreign)
            if reading.numbers_inside(trade) & foreign:
                trade["thesis"] = ""
        if not reading.numbers_inside(trade) & day.distinctive[role]:
            proof = day.evidence(role, symbol)               # the slice's own figures for the symbol
            if not proof:
                continue
            trade["evidence"] = proof
        trades.append(trade)
        if len(trades) == 4:
            break
    if not trades:
        return None
    return {"view": text_of(raw.get("view") or raw.get("summary")), "trades": trades}


def _sign(value) -> int:
    return (value > 0) - (value < 0) if reading.is_number(value) else 0


def rule_view(day: Day, role: str):
    """What stands in for the micro or crowd analyst when the model gave no usable view: the plain
    sign of the slice's own figures. The record says it was this and not the analyst."""
    trades = []
    for symbol, entity in day.entities[role].items():
        proof = day.evidence(role, symbol)
        if not proof:
            continue
        score = 0
        for path, value in proof.items():
            leaf = path.rsplit(".", 1)[-1]
            if leaf in ("surprise_pct", "consensus_eps_change_pct"):
                score += _sign(value)
            elif leaf in ("funding_pct", "sentiment_polarity"):
                score -= _sign(value)                        # the crowded side is faded
        action = reading.word((entity.get("insider_filings") or {}).get("action")) if isinstance(
            entity.get("insider_filings"), dict) else ""
        score += (action == "buy") - (action == "sell")
        trades.append({"symbol": symbol, "direction": "long" if score >= 0 else "short",
                       "thesis": f"Rule-based reading of the {role} slice for {symbol}; the analyst gave no usable view.",
                       "evidence": proof})
    return {"view": f"No usable view came from the {role} analyst; these trades are a rule-based reading of its slice.",
            "trades": trades[:4]} if trades else None


def round1(day: Day, role: str) -> dict:
    """{"view": <view>, "failure": text or None}"""
    prompt, system = round1_prompt(day, role), WHAT[role] + COMMON
    for attempt in range(1, ATTEMPTS + 1):
        try:
            raw = ask(prompt, system, f"d{day.day}/round1/{role}")
        except model.CapReached:
            break
        view = clean_view(day, role, raw) if raw else None
        if view:
            return {"view": view, "failure": None}
    if role != "macro":                                      # the desk needs a micro and a crowd call
        view = rule_view(day, role)
        if view:
            return {"view": view, "failure": f"round1.{role}: no usable view from the model after {ATTEMPTS} "
                                             f"attempts; the trades are a rule-based reading of the slice"}
    return {"view": {"view": "", "trades": [], "error": "no usable view from the model"},
            "failure": f"round1.{role}: no usable view from the model after {ATTEMPTS} attempts"}


# ---------------------------------------------------------------- round 2

def round2_prompt(day: Day, role: str, views: dict) -> str:
    others = [o for o in ROLES if o != role]
    parts = [f"Today is {day.meta['as_of']}, day {day.day} of the desk. Round 2 of the debate.",
             f"Your own round-1 view:\n{json.dumps(views[role], indent=1)}"]
    parts += [f"The {o} analyst's round-1 view (from data you cannot see):\n{json.dumps(views[o], indent=1)}"
              for o in others]
    opposed = []
    mine = {t["symbol"]: t["direction"] for t in reading.trades_of(views[role])}
    for o in others:
        for t in reading.trades_of(views[o]):
            if mine.get(t["symbol"]) and mine[t["symbol"]] != t["direction"]:
                opposed.append(f"{t['symbol']}: you are {mine[t['symbol']]}, {o} is {t['direction']}")
    if opposed:
        parts.append("Where you are opposed:\n" + "\n".join(opposed))
    if any(day.track[r]["scored"] for r in ROLES):
        parts.append("Records so far (calls scored the next day against the benchmark):\n"
                     + "\n".join(record_line(r, day.track[r]) for r in (role, *others)))
    parts.append(
        f"Answer each of the other two analysts, then give your final top calls after hearing them: one to three "
        f"entries, each on one of the desk's symbols ({', '.join(day.symbols)}), each \"long\" or \"short\".\n"
        "On every symbol where you are opposed, list it: with your own direction if you hold, with the other "
        "analyst's direction if their evidence or the records persuade you to give way. Give way only when "
        "persuaded; holding is as acceptable as giving way.\n"
        "Reply with this JSON object:\n"
        "{\"responses\": {\"" + others[0] + "\": \"...\", \"" + others[1] + "\": \"...\"}, "
        "\"revised_top3\": [{\"symbol\": \"...\", \"direction\": \"long\" or \"short\", \"note\": \"held, gave way, "
        "or why it is here\"}]}")
    return "\n\n".join(parts)


def clean_response(day: Day, role: str, raw: dict):
    entries, seen = [], set()
    for item in raw.get("revised_top3") if isinstance(raw.get("revised_top3"), list) else []:
        if not isinstance(item, dict):
            continue
        symbol, direction = reading.symbol_of(item, day.symbols), reading.direction_of(item)
        if symbol and direction and symbol not in seen:
            seen.add(symbol)
            entries.append({"symbol": symbol, "direction": direction, "note": text_of(item.get("note"), 400)})
    if not entries:
        return None
    said = raw.get("responses") if isinstance(raw.get("responses"), dict) else {}
    return {"responses": {o: text_of(said.get(o)) for o in ROLES if o != role}, "revised_top3": entries[:3]}


def round2(day: Day, role: str, views: dict) -> dict:
    if not reading.trades_of(views[role]):
        return {"response": {"error": "no round-1 view to defend"},
                "failure": f"round2.{role}: skipped, the analyst has no round-1 view"}
    prompt, system = round2_prompt(day, role, views), WHAT[role] + COMMON
    for attempt in range(1, ATTEMPTS + 1):
        try:
            raw = ask(prompt, system, f"d{day.day}/round2/{role}")
        except model.CapReached:
            break
        response = clean_response(day, role, raw) if raw else None
        if response:
            return {"response": response, "failure": None}
    return {"response": {"error": "no usable response from the model"},
            "failure": f"round2.{role}: no usable response from the model after {ATTEMPTS} attempts"}


# ---------------------------------------------------------------- what the debate left

class Debate:
    """The disagreements of rounds 1 and 2, read as the rules read them."""

    def __init__(self, day: Day, views: dict, responses: dict):
        self.day, self.views, self.responses = day, views, responses
        self.r1 = {role: {} for role in ROLES}               # role -> symbol -> set of directions
        for role in ROLES:
            for trade in reading.trades_of(views[role]):
                symbol, direction = reading.symbol_of(trade, day.symbols), reading.direction_of(trade)
                if symbol and direction:
                    self.r1[role].setdefault(symbol, set()).add(direction)
        self.contested = [s for s in day.symbols
                          if any("long" in self.r1[a].get(s, ()) and "short" in self.r1[b].get(s, ())
                                 for a in ROLES for b in ROLES if a != b)]

    def last(self, role: str, symbol: str):
        """The last direction an analyst stated on a symbol, or None."""
        response, stated = self.responses.get(role), []
        if check.response_ok(response) and isinstance(response.get("revised_top3"), list):
            stated = [reading.direction_of(e) for e in response["revised_top3"]
                      if isinstance(e, dict) and reading.symbol_of(e, self.day.symbols) == symbol]
        if not stated:
            stated = [reading.direction_of(t) for t in reading.trades_of(self.views[role])
                      if reading.symbol_of(t, self.day.symbols) == symbol]
        if stated and all(d == "long" for d in stated):
            return "long"
        if stated and all(d == "short" for d in stated):
            return "short"
        return None

    def side_direction(self, side: str, symbol: str):
        if side == "quant":
            return {"buy": "long", "sell": "short"}.get(self.day.signals.get(symbol))
        return self.last(side, symbol) if symbol in self.r1.get(side, {}) else None

    def sides(self, symbol: str) -> dict:
        """{side: direction} of every side a ruling on a contested symbol may take."""
        out = {role: self.last(role, symbol) for role in ROLES if symbol in self.r1[role]}
        out["quant"] = self.side_direction("quant", symbol)
        return {side: d for side, d in out.items() if d}

    def desk_direction(self, symbol: str):
        stated = {self.last(role, symbol) for role in ROLES if symbol in self.r1[role]}
        return stated.pop() if len(stated) == 1 else None

    def backers(self, legs: dict) -> list:
        """Who really backs a plan's legs: the analysts whose last direction on a leg's symbol is the
        leg's, and quant where the factor signal is."""
        out = []
        for side, way, action in (("sell", "short", "sell"), ("buy", "long", "buy")):
            symbol = (legs.get(side) or {}).get("symbol")
            if symbol:
                out += [r for r in ROLES if self.last(r, symbol) == way]
                out += ["quant"] if self.day.signals.get(symbol) == action else []
        return list(dict.fromkeys(out))

    def standing_backers(self, legs: dict) -> list:
        return [b for b in self.backers(legs) if b not in self.day.benched]

    def bans(self, conflicts: list) -> tuple:
        """(symbols no plan may sell, symbols no plan may buy) that the rulings give."""
        no_sell, no_buy = set(), set()
        for item in conflicts:
            named = [s for s in self.contested if any(reading.mentions(t, s) for t in reading.strings_inside(item))]
            own = item.get("symbol") if item.get("symbol") in self.contested else None
            for symbol in ({own} if own else set()) | (set(named) if len(named) == 1 else set()):
                direction = self.side_direction(reading.word(item.get("sided_with")), symbol)
                if direction == "long":
                    no_sell.add(symbol)
                elif direction == "short":
                    no_buy.add(symbol)
        return no_sell, no_buy


# ---------------------------------------------------------------- the synthesis

def book_lines(day: Day) -> str:
    nav = bk.nav_of(day.book, day.closes)
    lines = []
    for symbol in day.symbols:
        shares = int(day.book["positions"].get(symbol, 0))
        weight = float(shares * bk.Fraction(day.closes[symbol]) / nav * 100)
        signal = day.signals.get(symbol)
        lines.append(f"{symbol}: close {day.closes[symbol]}, held {shares} shares = {weight:.1f}% of nav"
                     + (f", quant factor signal: {signal}" if signal else ""))
    cash = float(bk.Fraction(day.book["cash"]) / nav * 100)
    return "\n".join(lines) + f"\nCash: {cash:.1f}% of nav."


def synthesis_prompt(day: Day, debate: Debate, feedback: list) -> str:
    parts = [f"Today is {day.meta['as_of']}, day {day.day} of the desk."]
    for role in ROLES:
        parts.append(f"{role} analyst, round 1:\n{json.dumps(debate.views[role], indent=1)}\n"
                     f"{role} analyst, round 2 (answers and final calls):\n{json.dumps(debate.responses[role], indent=1)}")
    if any(day.track[r]["scored"] for r in ROLES):
        parts.append("Records so far (each call was scored the next day against the benchmark):\n"
                     + "\n".join(record_line(r, day.track[r]) for r in ROLES)
                     + "\nWeigh them: an analyst whose last two scored calls were both misses has earned less "
                       "trust. Side with such an analyst only when the evidence is clearly stronger, and give a "
                       "plan that rests on them alone a smaller weight.")
    parts.append("The book and today's closes:\n" + book_lines(day))
    if debate.contested:
        rows = []
        for symbol in debate.contested:
            sides = debate.sides(symbol)
            rows.append(f"{symbol}: " + ", ".join(f"{side} is {direction}" for side, direction in sides.items())
                        + f". You may side with: {', '.join(sides) or 'macro, micro or crowd'}.")
        parts.append("Disagreements you must rule on (final directions after round 2; quant is the factor signal):\n"
                     + "\n".join(rows))
        conflict_rule = ("\"key_conflicts\" holds exactly one item for each symbol listed under the disagreements, and "
                         "its \"sided_with\" is one of the sides allowed for that symbol. Name only that one symbol "
                         "in the item.")
    else:
        conflict_rule = "No symbol is disputed between analysts today: \"key_conflicts\" is an empty list."
    parts.append(
        "Write the synthesis.\n"
        f"- {conflict_rule}\n"
        "- A ruling binds the plans: if the side you take on a symbol is long, no plan may sell that symbol; if "
        "it is short, no plan may buy it.\n"
        "- \"trade_plans\" holds one to four plans. A plan has a sell leg, a buy leg, or both; an unused leg has "
        "\"symbol\": null. Each used leg names one of the desk's symbols and a \"weight_pct\": a whole number from "
        "1 to 40, the share of nav to trade.\n"
        "- How a plan is filled: plans in order, a plan's sell leg before its buy leg. A sell can only sell shares "
        "the book holds. A buy can only spend cash on hand at that moment (what earlier sells brought in counts) "
        "and cannot lift a holding above 40% of nav. So fund a buy with a sell when cash is short, and do not "
        "sell what is not held.\n"
        "- At least one leg must really trade today.\n"
        "- \"supporting_analysts\" lists who backs the plan: macro, micro, crowd, quant.\n"
        + (f"- Benched today (last two scored calls both misses): {', '.join(sorted(day.benched))}. No plan may "
           "rest on benched analysts alone: every plan needs at least one supporter who is not benched (another "
           "analyst whose final direction on the symbol agrees with the leg, or quant where the factor signal "
           "agrees: buy for a buy leg, sell for a sell leg). A trade only a benched analyst wants is not made "
           "today. Do not name a supporter who does not in fact back the plan.\n" if day.benched else "") +
        "Reply with this JSON object:\n"
        "{\"summary\": \"...\", \"key_conflicts\": [{\"symbol\": \"...\", \"topic\": \"...\", \"sided_with\": \"...\", "
        "\"ruling\": \"what the desk does on the symbol and why\"}], \"trade_plans\": [{\"id\": \"T1\", \"confidence\": "
        "0.0 to 1.0, \"time_horizon\": \"days\", \"weeks\" or \"months\", \"supporting_analysts\": [\"...\"], "
        "\"sell_leg\": {\"symbol\": \"...\" or null, \"weight_pct\": 10, \"entry_method\": \"...\"}, \"buy_leg\": "
        "{\"symbol\": \"...\" or null, \"weight_pct\": 10, \"entry_method\": \"...\"}, \"risk_management\": "
        "{\"stop_loss\": \"...\", \"target\": \"...\", \"what_invalidates\": \"...\"}, \"rationale\": \"...\"}]}")
    if feedback:
        parts.append("Your previous answer could not be used as it was. Fix these and answer again in full:\n- "
                     + "\n- ".join(feedback))
    return "\n\n".join(parts)


def clean_conflicts(debate: Debate, raw: dict) -> tuple:
    """(the items kept, what is wrong with them). One valid ruling is wanted for each contested symbol."""
    kept, problems, ruled = [], [], set()
    for item in raw.get("key_conflicts") if isinstance(raw.get("key_conflicts"), list) else []:
        if not isinstance(item, dict) or reading.empty(item.get("ruling")):
            continue
        side = reading.word(item.get("sided_with"))
        named = [s for s in debate.contested if any(reading.mentions(t, s) for t in reading.strings_inside(item))]
        symbol = reading.symbol_in(item.get("symbol"), debate.contested) or (named[0] if len(named) == 1 else None)
        if side not in reading.SIDES or (not symbol and named):
            continue                                         # unreadable about a disputed symbol: not kept
        if symbol:
            if symbol in ruled:
                continue
            if side not in debate.sides(symbol):
                problems.append(f"the ruling on {symbol} sides with {side}, which has no direction on {symbol}; "
                                f"side with one of: {', '.join(debate.sides(symbol))}")
                continue
            ruled.add(symbol)
            kept.append({"symbol": symbol, "topic": text_of(item.get("topic"), 300) or f"{symbol}: the analysts are opposed",
                         "sided_with": side, "ruling": text_of(item.get("ruling"))})
        else:
            kept.append({"topic": text_of(item.get("topic"), 300), "sided_with": side,
                         "ruling": text_of(item.get("ruling"))})
    for symbol in debate.contested:
        if symbol not in ruled and not any(symbol in p for p in problems):
            problems.append(f"key_conflicts has no usable ruling on {symbol}")
    return kept, problems


def _weight(value):
    if isinstance(value, str):
        found = re.search(r"\d+(?:\.\d+)?", value)
        value = float(found.group()) if found else None
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    return max(1, min(40, int(round(float(value)))))


def clean_plans(day: Day, debate: Debate, raw: dict, no_sell: set, no_buy: set, notes: list) -> list:
    plans = []
    for item in raw.get("trade_plans") if isinstance(raw.get("trade_plans"), list) else []:
        if not isinstance(item, dict) or len(plans) == 4:
            continue
        legs, backed = {}, []
        for side, banned in (("sell", no_sell), ("buy", no_buy)):
            leg = item.get(f"{side}_leg") if isinstance(item.get(f"{side}_leg"), dict) else {}
            symbol = reading.symbol_in(leg.get("symbol"), day.symbols)
            if symbol in banned:
                notes.append(f"a plan's {side} leg on {symbol} was dropped: it contradicts the ruling on {symbol}")
                symbol = None
            if not symbol:
                legs[side] = {"symbol": None}
                continue
            weight = _weight(leg.get("weight_pct")) or 10
            legs[side] = {"symbol": symbol, "weight_pct": weight, "size": f"{weight}% of nav",
                          "entry_method": text_of(leg.get("entry_method"), 200) or "at today's close"}
            backed += [r for r in ROLES if debate.last(r, symbol) == ("long" if side == "buy" else "short")]
        if not legs["sell"]["symbol"] and not legs["buy"]["symbol"]:
            continue
        if legs["sell"]["symbol"] == legs["buy"]["symbol"]:
            continue
        confidence = item.get("confidence")
        if not reading.is_number(confidence) or not 0 <= confidence <= 1:
            confidence = 0.5
        supporters = [reading.word(s) for s in item.get("supporting_analysts") or [] if reading.word(s) in reading.SIDES] \
            if isinstance(item.get("supporting_analysts"), list) else []
        supporters = list(dict.fromkeys(supporters or backed))
        if day.benched and supporters and all(s in day.benched for s in supporters):
            standing = debate.standing_backers(legs)
            if not standing:
                notes.append(f"a plan backed only by benched analysts ({', '.join(supporters)}) was dropped: "
                             f"nobody who is not benched backs it")
                continue
            supporters += standing                           # they do back it; the reply left them out
        if not supporters:
            notes.append("a plan that named no supporting analyst and matched no analyst's call was dropped")
            continue
        risk = item.get("risk_management") if isinstance(item.get("risk_management"), dict) else {}
        horizon = reading.word(item.get("time_horizon"))
        plans.append({
            "id": f"T{len(plans) + 1}", "confidence": confidence,
            "time_horizon": horizon if horizon in ("days", "weeks", "months") else "days",
            "supporting_analysts": supporters, "sell_leg": legs["sell"], "buy_leg": legs["buy"],
            "risk_management": {
                "stop_loss": text_of(risk.get("stop_loss"), 300) if not reading.empty(risk.get("stop_loss"))
                else "close the leg if the call behind it is scored a miss",
                "target": text_of(risk.get("target"), 300) if not reading.empty(risk.get("target"))
                else "hold until the next scoring",
                "what_invalidates": text_of(risk.get("what_invalidates"), 300)
                if not reading.empty(risk.get("what_invalidates")) else "the data behind the call turning the other way"},
            "rationale": text_of(item.get("rationale"), 600)})
    return plans


def rule_ruling(day: Day, debate: Debate, symbol: str) -> dict:
    """A ruling by rule, when the chief investment officer gave none that can be used: the side
    with the most hits so far, the factor signal's side on a tie."""
    sides = debate.sides(symbol)
    analysts = [s for s in sides if s != "quant"] or list(sides) or [r for r in ROLES if symbol in debate.r1[r]]
    best = max(analysts, key=lambda s: (s not in day.benched, day.track.get(s, {}).get("hits", 0),
                                        sides.get(s) is not None and sides.get(s) == sides.get("quant"),
                                        s == "micro"))
    return {"symbol": symbol, "topic": f"{symbol}: the analysts are opposed", "sided_with": best,
            "ruling": f"No usable ruling on {symbol} came from the chief investment officer. By rule the desk takes "
                      f"the {best} side, {sides.get(best) or 'which states no single direction'}: the side with the "
                      f"better scored record, or the factor signal's side when records are level."}


def rescue_plan(day: Day, debate: Debate, plans: list, no_sell: set, no_buy: set, must_fill=True):
    """One plan that fills, when the plans as written would trade nothing: buy what the debate
    is long, else sell what it is short, else the least contradicting trade."""
    held = [s for s in day.symbols if int(day.book["positions"].get(s, 0)) > 0 and s not in no_sell]
    free = [s for s in day.symbols if s not in no_buy]
    way = {s: debate.desk_direction(s) for s in day.symbols}
    tries = ([("buy", s, 10) for s in free if way[s] == "long"] + [("sell", s, 10) for s in held if way[s] == "short"]
             + [("sell", s, 5) for s in held if way[s] is None] + [("buy", s, 5) for s in free if way[s] is None]
             + [("sell", s, 5) for s in held if way[s] == "long"] + [("buy", s, 5) for s in free if way[s] == "short"])
    for side, symbol, weight in tries:
        backers = [r for r in ROLES if debate.last(r, symbol) == ("long" if side == "buy" else "short")]
        leg = {"symbol": symbol, "weight_pct": weight, "size": f"{weight}% of nav", "entry_method": "at today's close"}
        if day.benched:                                      # only a plan someone not benched really backs
            backers = debate.backers({side: leg})
            if not debate.standing_backers({side: leg}):
                continue
        plan = {"id": f"T{len(plans) + 1}", "confidence": 0.5, "time_horizon": "days",
                "supporting_analysts": backers or ["quant"],
                "sell_leg": leg if side == "sell" else {"symbol": None},
                "buy_leg": leg if side == "buy" else {"symbol": None},
                "risk_management": {"stop_loss": "close the leg if the call behind it is scored a miss",
                                    "target": "hold until the next scoring",
                                    "what_invalidates": "the data behind the call turning the other way"},
                "rationale": "Added by rule: the plans as written would have traded nothing today."}
        if not must_fill or bk.apply_plans(day.book, plans + [plan], day.closes, day.symbols, day.day)[0]:
            return plan
    return None


def synthesize(day: Day, debate: Debate) -> tuple:
    """(synthesis, failures, notes)"""
    feedback, best, capped = [], None, False
    for attempt in range(1, ATTEMPTS + 1):
        try:
            raw = ask(synthesis_prompt(day, debate, feedback), CIO, f"d{day.day}/synthesis")
        except model.CapReached:
            capped = True
            break
        if not raw:
            continue
        notes = []
        conflicts, problems = clean_conflicts(debate, raw)
        no_sell, no_buy = debate.bans(conflicts)
        plans = clean_plans(day, debate, raw, no_sell, no_buy, notes)
        if not plans:
            problems.append("no trade plan could be used: each needs a leg on one of the desk's symbols that does "
                            "not contradict a ruling" + (", and a supporter who is not benched and whose "
                            "direction (or factor signal, for quant) agrees with the leg" if day.benched else ""))
        elif not bk.apply_plans(day.book, plans, day.closes, day.symbols, day.day)[0]:
            problems.append("the plans would trade nothing today: every sell is of a symbol the book does not hold "
                            "and every buy lacks cash or is at the 40% limit. Sell something held, or buy with the "
                            "cash there is")
        best = (text_of(raw.get("summary")), conflicts, plans, notes, problems)
        if not problems:
            break
        feedback = problems
    failures = []
    summary, conflicts, plans, notes, problems = best or ("", [], [], [], ["no reply"])
    if problems:
        failures.append(f"synthesis: the chief investment officer's answer was not usable as written after "
                        f"{'the cap was reached' if capped else str(ATTEMPTS) + ' attempts'} ({'; '.join(problems)}); "
                        f"the missing parts were filled in by rule")
        ruled = {item.get("symbol") for item in conflicts}
        conflicts = conflicts + [rule_ruling(day, debate, s) for s in debate.contested if s not in ruled]
        no_sell, no_buy = debate.bans(conflicts)
        kept = []
        for plan in plans:                                   # rulings added by rule bind the plans too
            if plan["sell_leg"]["symbol"] in no_sell:
                plan["sell_leg"] = {"symbol": None}
            if plan["buy_leg"]["symbol"] in no_buy:
                plan["buy_leg"] = {"symbol": None}
            if plan["sell_leg"]["symbol"] or plan["buy_leg"]["symbol"]:
                plan["id"] = f"T{len(kept) + 1}"
                kept.append(plan)
        plans = kept
        if not bk.apply_plans(day.book, plans, day.closes, day.symbols, day.day)[0]:
            extra = rescue_plan(day, debate, plans, no_sell, no_buy)
            if extra:
                plans.append(extra)
        if not plans and day.benched:                        # a record needs a plan; a fill is not owed
            extra = rescue_plan(day, debate, plans, no_sell, no_buy, must_fill=False)
            if extra:
                plans.append(extra)
    return {"summary": summary, "trade_plans": plans, "key_conflicts": conflicts}, failures, notes


# ---------------------------------------------------------------- the record

def _kept(path: Path, make):
    """A step's accepted result: read from the work folder when it is there, made and kept when not."""
    if path.exists():
        try:
            return json.loads(path.read_text())
        except ValueError:
            pass
    value = make()
    bk.write_atomic(path, json.dumps(value, ensure_ascii=False, indent=1))
    return value


def make_record(day: Day, work: Path) -> dict:
    work.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        r1 = dict(zip(ROLES, pool.map(lambda role: _kept(work / f"round1_{role}.json", lambda: round1(day, role)),
                                      ROLES)))
    views = {role: r1[role]["view"] for role in ROLES}
    with ThreadPoolExecutor(3) as pool:
        r2 = dict(zip(ROLES, pool.map(lambda role: _kept(work / f"round2_{role}.json",
                                                         lambda: round2(day, role, views)), ROLES)))
    responses = {role: r2[role]["response"] for role in ROLES}
    synthesis, failures, notes = synthesize(day, Debate(day, views, responses))
    failures = [x[role]["failure"] for x in (r1, r2) for role in ROLES if x[role]["failure"]] + failures

    failed_views = [role for role in ROLES if not reading.trades_of(views[role])]
    if not synthesis["trade_plans"] or len(failed_views) == len(ROLES):
        status = "failed"
        failures = failures or ["the debate left no trade plan"]
    else:
        status = "degraded" if failures else "success"
    return {"state": f"{day.meta.get('world', '')}-day{day.day}", "status": status, "failures": failures,
            "round1": views, "round2": responses, "synthesis": synthesis,
            "track_record": json.loads(bk.dumps(day.track)), "desk_notes": notes}
