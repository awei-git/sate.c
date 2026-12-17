"""Orchestrator: plan, assign, collect, combine.

Reads one agent file whose `role` is `orchestrator`:

    role: orchestrator
    fan_out: 4
    asks: [notes, qa]        # optional
    recreate: ...

It owns bounded coordination. Its work is done through delegate tools: every assignment it makes
is a tool call that goes through C (satec/interaction.py), and `fan_out` is the most assignments
one run may make. It does not act on the world itself and does not edit a child's artifact. It
stops with a combined result, with every assignment it made accounted for. `asks` names the
agents or systems every run of it hands work to: a result put together without an accepted
assignment to each of them is not accepted, whatever it found lying in the world.
"""
from __future__ import annotations

from records import Check
from sate import improve
from satec import Role

NAME = "orchestrator"
KEYS = ("fan_out",)
OPTIONAL = ("asks",)


def accounted(agent, run, candidate) -> Check:
    """Process: every assignment it made, task by task, came back accepted or was done again by a
    later assignment that did (`retry_of`). An assignment that never came back is open. Passing
    parts do not make a correct whole; that is what the package's own criteria check."""
    runtime = agent.interface.hurm.runtime
    made = [a for a in runtime.logged("assignments") if a["sender_run"] == run.run_id]
    status = {r["task_id"]: r["status"] for r in runtime.logged("returns") if r["sender_run"] == run.run_id}
    done_again = {a["retry_of"]: a["task_id"] for a in made if a.get("retry_of")}

    def settled(task_id, seen=()):
        if status.get(task_id) == "accepted":
            return True
        later = done_again.get(task_id)
        return later is not None and later not in seen and settled(later, (*seen, task_id))
    open_ = {a["task_id"]: {"to": a["to"], "status": status.get(a["task_id"], "never returned")}
             for a in made if not settled(a["task_id"])}
    asks = (getattr(getattr(agent, "role", None), "extras", None) or {}).get("asks") or []
    not_asked = [to for to in asks                                         # work this run had to hand over itself
                 if not any(a["to"] == to and settled(a["task_id"]) for a in made)]
    return Check("assignments-accounted", "process", not open_ and not not_asked,
                 {"returned": {a["task_id"]: status.get(a["task_id"]) for a in made}, "not_accepted": open_,
                  "not_asked": not_asked}, by=NAME)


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
    asks, reach = spec.get("asks", []), [t.get("agent") or t.get("system") for t in mine if t["kind"] == "delegate"]
    if not isinstance(asks, list) or any(to not in reach for to in asks):
        errors.append(f"{spec['name']}: `asks` lists agents or systems its delegate tools reach ({', '.join(reach)}); "
                      f"it asks {', '.join(str(a) for a in asks if a not in reach) if isinstance(asks, list) else asks}")
    if "write_file" in kinds:
        errors.append(f"{spec['name']}: an orchestrator coordinates; an act tool belongs to the agent that owns the work")
    return errors


def build(spec: dict) -> Role:
    return Role(NAME, "bounded coordination", "a combined result, every assignment accounted for", settle,
                [accounted], {"fan_out": spec["fan_out"], "asks": list(spec.get("asks") or [])})
