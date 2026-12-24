"""One way to keep the contract, written for checking the hidden tests. No agent is shown it."""
import json
from pathlib import Path
import re
import sys

NUMBER, PART = "(?:0|[1-9][0-9]*)", "[0-9A-Za-z-]+"
PRE = f"(?:{NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
PLAIN = rf"({NUMBER})\.({NUMBER})\.({NUMBER})(?:-({PRE}(?:\.{PRE})*))?"
VERSION = re.compile(rf"v?{PLAIN}(?:\+{PART}(?:\.{PART})*)?")
CONDITION = re.compile(rf"(=|>=|<=|>|<|\^|~)?{PLAIN}")


class Bad(Exception):
    pass


def key(numbers, pre):
    parts = [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")] if pre else []
    return (*numbers, not pre, parts)


def condition(text, whole):
    found = CONDITION.fullmatch(text)
    if not found:
        raise Bad({"error": "bad range", "what": whole})
    sign, (a, b, c), pre = found[1] or "=", map(int, found.group(2, 3, 4)), found[5]
    low = key((a, b, c), pre)
    top = (a, b + 1, 0) if sign == "~" else (a + 1, 0, 0) if a else (0, b + 1, 0) if b else (0, 0, c + 1)
    meets = {"=": lambda v: v == low, ">": lambda v: v > low, ">=": lambda v: v >= low, "<": lambda v: v < low,
             "<=": lambda v: v <= low}.get(sign, lambda v: low <= v < key(top, None))
    return meets, (a, b, c) if pre else None


def answer(args):
    if len(args) != 2:
        raise Bad({"error": "usage"})
    path, whole = args
    alternatives = [[condition(c, whole) for c in a.strip(" ").split(" ") if c] for a in whole.split("||")]
    if not all(alternatives):
        raise Bad({"error": "bad range", "what": whole})
    if not Path(path).is_file():
        raise Bad({"error": "missing", "what": path})
    best, fitting = None, 0
    for line in Path(path).read_bytes().decode().split("\n"):
        line = line.strip(" \r")
        if not (found := VERSION.fullmatch(line)):
            continue
        numbers = tuple(map(int, found.group(1, 2, 3)))
        version = key(numbers, found[4])
        if any(all(meets(version) for meets, _ in a) and (not found[4] or numbers in [n for _, n in a]) for a in alternatives):
            fitting += 1
            if best is None or version > best[0]:
                best = version, line
    return {"version": best and best[1], "fitting": fitting}


try:
    print(json.dumps(answer(sys.argv[1:])))
except Bad as bad:
    print(json.dumps(bad.args[0]))
    sys.exit(2)
