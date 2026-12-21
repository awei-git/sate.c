#!/usr/bin/env python3
"""What the script of the patrol tells about a queue's past, with no model.

    python bench/case5/history.py RAW LOCK            the queue as it stood at the moment LOCK names
    python bench/case5/history.py RAW LOCK --replay   and an hourly patrol replayed over the record up to then

RAW is what `snapshot.py fetch` wrote. Every number comes from projects/queue-patrol/tools/status.py,
run on each ticket's folder: labels and timestamps, nothing read for meaning.

The replay asks one question. A worker says on the ticket that its run failed; the ticket then
waits for someone to send it again or take it away. A patrol passes on the hour and reports
every such ticket that has waited WAIT minutes or more. For each one: when would the patrol have
said so, and when did anyone in fact do something?
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WAIT = 30                                            # minutes a failed run may wait before a patrol reports it


def loaded(name, path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


snapshot = loaded("snapshot", HERE / "snapshot.py")
status = loaded("patrol_status", ROOT / "projects" / "queue-patrol" / "tools" / "status.py").status
when = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))                       # noqa: E731
stamp = lambda t: t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")             # noqa: E731


def now(raw: Path, as_of=None) -> dict:
    """Every ticket's status at AS_OF (default: the end of the record), by number."""
    with tempfile.TemporaryDirectory() as tmp:
        return {n: status(Path(tmp) / str(n)) for n in snapshot.build(raw, Path(tmp), as_of)}


def summary(said: dict) -> dict:
    flags = [(n, f) for n, s in said.items() for f in s["flags"]]
    of = lambda kind: [(n, f) for n, f in flags if f["flag"] == kind]                    # noqa: E731
    failed, still = of("failed_run"), of("completed_still_open")
    return {"tickets": len(said),
            "with_a_reply": sum(bool(s["replies"]) for s in said.values()),
            "failed_runs": len(failed), "tickets_with_a_failed_run": len({n for n, _ in failed}),
            "failed_run_minutes_until_anyone_acted": sorted((f["minutes"] for _, f in failed), reverse=True),
            "completed_still_open": len(still),
            "completed_still_open_median_hours": round(statistics.median(f["minutes"] for _, f in still) / 60) if still else None,
            "requeued_after_completed": sorted({n for n, _ in of("requeued")}),
            "closed_not_completed": sorted({n for n, _ in of("closed_not_completed")})}


def replay(raw: Path, as_of=None) -> list:
    """An hourly patrol over the record. One row for each failed run it would have reported."""
    final = now(raw, as_of)
    watched = sorted(n for n, s in final.items() if any(f["flag"] == "failed_run" for f in s["flags"]))
    acted = {(n, f["at"]): f["minutes"] for n in watched for f in final[n]["flags"] if f["flag"] == "failed_run"}
    start = when(min(at for _, at in acted)).replace(minute=0, second=0) + timedelta(hours=1)
    end, hour, reported = when(next(iter(final.values()))["as_of"]), timedelta(hours=1), {}
    with tempfile.TemporaryDirectory() as tmp:
        t = start
        while t <= end:
            for n in snapshot.build(raw, Path(tmp), stamp(t), set(watched)):
                for f in status(Path(tmp) / str(n))["flags"]:
                    if f["flag"] == "failed_run" and f["ended_by"] is None and f["minutes"] >= WAIT:
                        reported.setdefault((n, f["at"]), f["minutes"])      # minutes in, at the first patrol that sees it
            t += hour
    return [{"ticket": n, "failed_at": at, "anyone_acted_after_minutes": acted[(n, at)],
             "patrol_reports_after_minutes": reported.get((n, at))} for n, at in sorted(acted)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("raw", type=Path)
    parser.add_argument("lock", type=Path, help="RECORD.lock.json: the moment the record is read at")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    as_of = json.loads(args.lock.read_text())["as_of"]
    out = {"as_of": as_of, "now": summary(now(args.raw, as_of))}
    if args.replay:
        out["replay"] = {"wait_minutes": WAIT, "failed_runs": replay(args.raw, as_of)}
    print(json.dumps(out, indent=1))
