#!/usr/bin/env python3
"""Build one agent from a project package.

    python src/build_agent.py projects/repo-qa                        build it and say what was built
    python src/build_agent.py projects/repo-qa --world . --run '{"question": "Where are budgets checked?"}'
                                                                      run one task on the folder WORLD
    python src/build_agent.py projects/repo-qa --world DIR --regress --live
                                                                      run its regression cases on the models
    python src/build_agent.py projects/repo-qa --world DIR --regress --replies FILE
                                                                      the same, on recorded replies
    python src/build_agent.py projects/repo-qa --case FILE            replay one recorded run

One agent is one role, the four stages of its lifecycle, and its interface to HURM. Each part is
built by the file that owns it, from its own file of the package:

    hurm/human.py, tooluse.py, runtime.py, memory.py     human.yaml, tooluse.yaml, runtime.yaml, memory.yaml
    sate/recreate.py, act.py, evaluate.py, improve.py    the four stages in agents/<name>.yaml
    satec/worker.py (or another role)                    the role in agents/<name>.yaml

The world is the folder the system's tools read and write. A run acts on it; a regression case
runs on a copy of it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import package as packages                                   # noqa: E402
from agent import Agent                                      # noqa: E402
from hurm import human, memory, runtime, sandbox, tooluse    # noqa: E402
from hurm.runtime import case_world                          # noqa: E402
from interface import Hurm, Interface                        # noqa: E402
from records import PackageError, Stop                       # noqa: E402
from sate import act, evaluate, improve, recreate            # noqa: E402
from satec import ROLES                                      # noqa: E402
from system import System                                    # noqa: E402


# In the definitions a trial copy is built with, this key holds a child system's own, by its name.
SYSTEMS = "systems"

# A copy of a system built to run one case is a trial copy (trial = 1): it runs no improvement loop.
# A trial copy may itself build copies (trial = 2), to calibrate a judge; those build none.
DEPTH = 2


def hurm_base(package: dict, state_dir, world=None, replies=None, answers=None, overrides=None, recorded=None) -> Hurm:
    """The four supports, each built from its own file of the package."""
    spec, state_dir = package["hurm"], Path(state_dir)
    overrides = {k: v for k, v in (overrides or {}).items() if k != SYSTEMS}     # a child's are its own
    world = Path(world) if world else state_dir / "world"
    world.mkdir(parents=True, exist_ok=True)
    h = human.build(spec["human"], state_dir, answers)
    r = runtime.build(spec["runtime"], package["cases"], state_dir, h, replies, name=package["name"],
                      world=world, recorded=recorded)
    u = tooluse.build(spec["tooluse"], package.get("oracles"), package.get("home"))
    u.runtime = r
    prompts = {a["name"]: a["sate"]["act"]["prompt"] for a in package["agents"]}
    return Hurm(human=h, tooluse=u, runtime=r,
                memory=memory.build(spec["memory"], state_dir, spec["human"]["protected"], overrides, prompts),
                world=world)


def agent(spec: dict, hurm: Hurm, contact=None, trial: int = 0) -> Agent:
    """One agent: its role, its four stages, its interface."""
    s = spec["sate"]
    iface = Interface(spec["name"], hurm, s["recreate"]["reads"], s["recreate"]["writes"], s["recreate"]["tools"], contact)
    return Agent(spec["name"], ROLES[spec["role"]].build(spec),
                 recreate.build(s["recreate"]), act.build(s["act"]), evaluate.build(s["evaluate"]),
                 improve.build({"n": 1} if trial else s["improve"]), iface)   # a trial copy runs no improvement loop


def build(package_dir, state_dir=None, world=None, replies=None, answers=None, overrides=None, trial=0,
          recorded=None) -> System:
    package = packages.load(package_dir)
    if len(package["agents"]) != 1 or package["systems"]:
        raise PackageError(f"{package_dir}: build_agent.py builds a package of exactly one agent and no child system; "
                           "build this one with build_multi_agents.py or build_agentic_system.py")
    state_dir = state_dir or tempfile.mkdtemp(prefix=f"satec-{package['name']}-")
    hurm = hurm_base(package, state_dir, world, replies, answers, overrides, recorded)
    one = agent(package["agents"][0], hurm, trial=trial)
    hurm.runtime.package_dirs = (Path(package_dir).resolve(),)
    if trial < DEPTH:
        hurm.runtime.rebuild = rebuilder(build, package_dir, hurm, trial)
    if not trial:                                   # a fix goes to the package itself, never from a copy
        hurm.human.package_dir = Path(package_dir)
    return System(package["name"], package, hurm, {one.name: one}, None, {})


# -- the command line, shared by the three build files

def describe(system: System, depth: int = 0) -> list:
    pad, hurm = "  " * depth, system.hurm
    humans = ", ".join(f"{a} ({len(s['holds'])} judgment points)" for a, s in hurm.human.authorities.items())
    budget = ", ".join(f"{d} warn {line['warning']:g} cap {line['hard_cap']:g}"
                       for d, line in hurm.runtime.budget.lines.items())
    lines = [f"{pad}{system.name}: {system.package['goal']}",
             f"{pad}  humans: {humans}",
             f"{pad}  budget: {budget}",
             f"{pad}  protected: " + (", ".join(hurm.human.protected) or "none"),
             f"{pad}  commands: held by {sandbox.backend()}" + (" (nothing holds them on this machine)"
                                                              if sandbox.backend() == "none" else ""),
             f"{pad}  tools: " + ", ".join(f"{t.name} ({t.kind})" for t in hurm.tooluse.tools.values())]
    if system.package.get("handoffs"):
        lines.append(f"{pad}  handoffs: at most {hurm.runtime.budget.lines['handoffs']['hard_cap']:g} a task, "
                     f"loops {system.package['handoffs']['loops']}")
    for name, a in system.agents.items():
        mark = " <- entry" if name == system.entry else ""
        lines.append(f"{pad}  {a.role.name} {name}{mark}: tools [{', '.join(a.interface.tools)}], "
                     f"reads [{', '.join(a.interface.reads)}], writes [{', '.join(a.interface.writes)}], "
                     f"{len(a.evaluate.spec['criteria'])} criteria, improve n={a.improve.n}")
    for child in system.children.values():
        lines += describe(child, depth + 1)
    return lines


def standing(system) -> dict:
    """Every definition as it stands in SYSTEM now, its child systems' under `systems` by name."""
    now = system.hurm.memory.definitions()
    if system.children:
        now[SYSTEMS] = {name: standing(child) for name, child in system.children.items()}
    return now


