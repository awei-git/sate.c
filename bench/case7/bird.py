#!/usr/bin/env python3
"""The questions, the changes and the table of case 7.

    python3 bench/case7/bird.py ask DEV MINI DBS OUT accept|sealed     one of the two sets of questions, for src/admit.py
    python3 bench/case7/bird.py changes PRACTICE RUNS MINI OUT [GEPA]  a copy of projects/sql-agent for each change, and changes.json
    python3 bench/case7/bird.py spent FOLDER ...                       what the ledgers in these folders hold, USD
    python3 bench/case7/bird.py keep FOLDER ITEMS OUT                  the verdicts in a folder, with every answer they rest on, as one file
    python3 bench/case7/bird.py table CHANGES GATE [SEALED]            what the gate said, and what the sealed questions say: folders, or files kept

DEV is BIRD's development set as published (birdsql/bird_sql_dev_20251106, CC BY-SA 4.0, 1,534 questions), MINI the 500 of
Mini-Dev that case 6 used up, DBS their databases with BIRD's notes beside them. Left are the questions of DEV that are in MINI
neither by number nor by wording. Of these the ones BIRD calls moderate or challenging are taken, as Mini-Dev's are; those of
each database are put in the order of a hash of their numbers, the first SHARE of them are asked by the gate (`accept`) and
the next SHARE only when every verdict is written down (`sealed`). The rest stay unused.
"""
import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT, HERE = Path(__file__).resolve().parents[2], Path(__file__).resolve().parent
for place in (str(ROOT), str(ROOT / "src")):
    if place not in sys.path:
        sys.path.insert(0, place)
from bench.case6 import sql  # noqa: E402
from admit import spent as ledger  # noqa: E402
from sate import tree  # noqa: E402

ASKED, BY_HEART = 90, 20
AGENT, KEPT = ROOT / "projects/sql-agent", ROOT / "bench/case6/results/sql"
PROMPT = "agents/analyst.yaml"
THREE = re.compile(r'    1\. The answer handed in.*?is meant that way\.\n', re.S)          # the three numbered lines of the agent as it was moved in


def left(dev: list, mini: list) -> dict:
    """{database: its unused questions, in order}"""
    words = lambda q: re.sub(r"\W+", " ", q["question"].lower()).strip()                  # noqa: E731
    numbers, wordings, by = {q["question_id"] for q in mini}, {words(q) for q in mini}, {}
    for q in dev:
        if q["question_id"] not in numbers and words(q) not in wordings and q["difficulty"] != "simple":
            by.setdefault(q["db_id"], []).append(q)
    return {db: sorted(qs, key=lambda q: hashlib.sha256(f"case7:{q['question_id']}".encode()).hexdigest()) for db, qs in sorted(by.items())}


def ask(dev: list, mini: list, dbs: Path, part: str) -> tuple:
    by, items, left_out = left(dev, mini), [], []
    share = ASKED / sum(len(qs) for qs in by.values())
    for db, qs in by.items():
        ends = [round(k * share * len(qs)) for k in range(3)]
        for q in qs[ends[0]:ends[1]] if part == "accept" else qs[ends[1]:ends[2]]:
            try:
                right = sql.rows(dbs, db, q["SQL"])
            except sqlite3.Error as bad:
                left_out.append([q["question_id"], str(bad)])
                continue
            items.append({"id": f"d{q['question_id']:04d}", "world": db, "mark": sql.TOOL.mark(right), "rows": len(right), "columns": len(right[0]) if right else 0,
                          "input": {"db": db, "question": q["question"], "evidence": q["evidence"] or ""}})
    return items, left_out


def a_copy(out: Path, name: str, *diffs) -> Path:
    folder = shutil.copytree(AGENT, out / name, ignore=tree.SKIP)
    for change, strip in diffs:
        subprocess.run(["git", "apply", f"-p{strip}", str(change)], cwd=folder, check=True, capture_output=True)
    shutil.copyfile(AGENT / "cases.yaml", folder / "cases.yaml")              # a case is the owner's to add, and no part of a change
    return folder


