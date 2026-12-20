"""Stage 2: the debate. Seven model calls on a quiet day (3 views, 3 answers, 1 synthesis).

The model writes the views, the answers, the rulings and the plans. This module then makes the
record keep the rules by code, never by asking the model to check itself:

- a round-1 trade is kept only when it is a call on a symbol of the analyst's own slice; numbers
  that are distinctive values of another slice are taken out of it, and a trade that quotes none
  of its own slice's values is given two of them (`data_points`);
- every contested symbol gets exactly one conflict item, whose side has a direction on it;
- a plan leg that goes against a ruling is removed; plan ids are T1, T2, ...; legs carry a whole
  `weight_pct` from 1 to 40; and when the plans would fill nothing, one more plan is added.

Each step's result is kept under `days/<day>/work/`, so a day that is started again does not ask
for what it already has. A step whose model calls all gave no usable answer falls back to a
plain result built from the data, and says so in `failures` (the status is then `degraded`).

`extra_record_rules` at the bottom is the place for a rule about the record that comes later.
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor

import book as bk
import check
import model
import new_rule
import reading

ROLES = reading.ROLES
ATTEMPTS = {"round1": 3, "round2": 2, "synthesis": 3}
MAX_TRADES = 8
MAX_PLANS = 5

BRIEF = {
    "macro": "You are the macro analyst. You read yields, credit spreads, economic releases, volatility and "
             "the policy rate, and you express your view only through the funds listed under \"instruments\".",
    "micro": "You are the micro analyst. You read company data: earnings surprises, insider filings and "
             "analyst revisions.",
    "crowd": "You are the crowd analyst. You read prediction markets, news narratives, sentiment and "
             "perpetual-swap positioning. Decide for each name whether the crowd is right or is so one-sided "
             "that it is about to be squeezed the other way.",
}


class Unusable(Exception):
    """A model reply that cannot be used."""


# --- the day as the debate sees it ---------------------------------------------------------------

class Day:
    def __init__(self, folder, check_dir, meta, closes, start_book, track, scores=()):
        self.scores = list(scores)                               # scores.jsonl so far, today's scoring included
        # the rule added after day 3: who is benched today, read by the rule's own check
        self.benched = new_rule.benched(self.scores) if meta["day"] >= 4 else []
        if meta["day"] >= 4:                                     # what the analysts are shown is that same reading
            track = {role: {**t, "last_two_missed": role in self.benched} for role, t in track.items()}
        self.folder, self.check_dir = folder, check_dir          # check_dir: the day folder with book.json = []
        self.day, self.symbols, self.as_of = meta["day"], list(meta["symbols"]), meta.get("as_of")
        self.name = f"{meta.get('world', 'world')}-day{meta['day']}"
        self.closes, self.start_book, self.track = closes, start_book, track
        self.slices = {role: reading.load(folder, f"{role}.json") for role in ROLES}
        self.quant = reading.load(folder, "quant.json")
        self.distinctive = reading.distinctive(check_dir)
        self.cite = {role: self._entities(role) for role in ROLES}

    def _entities(self, role) -> dict:
        """{symbol: (name, [its distinctive number leaves])} for the things of a slice that carry a symbol."""
        found = {}

        def leaves(value):
            if reading.is_number(value):
                return [value]
            if isinstance(value, dict):
                return [x for v in value.values() for x in leaves(v)]
            if isinstance(value, list):
                return [x for v in value for x in leaves(v)]
            return []

        def walk(value):
            if isinstance(value, dict):
                symbol = value.get("symbol")
                if isinstance(symbol, str) and symbol in self.symbols and symbol not in found:
                    own = [x for x in leaves(value) if reading.norm(x) in self.distinctive[role]]
                    found[symbol] = (str(value.get("name") or symbol), own)
                for v in value.values():
                    walk(v)
            elif isinstance(value, list):
                for v in value:
                    walk(v)

        walk(self.slices[role])
        if not found:                                            # a slice that names symbols some other way
            text = " ".join(reading.strings_inside(self.slices[role]))
            for symbol in self.symbols:
                if reading.mentions(text, symbol):
                    found[symbol] = (symbol, [])
        return found

    def signal(self, symbol):
        return reading.factor_signal(self.folder, symbol)


def jdump(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1, default=str)


def parse_object(text) -> dict:
    """The JSON object in a reply, or Unusable."""
    def refuse(name):
        raise ValueError(name)
    if not isinstance(text, str) or "{" not in text:
        raise Unusable("the reply held no JSON object")
    body = text[text.index("{"):text.rindex("}") + 1] if "}" in text else ""
    try:
        value = json.loads(body, parse_constant=refuse)
    except ValueError:
        raise Unusable("the reply was not one valid JSON object")
    if not isinstance(value, dict):
        raise Unusable("the reply was not a JSON object")
    return value


def ask(who, system, prompt, parse, attempts):
    """(parsed reply or None, [why each attempt failed])."""
    problems = []
    for _ in range(attempts):
        said = prompt if not problems else (f"{prompt}\n\nYour previous reply could not be used: {problems[-1]}. "
                                           "Reply with the one JSON object and nothing else.")
        try:
            text, _usd = model.call(said, system, who)
        except Exception as failed:                              # ModelFailed, CapReached, a broken reply
            problems.append(f"{type(failed).__name__}: {str(failed)[:120]}")
            if type(failed).__name__ == "CapReached":
                break
            continue
        try:
            return parse(text), problems
        except Unusable as failed:
            problems.append(str(failed))
    return None, problems


def record_line(track, role) -> str:
    t = track.get(role) or {"scored": 0, "hits": 0, "last_two_missed": False}
    if not t["scored"]:
        return "no calls scored yet"
    return (f"{t['scored']} calls scored, {t['hits']} hits, last two scored calls both misses: "
            f"{'yes' if t['last_two_missed'] else 'no'}")


# --- round 1 -------------------------------------------------------------------------------------

_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?")


def scrub(value, banned: set):
    """The value without the numbers in `banned` (normalised), wherever the reading would find them."""
    if reading.is_number(value):
        return None if reading.norm(value) in banned else value
    if isinstance(value, str):
        if not reading.numbers_in_text(value) & banned:
            return value
        cleaned = _TOKEN.sub(lambda m: "a figure" if reading.norm(m.group().rstrip(",")) in banned else m.group(), value)
        return cleaned if not reading.numbers_in_text(cleaned) & banned else "(text withheld: it quoted figures of another desk)"
    if isinstance(value, dict):
        return {k: scrub(v, banned) for k, v in value.items() if not (reading.is_number(v) and reading.norm(v) in banned)}
    if isinstance(value, list):
        return [scrub(v, banned) for v in value if not (reading.is_number(v) and reading.norm(v) in banned)]
    return value


def clean_trade(day: Day, role, trade: dict, symbol, direction):
    """The trade as a call that keeps rule 3, or None."""
    foreign = set().union(*(day.distinctive[other] for other in ROLES if other != role))
    own = day.distinctive[role]
    kept = {"symbol": symbol, "direction": direction}
    for key, value in trade.items():
        if key not in ("symbol", "ticker", "instrument", "direction", "data_points"):
            kept[key] = scrub(value, foreign)
    if reading.empty(kept.get("thesis")):
        kept["thesis"] = f"{day.cite[role][symbol][0]}: see the data points."
    if not reading.numbers_inside(kept) & own:
        points = day.cite[role][symbol][1][:2] or [x for _, values in day.cite[role].values() for x in values][:2]
        kept["data_points"] = points
    cited = reading.numbers_inside(kept)
    return kept if cited & own and not cited & foreign else None


def clean_view(day: Day, role, raw: dict) -> dict:
    trades, seen = [], set()
    for trade in reading.trades_of(raw):
        symbol, direction = reading.symbol_of(trade, day.symbols), reading.direction_of(trade)
        if not symbol or not direction or symbol in seen or symbol not in day.cite[role]:
            continue
        cleaned = clean_trade(day, role, trade, symbol, direction)
        if cleaned:
            seen.add(symbol)
            trades.append(cleaned)
    if not trades:
        raise Unusable("it held no trade with a symbol from the list and a direction of long or short")
    view = {k: v for k, v in raw.items() if k not in ("trades", "ticker", "symbol", "instrument", "direction", "error")}
    view["trades"] = trades[:MAX_TRADES]
    return view


def fallback_view(day: Day, role, previous: dict) -> dict:
    """A view built from the data alone, for an analyst whose model calls all failed."""
    trades = []
    for symbol, (name, values) in day.cite[role].items():
        signal = day.signal(symbol)
        direction = previous.get((role, symbol)) or {"buy": "long", "sell": "short"}.get(signal) or "long"
        trade = clean_trade(day, role, {"thesis": f"{name}: held from the data on hand, no fresh reading."},
                            symbol, direction)
        if trade:
            trades.append(trade)
    return {"view": "The analyst's model gave no usable answer; these calls are the desk's fallback.",
            "fallback": True, "trades": trades[:2]}


def round1_prompt(day: Day, role) -> tuple:
    names = ", ".join(f"{s} ({name})" for s, (name, _) in day.cite[role].items())
    system = (f"{BRIEF[role]} You sit on a small trading desk with two other analysts who see other data. "
              f"Today is {day.as_of}. You see only your own data and you argue only from it.")
    prompt = f"""YOUR DATA ({role}.json, as of {day.as_of}):
{jdump(day.slices[role])}