def rebuilder(build_fn, package_dir_, hurm: Hurm, trial: int, children=None):
    """How Runtime gets a fresh copy of this system for one case: the package, with every
    definition as it stands now in this system and in each system under it (CHILDREN), and the
    case's own overrides on top (a child's under `systems`, by its name). Given a `package_dir`,
    the copy is built from that folder instead (a candidate tree, sate/tree.py)."""
    def rebuild(state_dir, world=None, overrides=None, replies=None, answers=None, package_dir=None):
        if package_dir is not None:                  # a candidate tree: built as it is, and nothing laid over it
            unit = build_fn(package_dir, state_dir, world=world, replies=replies, answers=answers, overrides=None,
                            trial=trial + 1, recorded=hurm.runtime.recorded)
            _as_here(unit, hurm.runtime.package_dirs, hurm.runtime.package_places(),
                     (sandbox.state_root(hurm.runtime.dir.parent), *hurm.runtime.states))
            return unit
        now = hurm.memory.definitions()
        if children:
            now[SYSTEMS] = {name: standing(child) for name, child in children.items()}
        _lay_over(now, overrides or {})
        unit = build_fn(package_dir_, state_dir, world=world, replies=replies, answers=answers, overrides=now,
                        trial=trial + 1, recorded=hurm.runtime.recorded)
        _as_here(unit, hurm.runtime.package_dirs, hurm.runtime.package_places(),
                 (sandbox.state_root(hurm.runtime.dir.parent), *hurm.runtime.states))
        return unit
    return rebuild


