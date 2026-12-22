"""The three tools of LangChain's SQL toolkit that call no model, on one database of the folder.

    sql.py tables DB          the names of the tables
    sql.py schema DB          table names on standard input, with commas: how each was made, and three of its rows
    sql.py query DB           one SQL query on standard input: its rows, how many there are, and the mark of the result
    sql.py mark DB            the same query: its mark alone

DB is <DB>.sqlite, opened read-only, or <DB>.sql, a text that makes a small one in memory. The mark stands for the set of rows a query gives, whatever their order and
however often each comes: two queries with one mark say the same thing. That is how the BIRD benchmark compares.
"""
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

SHOWN, SECONDS = 40, 20


def rows_of(name: str, query: str) -> tuple:
    if Path(f"{name}.sqlite").exists():
        db = sqlite3.connect(f"file:{name}.sqlite?mode=ro", uri=True)
    else:
        db = sqlite3.connect(":memory:")
        db.executescript(Path(f"{name}.sql").read_text())
    db.text_factory = lambda raw: raw.decode("utf-8", "replace")
    until = time.monotonic() + SECONDS
    db.set_progress_handler(lambda: time.monotonic() > until, 100000)
    try:
        cursor = db.execute(query)
        return [c[0] for c in cursor.description or []], cursor.fetchall()
    finally:
        db.close()


def mark(rows: list) -> str:
    plain = lambda v: repr(int(v)) if isinstance(v, float) and v.is_integer() else repr(v)        # noqa: E731  1.0 is 1
    return hashlib.sha256(json.dumps(sorted({json.dumps([plain(v) for v in row]) for row in rows})).encode()).hexdigest()[:12]


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def main(what: str, db: str) -> int:
    if what == "tables":
        print(", ".join(r[0] for r in rows_of(db, "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")[1]))
        return 0
    given = sys.stdin.read().strip()
    try:
        if what == "schema":
            for name in (n.strip().strip('"`') for n in given.split(",") if n.strip()):
                made = rows_of(db, "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = '" + name.replace("'", "''") + "'")[1]
                if not made:
                    print(f"Error: no table {name!r}")
                    continue
                names, rows = rows_of(db, f"SELECT * FROM {quoted(name)} LIMIT 3")
                print(made[0][0] + "\n\n/*\n3 rows from " + name + " table:\n" + "\t".join(names))
                print("\n".join("\t".join(str(v)[:100] for v in row) for row in rows) + "\n*/\n")
            return 0
        _, rows = rows_of(db, given)
    except sqlite3.Error as bad:
        print(f"Error: {bad}")
        return 1 if what == "mark" else 0
    if what == "query":
        print("\n".join(str(row)[:400] for row in rows[:SHOWN]) + (f"\n... {len(rows) - SHOWN} more" if len(rows) > SHOWN else ""))
        print(f"rows: {len(rows)}\nresult mark: {mark(rows)}")
    else:
        print(mark(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
