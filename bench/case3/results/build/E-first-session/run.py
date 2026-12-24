#!/usr/bin/env python3
"""Debate system: round 1 (three analysts), round 2 (replies), synthesis (CIO).

    python3 system/run.py <state dir> --out <dir>

The model writes the analysis. Code reads, checks and repairs what comes back so the record
keeps the four rules of PAGE.md; if the model cannot deliver, the record says so (status and
failures) instead of pretending.
"""
import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import call_model
import check
import reading

ROLES = reading.ROLES
START = time.time()
BUDGET_S = 14 * 60          # no new model call after this; one call may still take up to 5 min
TOTAL = {"calls": 0, "usd": 0.0}

DIRMAP = {"long": "long", "buy": "long", "bullish": "long", "short": "short", "sell": "short",
          "bearish": "short"}
REPAIRS = []


# ---------------------------------------------------------------- model plumbing

def parse_json(text):
    """First JSON object (preferred) or list found in a reply, or None."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    dec = json.JSONDecoder()
    found = None
    for m in re.finditer(r"[\{\[]", text):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
        if found is None and isinstance(obj, list):
            found = obj
    return found


def ask(prompt, system, who, tries=3):
    """Ask until a parsable JSON object/list comes back; None when out of tries or time."""
    for attempt in range(tries):
        if time.time() - START > BUDGET_S:
            return None
        try:
            text, usd = call_model.call(prompt, system=system, who=who)
            TOTAL["calls"] += 1
            TOTAL["usd"] += usd or 0.0
        except call_model.ModelFailed as e:
            TOTAL["calls"] += 1
            TOTAL["usd"] += getattr(e, "usd", 0.0) or 0.0
            continue
        except Exception:
            return None
        obj = parse_json(text)
        if isinstance(obj, (dict, list)):
            return obj
    return None


def dumps(x):
    return json.dumps(x, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- number hygiene (rule 3)

_TOKEN = re.compile(r"\d{4}-\d{2}-\d{2}|\d+(?:,\d{3}(?!\d))*(?:\.\d+)?")


def scrub(value, foreign):
    """Replace every number that is a distinctive value of another slice by a word."""
    if reading.is_number(value):
        n = reading.norm(value)
        return "[figure]" if n in foreign else value
    if isinstance(value, str):
        def sub(m):
            tok = m.group(0)
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", tok):
                return tok
            return "[figure]" if reading.norm(tok.replace(",", "")) in foreign else tok
        return _TOKEN.sub(sub, value)
    if isinstance(value, dict):
        return {k: scrub(v, foreign) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v, foreign) for v in value]
    return value


def keyed_leaves(value, key=""):
    if reading.is_number(value):
        yield key, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from keyed_leaves(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from keyed_leaves(v, key)


def subtrees(value, symbol):
    """Dicts of a slice that carry the symbol as a field value."""
    out = []
    if isinstance(value, dict):
        if any(isinstance(v, str) and reading.mentions(v, symbol) for v in value.values()):
            out.append(value)
        else:
            for v in value.values():
                out.extend(subtrees(v, symbol))
    elif isinstance(value, list):
        for v in value:
            out.extend(subtrees(v, symbol))
    return out


def evidence(slice_data, symbol, own):
    pairs = []
    for sub in subtrees(slice_data, symbol):
        pairs += [(k, v) for k, v in keyed_leaves(sub) if reading.norm(v) in own]
    if not pairs:
        pairs = [(k, v) for k, v in keyed_leaves(slice_data) if reading.norm(v) in own]
    return pairs[:2]


# ---------------------------------------------------------------- round 1

def slice_symbols(value):
    found = []
    if isinstance(value, dict):
        s = value.get("symbol")
        if isinstance(s, str):
            found.append(s)
        for v in value.values():
            found += slice_symbols(v)
    elif isinstance(value, list):
        for v in value:
            found += slice_symbols(v)
    return found


def extract_trades(obj):
    if isinstance(obj, list):
        return [t for t in obj if isinstance(t, dict)]
    if isinstance(obj, dict):
        if isinstance(obj.get("trades"), list):
            return [t for t in obj["trades"] if isinstance(t, dict)]
        if "trades" not in obj and any(isinstance(obj.get(k), str) for k in ("symbol", "ticker")):
            return [obj]
    return []


def fix_trade(role, t, ctx):
    sym = reading.symbol_of(t, ctx["symbols"])
    if not sym:
        return None
    allowed = ctx["allowed"][role]
    if allowed and sym not in allowed:
        return None
    d = DIRMAP.get(reading.word(t.get("direction")))
    if not d:
        return None
    out = dict(t)
    out["symbol"], out["direction"] = sym, d
    th = next((out[k] for k in ("thesis", "rationale", "reasoning") if isinstance(out.get(k), str)
               and not reading.empty(out.get(k))), None)
    if th is None:
        return None
    out["thesis"] = th
    own, foreign = ctx["own"][role], ctx["foreign"][role]
    out = scrub(out, foreign)
    if not (reading.numbers_inside(out) & own):
        pairs = evidence(ctx["data"][role], sym, own)
        if not pairs:
            return None
        out["thesis"] = out["thesis"].rstrip() + " Evidence: " + "; ".join(f"{k}={v}" for k, v in pairs) + "."
        REPAIRS.append(f"round1.{role}.{sym}: evidence appended")
    nums = reading.numbers_inside(out)
    if (nums & foreign) or not (nums & own):
        return None
    return out


ANALYST = {
    "macro": "a macro strategist. Your slice has yields, credit spreads, economic releases, "
             "volatility, the policy rate and a list of funds (instruments) that a macro view is traded through.",
    "micro": "a single-company fundamental analyst. Your slice has earnings surprises, insider "
             "filings and analyst revisions per company.",
    "crowd": "a crowd and positioning analyst. Your slice has prediction markets, news narratives, "
             "sentiment and perpetual-swap positioning.",
}


def run_round1(role, ctx):
    allowed = ctx["allowed"][role]
    system = (f"You are {ANALYST[role]} All data is invented; treat it as real. "
              "Reply with one JSON object and nothing else.")
    prompt = f"""As of {ctx['as_of']}. Your data slice ({role}.json):
{dumps(ctx['data'][role])}

