#!/usr/bin/env python3
"""Round two of the SQL agent: a change found from all wrong answers, and tried on many items, several times.

    python3 bench/case6/many.py world BIRD_DESCRIPTIONS DBS                    the owner's note on each column, laid beside each database
    python3 bench/case6/many.py pass ITEMS OUT --dbs DBS --package DIR [--times 2]
    python3 bench/case6/many.py round ITEMS --dbs DBS --package DIR --runs OUT --work DIR [--after DIR]
    python3 bench/case6/many.py write --package DIR --work DIR                 the owner said yes: the change goes into the package
    python3 bench/case6/many.py exam ITEMS WAS IS --dbs DBS                    two versions, each asked every item THREE times

`single.py` tells a package of one mistake, and the engine tries what comes back on that item once with it and
once without. That took a change which put one kind of answer right and spoilt another. Here the improver
(projects/package-improver, a package like any other) is given every practice item that was not right each
time, with the right answer, and may change the prompt and the tools. What it hands in goes through the
engine's own fence, binding and load (src/sate/tree.py). It is then asked every practice item TIMES times,
as the package before it was. It is taken when the lower end of the middle 95 in 100 of its gain, drawn over
questions, is above zero; after one pass that is not better than the package before, it is dropped. What it
won and lost is counted by the causes the improver itself named, and told to it in the next round.

No line of `src/` is changed: this is the trial of a change the engine does not have, tried here first.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import textwrap
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from bench.case6 import exam, single, sql  # noqa: E402
import build_multi_agents  # noqa: E402
from records import PackageError, Stop  # noqa: E402
from sate import tree  # noqa: E402

IMPROVER, AGENT = HERE.parents[1] / "projects/package-improver", "analyst"
TIMES, EXAM_TIMES, CAP, FOR_THE_EXAM, A_ROUND = 2, 3, 20.0, 7.0, 5.0          # USD: of this round, kept for its exam, asked for before a try
SHOWN, WIDE = 3, 160
COMMON = re.compile(r"[a-z]+|[A-Z][a-z]+|[A-Z]+")                              # one word as any text may hold it
LITERAL = re.compile(r"'((?:[^']|'')*)'")                                       # a value a query looks for
WORDS = Path("/usr/share/dict/words")


def held_to_the_cap(started: float) -> None:
    """No run of this round is started once it has spent CAP: `single.ask` looks before each."""
    single.CAP_USD = min(single.CAP_USD, started + CAP)


def started_at() -> float:
    """What the ledger held before this round: its first line carries it."""
    first = json.loads(Path(os.environ["CASE3_LEDGER"]).read_text().splitlines()[0])
    return float(first["usd"])


# -- asking many items, several times

def ask_all(package: Path, items: list, out: Path, times: int, dbs: Path, jobs: int, who: str) -> None:
    for n in range(1, times + 1):
        single.run(package, items, out / f"pass{n}", AGENT, sql.BUDGET, jobs, f"{who}/{n}", lambda item: dbs / item["input"]["db"])


def tally(items: list, out: Path, times: int, judge) -> dict:
    """{id: {"right": how often, "wrong": the last wrong answer with what was handed in}}."""
    said = {}
    for item in items:
        said[item["id"]] = row = {"right": 0, "wrong": None, "usd": 0.0}
        for n in range(1, times + 1):
            kept = json.loads((out / f"pass{n}" / f"{item['id']}.json").read_text())
            wrong = judge(item, kept["artifact"])
            row["right"], row["usd"] = row["right"] + (wrong is None), row["usd"] + kept["usd"]
            row["wrong"] = {**wrong, "sql": kept["artifact"] and kept["artifact"]["sql"]} if wrong else row["wrong"]
    return said


def beside(items: list, was: dict, now: dict, times: int, by: str = "id") -> dict:
    """The two side by side. BY: what an interval is drawn over, a question (`id`) or its database (`db`)."""
    rows = [{"in": i["id"] if by == "id" else i["input"]["db"], "of": times, "was": was[i["id"]]["right"], "is": now[i["id"]]["right"]} for i in items]
    return exam.pairs(rows)


def by_cause(causes: list, was: dict, now: dict, times: int) -> dict:
    """What became of each cause the improver named, in answers right; and the items no cause held, which can only be lost."""
    held = {c["name"]: c["items"] for c in causes}
    held["(right every time before)"] = [i for i in was if was[i]["right"] == times]
    return {name: {"answers": times * len(ids), "right_before": sum(was[i]["right"] for i in ids), "right_after": sum(now[i]["right"] for i in ids),
                   "spoilt": [i for i in ids if now[i]["right"] < was[i]["right"]]} for name, ids in held.items()}


# -- what the improver is shown

def describe(where: Path, dbs: Path) -> None:
    """BIRD gives a note on every column of every table with its databases. The owner lays them where the agent works."""
    for db in sorted(p.name for p in dbs.iterdir() if (p / f"{p.name}.sqlite").exists()):
        there = dbs / db / f"{db}_description"
        there.mkdir(exist_ok=True)
        for path in sorted((where / db / "database_description").glob("*.csv")):
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1252", "replace")
            (there / path.name).write_text(text)


def names_of(items: list, right: dict, dbs: Path, package_text: str) -> list:
    """Names and values that belong to the practice items: their databases, with every table and column, and the
    values the right queries look for. Not among them: a word of the language, and what the package says already."""
    found = {i["input"]["db"] for i in items}
    for db in sorted(found):
        for table, in sql.rows(dbs, db, "SELECT name FROM sqlite_master WHERE type = 'table'"):
            found |= {table} | {row[1] for row in _columns(dbs, db, table)}
    found |= {v for i in items for v in LITERAL.findall(right[i["id"]]) if "%" not in v}
    found = {n for n in found if not n.startswith("sqlite_")}
    words = {w.lower() for w in WORDS.read_text().split()} if WORDS.exists() else set()
    plain = lambda w: any(w.lower().removesuffix(end) + more in words for end in ("", "s", "es", "ed", "d", "ing") for more in ("", "e"))  # noqa: E731
    return sorted(n for n in found if len(n) > 3 and re.search(r"[A-Za-z]{3}", n) and not (COMMON.fullmatch(n) and plain(n))
                  and not re.search(rf"(?<!\w){re.escape(n)}(?!\w)", package_text))


def _columns(dbs, db, table):
    import sqlite3
    with sqlite3.connect(f"file:{dbs / db / db}.sqlite?mode=ro", uri=True) as base:
        return base.execute(f'PRAGMA table_info("{table}")').fetchall()


def _gives(dbs: Path, db: str, query: str | None) -> str:
    if not query:
        return "nothing was handed in"
    try:
        got = sql.rows(dbs, db, query)
    except Exception as bad:                                                     # what the judge met when it ran it
        return f"does not run: {bad}"
    return f"gives {len(got)} rows" + (": " + " ".join(str(row)[:WIDE] for row in got[:SHOWN]) if got else "") + (" ..." if len(got) > SHOWN else "")


def wrong_answers(items: list, runs: dict, right: dict, dbs: Path, times: int, history: str) -> str:
    wrap = lambda text: textwrap.indent(textwrap.fill(" ".join(str(text).split()), WIDE, break_long_words=False, break_on_hyphens=False), "    ")  # noqa: E731
    shown = sorted((i for i in items if runs[i["id"]]["right"] < times), key=lambda i: (runs[i["id"]]["right"], i["id"]))
    lines = [f"# The {len(shown)} of {len(items)} practice items that were not right each of {times} times", ""]
    lines += [history, ""] if history else []
    for i in shown:
        run, asked = runs[i["id"]], i["input"]
        lines += [f"## {i['id']}, right {run['right']} of {times} times", f"database: {asked['db']}", "question:", wrap(asked["question"]),
                  "evidence:", wrap(asked["evidence"] or "none"), "handed in:", wrap(run["wrong"]["sql"] or "no query"),
                  wrap(_gives(dbs, asked["db"], run["wrong"]["sql"])), "right:", wrap(right[i["id"]]), wrap(_gives(dbs, asked["db"], right[i["id"]])), ""]
    return "\n".join(lines) + "\n"


def lay_out(package: Path, items: list, runs: dict, right: dict, dbs: Path, times: int, at: Path, history: str = "") -> Path:
    """The folder the improver works in, made from the package as the engine makes it for a builder."""
    with tempfile.TemporaryDirectory() as state, tempfile.TemporaryDirectory() as empty:
        tree.materialize(build_multi_agents.build(package, Path(state), world=Path(empty), answers={}).hurm, at)
    world = tree.world(at)
    held = "\n".join(p.read_text() for p in sorted((at / "tree").rglob("*")) if p.is_file())
    agent = (at / "tree" / tree.TARGET / "agents" / f"{AGENT}.yaml").read_text()
    (world / "names.json").write_text(json.dumps({
        "agent": AGENT, "items": [i["id"] for i in items if runs[i["id"]]["right"] < times],
        "marks": {m: agent.count(m) for m in ("{payload}", "{tools}", "{feedback}", "{observations}")},
        "names": names_of(items, right, dbs, held)}, ensure_ascii=False, indent=1) + "\n")
    (world / "wrong.md").write_text(wrong_answers(items, runs, right, dbs, times, history))
    folders = ["Each question is worked in the folder of its own database. What lies there:"]
    for db in sorted({i["input"]["db"] for i in items}):
        for path in sorted(p for p in (dbs / db).rglob("*") if p.is_file()):
            rel = path.relative_to(dbs / db)
            folders.append(f"{db}: {rel} ({path.stat().st_size} bytes)")
            if path.suffix != ".sqlite":
                (world / "seen" / db / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, world / "seen" / db / rel)
    (world / "seen").mkdir(exist_ok=True)
    (world / "seen" / "FOLDERS.txt").write_text("\n".join(folders) + "\n")
    return world


# -- a change, asked for and tried

def propose(at: Path, how_it_does: str, who: str, replies=None) -> dict:
    """The improver's run on the folder at AT, and what it left taken through the engine's gate: {"candidate"} or {"refused"}."""
    try:
        out = build_multi_agents.build(IMPROVER, at / "state", world=at / "world", answers={}, **({"replies": replies} if replies else {})).run(
            {"package": f"tree/{tree.TARGET}", "agent": AGENT, "how it does now": how_it_does}, to="improver").as_dict()
    except (PackageError, Stop) as stopped:
        out = {"status": type(stopped).__name__, "detail": str(stopped)[:400], "failed": []}
    usd = float(((out.get("probe") or {}).get("cost") or {}).get("money_usd") or 0.0)
    single.charge(who, usd)
    said = {"usd": usd}
    if out["status"] != "accepted":
        return {**said, "refused": f"the improver's run ended {out['status']}: {out.get('detail')} {json.dumps(out.get('failed'), ensure_ascii=False, default=str)[:1500]}"}
    said["causes"] = json.loads((at / "world" / "causes.json").read_text())["causes"]
    try:
        changed = tree.changes(at)
        if fenced := tree.fence(at, changed, AGENT):
            return {**said, "refused": "the change holds what is the owner's to change: " + "; ".join(fenced)}
        made = tree.assemble(at, changed)
        import package as packages
        packages.load(made / "tree" / tree.TARGET)
    except tree.UNREAD as bad:
        return {**said, "refused": f"what was left is not a package: {type(bad).__name__}: {bad}"}
    return {**said, "candidate": str(made / "tree" / tree.TARGET), "files": sorted(changed), "tools_brought": tree.brought(at, made)}


def told_after(rounds: list) -> str:
    """What the rounds before did, for the improver of the next: its own causes, what each change won and lost, and the change itself if it was not taken."""
    lines = []
    for n, r in enumerate(rounds, 1):
        lines += [f"Round {n}: " + (r["refused"] if "refused" in r else f"the change was {'taken: the package you see holds it' if r['taken'] else 'not taken: the package you see does not hold it'}. "
                                    f"Right answers {r['trial']['was']} before and {r['trial']['is']} after, of {r['trial']['items']}.")]
        lines += [f"- {name}: {c['right_before']} right before, {c['right_after']} after, of {c['answers']}; worse on {', '.join(c['spoilt']) or 'none'}" for name, c in r.get("by_cause", {}).items()]
        lines += ["The change was:", textwrap.indent(r["diff"], "    ")] if r.get("diff") and not r["taken"] else []
    return "## What was tried before\n\n" + "\n".join(lines) if lines else ""


def one_round(package: Path, items: list, right: dict, dbs: Path, base: Path, work: Path, before: list, jobs: int = 6, times: int = TIMES, replies=None) -> dict:
    judge, name = sql.judge_on(dbs), work.name
    was = tally(items, base, times, judge)
    lay_out(package, items, was, right, dbs, times, work / "at", told_after(before))
    done = propose(work / "at", f"{sum(r['right'] for r in was.values())} answers right of {times * len(items)}", f"sql2/{name}/improver", replies)
    if "candidate" not in done:
        return {**done, "taken": False}
    candidate = Path(done["candidate"])
    done |= {"digest": exam.digest(candidate), "diff": tree.diff(package, work / "at" / "sealed")}
    ask_all(candidate, items, work / "runs", 1, dbs, jobs, f"sql2/{name}/try")
    first = tally(items, work / "runs", 1, judge)
    passes = 1 if times * sum(r["right"] for r in first.values()) <= sum(r["right"] for r in was.values()) else times
    if passes == 1:                                                              # no better the first time: not asked again, and not taken
        now = {i: {**r, "right": times * r["right"]} for i, r in first.items()}
    else:
        ask_all(candidate, items, work / "runs", times, dbs, jobs, f"sql2/{name}/try")
        now = tally(items, work / "runs", times, judge)
    trial = beside(items, was, now, times)
    better = passes == times and trial["a_gain"]
    lost = kept_cases(candidate, dbs, f"sql2/{name}/kept") if better else []
    return {**done, "passes": passes, "trial": trial, "by_cause": by_cause(done["causes"], was, now, times), "taken": better and not lost, "kept_cases_lost": lost,
            "calls": _called(work / "runs", items, passes)}


def kept_cases(package: Path, dbs: Path, who: str) -> list:
    """The cases the package holds that it no longer gets right: each asked once more if it went wrong the first time."""
    lost = []
    for case in yaml.safe_load((package / "cases.yaml").read_text()) or []:
        item = {"id": case["id"], "input": case["payload"], "files": case.get("world")}
        world = None if case.get("world") else (lambda one: dbs / one["input"]["db"])
        for _ in range(2):
            with tempfile.TemporaryDirectory() as state:
                got = single.ask(package, Path(state), item, AGENT, sql.BUDGET, who, world)["artifact"]
            if right := bool(got) and got["result_mark"] == case["expect"]["artifact"]["result_mark"]:
                break
        lost += [] if right else [case["id"]]
    return lost


def _called(out: Path, items: list, passes: int) -> float:
    """Model calls to an answer, on average."""
    kept = [json.loads((out / f"pass{n}" / f"{i['id']}.json").read_text())["model_calls"] for n in range(1, passes + 1) for i in items]
    return round(sum(kept) / len(kept), 2)


def write(package: Path, work: Path) -> list:
    """The owner's yes, as the engine writes a tree: only into the package it was made from."""
    at = work / "at"
    return tree.write_into(package, at / "sealed", made_from=json.loads((at / "manifest.json").read_text())["baseline"]["packages"])