def _as_here(unit, package_dirs: tuple, places: list, states: tuple = ()):
    """A copy built to run one case hides what the system it is a copy of hides: every package of
    the tree, each at its place in the copy's world, which is a copy of this one's, and STATES,
    the state of the system it is a copy of."""
    runtime = unit.hurm.runtime
    runtime.package_dirs, runtime.places, runtime.states = tuple(package_dirs), list(places), tuple(states)
    for child in unit.children.values():
        _as_here(child, package_dirs, places, states)


def _lay_over(now: dict, overrides: dict):
    for source, names in overrides.items():
        if source == SYSTEMS:
            for child, theirs in names.items():
                _lay_over(now.setdefault(SYSTEMS, {}).setdefault(child, {}), theirs)
        else:
            now.setdefault(source, {}).update(names)


def read_data(path) -> dict:
    """A recorded run or a file of recorded replies: YAML (JSON is YAML too)."""
    path = Path(path)
    if not path.is_file():
        raise PackageError(f"{path}: no such file")
    return packages._load(path)


def replay(build_fn, package_dir, case: dict, world=None, recorded=None, state=None):
    """Run one recorded run whole, on a copy of the world, and return its Output. Unlike a
    regression case run by Runtime, this is the full system: its improvement loop is on. The copy
    leaves out STATE, the state directory the command was given, and the packages are hidden at
    the places they have in the world."""
    with tempfile.TemporaryDirectory(prefix="satec-case-") as tmp:
        copy = case_world(Path(tmp), Path(world) if world else None, case,
                          leave=sandbox.state_root(state) if state else None)
        system = build_fn(package_dir, Path(tmp) / "state", world=copy, replies=case.get("replies") or {},
                          answers=case.get("human") or {}, recorded=recorded)
        dirs = system.hurm.runtime.package_dirs
        real = Path(os.path.realpath(world)) if world else None
        places = [p.relative_to(real) for p in (Path(os.path.realpath(d)) for d in dirs)
                  if real is not None and (p == real or real in p.parents)]
        _as_here(system, dirs, places, (sandbox.state_root(state),) if state else ())
        return system.run(case["payload"], to=case.get("to"))


