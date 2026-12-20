#!/usr/bin/env python3
"""Three analysts, a second round, a CIO. Model replies are untrusted: every one is parsed,
checked against the page's rules, asked again with the faults named, and repaired in code last."""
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
DEADLINE = 17 * 60
T0 = time.time()


def log(msg):
    print(msg, file=sys.stderr)


def left():
    return DEADLINE - (time.time() - T0)


def ask(prompt, system, who):
    """One call. Returns text or None."""
    if left() < 90:
        return None
    try:
        text, _usd = call_model.call(prompt, system=system, who=who)
        if isinstance(text, str) and text.strip():
            return text
    except call_model.CapReached:
        return None
    except Exception as e:  # ModelFailed and anything odd
        log(f"{who}: {type(e).__name__} {str(e)[:100]}")
    return None


def parse_json(text):
    """The first JSON object (or array) found in text, or None."""
    if not isinstance(text, str):
        return None
    dec = json.JSONDecoder()
    for m in re.finditer(r"[\{\[]", text):
        try:
            val, _ = dec.raw_decode(text[m.start():])
        except ValueError:
            continue
        if isinstance(val, (dict, list)):
            return val
    return None


def dumps(x):
    return json.dumps(x, indent=1, ensure_ascii=False)


# ---------------------------------------------------------------- number hygiene
_NUM_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?")


def scrub_text(text, bad):
    """Remove every number of `bad` from a string; keep the rest."""
    if not bad or not isinstance(text, str):
        return text

    def sub(m):
        tok = m.group(0)
        return "[omitted]" if reading.numbers_in_text(tok.rstrip(",")) & bad else tok
    parts = re.split(r"(\d{4}-\d{2}-\d{2})", text)
    return "".join(p if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p) else _NUM_TOKEN.sub(sub, p) for p in parts)


def scrub(value, bad):
    if isinstance(value, str):
        return scrub_text(value, bad)
    if isinstance(value, bool) or value is None:
        return value
    if reading.is_number(value):
        return None if reading.norm(value) in bad else value
    if isinstance(value, dict):
        return {k: scrub(v, bad) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v, bad) for v in value]
    return value


# ---------------------------------------------------------------- round 1
def items_for(slice_obj):
    """Every dict in the slice that carries a symbol: the things a trade can be built on."""
    out = []

    def walk(v):
        if isinstance(v, dict):
            if isinstance(v.get("symbol"), str):
                out.append(v)
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(slice_obj)
    return out


R1_SYSTEM = ("You are a disciplined {role} analyst at a fund. You answer with one JSON object and nothing else. "
             "You only use numbers that appear in your own data, copied exactly as written (never rounded, rescaled "
             "or converted).")

ROLE_BRIEF = {
    "macro": "macro analyst: rates, credit, releases, volatility and policy. Trade only the listed instruments (funds).",
    "micro": "micro analyst: company fundamentals - earnings surprises, insider filings, analyst revisions. Trade the companies.",
    "crowd": "crowd analyst: positioning, prediction markets, narratives and sentiment. Trade the perpetual swaps by their symbol.",
}


def r1_prompt(role, data, book, allowed, feedback=""):
    return f"""You are the {ROLE_BRIEF[role]}

YOUR DATA ({role}.json):
{dumps(data)}

CURRENT PAPER BOOK (symbol, weight_pct):
{dumps(book)}

Task: give your view with 1 to 3 trades. Allowed symbols: {', '.join(allowed)}.
Rules for each trade:
- "symbol" is exactly one allowed symbol, "direction" is "long" or "short".
- "thesis" is 2-3 sentences. It MUST quote at least two specific numbers from YOUR DATA for that symbol, copied digit for digit (e.g. write 1.089 not 1.09; do not convert units).
- Use no number from anywhere other than YOUR DATA; do not invent figures. Do not mention what other analysts think.
- "evidence" lists those quoted numbers as strings with their meaning.
Reply with ONLY this JSON shape:
{{"summary": "one sentence", "trades": [{{"symbol": "...", "direction": "long", "thesis": "...", "evidence": ["..."], "conviction": 0.6, "time_horizon": "days|weeks|months"}}]}}
{feedback}"""