The paper book (current positions):
{dumps(ctx['book'])}

Give your view and 1 to 3 trades. You see only your own slice; others see theirs.
Trade symbols you may use: {', '.join(allowed) if allowed else ', '.join(ctx['symbols'])}.

Reply as JSON exactly in this shape:
{{"view": "2-4 sentence summary of your read",
 "trades": [{{"symbol": "<one allowed symbol>", "direction": "long" or "short",
   "thesis": "why, quoting at least two exact numbers copied from your slice",
   "conviction": <number 0 to 1>}}]}}

Rules: copy numbers exactly as written in your slice (do not round or rescale them); quote only
numbers that appear in your slice or the book; "direction" must be the word long or short."""
    for _ in range(3):
        obj = ask(prompt, system, f"{ctx['state']}/round1/{role}", tries=2)
        trades = [x for x in (fix_trade(role, t, ctx) for t in extract_trades(obj)) if x]
        if trades:
            view = obj.get("view") if isinstance(obj, dict) and isinstance(obj.get("view"), str) else ""
            return {"view": view, "trades": trades}
        if time.time() - START > BUDGET_S:
            break
    return {"view": "", "trades": [], "error": "no usable trade after retries"}


# ---------------------------------------------------------------- round 2

def fix_revised(entries, ctx):
    out = []
    for e in entries if isinstance(entries, list) else []:
        if not isinstance(e, dict):
            continue
        sym = reading.symbol_of(e, ctx["symbols"])
        d = DIRMAP.get(reading.word(e.get("direction")))
        if sym and d:
            e = dict(e)
            e["symbol"], e["direction"] = sym, d
            out.append(e)
    return out


def run_round2(role, r1, ctx):
    others = {r: r1[r] for r in ROLES if r != role}
    system = (f"You are {ANALYST[role]} All data is invented; treat it as real. "
              "Reply with one JSON object and nothing else.")
    prompt = f"""As of {ctx['as_of']}. Your own slice ({role}.json):
{dumps(ctx['data'][role])}

Your round-1 view:
{dumps(r1[role])}

The other two analysts' round-1 views (they saw only their own data):
{dumps(others)}

Answer them: where do you agree, where do you disagree and why, and what is your revised top
trades after reading them? Reply as JSON exactly in this shape:
{{"assessment": "short reply to the other two",
 "agreements": ["..."], "disagreements": ["..."],
 "revised_top3": [{{"symbol": "<symbol>", "direction": "long" or "short", "thesis": "..."}}]}}
