import json
import os
import re
import sys

CORE = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
)
OPS = ("<=", ">=", "^", "~", ">", "<", "=")
RELEASE = (1, ())


def parse_core(text):
    match = CORE.fullmatch(text)
    if match is None:
        return None
    major, minor, patch, pre, build = match.groups()
    pre_ids = None
    if pre is not None:
        pre_ids = pre.split(".")
        for ident in pre_ids:
            if ident.isdigit() and ident[0] == "0" and len(ident) > 1:
                return None
    return (int(major), int(minor), int(patch)), pre_ids, build


def identifier(ident):
    if ident.isdigit():
        return (0, int(ident), "")
    return (1, 0, ident)


def precedence(mmp, pre_ids):
    if pre_ids is None:
        return mmp + (RELEASE,)
    return mmp + ((0, tuple(identifier(i) for i in pre_ids)),)


def parse_range(text):
    alternatives = []
    for part in text.split("||"):
        tokens = part.split()
        if not tokens:
            return None
        conditions = []
        for token in tokens:
            op = next((o for o in OPS if token.startswith(o)), "")
            core = parse_core(token[len(op):])
            if core is None or core[2] is not None:
                return None
            conditions.append((op, core))
        alternatives.append(conditions)
    return alternatives


def satisfies(op, core, key):
    mmp, pre_ids, _ = core
    bound = precedence(mmp, pre_ids)
    if op in ("", "="):
        return key == bound
    if op == ">":
        return key > bound
    if op == ">=":
        return key >= bound
    if op == "<":
        return key < bound
    if op == "<=":
        return key <= bound
    if op == "~":
        upper = (mmp[0], mmp[1] + 1, 0)
    elif mmp[0] > 0:
        upper = (mmp[0] + 1, 0, 0)
    elif mmp[1] > 0:
        upper = (0, mmp[1] + 1, 0)
    else:
        upper = (0, 0, mmp[2] + 1)
    return bound <= key < upper + (RELEASE,)


def fits(alternatives, mmp, pre_ids, key):
    for conditions in alternatives:
        if pre_ids is not None and not any(
            core[1] is not None and core[0] == mmp for _, core in conditions
        ):
            continue
        if all(satisfies(op, core, key) for op, core in conditions):
            return True
    return False


def fail(obj, code):
    print(json.dumps(obj))
    sys.exit(code)


def main(argv):
    if len(argv) != 2:
        fail({"error": "usage"}, 2)
    path, range_text = argv
    alternatives = parse_range(range_text)
    if alternatives is None:
        fail({"error": "bad range", "what": range_text}, 2)
    if not os.path.isfile(path):
        fail({"error": "missing", "what": path}, 2)
    with open(path, encoding="utf-8", newline="") as handle:
        lines = handle.read().split("\n")
    best = None
    best_key = None
    fitting = 0
    for raw in lines:
        line = raw.strip(" \t\r")
        body = line[1:] if line.startswith("v") else line
        core = parse_core(body)
        if core is None:
            continue
        mmp, pre_ids, _ = core
        key = precedence(mmp, pre_ids)
        if not fits(alternatives, mmp, pre_ids, key):
            continue
        fitting += 1
        if best_key is None or key > best_key:
            best, best_key = line, key
    print(json.dumps({"version": best, "fitting": fitting}))


main(sys.argv[1:])