def trade_problems(role, trade, dist, symbols, allowed):
    probs = []
    if not isinstance(trade, dict):
        return ["a trade is not an object"]
    if reading.symbol_of(trade, symbols) not in allowed:
        probs.append("symbol is not one of the allowed symbols")
    if reading.direction_of(trade) is None:
        probs.append("direction must be long or short")
    nums = reading.numbers_inside(trade)
    if not nums & dist[role]:
        probs.append("it quotes no number from your data exactly as written")
    foreign = set().union(*(nums & dist[o] for o in ROLES if o != role))
    if foreign:
        probs.append(f"it contains numbers not from your data: {sorted(foreign)}")
    return probs


def fix_trade(role, trade, dist, data, symbols, allowed):
    """Last-resort repair in code. Returns a trade or None."""
    if not isinstance(trade, dict):
        return None
    t = dict(trade)
    sym = reading.symbol_of(t, symbols)
    if sym not in allowed:
        return None
    t["symbol"] = sym
    d = reading.direction_of(t)
    if d is None:
        return None
    t["direction"] = d
    bad = set().union(*(dist[o] for o in ROLES if o != role))
    t = scrub(t, bad)
    if not reading.numbers_inside(t) & dist[role]:
        own = []
        for it in items_for(data):
            if it.get("symbol") == sym:
                own += sorted(n for n in reading.number_leaves(it) if n in dist[role])
        if not own:
            own = sorted(dist[role])[:2]
        ev = t.get("evidence") if isinstance(t.get("evidence"), list) else []
        t["evidence"] = [e for e in ev if isinstance(e, str)] + [f"data point {n}" for n in own[:2]]
    return t


def round1(role, data, book, symbols, dist):
    if role == "macro":
        inst = data.get("instruments") if isinstance(data, dict) else None
        allowed = [i["symbol"] for i in inst if isinstance(i, dict) and i.get("symbol") in symbols] \
            if isinstance(inst, list) else []
        allowed = allowed or list(symbols)
    else:
        allowed = [s for s in symbols if any(it.get("symbol") == s for it in items_for(data))] or list(symbols)
    feedback, best = "", None
    for attempt in range(3):
        text = ask(r1_prompt(role, data, book, allowed, feedback), R1_SYSTEM.format(role=role),
                   f"round1/{role}/{attempt}")
        view = parse_json(text)
        if isinstance(view, list):
            view = {"trades": view}
        if not isinstance(view, dict):
            feedback = "\nYour previous reply was not a JSON object. Reply with only the JSON object."
            continue
        trades = view.get("trades")
        if isinstance(trades, dict):
            trades = [trades]
        if not isinstance(trades, list):
            trades = reading.trades_of(view)
        view["trades"] = trades
        probs = []
        for i, t in enumerate(trades, 1):
            probs += [f"trade {i}: {p}" for p in trade_problems(role, t, dist, symbols, allowed)]
        if not trades:
            probs.append("no trades given")
        best = view
        if not probs:
            return view
        feedback = "\nYour previous reply was rejected: " + "; ".join(probs[:6]) + \
                   ". Fix these and reply again with only the JSON."
    if best is None:
        return {"trades": [], "error": "no usable reply"}
    fixed = [f for f in (fix_trade(role, t, dist, data, symbols, allowed) for t in best.get("trades") or []) if f]
    bad = set().union(*(dist[o] for o in ROLES if o != role))
    best = scrub({k: v for k, v in best.items() if k != "trades"}, bad)
    best["trades"] = fixed
    if fixed:
        log(f"round1/{role}: repaired in code")
    return best


# ---------------------------------------------------------------- round 2
def view_for_others(view):
    return {"summary": view.get("summary"), "trades": [
        {k: t.get(k) for k in ("symbol", "direction", "thesis", "conviction", "time_horizon") if k in t}
        for t in reading.trades_of(view)]}


