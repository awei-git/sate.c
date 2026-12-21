#!/usr/bin/env python3
"""Where two versions of the patrol differ on the same tickets, as a sheet to be judged blind.

    python bench/case5/differ.py --before DIR [DIR] --after DIR --tickets N ... --sheet FILE --key FILE

BEFORE is one or two runs of the version as it was, AFTER one run of the version as it is now,
each a folder of answers as `patrol.py` writes them. Only what the two versions report as left
and taken by nobody is compared. A thing is the same thing when it is on the same ticket, from
the same reply, and the two quotes share a run of at least 12 characters (as in `held.py`).

    dropped   every run of BEFORE reports it and AFTER does not
    added     AFTER reports it and no run of BEFORE does
    unsteady  some run of BEFORE reports it and another does not: the same version twice, so it
              says nothing about the change and is counted, not judged

SHEET gets the dropped and added things in an order fixed by a hash, with no word of which
version reported which: the person who judges them says for each whether it is left under the
rules and taken by nobody. KEY keeps which is which and is opened after the judging.

This script calls no model and reads nothing for meaning.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from held import same


def untaken(folder: Path, ticket: int):
    """The untaken things one run reports on TICKET; None when the run gave no accepted answer."""
    kept = folder / f"{ticket}.json"
    row = json.loads(kept.read_text()) if kept.exists() else {"status": "missing"}
    if row["status"] != "accepted":
        return None
    return [i for i in row["artifact"]["left"] if not i["taken"]]


def among(thing: dict, things: list) -> bool:
    return any(same(thing, other) for other in things)


def compare(before: list, after: Path, tickets: list) -> dict:
    out = {"tickets": len(tickets), "not_compared": [], "same": 0, "unsteady": 0, "dropped": [], "added": []}
    for n in tickets:
        olds, new = [untaken(b, n) for b in before], untaken(after, n)
        if new is None or any(o is None for o in olds):
            out["not_compared"].append(n)
            continue
        for thing in olds[0]:
            everywhere = all(among(thing, o) for o in olds[1:])
            if not everywhere:
                out["unsteady"] += 1
            elif among(thing, new):
                out["same"] += 1
            else:
                out["dropped"].append({"ticket": n, **{k: thing[k] for k in ("from", "quote", "what")}})
        for o in olds[1:]:                           # what a later run of the same version has and the first has not
            out["unsteady"] += sum(not among(thing, olds[0]) for thing in o)
        for thing in new:
            if not any(among(thing, o) for o in olds):
                out["added"].append({"ticket": n, **{k: thing[k] for k in ("from", "quote", "what")}})
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--before", type=Path, nargs="+", required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--tickets", type=int, nargs="+", required=True)
    parser.add_argument("--sheet", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    found = compare(args.before, args.after, args.tickets)
    rows = [{"side": side, **thing} for side in ("dropped", "added") for thing in found[side]]
    rows.sort(key=lambda r: hashlib.sha256(f"{r['ticket']}:{r['from']}:{r['quote']}".encode()).hexdigest())
    args.sheet.write_text(json.dumps([{"n": k, **{f: r[f] for f in ("ticket", "from", "quote", "what")}, "holds": None}
                                      for k, r in enumerate(rows, 1)], ensure_ascii=False, indent=1) + "\n")
    args.key.write_text(json.dumps({str(k): r["side"] for k, r in enumerate(rows, 1)}, indent=1) + "\n")
    print(json.dumps({**{k: v for k, v in found.items() if k not in ("dropped", "added")},
                      "dropped": len(found["dropped"]), "added": len(found["added"])}, indent=1))
