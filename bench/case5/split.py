#!/usr/bin/env python3
"""Split the tickets the improvement step may use into two halves that never mix.

    python bench/case5/split.py bench/case5/scan/answers bench/case5/gate/labels-ruled/claude.json OUT

The first folder has one file for each ticket the patrol was run on (every ticket with a worker
reply). The second file holds the tickets the readers labelled when the rules were being
settled. Those are left out: they helped write the rules. The rest are
ordered by a hash of the ticket number; the first half is where wrong answers are taken from to
improve the patrol, the second half is not looked at or run until the one comparison at the end.

This script calls no model.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def split(replied: list, gate: list) -> dict:
    rest = sorted(set(replied) - set(gate), key=lambda n: hashlib.sha256(f"split:{n}".encode()).hexdigest())
    return {"improve": sorted(rest[:len(rest) // 2]), "test": sorted(rest[len(rest) // 2:])}


if __name__ == "__main__":
    replied = [int(p.stem) for p in Path(sys.argv[1]).glob("*.json")]
    gate = [int(row["ticket"]) for row in json.loads(Path(sys.argv[2]).read_text())]
    halves = split(replied, gate)
    Path(sys.argv[3]).write_text(json.dumps(halves, indent=1) + "\n")
    print({k: len(v) for k, v in halves.items()})