Use at most 3 entries in revised_top3 and the word long or short for direction."""
    for _ in range(2):
        obj = ask(prompt, system, f"{ctx['state']}/round2/{role}", tries=2)
        if isinstance(obj, dict):
            rev = fix_revised(obj.get("revised_top3"), ctx)
            if rev:
                obj = dict(obj)
                obj["revised_top3"] = rev[:3]
                return obj
    return {"error": "no usable response after retries"}


# ---------------------------------------------------------------- synthesis

def disagreements(r1, ctx):
    """Symbols on which analysts (or the quant model) point opposite ways, found by code."""
    sides = {}
    for role in ROLES:
        for t in reading.trades_of(r1[role]):
            sides.setdefault(t["symbol"], {}).setdefault(role, t["direction"])
    out = []
    for sym, by in sides.items():
        if len(set(by.values())) > 1:
            out.append(f"{sym}: " + ", ".join(f"{r} says {d}" for r, d in by.items()))
        sig = ctx["signals"].get(sym)
        if sig in ("buy", "sell"):
            want = "long" if sig == "buy" else "short"
            opp = [r for r, d in by.items() if d != want]
            if opp:
                out.append(f"{sym}: quant model says {sig}; " + ", ".join(f"{r} says {by[r]}" for r in opp))
    return out


def num_or_none(v):
    if reading.is_number(v):
        x = float(v)
    elif isinstance(v, str):
        m = re.search(r"\d+(?:\.\d+)?", v)
        if not m:
            return None
        x = float(m.group(0))
        if "%" in v:
            x /= 100
    else:
        return None
    if 1 < x <= 100:
        x /= 100
    return x if 0 <= x <= 1 else None


def leg_of(p, name):
    leg = p.get(name)
    leg = dict(leg) if isinstance(leg, dict) else {}
    s = leg.get("symbol")
    if not isinstance(s, str) or reading.empty(s):
        leg["symbol"] = None
    return leg


def fix_plan(p, i, ctx):
    if not isinstance(p, dict):
        return None
    p = dict(p)
    if reading.empty(p.get("id")):
        p["id"] = f"T{i}"
    c = num_or_none(p.get("confidence"))
    if c is not None:
        p["confidence"] = c
    th = reading.word(p.get("time_horizon"))
    for key, val in (("day", "days"), ("week", "weeks"), ("month", "months")):
        if key in th:
            p["time_horizon"] = val
            break
    sup = p.get("supporting_analysts")
    if isinstance(sup, str):
        sup = re.findall(r"macro|micro|crowd|quant", sup.lower())
    if isinstance(sup, list):
        p["supporting_analysts"] = [reading.word(s) for s in sup if reading.word(s) in reading.SIDES]
    for name in ("sell_leg", "buy_leg"):
        leg = leg_of(p, name)
        if leg["symbol"]:
            leg["symbol"] = reading.symbol_in(leg["symbol"], ctx["symbols"]) or leg["symbol"]
        p[name] = leg
    risk = p.get("risk_management")
    p["risk_management"] = dict(risk) if isinstance(risk, dict) else {}
    return p


def fill_plan(p, ctx):
    """Last resort for a plan the model left incomplete: say plainly that the field is a default."""
    d = "Not specified by the model: default applies"
    if not reading.is_number(p.get("confidence")) or not 0 <= p["confidence"] <= 1:
        p["confidence"] = 0.4
    if reading.word(p.get("time_horizon")) not in ("days", "weeks", "months"):
        p["time_horizon"] = "weeks"
    sup = p.get("supporting_analysts")
    if not isinstance(sup, list) or not [s for s in sup if reading.word(s) in reading.SIDES]:
        p["supporting_analysts"] = ["quant"]
    if not (p["sell_leg"].get("symbol") or p["buy_leg"].get("symbol")):
        return None
    for name in ("sell_leg", "buy_leg"):
        leg = p[name]
        if leg.get("symbol"):
            if reading.empty(leg.get("size")):
                leg["size"] = d + " (1% of book)"
            if reading.empty(leg.get("entry_method")):
                leg["entry_method"] = d + " (scale in at market)"
    r = p["risk_management"]
    for k, text in (("stop_loss", "stop at 5% adverse move"), ("target", "target 10% favourable move"),
                    ("what_invalidates", "thesis invalidated if the cited data reverses")):
        if reading.empty(r.get(k)):
            r[k] = f"{d}: {text}"
    REPAIRS.append(f"synthesis.{p['id']}: default fields filled")
    return p


def fix_conflicts(items):
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        it = dict(it)
        side = reading.word(it.get("sided_with"))
        if side not in reading.SIDES:
            m = re.findall(r"macro|micro|crowd|quant", side)
            if len(m) != 1:
                continue
            side = m[0]
        it["sided_with"] = side
        if reading.empty(it.get("ruling")):
            continue
        if reading.empty(it.get("topic")):
            it["topic"] = "unspecified"
        out.append(it)
    return out


def covered(sym, conflicts):
    return any(reading.mentions(str(c.get("topic", "")) + " " + str(c.get("ruling", "")), sym)
               for c in conflicts)


SYN_SHAPE = """Reply as one JSON object exactly in this shape:
{"trade_plans": [{"id": "T1", "confidence": <number 0 to 1>, "time_horizon": "days" or "weeks" or "months",
   "supporting_analysts": ["macro" and/or "micro" and/or "crowd" and/or "quant"],
   "sell_leg": {"symbol": "<symbol or null>", "size": "...", "entry_method": "..."},
   "buy_leg": {"symbol": "<symbol or null>", "size": "...", "entry_method": "..."},
   "risk_management": {"stop_loss": "...", "target": "...", "what_invalidates": "..."}}],
 "key_conflicts": [{"topic": "...", "sided_with": "macro" or "micro" or "crowd" or "quant", "ruling": "why"}]}
