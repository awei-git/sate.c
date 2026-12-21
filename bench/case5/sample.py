#!/usr/bin/env python3
"""Pick the tickets of the gate: a fixed sample, drawn before any model has read a ticket.

    python bench/case5/sample.py SNAP [--size 30]

SNAP is what `snapshot.py build` wrote. Only tickets with a reply from the worker are drawn. They
fall into four groups, by whether anything was written after the first reply and by whether the
replies are long, and each group gives its share. Inside a group the order is that of
sha256("gate:<number>"), so the sample is the same whoever draws it.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LONG = 800                                           # characters of reply


def status_of(folder):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("patrol_status", ROOT / "projects" / "queue-patrol" / "tools" / "status.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.status(folder)


def pick(snap: Path, size: int) -> list:
    groups = {}
    for folder in snap.iterdir():
        said = status_of(folder)
        if said["replies"]:
            key = (bool(said["later"]), sum(r["chars"] for r in said["replies"]) >= LONG)
            groups.setdefault(key, []).append(said["ticket"])
    total = sum(map(len, groups.values()))
    order = lambda n: hashlib.sha256(f"gate:{n}".encode()).hexdigest()                  # noqa: E731
    shares = {k: max(1, round(size * len(v) / total)) for k, v in groups.items()}
    while sum(shares.values()) > size:                                                   # rounding: trim the largest
        shares[max(shares, key=shares.get)] -= 1
    while sum(shares.values()) < size:
        shares[max(groups, key=lambda k: len(groups[k]) - shares[k])] += 1
    return sorted(n for k, v in groups.items() for n in sorted(v, key=order)[:shares[k]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("snap", type=Path)
    parser.add_argument("--size", type=int, default=30)
    args = parser.parse_args()
    print(json.dumps(pick(args.snap, args.size)))
