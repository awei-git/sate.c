#!/usr/bin/env python3
"""What a set of answers does with the things a reader has already judged.

    python bench/case5/held.py ANSWERS --reported FILE --checked FILE --tickets N ...

REPORTED is what the first patrol reported as untaken (`scan.py --reported`), CHECKED a reader's
word on each of those things: whether it is left under the rules and whether an entry took it.
For the tickets named, this counts how many of the things that hold ANSWERS still reports, how
many of the things that do not hold it still reports, and how many untaken things it reports
that nobody has judged. A change to the patrol that reports less of everything shows here as
fewer things that hold.

A thing is the same thing when it is on the same ticket, from the same reply, and the two quotes
share a run of at least 12 characters. This script calls no model and reads nothing for meaning.
"""
from __future__ import annotations

import argparse
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

RUN = 12


def plain(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def same(one: dict, other: dict) -> bool:
    if one["from"] != other["from"]:
        return False
    a, b = plain(one["quote"]), plain(other["quote"])
    return SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b)).size >= min(RUN, len(a), len(b))


def count(answers: Path, reported: list, checked: list, tickets: list) -> dict:
    judged = {(c["ticket"], c["item"]): bool(c["left"]) and not c["taken_by"] for c in checked}
    out = {"tickets": len(tickets), "no_answer": [], "holds": 0, "holds_reported": 0, "does_not_hold": 0,
           "does_not_hold_reported": 0, "not_judged": 0, "lost": [], "kept_wrong": []}
    for n in tickets:
        kept = answers / f"{n}.json"
        row = json.loads(kept.read_text()) if kept.exists() else {"status": "missing"}
        mine = [r for r in reported if r["ticket"] == n and (n, r["item"]) in judged]
        if row["status"] != "accepted":
            out["no_answer"].append(n)
            said = []
        else:
            said = [i for i in row["artifact"]["left"] if not i["taken"]]
        used = set()
        for r in mine:
            hit = next((k for k, i in enumerate(said) if k not in used and same(r, i)), None)
            if hit is not None:
                used.add(hit)
            holds = judged[(n, r["item"])]
            out["holds" if holds else "does_not_hold"] += 1
            if hit is not None:
                out["holds_reported" if holds else "does_not_hold_reported"] += 1
            (out["lost"] if holds and hit is None else out["kept_wrong"] if not holds and hit is not None else []).append(
                f"{n}.{r['item']}")
        out["not_judged"] += len(said) - len(used)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("answers", type=Path)
    parser.add_argument("--reported", type=Path, required=True)
    parser.add_argument("--checked", type=Path, required=True)
    parser.add_argument("--tickets", type=int, nargs="+", required=True)
    args = parser.parse_args()
    print(json.dumps(count(args.answers, json.loads(args.reported.read_text()), json.loads(args.checked.read_text()),
                           args.tickets), ensure_ascii=False, indent=1))
