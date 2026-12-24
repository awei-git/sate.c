"""Check the shape of the answer, and that a column is called missing exactly when the header lacks it."""
import csv
import json
from pathlib import Path
import re
import sys


def problem(artifact, root=Path(".")):
    if not isinstance(artifact, dict) or set(artifact) != {"state", "totals"} or not isinstance(artifact["state"], str):
        return "the artifact must name its state as text and give its totals"
    request = json.loads((root / "request.json").read_text())
    with open(root / request["table"], encoding="utf-8-sig", newline="") as table:
        header = next(csv.reader(table))
    rows = artifact["totals"]
    if (not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
            or [row.get("column") for row in rows] != request["columns"]):
        return "totals must list every requested column once, in order"
    for row in rows:
        status = row.get("status")
        if status not in ("ok", "missing", "not_computed"):
            return "invalid status"
        if set(row) != ({"column", "status", "total"} if status == "ok" else {"column", "status"}):
            return "invalid entry fields"
        if status == "ok" and not (isinstance(row["total"], str) and re.fullmatch(r"-?\d+(\.\d+)?", row["total"])):
            return "a total is a plain number, as text"
        if (row["column"] in header) == (status == "missing"):
            return "a column is missing exactly when the header does not have it"
    return None


if __name__ == "__main__":
    try:
        issue = problem(json.load(sys.stdin).get("artifact"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        issue = "could not read the request, the table or the artifact"
    print(json.dumps({"holds": issue is None, "problems": [issue] if issue else []}))
    sys.exit(1 if issue else 0)
