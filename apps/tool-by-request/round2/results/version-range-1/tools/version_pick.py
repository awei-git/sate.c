import json
import os
import re
import sys

NUM = r"(?:0|[1-9][0-9]*)"
ID = r"[0-9A-Za-z-]+"
PRE_ID = r"(?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
CORE = rf"(?P<core>{NUM}\.{NUM}\.{NUM})"
PRE = rf"(?:-(?P<pre>{PRE_ID}(?:\.{PRE_ID})*))?"
BUILD = rf"(?:\+{ID}(?:\.{ID})*)?"
VERSION_RE = re.compile(CORE + PRE + BUILD)
RANGE_VERSION_RE = re.compile(CORE + PRE)
OPS = (">=", "<=", ">", "<", "=", "^", "~")


def parse(text, regex):
    m = regex.fullmatch(text)
    if m is None:
        return None
    major, minor, patch = map(int, m.group("core").split("."))
    pre = m.group("pre")
    return (major, minor, patch, pre.split(".") if pre is not None else None)


def key(v):
    major, minor, patch, pre = v
    if pre is None:
        return (major, minor, patch, 1)
    return (
        major,
        minor,
        patch,
        0,
        tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre),
    )


def ceiling(v):
    major, minor, patch, _ = v
    if major:
        return (major + 1, 0, 0, 1)
    if minor:
        return (0, minor + 1, 0, 1)
    return (0, 0, patch + 1, 1)


def holds(v, op, c):
    kv, kc = key(v), key(c)
    if op in ("", "="):
        return kv == kc
    if op == ">":
        return kv > kc
    if op == ">=":
        return kv >= kc
    if op == "<":
        return kv < kc
    if op == "<=":
        return kv <= kc
    if op == "^":
        return kc <= kv < ceiling(c)
    return kc <= kv < (c[0], c[1] + 1, 0, 1)


def fits(v, alt):
    if not all(holds(v, op, c) for op, c in alt):
        return False
    return v[3] is None or any(c[3] is not None and c[:3] == v[:3] for _, c in alt)


def parse_condition(text):
    op = next((o for o in OPS if text.startswith(o)), "")
    c = parse(text[len(op):], RANGE_VERSION_RE)
    return None if c is None else (op, c)


def parse_range(text):
    alts = []
    for part in text.split("||"):
        tokens = [t for t in part.split(" ") if t]
        if not tokens:
            return None
        alt = []
        for t in tokens:
            cond = parse_condition(t)
            if cond is None:
                return None
            alt.append(cond)
        alts.append(alt)
    return alts


def read(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def emit(obj, code):
    print(json.dumps(obj))
    return code


def main(args):
    if len(args) != 2:
        return emit({"error": "usage"}, 2)
    path, text = args
    alts = parse_range(text)
    if alts is None:
        return emit({"error": "bad range", "what": text}, 2)
    data = read(path)
    if data is None:
        return emit({"error": "missing", "what": path}, 2)
    best = None
    fitting = 0
    for raw in data.decode("utf-8-sig", errors="replace").split("\n"):
        s = raw.strip(" \r")
        v = parse(s[1:] if s.startswith("v") else s, VERSION_RE)
        if v is None or not any(fits(v, alt) for alt in alts):
            continue
        fitting += 1
        k = key(v)
        if best is None or k > best[0]:
            best = (k, s)
    return emit({"version": best[1] if best else None, "fitting": fitting}, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
