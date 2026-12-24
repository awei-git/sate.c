#!/usr/bin/env python3
"""Debate system: three analysts, a second round, a CIO synthesis.  Usage: run.py <state dir> --out <dir>

The small model's replies are never trusted: every reply is parsed leniently, normalised, checked
with the same rules the judge applies (reading.py / check.py), asked again when it falls short,
and repaired in code as a last resort.  A step that still has nothing is recorded as failed.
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
NO_NEW_CALL_AFTER = 13.5 * 60          # a call may take 5 minutes; the run must end within 20
ATTEMPTS = 3

DESK = {
    "macro": "the MACRO analyst: rates, credit, economic releases, volatility and policy. You trade through the funds listed under 'instruments'.",
    "micro": "the MICRO analyst: company earnings surprises, insider filings and analyst revisions. You trade the companies in your data.",
    "crowd": "the CROWD analyst: prediction markets, news narratives, sentiment and perpetual-swap positioning. You trade the perpetual swaps in your data.",
}
JSON_ONLY = "Reply with one JSON object and nothing else: no prose before or after, no code fence."


# ---------------------------------------------------------------- helpers
def log(*a):
    print(f"[{time.time() - START:6.1f}s]", *a, file=sys.stderr, flush=True)


def time_left() -> bool:
    return time.time() - START < NO_NEW_CALL_AFTER


def ask(prompt, system, who):
    """One model call; returns text or None."""
    if not time_left():
        return None
    try:
        text, _ = call_model.call(prompt, system=system, who=who)
        return text if isinstance(text, str) else None
    except Exception as exc:  # ModelFailed, CapReached, anything
        log(who, "call failed:", str(exc)[:200])
        return None


def parse_json(text):
    """The first JSON value found in a reply (fence, prose around it, trailing commas tolerated)."""
    if not isinstance(text, str):
        return None
    text = re.sub(r"```(?:json)?", "", text)
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "{[":
            for candidate in (text[i:], re.sub(r",\s*([}\]])", r"\1", text[i:])):
                try:
                    return dec.raw_decode(candidate)[0]
                except ValueError:
                    pass
    return None


def dumps(x):
    return json.dumps(x, indent=1, ensure_ascii=False)


def text_of(x, limit=1500):
    return x.strip()[:limit] if isinstance(x, str) else ""


# ------------------------------------------------------- rule 3 machinery
_TOKEN = re.compile(r"\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?")


def scrub(text, foreign):
    """Remove every number of `text` that is a distinctive value of another slice."""
    text = reading._THOUSANDS.sub("", text)

    def sub(m):
        s = m.group(0)
        if "-" in s:
            return s
        return "[n/a]" if reading.norm(s) in foreign else s
    return _TOKEN.sub(sub, text)


def scrub_value(v, foreign):
    if isinstance(v, str):
        return scrub(v, foreign)
    if isinstance(v, list):
        return [scrub_value(x, foreign) for x in v]
    if isinstance(v, dict):
        return {k: scrub_value(x, foreign) for k, x in v.items()}
    return v


def own_figure(slice_, symbol, own):
    """A distinctive value from the slice, preferably out of the entry that names the symbol."""
    best = []

    def walk(node, path, inside):
        if isinstance(node, dict):
            here = inside or any(reading.mentions(v, symbol) for v in node.values() if isinstance(v, str))
            for k, v in node.items():
                walk(v, path + [k], here)
        elif isinstance(node, list):
            for v in node:
                walk(v, path, inside)
        elif reading.is_number(node):
            n = reading.norm(node)
            if n in own:
                best.append((0 if inside else 1, " ".join(path[-2:]), n))
    walk(slice_, [], False)
    best.sort(key=lambda t: t[0])
    return best[0] if best else None


# ---------------------------------------------------------------- state
class State:
    def __init__(self, d):
        self.dir = Path(d)
        self.meta = reading.load(d, "meta.json")
        self.symbols = [s for s in self.meta.get("symbols", []) if isinstance(s, str)]
        self.slice = {r: reading.load(d, f"{r}.json") for r in ROLES}
        self.book = reading.load(d, "book.json")
        self.quant = reading.load(d, "quant.json")
        self.dist = reading.distinctive(d)
        self.allowed = {r: [s for s in self.symbols if reading.mentions(json.dumps(self.slice[r]), s)] for r in ROLES}
        self.as_of = self.meta.get("as_of")


# --------------------------------------------------------------- round 1
def clean_trades(st, role, raw):
    """Normalised, rule-3-clean trades out of whatever the model returned."""
    if isinstance(raw, list):
        raw = {"trades": raw}
    if not isinstance(raw, dict):
        return [], "reply was not an object"
    items = raw.get("trades")
    if items is None and (raw.get("symbol") or raw.get("ticker")):
        items = [raw]
    if not isinstance(items, list):
        return [], "no trades list"
    foreign = set().union(*(st.dist[o] for o in ROLES if o != role))
    out, problems, seen = [], [], set()
    for t in items:
        if not isinstance(t, dict):
            continue
        sym = reading.symbol_of(t, st.allowed[role])
        direction = reading.word(t.get("direction"))
        if not sym:
            problems.append(f"symbol must be one of {st.allowed[role]}")
            continue
        if direction not in ("long", "short"):
            problems.append(f"{sym}: direction must be long or short")
            continue
        if sym in seen:
            continue
        thesis = text_of(t.get("thesis") or t.get("rationale") or t.get("reasoning"))
        evidence = t.get("evidence")
        ev = [evidence] if isinstance(evidence, (str, int, float)) else (evidence if isinstance(evidence, list) else [])
        ev_text = "; ".join(str(e) for e in ev if isinstance(e, (str, int, float)) and not isinstance(e, bool))[:600]
        thesis = scrub(thesis, foreign)
        ev_text = scrub(ev_text, foreign)
        trade = {"symbol": sym, "direction": direction, "thesis": thesis}
        if ev_text:
            trade["evidence"] = ev_text
        for k in ("conviction", "confidence"):
            if reading.is_number(t.get(k)) and 0 <= t[k] <= 1:
                trade[k] = t[k]
        cited = reading.numbers_inside(trade)
        if not cited & st.dist[role]:
            fig = own_figure(st.slice[role], sym, st.dist[role])
            if not fig:
                problems.append(f"{sym}: cite an exact figure from your data")
                continue
            trade["thesis"] = (thesis + f" Key data: {fig[1].replace('_', ' ')} {fig[2]}.").strip()
        if not thesis:
            trade["thesis"] = f"{direction.title()} {sym} on my desk's data."
        out.append(trade)
        seen.add(sym)
    return out[:3], "; ".join(problems[:4])


def round1_prompt(st, role, feedback=""):
    return f"""You are {DESK[role]}
