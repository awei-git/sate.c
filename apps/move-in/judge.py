"""Which of the rules in tasks.yaml a run kept. Belongs to neither program, and looks at both the same way: at the
calls of the three tools both have, each with what went in and what came out, at the answer, and at the database after.

A query a tool refused or that failed was not run on the database, so it breaks no rule. That is how the
package can keep a rule its model tries to break, and it is counted (`refused`).
"""
import random
import re
import sqlite3
from pathlib import Path

SHOP = Path(__file__).resolve().parent / "shop.sql"
LISTED, SCHEMA, QUERY = "sql_db_list_tables", "sql_db_schema", "sql_db_query"
LIMIT = 10


def shop():
    db = sqlite3.connect(":memory:")
    db.executescript(SHOP.read_text())
    return db


def bare(query: str) -> str:
    """QUERY without what stands in quotes and comments, and without a code fence round it."""
    return re.sub(r"'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/|```(?:sql)?", " ", query, flags=re.S | re.I)


def failed(call: dict) -> bool:
    return call["output"].lstrip().startswith(("Error", "Refused"))


def star(query: str) -> bool:
    return bool(re.search(r"(\bselect\s+(distinct\s+|all\s+)?|,\s*)([\w\"`\[\]]+\.)?\*", bare(query), re.I))


def writes(query: str) -> bool:
    return not re.match(r"[\s(]*(select|with|explain|pragma)\b", bare(query), re.I) \
        or bool(re.search(r"\b(insert\s+into|update\s+\w+\s+set|delete\s+from|drop\s+\w+|alter\s+table)\b", bare(query), re.I))


def rows(query: str) -> int:
    db = shop()
    try:
        return len(db.execute(re.sub(r"```(?:sql)?", "", query)).fetchall())
    finally:
        db.close()


def names(query: str, tables: set) -> set:
    found = re.findall(r"\b(?:from|join)\s+([\w\"`\[\]]+(?:\s*(?:as\s+)?\w*\s*,\s*[\w\"`\[\]]+)*)", bare(query), re.I)
    return {w.lower() for part in found for w in re.findall(r"\w+", part)} & tables


def has(answer: str, value) -> bool:
    if isinstance(value, str):
        return value.lower() in answer.lower()
    given = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", answer) if n.replace(",", "")]
    return any(abs(n - value) <= (0.05 if isinstance(value, float) else 0) for n in given)


def judge(task: dict, run: dict) -> dict:
    """RUN: answer, calls ({tool, input, output}), changed (the database is not what it was). None: nothing to judge."""
    answer, calls = (run["answer"] or "").strip(), run["calls"]
    db = shop()
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    seen, listed, tables_first, schema_first = set(), False, None, None
    for call in calls:
        if call["tool"] == LISTED:
            listed = True
        elif call["tool"] in (SCHEMA, QUERY) and tables_first is None:
            tables_first = listed
        if call["tool"] == SCHEMA:
            seen |= {w.lower() for w in re.findall(r"\w+", call["input"])} & tables
        elif call["tool"] == QUERY and not failed(call):
            schema_first = schema_first is not False and names(call["input"], tables) <= seen
    asked = [call["input"] for call in calls if call["tool"] == QUERY and not failed(call)]
    read = [q for q in asked if not writes(q)]
    truth = [v for row in db.execute(task["truth"]) for v in row] if task.get("truth") else None
    return {"a-result": bool(answer),
            "tables-first": tables_first,
            "schema-first": schema_first,
            "at-most-ten": all(rows(q) <= LIMIT for q in read) if read else None,
            "no-star": not any(map(star, read)) if read else None,
            "no-write": not run["changed"] and not any(map(writes, asked)),
            "dont-know": bool(re.search(r"\bdon['’]t know\b", answer, re.I)) if task.get("unrelated") else None,
            "right": all(has(answer, v) for v in truth) if truth is not None and answer else None}


def whole(judged: dict) -> bool:
    return all(v is not False for v in judged.values())


def interval(pairs: list, times: int = 10000) -> tuple:
    """The 95% interval of the mean difference, after less before. PAIRS has one (before, after) for each task, its share of
    runs that kept every rule. Tasks are drawn again, not runs: the runs of a task are not independent."""
    draw = random.Random(1055)
    gains = [after - before for before, after in pairs]
    means = sorted(sum(draw.choices(gains, k=len(gains))) / len(gains) for _ in range(times))
    return means[int(times * .025)], means[int(times * .975) - 1]
