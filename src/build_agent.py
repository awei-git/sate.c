#!/usr/bin/env python3
"""Build one agent from a project package.

    python src/build_agent.py projects/single-agent             build it and say what was built
    python src/build_agent.py projects/single-agent --regress   run its regression cases, offline
    python src/build_agent.py projects/single-agent --case ID   run one case and print its Output
    python src/build_agent.py projects/single-agent --run '{"order": "A-17", "amount": 30}' --state DIR
                                                                run one task with the package's model

One agent is one role, the four stages of its lifecycle, and its interface to HURM. Each part is
built by the file that owns it, from its own part of the package:

    hurm/human.py, tooluse.py, runtime.py, memory.py     the `hurm` part
    sate/recreate.py, act.py, evaluate.py, improve.py    the agent's `sate` part
    satec/worker.py (or another role)                    the agent's role
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import package as packages                                   # noqa: E402
from agent import Agent                                      # noqa: E402
from hurm import human, memory, runtime, tooluse             # noqa: E402
from interface import Hurm, Interface                        # noqa: E402
from records import PackageError, Stop                       # noqa: E402
from sate import act, evaluate, improve, recreate            # noqa: E402
from satec import ROLES                                      # noqa: E402
from system import System                                    # noqa: E402


# A copy of a system built to run one case is a trial copy (trial = 1): it runs no improvement loop.
# A trial copy may itself build copies (trial = 2), to calibrate a judge; those build none.
DEPTH = 2


def hurm_base(package: dict, package_dir, state_dir, replies=None, answers=None, overrides=None) -> Hurm:
    """The four supports, each built from its own part of the package."""
    spec, package_dir, state_dir = package["hurm"], Path(package_dir), Path(state_dir)
    world = state_dir / "world"
    if not world.exists():                       # the environment the system's tools act on
        if (package_dir / "world").is_dir():
            shutil.copytree(package_dir / "world", world)
        else:
            world.mkdir(parents=True)
    h = human.build(spec["human"], state_dir, answers)
    return Hurm(human=h,
                tooluse=tooluse.build(spec["tooluse"], package_dir),
                runtime=runtime.build(spec["runtime"], package_dir, state_dir, h, replies, name=package["name"]),
                memory=memory.build(spec["memory"], package_dir, state_dir, spec["human"]["protected"], overrides),
                world=world)


def agent(spec: dict, hurm: Hurm, contact=None, trial: int = 0) -> Agent:
    """One agent: its role, its four stages, its interface."""
    s = spec["sate"]
    iface = Interface(spec["name"], hurm, s["recreate"]["reads"], s["recreate"]["writes"], s["recreate"]["tools"], contact)
    return Agent(spec["name"], ROLES[spec["role"]].build(spec),
                 recreate.build(s["recreate"]), act.build(s["act"]), evaluate.build(s["evaluate"]),
                 improve.build({"n": 1} if trial else s["improve"]), iface)   # a trial copy runs no improvement loop


def build(package_dir, state_dir=None, replies=None, answers=None, overrides=None, trial=0) -> System:
    package = packages.load(package_dir)
    if len(package["agents"]) != 1 or package["systems"]:
        raise PackageError(f"{package_dir}: build_agent.py builds a package of exactly one agent and no child system; "
                           "build this one with build_multi_agents.py or build_agentic_system.py")
    state_dir = state_dir or tempfile.mkdtemp(prefix=f"satec-{package['name']}-")
    hurm = hurm_base(package, package_dir, state_dir, replies, answers, overrides)
    one = agent(package["agents"][0], hurm, trial=trial)
    if trial < DEPTH:
        hurm.runtime.rebuild = rebuilder(build, package_dir, hurm, trial)
    return System(package["name"], package, hurm, {one.name: one}, None, {})


# -- the command line, shared by the three build files

def describe(system: System, depth: int = 0) -> list:
    pad, hurm = "  " * depth, system.hurm
    lines = [f"{pad}{system.name}: {system.package['goal']}",
             f"{pad}  humans: " + ", ".join(f"{a} ({len(s['holds'])} judgment points)" for a, s in hurm.human.authorities.items()),
             f"{pad}  budget: " + ", ".join(f"{d} warn {l['warning']:g} cap {l['hard_cap']:g}" for d, l in hurm.runtime.budget.lines.items()),
             f"{pad}  protected: " + ", ".join(hurm.human.protected)]
    for name, a in system.agents.items():
        mark = " <- entry" if name == system.entry else ""
        lines.append(f"{pad}  {a.role.name} {name}{mark}: tools [{', '.join(a.interface.tools)}], "
                     f"reads [{', '.join(a.interface.reads)}], writes [{', '.join(a.interface.writes)}], "
                     f"{len(a.evaluate.spec['criteria'])} criteria, improve n={a.improve.n}")
    for child in system.children.values():
        lines += describe(child, depth + 1)
    return lines


def rebuilder(build_fn, package_dir, hurm: Hurm, trial: int):
    """How Runtime gets a fresh copy of this system for one case: the package, with every
    definition as it stands in this system now, and the case's own overrides on top."""
    def rebuild(state_dir, overrides=None, replies=None, answers=None):
        now = hurm.memory.definitions()
        for source, names in (overrides or {}).items():
            now.setdefault(source, {}).update(names)
        return build_fn(package_dir, state_dir, replies=replies, answers=answers, overrides=now, trial=trial + 1)
    return rebuild


