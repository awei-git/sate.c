#!/usr/bin/env python3
"""LangChain's SQL agent on BIRD Mini-Dev (2026), held to the reference query of each question.

    python3 bench/case6/sql.py split BIRD DBS OUT                      practice.json, with the mark of each right result
    python3 bench/case6/sql.py open BIRD DBS OUT                       exam.json, once the package is final
    python3 bench/case6/sql.py last BIRD DBS OUT                       closed.json, once the package of round two is final
    python3 bench/case6/sql.py run|count ITEMS OUT --dbs DBS --package DIR
    python3 bench/case6/sql.py say ITEMS OUT --dbs DBS --package DIR --work DIR
    python3 bench/case6/sql.py beside ITEMS --dbs DBS --work DIR
    python3 bench/case6/sql.py settle --package DIR --work DIR approve|refuse
    python3 bench/case6/sql.py exam ITEMS WAS IS --dbs DBS             the two versions side by side

BIRD is `mini_dev_sqlite.jsonl` as it is published (CC BY-SA 4.0; not kept here), DBS a folder of its databases,
<name>/<name>.sqlite: a question is worked in the folder of its own. A question whose reference query does not run on its database within the time is left out and
counted. The questions of each database are put in the order of a hash of their ids: the first 30 in 100 are
practice, the next 50 the exam, and the last 20 are left closed. `split` writes the practice alone; the exam is
not written, and its questions read by nobody, before the package is final.

An answer is right when its query gives the same set of rows as the reference query: BIRD's own measure, with
what it lets through (another order of rows, a row given twice, two empty results of different width) and what
it does not (another order of columns, the last digit of a fraction). The judge runs the query handed in itself, and only one that reads: it works outside the engine's sandbox.
The old prompt asks for at most ten rows, so questions whose right result is longer are counted apart.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from bench.case6 import exam, single  # noqa: E402

KEEPS_OUT = re.compile(r"(<>|!=)\s*''|>\s*0(?![\d.])|\bNULLIF\(", re.I)        # words of a test for empty or zero: the words, not what they do
READS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
BUDGET = {"money_usd": 0.25, "model_calls": 26, "tool_calls": 40}
INTRO = "Said from outside, by the judge of the practice questions, who compares the rows of the query handed in with those of the reference query."


def tool():
    sys.dont_write_bytecode = True                     # a .pyc in the package would be a file no tool names
    spec = importlib.util.spec_from_file_location("ran", HERE.parents[1] / "projects/sql-agent/oracles/ran.py")      # the owner's, as no tool is
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TOOL = tool()


def rows(dbs: Path, db: str, query: str) -> list:
    """The rows of QUERY, read as the package's own tool reads them, and nothing but read: this runs outside the sandbox."""
    base = sqlite3.connect(f"file:{dbs / db / db}.sqlite?mode=ro", uri=True)       # the whole path: several threads judge at once
    base.text_factory = lambda raw: raw.decode("utf-8", "replace")
    base.set_authorizer(lambda what, *_: sqlite3.SQLITE_OK if what in READS else sqlite3.SQLITE_DENY)
    until = time.monotonic() + TOOL.SECONDS
    base.set_progress_handler(lambda: time.monotonic() > until, 100000)
    try:
        return base.execute(query).fetchall()
    finally:
        base.close()


def part_of(asked: list) -> dict:
    """{question id: practice, exam or closed}, by the order of a hash within each database."""
    parts, of = {}, {}
    for q in asked:
        of.setdefault(q["db_id"], []).append(q["question_id"])
    for ids in of.values():
        ids.sort(key=lambda n: hashlib.sha256(f"case6:{n}".encode()).hexdigest())
        for at, n in enumerate(ids):
            parts[n] = "practice" if at < round(.3 * len(ids)) else "exam" if at < round(.8 * len(ids)) else "closed"
    return parts


def split(bird: Path, dbs: Path, out: Path, part: str):
    asked = [json.loads(line) for line in bird.read_text().splitlines()]
    parts, items, left_out = part_of(asked), [], []
    for q in asked:
        if parts[q["question_id"]] != part:
            continue
        if not (dbs / q["db_id"] / f"{q['db_id']}.sqlite").exists():
            left_out.append([q["question_id"], "its database is not here"])
            continue
        try:
            right = rows(dbs, q["db_id"], q["SQL"])
        except sqlite3.Error as bad:
            left_out.append([q["question_id"], str(bad)])
            continue
        items.append({"id": f"q{q['question_id']:03d}", "mark": TOOL.mark(right), "rows": len(right), "columns": len(right[0]) if right else 0,
                      "input": {"db": q["db_id"], "question": q["question"], "evidence": q["evidence"]}})
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{part}.json").write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({part: len(items), "more than ten rows": sum(i["rows"] > 10 for i in items), "left out": left_out}))


