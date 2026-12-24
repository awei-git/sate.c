import csv
import json
import os
import re
import sys

NUMBER = re.compile(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?")


def emit(obj, code):
    print(json.dumps(obj))
    sys.exit(code)


def main():
    if len(sys.argv) != 3:
        emit({"error": "usage"}, 2)
    path, column = sys.argv[1], sys.argv[2]
    if not os.path.isfile(path):
        emit({"error": "missing", "what": path}, 2)
    with open(path, encoding="utf-8-sig", newline="") as f:
        records = list(csv.reader(f))
    header = records[0] if records else []
    if column not in header:
        emit({"error": "no column", "what": column}, 2)
    index = header.index(column)
    rows = [r for r in records[1:] if r]
    values = []
    for r in rows:
        cell = r[index] if index < len(r) else ""
        stripped = cell.strip(" ")
        if stripped == "":
            continue
        if not NUMBER.fullmatch(stripped):
            emit({"error": "not a number", "what": cell}, 2)
        text = stripped.replace(",", "")
        scale = len(text.split(".")[1]) if "." in text else 0
        values.append((int(text.replace(".", "")), scale))
    scale = max((s for _, s in values), default=0)
    total = sum(v * 10 ** (scale - s) for v, s in values)
    if scale == 0:
        text = str(total)
    else:
        sign = "-" if total < 0 else ""
        digits = str(abs(total)).rjust(scale + 1, "0")
        text = f"{sign}{digits[:-scale]}.{digits[-scale:]}"
    emit({"path": path, "column": column, "rows": len(rows), "sum": text}, 0)


main()