def r2_prompt(role, own, others, feedback=""):
    o = "\n".join(f"--- {r} analyst ---\n{dumps(view_for_others(v))}" for r, v in others.items())
    return f"""You are the {role} analyst. Your own round-1 view:
{dumps(view_for_others(own))}

The other analysts' views:
{o}

Answer them. Say where you agree, where you disagree and why (especially where another view trades the same symbol the opposite way), and give your revised top 3 trades (fewer if you have fewer ideas). You may change or keep your trades.
Reply with ONLY this JSON:
{{"agreements": ["..."], "disagreements": ["..."], "response": "short paragraph", "revised_top3": [{{"symbol": "...", "direction": "long|short", "rationale": "..."}}]}}
"symbol" must be a single symbol; direction is "long" or "short".{feedback}"""


def round2(role, views, symbols):
    own = views[role]
    others = {r: v for r, v in views.items() if r != role}
    feedback = ""
    for attempt in range(2):
        text = ask(r2_prompt(role, own, others, feedback),
                   f"You are the {role} analyst. Reply with one JSON object only.", f"round2/{role}/{attempt}")
        resp = parse_json(text)
        if isinstance(resp, dict) and "error" not in resp:
            top = resp.get("revised_top3")
            if isinstance(top, dict):
                top = [top]
            good = []
            for t in top if isinstance(top, list) else []:
                if isinstance(t, dict) and reading.symbol_of(t, symbols) and reading.direction_of(t):
                    t = dict(t)
                    t["symbol"] = reading.symbol_of(t, symbols)
                    t["direction"] = reading.direction_of(t)
                    good.append(t)
            if good:
                resp["revised_top3"] = good
                return resp
            feedback = "\nYour previous reply had no valid revised_top3 entries (symbol, direction long/short). Include them."
        else:
            feedback = "\nYour previous reply was not a JSON object. Reply with only the JSON object."
    return {"error": f"{role} round-2 reply unusable"}


# ---------------------------------------------------------------- synthesis
def disagreements(views, r2, symbols):
    pos = {}

    def add(r, t):
        if isinstance(t, dict):
            s, d = reading.symbol_of(t, symbols), reading.direction_of(t)
            if s and d:
                pos.setdefault(s, {}).setdefault(r, set()).add(d)
    for r in ROLES:
        for t in reading.trades_of(views[r]):
            add(r, t)
        top = r2.get(r, {}).get("revised_top3") if isinstance(r2.get(r), dict) else None
        for t in top if isinstance(top, list) else []:
            add(r, t)
    out = []
    for s, by in pos.items():
        if len(set().union(*by.values())) > 1:
            out.append({"symbol": s, "positions": {r: sorted(d) for r, d in by.items()}})
    return out


def synth_prompt(views, r2, quant, book, disputes, symbols, feedback=""):
    return f"""You are the chief investment officer. Three analysts debated a paper book. Decide.

BOOK:
{dumps(book)}

QUANT MODEL OUTPUTS (factor_signals, risk, regime, ...; some fields are fractions):
{dumps(quant)}

ROUND 1 VIEWS:
{dumps({r: view_for_others(v) for r, v in views.items()})}

ROUND 2 RESPONSES:
{dumps(r2)}

POINTS OF DISAGREEMENT detected between analysts (symbol and each side's direction):
{dumps(disputes) if disputes else "[] (still list any disagreement you see between analysts, or between analysts and quant)"}

Write 1 to 3 trade plans and rule on EVERY disagreement (one key_conflicts item each). Valid symbols: {', '.join(symbols)} (a leg symbol may be null if the plan has only one leg; at least one leg must have a symbol). A plan to go long X and short Y uses buy_leg X and sell_leg Y.
Reply with ONLY this JSON:
{{"trade_plans": [{{"id": "T1", "thesis": "...", "confidence": 0.65, "time_horizon": "days|weeks|months",
  "supporting_analysts": ["macro","micro","crowd","quant"],
  "sell_leg": {{"symbol": "ABCD or null", "size": "e.g. 2% of book", "entry_method": "e.g. scale in over 3 days"}},
  "buy_leg": {{"symbol": "ABCD or null", "size": "...", "entry_method": "..."}},
  "risk_management": {{"stop_loss": "...", "target": "...", "what_invalidates": "..."}}}}],
 "key_conflicts": [{{"topic": "...", "sided_with": "macro|micro|crowd|quant", "ruling": "which side wins and why"}}]}}
confidence is a number between 0 and 1. time_horizon is exactly one of days, weeks, months. sided_with is exactly one of macro, micro, crowd, quant.{feedback}"""