def side_by_side(items: list, was: Path, now: Path, dbs: Path, times: int = EXAM_TIMES) -> dict:
    judge = sql.judge_on(dbs)
    old, new = tally(items, was, times, judge), tally(items, now, times, judge)
    alone = lambda runs: [sum(json.loads((runs / f"pass{n}" / f"{i['id']}.json").read_text())["artifact"] is None for i in items) for n in range(1, times + 1)]  # noqa: E731
    return {"by_question": beside(items, old, new, times), "by_database": beside(items, old, new, times, "db"),
            "no_answer_in_each_pass": {"was": alone(was), "is": alone(now)}, "calls_to_an_answer": {"was": _called(was, items, times), "is": _called(now, items, times)},
            "usd": {"was": round(sum(r["usd"] for r in old.values()), 4), "is": round(sum(r["usd"] for r in new.values()), 4)},
            "questions": [{"id": i["id"], "in": i["input"]["db"], "of": times, "was": old[i["id"]]["right"], "is": new[i["id"]]["right"]} for i in items]}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("do", choices=("world", "pass", "round", "write", "exam"))
    p.add_argument("where", nargs="*", type=lambda s: Path(s).resolve())
    for flag in ("--dbs", "--package", "--runs", "--work", "--bird"):
        p.add_argument(flag, type=lambda s: Path(s).resolve())
    p.add_argument("--after", nargs="*", default=[], type=lambda s: Path(s).resolve(), help="the work folders of the rounds before, in order")
    p.add_argument("--times", type=int, default=TIMES)
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--who", default="base")
    a = p.parse_args()
    if a.do == "world":
        describe(*a.where)
        return 0
    if a.do == "write":
        print(json.dumps(write(a.package, a.work)))
        return 0
    items = json.loads(a.where[0].read_text())
    if a.do == "exam":
        print(json.dumps(side_by_side(items, a.where[1], a.where[2], a.dbs), indent=1))
        return 0
    held_to_the_cap(started_at())
    if a.do == "pass":
        ask_all(a.package, items, a.where[1], a.times, a.dbs, a.jobs, f"sql2/{a.who}")
        got = tally(items, a.where[1], a.times, sql.judge_on(a.dbs))
        print(json.dumps({"right": sum(r["right"] for r in got.values()), "of": a.times * len(items), "usd": round(sum(r["usd"] for r in got.values()), 4)}))
        return 0
    if (left := CAP - (single.spent(os.environ["CASE3_LEDGER"]) - started_at())) < FOR_THE_EXAM + A_ROUND:
        print(json.dumps({"not started": f"{left:.2f} USD are left, {FOR_THE_EXAM} of them for the exam"}))
        return 3
    asked = {f"q{q['question_id']:03d}": q["SQL"] for q in map(json.loads, a.bird.read_text().splitlines())}
    right = {i["id"]: asked[i["id"]] for i in items}
    said = one_round(a.package, items, right, a.dbs, a.runs, a.work, [json.loads((w / "round.json").read_text()) for w in a.after], a.jobs, a.times)
    (a.work / "round.json").write_text(json.dumps(said, ensure_ascii=False, indent=1, default=str) + "\n")
    print(json.dumps({k: v for k, v in said.items() if k not in ("diff", "causes")}, ensure_ascii=False, indent=1, default=str))
    return 0 if said["taken"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
