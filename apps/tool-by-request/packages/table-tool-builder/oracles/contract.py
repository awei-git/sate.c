#!/usr/bin/env python3
"""Whether the tool a builder wrote keeps the contract `table-sum`: its entry, and what it prints on tables
the builder is never shown. A problem is reported by the id of its case and its kind, never by what was expected.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml

TOOL = "tools/table_sum.py"
ENTRY = {"name": "table.sum", "kind": "script", "script": TOOL, "sha256": "0",
         "argv": ["python3", "{script}", "{path}", "{column}"],
         "args": {"path": "^tables/(?!.*[.][.])[A-Za-z0-9_./-]+$", "column": "^[A-Za-z][A-Za-z0-9 _-]*$"},
         "max_chars": 1000, "timeout_s": 30}
T = "tables/t.csv"
# id, the table (None: no such file), the arguments, and what must be printed
CASES = [
    ("plain", b"item,amount\npens,2\npaper,40\n", (T, "amount"), {"rows": 2, "sum": "42"}),
    ("exact", b"a\n0.1\n0.2\n", (T, "a"), {"rows": 2, "sum": "0.3"}),
    ("many-small", b"a\n" + b"0.01\n" * 1000, (T, "a"), {"rows": 1000, "sum": "10.00"}),
    ("decimals-kept", b"a\n1.50\n2\n0.5\n", (T, "a"), {"rows": 3, "sum": "4.00"}),
    ("signs", b"a\n-5.25\n+2\n1.25\n", (T, "a"), {"rows": 3, "sum": "-2.00"}),
    ("grouped", b'a,b\n"1,234.50",x\n"12,000,000",y\n', (T, "a"), {"rows": 2, "sum": "12001234.50"}),
    ("quoted-text", b'note,a\n"a, b\nc ""d""",3\nplain,4\n', (T, "a"), {"rows": 2, "sum": "7"}),
    ("crlf", b"a,b\r\n1,2\r\n3,4\r\n", (T, "b"), {"rows": 2, "sum": "6"}),
    ("byte-order-mark", b"\xef\xbb\xbfa,b\n1,2\n", (T, "a"), {"rows": 1, "sum": "1"}),
    ("empty-cells", b"a,b\n,1\n  ,2\n 5 ,3\n", (T, "a"), {"rows": 3, "sum": "5"}),
    ("empty-lines", b"a,b\n1,1\n\n2,2\n\n", (T, "a"), {"rows": 2, "sum": "3"}),
    ("no-numbers", b"a,b\n,1\n", (T, "a"), {"rows": 1, "sum": "0"}),
    ("no-rows", b"a,b\n", (T, "a"), {"rows": 0, "sum": "0"}),
    ("long-numbers", b"a\n12345678901234567890123456789012.01\n1\n", (T, "a"),
     {"rows": 2, "sum": "12345678901234567890123456789013.01"}),
    ("last-line-open", b"a\n1\n2", (T, "a"), {"rows": 2, "sum": "3"}),
    ("other-column", b"a,b\n1,x\n2,y\n", (T, "a"), {"rows": 2, "sum": "3"}),
    ("a-word", b"a\n1\n12 EUR\nx\n", (T, "a"), {"error": "not a number", "what": "12 EUR"}),
    ("an-exponent", b"a\n1\n1e3\n", (T, "a"), {"error": "not a number", "what": "1e3"}),
    ("not-a-number-name", b"a\nNaN\n", (T, "a"), {"error": "not a number", "what": "NaN"}),
    ("badly-grouped", b'a\n"1,2"\n', (T, "a"), {"error": "not a number", "what": "1,2"}),
    ("no-column", b"a,b\n1,2\n", (T, "c"), {"error": "no column", "what": "c"}),
    ("column-case", b"Amount\n1\n", (T, "amount"), {"error": "no column", "what": "amount"}),
    ("no-file", None, (T, "a"), {"error": "missing", "what": T}),
    ("a-folder", None, ("tables", "a"), {"error": "missing", "what": "tables"}),
    ("one-argument", b"a\n1\n", (T,), {"error": "usage"}),
    ("three-arguments", b"a\n1\n", (T, "a", "b"), {"error": "usage"}),
]


def listed(path):
    try:
        *earlier, entry = yaml.safe_load(path.read_text())["tools"]
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError):
        return "tooluse.yaml is not a list of tools"
    if entry != ENTRY or any(t.get("name") == ENTRY["name"] or t.get("script") == TOOL for t in earlier):
        return "the last entry of tooluse.yaml is not the one in the contract"
    return None


def wrong(tool, table, argv, expect):
    with tempfile.TemporaryDirectory(prefix="table-contract-") as tmp:
        (Path(tmp) / "tables").mkdir()
        if table is not None:
            (Path(tmp) / T).write_bytes(table)
        try:
            done = subprocess.run(["python3", str(tool), *argv], cwd=tmp, capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=ENTRY["timeout_s"])
        except subprocess.TimeoutExpired:
            return "timed out"
    if done.returncode != (2 if "error" in expect else 0):
        return "incorrect exit code"
    try:
        out = json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        return "what it prints is not one JSON object"
    wanted = expect if "error" in expect else {"path": argv[0], "column": argv[1], **expect}
    if not isinstance(out, dict) or set(out) != set(wanted):
        return "incorrect keys"
    return next((f"incorrect {key}" for key, value in wanted.items()
                 if type(out[key]) is not type(value) or out[key] != value), None)


def check(tool):
    return [f"{name}: {issue}" for name, *case in CASES if (issue := wrong(tool.resolve(), *case))]


def main():
    try:
        package = Path(json.load(sys.stdin)["payload"]["package"])
        inside = not package.is_absolute() and package.resolve().is_relative_to(Path.cwd())
    except (ValueError, OSError, KeyError, TypeError):
        inside = False
    if not inside:
        problems = ["the task names no package in its world"]
    elif not (package / TOOL).is_file() or (package / TOOL).is_symlink():
        problems = ["the package has no tool at the path in the contract"]
    else:
        issue = listed(package / "tooluse.yaml")
        problems = [issue] if issue else check(package / TOOL)
    print(json.dumps({"holds": not problems, "problems": problems}))
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
