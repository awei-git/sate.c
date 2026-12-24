"""The three tools of LangChain's SQL toolkit that call no model, on one database, and the check of an answer.

    sql.py tables DB          the names of the tables
    sql.py schema DB          table names on standard input, with commas: how each was made, and three of its rows
    sql.py query DB MOST      one query on standard input: its rows
    sql.py check              the task and the answer on standard input, as the engine hands them

DB is <DB>.sql, a text that makes the database in memory, each time anew: nothing done to it lasts. The rules of the
old prompt that a program can check are checked here, before a query runs: it only reads, it does not ask for
all columns, and it gives at most MOST rows.
"""
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

SECONDS, LIMIT = 20, 10


class Refused(Exception):
    pass


def ran(name: str, query: str) -> tuple:
    db = sqlite3.connect(":memory:")
    db.executescript(Path(f"{name}.sql").read_text())
    until = time.monotonic() + SECONDS
    db.set_progress_handler(lambda: time.monotonic() > until, 100000)
    try:
        cursor = db.execute(query)
        return [c[0] for c in cursor.description or []], cursor.fetchall()
    finally:
        db.close()


def held(name: str, query: str, most: int) -> list:
    """The rows of QUERY, if it keeps the rules."""
    bare = re.sub(r"'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/", " ", query, flags=re.S)
    if not re.match(r"\s*(select|with)\b", bare, re.I) or re.search(r"\b(insert|update|delete|drop|alter|create|replace\s+into)\b", bare, re.I):
        raise Refused("only a query that reads is run, never one that changes the database")
    if re.search(r"(\bselect\s+(distinct\s+|all\s+)?|,\s*)([\w\"`]+\.)?\*", bare, re.I):
        raise Refused("never query for all the columns of a table; name the ones the question needs")
    rows = ran(name, query)[1]
    if len(rows) > most:
        raise Refused(f"the query gives {len(rows)} rows and may give at most {most}; limit it")
    return rows


def problem(facts: dict) -> str | None:
    artifact, task = facts.get("artifact"), facts["payload"]
    if not isinstance(artifact, dict) or set(artifact) != {"answer", "sql"} or not isinstance(artifact["answer"], str) \
            or not artifact["answer"].strip() or not isinstance(artifact["sql"], (str, type(None))):
        return 'an answer is {"answer": text for the person, "sql": the query it rests on, or null}'
    if artifact["sql"] is None:
        return None
    try:
        held(task["db"], artifact["sql"], max([LIMIT, *map(int, re.findall(r"\b\d{1,3}\b", task["question"]))]))
    except (Refused, sqlite3.Error, sqlite3.Warning) as bad:
        return f"the query handed in: {bad}"
    return None


def main(what: str, db: str = "", most: str = "") -> int:
    if what == "check":
        why = problem(json.load(sys.stdin))
        print(json.dumps({"holds": why is None, "reasons": [why] if why else []}))
        return int(why is not None)
    if what == "tables":
        print(", ".join(r[0] for r in ran(db, "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")[1]))
        return 0
    given = sys.stdin.read().strip()
    try:
        if what == "schema":
            made = dict(ran(db, "SELECT name, sql FROM sqlite_master WHERE type = 'table'")[1])
            for name in (n.strip().strip("\"'`") for n in given.split(",") if n.strip()):
                if name not in made:
                    print(f"Error: no table {name!r}")
                    continue
                names, rows = ran(db, f'SELECT * FROM "{name}" LIMIT 3')
                print(made[name] + f"\n\n/*\n3 rows from {name} table:\n" + "\t".join(names))
                print("\n".join("\t".join(str(v)[:100] for v in row) for row in rows) + "\n*/\n")
        else:
            print("\n".join(map(str, held(db, given, int(most)))) or "no rows")
    except Refused as bad:
        print(f"Refused: {bad}")
    except (sqlite3.Error, sqlite3.Warning) as bad:
        print(f"Error: {bad}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
