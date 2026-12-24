"""One way to keep the contract, written for checking the hidden tests. No agent is shown it."""
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import sys


class Bad(Exception):
    pass


class Number(str):
    pass


def no_constant(name):
    raise ValueError(name)


def answer(args):
    if len(args) != 3 or not re.fullmatch(r"[0-9]+(\.[0-9]+)?", args[2]) or not 0 < Fraction(args[2]) <= 100:
        raise Bad({"error": "usage"})
    path, field, p = args
    if not Path(path).is_file():
        raise Bad({"error": "missing", "what": path})
    taken, skipped = [], 0
    for number, line in enumerate(Path(path).read_bytes().decode().split("\n"), 1):
        if not line.strip(" \r"):
            continue
        try:
            value = json.loads(line, parse_int=Number, parse_float=Number, parse_constant=no_constant)
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise Bad({"error": "not an object", "what": number})
        for name in field.split("."):
            value = value.get(name) if isinstance(value, dict) else None
        if value is None:
            skipped += 1
        elif isinstance(value, Number):
            taken.append(value)
        else:
            raise Bad({"error": "not a number", "what": number})
    taken.sort(key=Fraction)
    place = math.ceil(Fraction(p) / 100 * len(taken))
    value = taken[place - 1] if taken else None
    if taken:
        value = next(v for v in taken if Fraction(v) == Fraction(value))
    return {"count": len(taken), "skipped": skipped, "value": value}


try:
    print(json.dumps(answer(sys.argv[1:])))
except Bad as bad:
    print(json.dumps(bad.args[0]))
    sys.exit(2)
