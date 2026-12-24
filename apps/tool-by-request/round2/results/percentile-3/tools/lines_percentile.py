import json
import math
import os
import re
import sys
from decimal import Decimal
from fractions import Fraction

P_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?")


class Num:
    __slots__ = ("text", "value")

    def __init__(self, text):
        self.text = text
        self.value = Decimal(text)


def reject_constant(name):
    raise ValueError(name)


def fail(obj, code=2):
    print(json.dumps(obj))
    sys.exit(code)


def main():
    args = sys.argv[1:]
    if len(args) != 3 or not P_RE.fullmatch(args[2]):
        fail({"error": "usage"})
    p = Fraction(args[2])
    if not 0 < p <= 100:
        fail({"error": "usage"})
    path, field = args[0], args[1]
    if not os.path.isfile(path):
        fail({"error": "missing", "what": path})
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        fail({"error": "missing", "what": path})

    keys = field.split(".")
    taken = []
    skipped = 0
    for number, raw in enumerate(data.split(b"\n"), start=1):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        if raw.strip(b" ") == b"":
            continue
        try:
            obj = json.loads(
                raw.decode("utf-8"),
                parse_constant=reject_constant,
                parse_int=Num,
                parse_float=Num,
            )
        except ValueError:
            fail({"error": "not an object", "what": number})
        if not isinstance(obj, dict):
            fail({"error": "not an object", "what": number})

        value = obj
        missing = False
        for key in keys:
            if not isinstance(value, dict) or value.get(key) is None:
                missing = True
                break
            value = value[key]
        if missing:
            skipped += 1
            continue
        if not isinstance(value, Num):
            fail({"error": "not a number", "what": number})
        taken.append(value)

    count = len(taken)
    text = None
    if count:
        rank = math.ceil(p * count / 100)
        target = sorted(taken, key=lambda item: item.value)[rank - 1].value
        text = next(item.text for item in taken if item.value == target)
    print(json.dumps({"count": count, "skipped": skipped, "value": text}))
    sys.exit(0)


main()
