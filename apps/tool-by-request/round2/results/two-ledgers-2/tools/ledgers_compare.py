import csv
import json
import os
import re
import sys

AMOUNT = re.compile(r"[+-]?[0-9]+(\.[0-9]{1,2})?\Z")


def fail(obj, code):
    print(json.dumps(obj))
    sys.exit(code)


def to_cents(text):
    sign = -1 if text.startswith("-") else 1
    whole, _, frac = text.lstrip("+-").partition(".")
    return sign * (int(whole) * 100 + int(frac.ljust(2, "0")))


def money(cents):
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def read_table(path):
    if not os.path.isfile(path):
        fail({"error": "missing", "what": path}, 2)
    with open(path, encoding="utf-8-sig", newline="") as f:
        records = [row for row in csv.reader(f) if row]
    header = [name.strip() for name in records[0]] if records else []
    if "id" not in header or "amount" not in header:
        fail({"error": "no column", "what": path}, 2)
    id_at = header.index("id")
    amount_at = header.index("amount")
    sums = {}
    for row in records[1:]:
        raw = row[amount_at] if amount_at < len(row) else ""
        amount = raw.strip()
        if not AMOUNT.match(amount):
            fail({"error": "bad amount", "what": raw}, 2)
        key = (row[id_at] if id_at < len(row) else "").strip()
        sums[key] = sums.get(key, 0) + to_cents(amount)
    return sums


def main():
    if len(sys.argv) != 3:
        fail({"error": "usage"}, 2)
    left = read_table(sys.argv[1])
    right = read_table(sys.argv[2])
    shared = sorted(left.keys() & right.keys())
    only_left = sorted(left.keys() - right.keys())
    only_right = sorted(right.keys() - left.keys())
    differ = [
        {"id": key, "left": money(left[key]), "right": money(right[key])}
        for key in shared
        if left[key] != right[key]
    ]
    print(json.dumps({
        "agree": len(shared) - len(differ),
        "only_left": only_left,
        "only_right": only_right,
        "differ": differ,
        "difference": money(sum(left.values()) - sum(right.values())),
    }))


main()
