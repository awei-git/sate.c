#!/usr/bin/env python3
"""How far two runs of one version of the patrol say the same on the same tickets.

    python bench/case5/steady.py RUN RUN --tickets N ...

RUN is a folder of answers as `patrol.py` writes them. Counted over the tickets where both runs
gave an accepted answer: tickets with the same verdict, and untaken things both report out of all
the untaken things either reports. A thing is the same thing as in `held.py`. This says nothing
about which run is right, and it calls no model.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from differ import among, untaken


def verdict(folder: Path, ticket: int) -> str:
    return json.loads((folder / f"{ticket}.json").read_text())["artifact"]["verdict"]


def agree(one: Path, other: Path, tickets: list) -> dict:
    out = {"tickets": len(tickets), "not_compared": [], "same_verdict": 0, "both": 0, "only_first": 0, "only_second": 0}
    for n in tickets:
        a, b = untaken(one, n), untaken(other, n)
        if a is None or b is None:
            out["not_compared"].append(n)
            continue
        out["same_verdict"] += verdict(one, n) == verdict(other, n)
        shared = sum(among(thing, b) for thing in a)
        out["both"] += shared
        out["only_first"] += len(a) - shared
        out["only_second"] += sum(not among(thing, a) for thing in b)
    either = out["both"] + out["only_first"] + out["only_second"]
    return {**out, "share": round(out["both"] / either, 2) if either else None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("one", type=Path)
    parser.add_argument("other", type=Path)
    parser.add_argument("--tickets", type=int, nargs="+", required=True)
    args = parser.parse_args()
    print(json.dumps(agree(args.one, args.other, args.tickets), ensure_ascii=False))
