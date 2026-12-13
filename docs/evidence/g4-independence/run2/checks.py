"""Reference implementations, edge cases and random-input generators for run 2's items.
Used by ../verify_items.py. The machine time zone is pinned to America/New_York so that
j12's counterexample (local time vs UTC) fails the same way on every machine."""
import calendar
import math
import os
import time
from datetime import date, datetime, timedelta, timezone


def setup():
    os.environ["TZ"] = "America/New_York"
    time.tzset()


def ref_is_power_of_two(n):
    p = 1
    while p < n:
        p *= 2
    return p == n

def ref_is_ascii_number(s):
    return len(s) > 0 and all(c in "0123456789" for c in s)

def ref_is_ticket_id(s):
    return len(s) == 6 and s[:3] == "ID-" and all(c in "0123456789" for c in s[3:])

def ref_round_half_up(x):
    return math.floor(x + 0.5)

def ref_count_each(xs):
    out = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out

def ref_drop_suffix(s, suffix):
    return s[:-len(suffix)] if s.endswith(suffix) else s

def ref_lookup(d, key, default):
    return d[key] if key in d else default

def ref_is_plain_int(v):
    return type(v) is int or (isinstance(v, int) and not isinstance(v, bool))

def ref_count_occurrences(s, sub):
    return sum(1 for i in range(len(s)) if s[i:i + len(sub)] == sub)

def ref_capitalize_words(s):
    return " ".join(w[:1].upper() + w[1:] for w in s.split(" "))

def ref_dedupe_ci(xs):
    seen, out = set(), []
    for x in xs:
        if x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out

def ref_utc_date(ts):
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=ts)).date().isoformat()

def ref_median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2

def ref_runs(xs):
    out = []
    for x in xs:
        if out and out[-1][0] == x:
            out[-1].append(x)
        else:
            out.append([x])
    return out

def ref_mean_floor(xs):
    return math.floor(__import__("fractions").Fraction(sum(xs), len(xs)))

def ref_wrap(a, m):
    r = a
    while r < 0:
        r += m
    while r >= m:
        r -= m
    return r

def ref_pairs(xs):
    return [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]

def ref_last_index(xs, x):
    return max(i for i, v in enumerate(xs) if v == x)

def ref_sign(x):
    return 1 if x > 0 else (-1 if x < 0 else 0)

def ref_is_even(n):
    return n % 2 == 0

def ref_ceil_div(a, b):
    q = a // b
    return q if q * b >= a else q + 1

def ref_count_nan(xs):
    return sum(1 for x in xs if math.isnan(x))

def ref_has_duplicate(xs):
    return any(xs[i] == xs[j] for i in range(len(xs)) for j in range(i + 1, len(xs)))

def ref_days_in_month(year, month):
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - date(year, month, 1)).days


REF = {name[4:]: fn for name, fn in globals().items() if name.startswith("ref_")}
CALL_SEQUENCES = {}


def expected_calls(item):
    return None


def gen(name, r):
    if name == "is_power_of_two":
        return [r.choice([r.randint(1, 5000), 2 ** r.randint(0, 40), 2 ** r.randint(1, 40) - 1])]
    if name == "median":
        return [[r.randint(-9, 9) for _ in range(r.randint(1, 7))]]
    if name == "runs":
        return [[r.randint(0, 2) for _ in range(r.randint(0, 8))]]
    if name == "mean_floor":
        return [[r.randint(-20, 20) for _ in range(r.randint(1, 6))]]
    if name == "wrap":
        return [r.randint(-50, 50), r.randint(1, 9)]
    if name == "pairs":
        return [[r.randint(0, 9) for _ in range(r.randint(0, 7))]]
    if name == "last_index":
        xs = [r.randint(0, 3) for _ in range(r.randint(1, 7))]
        return [xs, r.choice(xs)]
    if name == "sign":
        return [r.choice([r.randint(-3, 3), r.uniform(-2, 2), 0.0, -0.0])]
    if name == "is_even":
        return [r.randint(-1000, 1000)]
    if name == "ceil_div":
        return [r.randint(-50, 50), r.randint(1, 9)]
    if name == "count_nan":
        return [[r.choice([1.0, -0.0, float("nan"), float("inf"), -float("inf")]) for _ in range(r.randint(0, 6))]]
    if name == "has_duplicate":
        return [[r.choice([0, 1, 2, True, False]) for _ in range(r.randint(0, 5))]]
    if name == "days_in_month":
        return [r.randint(1, 9999), r.randint(1, 12)]
    raise KeyError(name)


EDGES = {
    "is_power_of_two": [[1], [2], [3], [4], [6], [1024], [2 ** 40]],
    "median": [[[1]], [[1, 2]], [[3, 1, 2]], [[-1, -2, 5, 7]]],
    "runs": [[[]], [[1]], [[1, 1, 2, 1]]],
    "mean_floor": [[[-1, 0]], [[-3]], [[1, 2]], [[-7, 0]]],
    "wrap": [[-1, 5], [0, 1], [-10, 5], [7, 3]],
    "pairs": [[[]], [[1]], [[1, 2, 3]]],
    "last_index": [[[1], 1], [[1, 2, 1], 1]],
    "sign": [[0], [0.0], [-0.0], [-5], [1e-300]],
    "is_even": [[0], [-1], [-2], [7]],
    "ceil_div": [[0, 1], [-1, 2], [7, 7], [-7, 2]],
    "count_nan": [[[]], [[float("nan"), float("nan")]], [[float("inf")]]],
    "has_duplicate": [[[]], [[1, True]], [[0, False]], [[1, 2]]],
    "days_in_month": [[2000, 2], [1900, 2], [2024, 2], [9999, 12], [1, 1]],
}
