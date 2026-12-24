import json
import os
import re
import sys

NUM = r"(?:0|[1-9][0-9]*)"
PRE_PART = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
BUILD_PART = r"[0-9A-Za-z-]+"
CORE = rf"(?P<major>{NUM})\.(?P<minor>{NUM})\.(?P<patch>{NUM})"
PRE = rf"-(?P<pre>{PRE_PART}(?:\.{PRE_PART})*)"
BUILD = rf"\+(?P<build>{BUILD_PART}(?:\.{BUILD_PART})*)"
VERSION = re.compile(rf"{CORE}(?:{PRE})?(?:{BUILD})?")
CONDITION = re.compile(rf"(?P<op>>=|<=|>|<|\^|~|=)?{CORE}(?:{PRE})?")


def version_key(major, minor, patch, pre):
    if pre is None:
        return (major, minor, patch, 1, ())
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return (major, minor, patch, 0, parts)


def parse_range(text):
    alternatives = []
    for alt in text.split("||"):
        alt = alt.strip(" ")
        if not alt:
            return None
        conditions = []
        for token in re.split(" +", alt):
            m = CONDITION.fullmatch(token)
            if m is None:
                return None
            major, minor, patch = int(m["major"]), int(m["minor"]), int(m["patch"])
            conditions.append((
                m["op"] or "=",
                version_key(major, minor, patch, m["pre"]),
                (major, minor, patch),
                m["pre"] is not None,
            ))
        alternatives.append(conditions)
    return alternatives


def bound(op, core):
    major, minor, patch = core
    if op == "~":
        return (major, minor + 1, 0)
    if major:
        return (major + 1, 0, 0)
    if minor:
        return (0, minor + 1, 0)
    return (0, 0, patch + 1)


def holds(op, key, core, vkey):
    if op == "=":
        return vkey == key
    if op == ">":
        return vkey > key
    if op == ">=":
        return vkey >= key
    if op == "<":
        return vkey < key
    if op == "<=":
        return vkey <= key
    return vkey >= key and vkey < version_key(*bound(op, core), None)


def fits(vkey, vcore, vhas_pre, alternatives):
    for conditions in alternatives:
        if vhas_pre and not any(has_pre and c == vcore for _, _, c, has_pre in conditions):
            continue
        if all(holds(op, key, c, vkey) for op, key, c, _ in conditions):
            return True
    return False


def parse_line(line):
    shown = line.strip(" \t\r")
    body = shown[1:] if shown.startswith("v") else shown
    m = VERSION.fullmatch(body)
    if m is None:
        return None
    major, minor, patch = int(m["major"]), int(m["minor"]), int(m["patch"])
    pre = m["pre"]
    return shown, version_key(major, minor, patch, pre), (major, minor, patch), pre is not None


def emit(obj, code):
    print(json.dumps(obj))
    return code


def main(args):
    if len(args) != 2:
        return emit({"error": "usage"}, 2)
    path, text = args
    alternatives = parse_range(text)
    if alternatives is None:
        return emit({"error": "bad range", "what": text}, 2)
    if not os.path.isfile(path):
        return emit({"error": "missing", "what": path}, 2)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return emit({"error": "missing", "what": path}, 2)

    best = None
    best_key = None
    fitting = 0
    for line in data.decode("utf-8", errors="replace").split("\n"):
        parsed = parse_line(line)
        if parsed is None:
            continue
        shown, key, core, has_pre = parsed
        if not fits(key, core, has_pre, alternatives):
            continue
        fitting += 1
        if best_key is None or key > best_key:
            best, best_key = shown, key
    return emit({"version": best, "fitting": fitting}, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
