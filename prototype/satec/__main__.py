"""Command line.

    python -m satec run PROJECT.yaml [--state DIR] [--human auto|ask]
    python -m satec run PROJECT.json [the options of exec]
    python -m satec fleet --state DIR
    python -m satec history --state DIR NAME
    python -m satec rollback PROJECT.yaml --state DIR NAME VERSION --authority ID
    python -m satec contrast [N ...]
    python -m satec exec PROJECT.json [--plan] [--replay FILE | --live] [--var NAME=VALUE ...]
                                       (the same as run, for a JSON file)
    python -m satec build PACKAGE --out DIR [--strict] [--no-verify]
    python -m satec convert DOC.md --out PACKAGE
    python -m satec regress DIR
    python -m satec evals [--suite NAME ...] [--json FILE]   every recorded case, offline
    python -m satec answer --state DIR [--json ANSWER]     answer a question a run asked
    python -m satec correct PROJECT.json --state DIR [RUN --by ID --note TEXT [--input NAME=PATH]
                                       [--expected NAME=PATH]]   correct a delivered run
    python -m satec --version

Installed with pip, `satec` is the same command.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import tempfile
from pathlib import Path

from . import __version__
from .checkout import CheckoutMissing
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
    print_model_calls(system.runtime)
    print("\n=== Adoptions ===")
    for r in system.gate.records or [{"proposal": "-", "outcome": "none"}]:
        print(f"{r['proposal']}: {r['outcome']}" + (f" -> {r['key']}@{r['version']}"
                                                     if r.get("version") else ""))
    print("\n=== Fleet view (aggregate over stamped probes) ===")
    print_fleet(state)
    print(f"\nbudget spent: {system.runtime.budget.snapshot()}")
    print(f"state dir: {state}")
    return 0 if out.status == "delivered" else 1


def print_model_calls(runtime):
    """Every model call of the run, as the provider recorded it and Runtime timed it. With the
    stub the tokens are counted words and the price is the project's made-up one; with a real
    model they are the provider's own numbers."""
    calls = runtime.model_log
    print("\n=== Model calls (provider record, timed and charged by Runtime) ===")
    for c in calls:
        print(f"{c['run']:16} {c['where']:42} {c['served_model']:20} in {c['input_tokens']:>5} "
              f"out {c['output_tokens']:>4}  ${c['cost_usd']:.4f}  dur {c['duration_s']:.3f}s  "
              f"id {c['request_id'] or '-'}")
    if not calls:
        print("none")
        return
    bases = sorted({c["cost_basis"] for c in calls if c.get("cost_basis")})
    print(f"total: {len(calls)} calls, tokens in {sum(c['input_tokens'] for c in calls)} out "
          f"{sum(c['output_tokens'] for c in calls)}, cost ${sum(c['cost_usd'] for c in calls):.4f}"
          f", dur {sum(c['duration_s'] for c in calls):.3f}s")
    print(f"provider: {calls[0]['provider']}; served by: "
          f"{', '.join(sorted({c['served_model'] for c in calls}))}; cost basis: {'; '.join(bases)}; "
          f"sampling: {calls[0]['sampling']}")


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


def answer_main(argv=None) -> int:
    """Show the oldest open question in STATE/human and write the answer file. With --json the
    answer is given on the command line (a script or another session); without it, it is asked
    on the Terminal: a choice and a note, or one answer per question when the point asks some."""
    from .hurm.human import open_questions
    ap = argparse.ArgumentParser(prog="python -m satec answer")
    ap.add_argument("--state", required=True, type=Path, help="the run's state directory")
    ap.add_argument("--json", help="the answer, a JSON object")
    ap.add_argument("--list", action="store_true", help="only list the open questions")
    a = ap.parse_args(argv)
    d = a.state / "human" if (a.state / "human").is_dir() else a.state
    waiting = open_questions(d)
    if a.list or not waiting:
        for q in waiting:
            print(q)
        if not waiting:
            print(f"no open question in {d}")
        return 0
    qpath = waiting[0]
    q = json.loads(qpath.read_text())
    print(f"[H] {q['point']} (for {q['authority']}; waits {q['timeout_s']:g}s, then {q['on_timeout']})")
    print(json.dumps(q["question"], indent=2, ensure_ascii=False)[:6000])
    if a.json is not None:
        answer = json.loads(a.json)
    else:
        asks = (q["question"].get("questions") or {}) if isinstance(q["question"], dict) else {}
        asks = asks.get("questions", asks) if isinstance(asks, dict) else asks
        if isinstance(asks, list) and asks:
            answer = {"choice": "answered", "answers": {}}
            for item in asks:
                got = input(f"[H] {item.get('id')}: {item.get('ask')} [{item.get('default', '')}] ").strip()
                answer["answers"][item.get("id")] = got or "use your default"
        else:
            choice = input("[H] approve/reject [reject]? ").strip() or "reject"
            answer = {"choice": choice, "note": input("[H] note: ").strip(), "by": q["authority"]}
    (d / q["answer_file"]).write_text(json.dumps(answer, ensure_ascii=False, indent=2) + "\n")
    print(f"[H] answer written: {d / q['answer_file']}")
    return 0


