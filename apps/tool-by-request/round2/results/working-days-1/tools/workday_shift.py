import bisect
import datetime as dt
import json
import os
import re
import sys

DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
LINE = re.compile("(" + DATE + r")(?:\.\.(" + DATE + r"))?(?: .*)?")


def fail(obj, code):
    print(json.dumps(obj))
    sys.exit(code)


def parse_date(text):
    if not re.fullmatch(DATE, text):
        return None
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        return None


def read_days_off(path):
    with open(path, "rb") as f:
        data = f.read()
    ranges = []
    for number, raw in enumerate(data.split(b"\n"), 1):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        raw = raw.strip(b" ")
        try:
            line = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None, None, number
        if line == "" or line.startswith("#"):
            continue
        m = LINE.fullmatch(line)
        first = parse_date(m.group(1)) if m else None
        if first is None:
            return None, None, number
        last = first
        if m.group(2) is not None:
            last = parse_date(m.group(2))
            if last is None or last < first:
                return None, None, number
        ranges.append((first.toordinal(), last.toordinal()))
    ranges.sort()
    starts, ends = [], []
    for a, b in ranges:
        if starts and a <= ends[-1] + 1:
            ends[-1] = max(ends[-1], b)
        else:
            starts.append(a)
            ends.append(b)
    return starts, ends, None


def is_off(ordinal, starts, ends):
    i = bisect.bisect_right(starts, ordinal) - 1
    return i >= 0 and ordinal <= ends[i]


def is_working(day, starts, ends):
    return day.weekday() < 5 and not is_off(day.toordinal(), starts, ends)


def main(argv):
    if len(argv) != 4:
        fail({"error": "usage"}, 2)
    path, start_text, direction, days_text = argv
    if direction not in ("after", "before") or not re.fullmatch(r"[0-9]+", days_text):
        fail({"error": "usage"}, 2)
    start = parse_date(start_text)
    if start is None:
        fail({"error": "bad date", "what": start_text}, 2)
    if not os.path.isfile(path):
        fail({"error": "missing", "what": path}, 2)
    starts, ends, bad = read_days_off(path)
    if bad is not None:
        fail({"error": "bad line", "what": bad}, 2)

    step = dt.timedelta(days=1 if direction == "after" else -1)
    days = int(days_text)
    cur = start
    if days == 0:
        while not is_working(cur, starts, ends):
            cur += step
    else:
        left = days
        while left:
            cur += step
            if is_working(cur, starts, ends):
                left -= 1

    lo, hi = sorted((start, cur))
    days_off = 0
    d = lo + dt.timedelta(days=1)
    while d < hi:
        if d.weekday() < 5 and is_off(d.toordinal(), starts, ends):
            days_off += 1
        d += dt.timedelta(days=1)

    print(json.dumps({"start": start_text, "date": cur.isoformat(), "days_off": days_off}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
