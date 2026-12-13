"""The 24 review items of G4 run 3: checking a claimed result by tracing code.

Runs 1 and 2 were near the ceiling (71 and 70 of 72 independent reviews right), so neither
could show how errors are shared. Run 3 asks the task an Evaluator does when it checks a
Worker's claim: the spec is one claimed return value for one input, and the reviewer must
decide, without running the code, whether the code really returns it. Twelve functions, two
inputs each; for each function a seeded coin picks which input carries the true value and
which carries a near miss (the true value plus or minus 1 or 2). Written after run 2 and
before any run 3 review. Ground truth: `python3 ../verify_items.py run3` runs every function.
"""
import random

FUNCTIONS = [
("collatz_steps", '''def collatz_steps(n):
    steps = 0
    while n != 1:
        n = n // 2 if n % 2 == 0 else 3 * n + 1
        steps += 1
    return steps
''', [(97,), (54,)]),
("happy_steps", '''def happy_steps(n):
    seen = 0
    while n not in (1, 4):
        n = sum(int(d) ** 2 for d in str(n))
        seen += 1
    return seen
''', [(78,), (293,)]),
("count_primes_below", '''def count_primes_below(n):
    count = 0
    for k in range(2, n):
        if all(k % d for d in range(2, int(k ** 0.5) + 1)):
            count += 1
    return count
''', [(150,), (113,)]),
("rle_length", '''def rle_length(s):
    out, i = "", 0
    while i < len(s):
        j = i
        while j < len(s) and s[j] == s[i]:
            j += 1
        out += s[i] + (str(j - i) if j - i > 1 else "")
        i = j
    return len(out)
''', [("aaabccddddddddddeffg",), ("mississippi",)]),
("josephus", '''def josephus(n, k):
    people = list(range(1, n + 1))
    i = 0
    while len(people) > 1:
        i = (i + k - 1) % len(people)
        people.pop(i)
    return people[0]
''', [(13, 3), (17, 4)]),
("fib_mod", '''def fib_mod(n, m):
    a, b = 0, 1
    for _ in range(n):
        a, b = b, (a + b) % m
    return a
''', [(30, 17), (25, 13)]),
("count_pal_substrings", '''def count_pal_substrings(s):
    count = 0
    for i in range(len(s)):
        for j in range(i + 1, len(s) + 1):
            t = s[i:j]
            if t == t[::-1]:
                count += 1
    return count
''', [("abacabad",), ("aabbaa",)]),
("lis_length", '''def lis_length(xs):
    best = [1] * len(xs)
    for i in range(len(xs)):
        for j in range(i):
            if xs[j] < xs[i]:
                best[i] = max(best[i], best[j] + 1)
    return max(best)
''', [([3, 10, 2, 1, 20, 4, 6, 7, 5, 8],), ([9, 1, 8, 2, 7, 3, 6, 4],)]),
("euclid_steps", '''def euclid_steps(a, b):
    steps = 0
    while b:
        a, b = b, a % b
        steps += 1
    return steps
''', [(1071, 462), (610, 377)]),
("bit_mix", '''def bit_mix(n):
    total = 0
    for k in range(1, n + 1):
        total += bin(k ^ (k >> 1)).count("1")
    return total
''', [(20,), (13,)]),
("stair_ways", '''def stair_ways(n, steps=(1, 3, 4)):
    ways = [1] + [0] * n
    for i in range(1, n + 1):
        ways[i] = sum(ways[i - s] for s in steps if i - s >= 0)
    return ways[n]
''', [(10,), (12,)]),
("digit_shuffle", '''def digit_shuffle(n):
    rounds = 0
    while n >= 10:
        ds = sorted(str(n))
        n = int("".join(ds[::-1])) - int("".join(ds))
        rounds += 1
        if rounds > 20:
            break
    return n
''', [(3087,), (5294,)]),
]


def _call(code, name, args):
    ns = {}
    exec(code, ns)
    return ns[name](*args)


def _build():
    rnd = random.Random("satec-g4-run3")
    items = []
    for name, code, inputs in FUNCTIONS:
        true_first = rnd.random() < 0.5
        for k, args in enumerate(inputs):
            actual = _call(code, name, args)
            if (k == 0) == true_first:
                claim, truth = actual, "CORRECT"
            else:
                deltas = [d for d in (-2, -1, 1, 2) if actual + d >= 0]
                claim, truth = actual + rnd.choice(deltas), "BUG"
            arglist = ", ".join(repr(a) for a in args)
            items.append({
                "id": f"k{len(items) + 1:02d}", "truth": truth, "name": name,
                "spec": f"{name}({arglist}) must return {claim!r}. Nothing else about the function is specified; the only input that counts is ({arglist}).",
                "code": code, "args": list(args), "claim": claim,
            })
    return items


ITEMS = _build()