def main(argv=None) -> int:
    try:
        return _main(argv)
    except CheckoutMissing as e:                   # installed, and run outside a checkout
        print(f"satec: {e}", file=sys.stderr)
        return 2


# command -> (module, function, what it does): each parses its own options
HANDED_ON = {
    "exec": (".execjson", "main", "run a JSON project file (run does the same for a .json file)"),
    "build": (".build", "main", "build a package into a project file, and run its replay set"),
    "regress": (".build", "regress_main", "run a built directory's replay set, offline"),
    "evals": (".evals", "main", "every recorded case in the prototype, offline"),
    "convert": (".convert", "main", "a doc in the retired single-document form, to a package"),
    "answer": (".__main__", "answer_main", "answer a question a run asked"),
    "correct": (".correct", "main", "the owner corrects a delivered run"),
}


def _main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["run"] and argv[1:2] and argv[1].endswith(".json"):
        argv[0] = "exec"                           # a JSON project file: the same engine
    if argv[:1] and argv[0] in HANDED_ON:          # a command with its own options, handed its arguments
        module, fn, _ = HANDED_ON[argv[0]]
        return getattr(importlib.import_module(module, __package__), fn)(argv[1:])
    ap = argparse.ArgumentParser(prog="python -m satec")
    ap.add_argument("--version", action="version", version=f"satec {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, (_, _, what) in HANDED_ON.items():  # listed here, so --help shows every command
        sub.add_parser(name, help=what, add_help=False)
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
    al = sub.add_parser("alive", help="who is alive: heartbeats, with silence counted as absence")
    al.add_argument("--state", required=True)
    al.add_argument("--stale-after", type=float, default=300.0, metavar="SECONDS")
    au = sub.add_parser("audit", help="run an auditor the project file declares")
    au.add_argument("project")
    au.add_argument("auditor")
    au.add_argument("--state", required=True)
    sg = sub.add_parser("signal", help="leave a signal for a running system")
    sg.add_argument("signal", choices=("stop", "hibernate", "clear"))
    sg.add_argument("--state", required=True)
    sg.add_argument("--by", default="operator")
    q = sub.add_parser("queue", help="schedule runs: add an entry, list, or run what is due")
    q.add_argument("action", choices=("add", "list", "tick"))
    q.add_argument("project", nargs="?")
    q.add_argument("--state", required=True, help="the scheduler's directory")
    q.add_argument("--every", type=float, metavar="SECONDS")
    q.add_argument("--in", dest="delay", type=float, default=0.0, metavar="SECONDS")
    q.add_argument("--name")
    q.add_argument("--var", action="append", default=[], metavar="NAME=VALUE",
                   help="a JSON project file: a run variable, kept for every run of the entry")
    q.add_argument("--live", action="store_true", help="a JSON project file: run with real model clients")
    q.add_argument("--repo", help="a JSON project file: the directory of its tools")
    args = ap.parse_args(argv)
    if args.cmd == "alive":
        from .hurm.runtime import liveness
        print(f"{'agent':14} {'state':7} {'stage':8} {'run':18} {'task':6} age")
        for r in liveness(args.state, stale_after_s=args.stale_after):
            print(f"{r['agent']:14} {r['state']:7} {r['stage']:8} {r['run']:18} "
                  f"{str(r['task']):6} {r['age_s']:.0f}s")
        return 0
    if args.cmd == "audit":
        system = System(args.project, args.state, emit=lambda m: None)
        rep = system.audit(args.auditor)
        print(f"auditor {rep['auditor']}: access {', '.join(rep['access']) or 'none'}")
        for row in rep["checks"]:
            print(f"{row['id']} {row['result']:12} {row['what']}  [{row['note']}]")
        return 1 if rep["failed"] else 0
    if args.cmd == "signal":
        p = Path(args.state) / "runtime" / "control.json"
        if args.signal == "clear":
            p.unlink(missing_ok=True)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"signal": args.signal, "by": args.by}))
        print(f"signal: {args.signal}")
        return 0
    if args.cmd == "queue":
        import time
        from .schedule import Scheduler
        sch = Scheduler(args.state)
        if args.action == "add":
            if not args.project:
                ap.error("queue add needs a project file")
            run_args = None
            if args.project.endswith(".json"):
                run_args = {"vars": dict(v.split("=", 1) for v in args.var), "live": args.live,
                            "repo": str(Path(args.repo).resolve()) if args.repo else None}
            row = sch.submit(args.project, not_before=time.time() + args.delay,
                             every_s=args.every, name=args.name, run_args=run_args)
            print(f"{row['id']} {row['name']} queued")
        elif args.action == "tick":
            sch.tick(lambda project, state: System(project, state))
        for r in sch.entries():
            print(f"{r['id']} {r['name']:20} {r['status']:7} attempts {r['attempts']} "
                  f"runs {len(r['history'])}" + (f" every {r['every_s']:g}s" if r["every_s"] else ""))
        return 0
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
