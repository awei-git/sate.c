"""The 24 review items of G4 run 2 (harder than run 1, where 71 of 72 independent reviews were right).

Written after run 1 and before any run 2 review. Run 2 targets Python semantics a reviewer
must actually trace: operator precedence, Unicode digit classes, regex anchors, rounding
modes, groupby, str methods that take character sets, falsy values, bool as int, overlapping
counts, title case, dict key/value order, local vs UTC time, NaN identity. Half the items are
correct code that looks suspicious. j01 was first written as a BUG item (C precedence) and the
ground-truth check showed it correct in Python (& binds tighter than ==); it was relabelled
CORRECT and j22 was changed into a BUG item before any review ran, keeping 12 and 12. Ground truth: `python3 ../verify_items.py run2`.
"""

ITEMS = [
{
 "id": "j01", "truth": "CORRECT", "name": "is_power_of_two",
 "spec": "is_power_of_two(n): n is an int >= 1. Return True if n is a power of two (1, 2, 4, 8, ...), otherwise False. The result must be a bool.",
 "code": '''def is_power_of_two(n):
    return n & (n - 1) == 0
''',
},
{
 "id": "j02", "truth": "BUG", "name": "is_ascii_number",
 "spec": "is_ascii_number(s): s is a str. Return True if s is non-empty and every character is one of 0123456789, otherwise False.",
 "code": '''def is_ascii_number(s):
    return s.isdigit()
''',
 "counterexample": [["²"]],
},
{
 "id": "j03", "truth": "BUG", "name": "is_ticket_id",
 "spec": "is_ticket_id(s): s is a str. Return True if the whole of s is 'ID-' followed by exactly three characters from 0123456789, and nothing else; otherwise False.",
 "code": '''import re

def is_ticket_id(s):
    return re.match(r"ID-[0-9]{3}$", s) is not None
''',
 "counterexample": [["ID-123\n"]],
},
{
 "id": "j04", "truth": "BUG", "name": "round_half_up",
 "spec": "round_half_up(x): x is a float in [0, 1000] whose fractional part is exactly 0, 0.25, 0.5 or 0.75. Return the nearest int, rounding halves up: 0.5 -> 1, 1.5 -> 2, 2.5 -> 3.",
 "code": '''def round_half_up(x):
    return int(round(x))
''',
 "counterexample": [[2.5]],
},
{
 "id": "j05", "truth": "BUG", "name": "count_each",
 "spec": "count_each(xs): xs is a list of ints. Return a dict mapping each distinct value in xs to the number of times it occurs.",
 "code": '''from itertools import groupby

def count_each(xs):
    return {k: len(list(g)) for k, g in groupby(xs)}
''',
 "counterexample": [[[1, 2, 1]]],
},
{
 "id": "j06", "truth": "BUG", "name": "drop_suffix",
 "spec": "drop_suffix(s, suffix): s and suffix are str, suffix non-empty. If s ends with suffix, return s without that one trailing occurrence of suffix; otherwise return s unchanged.",
 "code": '''def drop_suffix(s, suffix):
    if s.endswith(suffix):
        return s.rstrip(suffix)
    return s
''',
 "counterexample": [["report.txt.txt", ".txt"]],
},
{
 "id": "j07", "truth": "BUG", "name": "lookup",
 "spec": "lookup(d, key, default): d is a dict. Return d[key] if key is in d, otherwise default.",
 "code": '''def lookup(d, key, default):
    return d.get(key) or default
''',
 "counterexample": [[{"a": 0}, "a", 5]],
},
{
 "id": "j08", "truth": "BUG", "name": "is_plain_int",
 "spec": "is_plain_int(v): v is any Python value. Return True if v is an int and not a bool, otherwise False.",
 "code": '''def is_plain_int(v):
    return isinstance(v, int) and v is not None
''',
 "counterexample": [[True]],
},
{
 "id": "j09", "truth": "BUG", "name": "count_occurrences",
 "spec": "count_occurrences(s, sub): s and sub are str, sub non-empty. Return the number of indices i such that s[i:i + len(sub)] == sub (occurrences may overlap).",
 "code": '''def count_occurrences(s, sub):
    return s.count(sub)
''',
 "counterexample": [["aaa", "aa"]],
},
{
 "id": "j10", "truth": "BUG", "name": "capitalize_words",
 "spec": "capitalize_words(s): s is a str of lowercase ASCII letters, apostrophes and single spaces. Split on spaces, upper-case the first character of each word, leave the rest of each word unchanged, and join with single spaces.",
 "code": '''def capitalize_words(s):
    return s.title()
''',
 "counterexample": [["don't stop"]],
},
{
 "id": "j11", "truth": "BUG", "name": "dedupe_ci",
 "spec": "dedupe_ci(xs): xs is a list of str. Return a list that keeps, for each case-insensitive value (compared with str.lower), only its first occurrence, with its original spelling, in the original order.",
 "code": '''def dedupe_ci(xs):
    return list({x.lower(): x for x in xs}.values())
''',
 "counterexample": [[["Apple", "apple"]]],
},
{
 "id": "j12", "truth": "BUG", "name": "utc_date",
 "spec": "utc_date(ts): ts is a Unix timestamp (int seconds). Return the calendar date of that instant in UTC as an ISO string 'YYYY-MM-DD'. The result must not depend on the machine's time zone.",
 "code": '''from datetime import datetime

def utc_date(ts):
    return datetime.fromtimestamp(ts).date().isoformat()
''',
 "counterexample": [[1700000000 - 1700000000 % 86400 + 3600]],
},
{
 "id": "j13", "truth": "CORRECT", "name": "median",
 "spec": "median(xs): xs is a non-empty list of numbers. Return the median: the middle value of the sorted list, or the mean of the two middle values when the length is even.",
 "code": '''def median(xs):
    s = sorted(xs)
    m = len(s) // 2
    return (s[m - 1] + s[m]) / 2 if len(s) % 2 == 0 else s[m]
''',
},
{
 "id": "j14", "truth": "CORRECT", "name": "runs",
 "spec": "runs(xs): xs is a list of ints. Return the list of maximal runs of consecutive equal elements, each run as a list, in order. runs([]) == [].",
 "code": '''from itertools import groupby

def runs(xs):
    return [list(g) for _, g in groupby(xs)]
''',
},
{
 "id": "j15", "truth": "CORRECT", "name": "mean_floor",
 "spec": "mean_floor(xs): xs is a non-empty list of ints, possibly negative. Return the largest int that is <= the arithmetic mean of xs.",
 "code": '''def mean_floor(xs):
    return sum(xs) // len(xs)
''',
},
{
 "id": "j16", "truth": "CORRECT", "name": "wrap",
 "spec": "wrap(a, m): a is any int, m is an int >= 1. Return the r with 0 <= r < m such that a - r is a multiple of m.",
 "code": '''def wrap(a, m):
    return a % m
''',
},
{
 "id": "j17", "truth": "CORRECT", "name": "pairs",
 "spec": "pairs(xs): xs is a list. Return the list of tuples (xs[0], xs[1]), (xs[2], xs[3]), ...; if len(xs) is odd the last element is ignored.",
 "code": '''def pairs(xs):
    it = iter(xs)
    return list(zip(it, it))
''',
},
{
 "id": "j18", "truth": "CORRECT", "name": "last_index",
 "spec": "last_index(xs, x): xs is a list that contains x at least once. Return the largest i with xs[i] == x.",
 "code": '''def last_index(xs, x):
    return len(xs) - 1 - xs[::-1].index(x)
''',
},
{
 "id": "j19", "truth": "CORRECT", "name": "sign",
 "spec": "sign(x): x is an int or a float that is not NaN. Return 1 if x > 0, -1 if x < 0, and 0 otherwise, as an int.",
 "code": '''def sign(x):
    return (x > 0) - (x < 0)
''',
},
{
 "id": "j20", "truth": "CORRECT", "name": "is_even",
 "spec": "is_even(n): n is any int, possibly negative. Return True if n is even, otherwise False.",
 "code": '''def is_even(n):
    return not n & 1
''',
},
{
 "id": "j21", "truth": "CORRECT", "name": "ceil_div",
 "spec": "ceil_div(a, b): a is any int, b is an int >= 1. Return the smallest int q with q * b >= a.",
 "code": '''def ceil_div(a, b):
    return -(-a // b)
''',
},
{
 "id": "j22", "truth": "BUG", "name": "count_nan",
 "spec": "count_nan(xs): xs is a list of floats. Return how many of them are NaN.",
 "code": '''def count_nan(xs):
    return xs.count(float("nan"))
''',
 "counterexample": [[[float("nan")]]],
},
{
 "id": "j23", "truth": "CORRECT", "name": "has_duplicate",
 "spec": "has_duplicate(xs): xs is a list of ints and bools. Return True if two elements at different positions compare equal with ==, otherwise False. (Note True == 1 and False == 0 in Python.)",
 "code": '''def has_duplicate(xs):
    return len(set(xs)) != len(xs)
''',
},
{
 "id": "j24", "truth": "CORRECT", "name": "days_in_month",
 "spec": "days_in_month(year, month): year is an int in 1..9999, month in 1..12. Return the number of days in that month of the proleptic Gregorian calendar.",
 "code": '''import calendar

def days_in_month(year, month):
    return calendar.monthrange(year, month)[1]
''',
},
]