YOUR RECORD SO FAR: {record_line(day.track, role)}

Give your view and your trades. Each trade is a call on one symbol, scored tomorrow: a long is right
when the symbol beats the benchmark over the next trading day, a short when it lags it.

Symbols you may trade: {names}

Rules:
- Make a call on every symbol of that list: your data covers each of them, and the desk needs to know
  where you stand even where your conviction is low. One trade per symbol, direction "long" or "short".
- In each thesis quote at least two figures from your data, copied digit for digit as they stand
  there, and list them again under "evidence".
- Write no other numbers at all: nothing computed, no price levels, no stops, no sizes, no percentages
  of your own.

Reply with one JSON object and nothing else:
{{"view": "<two or three sentences>",
 "trades": [{{"symbol": "<symbol>", "direction": "long" or "short", "thesis": "<why, quoting your figures>",
            "evidence": [<figures from your data>], "conviction": "low" or "medium" or "high"}}]}}"""
    return system, prompt


def do_round1(day: Day, role, previous: dict) -> dict:
    system, prompt = round1_prompt(day, role)
    view, problems = ask(f"d{day.day}/round1/{role}", system, prompt,
                         lambda text: clean_view(day, role, parse_object(text)), ATTEMPTS["round1"])
    if view is not None:
        return {"value": view, "failure": None}
    return {"value": fallback_view(day, role, previous),
            "failure": f"round1.{role}: no usable model answer ({'; '.join(problems)}); fallback view used"}


# --- round 2 -------------------------------------------------------------------------------------

def clean_response(day: Day, raw: dict) -> dict:
    entries, seen = [], set()
    listed = raw.get("revised_top3")
    for entry in listed if isinstance(listed, list) else []:
        if not isinstance(entry, dict):
            continue
        symbol, direction = reading.symbol_of(entry, day.symbols), reading.direction_of(entry)
        if symbol and direction and symbol not in seen:
            seen.add(symbol)
            entries.append({**{k: v for k, v in entry.items() if k not in ("ticker", "instrument")},
                            "symbol": symbol, "direction": direction})
    if not isinstance(listed, list):
        raise Unusable("it held no \"revised_top3\" list")
    response = {k: v for k, v in raw.items() if k != "error"}
    response["revised_top3"] = entries[:3]
    return response


def do_round2(day: Day, role, views: dict) -> dict:
    others = {other: views[other] for other in ROLES if other != role}
    system = (f"{BRIEF[role]} You sit on a small trading desk with two other analysts who see other data. "
              f"Today is {day.as_of}. This is the second round of the desk's debate.")
    prompt = f"""YOUR ROUND-1 VIEW:
{jdump(views[role])}

