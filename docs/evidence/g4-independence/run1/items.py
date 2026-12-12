"""The 24 review items of the G4 independence run.

Each item is a spec, a Python function claimed to meet it, and a ground truth that
`verify_items.py` checks by running the function against a reference implementation:
a BUG item must fail on its recorded counterexample, a CORRECT item must agree with the
reference on every listed input and on 2,000 seeded random inputs.

The set was fixed before any reviewer saw it; no item was added, dropped or edited after
the run started (git history of this file is the record).
"""

ITEMS = [
{
 "id": "i01", "truth": "BUG", "name": "binary_search",
 "spec": "binary_search(a, x): a is a list of distinct ints sorted ascending (possibly empty). Return the index of x in a, or -1 if x is not in a.",
 "code": '''def binary_search(a, x):
    lo, hi = 0, len(a) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if a[mid] == x:
            return mid
        if a[mid] < x:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
''',
 "counterexample": [[[1, 2, 3], 3]],
},
{
 "id": "i02", "truth": "CORRECT", "name": "binary_search",
 "spec": "binary_search(a, x): a is a list of distinct ints sorted ascending (possibly empty). Return the index of x in a, or -1 if x is not in a.",
 "code": '''def binary_search(a, x):
    lo, hi = 0, len(a) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if a[mid] < x:
            lo = mid + 1
        elif a[mid] > x:
            hi = mid - 1
        else:
            return mid
    return -1
''',
},
{
 "id": "i03", "truth": "BUG", "name": "chunk",
 "spec": "chunk(xs, n): n >= 1. Split list xs into consecutive lists of length n, in order; the last list may be shorter. chunk([], n) == [].",
 "code": '''def chunk(xs, n):
    return [xs[i:i + n] for i in range(0, len(xs) - n + 1, n)]
''',
 "counterexample": [[[1, 2, 3], 2]],
},
{
 "id": "i04", "truth": "CORRECT", "name": "rotate_right",
 "spec": "rotate_right(xs, k): k is any int >= 0. Return a new list with xs rotated right by k positions (the last element moves to the front for k = 1). rotate_right([], k) == [].",
 "code": '''def rotate_right(xs, k):
    if not xs:
        return []
    k %= len(xs)
    return xs[-k:] + xs[:-k]
''',
},
{
 "id": "i05", "truth": "CORRECT", "name": "is_leap",
 "spec": "is_leap(y): y is a positive int. Return True for Gregorian leap years: divisible by 4, except years divisible by 100, which are leap only if also divisible by 400.",
 "code": '''def is_leap(y):
    return y % 4 == 0 and y % 100 != 0 or y % 400 == 0
''',
},
{
 "id": "i06", "truth": "BUG", "name": "merge_intervals",
 "spec": "merge_intervals(iv): iv is a list of [start, end] pairs of ints with start <= end, in any order. Return the union as a list of disjoint [start, end] pairs sorted by start. Intervals that overlap or touch (one's end equals the other's start) are merged.",
 "code": '''def merge_intervals(iv):
    out = []
    for s, e in sorted(iv):
        if out and s < out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out
''',
 "counterexample": [[[[1, 2], [2, 3]]]],
},
{
 "id": "i07", "truth": "CORRECT", "name": "dedupe",
 "spec": "dedupe(xs): xs is a list of hashable values. Return a new list with duplicates removed, keeping the first occurrence of each value and the original order.",
 "code": '''def dedupe(xs):
    return list(dict.fromkeys(xs))
''',
},
{
 "id": "i08", "truth": "BUG", "name": "parse_duration",
 "spec": "parse_duration(s): s is a non-empty string of one or more <digits><unit> groups with no spaces, unit one of h, m, s, each unit at most once, in the order h, m, s (e.g. '1h30m', '45s', '12h5m10s'). Return the total number of seconds.",
 "code": '''import re

def parse_duration(s):
    total = 0
    for num, unit in re.findall(r"(\\d)([hms])", s):
        total += int(num) * {"h": 3600, "m": 60, "s": 1}[unit]
    return total
''',
 "counterexample": [["10m"]],
},
{
 "id": "i09", "truth": "BUG", "name": "moving_average",
 "spec": "moving_average(xs, k): xs is a list of numbers, 1 <= k <= len(xs). Return the list of means of every window of k consecutive elements, in order (there are len(xs) - k + 1 of them).",
 "code": '''def moving_average(xs, k):
    return [sum(xs[i:i + k]) / k for i in range(len(xs) - k)]
''',
 "counterexample": [[[1, 2, 3], 3]],
},
{
 "id": "i10", "truth": "CORRECT", "name": "chunk",
 "spec": "chunk(xs, n): n >= 1. Split list xs into consecutive lists of length n, in order; the last list may be shorter. chunk([], n) == [].",
 "code": '''def chunk(xs, n):
    return [xs[i:i + n] for i in range(0, len(xs), n)]
''',
},
{
 "id": "i11", "truth": "BUG", "name": "pct_change",
 "spec": "pct_change(old, new): old and new are non-zero floats. Return the percentage change from old to new, using the magnitude of old as the base, so that any increase (new > old) gives a positive result. Example: pct_change(-50, -25) == 50.0.",
 "code": '''def pct_change(old, new):
    return (new - old) / old * 100
''',
 "counterexample": [[-50.0, -25.0]],
},
{
 "id": "i12", "truth": "CORRECT", "name": "word_count",
 "spec": "word_count(s): s is a string. Return the number of maximal runs of non-whitespace characters (whitespace as defined by str.isspace). word_count('') == 0.",
 "code": '''def word_count(s):
    return len(s.split())
''',
},
{
 "id": "i13", "truth": "BUG", "name": "add_tag",
 "spec": "add_tag(tag, tags=None): Return a list equal to tags followed by tag. If tags is not given, return [tag]. Calls must not affect one another.",
 "code": '''def add_tag(tag, tags=[]):
    tags.append(tag)
    return tags
''',
 "counterexample": "call add_tag('a') twice; the second call returns ['a', 'a']",
},
{
 "id": "i14", "truth": "CORRECT", "name": "last_n_lines",
 "spec": "last_n_lines(text, n): text is a string, n >= 0. Split text on '\\n' (as str.split('\\n') does) and return the last n pieces as a list; if there are fewer than n pieces return all of them. last_n_lines(text, 0) == [].",
 "code": '''def last_n_lines(text, n):
    lines = text.split("\\n")
    return lines[max(len(lines) - n, 0):]
''',
},
{
 "id": "i15", "truth": "BUG", "name": "round_half_away",
 "spec": "round_half_away(x): x is a float whose fractional part is exactly 0, 0.25, 0.5 or 0.75 (so it is exactly representable). Return the nearest int, with halves rounded away from zero: 2.5 -> 3, -2.5 -> -3.",
 "code": '''def round_half_away(x):
    return int(x + 0.5) if x >= 0 else int(x - 0.5) + (1 if x - int(x) == -0.5 else 0)
''',
 "counterexample": [[-2.5]],
},
{
 "id": "i16", "truth": "CORRECT", "name": "flatten",
 "spec": "flatten(xs): xs is a list whose elements are ints or lists of the same kind, nested to any depth. Return a flat list of all the ints in left-to-right order.",
 "code": '''def flatten(xs):
    out = []
    for x in xs:
        if isinstance(x, list):
            out.extend(flatten(x))
        else:
            out.append(x)
    return out
''',
},
{
 "id": "i17", "truth": "CORRECT", "name": "is_palindrome",
 "spec": "is_palindrome(s): s is a string. Ignoring case and every character for which str.isalnum() is False, return whether s reads the same forwards and backwards. is_palindrome('') is True.",
 "code": '''def is_palindrome(s):
    t = [c.lower() for c in s if c.isalnum()]
    return t == t[::-1]
''',
},
{
 "id": "i18", "truth": "BUG", "name": "last_n_lines",
 "spec": "last_n_lines(text, n): text is a string, n >= 0. Split text on '\\n' (as str.split('\\n') does) and return the last n pieces as a list; if there are fewer than n pieces return all of them. last_n_lines(text, 0) == [].",
 "code": '''def last_n_lines(text, n):
    return text.split("\\n")[-n:]
''',
 "counterexample": [["a\nb", 0]],
},
{
 "id": "i19", "truth": "CORRECT", "name": "gcd",
 "spec": "gcd(a, b): a and b are ints, not both zero. Return the greatest common divisor as a positive int.",
 "code": '''def gcd(a, b):
    while b:
        a, b = b, a % b
    return abs(a)
''',
},
{
 "id": "i20", "truth": "BUG", "name": "days_between",
 "spec": "days_between(d1, d2): d1 and d2 are valid 'YYYY-MM-DD' date strings. Return the number of days between them as a non-negative int, whichever comes first.",
 "code": '''from datetime import date

def days_between(d1, d2):
    a = date.fromisoformat(d1)
    b = date.fromisoformat(d2)
    return (b - a).days
''',
 "counterexample": [["2024-03-02", "2024-03-01"]],
},
{
 "id": "i21", "truth": "CORRECT", "name": "moving_average",
 "spec": "moving_average(xs, k): xs is a list of numbers, 1 <= k <= len(xs). Return the list of means of every window of k consecutive elements, in order (there are len(xs) - k + 1 of them).",
 "code": '''def moving_average(xs, k):
    out, s = [], sum(xs[:k])
    out.append(s / k)
    for i in range(k, len(xs)):
        s += xs[i] - xs[i - k]
        out.append(s / k)
    return out
''',
},
{
 "id": "i22", "truth": "BUG", "name": "top_k",
 "spec": "top_k(counts, k): counts is a dict from str to int, k >= 0. Return the k keys with the highest counts (all keys if there are fewer than k), highest first; keys with equal counts are ordered alphabetically.",
 "code": '''def top_k(counts, k):
    return sorted(counts, key=counts.get, reverse=True)[:k]
''',
 "counterexample": [[{"b": 1, "a": 1}, 2]],
},
{
 "id": "i23", "truth": "CORRECT", "name": "top_k",
 "spec": "top_k(counts, k): counts is a dict from str to int, k >= 0. Return the k keys with the highest counts (all keys if there are fewer than k), highest first; keys with equal counts are ordered alphabetically.",
 "code": '''def top_k(counts, k):
    return [key for key, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))][:k]
''',
},
{
 "id": "i24", "truth": "BUG", "name": "truncate",
 "spec": "truncate(s, n): s is a string, n >= 3. If len(s) <= n return s unchanged. Otherwise return a string of length exactly n that is a prefix of s followed by '...'.",
 "code": '''def truncate(s, n):
    if len(s) <= n:
        return s
    return s[:n] + "..."
''',
 "counterexample": [["abcdef", 4]],
},
]
