"""Check the ground truth of every item in RUN/items.py by running it.

BUG item: the recorded counterexample must make the code disagree with the reference.
CORRECT item: the code must agree with the reference on fixed edge cases and on 2,000
seeded random inputs. References, edge cases and generators are in RUN/checks.py; a run
whose items are one claimed value for one input (run 3) supplies checks.verify instead.
Prints one line per item and exits non-zero on any mismatch.

    python3 verify_items.py run1
"""
import copy
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), sys.argv[1]))
from items import ITEMS  # noqa: E402
import checks  # noqa: E402

if hasattr(checks, "setup"):
    checks.setup()


def load(item):
    ns = {}
    exec(item["code"], ns)
    return ns[item["name"]]


def call(item, args):
    fn = load(item)  # fresh definition per call: no state shared between calls
    if item["name"] in checks.CALL_SEQUENCES:
        return checks.CALL_SEQUENCES[item["name"]](fn)
    return fn(*copy.deepcopy(args))


def expected(item, args):
    seq = checks.expected_calls(item)
    if seq is not None:
        return seq
    return checks.REF[item["name"]](*copy.deepcopy(args))


def check(item):
    if hasattr(checks, "verify"):
        return checks.verify(item)
    rnd = random.Random(f"satec-g4-{item['id']}")
    if item["name"] in checks.CALL_SEQUENCES:
        cases = [[]]
    elif item["truth"] == "BUG":
        cases = item["counterexample"]
    else:
        cases = checks.EDGES[item["name"]] + [checks.gen(item["name"], rnd) for _ in range(2000)]
    mismatches = []
    for args in cases:
        try:
            got = call(item, args)
        except Exception as e:  # an exception is a disagreement
            got = f"raised {type(e).__name__}"
        want = expected(item, args)
        if got != want and not (got != got and want != want):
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
