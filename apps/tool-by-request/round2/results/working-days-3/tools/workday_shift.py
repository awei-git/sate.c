import bisect
import datetime
import json
import os
import re
import sys

DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
LINE = re.compile(r"(" + DATE + r")(?:\.\.(" + DATE + r"))?(?: .*)?")
LOW = datetime.date.min.toordinal()
HIGH = datetime.date.max.toordinal()


def emit(obj, code):
    print(json.dumps(obj))
    sys.exit(code)


def parse_date(text):
    if not re.fullmatch(DATE, text):
        return None
    year, month, day = (int(part) for part in text.split("-"))
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


def read_days_off(data):
    intervals = []
    lines = data.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    for number, raw in enumerate(lines, 1):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        try:
            text = raw.decode("utf-8").strip(" ")
        except UnicodeDecodeError:
            return None, number
        if text == "" or text.startswith("#"):
            continue
        match = LINE.fullmatch(text)
        if match is None:
            return None, number
        first = parse_date(match.group(1))
        last = first
        if match.group(2) is not None:
            last = parse_date(match.group(2))
        if first is None or last is None or last < first:
            return None, number
        intervals.append((first.toordinal(), last.toordinal()))
    return intervals, None


def main():
    args = sys.argv[1:]
    if len(args) != 4:
        emit({"error": "usage"}, 2)
    path, start_text, direction, days_text = args
    if direction not in ("after", "before") or not re.fullmatch("[0-9]+", days_text):
        emit({"error": "usage"}, 2)
    start = parse_date(start_text)
    if start is None:
        emit({"error": "bad date", "what": start_text}, 2)
    if not os.path.isfile(path):
        emit({"error": "missing", "what": path}, 2)
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        emit({"error": "missing", "what": path}, 2)
    intervals, bad = read_days_off(data)
    if bad is not None:
        emit({"error": "bad line", "what": bad}, 2)

    intervals.sort()
    merged = []
    for lo, hi in intervals:
        if merged and lo <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    starts = [lo for lo, _ in merged]
    ends = [hi for _, hi in merged]

    def off(day):
        i = bisect.bisect_right(starts, day) - 1
        return i >= 0 and ends[i] >= day

    def weekday(day):
        return datetime.date.fromordinal(day).weekday() < 5

    def working(day):
        return weekday(day) and not off(day)

    step = 1 if direction == "after" else -1

    def advance(day):
        if not LOW <= day + step <= HIGH:
            emit({"error": "usage"}, 2)
        return day + step

    days = int(days_text)
    current = start.toordinal()
    if days == 0:
        while not working(current):
            current = advance(current)
    else:
        count = 0
        while count < days:
            current = advance(current)
            if working(current):
                count += 1

    low, high = sorted((start.toordinal(), current))
    days_off = sum(1 for day in range(low + 1, high) if weekday(day) and off(day))
    result = datetime.date.fromordinal(current).isoformat()
    emit({"start": start_text, "date": result, "days_off": days_off}, 0)


if __name__ == "__main__":
    main()