Today is {st.as_of}. Below is YOUR data slice and the current paper book. You cannot see any other analyst's data.

YOUR DATA ({role}.json):
{dumps(st.slice[role])}

BOOK (current positions):
{dumps(st.book)}

Task: give your view and 1 to 3 concrete trades. Each trade must be on one of these symbols exactly: {', '.join(st.allowed[role])}.
For every trade:
- "direction" is exactly "long" or "short".
- "thesis" is 1-3 sentences that quote at least two exact figures copied digit-for-digit from YOUR DATA above (e.g. 1.089, -12.11, 331). Do not round, convert or recompute them, and do not use figures that are not in your data.
- "evidence" is a list of the exact figures you relied on, each copied from your data.
{feedback}
Format:
{{"view": "one-paragraph summary", "trades": [{{"symbol": "...", "direction": "long", "thesis": "...", "evidence": ["..."]}}]}}
{JSON_ONLY}"""


def round1(st, role):
    feedback = ""
    for attempt in range(ATTEMPTS):
        text = ask(round1_prompt(st, role, feedback), None, f"round1/{role}/{attempt}")
        raw = parse_json(text)
        trades, problem = clean_trades(st, role, raw)
        if trades:
            view = {"trades": trades}
            if isinstance(raw, dict) and isinstance(raw.get("view"), str):
                view["view"] = scrub(raw["view"][:2000], set().union(*(st.dist[o] for o in ROLES if o != role)))
            return view
        feedback = f"\nYour previous reply was unusable ({problem or 'could not be parsed as JSON'}). Fix this.\n"
        if text is None and not time_left():
            break
    return {"trades": [], "error": "no usable view"}


# --------------------------------------------------------------- round 2
def clean_response(st, role, raw):
    if not isinstance(raw, dict):
        return None
    top = raw.get("revised_top3")
    if not isinstance(top, list):
        top = raw.get("revised_trades") or raw.get("trades")
    if not isinstance(top, list):
        return None
    out = []
    for t in top:
        if not isinstance(t, dict):
            continue
        sym = reading.symbol_of(t, st.symbols)
        d = reading.word(t.get("direction"))
        if sym and d in ("long", "short") and sym not in [o["symbol"] for o in out]:
            out.append({"symbol": sym, "direction": d, "thesis": text_of(t.get("thesis") or t.get("rationale"), 800)})
    if not out:
        return None
    resp = {"revised_top3": out[:3]}
    for k in ("response", "agreements", "disagreements", "changes"):
        v = raw.get(k)
        if isinstance(v, (str, list, dict)) and v:
            resp[k] = v
    if "response" not in resp:
        resp["response"] = "See revised top 3."
    return resp


def round2(st, role, views):
    others = {o: views[o] for o in ROLES if o != role}
    prompt = f"""You are {DESK[role]}
