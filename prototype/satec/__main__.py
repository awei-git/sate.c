"""Command line.

    python -m satec run PROJECT.yaml [--state DIR] [--human auto|ask]
    python -m satec fleet --state DIR
    python -m satec history --state DIR NAME
    python -m satec rollback PROJECT.yaml --state DIR NAME VERSION --authority ID
    python -m satec contrast [N ...]
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .hurm.human import ConsoleHuman, ScriptedHuman
from .hurm.runtime import fleet_view
from .project import load_project
from .records import BindingError
from .system import System


def cmd_run(args) -> int:
    state = Path(args.state) if args.state else Path(tempfile.mkdtemp(prefix="satec-state-"))
    project = load_project(args.project)
    auth = project.hurm["human"]["authorities"]
    human = ConsoleHuman(auth) if args.human == "ask" else ScriptedHuman(auth)
    try:
        system = System(args.project, state, human=human)
        out = system.run()
    except BindingError as e:
        print(f"Create refused the input: {e}")
        return 2
    pr = out.evidence
    print("\n=== Delivery ===")
    print(f"status: {out.status}")
    if isinstance(out.artifact, dict) and out.artifact.get("text"):
        print(out.artifact["text"].rstrip())
    print("\n=== Evidence (stamped by the interface) ===")
    for k in ("cost", "elapsed", "eval_result", "bound_model", "error_class",
              "input_fingerprint", "no_output", "stamped_by"):
        print(f"{k}: {json.dumps(getattr(pr, k))}")
    print(f"tool_calls: {len(pr.tool_calls)} "
          f"({', '.join(sorted({c['tool'] for c in pr.tool_calls}))})")
    print("\n=== Adoptions ===")
    for r in system.gate.records or [{"proposal": "-", "outcome": "none"}]:
        print(f"{r['proposal']}: {r['outcome']}" + (f" -> {r['key']}@{r['version']}"
                                                     if r.get("version") else ""))
    print("\n=== Fleet view (aggregate over stamped probes) ===")
    print_fleet(state)
    print(f"\nbudget spent: {system.runtime.budget.snapshot()}")
    print(f"state dir: {state}")
    return 0 if out.status == "delivered" else 1


def print_fleet(state):
    rows = fleet_view(state)
    print(f"{'agent':12} {'role':13} {'runs':>4} {'deliv':>5} {'no_out':>6} {'calls':>5} "
          f"{'cost':>8}  errors")
    for r in rows:
        errs = ", ".join(f"{k}×{v}" for k, v in r["errors"].items()) or "-"
        print(f"{r['agent']:12} {r['role']:13} {r['runs']:>4} {r['delivered']:>5} "
              f"{r['no_output']:>6} {r['tool_calls']:>5} {r['cost']:>8.4f}  {errs}")


def cmd_history(args) -> int:
    p = Path(args.state) / "definitions" / f"{args.name}.json"
    print(p.read_text())
    return 0


def cmd_rollback(args) -> int:
    project = load_project(args.project)
    human = ScriptedHuman(project.hurm["human"]["authorities"])
    system = System(args.project, args.state, human=human)
    got = system.gate.rollback(args.name, args.version, args.authority)
    print(f"{args.name} now at {got['version']}: {got['params']}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m satec")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a system from its project file")
    r.add_argument("project")
    r.add_argument("--state", help="Memory/Runtime directory (default: a new temp dir)")
    r.add_argument("--human", choices=("auto", "ask"), default="auto",
                   help="auto = scripted approvals, printed; ask = prompt on stdin")
    f = sub.add_parser("fleet", help="aggregate the stamped probes in a state dir")
    f.add_argument("--state", required=True)
    h = sub.add_parser("history", help="show a definition's versions")
    h.add_argument("name")
    h.add_argument("--state", required=True)
    rb = sub.add_parser("rollback", help="roll a definition back (human authority)")
    rb.add_argument("project")
    rb.add_argument("name")
    rb.add_argument("version")
    rb.add_argument("--state", required=True)
    rb.add_argument("--authority", required=True)
    c = sub.add_parser("contrast", help="wrong and right, side by side: one situation, two systems")
    c.add_argument("cases", nargs="*", type=int, help="case numbers (default: all)")
    args = ap.parse_args(argv)
    if args.cmd == "contrast":
        from .contrast import CASES, main as contrast
        bad = [n for n in args.cases if not 1 <= n <= len(CASES)]
        if bad:
            ap.error(f"no case {bad[0]}; there are {len(CASES)}")
        return contrast(args.cases or None)
    if args.cmd == "fleet":
        print_fleet(args.state)
        return 0
    return {"run": cmd_run, "history": cmd_history, "rollback": cmd_rollback}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