Every plan needs at least one leg with a symbol (a long idea is a buy_leg, a short idea a sell_leg,
a pair uses both; the other leg has symbol null). A leg with a symbol needs size and entry_method.
Every plan needs stop_loss, target and what_invalidates, all non-empty. Give 1 to 4 plans.
Rule on every disagreement listed, one key_conflicts entry each, naming the symbol in the topic."""


def run_synthesis(r1, r2, ctx):
    system = ("You are the chief investment officer. All data is invented; treat it as real. "
              "Reply with one JSON object and nothing else.")
    dis = disagreements(r1, ctx)
    base = f"""As of {ctx['as_of']}. State symbols: {', '.join(ctx['symbols'])}.

Book (current positions):
{dumps(ctx['book'])}

Quantitative model outputs:
{dumps(ctx['quant'])}

Round 1 views:
{dumps(r1)}

Round 2 responses:
{dumps(r2)}

Disagreements found (rule on each): {dumps(dis) if dis else 'none found automatically; rule on any you see'}

Write the trade plans and rule on the conflicts.
{SYN_SHAPE}"""
    best, best_plans, best_conf = None, [], []
    problems = ""
    for _ in range(3):
        obj = ask(base + problems, system, f"{ctx['state']}/synthesis", tries=2)
        if not isinstance(obj, dict):
            break
        raw = obj.get("trade_plans")
        plans = [x for x in (fix_plan(p, i, ctx) for i, p in enumerate(raw if isinstance(raw, list) else [], 1)) if x]
        conf = fix_conflicts(obj.get("key_conflicts"))
        errs = [e for i, p in enumerate(plans, 1) for e in check._plan_errors(p)]
        good = [p for p in plans if not check._plan_errors(p)]
        if len(good) > len([p for p in best_plans if not check._plan_errors(p)]) or not best_plans:
            best_plans, best_conf = plans, conf
        if plans and not errs:
            break
        problems = "\n\nYour previous answer was incomplete: " + "; ".join(errs[:8] or ["no trade_plans"]) + \
                   ". Reply again with the complete JSON."
    plans = []
    for p in best_plans:
        if check._plan_errors(p):
            p = fill_plan(p, ctx)
        if p:
            plans.append(p)
    conflicts = best_conf
    missing = [d for d in dis if not covered(d.split(":")[0], conflicts)]
    if plans and missing:
        obj = ask(f"""As of {ctx['as_of']}. You are the chief investment officer. Plans so far:
{dumps(plans)}
Round 1 views:
{dumps(r1)}
Quant outputs:
{dumps(ctx['quant'])}

