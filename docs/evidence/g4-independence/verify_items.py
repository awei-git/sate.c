"""Check the ground truth of every item in items.py by running it.

BUG item: the recorded counterexample must make the code disagree with the reference.
CORRECT item: the code must agree with the reference on fixed edge cases and on 2,000
seeded random inputs. Prints one line per item and exits non-zero on any mismatch.

    python3 verify_items.py
"""
import random
import sys
from datetime import date, timedelta
from fractions import Fraction

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from items import ITEMS  # noqa: E402


def ref_binary_search(a, x):
    return a.index(x) if x in a else -1

def ref_chunk(xs, n):
    out = []
    for i in range(0, len(xs), n):
        out.append(xs[i:i + n])
    return out

def ref_rotate_right(xs, k):
    xs = list(xs)
    for _ in range(k % len(xs) if xs else 0):
        xs.insert(0, xs.pop())
    return xs

def ref_is_leap(y):
    if y % 400 == 0:
        return True
    if y % 100 == 0:
        return False
    return y % 4 == 0

def ref_merge_intervals(iv):
    pts = sorted([list(p) for p in iv])
    out = []
    for s, e in pts:
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out

def ref_dedupe(xs):
    seen, out = set(), []
    for x in xs:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out

def ref_parse_duration(s):
    total, num = 0, ""
    for c in s:
        if c.isdigit():
            num += c
        else:
            total += int(num) * {"h": 3600, "m": 60, "s": 1}[c]
            num = ""
    return total

def ref_moving_average(xs, k):
    return [sum(xs[i:i + k]) / k for i in range(len(xs) - k + 1)]

def ref_pct_change(old, new):
    return (new - old) / abs(old) * 100

def ref_word_count(s):
    n, inword = 0, False
    for c in s:
        if c.isspace():
            inword = False
        elif not inword:
            n, inword = n + 1, True
    return n

def ref_add_tag_calls(fn):
    # the observable contract: two default calls and one explicit call, in a row
    return [list(fn("a")), list(fn("b")), list(fn("c", ["x"]))]

def ref_last_n_lines(text, n):
    pieces = text.split("\n")
    return pieces[len(pieces) - n:] if n <= len(pieces) and n > 0 else (pieces if n > 0 else [])

def ref_round_half_away(x):
    f = Fraction(x)
    sign = -1 if f < 0 else 1
    a = abs(f)
    whole = int(a)
    return sign * (whole + (1 if a - whole >= Fraction(1, 2) else 0))

def ref_flatten(xs):
    out, stack = [], [iter(xs)]
    while stack:
        for x in stack[-1]:
            if isinstance(x, list):
                stack.append(iter(x))
                break
            out.append(x)
        else:
            stack.pop()
    return out

def ref_is_palindrome(s):
    t = "".join(c.lower() for c in s if c.isalnum())
    return t == t[::-1]

def ref_gcd(a, b):
    a, b = abs(a), abs(b)
    g = max(a, b)
    while g > 0:
        if a % g == 0 and b % g == 0:
            return g
        g -= 1

def ref_days_between(d1, d2):
    return abs((date.fromisoformat(d2) - date.fromisoformat(d1)).days)

def ref_top_k(counts, k):
    keys = sorted(counts)                       # alphabetical
    keys.sort(key=lambda key: counts[key], reverse=True)   # stable: ties stay alphabetical
    return keys[:k]

def ref_truncate(s, n):
    return s if len(s) <= n else s[:n - 3] + "..."

REF = {name[4:]: fn for name, fn in globals().items() if name.startswith("ref_")}


def gen(name, rnd):
    r = rnd
    if name == "binary_search":
        a = sorted(r.sample(range(-20, 20), r.randint(0, 8)))
        return [a, r.randint(-21, 21)]
    if name == "chunk":
        return [[r.randint(0, 9) for _ in range(r.randint(0, 9))], r.randint(1, 5)]
    if name == "rotate_right":
        return [[r.randint(0, 9) for _ in range(r.randint(0, 6))], r.randint(0, 15)]
    if name == "is_leap":
        return [r.choice([r.randint(1, 3000), r.choice([100, 200, 400, 1900, 2000, 2100, 2400])])]
    if name == "merge_intervals":
        iv = []
        for _ in range(r.randint(0, 5)):
            s = r.randint(0, 10)
            iv.append([s, s + r.randint(0, 4)])
        return [iv]
    if name == "dedupe":
        return [[r.randint(0, 4) for _ in range(r.randint(0, 8))]]
    if name == "parse_duration":
        parts = [(u, r.randint(0, 120)) for u in "hms" if r.random() < 0.6] or [("s", r.randint(0, 120))]
        return ["".join(f"{v}{u}" for u, v in parts)]
    if name == "moving_average":
        xs = [r.randint(-5, 5) for _ in range(r.randint(1, 7))]
        return [xs, r.randint(1, len(xs))]
    if name == "pct_change":
        return [r.choice([-1, 1]) * r.randint(1, 100) * 1.0, r.choice([-1, 1]) * r.randint(1, 100) * 1.0]
    if name == "word_count":
        return ["".join(r.choice("ab \t\n") for _ in range(r.randint(0, 10)))]
    if name == "last_n_lines":
        return ["".join(r.choice("ab\n") for _ in range(r.randint(0, 8))), r.randint(0, 6)]
    if name == "round_half_away":
        return [r.randint(-12, 12) + r.choice([0, 0.25, 0.5, 0.75])]
    if name == "flatten":
        def nest(d):
            return [nest(d + 1) if d < 3 and r.random() < 0.3 else r.randint(0, 9) for _ in range(r.randint(0, 3))]
        return [nest(0)]
    if name == "is_palindrome":
        return ["".join(r.choice("aAbB ,!1") for _ in range(r.randint(0, 7)))]
    if name == "gcd":
        a, b = r.randint(-60, 60), r.randint(-60, 60)
        return [a, b] if (a or b) else [1, 0]
    if name == "days_between":
        d = date(2023, 12, 20)
        return [(d + timedelta(r.randint(0, 800))).isoformat(), (d + timedelta(r.randint(0, 800))).isoformat()]
    if name == "top_k":
        keys = r.sample("abcdef", r.randint(0, 6))
        return [{k: r.randint(0, 3) for k in keys}, r.randint(0, 7)]
    if name == "truncate":
        return ["xyzabcdefgh"[:r.randint(0, 11)], r.randint(3, 9)]
    raise KeyError(name)