def replay(build_fn, package_dir, case: dict):
    """Run one recorded case whole, in a state of its own, and return its Output. Unlike a
    regression case run by Runtime, this is the full system: its improvement loop is on."""
    with tempfile.TemporaryDirectory(prefix="satec-case-") as tmp:
        for name, content in (case.get("world") or {}).items():
            (Path(tmp) / "world").mkdir(exist_ok=True)
            (Path(tmp) / "world" / name).write_text(json.dumps(content))
        system = build_fn(package_dir, tmp, replies=case.get("replies") or {}, answers=case.get("human") or {})
        return system.run(case["payload"], to=case.get("to"))


def main(build_fn, argv=None) -> int:
    parser = argparse.ArgumentParser(description=sys.modules[build_fn.__module__].__doc__.split("\n\n")[0])
    parser.add_argument("package", help="the project package: a folder with a package.json")
    parser.add_argument("--regress", action="store_true", help="run the regression cases on their recorded replies")
    parser.add_argument("--live", action="store_true", help="with --regress: the models the package names answer")
    parser.add_argument("--case", help="replay one recorded case or run, by id or by file, and print its Output")
    parser.add_argument("--run", metavar="JSON", help="run one task with the model the package names")
    parser.add_argument("--state", help="where the system keeps its state (default: a new temporary folder)")
    args = parser.parse_args(argv)
    try:
        system = build_fn(args.package, args.state)
        if args.regress:
            results = system.regress(live=args.live)
            for r in results:
                print(f"  {'ok  ' if r['passed'] else 'FAIL'} {r['id']}: {r['status']}" +
                      "".join(f"\n       {p}" for p in r["problems"]) +
                      (f"\n       it said: {r['detail']}" if r["problems"] and r["detail"] else "") +
                      "".join(f"\n       {f['criterion']} saw: {json.dumps(f['observation'], ensure_ascii=False, default=str)[:400]}"
                              for f in (r["failed"] if r["problems"] else [])))
            print(f"{system.name}: {sum(r['passed'] for r in results)} of {len(results)} cases pass")
            if args.live:
                spent = system.hurm.runtime.budget.spent
                print(f"spent: {spent.get('money_usd', 0):.4f} USD, {spent.get('model_calls', 0):g} model calls")
            return 0 if all(r["passed"] for r in results) else 1
        if args.case:
            case = next((c for c in system.hurm.runtime.cases() if c["id"] == args.case), None)
            recorded = next((p for p in (Path(args.package) / "runs" / f"{args.case}.json", Path(args.case))
                             if p.is_file()), None)
            if case is None and recorded:                        # a recorded run, kept outside the regression set
                case = json.loads(recorded.read_text())
            if case is None:
                raise PackageError(f"no case or recorded run {args.case!r} in this package, and no such file")
            out = replay(build_fn, args.package, case)
            print(json.dumps(out.as_dict(), ensure_ascii=False, indent=1, default=str))
            return 0 if out.status == "accepted" else 2
        if args.run:
            out = system.run(json.loads(args.run))
            print(json.dumps(out.as_dict(), ensure_ascii=False, indent=1, default=str))
            return 0 if out.status == "accepted" else 2
        print("\n".join(describe(system)))
        return 0
    except Stop as stop:
        print(f"{type(stop).__name__}: {stop}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main(build))