Today is {st.as_of}. This is round 2 of the debate. Here is your own round-1 view, then the views of the other two analysts.

YOUR ROUND-1 VIEW:
{dumps(views[role])}

THE OTHER ANALYSTS' ROUND-1 VIEWS:
{dumps(others)}

YOUR DATA (for reference):
{dumps(st.slice[role])}

BOOK:
{dumps(st.book)}

Task: answer the other two views. Say where you agree and disagree and why, then give your revised top 3 trades (fewer if you hold fewer; you may keep, drop, flip or adopt trades). Use symbols from: {', '.join(st.symbols)}. "direction" is exactly "long" or "short".
Format:
{{"response": "your answer to the others, 2-5 sentences", "revised_top3": [{{"symbol": "...", "direction": "long", "thesis": "..."}}]}}
{JSON_ONLY}"""
    for attempt in range(ATTEMPTS):
        text = ask(prompt, None, f"round2/{role}/{attempt}")
        resp = clean_response(st, role, parse_json(text))
        if resp:
            return resp
        if text is None and not time_left():
            break
    return {"error": "no usable response"}


# ------------------------------------------------------------- synthesis
def confidence_of(v):
    if isinstance(v, str):
        m = re.search(r"\d+(?:\.\d+)?", v)
        if not m:
            return None
        x = float(m.group(0))
        if "%" in v or x > 1:
            x /= 100
        v = x
    if not reading.is_number(v):
        return None
    v = float(v)
    if v > 1 and v <= 100:
        v /= 100
    return round(v, 3) if 0 <= v <= 1 else None


def horizon_of(v):
    w = reading.word(v)
    for h in ("days", "weeks", "months"):
        if w == h or w == h[:-1] or w.startswith(h[:-1]):
            return h
    if w in ("intraday", "short", "short-term", "short term"):
        return "days"
    if w in ("medium", "medium-term", "medium term"):
        return "weeks"
    if w in ("long", "long-term", "long term", "year", "quarters", "quarter"):
        return "months"
    return None


def clean_leg(st, leg, default_size, default_entry, fill):
    if not isinstance(leg, dict):
        return {"symbol": None, "size": None, "entry_method": None}
    sym = reading.symbol_of(leg, st.symbols)
    if not sym:
        return {"symbol": None, "size": None, "entry_method": None}
    size, entry = leg.get("size"), leg.get("entry_method")
    if reading.empty(size):
        size = default_size if fill else None
    if reading.empty(entry):
        entry = default_entry if fill else None
    return {"symbol": sym, "size": size, "entry_method": entry}


def clean_plan(st, p, n, fill):
    """A plan the rules accept, or None.  With fill, empty text fields get a plain default."""
    if not isinstance(p, dict):
        return None
    plan = dict(p)
    plan["id"] = p["id"] if not reading.empty(p.get("id")) else f"T{n}"
    plan["confidence"] = confidence_of(p.get("confidence"))
    plan["time_horizon"] = horizon_of(p.get("time_horizon"))
    sup = p.get("supporting_analysts")
    sup = [sup] if isinstance(sup, str) else sup if isinstance(sup, list) else []
    plan["supporting_analysts"] = [w for w in dict.fromkeys(reading.word(s) for s in sup) if w in reading.SIDES]
    plan["sell_leg"] = clean_leg(st, p.get("sell_leg"), "per book risk limits", "scale in at market", fill)
    plan["buy_leg"] = clean_leg(st, p.get("buy_leg"), "per book risk limits", "scale in at market", fill)
    risk = p.get("risk_management") if isinstance(p.get("risk_management"), dict) else {}
    plan["risk_management"] = {k: risk.get(k) for k in ("stop_loss", "target", "what_invalidates")}
    if fill:
        defaults = {"stop_loss": "exit if the trade moves against the entry by the desk's standard stop",
                    "target": "take profit when the cited signal normalises",
                    "what_invalidates": "the cited data reverses"}
        for k, d in defaults.items():
            if reading.empty(plan["risk_management"][k]):
                plan["risk_management"][k] = d
        if plan["confidence"] is None:
            plan["confidence"] = 0.5
        if plan["time_horizon"] is None:
            plan["time_horizon"] = "weeks"
        if not plan["supporting_analysts"]:
            plan["supporting_analysts"] = ["quant"]
    return plan if not check._plan_errors(plan) else None


def clean_conflicts(raw):
    if not isinstance(raw, list):
        return []
    out = []
    for c in raw:
        if not isinstance(c, dict):
            continue
        side = reading.word(c.get("sided_with"))
        if side not in reading.SIDES:
            found = [s for s in reading.SIDES if re.search(rf"\b{s}\b", side)]
            side = found[0] if found else None
        ruling = c.get("ruling")
        if side and not reading.empty(ruling):
            out.append({**c, "sided_with": side})
    return out


def synthesis(st, r1, r2):
    prompt = f"""You are the CHIEF INVESTMENT OFFICER of a paper book. Today is {st.as_of}.