EDGES = {
    "binary_search": [[[], 1], [[5], 5], [[1, 3], 3], [[1, 3], 1]],
    "chunk": [[[], 3], [[1], 1], [[1, 2, 3], 5]],
    "rotate_right": [[[], 3], [[1, 2, 3], 0], [[1, 2, 3], 3], [[1, 2, 3], 4]],
    "is_leap": [[1900], [2000], [2024], [2100], [2400]],
    "merge_intervals": [[[]], [[[1, 2], [2, 3]]], [[[5, 6], [1, 2]]]],
    "dedupe": [[[]], [[1, 1, 1]], [["a", 1, "a"]]],
    "parse_duration": [["0s"], ["1h"], ["12h5m10s"], ["100m"]],
    "moving_average": [[[1], 1], [[1, 2, 3], 3], [[1, 2, 3], 1]],
    "pct_change": [[-50.0, -25.0], [50.0, 25.0], [-10.0, 10.0]],
    "word_count": [[""], ["   "], [" a  b "], ["a　b"]],
    "last_n_lines": [["", 0], ["", 1], ["a\nb", 0], ["a\nb", 5], ["a\n", 1]],
    "round_half_away": [[2.5], [-2.5], [0.5], [-0.5], [0.0], [-0.25]],
    "flatten": [[[]], [[[[]]]], [[1, [2, [3, [4]]], 5]]],
    "is_palindrome": [[""], ["A man, a plan, a canal: Panama"], ["ab"]],
    "gcd": [[0, 5], [-4, 6], [7, 0], [-3, -9]],
    "days_between": [["2024-02-28", "2024-03-01"], ["2024-03-02", "2024-03-01"]],
    "top_k": [[{}, 3], [{"b": 1, "a": 1}, 2], [{"a": 2, "b": 3}, 1]],
    "truncate": [["abc", 3], ["abcd", 3], ["abcdef", 4]],
}


def load(item):
    ns = {}
    exec(item["code"], ns)
    return ns[item["name"]]


def call(item, args):
    fn = load(item)  # fresh definition per call: no state shared between calls
    if item["name"] == "add_tag":
        return ref_add_tag_calls(fn)
    return fn(*[_copy(a) for a in args])


def expected(item, args):
    if item["name"] == "add_tag":
        return [["a"], ["b"], ["x", "c"]]
    return REF[item["name"]](*[_copy(a) for a in args])


def _copy(a):
    import copy
    return copy.deepcopy(a)


def check(item):
    rnd = random.Random(f"satec-g4-{item['id']}")
    if item["name"] == "add_tag":
        cases = [[]]
    elif item["truth"] == "BUG":
        cases = item["counterexample"]
    else:
        cases = EDGES[item["name"]] + [gen(item["name"], rnd) for _ in range(2000)]
    mismatches = []
    for args in cases:
        try:
            got = call(item, args)
        except Exception as e:  # an exception is a disagreement
            got = f"raised {type(e).__name__}"
        want = expected(item, args)
        if got != want:
            mismatches.append((args, got, want))
    if item["truth"] == "BUG":
        ok = bool(mismatches)
        detail = f"counterexample {mismatches[0][0]!r}: got {mismatches[0][1]!r}, spec {mismatches[0][2]!r}" if ok else "counterexample does NOT fail"
    else:
        ok = not mismatches
        detail = f"agrees on {len(cases)} inputs" if ok else f"MISMATCH {mismatches[0]!r}"
    return ok, detail


if __name__ == "__main__":
    bad = 0
    for item in ITEMS:
        ok, detail = check(item)
        bad += not ok
        print(f"{item['id']} {item['truth']:7} {item['name']:16} {'ok ' if ok else 'BAD'} {detail}")
    print(f"{len(ITEMS) - bad}/{len(ITEMS)} ground truths confirmed")
    sys.exit(1 if bad else 0)
