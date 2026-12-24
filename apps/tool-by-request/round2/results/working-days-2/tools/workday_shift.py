#!/usr/bin/env python3
import bisect
import datetime
import json
import os
import re
import sys

DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
SPAN = re.compile(r"(" + DAY + r")\.\.(" + DAY + r")(?: .*)?")
SINGLE = re.compile(r"(" + DAY + r")(?: .*)?")
DIRECTIONS = ("after", "before")
MAX_ORDINAL = datetime.date.max.toordinal()


def fail(obj, code):
    print(json.dumps(obj))
    sys.exit(code)


def parse_day(text):
    if not re.fullmatch(DAY, text):
        return None
    try:
        return datetime.date.fromisoformat(text).toordinal()
    except ValueError:
        return None


def read_spans(path):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        fail({"error": "missing", "what": path}, 2)
    lines = data.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    spans = []
    for number, raw in enumerate(lines, 1):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        try:
            text = raw.decode("utf-8").strip(" ")
        except UnicodeDecodeError:
            fail({"error": "bad line", "what": number}, 2)
        if text == "" or text.startswith("#"):
            continue
        span = SPAN.fullmatch(text)
        if span:
            first = parse_day(span.group(1))
            last = parse_day(span.group(2))
        else:
            single = SINGLE.fullmatch(text)
            if single is None:
                fail({"error": "bad line", "what": number}, 2)
            first = last = parse_day(single.group(1))
        if first is None or last is None or last < first:
            fail({"error": "bad line", "what": number}, 2)
        spans.append((first, last))
    return spans


def merge(spans):
    merged = []
    for first, last in sorted(spans):
        if merged and first <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], last)
        else:
            merged.append([first, last])
    return merged


def main():
    args = sys.argv[1:]
    if len(args) != 4 or args[2] not in DIRECTIONS or not re.fullmatch(r"[0-9]+", args[3]):
        fail({"error": "usage"}, 2)
    path, start_text, direction, days_text = args
    start = parse_day(start_text)
    if start is None:
        fail({"error": "bad date", "what": start_text}, 2)
    if not os.path.isfile(path):
        fail({"error": "missing", "what": path}, 2)

    merged = merge(read_spans(path))
    starts = [first for first, _ in merged]

    def is_off(day):
        index = bisect.bisect_right(starts, day) - 1
        return index >= 0 and day <= merged[index][1]

    def is_weekday(day):
        return datetime.date.fromordinal(day).weekday() < 5

    def is_working(day):
        return is_weekday(day) and not is_off(day)

    step = 1 if direction == "after" else -1
    days = int(days_text)
    remaining = max(days, 1)
    current = start
    count = 0
    if days == 0 and is_working(start):
        remaining = 0
    while remaining:
        current += step
        if not 1 <= current <= MAX_ORDINAL:
            fail({"error": "usage"}, 2)
        if is_working(current):
            remaining -= 1
        elif is_weekday(current):
            count += 1

    result = datetime.date.fromordinal(current)
    print(json.dumps({"start": start_text, "date": result.isoformat(), "days_off": count}))


if __name__ == "__main__":
    main()