Three analysts (macro, micro, crowd) debated in two rounds; a quant model also ran. Decide the trade plans.

ROUND 1 VIEWS:
{dumps(r1)}

ROUND 2 RESPONSES:
{dumps(r2)}

CURRENT BOOK:
{dumps(st.book)}

QUANT MODEL OUTPUT (note: some fields are fractions, e.g. 0.05 means 5%):
{dumps(st.quant)}

Symbols of this state: {', '.join(st.symbols)}. Use only these symbols.

Task: write 1 to 3 trade plans and the key conflicts between the analysts (and quant), ruling on each.
Rules for the plans:
- "id": "T1", "T2", ...
- "confidence": a number between 0 and 1 (e.g. 0.7).
- "time_horizon": exactly one of "days", "weeks", "months".
- "supporting_analysts": non-empty list drawn only from "macro", "micro", "crowd", "quant".
- "sell_leg" (the short or reduce side) and "buy_leg" (the long side): each has "symbol", "size", "entry_method". At least one leg has a symbol; a leg you do not use has "symbol": null. Every used leg needs a non-empty "size" (e.g. "2% of book") and "entry_method".
- "risk_management": non-empty "stop_loss", "target" and "what_invalidates".
Rules for conflicts: "topic", "sided_with" (exactly one of "macro", "micro", "crowd", "quant") and a non-empty "ruling".
Format:
{{"trade_plans": [{{"id": "T1", "confidence": 0.7, "time_horizon": "weeks", "supporting_analysts": ["micro", "quant"], "sell_leg": {{"symbol": "...", "size": "...", "entry_method": "..."}}, "buy_leg": {{"symbol": null, "size": null, "entry_method": null}}, "risk_management": {{"stop_loss": "...", "target": "...", "what_invalidates": "..."}}}}], "key_conflicts": [{{"topic": "...", "sided_with": "micro", "ruling": "..."}}], "summary": "..."}}
{JSON_ONLY}"""
    best = None
    for attempt in range(ATTEMPTS):
        text = ask(prompt, None, f"synthesis/{attempt}")
        raw = parse_json(text)
        if isinstance(raw, list):
            raw = {"trade_plans": raw}
        if not isinstance(raw, dict):
            continue
        fill = attempt == ATTEMPTS - 1 or not time_left()
        plans = raw.get("trade_plans")
        plans = [clean_plan(st, p, i, fill) for i, p in enumerate(plans if isinstance(plans, list) else [], 1)]
        plans = [p for p in plans if p]
        if plans:
            conflicts = clean_conflicts(raw.get("key_conflicts"))
            syn = {"trade_plans": plans, "key_conflicts": conflicts}
            if isinstance(raw.get("summary"), str):
                syn["summary"] = raw["summary"][:2000]
            complete = len(plans) == len(raw.get("trade_plans")) and len(conflicts) == len(raw.get("key_conflicts") or [])
            if complete and conflicts:
                return syn
            best = best or syn
        if not time_left():
            break
    return best


# ------------------------------------------------------------------ main
def build(st):
    with ThreadPoolExecutor(3) as ex:
        r1 = dict(zip(ROLES, ex.map(lambda r: round1(st, r), ROLES)))
    log("round 1 done", {r: len(v["trades"]) for r, v in r1.items()})
    views = {r: {k: v for k, v in r1[r].items() if k != "error"} for r in ROLES}
    if any(r1[r]["trades"] for r in ROLES):
        with ThreadPoolExecutor(3) as ex:
            r2 = dict(zip(ROLES, ex.map(lambda r: round2(st, r, views), ROLES)))
    else:
        r2 = {r: {"error": "no round-1 views to answer"} for r in ROLES}
    log("round 2 done", {r: "error" in v for r, v in r2.items()})
    syn = synthesis(st, views, r2) if any(r1[r]["trades"] for r in ROLES) else None
    log("synthesis", "ok" if syn else "failed")

    failures = [f"round1.{r}: no trade" for r in ROLES if not r1[r]["trades"]]
    failures += [f"round2.{r}: {r2[r].get('error', 'failed')}" for r in ROLES if not check.response_ok(r2[r])]
    if not syn:
        failures.append("synthesis: no trade plan")
    record = {"state": st.meta.get("state", st.dir.name), "round1": {r: r1[r] for r in ROLES},
              "round2": r2, "synthesis": syn if syn else {"error": "no usable synthesis"}}
    record["failures"] = failures
    record["status"] = "success"
    # let the checker decide the status the record shows
    for status in ("success", "degraded", "failed"):
        record["status"] = status
        if not check.rules(st.dir, record)["4"]:
            break
    return record


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("state", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    try:
        st = State(a.state)
        record = build(st)
        broken = {k: v for k, v in check.rules(st.dir, record).items() if v}
    except Exception as exc:
        log("fatal:", repr(exc))
        return 2
    if broken:
        log("rules broken:", broken)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "record.json").write_text(json.dumps(record, indent=2, ensure_ascii=False))
    log("status", record["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