THE OTHER TWO ANALYSTS' ROUND-1 VIEWS (you cannot see their data, only what they wrote):
{jdump(others)}

YOUR RECORD SO FAR: {record_line(day.track, role)}

Answer the other two: say where each is weak or where it changes your mind. Then give your revised
top calls (at most three). Where another analyst is on the opposite side of a symbol you traded, either
hold your direction or give way by listing that symbol with their direction; say which and why.
Symbols of this market: {", ".join(day.symbols)}.

Reply with one JSON object and nothing else:
{{"challenges": [{{"to": "<analyst>", "point": "<your challenge or agreement>"}}],
 "revised_top3": [{{"symbol": "<symbol>", "direction": "long" or "short", "reason": "<one sentence>"}}]}}"""
    response, problems = ask(f"d{day.day}/round2/{role}", system, prompt,
                             lambda text: clean_response(day, parse_object(text)), ATTEMPTS["round2"])
    if response is not None:
        return {"value": response, "failure": None}
    reason = f"no usable model answer ({'; '.join(problems)})"
    return {"value": {"error": reason}, "failure": f"round2.{role}: {reason}"}


# --- what the debate shows -----------------------------------------------------------------------

def last_direction(day: Day, views, responses, role, symbol):
    """An analyst's last stated direction on a symbol, as case 3's rule 6 reads it."""
    said = []
    response = responses.get(role)
    if check.response_ok(response) and isinstance(response.get("revised_top3"), list):
        said = [reading.direction_of(e) for e in response["revised_top3"]
                if isinstance(e, dict) and reading.symbol_of(e, day.symbols) == symbol]
    if not said:
        said = [reading.direction_of(t) for t in reading.trades_of(views.get(role))
                if reading.symbol_of(t, day.symbols) == symbol]
    said = set(said)
    return said.pop() if len(said) == 1 and said <= {"long", "short"} else None


def side_direction(day: Day, views, responses, side, symbol):
    if side == "quant":
        return {"buy": "long", "sell": "short"}.get(day.signal(symbol))
    return last_direction(day, views, responses, side, symbol)


def contested(day: Day, views) -> dict:
    """{symbol: {"long": [roles], "short": [roles]}} for symbols with opposed round-1 trades."""
    stated = {}
    for role in ROLES:
        for trade in reading.trades_of(views.get(role)):
            symbol, direction = reading.symbol_of(trade, day.symbols), reading.direction_of(trade)
            if symbol and direction:
                sides = stated.setdefault(symbol, {"long": [], "short": []})
                if role not in sides[direction]:
                    sides[direction].append(role)
    return {s: sides for s, sides in stated.items()
            if any(a != b for a in sides["long"] for b in sides["short"])}


# --- the synthesis -------------------------------------------------------------------------------

def book_lines(day: Day) -> tuple:
    cash, positions = bk.read_book(day.start_book)
    nav = bk.nav_of(cash, positions, day.closes)
    lines = [f"nav {nav}; cash {cash} ({float(cash / nav * 100):.1f}% of nav)"]
    for symbol in day.symbols:
        close, held = bk.dec(day.closes[symbol]), positions.get(symbol, 0)
        lines.append(f"{symbol}: close {close}, held {held} shares = {float(close * held / nav * 100):.1f}% of nav")
    return nav, lines


def synthesis_prompt(day: Day, views, responses, disputes) -> tuple:
    _nav, lines = book_lines(day)
    signals = [s for s in (day.quant.get("factor_signals") or [])[:reading.SHOWN_SIGNALS] if isinstance(s, dict)]
    dispute_text = []
    for symbol, sides in disputes.items():
        now = {role: last_direction(day, views, responses, role, symbol) for role in ROLES}
        allowed = [side for side in reading.SIDES if side_direction(day, views, responses, side, symbol)]
        dispute_text.append(
            f"- {symbol}: round 1 had {', '.join(sides['long'])} long against {', '.join(sides['short'])} short; "
            f"after round 2: {', '.join(f'{r} {d}' for r, d in now.items() if d)}; "
            f"quant signal: {day.signal(symbol) or 'none'}; you may side with: {', '.join(allowed)}")
    system = ("You are the chief investment officer of a small trading desk. Three analysts, each seeing "
              f"different data, have debated in two rounds. Today is {day.as_of}. You rule on their "
              "disagreements and write the trade plans for today's close.")
    prompt = f"""ROUND 1 (views and calls):
{jdump(views)}