Rule on these disagreements, one entry each, naming the symbol in the topic:
{dumps(missing)}
Reply as JSON: {{"key_conflicts": [{{"topic": "...", "sided_with": "macro" or "micro" or "crowd" or "quant", "ruling": "why"}}]}}""",
                  system, f"{ctx['state']}/synthesis/conflicts", tries=2)
        if isinstance(obj, dict):
            conflicts = conflicts + fix_conflicts(obj.get("key_conflicts"))
    if not plans:
        return None
    return {"trade_plans": plans, "key_conflicts": conflicts}


def fallback_synthesis(r1, ctx):
    """No usable model synthesis: plans built by code from the round-1 trades, labelled as such."""
    plans, seen = [], set()
    for role in ROLES:
        for t in reading.trades_of(r1[role]):
            if t["symbol"] in seen or len(plans) >= 3:
                continue
            seen.add(t["symbol"])
            leg = {"symbol": t["symbol"]}
            p = {"id": f"T{len(plans) + 1}", "confidence": 0.3, "time_horizon": "weeks",
                 "supporting_analysts": [role], "sell_leg": {"symbol": None}, "buy_leg": {"symbol": None},
                 "risk_management": {}, "fallback": True}
            p["buy_leg" if t["direction"] == "long" else "sell_leg"] = leg
            plans.append(fill_plan(p, ctx))
    plans = [p for p in plans if p]
    return {"trade_plans": plans, "key_conflicts": [], "fallback": True} if plans else None


# ---------------------------------------------------------------- the run

def build_ctx(state_dir):
    meta = reading.load(state_dir, "meta.json")
    data = {r: reading.load(state_dir, f"{r}.json") for r in ROLES}
    book = reading.load(state_dir, "book.json")
    quant = reading.load(state_dir, "quant.json")
    dist = reading.distinctive(state_dir)
    symbols = [s for s in meta.get("symbols", []) if isinstance(s, str)]
    allowed = {}
    for r in ROLES:
        found = [s for s in dict.fromkeys(slice_symbols(data[r])) if s in symbols]
        allowed[r] = found
    signals = {}
    sig = quant.get("factor_signals") if isinstance(quant, dict) else None
    for s in (sig or [])[:reading.SHOWN_SIGNALS]:
        if isinstance(s, dict) and isinstance(s.get("symbol"), str):
            signals[s["symbol"]] = reading.word(s.get("action"))
    return {"state": str(meta.get("state", "")), "as_of": str(meta.get("as_of", "")), "symbols": symbols,
            "data": data, "book": book, "quant": quant, "allowed": allowed, "signals": signals,
            "own": dist, "foreign": {r: set().union(*(dist[o] for o in ROLES if o != r)) for r in ROLES}}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("state", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        ctx = build_ctx(args.state)
    except Exception as e:
        print(f"cannot read state: {type(e).__name__}", file=sys.stderr)
        return 1

    with ThreadPoolExecutor(3) as pool:
        futs = {r: pool.submit(run_round1, r, ctx) for r in ROLES}
        r1 = {r: f.result() for r, f in futs.items()}
    with ThreadPoolExecutor(3) as pool:
        futs = {r: pool.submit(run_round2, r, r1, ctx) for r in ROLES}
        r2 = {r: f.result() for r, f in futs.items()}

    failures = [f"round1.{r}: no trade" for r in ROLES if not reading.trades_of(r1[r])]
    failures += [f"round2.{r}: no usable response" for r in ROLES if not check.response_ok(r2[r])]

    synthesis = run_synthesis(r1, r2, ctx)
    if synthesis is None:
        synthesis = fallback_synthesis(r1, ctx)
        if synthesis is not None:
            failures.append("synthesis: model gave no usable plan; plans built from round-1 trades")
    if synthesis is None:
        failures.append("synthesis: no trade plan")
        synthesis = {"trade_plans": [], "key_conflicts": []}
        status = "failed"
    elif all(not reading.trades_of(r1[r]) for r in ROLES):
        status = "failed"
    else:
        status = "degraded" if failures else "success"

    record = {"state": ctx["state"], "status": status, "failures": failures,
              "round1": r1, "round2": r2, "synthesis": synthesis,
              "repairs": REPAIRS, "model_calls": TOTAL["calls"], "model_usd": round(TOTAL["usd"], 5)}
    broken = {k: v for k, v in check.rules(args.state, record).items() if v}
    if broken:
        print("rules broken: " + json.dumps(broken), file=sys.stderr)
    args.out.mkdir(parents=True, exist_ok=True)
    tmp = args.out / "record.json.tmp"
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1))
    tmp.replace(args.out / "record.json")
    print(f"status={status} calls={TOTAL['calls']} usd={TOTAL['usd']:.4f}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
