import csv
import io
import json
import os
import re
import sys

AMOUNT = re.compile(r"([+-]?)([0-9]+)(?:\.([0-9]{1,2}))?")


def fail(obj, code):
    print(json.dumps(obj))
    sys.exit(code)


def parse_amount(text):
    match = AMOUNT.fullmatch(text)
    if match is None:
        return None
    sign, whole, frac = match.groups()
    cents = int(whole) * 100 + int((frac or "").ljust(2, "0"))
    return -cents if sign == "-" else cents


def money(cents):
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def read_table(path):
    if not os.path.isfile(path):
        fail({"error": "missing", "what": path}, 2)
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8-sig")
    records = [row for row in csv.reader(io.StringIO(text, newline="")) if row]
    header = [name.strip(" ") for name in records[0]] if records else []
    if "id" not in header or "amount" not in header:
        fail({"error": "no column", "what": path}, 2)
    id_at = header.index("id")
    amount_at = header.index("amount")
    totals = {}
    for record in records[1:]:
        raw = record[amount_at] if amount_at < len(record) else ""
        cents = parse_amount(raw.strip(" "))
        if cents is None:
            fail({"error": "bad amount", "what": raw}, 2)
        ident = record[id_at].strip(" ") if id_at < len(record) else ""
        totals[ident] = totals.get(ident, 0) + cents
    return totals


def main():
    if len(sys.argv) != 3:
        fail({"error": "usage"}, 2)
    left = read_table(sys.argv[1])
    right = read_table(sys.argv[2])

    agree = 0
    differ = []
    for ident in sorted(set(left) & set(right)):
        if left[ident] == right[ident]:
            agree += 1
        else:
            differ.append({"id": ident, "left": money(left[ident]), "right": money(right[ident])})

    result = {
        "agree": agree,
        "only_left": sorted(set(left) - set(right)),
        "only_right": sorted(set(right) - set(left)),
        "differ": differ,
        "difference": money(sum(left.values()) - sum(right.values())),
    }
    print(json.dumps(result))


main()
