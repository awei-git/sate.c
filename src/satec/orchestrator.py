"""Orchestrator: plan, assign, collect, combine.

Reads one agent file whose `role` is `orchestrator`:

    role: orchestrator
    fan_out: 4
    recreate: ...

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
SHAPE = {"fan_out": "int"}


def accounted(agent, run, candidate) -> Check:
    """Process: every assignment of work it made in this run, by task id, came back accepted, or
    was retried by one that answers for it (`retry_of`). An assignment with no return is open, and
    so is a return with no assignment. Asking a judge or an Evolver is not work and is not counted.
    Passing parts do not make a correct whole; that is what the package's own criteria check."""
    runtime = agent.interface.hurm.runtime
    made = [a for a in runtime.logged("assignments") if a["sender_run"] == run.run_id and a.get("work", True)]
    back = {r["task_id"]: r for r in runtime.logged("returns") if r["sender_run"] == run.run_id}
    retried = {a["retry_of"]: a["task_id"] for a in made if a.get("retry_of")}
    ledger = {a["task_id"]: {"to": a["to"], "status": back[a["task_id"]]["status"] if a["task_id"] in back else "no return"}
              | ({"retried_by": retried[a["task_id"]]} if a["task_id"] in retried else {}) for a in made}
    open_ = {t: e for t, e in ledger.items() if e["status"] != "accepted" and "retried_by" not in e}
    every = {a["task_id"] for a in runtime.logged("assignments") if a["sender_run"] == run.run_id}
    stray = sorted(t for t in back if t not in every)
    return Check("assignments-accounted", "process", not open_ and not stray,
                 {"assignments": ledger, "not_accepted": open_, "returns_without_assignment": stray}, by=NAME)


def settle(agent, run, candidate, verdict):
    improve.writeback(agent, run, "accepted", candidate.artifact, verdict)
    return candidate.artifact


def check(spec: dict, package: dict) -> list:
    errors, tools = [], {t["name"]: t for t in package["hurm"]["tooluse"]["tools"]}
    mine = [tools[n] for n in spec["sate"]["recreate"].get("tools", []) if n in tools]
    kinds = [t["kind"] for t in mine]
    if not isinstance(spec.get("fan_out"), int) or isinstance(spec.get("fan_out"), bool) or spec["fan_out"] < 1:
        errors.append(f"{spec['name']}: an orchestrator declares `fan_out`, the most assignments one run may make")
    if "delegate" not in kinds:
        errors.append(f"{spec['name']}: an orchestrator with no delegate tool has nobody to assign work to")
    if "write_file" in kinds:
        errors.append(f"{spec['name']}: an orchestrator coordinates; an act tool belongs to the agent that owns the work")
    return errors


def build(spec: dict) -> Role:
    return Role(NAME, "bounded coordination", "a combined result, every assignment accounted for", settle,
                [accounted], {"fan_out": spec["fan_out"]})
