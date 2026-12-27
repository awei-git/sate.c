#!/usr/bin/env python3
"""Build a system of several agents from a project package.

    python src/build_multi_agents.py projects/release-notes                     build it and say what was built
    python src/build_multi_agents.py projects/release-notes --world . --run '{"range": "v0.1.0..HEAD"}'
    python src/build_multi_agents.py projects/release-notes --world DIR --regress --live

The options are the ones build_agent.py takes.

Every agent is built exactly as build_agent.py builds one. What this file adds is C: the agents
share one HURM base, and each delegate tool that names an agent is connected to that agent
(satec/interaction.py), so that one agent hands work to another through a tool call with a
receipt, a budget and a timeout. A handoff tool needs no connecting: the system passes the task on.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_agent                                           # noqa: E402
import package as packages                                   # noqa: E402
from records import PackageError                             # noqa: E402
from satec.interaction import Contact                        # noqa: E402
from system import System                                    # noqa: E402


def assemble(package: dict, state_dir, world=None, replies=None, answers=None, overrides=None, trial=0,
             children=None, recorded=None) -> System:
    """Agents on one HURM base, in contact. CHILDREN are child systems already built."""
    hurm = build_agent.hurm_base(package, state_dir, world, replies, answers, overrides, recorded)
    contact = Contact(hurm, package["name"])
    agents = {spec["name"]: build_agent.agent(spec, hurm, contact, trial) for spec in package["agents"]}
    contact.agents, contact.loops = agents, (package.get("handoffs") or {}).get("loops")
    for tool in hurm.tooluse.tools.values():
        if tool.mode == "delegate":
            hurm.tooluse.bind(tool.name, agents.get(tool.target) or (children or {})[tool.target])
    return System(package["name"], package, hurm, agents, contact, children or {})


def build(package_dir, state_dir=None, world=None, replies=None, answers=None, overrides=None, trial=0,
          recorded=None) -> System:
    package = packages.load(package_dir)
    if package["systems"]:
        raise PackageError(f"{package_dir}: this package has child systems; build it with build_agentic_system.py")
    state_dir = state_dir or tempfile.mkdtemp(prefix=f"satec-{package['name']}-")
    system = assemble(package, state_dir, world, replies, answers, overrides, trial, recorded=recorded)
    system.hurm.runtime.package_dirs = (Path(package_dir).resolve(),)
    if trial < build_agent.DEPTH:
        system.hurm.runtime.rebuild = build_agent.rebuilder(build, package_dir, system.hurm, trial)
    if not trial:                                   # a fix goes to the package itself, never from a copy
        system.hurm.human.package_dir = Path(package_dir)
    return system


if __name__ == "__main__":
    sys.exit(build_agent.main(build))