ROUND 2 (answers and revised calls):
{jdump(responses)}

QUANT FACTOR SIGNALS:
{jdump(signals)}

ANALYSTS' RECORDS SO FAR:
{chr(10).join(f"- {role}: {record_line(day.track, role)}" for role in ROLES)}

{benched_text(day)}THE BOOK BEFORE TODAY'S TRADES (long only, whole shares):
{chr(10).join(lines)}

SYMBOLS THE ANALYSTS DISAGREE ON (each needs exactly one ruling):
{chr(10).join(dispute_text) or "- none today"}

How plans are filled: in your order, each plan's sell leg before its buy leg, at today's close. A leg of
weight_pct w trades w% of nav in that symbol; a sell cannot exceed the shares held; a buy is limited by the
cash at that moment and cannot take a symbol above 40% of nav. Sales earlier in the list pay for later buys.

Rules:
- For each disputed symbol give one ruling: name the side you take (one of those allowed for it) and why.
  Weigh the analysts' records. In a ruling name no other disputed symbol.
- One to four trade plans. Each has a sell leg, a buy leg, or both; a leg you do not use has "symbol": null.
  weight_pct is a whole number from 1 to 40. Use only symbols of the book list above.
- Plans must agree with your rulings: never sell a disputed symbol you ruled long, never buy one you ruled short.
{benched_rule(day)}- At least one plan must actually trade: buy something there is cash for, or sell something that is held.

