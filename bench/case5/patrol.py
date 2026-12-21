#!/usr/bin/env python3
"""Run the patrol on tickets, one run of the package for each, and keep an account.

    python bench/case5/patrol.py SNAP OUT --state STATE --cap USD --tickets 305 337 ...

SNAP is what `snapshot.py build` wrote: one folder per ticket. For each ticket named, the package
is built as `src/build_multi_agents.py` builds it and given one task, `{"ticket": N}`, on a copy
of the ticket's folder, with the budget ONE below: less than the package's own caps, which are
sized for a fix.

OUT/<N>.json keeps what the run handed in and what it cost; OUT/ledger.jsonl has one line per
run. STATE is the engine's state folder for this column: the same one from run to run, so that
an answer can later be said wrong (`--wrong`) and a fix tried (`--fix`). Nothing is run once the
ledger holds CAP dollars or more. A ticket that already has a file in OUT is not run again.

This script calls no model itself and reads no answer for meaning.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import build_multi_agents                              # noqa: E402
from records import PackageError, Stop                 # noqa: E402

# The engine calls the model through a command-line client. In about one call in ten of the first
# scan that client also showed the model the connectors of the account it was signed in with, and
# the model then asked for the package's tools in the client's own call format, which the engine
# does not serve: ten runs ended blocked. The client's documented switch turns the connectors off.
os.environ["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"

ONE = {"money_usd": 0.40, "model_calls": 25, "tool_calls": 25}        # what the patrol of one ticket may spend


def spent(out: Path) -> float:
    ledger = out / "ledger.jsonl"
    return sum(json.loads(line)["usd"] for line in ledger.read_text().splitlines()) if ledger.exists() else 0.0


def run(package: Path, snap: Path, state: Path, ticket: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="patrol-") as tmp:
        world = Path(tmp) / str(ticket)
        shutil.copytree(snap / str(ticket), world)
        began = time.time()
        try:
            system = build_multi_agents.build(package, state, world=world)
            said = system.run({"ticket": ticket}, budget=ONE).as_dict()
        except (PackageError, Stop) as stopped:
            said = {"status": type(stopped).__name__, "detail": str(stopped)[:600], "probe": {}}
        seconds = round(time.time() - began, 1)
    cost = (said.get("probe") or {}).get("cost") or {}
    return {"ticket": ticket, "status": said.get("status"), "run": said.get("run_id"), "artifact": said.get("artifact"),
            "failed": said.get("failed") or [], "detail": said.get("detail") or "", "seconds": seconds,
            "usd": float(cost.get("money_usd") or 0.0), "model_calls": int(cost.get("model_calls") or 0),
            "tool_calls": int(cost.get("tool_calls") or 0), "attempts": int(cost.get("attempts") or 0)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("snap", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--cap", type=float, required=True, help="dollars: nothing is run once the ledger holds this much")
    parser.add_argument("--tickets", type=int, nargs="+", required=True)
    parser.add_argument("--package", type=Path, default=ROOT / "projects" / "queue-patrol")
    parser.add_argument("--note", default="", help="a word for the ledger: which column or round this is")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for n in args.tickets:
        kept = args.out / f"{n}.json"
        if kept.exists():
            continue
        if spent(args.out) >= args.cap:
            print(f"stopped before ticket {n}: the ledger holds {spent(args.out):.4f} of {args.cap:.2f} USD")
            sys.exit(4)
        row = run(args.package, args.snap, args.state, n)
        kept.write_text(json.dumps(row, ensure_ascii=False, indent=1) + "\n")
        with (args.out / "ledger.jsonl").open("a") as ledger:
            ledger.write(json.dumps({"ticket": n, "note": args.note, "status": row["status"], "usd": row["usd"],
                                     "model_calls": row["model_calls"], "seconds": row["seconds"]}) + "\n")
        verdict = (row["artifact"] or {}).get("verdict") if isinstance(row["artifact"], dict) else None
        print(f"{n}: {row['status']} {verdict or ''} {row['usd']:.4f} USD, {row['model_calls']} calls, {row['seconds']} s")
    print(f"ledger: {spent(args.out):.4f} USD")
