"""Orchestrator: plan, assign, collect, combine.

Reads one agent of a project package whose `role` is `orchestrator`:

    {"name": "lead", "role": "orchestrator", "fan_out": 4, "sate": {...}}

It owns bounded coordination. Its work is done through delegate tools: every assignment it makes
is a tool call that goes through C (satec/interaction.py), and `fan_out` is the most assignments
one run may make. It does not act on the world itself and does not edit a child's artifact. It
stops with a combined result, with every assignment it made accounted for.
"""
from __future__ import annotations

from records import Check
from sate import improve
from satec import Role

NAME = "orchestrator"
KEYS = ("fan_out",)


def accounted(agent, run, candidate) -> Check:
    """Process: every agent it assigned work to has, in the end, returned accepted work.
    Passing parts do not make a correct whole; that is what the package's own criteria check."""
    last = {}
    for r in agent.interface.hurm.runtime.logged("returns"):
        if r["sender_run"] == run.run_id:
            last[r["to"]] = r["status"]
    open_ = {to: status for to, status in last.items() if status != "accepted"}
    return Check("assignments-accounted", "process", not open_, {"returned": last, "not_accepted": open_}, by=NAME)


def settle(agent, run, candidate, verdict):
    improve.writeback(agent, run, "accepted", candidate.artifact, verdict)
    return candidate.artifact


def check(spec: dict, package: dict) -> list:
    errors, tools = [], {t["name"]: t for t in package["hurm"]["tooluse"]["tools"]}
    mine = [tools[n] for n in spec["sate"]["recreate"].get("tools", []) if n in tools]
    if not isinstance(spec.get("fan_out"), int) or isinstance(spec.get("fan_out"), bool) or spec["fan_out"] < 1:
        errors.append(f"{spec['name']}: an orchestrator declares `fan_out`, the most assignments one run may make")
    if not any(t["mode"] == "delegate" for t in mine):
        errors.append(f"{spec['name']}: an orchestrator with no delegate tool has nobody to assign work to")
    if any(t["mode"] == "act" for t in mine):
        errors.append(f"{spec['name']}: an orchestrator coordinates; an act tool belongs to the agent that owns the work")
    return errors


def build(spec: dict) -> Role:
    return Role(NAME, "bounded coordination", "a combined result, every assignment accounted for", settle,
                [accounted], {"fan_out": spec["fan_out"]})