def judge_on(dbs: Path):
    def judge(item, artifact):
        if artifact is None:
            return {"group": "no answer", "said": "No query was handed in that runs and gives the result it is said to give.", "expect": None}
        try:
            got = rows(dbs, item["input"]["db"], artifact["sql"])
        except sqlite3.Error as bad:                    # it ran for the agent; for the judge it ran out of time, or does more than read
            return {"group": "does not run for the judge", "said": f"The query handed in does not run: {bad}", "expect": None}
        if TOOL.mark(got) == item["mark"]:
            return None
        wide = len(got[0]) if got else 0
        shape = f"The query handed in gives {len(got)} rows of {wide} columns; the right result has {item['rows']} rows of {item['columns']} columns."
        group = ("cut or grown: another number of rows" if len(got) != item["rows"] else "another number of columns" if wide != item["columns"] else
                 "the right shape and other values")
        return {"group": group, "said": f"The question was: {item['input']['question']} The query handed in was: {artifact['sql']} {shape}",
                "expect": {"artifact": {"result_mark": item["mark"]}}}
    return judge


def side_by_side(items: list, was: Path, now: Path, dbs: Path) -> dict:
    judge, table = judge_on(dbs), []
    for i in items:
        row = {"id": i["id"], "in": i["input"]["db"], "long": i["rows"] > 10}
        for name, out in (("was", was), ("is", now)):
            kept = json.loads((out / f"{i['id']}.json").read_text())
            wrong = judge(i, kept["artifact"])
            row |= {name: int(wrong is None), f"{name}_wrong": wrong and wrong["group"], f"{name}_usd": kept["usd"],
                    f"{name}_sql": kept["artifact"] and kept["artifact"]["sql"]}
        table.append(row)
    kinds = sorted({r[f"{name}_wrong"] for r in table for name in ("was", "is")} - {None})
    return {"by_question": exam.pairs([{**r, "in": r["id"]} for r in table]), "by_database": exam.pairs(table),
            "right_result_of_at_most_ten_rows": exam.pairs([{**r, "in": r["id"]} for r in table if not r["long"]]),
            "longer": exam.pairs([{**r, "in": r["id"]} for r in table if r["long"]]) if any(r["long"] for r in table) else None,
            "wrong_by_kind": {k: {name: sum(r[f"{name}_wrong"] == k for r in table) for name in ("was", "is")} for k in kinds},
            "right_by_database": {db: {"of": sum(r["in"] == db for r in table), **{n: sum(r[n] for r in table if r["in"] == db) for n in ("was", "is")}}
                                  for db in sorted({r["in"] for r in table})},
            "queries_with_words_that_keep_out_empty_or_zero": {n: sum(bool(KEEPS_OUT.search(r[f"{n}_sql"] or "")) for r in table) for n in ("was", "is")},
            "usd": {n: round(sum(r[f"{n}_usd"] for r in table), 4) for n in ("was", "is")}, "questions": table}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("do", choices=("split", "open", "last", "exam", "run", "count", "say", "beside", "settle"))
    p.add_argument("where", nargs="*", type=Path)
    p.add_argument("--dbs", type=lambda s: Path(s).resolve())
    p.add_argument("--package", type=lambda s: Path(s).resolve())
    p.add_argument("--work", type=lambda s: Path(s).resolve())
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--who", default="sql")
    a = p.parse_args()
    if part := {"split": "practice", "open": "exam", "last": "closed"}.get(a.do):
        split(a.where[0], a.where[1].resolve(), a.where[2], part)
        return 0
    if a.do == "exam":
        print(json.dumps(side_by_side(json.loads(a.where[0].read_text()), a.where[1], a.where[2], a.dbs), indent=1))
        return 0
    if a.do == "settle":
        print(json.dumps(single.settle(a.work / "state", str(a.where[0]), a.package), indent=1))
        return 0
    items, code = json.loads(a.where[0].read_text()), 0
    if a.do == "say":
        a.work.mkdir(parents=True, exist_ok=True)
        said, code = single.say(a.package, items, a.where[1].resolve(), a.work, judge_on(a.dbs), "analyst", BUDGET, a.who, INTRO, lambda item: a.dbs / item["input"]["db"])
        (a.work / "said.json").write_text(json.dumps(said, ensure_ascii=False, indent=1, default=str) + "\n")
    else:
        out = a.work / "beside" if a.do == "beside" else a.where[1].resolve()
        package = Path(json.loads((a.work / "said.json").read_text())["proposal"]["candidate"]) / "package" if a.do == "beside" else a.package
        if a.do != "count":
            single.run(package, items, out, "analyst", BUDGET, a.jobs, a.who, lambda item: a.dbs / item["input"]["db"])
        said = single.count(items, out, judge_on(a.dbs))
    print(json.dumps(said, ensure_ascii=False, indent=1, default=str))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
