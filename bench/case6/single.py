#!/usr/bin/env python3
"""One agent, many separate items: run them, tell the package of one wrong answer, put its owner's
answer through. What is right is said by a judge the caller brings; nothing here knows the work.

A judge is a function `(item, artifact or None) -> None | {"group", "said", "expect"}`: None when the
answer is right, otherwise the kind of mistake, one sentence on this item, and what a right answer
would have held (read as a case's `expect`). An item is {"id", "input", ...}; "input" is the task,
and "files", if there, the folder it is worked in.

Which mistake is told is not picked by hand: the largest group (the first by name where two are as large) of
those a right answer can be named for ("expect"), and in it the steadiest item. An item without any answer is
counted and never told: the engine takes a word from outside only on an accepted answer. The first
LOOKED items of the group, by id, are each asked TRIES more times from an empty state, and the one that
goes wrong most often is told (the earliest where that ties; none, when no item goes wrong in LEAST).
The engine tries a change once with it and once without, so an item that goes wrong only now and then
cannot show it a change that helps.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for place in (str(ROOT), str(ROOT / "src")):
    if place not in sys.path:
        sys.path.insert(0, place)

import build_multi_agents  # noqa: E402
from records import PackageError, Stop  # noqa: E402

from bench.case4 import change_package  # noqa: E402  how a change is read back and settled
from bench.case3.call_model import CAP_USD, note, spent  # noqa: E402

LOOKED, TRIES, LEAST = 8, 5, 3
LAST_CALL = 0.05                    # USD: the engine lets the call that crosses a run's own cap end, so a run may cost this much more
COUNTING, ON_THEIR_WAY = threading.Lock(), []          # what the runs that are under way may still spend, USD each


def charge(who: str, usd: float) -> None:
    with COUNTING:                                                              # nobody counts a line that is half written
        note(os.environ["CASE3_LEDGER"], {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "who": who, "usd": usd})


@contextlib.contextmanager
def room_for(most: float):
    """Room for a run that may spend MOST: taken before it starts, beside what the runs under way may still spend,
    so that several at once do not pass the cap together. Not there: nothing is started."""
    with COUNTING:
        if spent(os.environ["CASE3_LEDGER"]) + sum(ON_THEIR_WAY) + most > CAP_USD:
            raise SystemExit(f"a run that may spend {most:g} USD could pass the cap of the ledger, {CAP_USD:g}")
        ON_THEIR_WAY.append(most)
    try:
        yield
    finally:
        with COUNTING:
            ON_THEIR_WAY.remove(most)


def lay(item: dict, folder: Path) -> Path:
    for name, content in (item.get("files") or {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(content)
    return folder


def ask(package: Path, state: Path, item: dict, agent: str, budget: dict, who: str, world=None):
    """One item for AGENT. WORLD: a function that names the folder an item is worked in, for work whose files are large and only read."""
    with room_for(budget["money_usd"] + LAST_CALL), tempfile.TemporaryDirectory(prefix="case6-world-") as tmp:
        try:
            out = build_multi_agents.build(package, state, world=world(item) if world else lay(item, Path(tmp)), answers={}).run(
                item["input"], to=agent, budget=budget).as_dict()
        except (PackageError, Stop) as stopped:
            out = {"status": type(stopped).__name__, "detail": str(stopped)[:400], "probe": {}}
        cost = (out.get("probe") or {}).get("cost") or {}
        charge(who, float(cost.get("money_usd") or 0.0))                       # before its room is given back
    return {"id": item["id"], "status": out.get("status"), "run": out.get("run_id"), "detail": out.get("detail") or "",
            "failed": out.get("failed") or [], "artifact": out.get("artifact") if out.get("status") == "accepted" else None,
            "usd": float(cost.get("money_usd") or 0.0), "model_calls": int(cost.get("model_calls") or 0)}


def run(package: Path, items: list, out: Path, agent: str, budget: dict, jobs: int, who: str, world=None) -> None:
    """Every item once, each from an empty state. An item that has its file in OUT is not run again."""
    out.mkdir(parents=True, exist_ok=True)

    def one(item):
        path = out / f"{item['id']}.json"
        if not path.exists():
            with tempfile.TemporaryDirectory(prefix="case6-state-") as state:
                row = ask(package, Path(state), item, agent, budget, f"{who}/{item['id']}", world)
            path.write_text(json.dumps(row, ensure_ascii=False, indent=1) + "\n")
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(one, items))


def count(items: list, out: Path, judge) -> dict:
    rows = [(item, json.loads((out / f"{item['id']}.json").read_text())) for item in items]
    wrong = {item["id"]: said for item, row in rows if (said := judge(item, row["artifact"]))}
    return {"items": len(rows), "right": len(rows) - len(wrong), "groups": dict(Counter(w["group"] for w in wrong.values())),
            "cannot_be_told": sorted({w["group"] for w in wrong.values()} - {w["group"] for w in wrong.values() if w["expect"] is not None}),
            "no_answer": sum(row["artifact"] is None for _, row in rows), "usd": round(sum(row["usd"] for _, row in rows), 4),
            "model_calls": sum(row["model_calls"] for _, row in rows), "wrong": {k: w["group"] for k, w in wrong.items()}}


def say(package: Path, items: list, out: Path, work: Path, judge, agent: str, budget: dict, who: str, intro: str,
        world=None) -> tuple:
    seen, tally = [], count(items, out, judge)
    can = {g: n for g, n in tally["groups"].items() if g not in tally["cannot_be_told"]}
    if not can:
        return {"asked": [], "said": "nothing was wrong on these items that can be told"}, 3
    group = min(can, key=lambda g: (-can[g], g))
    of_group = [i for i in items if tally["wrong"].get(i["id"]) == group][:LOOKED]

    def steady(item):
        """How often ITEM goes wrong in this way, its own state, and the last run that did."""
        state, hits = work / "states" / item["id"], []
        shutil.rmtree(state, ignore_errors=True)
        for _ in range(TRIES):
            row = ask(package, state, item, agent, budget, f"{who}/again/{item['id']}", world)
            found = judge(item, row["artifact"]) if row["artifact"] is not None else None
            if found and found["group"] == group:
                hits.append((row, found))
        return item, hits, state
    with ThreadPoolExecutor(4) as pool:
        looked = list(pool.map(steady, of_group))
    seen = [{"id": item["id"], "wrong_again": len(hits), "of": TRIES} for item, hits, _ in looked]
    item, hits, its_state = max(looked, key=lambda l: len(l[1]))
    if len(hits) >= LEAST:
        row, found = hits[-1]
        state = work / "state"
        shutil.rmtree(state, ignore_errors=True)
        shutil.copytree(its_state, state)
        others = "; ".join(f"{g}: {n}" for g, n in sorted(tally["groups"].items(), key=lambda t: -t[1]))
        why = (f"{intro} {found['said']} On these practice items {tally['items'] - tally['right']} of {tally['items']} answers "
               f"were wrong, by kind: {others}.")
        with tempfile.TemporaryDirectory(prefix="case6-world-") as tmp:
            system = build_multi_agents.build(package, state, world=world(item) if world else lay(item, Path(tmp)), answers={})
            error = system.wrong(row["run"], why, expect=found["expect"], by="the judge of the practice items")
            handed = system.fix()
            said = {"asked": seen, "group": group, "error": change_package.shown(error), "why": why, "expect": found["expect"],
                    "handed": [{k: v for k, v in t.items() if k != "at"} for t in handed],
                    **change_package.account(system, _under(state), error["id"])}
            spent_on_it = sum(float(((r.get("probe") or {}).get("cost") or {}).get("money_usd") or 0.0)
                              for r in system.hurm.runtime.fleet() if str(r.get("run_id")).startswith("tuner-"))       # a refused change costs too
        charge(f"{who}/fix", spent_on_it)
        return said, 0 if said["question"] else 1
    return {"asked": seen, "group": group, "said": "no mistake of the largest group is steady"}, 3


class _under:
    """change_package reads the engine's folder as `<state>/engine`; here the state is that folder."""
    def __init__(self, state: Path):
        self.state = state

    def __truediv__(self, name):
        return self.state if name == "engine" else self.state / name


