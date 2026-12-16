#!/usr/bin/env python3
"""Build an agentic system from a project package, whatever its shape.

    python src/build_agentic_system.py projects/recursive-system             build it and say what was built
    python src/build_agentic_system.py projects/recursive-system --regress   run its regression cases, offline
    python src/build_agentic_system.py projects/recursive-system --case ID   run one case and print its Output
    python src/build_agentic_system.py projects/recursive-system --run JSON --state DIR

A package may name child packages under `systems`. Each child is built first, by this same
function, and then handed to the parent as a delegate tool. So a system is a system while it runs
and a tool when another system calls it, and a child may have children of its own.

Each child keeps its own HURM base: its own humans, tools, budget and memory. The parent reaches
it only through the tool, with a budget and a timeout, and is charged what the child spends.
"""
from __future__ import annotations

import functools
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_agent                                           # noqa: E402
import build_multi_agents                                    # noqa: E402
import package as packages                                   # noqa: E402
from records import PackageError                             # noqa: E402
from system import System                                    # noqa: E402


def build(package_dir, state_dir=None, replies=None, answers=None, overrides=None, trial=0, above=()) -> System:
    package_dir = Path(package_dir).resolve()
    if package_dir in above:
        raise PackageError(f"{package_dir}: a system cannot be its own child")
    package = packages.load(package_dir)
    state_dir = Path(state_dir or tempfile.mkdtemp(prefix=f"satec-{package['name']}-"))
    children = {}
    for name, folder in package["systems"].items():
        part = lambda given: None if given is None else (given.get(name) or {})   # noqa: E731  the child's own share
        children[name] = build(package_dir / folder, state_dir / "systems" / name, part(replies), part(answers),
                               None, trial, above + (package_dir,))
        children[name].name = name
    system = build_multi_agents.assemble(package, package_dir, state_dir, replies, answers, overrides, trial, children)
    if trial < build_agent.DEPTH:
        system.hurm.runtime.rebuild = functools.partial(build, package_dir, trial=trial + 1)
    return system


if __name__ == "__main__":
    sys.exit(build_agent.main(build))