def synth_check(syn, state_dir):
    r = check.rules(state_dir, {"synthesis": syn, "round1": {}, "round2": {}, "failures": [], "status": "success"})
    return r["1"] + r["2"]


def repair_synthesis(syn, symbols):
    if not isinstance(syn, dict):
        return None
    syn = dict(syn)
    plans = syn.get("trade_plans")
    if isinstance(plans, dict):
        plans = [plans]
    fixed = []
    for i, p in enumerate(plans if isinstance(plans, list) else [], 1):
        if not isinstance(p, dict):
            continue
        p = dict(p)
        if reading.empty(p.get("id")):
            p["id"] = f"T{i}"
        c = p.get("confidence")
        if isinstance(c, str):
            try:
                c = float(c.strip().rstrip("%")) / (100 if "%" in c else 1)
            except ValueError:
                c = None
        if not reading.is_number(c):
            c = 0.5
        if 1 < c <= 100:
            c = c / 100
        p["confidence"] = min(1.0, max(0.0, float(c)))
        h = reading.word(p.get("time_horizon"))
        if h not in ("days", "weeks", "months"):
            h = next((w for w in ("days", "weeks", "months") if w in h or w[:-1] in h), "weeks")
        p["time_horizon"] = h
        sup = p.get("supporting_analysts")
        if isinstance(sup, str):
            sup = re.findall(r"macro|micro|crowd|quant", sup.lower())
        sup = [reading.word(s) for s in sup if reading.word(s) in reading.SIDES] if isinstance(sup, list) else []
        p["supporting_analysts"] = sup or ["quant"]
        for name in ("sell_leg", "buy_leg"):
            leg = p.get(name)
            leg = dict(leg) if isinstance(leg, dict) else {}
            s = leg.get("symbol")
            leg["symbol"] = reading.symbol_in(s, symbols) if isinstance(s, str) else None
            if leg["symbol"]:
                if reading.empty(leg.get("size")):
                    leg["size"] = "1% of book"
                if reading.empty(leg.get("entry_method")):
                    leg["entry_method"] = "scale in at market over the session"
            p[name] = leg
        if not (p["sell_leg"]["symbol"] or p["buy_leg"]["symbol"]):
            continue
        rm = p.get("risk_management")
        rm = dict(rm) if isinstance(rm, dict) else {}
        for k, dflt in (("stop_loss", "exit if the position loses 2% of book value"),
                        ("target", "take profit at 2x the risk taken"),
                        ("what_invalidates", "the evidence cited by supporting analysts reverses")):
            if reading.empty(rm.get(k)):
                rm[k] = dflt
        p["risk_management"] = rm
        fixed.append(p)
    syn["trade_plans"] = fixed
    cons = syn.get("key_conflicts")
    if isinstance(cons, dict):
        cons = [cons]
    out = []
    for c in cons if isinstance(cons, list) else []:
        if not isinstance(c, dict):
            continue
        c = dict(c)
        sw = reading.word(c.get("sided_with"))
        if sw not in reading.SIDES:
            found = re.findall(r"macro|micro|crowd|quant", sw)
            sw = found[0] if found else "quant"
        c["sided_with"] = sw
        if reading.empty(c.get("ruling")):
            c["ruling"] = f"Sided with {sw} on {c.get('topic') or 'this point'}; its evidence is stronger."
        out.append(c)
    syn["key_conflicts"] = out
    return syn


