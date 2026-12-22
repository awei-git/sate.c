#!/usr/bin/env python3
"""LangChain's SQL agent on BIRD Mini-Dev (2026), held to the reference query of each question.

    python3 bench/case6/sql.py split BIRD DBS OUT                      practice.json and exam.json, with the mark of each right result
    python3 bench/case6/sql.py run|count ITEMS OUT --dbs DBS --package DIR
    python3 bench/case6/sql.py say ITEMS OUT --dbs DBS --package DIR --work DIR
    python3 bench/case6/sql.py beside ITEMS --dbs DBS --work DIR
    python3 bench/case6/sql.py settle --package DIR --work DIR approve|refuse

BIRD is `mini_dev_sqlite.jsonl` as it is published (CC BY-SA 4.0; not kept here), DBS a folder of its databases,
<name>.sqlite. A question whose reference query does not run on its database is left out and counted. An answer is
right when its query gives the same set of rows as the reference query, which is BIRD's own measure. Practice and
exam are halves of each database by a hash of the question's id; the question texts of the exam are read by nobody
before the package is final.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from bench.case6 import single  # noqa: E402

BUDGET = {"money_usd": 0.25, "model_calls": 26, "tool_calls": 40}
INTRO = "Said from outside, by the judge of the practice questions, who compares the rows of the query handed in with those of the reference query."


def tool():
    sys.dont_write_bytecode = True                     # a .pyc in the package would be a file no tool names
    spec = importlib.util.spec_from_file_location("sql_tool", HERE.parents[1] / "projects/sql-agent/tools/sql.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TOOL = tool()


def rows(dbs: Path, db: str, query: str):
    was = os.getcwd()
    os.chdir(dbs)
    try:
        return TOOL.rows_of(db, query)[1]
    finally:
        os.chdir(was)


def split(bird: Path, dbs: Path, out: Path):
    halves, left_out = {"practice": [], "exam": []}, []
    for q in map(json.loads, bird.read_text().splitlines()):
        if not (dbs / f"{q['db_id']}.sqlite").exists():
            continue
        try:
            right = rows(dbs, q["db_id"], q["SQL"])
        except sqlite3.Error as bad:
            left_out.append([q["question_id"], str(bad)])
            continue
        half = "practice" if int(hashlib.sha256(f"case6:{q['question_id']}".encode()).hexdigest(), 16) % 2 else "exam"
        halves[half].append({"id": f"q{q['question_id']:03d}", "mark": TOOL.mark(right), "rows": len(right), "columns": len(right[0]) if right else 0,
                             "input": {"db": q["db_id"], "question": q["question"], "evidence": q["evidence"]}})
    out.mkdir(parents=True, exist_ok=True)
    for name, items in halves.items():
        (out / f"{name}.json").write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n")
    print({name: len(items) for name, items in halves.items()}, "left out:", left_out)


def judge_on(dbs: Path):
    def judge(item, artifact):
        if artifact is None:
            return {"group": "no answer", "said": "No query was handed in that runs and gives the result it is said to give.", "expect": None}
        if artifact["result_mark"] == item["mark"]:
            return None
        got = rows(dbs, item["input"]["db"], artifact["sql"])
        wide = len(got[0]) if got else 0
        shape = f"The query handed in gives {len(got)} rows of {wide} columns; the right result has {item['rows']} rows of {item['columns']} columns."
        group = ("cut or grown: another number of rows" if len(got) != item["rows"] else "another number of columns" if wide != item["columns"] else
                 "the right shape and other values")
        return {"group": group, "said": f"The question was: {item['input']['question']} The query handed in was: {artifact['sql']} {shape}",
                "expect": {"artifact": {"result_mark": item["mark"]}}}
    return judge


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("do", choices=("split", "run", "count", "say", "beside", "settle"))
    p.add_argument("where", nargs="*", type=Path)
    p.add_argument("--dbs", type=lambda s: Path(s).resolve())
    p.add_argument("--package", type=lambda s: Path(s).resolve())
    p.add_argument("--work", type=lambda s: Path(s).resolve())
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--who", default="sql")
    a = p.parse_args()
    if a.do == "split":
        split(a.where[0], a.where[1].resolve(), a.where[2])
        return 0
    if a.do == "settle":
        print(json.dumps(single.settle(a.work / "state", str(a.where[0]), a.package), indent=1))
        return 0
    items, code = json.loads(a.where[0].read_text()), 0
    if a.do == "say":
        a.work.mkdir(parents=True, exist_ok=True)
        said, code = single.say(a.package, items, a.where[1].resolve(), a.work, judge_on(a.dbs), "analyst", BUDGET, a.who, INTRO, a.dbs)
        (a.work / "said.json").write_text(json.dumps(said, ensure_ascii=False, indent=1, default=str) + "\n")
    else:
        out = a.work / "beside" if a.do == "beside" else a.where[1].resolve()
        package = Path(json.loads((a.work / "said.json").read_text())["proposal"]["candidate"]) / "package" if a.do == "beside" else a.package
        if a.do != "count":
            single.run(package, items, out, "analyst", BUDGET, a.jobs, a.who, a.dbs)
        said = single.count(items, out, judge_on(a.dbs))
    print(json.dumps(said, ensure_ascii=False, indent=1, default=str))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