def settle(state: Path, choice: str, package: Path) -> dict:
    """The owner's answer, put through as the engine does it: `approve` writes the candidate into PACKAGE."""
    from sate import improve
    with tempfile.TemporaryDirectory() as world:
        system = build_multi_agents.build(package, state, world=Path(world), answers={"adopt_or_rollback": [
            {"choice": "approve" if choice == "approve" else "reject", "note": f"{choice}d by the owner"}]})
        runtime = system.hurm.runtime
        (error, url), = [(e, runtime.waiting(e["id"])) for e in runtime.open_errors() if runtime.waiting(e["id"])]
        decision = system.hurm.human.answered(url)
        asked = next(f for f in runtime.logged("fixes") if f["error"] == error["id"] and f.get("question") == url)
        record = {"settles": url, "adopted": decision.choice == "approve", "closed": False, "why": decision.note}
        if "original_input" in asked:
            record["original_input"] = asked["original_input"]
        if decision.choice == "approve":
            record.update(candidate=asked["candidate"], **improve.adopt_promoted(system.hurm, asked, decision.by))
        runtime.record_fix(error["id"], record)
        changed = []
        if record.get("adopted"):
            question = json.loads((state / "human" / f"{url}.question.json").read_text())["change"]
            case = json.loads((Path(asked["candidate"]) / "proposal.json").read_text()).get("case")
            changed = improve.write_into_package(package, system.hurm.memory.sources, question["source"], question["name"],
                                                 question["text"], case if isinstance(case, dict) else None)
    return {"question": url, "answer": decision.choice, "adopted": bool(record.get("adopted")), "package_changed": sorted(changed)}
