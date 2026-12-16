#!/usr/bin/env python3
"""Build a system of several agents from a project package.

    python src/build_multi_agents.py projects/multi-agents             build it and say what was built
    python src/build_multi_agents.py projects/multi-agents --regress   run its regression cases, offline
    python src/build_multi_agents.py projects/multi-agents --case ID   run one case and print its Output
    python src/build_multi_agents.py projects/multi-agents --run JSON --state DIR

Every agent is built exactly as build_agent.py builds one. What this file adds is C: the agents
share one HURM base, and each delegate tool that names an agent is connected to that agent
(satec/interaction.py), so that one agent hands work to another through a tool call with a
receipt, a budget and a timeout.
"""
from __future__ import annotations

import functools
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_agent                                           # noqa: E402
import package as packages                                   # noqa: E402
from records import PackageError                             # noqa: E402
from satec.interaction import Contact                        # noqa: E402
from system import System                                    # noqa: E402


def assemble(package: dict, package_dir, state_dir, replies=None, answers=None, overrides=None, trial=0,
             children=None) -> System:
    """Agents on one HURM base, in contact. CHILDREN are child systems already built."""
    hurm = build_agent.hurm_base(package, package_dir, state_dir, replies, answers, overrides)
    contact = Contact(hurm, package["name"])
    agents = {spec["name"]: build_agent.agent(spec, hurm, contact, trial) for spec in package["agents"]}
    contact.agents = agents
    for tool in hurm.tooluse.tools.values():
        if tool.mode == "delegate":
            hurm.tooluse.bind(tool.name, agents.get(tool.target) or (children or {})[tool.target])
    return System(package["name"], package, hurm, agents, contact, children or {})


def build(package_dir, state_dir=None, replies=None, answers=None, overrides=None, trial=0) -> System:
    package = packages.load(package_dir)
    if package["systems"]:
        raise PackageError(f"{package_dir}: this package has child systems; build it with build_agentic_system.py")
    state_dir = state_dir or tempfile.mkdtemp(prefix=f"satec-{package['name']}-")
    system = assemble(package, package_dir, state_dir, replies, answers, overrides, trial)
    if trial < build_agent.DEPTH:
        system.hurm.runtime.rebuild = functools.partial(build, package_dir, trial=trial + 1)
    return system


if __name__ == "__main__":
    sys.exit(build_agent.main(build))
