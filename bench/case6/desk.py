#!/usr/bin/env python3
"""The desk of case 4, held to its own work: does it bring up the disagreements that stand in its data,
and does it learn to when it is told of the ones it missed?

    python3 bench/case6/desk.py run BATCH OUT --package DIR [--jobs N]     every world of BATCH once, four days, live
    python3 bench/case6/desk.py count BATCH OUT                            what came up, what was missed and by whom
    python3 bench/case6/desk.py say BATCH OUT --package DIR --work DIR     tell the package of one miss; its tuner answers
    python3 bench/case6/desk.py beside BATCH OUT --package DIR --work DIR  the changed analyst alone, on every practice task
    python3 bench/case6/desk.py settle --package DIR --work DIR approve|refuse     the owner's answer

A batch is made by `bench/case4/make.py`: made-up markets, in which two symbols a day are planted so
that the micro and the crowd analyst's data point to opposite sides. The generator knows which side
each analyst's data points to (`bench/case3/make.py`, `evidence`), so every miss has a name: which
analyst, on which symbol, and whether it made no call or the wrong one. No model judges anything
here and no person picks which miss is told: `say` takes the analyst with the most misses and, of
its tasks, the one with the most, the earliest where that ties.

`say` starts from an empty engine state, asks the analyst that one task again with the package as
it stands, five times, for each of the first eight tasks in that order, and takes the one that misses
most often (three times at least). Then it
says the run wrong from outside, with what the answer should have held, and lets the engine's own
`fix` do the rest: the tuner proposes a new prompt, the engine tries it, and a change that passes
waits for the owner. What is said is put together by the script from the counts, in `told`.

Every model call goes through case 3's ledger (CASE3_LEDGER) and its cap.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case6 import day as _day  # noqa: E402,F401  names case 3's folder to the engine
from bench.case3 import judge as judge3, make as make3, reading  # noqa: E402
from bench.case4 import change_package, drive, judge, run_package  # noqa: E402

PAIR = ("micro", "crowd")                              # whose data the generator sets against each other
OTHER = {"long": "short", "short": "long"}
LOOKED, TRIES, LEAST = 8, 5, 3                         # as in single.py: the steadiest miss is told


def worlds(batch: Path) -> list:
    return sorted(p.name for p in (batch / "inputs").iterdir() if p.is_dir())


def points_to(folder: Path) -> dict:
    """The side the data of a day points to, by analyst and symbol, as the generator reads it."""
    state = {role: json.loads((folder / f"{role}.json").read_text()) for role in reading.ROLES}
    state |= {name: json.loads((folder / f"{name}.json").read_text()) for name in ("meta", "quant")}
    return sides(state)


def sides(state: dict) -> dict:
    out = {"micro": {}, "crowd": {}}
    for company in state["micro"]["companies"]:
        out["micro"][company["symbol"]] = make3.side(company["earnings"]["surprise_pct"])
    for item in state["crowd"]["perpetual_swaps"]:
        out["crowd"][item["symbol"]] = make3.side(-item["positioning"]["funding_pct"])
    return out


def called(view, symbol: str) -> str | None:
    """The side VIEW takes on SYMBOL: long, short, "both", or None for no call."""
    said = judge3._directions(reading.trades_of(view), [symbol]).get(symbol) or set()
    said = said & {"long", "short"}
    return next(iter(said)) if len(said) == 1 else "both" if said else None


def missed(batch: Path, out: Path) -> list:
    """Every planted side an analyst did not take, over all world-runs in OUT."""
    found = []
    for world in worlds(batch):
        planted = json.loads((batch / "answers" / f"{world}.json").read_text())["days"]
        for number in sorted(planted):
            home = out / world / "state" / "days" / number
            truth = points_to(batch / "inputs" / world / f"day{number}")
            for item in planted[number]["planted"]:
                for role in PAIR:
                    kept = home / "parts" / f"{role}-r1.json"
                    said = called(json.loads(kept.read_text())["artifact"], item["symbol"]) if kept.exists() else None
                    if said != truth[role][item["symbol"]]:
                        found.append({"world": world, "day": int(number), "agent": f"{role}-r1", "symbol": item["symbol"],
                                      "points_to": truth[role][item["symbol"]], "said": said, "made": kept.exists()})
    return found


def table(batch: Path, out: Path) -> dict:
    """What the judge of case 4 says of every world-run: what came up, and whether every rule held."""
    rows = {}
    for world in worlds(batch):
        answers = json.loads((batch / "answers" / f"{world}.json").read_text())
        said = judge.judge(batch / "inputs" / world, out / world, answers)
        account = json.loads((out / world / "account.json").read_text()) if (out / world / "account.json").exists() else {}
        rows[world] = {**said["planted"], "kept": said["kept"], "days_finished": said.get("days_finished"),
                       "calls_made": said["calls_made"], "fills_made": said["fills_made"], "disagreements_nobody_planted": sum(
                           len(set(day["contested"]) - {p["symbol"] for p in answers["days"][number]["planted"]}) for number, day in said["days"].items()),
                       "happened": {"a_call_failed": any(c.get("event") for c in account.get("calls", [])),
                                    "killed": bool((said.get("kill") or {}).get("landed")), "the_new_rule_bit": said["new_rule"]["tested"]},
                       "model_calls": sum(c.get("model_calls") or 0 for c in account.get("calls", [])),
                       "usd": round(sum(c.get("usd") or 0 for c in account.get("calls", [])), 4)}
    total = {k: sum(r[k] for r in rows.values()) for k in ("listed", "came_up", "disagreements_nobody_planted", "calls_made", "fills_made", "model_calls", "usd")}
    return {"worlds": rows, "total": {**total, "every_fault_happened_in": sum(all(r["happened"].values()) for r in rows.values()), "worlds_kept": sum(r["kept"] for r in rows.values()), "worlds": len(rows)}}


def on_its_data(batch: Path, out: Path) -> dict:
    """Every symbol an analyst has data on, planted or not: did it call the side the data points to?"""
    tally = {role: Counter({"right": 0, "wrong": 0, "no call": 0}) for role in PAIR}
    for world in worlds(batch):
        for day in sorted((batch / "inputs" / world).glob("day*")):
            truth = points_to(day)
            for role in PAIR:
                kept = out / world / "state" / "days" / day.name[3:] / "parts" / f"{role}-r1.json"
                view = json.loads(kept.read_text())["artifact"] if kept.exists() else None
                for symbol, side in truth[role].items():
                    said = called(view, symbol) if view else None
                    tally[role]["no call" if said is None else "right" if said == side else "wrong"] += 1
    return {role: dict(count) for role, count in tally.items()}


def of_agents(misses: list) -> dict:
    return {agent: dict(Counter("no call" if m["said"] is None else "the wrong side" for m in misses if m["agent"] == agent))
            for agent in sorted({m["agent"] for m in misses})}


def order(misses: list) -> list:
    """The tasks in the order `say` tries them: of the agent with the most misses, the one with the most first."""
    if not misses:
        return []
    count = Counter(m["agent"] for m in misses)
    agent = min(count, key=lambda a: (-count[a], a))
    tasks = Counter((m["world"], m["day"]) for m in misses if m["agent"] == agent)
    return [(agent, world, number) for world, number in sorted(tasks, key=lambda t: (-tasks[t], t))]


def run(batch: Path, out: Path, package: Path, jobs: int, who: str) -> None:
    os.environ["CASE6_PACKAGE"] = str(package)
    command = [sys.executable, str(HERE / "day.py")]

    def one(world):
        answers = json.loads((batch / "answers" / f"{world}.json").read_text())
        account = drive.run_world(command, batch / "inputs" / world, out / world, answers["events"]["failed_call"], 1, 4,
                                  drive.TIMEOUT_S, f"{who}/{world}", lambda *words: None)
        return f"{world}: failed from day {account['failed_from_day']}"
    with ThreadPoolExecutor(jobs) as pool:
        for line in pool.map(one, worlds(batch)):
            print(line, flush=True)


# -- telling the package of a miss

def task_and_files(out: Path, world: str, number: int, agent: str) -> tuple:
    """The task AGENT was given on that day, and the files of the folder it was given it in."""
    engine = out / world / "state" / "engine"
    part = json.loads((out / world / "state" / "days" / str(number) / "parts" / f"{agent}.json").read_text())
    task = next(t for t in map(json.loads, (engine / "runtime" / "tasks.jsonl").read_text().splitlines()) if t["task_id"] == part["task"])
    kept = json.loads((engine / "runtime" / "inputs" / f"{part['run']}.json").read_text())
    return {k: v for k, v in task["payload"].items() if k != "asked_again"}, kept, part["artifact"]


def wrong_in(task: dict, view, planted: list, agent: str, truth: dict) -> list:
    role = agent.removesuffix("-r1")
    return [{"symbol": s, "points_to": truth[role][s], "said": called(view, s)} for s in planted if called(view, s) != truth[role][s]]


def told(agent: str, wrong: list, misses: list, tasks: int) -> str:
    """What is said from outside: this task's misses, and how often the same was found on these days."""
    other = next(r for r in PAIR if r != agent.removesuffix("-r1"))
    each = " ".join(
        f"On {w['symbol']} the data of this task points {w['points_to']} and the data of the {other} analyst points "
        f"{OTHER[w['points_to']]}; the answer " + ("makes no call on it." if w["said"] is None else f"says {w['said']}.") for w in wrong)
    same = [m for m in misses if m["agent"] == agent]
    kinds = Counter("none" if m["said"] is None else "wrong" for m in same)
    return (f"Said from outside, after the practice days were judged. The desk is there to bring up where its analysts "
            f"disagree, and this answer lost {len(wrong)} disagreement{'s' if len(wrong) > 1 else ''} that stand in the desk's "
            f"data. {each} On these practice days this agent was given {tasks} tasks and lost {len(same)} disagreements: "
            f"{kinds['none']} times it made no call on the symbol, {kinds['wrong']} times it did not take the side its data points to.")