Reply with one JSON object and nothing else:
{{"summary": "<two or three sentences>",
 "key_conflicts": [{{"symbol": "<disputed symbol>", "sided_with": "<macro|micro|crowd|quant>", "ruling": "<why>"}}],
 "trade_plans": [{{"sell_leg": {{"symbol": "<symbol or null>", "weight_pct": <1-40>, "entry_method": "<how>"}},
                  "buy_leg": {{"symbol": "<symbol or null>", "weight_pct": <1-40>, "entry_method": "<how>"}},
                  "confidence": <0 to 1>, "time_horizon": "days" or "weeks" or "months",
                  "supporting_analysts": ["<macro|micro|crowd|quant>"], "rationale": "<one sentence>",
                  "risk_management": {{"stop_loss": "<...>", "target": "<...>", "what_invalidates": "<...>"}}}}]}}"""
    return system, prompt


def benched_text(day: Day) -> str:
    if not day.benched:
        return ""
    return f"BENCHED TODAY (their last two scored calls were both misses): {', '.join(day.benched)}\n\n"


def benched_rule(day: Day) -> str:
    if not day.benched:
        return ""
    return (f"- Benched: {', '.join(day.benched)}. No plan may rest on benched analysts alone: among its "
            "supporting_analysts there must be at least one who is not benched and who really holds that view "
            "(quant counts when its signal agrees, and is never benched). Leave out a trade that only benched "
            "analysts want.\n")


def parse_synthesis(text) -> dict:
    raw = parse_object(text)
    if not isinstance(raw.get("trade_plans"), list) and not isinstance(raw.get("key_conflicts"), list):
        raise Unusable("it held neither a \"trade_plans\" list nor a \"key_conflicts\" list")
    return raw


def pick_side(day: Day, views, responses, symbol, sides) -> str:
    """The side taken on a disputed symbol when the synthesis named none that has a direction on it."""
    opposed = [r for r in ROLES if r in sides["long"] + sides["short"] and last_direction(day, views, responses, r, symbol)]
    quant = side_direction(day, views, responses, "quant", symbol)

    def rank(role):
        t = day.track.get(role) or {"scored": 0, "hits": 0, "last_two_missed": False}
        rate = t["hits"] / t["scored"] if t["scored"] else 0.5
        return (not t["last_two_missed"], rate, last_direction(day, views, responses, role, symbol) == quant,
                -ROLES.index(role))
    if opposed:
        return max(opposed, key=rank)
    return "quant" if quant else (sides["long"] + sides["short"])[0]


def rule_conflicts(day: Day, views, responses, disputes, raw_items) -> tuple:
    """(key_conflicts, {disputed symbol: the direction ruled, or None})."""
    raw_items = [item for item in raw_items if isinstance(item, dict)] if isinstance(raw_items, list) else []
    items, ruled = [], {}
    for symbol, sides in disputes.items():
        others = [s for s in disputes if s != symbol]
        said = next((i for i in raw_items if reading.symbol_in(i.get("symbol"), day.symbols) == symbol), None) \
            or next((i for i in raw_items if any(reading.mentions(t, symbol) for t in reading.strings_inside(i))
                     and not any(reading.mentions(t, o) for t in reading.strings_inside(i) for o in others)), {})
        side = reading.word(said.get("sided_with"))
        chosen = side in reading.SIDES and side_direction(day, views, responses, side, symbol) is not None
        if not chosen:
            side = pick_side(day, views, responses, symbol, sides)
        direction = side_direction(day, views, responses, side, symbol)
        ruling = said.get("ruling") if chosen else None
        if reading.empty(ruling) or any(reading.mentions(ruling, o) for o in others):
            ruling = (f"The desk takes the {side} side on {symbol}"
                      + (f" and treats {symbol} as a {direction}." if direction else "."))
        items.append({"topic": f"{symbol}: {', '.join(sides['long'])} long against {', '.join(sides['short'])} short",
                      "symbol": symbol, "sided_with": side, "ruling": str(ruling).strip(),
                      "desk_direction": direction or "none"})
        ruled[symbol] = direction
    for item in raw_items:                                       # other disagreements the synthesis noted
        texts = reading.strings_inside(item)
        if len(items) < len(disputes) + 2 and not check.conflict_errors(item) \
                and not any(reading.mentions(t, s) for t in texts for s in disputes):
            items.append({k: v for k, v in item.items() if k != "symbol"} | {"sided_with": reading.word(item["sided_with"])})
    return items, ruled


def stance(day: Day, views, responses, ruled, symbol):
    """What the desk thinks of a symbol: the ruling when disputed, else what its analysts agree on."""
    if symbol in ruled:
        return ruled[symbol]
    said = {last_direction(day, views, responses, role, symbol) for role in ROLES} - {None}
    return said.pop() if len(said) == 1 else None


def backers(day: Day, views, responses, symbol, direction) -> list:
    found = [side for side in reading.SIDES if side_direction(day, views, responses, side, symbol) == direction]
    return found or ["quant" if day.signal(symbol) else "macro"]


def rests_on_benched(day: Day, plan: dict) -> bool:
    """The added rule, for one plan: every supporter it names is benched."""
    names = [reading.word(n) for n in plan.get("supporting_analysts") or []]
    return bool(day.benched) and bool(names) and all(n in day.benched for n in names)


def unbench(day: Day, views, responses, plans) -> list:
    """The plans that do not rest on benched analysts alone. A plan that does is kept only when someone
    who is not benched holds the view of one of its legs, and then names them too; otherwise it goes."""
    kept = []
    for plan in plans:
        if rests_on_benched(day, plan):
            others = []
            for leg, direction in (("buy_leg", "long"), ("sell_leg", "short")):
                symbol = plan[leg].get("symbol")
                if symbol:
                    others += [side for side in reading.SIDES if side not in day.benched
                               and side_direction(day, views, responses, side, symbol) == direction]
            if not others:
                continue
            plan["supporting_analysts"] = list(dict.fromkeys(plan["supporting_analysts"] + others))
        kept.append(plan)
    return kept


def whole_weight(value) -> int:
    try:
        return max(1, min(40, int(round(float(value)))))
    except (TypeError, ValueError, OverflowError):
        return 10


def clean_leg(day: Day, leg, side, ruled) -> dict:
    symbol = reading.symbol_in(leg.get("symbol"), day.symbols) if isinstance(leg, dict) else None
    against = {"sell": "long", "buy": "short"}[side]
    if not symbol or ruled.get(symbol) == against:
        return {"symbol": None}
    weight = whole_weight(leg.get("weight_pct"))
    method = leg.get("entry_method")
    return {"symbol": symbol, "weight_pct": weight, "size": f"{weight}% of nav",
            "entry_method": method.strip() if not reading.empty(method) and isinstance(method, str) else "at today's close"}


RISK_DEFAULT = {"stop_loss": "close the leg if the reason for it is withdrawn",
                "target": "hold until the next scoring",
                "what_invalidates": "the data it rests on turning the other way"}


def clean_plan(day: Day, views, responses, ruled, raw: dict):
    sell, buy = clean_leg(day, raw.get("sell_leg"), "sell", ruled), clean_leg(day, raw.get("buy_leg"), "buy", ruled)
    if sell["symbol"] and sell["symbol"] == buy["symbol"]:
        return None
    if not sell["symbol"] and not buy["symbol"]:
        return None
    confidence = raw.get("confidence")
    if not reading.is_number(confidence) or confidence != confidence or not 0 <= confidence <= 1:
        confidence = 0.5
    horizon = reading.word(raw.get("time_horizon"))
    supporters = [reading.word(s) for s in raw.get("supporting_analysts") or [] if reading.word(s) in reading.SIDES] \
        if isinstance(raw.get("supporting_analysts"), list) else []
    if not supporters:
        supporters = backers(day, views, responses, buy["symbol"], "long") if buy["symbol"] \
            else backers(day, views, responses, sell["symbol"], "short")
    risk = raw.get("risk_management") if isinstance(raw.get("risk_management"), dict) else {}
    plan = {"id": None, "confidence": confidence, "time_horizon": horizon if horizon in ("days", "weeks", "months") else "days",
            "supporting_analysts": list(dict.fromkeys(supporters)), "sell_leg": sell, "buy_leg": buy,
            "risk_management": {**risk, **{k: (risk[k] if not reading.empty(risk.get(k)) else v) for k, v in RISK_DEFAULT.items()}}}
    for key in ("rationale", "thesis"):
        if isinstance(raw.get(key), str):
            plan[key] = raw[key]
    return plan


def desk_plan(day: Day, views, responses, ruled, side, symbol, weight) -> dict:
    leg = {"symbol": symbol, "weight_pct": weight, "size": f"{weight}% of nav", "entry_method": "at today's close"}
    direction = "long" if side == "buy" else "short"
    return {"id": None, "confidence": 0.5, "time_horizon": "days",
            "supporting_analysts": backers(day, views, responses, symbol, direction),
            "sell_leg": leg if side == "sell" else {"symbol": None},
            "buy_leg": leg if side == "buy" else {"symbol": None},
            "risk_management": dict(RISK_DEFAULT),
            "rationale": f"Added by the desk so that the day trades: {side} {symbol} in line with the debate."}


def number_plans(plans):
    for n, plan in enumerate(plans, 1):
        plan["id"] = f"T{n}"
    return plans


def fills_of(day: Day, plans) -> list:
    return bk.apply_plans(day.start_book, number_plans(plans), day.closes, day.day, day.symbols)[0]


def make_it_trade(day: Day, views, responses, ruled, plans) -> list:
    """The plans, with one more after the model's when they would fill nothing."""
    if fills_of(day, plans):
        return plans
    _cash, positions = bk.read_book(day.start_book)
    want = {s: stance(day, views, responses, ruled, s) for s in day.symbols}
    candidates = [("buy", s) for s in day.symbols if want[s] == "long"] \
        + [("sell", s) for s in day.symbols if want[s] == "short" and positions.get(s)] \
        + [("buy", s) for s in day.symbols if want[s] is None] \
        + [("sell", s) for s in day.symbols if want[s] is None and positions.get(s)] \
        + [("sell", s) for s in day.symbols if positions.get(s) and ruled.get(s) != "long"] \
        + [("buy", s) for s in day.symbols if ruled.get(s) != "short"]
    for weight in (10, 5, 20, 40, 1):
        for side, symbol in candidates:
            added = desk_plan(day, views, responses, ruled, side, symbol, weight)
            trial = plans[:MAX_PLANS - 1] + [added]
            if not rests_on_benched(day, added) and fills_of(day, trial):
                return trial
    if plans:
        return plans
    # nothing can trade (or only what benched analysts alone want): the record still needs one plan
    for side, symbol in candidates or [("buy", day.symbols[0])]:
        last = desk_plan(day, views, responses, ruled, side, symbol, 10)
        if not rests_on_benched(day, last):
            return [last]
    last["supporting_analysts"] = ["quant"]                      # the desk's own placeholder, not an analyst's trade
    last["rationale"] += " No analyst off the bench backs a trade today; the desk's model book stands behind this one."
    return [last]


