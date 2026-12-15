"""Records that cross stage and agent boundaries.

Everything here is plain data. The only record an agent cannot build for itself is the probe
(`Probe`): the application interface stamps it at delivery (framework/core.md §3.4, I-5).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ModelRequest:
    """What a stage asks a model: the task, the instructions, the inputs and the reply's shape."""
    task: str
    instructions: str
    inputs: dict
    response_schema: dict = field(default_factory=dict)
    seed: int = 0
    temperature: float = 0.0


def fingerprint(obj: Any) -> str:
    """Stable sha256 over a JSON-serialisable object (sorted keys)."""
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()
    return "sha256:" + hashlib.sha256(blob).hexdigest()[:16]


class SatecError(Exception):
    """Base class for errors the lifecycle turns into recorded stop states."""

    error_class = "error"


class ToolBlocked(SatecError):
    """A tool outside the whitelist (or outside the agent's write authority) was requested."""

    error_class = "tool.blocked"


class ToolTimeout(SatecError):
    error_class = "tool.timeout"


class ReadbackMismatch(SatecError):
    """A write reported success but reading the state back disagrees (I-13)."""

    error_class = "tool.readback_mismatch"


class HardCapReached(SatecError):
    error_class = "budget.hard_cap"


class HumanStop(SatecError):
    error_class = "human.stop"


class ReturnPartial(SatecError):
    """At a budget warning the human chose to take the partial work now (P2 budget table)."""

    error_class = "budget.return_partial"


class AssignmentBudgetExceeded(SatecError):
    """A run spent the share of the budget its assignment carried. The system keeps running."""

    error_class = "budget.assignment"


class Cancelled(SatecError):
    """The sender cancelled the assignment; the run stops at its next stage boundary."""

    error_class = "run.cancelled"


class Hibernated(SatecError):
    """A human put the run to sleep at a stage boundary; a later Create wakes it."""

    error_class = "human.hibernate"


class FenceViolation(SatecError):
    """A write aimed at the protected criteria, or around Adopt change (I-1, I-2)."""

    error_class = "fence"


class UnhandledError(SatecError):
    """A tool or stage method failed in a way no rule anticipated. Still a recorded stop."""

    error_class = "error.unhandled"


class BindingError(SatecError):
    """Create refused the input: the binding is incomplete or malformed."""

    error_class = "create.refused"


class ModelCallFailed(SatecError):
    """A real model call did not return: transport error, HTTP error, refusal, or no reply."""

    error_class = "model.call"


class ModelOutputInvalid(SatecError):
    """The model answered, but not with JSON in the shape the task asked for."""

    error_class = "model.output"


@dataclass
class ToolCall:
    seq: int
    run_id: str
    agent: str
    tool: str
    mode: str
    args: dict
    status: str                      # ok | blocked | error | timeout
    readback: dict | None = None     # for act tools: what reading the state back showed
    held_for_human: bool = False
    note: str = ""


@dataclass
class BindingRecord:
    """Output of Create (framework/core.md §3.1)."""

    run_id: str
    agent: str
    role: str
    project: str
    input_fingerprint: str
    model: dict                      # name, version, family
    config_version: str
    seed: int
    temperature: float
    definitions: dict                # name -> {version, params}
    budget: list                     # budget lines as bound
    memory_read: list                # source ids this run may read
    memory_write: list               # source ids this run may write through Adopt change
    whitelist: list                  # tool names this agent may call
    authorities: list                # human authority ids
    criteria: list                   # criteria bound at Create (Eval judges against these only)
    owed: list = field(default_factory=list)
    restored: dict = field(default_factory=dict)
    veto: dict = field(default_factory=dict)
    world_snapshot: dict = field(default_factory=dict)


@dataclass
class CheckResult:
    criterion: str
    check: str                       # outcome | process | real_effects
    passed: bool | None              # None = abstain (no instrument / missing evidence)
    observation: str
    evidence: dict = field(default_factory=dict)


@dataclass
class Verdict:
    route: str                       # accept | revise | stop
    checks: list                     # [CheckResult]
    feedback: list = field(default_factory=list)
    reason: str = ""
    by_human: bool = False           # revise only because a human refused at a judgment point

    def summary(self) -> dict:
        return {
            "route": self.route,
            "checks": {c.criterion: {True: "pass", False: "fail", None: "abstain"}[c.passed]
                       for c in self.checks},
        }


@dataclass
class Candidate:
    """What Act returns: a candidate artifact, partial work, or explicit blockers."""

    artifact: Any
    kind: str = "candidate"          # candidate | partial | blocker
    blockers: list = field(default_factory=list)
    notes: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Probe:
    """The evidence half of Output. Built only by ApplicationInterface.stamp()."""

    cost: float
    elapsed: float
    tool_calls: tuple
    eval_result: dict | None
    bound_model: str
    error_class: str | None
    input_fingerprint: str
    no_output: bool
    stamped_by: str
    run_id: str
    agent: str
    role: str
    status: str
    model_calls: tuple = ()          # the provider's record of each model call in this run

    def as_dict(self) -> dict:
        d = asdict(self)
        d["tool_calls"] = list(self.tool_calls)
        d["model_calls"] = list(self.model_calls)
        return d


@dataclass
class Output:
    artifact: Any
    status: str                      # delivered | partial | blocked | stopped | hibernated | no_output
    verdict: Verdict | None = None
    error_class: str | None = None
    evidence: Probe | None = None    # set by the interface, never by the agent


@dataclass
class Assignment:
    task_id: str
    from_agent: str
    to_agent: str
    kind: str                        # task | candidate | target
    goal: str
    criteria: list
    payload: dict = field(default_factory=dict)
    supersedes: str | None = None
    budget: dict = field(default_factory=dict)      # this assignment's share: {dimension: amount}
    reserved_run: int | None = None                 # a run number taken in assignment order


@dataclass
class Receipt:
    """An assignment exists only once this record does (I-11)."""

    task_id: str
    admission_confirmed: bool
    status: str
    owner: str
    note: str = ""


@dataclass
class DisagreementTrace:
    """Who judged, the model family, both conclusions, whether reruns kept the conflict (P3 INC-split-judges)."""

    task_id: str
    criterion: str
    judges: list                     # [{agent, family, conclusion}]
    rerun_preserved: bool | None
    resolution: str


@dataclass
class Proposal:
    proposal_id: str
    kind: str                        # reusable-change | run-writeback
    target: str                      # memory source id
    key: str                         # e.g. definition name
    baseline: dict                   # pinned: {version, params}
    candidate: dict                  # {params} or the value to write
    rationale: str
    proposer: str
    additions: list = field(default_factory=list)   # e.g. new case-law entries
    comparison: dict = field(default_factory=dict)
    origin: dict | None = None       # set when the change came from another system (commutation)