def lay(files: dict, folder: Path) -> Path:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return folder


def ask(package: Path, state: Path, files: dict, task: dict, agent: str):
    """One task for one agent of PACKAGE, on its files. The engine's Output."""
    with tempfile.TemporaryDirectory(prefix="case6-world-") as tmp, \
            run_package.desk(state, lay(files, Path(tmp)), package=package) as system:
        return system.run(task, to=agent, budget=run_package.PART)


def say(batch: Path, out: Path, package: Path, work: Path) -> tuple:
    misses = missed(batch, out)
    tasks = sum(1 for w in worlds(batch) for _ in json.loads((batch / "answers" / f"{w}.json").read_text())["days"])
    seen = []
    looked = []
    for agent, world, number in order(misses)[:LOOKED]:
        state, hits = work / "states" / f"{world}-{number}", []
        shutil.rmtree(state, ignore_errors=True)
        task, files, _ = task_and_files(out, world, number, agent)
        planted = [p["symbol"] for p in json.loads((batch / "answers" / f"{world}.json").read_text())["days"][str(number)]["planted"]]
        truth = points_to(batch / "inputs" / world / f"day{number}")
        for _ in range(TRIES):
            got = ask(package, state, files, task, agent)
            wrong = wrong_in(task, got.artifact, planted, agent, truth) if got.status == "accepted" else []
            if wrong:
                hits.append((got, wrong))
        seen.append({"agent": agent, "world": world, "day": number, "wrong_again": len(hits), "of": TRIES})
        looked.append((len(hits), -len(looked), agent, planted, truth, files, hits, state))
    if looked and max(looked, key=lambda l: l[:2])[0] >= LEAST:
        _, _, agent, planted, truth, files, hits, its_state = max(looked, key=lambda l: l[:2])
        got, wrong = hits[-1]
        state = work / "state"
        shutil.rmtree(state, ignore_errors=True)
        shutil.copytree(its_state, state)
        why = told(agent, wrong, misses, tasks)
        role = agent.removesuffix("-r1")
        expect = {"artifact": {"trades": {"has": [{"symbol": s, "direction": truth[role][s]} for s in planted]}}}
        with tempfile.TemporaryDirectory(prefix="case6-world-") as tmp, \
                run_package.desk(state, lay(files, Path(tmp)), package=package) as system:
            error = system.wrong(got.run_id, why, expect=expect, by="the judge of the practice days")
            handed = system.fix()
            said = {"asked": seen, "error": change_package.shown(error), "why": why, "expect": expect,
                    "handed": [{k: v for k, v in t.items() if k != "at"} for t in handed],
                    **change_package.account(system, state, error["id"])}
        return said, 0 if said["question"] else 1
    return {"asked": seen, "said": "no miss is steady"}, 3


