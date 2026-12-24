#!/usr/bin/env python3
"""The package as it was beside the package as it is, on exam items neither has seen.

    python3 bench/case6/exam.py same WAS IS            what differs between the two package folders, and whether that is allowed
    python3 bench/case6/exam.py desk BATCH WAS IS      two runs of one batch of worlds (desk.py run), side by side
    python3 bench/case6/exam.py pairs ROWS.json        the same for any items: [{"id", "in", "of", "was", "is"}, ...]

The two may differ in lines added to the prompt of an agent, outside the old program's own text, and in cases
added after the kept ones; nothing else. A gain is counted pair by pair: the same item, worked once by each.
Items made in one piece (the eight disagreements of a world, the two articles of one record) are not
independent, so the interval is drawn over the pieces: 10,000 draws of as many pieces as there are, from a fixed
seed. `sql.py` gives it twice, over questions and over databases. `a_gain` says that the lower end of the middle 95
in 100 is above zero, with five pieces at least. It does not say that an exam is passed: the lines for that
are in the README. Each version works an item once, so how far one version differs from itself is not measured.
"""
import argparse
import difflib
import hashlib
import json
import random
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DRAWS, LEAST_PIECES = 10_000, 5
BEGIN, END = "----- BEGIN ORIGINAL", "----- END ORIGINAL"


def files(package: Path) -> dict:
    return {str(p.relative_to(package)): p.read_text() for p in sorted(package.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def digest(package: Path) -> str:
    """One digest for all of a package's files, to say before the exam which package goes into it."""
    return hashlib.sha256(json.dumps(files(package), sort_keys=True).encode()).hexdigest()[:16]


def originals(prompt: str) -> list:
    """The old program's own text in a prompt: every block between a BEGIN and an END line."""
    blocks, block = [], None
    for line in prompt.splitlines():
        block = [] if line.startswith(BEGIN) else block
        if block is not None:
            block.append(line)
        if line.startswith(END) and block is not None:
            blocks.append(block)
            block = None
    return blocks


def same(was: Path, now: Path) -> dict:
    """{"added": {file: lines}, "not_allowed": [...]}: empty when only the kind of change step 4 allows was made."""
    old, new = files(was), files(now)
    added, bad = {}, [f"{name} is in one of the two only" for name in sorted(old.keys() ^ new.keys())]
    for name in sorted(old.keys() & new.keys()):
        if old[name] == new[name]:
            continue
        if name == "cases.yaml":
            before, after = yaml.safe_load(old[name]) or [], yaml.safe_load(new[name]) or []
            if after[:len(before)] != before:
                bad.append("cases.yaml: a kept case was changed, not one added")
            added[name] = len(after) - len(before)
        elif name.startswith("agents/"):
            before, after = yaml.safe_load(old[name]), yaml.safe_load(new[name])
            one, two = before["act"].pop("prompt"), after["act"].pop("prompt")
            if before != after:
                bad.append(f"{name}: something besides the prompt was changed")
            steps = [line for line in difflib.ndiff(one.splitlines(), two.splitlines()) if line[:2] in ("+ ", "- ")]
            if gone := [line[2:] for line in steps if line[0] == "-"]:
                bad.append(f"{name}: {len(gone)} lines of the prompt were changed or taken out: {gone[:3]}")
            if originals(one) != originals(two):
                bad.append(f"{name}: the old program's own text was changed")
            added[name] = sum(line[0] == "+" for line in steps)
        else:
            bad.append(f"{name} was changed")
    return {"digest": {"was": digest(was), "is": digest(now)}, "added": added, "not_allowed": bad}


def interval(rows: list, by: str = "in") -> list:
    """The middle 95 in 100 of the gain, in points of 100, over DRAWS draws of whole pieces."""
    pieces = {}
    for row in rows:
        piece = pieces.setdefault(row[by], [0, 0])
        piece[0] += row["is"] - row["was"]
        piece[1] += row.get("of", 1)
    pieces, rng, gains = [pieces[k] for k in sorted(pieces)], random.Random("case6"), []
    for _ in range(DRAWS):
        drawn = rng.choices(pieces, k=len(pieces))
        gains.append(100 * sum(d[0] for d in drawn) / sum(d[1] for d in drawn))
    gains.sort()
    return [gains[int(DRAWS * .025)], gains[int(DRAWS * .975) - 1]]


def pairs(rows: list) -> dict:
    of = sum(r.get("of", 1) for r in rows)
    was, now = sum(r["was"] for r in rows), sum(r["is"] for r in rows)
    over = interval(rows)
    return {"items": of, "pieces": len({r["in"] for r in rows}), "was": was, "is": now,
            "was_in_100": round(100 * was / of, 1), "is_in_100": round(100 * now / of, 1), "gain_in_points": round(100 * (now - was) / of, 1),
            "middle_95_of_the_gain": [round(end, 1) for end in over],
            "a_gain": over[0] > 0 and len({r["in"] for r in rows}) >= LEAST_PIECES,
            "better_on": sum(r["is"] > r["was"] for r in rows), "worse_on": sum(r["is"] < r["was"] for r in rows)}


def desk(batch: Path, was: Path, now: Path) -> dict:
    from bench.case6 import desk as run
    old, new = (run.table(batch, out) for out in (was, now))
    rows = [{"id": w, "in": w, "of": old["worlds"][w]["listed"], "was": old["worlds"][w]["came_up"], "is": new["worlds"][w]["came_up"]} for w in old["worlds"]]
    return {**pairs(rows), "worlds_that_kept_every_rule": {"was": old["total"]["worlds_kept"], "is": new["total"]["worlds_kept"], "of": len(rows)},
            "worlds_where_every_fault_happened": {"was": old["total"]["every_fault_happened_in"], "is": new["total"]["every_fault_happened_in"]},
            "calls_on_the_side_of_the_data": {"was": run.on_its_data(batch, was), "is": run.on_its_data(batch, now)},
            "missed": {"was": run.of_agents(run.missed(batch, was)), "is": run.of_agents(run.missed(batch, now))},
            **{key: {"was": old["total"][key], "is": new["total"][key]} for key in ("disagreements_nobody_planted", "calls_made", "fills_made")},
            "usd": {"was": old["total"]["usd"], "is": new["total"]["usd"]}, "worlds": rows}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("do", choices=("same", "desk", "pairs"))
    p.add_argument("where", nargs="+", type=Path)
    a = p.parse_args()
    where = [w.resolve() for w in a.where]
    said = same(*where) if a.do == "same" else desk(*where) if a.do == "desk" else pairs(json.loads(where[0].read_text()))
    print(json.dumps(said, ensure_ascii=False, indent=1))
    return 1 if said.get("not_allowed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
