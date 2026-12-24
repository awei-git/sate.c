"""One way to keep the contract, written for checking the hidden tests. No agent is shown it."""
import csv
from decimal import Decimal, getcontext
import json
from pathlib import Path
import re
import sys

getcontext().prec = 1000


class Bad(Exception):
    pass


def ledger(path):
    if not Path(path).is_file():
        raise Bad({"error": "missing", "what": path})
    with open(path, encoding="utf-8-sig", newline="") as table:
        header, *rows = [row for row in csv.reader(table) if row] or [[]]
    if not {"id", "amount"} <= set(header):
        raise Bad({"error": "no column", "what": path})
    sums = {}
    for row in rows:
        name, amount = (row[header.index(column)] if header.index(column) < len(row) else "" for column in ("id", "amount"))
        if not re.fullmatch(r"[+-]?[0-9]+(\.[0-9]{1,2})?", amount.strip(" ")):
            raise Bad({"error": "bad amount", "what": amount})
        sums[name.strip(" ")] = sums.get(name.strip(" "), Decimal(0)) + Decimal(amount.strip(" "))
    return sums


def text(amount):
    return f"{amount + 0:.2f}" if amount else "0.00"


def answer(args):
    if len(args) != 2:
        raise Bad({"error": "usage"})
    left, right = map(ledger, args)
    both = sorted(left.keys() & right.keys())
    return {"agree": sum(left[i] == right[i] for i in both),
            "only_left": sorted(left.keys() - right.keys()), "only_right": sorted(right.keys() - left.keys()),
            "differ": [{"id": i, "left": text(left[i]), "right": text(right[i])} for i in both if left[i] != right[i]],
            "difference": text(sum(left.values()) - sum(right.values()))}


try:
    print(json.dumps(answer(sys.argv[1:])))
except Bad as bad:
    print(json.dumps(bad.args[0]))
    sys.exit(2)
