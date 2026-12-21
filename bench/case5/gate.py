#!/usr/bin/env python3
"""Where the blind readers of the gate agree, and where they do not.

    python bench/case5/gate.py bench/case5/gate/labels

LABELS holds one file per reader, `<reader>.json`: a list with one entry for each ticket of the
gate, `{"ticket": N, "verdict": "nothing_left" | "all_taken" | "open", "left": [...], "unsure": "..."}`.
Each reader labelled every ticket alone, from the ticket's record and the two rules, before any
model had patrolled it.

It prints how many tickets each reader gave each verdict, how often each pair of readers gave
the same one, and every ticket on which they did not all agree, with what each one said. A
ticket the readers split on is one the rules do not settle: it goes to the owner, not to a vote.
"""
from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter
from pathlib import Path

VERDICTS = ("nothing_left", "all_taken", "open")


def read(folder: Path) -> dict:
    """Every reader's labels, by reader and then by ticket."""
    out = {}
    for path in sorted(folder.glob("*.json")):
        rows = json.loads(path.read_text())
        bad = [r.get("ticket") for r in rows if r.get("verdict") not in VERDICTS]
        if bad:
            raise SystemExit(f"{path.name}: no verdict of the three for tickets {bad}")
        out[path.stem] = {r["ticket"]: r for r in rows}
    return out


def table(labels: dict) -> dict:
    readers = sorted(labels)
    tickets = sorted(set.intersection(*(set(labels[r]) for r in readers)))
    said = {t: {r: labels[r][t]["verdict"] for r in readers} for t in tickets}
    split = [t for t in tickets if len(set(said[t].values())) > 1]
    return {"readers": readers, "tickets": len(tickets),
            "missing": {r: sorted(set().union(*(set(labels[x]) for x in readers)) - set(labels[r])) for r in readers},
            "verdicts": {r: dict(Counter(labels[r][t]["verdict"] for t in tickets)) for r in readers},
            "pairs": {f"{a} / {b}": sum(said[t][a] == said[t][b] for t in tickets) for a, b in itertools.combinations(readers, 2)},
            "all_agree": len(tickets) - len(split),
            "agreed": dict(Counter(next(iter(said[t].values())) for t in tickets if t not in split)),
            "split": [{"ticket": t, **said[t], "unsure": {r: labels[r][t]["unsure"] for r in readers if labels[r][t].get("unsure")}}
                      for t in split]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("labels", type=Path)
    print(json.dumps(table(read(parser.parse_args().labels)), ensure_ascii=False, indent=1))