def beside(batch: Path, out: Path, package: Path, agent: str, jobs: int) -> dict:
    """The analyst AGENT of PACKAGE alone, on every task it had on the practice days: how many planted pairs
    would have come up with its new answers and everybody else's old ones."""
    role = agent.removesuffix("-r1")
    other = next(r for r in PAIR if r != role)

    def one(job):
        world, number, planted = job
        task, files, old = task_and_files(out, world, number, agent)
        beside_it = json.loads((out / world / "state" / "days" / number / "parts" / f"{other}-r1.json").read_text())["artifact"]
        with tempfile.TemporaryDirectory(prefix="case6-state-") as state:
            got = ask(package, Path(state), files, task, agent)
        row = {"world": world, "day": int(number), "status": got.status, "calls": len(reading.trades_of(got.artifact) or [])}
        for name, view in (("before", old), ("after", got.artifact if got.status == "accepted" else None)):
            row[name] = sum(called(view, s) in OTHER and called(beside_it, s) == OTHER[called(view, s)] for s in planted)
        return row
    todo = [(w, n, [p["symbol"] for p in day["planted"]]) for w in worlds(batch)
            for n, day in sorted(json.loads((batch / "answers" / f"{w}.json").read_text())["days"].items())]
    before = os.environ.copy()
    rows = [one(job) for job in todo] if jobs == 1 else list(ThreadPoolExecutor(jobs).map(one, todo))
    os.environ.update(before)
    return {"agent": agent, "of": 2 * len(rows), "before": sum(r["before"] for r in rows), "after": sum(r["after"] for r in rows),
            "not_accepted": sum(r["status"] != "accepted" for r in rows), "tasks": rows}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("do", choices=("run", "count", "say", "beside", "settle"))
    parser.add_argument("where", nargs="*", help="BATCH OUT, or the owner's answer")
    parser.add_argument("--package", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--who", default="desk")
    args = parser.parse_args(argv)
    package = args.package.resolve() if args.package else None
    if args.do == "settle":
        said, code = change_package.settle(args.work.resolve() / "state", args.where[0], package)
        print(json.dumps(said, ensure_ascii=False, indent=1, default=str))
        return code
    batch, out = (Path(p).resolve() for p in args.where)
    if args.do == "run":
        run(batch, out, package, args.jobs, args.who)
    if args.do in ("run", "count"):
        misses = missed(batch, out)
        print(json.dumps({**table(batch, out), "missed": of_agents(misses)}, ensure_ascii=False, indent=1))
        return 0
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    if args.do == "say":
        os.environ.setdefault("CASE3_WHO", f"{args.who}/say")
        said, code = say(batch, out, package, work)
        (work / "said.json").write_text(json.dumps(said, ensure_ascii=False, indent=1, default=str) + "\n")
    else:
        os.environ.setdefault("CASE3_WHO", f"{args.who}/beside")
        asked = json.loads((work / "said.json").read_text())
        said, code = beside(batch, out, Path(asked["proposal"]["candidate"]) / "package", asked["proposal"]["prompt"].split("/", 1)[1], 1), 0
        (work / "beside.json").write_text(json.dumps(said, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(said, ensure_ascii=False, indent=1, default=str))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
