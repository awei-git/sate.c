"""The fleet view of one system: how many runs, how they ended, what they cost, how often something
was blocked. Read from the state folder the system keeps (`--state`), and nothing is written to it.

    python tools/fleet.py STATE [--json]

The runs come from `Runtime.fleet()`, the probe records the interface stamped; the assignments log
says which run handed which task out. Nothing is taken from what an agent said about itself.

Cost: a run that hands out work is stamped with what its workers spent while it waited, so only
the runs nobody handed out are added up. What an Evolver spends in the Improve stage comes after
its caller's stamp: it is added to the caller, with the one delegation the hand-off was charged.
A child system keeps its own state (STATE/systems/NAME), and what it spent was charged to the run
that called it: it is named, not added in. Summarize it on its own folder.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hurm.runtime import DIMENSIONS, Runtime  # noqa: E402


class Records:
    """A system's state folder, for Runtime's own readers. Runtime itself is not built: building
    it makes its folders."""

    def __init__(self, state: Path):
        self.runs, self.dir = state / "runs", state / "runtime"


def summary(state) -> dict:
    state = Path(state)
    records = Records(state)
    if not records.runs.is_dir():
        raise FileNotFoundError(f"{state}: no runs folder; not the state of a system")
    runs = Runtime.fleet(records)
    assignments = Runtime.logged(records, "assignments")
    by_task, handed = {}, {}
    for r in runs:
        by_task.setdefault(r["task_id"], []).append(r)
    for a in assignments:
        handed.setdefault(a["sender_run"], []).append(a)

    def spent(run: dict) -> Counter:
        """RUN's stamp, and what the Evolvers it handed its Output to spent after it: each such
        hand-off was charged one delegation that no stamp holds."""
        total = Counter(run["probe"]["cost"])
        mine = handed.get(run["run_id"], [])
        for a in mine[len(inside(run, mine)):]:
            total["delegations"] += 1
            for child in by_task.get(a["task_id"], []):
                total.update(spent(child))
        return total

    cost, sent = Counter(), {a["task_id"] for a in assignments}
    for r in runs:
        if r["task_id"] not in sent:           # a task handed out is in the stamp or the spend of its sender
            cost.update(spent(r))
    systems = state / "systems"
    return {
        "runs": len(runs),
        "status": dict(sorted(Counter(r["status"] for r in runs).items())),
        "cost": {d: round(v, 6) for d, v in sorted(cost.items(), key=lambda kv: order(kv[0]))},
        "blocked": {"runs": sum(r["status"] == "blocked" for r in runs),
                    "tool_calls": sum(c["outcome"] == "blocked" for r in runs for c in r["probe"]["tool_calls"])},
        "children": sorted(p.name for p in systems.iterdir() if p.is_dir()) if systems.is_dir() else [],
    }


def inside(run: dict, assignments: list) -> list:
    """The assignments RUN handed out before it was stamped. Improve hands one out after the stamp
    for each pass through it, to one Evolver: those are the last ones, and are left out."""
    later = run["stages"].count("improve")
    evolver = assignments[-1]["to"] if later and assignments else None
    while later and assignments and assignments[-1]["to"] == evolver:
        assignments, later = assignments[:-1], later - 1
    return assignments


def order(dimension: str) -> int:
    return DIMENSIONS.index(dimension) if dimension in DIMENSIONS else len(DIMENSIONS)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("state", help="the folder a system keeps its state in (--state when it ran)")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")
    args = parser.parse_args(argv)
    try:
        s = summary(args.state)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(s, ensure_ascii=False, indent=1))
        return 0
    print(f"{args.state}: {s['runs']} runs")
    print("status: " + (", ".join(f"{k} {v}" for k, v in s["status"].items()) or "none"))
    print("cost: " + (", ".join(f"{d} {v:.4f}" if d == "money_usd" else f"{d} {v:g}" for d, v in s["cost"].items())
                      or "none"))
    print(f"blocked: {s['blocked']['runs']} runs, {s['blocked']['tool_calls']} tool calls")
    for name in s["children"]:
        print(f"child system {name}: its cost is in the runs that called it; "
              f"python tools/fleet.py {Path(args.state) / 'systems' / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