def main(build_fn, argv=None) -> int:
    parser = argparse.ArgumentParser(description=sys.modules[build_fn.__module__].__doc__.split("\n\n")[0])
    parser.add_argument("package", help="the project package: a folder with a system.yaml")
    parser.add_argument("--world", help="the folder the system's tools read and write (default: an empty one)")
    parser.add_argument("--run", metavar="JSON", help="run one task on the world, with the models the package names")
    parser.add_argument("--conversation", metavar="ID", help="with --run and --state: the exchange this task is part of; "
                                                             "it starts at the agent that finished the last task of it")
    parser.add_argument("--regress", action="store_true", help="run the regression cases, each on a copy of the world")
    parser.add_argument("--live", action="store_true", help="with --regress: the models the package names answer")
    parser.add_argument("--replies", metavar="FILE", help="recorded replies by case id (YAML), for --regress and for a judge's calibration")
    parser.add_argument("--case", metavar="FILE", help="replay one recorded run (YAML) and print its Output")
    parser.add_argument("--state", help="where the system keeps its state (default: a new temporary folder)")
    parser.add_argument("--errors", action="store_true", help="list the errors written down in the state and not fixed yet")
    parser.add_argument("--fix", action="store_true", help="hand each open error to its Evolver once (after --regress, if both)")
    parser.add_argument("--wrong", metavar="RUN", help="say that an accepted run was wrong: written down as an error (before --fix, if both)")
    parser.add_argument("--why", metavar="TEXT", help="with --wrong: what was wrong with it")
    parser.add_argument("--expect", metavar="JSON", help="with --wrong: what the output should have held, as the `expect` of a case")
    args = parser.parse_args(argv)
    try:
        recorded = read_data(args.replies) if args.replies else None
        if args.case:                               # a replay builds its own copy; nothing else is built
            out = replay(build_fn, args.package, read_data(args.case), args.world, recorded, state=args.state)
            print(json.dumps(out.as_dict(), ensure_ascii=False, indent=1, default=str))
            return 0 if out.status == "accepted" else 2
        system = build_fn(args.package, args.state, world=args.world, recorded=recorded)
        if args.wrong:
            try:
                expect = json.loads(args.expect) if args.expect is not None else None
            except ValueError as problem:
                raise PackageError(f"--expect is not JSON: {problem}")
            error = system.wrong(args.wrong, args.why or "", expect)
            print(f"  {error['id']}: {args.wrong} said wrong, " + (f"a change is held to case {error['case']['id']}"
                                                                  if error.get("case") else "with nothing a change is held to"))
            if not (args.regress or args.fix):
                return 0
        if args.regress:
            if not args.live and recorded is None:
                raise PackageError("--regress runs on the models (--live) or on recorded replies (--replies FILE)")
            results = system.regress(live=args.live)
            for r in results:
                print(f"  {'ok  ' if r['passed'] else 'FAIL'} {r['id']}: {r['status']}" +
                      "".join(f"\n       {p}" for p in r["problems"]) +
                      (f"\n       it said: {r['detail']}" if r["problems"] and r["detail"] else "") +
                      "".join(f"\n       {f['criterion']} saw: {json.dumps(f['observation'], ensure_ascii=False, default=str)[:400]}"
                              if "criterion" in f else f"\n       {json.dumps(f, ensure_ascii=False, default=str)[:400]}"
                              for f in (r["failed"] if r["problems"] else [])))
            print(f"{system.name}: {sum(r['passed'] for r in results)} of {len(results)} cases pass")
            if args.live:
                spent = system.hurm.runtime.budget.spent
                print(f"spent: {spent.get('money_usd', 0):.4f} USD, {spent.get('model_calls', 0):g} model calls")
            if not args.fix:
                return 0 if all(r["passed"] for r in results) else 1
        if args.fix:
            tried = system.fix()
            for t in tried:
                said = ("fixed " if t.get("adopted") else "closed" if t.get("closed") else
                        "PR    " if t.get("pull_request") else "issue " if t.get("issue") else "open  ")
                print(f"  {said} {t['error']}: " + str(t.get("pull_request") or t.get("issue") or
                                                       t.get("version") or t.get("why"))[:300])
            left = system.hurm.runtime.open_errors()
            waiting = [e for e in left if system.hurm.runtime.waiting(e["id"])]
            print(f"{system.name}: {len(left)} errors open, {len(waiting)} of them waiting for a human")
            return 0 if not left else 1
        if args.errors:
            for e in system.hurm.runtime.open_errors():
                where = f"case {e['case']['id']}" if e.get("case") else f"run {e['run']}"
                tries = [f for f in system.hurm.runtime.logged("fixes") if f["error"] == e["id"]]
                waits = system.hurm.runtime.waiting(e["id"])
                print(f"  {e['id']} {e['agent']} {e['status']} ({where}), {len(tries)} tries"
                      + (f", waiting: {waits}" if waits else "") + f": {str(e['detail'])[:200]}")
            return 0
        if args.run:
            out = system.run(json.loads(args.run), conversation=args.conversation)
            print(json.dumps(out.as_dict(), ensure_ascii=False, indent=1, default=str))
            return 0 if out.status == "accepted" else 2
        print("\n".join(describe(system)))
        return 0
    except Stop as stop:
        print(f"{type(stop).__name__}: {stop}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main(build))
