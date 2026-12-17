#!/usr/bin/env python3
"""Build an agentic system from a project package, whatever its shape.

    python src/build_agentic_system.py projects/release-desk                     build it and say what was built
    python src/build_agentic_system.py projects/release-desk --world . --run '{"range": "v0.1.0..HEAD"}'
    python src/build_agentic_system.py projects/release-desk --world DIR --regress --live

The options are the ones build_agent.py takes.

A package may name child packages under `systems` in system.yaml. Each child is built first, by
this same function, and then handed to the parent as a delegate tool. So a system is a system
while it runs and a tool when another system calls it, and a child may have children of its own.

Each child keeps its own HURM base: its own humans, tools, budget and memory. It works on the same
world as its parent. The parent reaches it only through the tool, with a budget and a timeout,
and is charged what the child spends.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_agent                                           # noqa: E402
import build_multi_agents                                    # noqa: E402
import package as packages                                   # noqa: E402
from records import PackageError                             # noqa: E402
from system import System                                    # noqa: E402


def build(package_dir, state_dir=None, world=None, replies=None, answers=None, overrides=None, trial=0,
          recorded=None, above=()) -> System:
    package_dir = Path(package_dir).resolve()
    if package_dir in above:
        raise PackageError(f"{package_dir}: a system cannot be its own child")
    package = packages.load(package_dir)
    state_dir = Path(state_dir or tempfile.mkdtemp(prefix=f"satec-{package['name']}-"))
    world = Path(world) if world else state_dir / "world"
    children = {}
    for name, folder in package["systems"].items():
        part = lambda given: None if given is None else (given.get(name) or {})   # noqa: E731  the child's own share
        mine = {k: v[name] for k, v in (recorded or {}).items() if isinstance(v, dict) and isinstance(v.get(name), dict)}
        theirs = ((overrides or {}).get(build_agent.SYSTEMS) or {}).get(name)        # a trial copy: the child's own
        children[name] = build(package_dir / folder, state_dir / "systems" / name, world, part(replies), part(answers),
                               theirs, trial, mine, above + (package_dir,))
        children[name].name = name
    system = build_multi_agents.assemble(package, state_dir, world, replies, answers, overrides, trial, children,
                                         recorded)
    tree = {package_dir, *above}.union(*(child.hurm.runtime.package_dirs for child in children.values()))
    _tell(system, tuple(sorted(tree)))              # no command of any system in the tree reads any of its packages
    if trial < build_agent.DEPTH:
        system.hurm.runtime.rebuild = build_agent.rebuilder(build, package_dir, system.hurm, trial, system.children)
    if not trial:                                   # a fix goes to the package itself, never from a copy
        system.hurm.human.package_dir = Path(package_dir)
    return system


def _tell(system, package_dirs: tuple):
    system.hurm.runtime.package_dirs = package_dirs
    for child in system.children.values():
        _tell(child, package_dirs)


if __name__ == "__main__":
    sys.exit(build_agent.main(build))
