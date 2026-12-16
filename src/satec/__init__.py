"""SATE.C: the four roles one lifecycle is bound to, and what happens when agents meet (C).

A role is a binding, and a binding is data: what the agent owns, the checks its Evaluate always
runs, and how its accepted work is written back. There is no class per role.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Role:
    name: str
    owns: str                                    # what this role answers for
    stops_with: str                              # what a finished run of this role hands back
    settle: Callable                             # (agent, run, candidate, verdict) -> the delivered artifact
    checks: list = field(default_factory=list)   # (agent, run, candidate) -> Check, run by every Evaluate
    extras: dict = field(default_factory=dict)   # what only this role reads from the package


from satec import evaluator, evolver, orchestrator, worker  # noqa: E402  (they import Role from here)

ROLES = {m.NAME: m for m in (worker, orchestrator, evaluator, evolver)}
