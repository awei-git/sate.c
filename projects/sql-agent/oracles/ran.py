"""Whether the answer hands in a query that runs, with the mark of what it gives. It does not say whether the
query answers the question: that is judged outside the package. The two functions are those of tools/sql.py."""
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

SECONDS = 20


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


if __name__ == "__main__":
    facts = json.load(sys.stdin)
    artifact, why = facts.get("artifact"), []
    if not isinstance(artifact, dict) or not isinstance(artifact.get("sql"), str) or not isinstance(artifact.get("result_mark"), str):
        why = ['an answer is {"sql": one query, "result_mark": the mark sql_db_query printed for it}']
    else:
        try:
            if mark(rows_of(facts["payload"]["db"], artifact["sql"])[1]) != artifact["result_mark"]:
                why = ["the mark is not that of this query: run the query you hand in and copy the mark it prints"]
        except (sqlite3.Error, sqlite3.Warning) as bad:
            why = [f"the query does not run: {bad}"]
    print(json.dumps({"holds": not why, "reasons": why}))
    sys.exit(1 if why else 0)
