#!/usr/bin/env python3
"""What one patrol of the whole queue said, counted.

    python bench/case5/scan.py ANSWERS [--reported FILE] [--sample N]

ANSWERS holds one file per ticket as `patrol.py` wrote it. Prints the count of each status and
verdict, the things left and how many of them nobody took. `--reported FILE` writes the untaken
things, one row each, for the people who check them. `--sample N` prints N of the tickets the
patrol passed (nothing left, or all taken), in an order fixed by a hash of the ticket number:
the tickets read blind for what the patrol missed.

This script calls no model and reads no answer for meaning.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


def rows(answers: Path) -> list:
    return [json.loads(p.read_text()) for p in sorted(answers.glob("*.json"), key=lambda p: int(p.stem))]


def reported(kept: list) -> list:
    return [{"ticket": r["ticket"], "item": n, "what": i["what"], "from": i["from"], "quote": i["quote"]}
            for r in kept if r["status"] == "accepted"
            for n, i in enumerate(r["artifact"]["left"], 1) if not i["taken"]]


def passed(kept: list) -> list:
    quiet = [r["ticket"] for r in kept if r["status"] == "accepted" and r["artifact"]["verdict"] != "open"]
    return sorted(quiet, key=lambda n: hashlib.sha256(f"miss:{n}".encode()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("answers", type=Path)
    parser.add_argument("--reported", type=Path)
    parser.add_argument("--sample", type=int, default=0)
    args = parser.parse_args()
    kept = rows(args.answers)
    done = [r for r in kept if r["status"] == "accepted"]
    left = [i for r in done for i in r["artifact"]["left"]]
    out = {"tickets": len(kept), "status": dict(Counter(r["status"] for r in kept)),
           "verdict": dict(Counter(r["artifact"]["verdict"] for r in done)),
           "things_left": len(left), "untaken": sum(not i["taken"] for i in left),
           "usd": round(sum(r["usd"] for r in kept), 4), "seconds": round(sum(r["seconds"] for r in kept))}
    if args.reported:
        args.reported.write_text(json.dumps(reported(kept), ensure_ascii=False, indent=1) + "\n")
    if args.sample:
        out["sample"] = sorted(passed(kept)[:args.sample])
    print(json.dumps(out, ensure_ascii=False, indent=1))
