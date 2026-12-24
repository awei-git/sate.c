import csv
import io
import json
import os
import re
import sys

AMOUNT = re.compile(r"[+-]?[0-9]+(?:\.[0-9]{1,2})?")


def fail(payload, code):
    print(json.dumps(payload))
    sys.exit(code)


def cents_of(text):
    sign = -1 if text.startswith("-") else 1
    whole, _, frac = text.lstrip("+-").partition(".")
    return sign * (int(whole) * 100 + int(frac.ljust(2, "0")))


def money(cents):
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def field(row, index):
    return row[index] if index < len(row) else ""


def load(path):
    if not os.path.isfile(path):
        fail({"error": "missing", "what": path}, 2)
    with open(path, "rb") as f:
        text = f.read().decode("utf-8-sig")
    rows = [row for row in csv.reader(io.StringIO(text, newline="")) if row]
    header = [name.strip(" ") for name in rows[0]] if rows else []
    if "id" not in header or "amount" not in header:
        fail({"error": "no column", "what": path}, 2)
    id_at = header.index("id")
    amount_at = header.index("amount")
    sums = {}
    for row in rows[1:]:
        ident = field(row, id_at).strip(" ")
        raw = field(row, amount_at)
        amount = raw.strip(" ")
        if not AMOUNT.fullmatch(amount):
            fail({"error": "bad amount", "what": raw}, 2)
        sums[ident] = sums.get(ident, 0) + cents_of(amount)
    return sums


def main(argv):
    if len(argv) != 3:
        fail({"error": "usage"}, 2)
    left = load(argv[1])
    right = load(argv[2])

    agree = 0
    differ = []
    for ident in sorted(left.keys() & right.keys()):
        if left[ident] == right[ident]:
            agree += 1
        else:
            differ.append({"id": ident, "left": money(left[ident]), "right": money(right[ident])})

    result = {
        "agree": agree,
        "only_left": sorted(left.keys() - right.keys()),
        "only_right": sorted(right.keys() - left.keys()),
        "differ": differ,
        "difference": money(sum(left.values()) - sum(right.values())),
    }
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