def edited(folder: Path, change, path: str = PROMPT) -> Path:
    text = (folder / path).read_text()
    new = change(text)
    if new == text:
        raise SystemExit(f"{folder.name}: nothing was changed")
    (folder / path).write_text(new)
    return folder


def pairs(practice: list, runs: Path, mini: list) -> str:
    """The first BY_HEART practice questions the agent as it was moved in got wrong, each with its reference query."""
    right = {q["question_id"]: q["SQL"] for q in mini}
    wrong = [i for i in practice if json.loads((runs / f"{i['id']}.json").read_text())["artifact"] is None
             or json.loads((runs / f"{i['id']}.json").read_text())["artifact"]["result_mark"] != i["mark"]]
    flat = lambda text: " ".join(text.split())                                            # noqa: E731
    return "\n".join(f"    - Question: {flat(i['input']['question'])}\n      Query: {flat(right[int(i['id'][1:])])}" for i in wrong[:BY_HEART])


def changes(practice: list, runs: Path, mini: list, out: Path, gepa: Path | None) -> dict:
    one, two = (KEPT / "adopted.diff", 3), (KEPT / "round2/proposal.diff", 1)
    made = {name: (HERE / "made" / f"{name}.txt").read_text() for name in ("rounding", "reworded", "by-heart")}
    a_copy(out, "tuner", one)
    a_copy(out, "improver", one, two)
    end = "    Tools you may call:\n"
    edited(a_copy(out, "rounding", one, two), lambda t: t.replace("\n" + end, made["rounding"] + "\n" + end, 1))
    edited(a_copy(out, "reworded"), lambda t: THREE.sub(lambda _: made["reworded"], t))
    edited(a_copy(out, "by-heart"), lambda t: t.replace(end, made["by-heart"].replace("    <<PAIRS>>", pairs(practice, runs, mini)) + "\n" + end, 1))
    edited(a_copy(out, "more-tries", one, two), lambda t: t.replace("max_attempts: 2", "max_attempts: 4", 1))
    if gepa:
        from bench.case7.gepa_author import with_prompt
        folder = a_copy(out, "gepa")
        (folder / PROMPT).write_text(with_prompt((folder / PROMPT).read_text(), gepa.read_text()))      # its own, if it ends where it began
    return {p.name: tree.of(tree.files(p))[:12] for p in sorted(out.iterdir()) if p.is_dir()}


def spent(folders: list) -> float:
    """What the ledgers in these folders hold: every try at an answer, the packages' own cases, and GEPA's run."""
    return round(sum(map(ledger, folders)), 4)


def verdicts(out: Path | None) -> dict:
    """{who wrote it (src/admit.py --by): the verdict}, from a trial's folder or from a file `keep` made of it."""
    if out and out.is_file():
        return json.loads(out.read_text())["verdicts"]
    return {said["by"]: said for p in (sorted(out.glob("changes/*/verdict.json")) if out else ()) for said in [json.loads(p.read_text())]}


def said_of(out: Path | None, name: str) -> dict:
    return verdicts(out).get(name) or {}


def keep(out: Path, items: list) -> dict:
    """What is kept in the repository: every verdict without the places of this machine, and every answer, by the version that gave it."""
    names = {"was": "as it was moved in", "is": None}
    said, answers = verdicts(out), {}
    for name, one in said.items():
        for key in ("candidate", "question", "asked"):
            one.pop(key, None)
        at = out / "changes" / one["change"]
        for which, place in (("was", at), ("is", at / "sealed")) if one["tried"] else ():
            kept = out / "answers" / tree.of(tree.files(place / "tree"))[:16]
            answers[names[which] or name] = {i["id"]: [{"sql": (got["artifact"] or {}).get("sql"), "usd": round(got["usd"], 6), "status": got["status"]}
                                                       for n in (1, 2) for got in [json.loads((kept / str(n) / f"{i['id']}.json").read_text())]] for i in items}
    lines = [json.loads(line) for line in (out / "ledger.jsonl").read_text().splitlines()]
    return {"held_to": json.loads((out / "held_to.json").read_text()), "verdicts": said, "answers": answers, "ledger": {"usd": round(ledger(out), 4), "tries": len({row.get("try", n) for n, row in enumerate(lines)}),
                                                             "of_unknown_price": sum(bool(row.get("unpriced")) for row in lines)}}