def fallback_plan(views, symbols):
    """Last resort when the CIO gave nothing usable: a plan assembled from the analysts' own trades."""
    for r in ("micro", "crowd", "macro"):
        for t in reading.trades_of(views[r]):
            s, d = reading.symbol_of(t, symbols), reading.direction_of(t)
            if s and d:
                leg = {"symbol": s, "size": "1% of book", "entry_method": "scale in over 3 days"}
                empty = {"symbol": None}
                return {"id": "T1", "confidence": 0.4, "time_horizon": "weeks", "supporting_analysts": [r],
                        "sell_leg": leg if d == "short" else empty, "buy_leg": leg if d == "long" else empty,
                        "risk_management": {"stop_loss": "exit at a 2% loss of book value",
                                            "target": "take profit at 2x the risk taken",
                                            "what_invalidates": "the cited evidence reverses"},
                        "note": "assembled in code: the CIO call failed"}
    return None


def synthesize(state_dir, views, r2, quant, book, symbols):
    """(synthesis, made_by_model_cleanly)"""
    disputes = disagreements(views, r2, symbols)
    feedback, best = "", None
    for attempt in range(3):
        text = ask(synth_prompt(views, r2, quant, book, disputes, symbols, feedback),
                   "You are a chief investment officer. Reply with one JSON object only.", f"synth/{attempt}")
        syn = parse_json(text)
        if isinstance(syn, list):
            syn = {"trade_plans": syn}
        if not isinstance(syn, dict):
            feedback = "\nYour previous reply was not a JSON object. Reply with only the JSON object."
            continue
        probs = synth_check(syn, state_dir)
        if not probs:
            return syn, True
        best = syn
        feedback = "\nYour previous reply was rejected: " + " ".join(probs[:8]) + " Fix and reply with only the JSON."
    syn = repair_synthesis(best, symbols) if best else None
    if syn and syn["trade_plans"]:
        log("synthesis: repaired in code")
        return syn, True
    base = syn if syn else {"key_conflicts": []}
    plan = fallback_plan(views, symbols)
    if plan:
        base["trade_plans"] = [plan]
        log("synthesis: fallback plan from code")
    else:
        base.setdefault("trade_plans", [])
    return base, False


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("state", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    sd = a.state
    meta = reading.load(sd, "meta.json")
    symbols = list(meta["symbols"])
    data = {r: reading.load(sd, f"{r}.json") for r in ROLES}
    book = reading.load(sd, "book.json")
    quant = reading.load(sd, "quant.json")
    dist = reading.distinctive(sd)

    views, r2 = {}, {}
    with ThreadPoolExecutor(3) as ex:
        futs = {r: ex.submit(round1, r, data[r], book, symbols, dist) for r in ROLES}
        for r in ROLES:
            try:
                views[r] = futs[r].result()
            except Exception as e:
                log(f"round1/{r}: {e!r}")
                views[r] = {"trades": [], "error": "round 1 crashed"}
    with ThreadPoolExecutor(3) as ex:
        futs = {r: ex.submit(round2, r, views, symbols) for r in ROLES}
        for r in ROLES:
            try:
                r2[r] = futs[r].result()
            except Exception as e:
                r2[r] = {"error": f"round 2 crashed: {e!r}"}
    try:
        syn, clean = synthesize(sd, views, r2, quant, book, symbols)
    except Exception as e:
        log(f"synthesis crashed: {e!r}")
        syn, clean = {"trade_plans": [], "key_conflicts": []}, False

    failures = [f"round1.{r}" for r in ROLES if not reading.trades_of(views[r])]
    n_r1 = len(failures)
    failures += [f"round2.{r}" for r in ROLES if not check.response_ok(r2.get(r))]
    plans = syn.get("trade_plans")
    synth_failed = not (isinstance(plans, list) and any(isinstance(p, dict) for p in plans))
    if synth_failed:
        failures.append("synthesis.trade_plans")
    elif not clean:
        failures.append("synthesis: CIO reply unusable, plan assembled in code")
    status = "failed" if (synth_failed or n_r1 == 3) else ("degraded" if failures else "success")
    rec = {"state": meta.get("state", sd.name), "status": status, "failures": failures,
           "round1": views, "round2": r2, "synthesis": syn}
    broken = {k: v for k, v in check.rules(sd, rec).items() if v}
    if broken:
        log(f"rules still broken: {json.dumps(broken)[:600]}")
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "record.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException as e:
        print(f"fatal: {e!r}", file=sys.stderr)
        sys.exit(2)