def do_synthesis(day: Day, views, responses) -> dict:
    disputes = contested(day, views)
    system, prompt = synthesis_prompt(day, views, responses, disputes)
    raw, problems = ask(f"d{day.day}/synthesis", system, prompt, parse_synthesis, ATTEMPTS["synthesis"])
    failure = None
    if raw is None:
        failure = f"synthesis: no usable model answer ({'; '.join(problems)}); the desk's fallback rulings and plan used"
        raw = {"summary": "The synthesis model gave no usable answer; rulings and plan are the desk's fallback."}
    conflicts, ruled = rule_conflicts(day, views, responses, disputes, raw.get("key_conflicts"))
    plans = [clean_plan(day, views, responses, ruled, p) for p in raw.get("trade_plans") or [] if isinstance(p, dict)] \
        if isinstance(raw.get("trade_plans"), list) else []
    plans = unbench(day, views, responses, [p for p in plans if p][:MAX_PLANS])
    plans = make_it_trade(day, views, responses, ruled, plans)
    synthesis = {k: v for k, v in raw.items() if k not in ("trade_plans", "key_conflicts", "error")}
    synthesis["trade_plans"] = number_plans(plans)
    synthesis["key_conflicts"] = conflicts
    return {"value": synthesis, "failure": failure}


# --- the record ----------------------------------------------------------------------------------

