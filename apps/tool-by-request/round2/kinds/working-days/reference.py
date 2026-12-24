"""One way to keep the contract, written for checking the hidden tests. No agent is shown it."""
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys

DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"


class Bad(Exception):
    pass


def days_off(text):
    off = set()
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(" \r")
        if not line or line.startswith("#"):
            continue
        found = re.fullmatch(rf"({DAY})(?:\.\.({DAY}))?(?: .*)?", line)
        try:
            first, last = (date.fromisoformat(d) for d in (found[1], found[2] or found[1]))
        except (TypeError, ValueError):
            raise Bad({"error": "bad line", "what": number}) from None
        if last < first:
            raise Bad({"error": "bad line", "what": number})
        off |= {first + timedelta(n) for n in range((last - first).days + 1)}
    return off


def answer(args):
    if len(args) != 4 or args[2] not in ("after", "before") or not re.fullmatch("[0-9]+", args[3]):
        raise Bad({"error": "usage"})
    path, start, direction, days = args
    try:
        if not re.fullmatch(DAY, start):
            raise ValueError
        day = date.fromisoformat(start)
    except ValueError:
        raise Bad({"error": "bad date", "what": start}) from None
    if not Path(path).is_file():
        raise Bad({"error": "missing", "what": path})
    off = days_off(Path(path).read_bytes().decode())
    step, left, passed = timedelta(1 if direction == "after" else -1), int(days), 0
    if left or day.weekday() > 4 or day in off:
        left = left or 1
        while left:
            day += step
            if day.weekday() < 5:
                left -= day not in off
                passed += day in off
    return {"start": start, "date": day.isoformat(), "days_off": passed}


try:
    print(json.dumps(answer(sys.argv[1:])))
except Bad as bad:
    print(json.dumps(bad.args[0]))
    sys.exit(2)
