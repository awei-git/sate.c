import json
import math
import os
import re
import sys
from decimal import Decimal
from fractions import Fraction


class Num:
    __slots__ = ("text", "value")

    def __init__(self, text):
        self.text = text
        self.value = Decimal(text)


def reject_constant(name):
    raise ValueError(name)


def out(obj, code):
    print(json.dumps(obj))
    sys.exit(code)


def main():
    args = sys.argv[1:]
    if len(args) != 3 or not re.fullmatch(r"[0-9]+(\.[0-9]+)?", args[2]):
        out({"error": "usage"}, 2)
    path, field, p_text = args
    p = Fraction(p_text)
    if not 0 < p <= 100:
        out({"error": "usage"}, 2)

    if not os.path.isfile(path):
        out({"error": "missing", "what": path}, 2)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        out({"error": "missing", "what": path}, 2)

    keys = field.split(".")
    values = []
    first_text = {}
    skipped = 0
    for number, raw in enumerate(data.split(b"\n"), start=1):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        if raw.strip(b" ") == b"":
            continue
        try:
            obj = json.loads(
                raw.decode("utf-8"),
                parse_int=Num,
                parse_float=Num,
                parse_constant=reject_constant,
            )
        except (ValueError, RecursionError):
            out({"error": "not an object", "what": number}, 2)
        if not isinstance(obj, dict):
            out({"error": "not an object", "what": number}, 2)

        cur = obj
        for key in keys:
            cur = cur.get(key) if isinstance(cur, dict) else None
        if cur is None:
            skipped += 1
        elif isinstance(cur, Num):
            values.append(cur.value)
            first_text.setdefault(cur.value, cur.text)
        else:
            out({"error": "not a number", "what": number}, 2)

    n = len(values)
    if n == 0:
        out({"count": 0, "skipped": skipped, "value": None}, 0)
    rank = math.ceil(p * n / 100)
    chosen = sorted(values)[rank - 1]
    out({"count": n, "skipped": skipped, "value": first_text[chosen]}, 0)


if __name__ == "__main__":
    main()
