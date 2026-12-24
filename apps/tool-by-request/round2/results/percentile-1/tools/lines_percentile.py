import decimal
import json
import math
import os
import re
import stat
import sys
from fractions import Fraction


class Num(str):
    pass


SKIP = object()


def fail(obj, code=2):
    print(json.dumps(obj))
    sys.exit(code)


def usage():
    fail({"error": "usage"})


def reject_constant(name):
    raise ValueError(name)


def lookup(obj, parts):
    cur = obj
    for part in parts:
        if not isinstance(cur, dict) or cur.get(part) is None:
            return SKIP
        cur = cur[part]
    return cur


def main():
    if len(sys.argv) != 4:
        usage()
    path, field, p_text = sys.argv[1:]
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", p_text):
        usage()
    p = Fraction(p_text)
    if not 0 < p <= 100:
        usage()

    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            raise OSError
        f = open(path, "rb")
    except OSError:
        fail({"error": "missing", "what": path})

    parts = field.split(".")
    values = []
    skipped = 0
    with f:
        for number, raw in enumerate(f, 1):
            if raw.endswith(b"\n"):
                raw = raw[:-1]
            if raw.endswith(b"\r"):
                raw = raw[:-1]
            if raw.strip(b" ") == b"":
                continue
            try:
                obj = json.loads(
                    raw.decode("utf-8"),
                    parse_float=Num,
                    parse_int=Num,
                    parse_constant=reject_constant,
                )
            except (ValueError, RecursionError):
                obj = None
            if not isinstance(obj, dict):
                fail({"error": "not an object", "what": number})
            found = lookup(obj, parts)
            if found is SKIP:
                skipped += 1
            elif isinstance(found, Num):
                values.append((decimal.Decimal(str(found)), str(found)))
            else:
                fail({"error": "not a number", "what": number})

    if values:
        ordered = sorted(values, key=lambda v: v[0])
        k = math.ceil(p * len(values) / 100)
        target = ordered[k - 1][0]
        value = next(text for number, text in ordered if number == target)
    else:
        value = None
    print(json.dumps({"count": len(values), "skipped": skipped, "value": value}))


main()