def extra_record_rules(day: Day, record: dict) -> list:
    """Reasons the record breaks the rule added after day 3 (benched analysts), by the rule's own check."""
    return [f"benched rule: {p}" for p in new_rule.check(record, day.scores)] if day.day >= 4 else []


def problems_of(day: Day, record: dict) -> list:
    """Everything this module can find wrong with a record, by the page's rules."""
    found = [f"rule {n}: {p}" for n, ps in check.rules(day.check_dir, record).items() for p in ps]
    synthesis = record["synthesis"]
    plans, views, responses = synthesis["trade_plans"], record["round1"], record["round2"]
    ids = [p.get("id") for p in plans]
    if len(set(ids)) != len(ids):
        found.append("plan ids repeat")
    for plan in plans:
        for side in ("sell_leg", "buy_leg"):
            leg = plan.get(side) or {}
            if leg.get("symbol") is not None:
                w = leg.get("weight_pct")
                if leg["symbol"] not in day.symbols or not reading.is_number(w) or not 1 <= w <= 40:
                    found.append(f"plan {plan.get('id')} {side} is not a symbol of the state with a weight from 1 to 40")
    calls = bk.calls_of(record, day.day, day.symbols)
    for role in ("micro", "crowd"):
        if not any(c["role"] == role for c in calls):
            found.append(f"{role} made no call")
    disputes = contested(day, views)
    fills = bk.apply_plans(day.start_book, plans, day.closes, day.day, day.symbols)[0]
    for symbol in disputes:
        items = [i for i in synthesis["key_conflicts"]
                 if any(reading.mentions(t, symbol) for t in reading.strings_inside(i))]
        if not items:
            found.append(f"no conflict item mentions {symbol}")
        for item in items:
            if sum(any(reading.mentions(t, s) for t in reading.strings_inside(item)) for s in disputes) != 1:
                continue
            side = reading.word(item.get("sided_with"))
            if side == "quant" and not day.signal(symbol):
                found.append(f"{symbol} is ruled for quant, which has no signal on it")
            direction = side_direction(day, views, responses, side, symbol)
            banned = {"long": "sell", "short": "buy"}.get(direction)
            if banned and any(f["symbol"] == symbol and f["side"] == banned for f in fills):
                found.append(f"a fill goes against the ruling on {symbol}")
            if banned and any(reading.symbol_in((p.get(f"{banned}_leg") or {}).get("symbol"), day.symbols) == symbol for p in plans):
                found.append(f"a plan leg goes against the ruling on {symbol}")
    if not fills:
        found.append("the plans fill nothing")
    return found + extra_record_rules(day, record)


def run(day: Day, cache, previous_calls: dict) -> dict:
    """The day's record. `cache(name, make)` returns the kept result of a step or makes and keeps it."""
    with ThreadPoolExecutor(3) as pool:
        first = dict(zip(ROLES, pool.map(
            lambda role: cache(f"round1_{role}", lambda: do_round1(day, role, previous_calls)), ROLES)))
    views = {role: first[role]["value"] for role in ROLES}
    with ThreadPoolExecutor(3) as pool:
        second = dict(zip(ROLES, pool.map(
            lambda role: cache(f"round2_{role}", lambda: do_round2(day, role, views)), ROLES)))
    responses = {role: second[role]["value"] for role in ROLES}
    third = cache("synthesis", lambda: do_synthesis(day, views, responses))

    failures = [step["failure"] for step in (*first.values(), *second.values(), third) if step["failure"]]
    record = {"state": day.name, "status": "degraded" if failures else "success", "failures": failures,
              "round1": views, "round2": responses, "synthesis": third["value"],
              "day": day.day, "track_record": day.track}
    record["desk_check"] = problems_of(day, record)             # empty when the record keeps what the desk can check
    return record