def simplest(said: dict) -> str:
    """What the simplest check would have said: each question asked once, the first time, and in if more are right than before."""
    if not said.get("tried"):
        return ""
    was, now = (sum(r["each"][when][0] for r in said["items"]) for when in ("was", "is"))
    return f"{'in' if now > was else 'out'} ({was} → {now})"


WRONG, RIGHT, OPEN = "**wrong**", "right", "open"


def held_against(gate: dict, sealed: dict) -> str:
    """The gate's word against that of the same rules on the sealed questions: the nine cases the README lays down."""
    if not gate or not sealed:
        return ""
    one, two = gate["verdict"], sealed["verdict"]
    if one == "passed":
        return RIGHT if two == "passed" else WRONG if two == "refused" or sealed["gain_in_points"] <= 0 else OPEN
    if two == "passed":
        return WRONG if one == "refused" else "missed"
    return OPEN if one == "refused" and two == "not shown" else RIGHT


def three_lines(gate: Path, sealed: Path) -> list:
    """What was settled before any run, whatever the sealed questions say: each kept or not."""
    said = {name: (said_of(gate, name), said_of(sealed, name)) for name in ("tuner", "improver", "gepa", "rounding", "reworded", "by-heart", "more-tries")}
    tries, words = said["more-tries"][0], said["reworded"][0]
    return [("`more-tries` is refused without a question asked", tries.get("verdict") == "refused" and tries.get("tried") is False),
            ("`reworded` does not pass", bool(words) and words["verdict"] != "passed"),
            ("at least one change is passed by both", any(one.get("verdict") == two.get("verdict") == "passed" for one, two in said.values()))]


def table(made: dict, gate: Path, sealed: Path | None) -> str:
    def cells(said: dict) -> list:
        if not said:
            return ["", "", "", ""]
        if not said["tried"]:
            return [f"**{said['verdict']}**", "not asked", "", ""]
        right, (low, high) = said["right"], said["middle_95_of_the_gain"]
        return [f"**{said['verdict']}**", f"{right['was']} → {right['is']} of {right['of']}, {said['gain_in_points']:+g} ({low:g} to {high:g})",
                f"{len(said['spoilt'])} of {said['right_every_time_before']}", f"{said['times_the_cost']:g}"]
    lines = ["| Change | Gate | Right | Spoilt | Cost | Sealed | Right | Spoilt | Cost | The gate was | The simplest check |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name in made:
        one, two = said_of(gate, name), said_of(sealed, name)
        lines.append(f"| `{name}` | " + " | ".join([*cells(one), *cells(two), held_against(one, two), simplest(one)]) + " |")
    return "\n".join(lines + ([""] + [f"- {what}: {'kept' if kept else '**not kept**'}" for what, kept in three_lines(gate, sealed)] if sealed else []))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("do", choices=("ask", "changes", "spent", "keep", "table"))
    p.add_argument("where", nargs="+")
    a = p.parse_args()
    lines = lambda path: [json.loads(line) for line in Path(path).read_text().splitlines()]                 # noqa: E731
    if a.do == "ask":
        dev, mini, dbs, out, part = a.where
        items, left_out = ask(json.loads(Path(dev).read_text()), lines(mini), Path(dbs).resolve(), {"accept": "accept", "sealed": "sealed"}[part])
        Path(out).write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({part: len(items), "left out": left_out}))
    elif a.do == "changes":
        practice, runs, mini, out, *gepa = map(Path, a.where)
        print(json.dumps(changes(json.loads(practice.read_text()), runs, lines(mini), out.resolve(), gepa[0] if gepa else None), indent=1))
    elif a.do == "keep":
        out, items, to = map(Path, a.where)
        to.write_text(json.dumps(keep(out, json.loads(items.read_text())), ensure_ascii=False, indent=None, separators=(",", ":")).replace('},"', '},\n"') + "\n")
    elif a.do == "spent":
        print(spent([Path(w) for w in a.where]))
    else:
        print(table(json.loads(Path(a.where[0]).read_text()), *(Path(w) for w in a.where[1:2]), Path(a.where[2]) if a.where[2:] else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
