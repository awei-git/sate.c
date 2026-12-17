"""The records that cross a boundary: between stages, between agents, between the core and HURM.

Everything here is plain data. Nothing here decides anything.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

LOCK = threading.RLock()       # one writer at a time for a read-change-write of a state file


def write_atomic(path, text: str):
    """Write TEXT to PATH whole or not at all: a crash leaves the old file, never half of the new one."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def fingerprint(obj: Any) -> str:
    """A stable short hash of any JSON-like value."""
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# -- what stops a run. Each one is an output, not a crash: the lifecycle turns it into a record.

class Stop(Exception):
    """A run stops here. `error_class` is what the probe records."""
    error_class = "stopped"


class PackageError(Stop):
    """The project package is malformed, or an input does not fit it. Create refuses it."""
    error_class = "package"


class Blocked(Stop):
    """A tool outside the whitelist, a read or a write outside the scope."""
    error_class = "blocked"


class Timeout(Stop):
    """An external call did not answer inside its timeout."""
    error_class = "timeout"


class ReadbackMismatch(Stop):
    """A write was sent and the state read back afterwards does not show it."""
    error_class = "readback"


class HardCap(Stop):
    """A budget line reached its hard cap."""
    error_class = "hard_cap"


class HumanStop(Stop):
    """A human stopped the run, or a question nobody answered froze it."""
    error_class = "human_stop"


class NotSent(Stop):
    """An assignment with no receipt: the work was never handed over."""
    error_class = "not_sent"


class BadCall(Stop):
    """A tool was called with arguments it does not take. Nothing ran; the caller may try again."""
    error_class = "bad_call"


class Failure(Stop):
    """Something inside the run raised: a defect in a tool, a check or this code."""
    error_class = "failure"


class ModelFailed(Stop):
    """The model call failed or its reply could not be used."""
    error_class = "model"


# -- between agents (C)

@dataclass
class Assignment:
    task_id: str
    to: str
    sender: str
    payload: dict
    criteria: list = field(default_factory=list)
    budget: dict = field(default_factory=dict)       # dimension -> the most this task may spend


@dataclass
class Receipt:
    task_id: str
    owner: str
    status: str            # "admitted"
    at: float


@dataclass
class Disagreement:
    task_id: str
    judges: list           # [{"judge", "family", "verdict"}]
    conflict: bool         # the verdicts differ
    correlated: bool       # every judge is of one model family: agreement is one piece of evidence
    rerun_kept_conflict: bool | None = None


# -- between stages

@dataclass
class Binding:
    """What Create fixes for one run, and what it can say about how far that held.

    `requested` is the model the package asked for. `enforced` says, for each lock Create declares,
    whether the provider holds it or only hears of it. `served` grows by one entry per model call:
    the model the provider's reply says answered, "recorded" when a recording stood in, "unknown"
    when the reply does not say. Nothing else in it changes until the next Create."""
    run_id: str
    agent: str
    role: str
    task_id: str
    input_fingerprint: str
    requested: dict             # {"id", "model", "version", "family"}: what the package asked for
    config_version: str
    seed: int
    temperature: float
    definitions: dict           # source -> {name: version} as read at Create
    budget: dict                # dimension -> {"warning", "hard_cap"}
    reads: list
    writes: list
    tools: list
    authorities: list
    owed: dict | None = None    # what the restore point says an earlier run left unfinished
    enforced: dict = field(default_factory=dict)    # lock -> "enforced" | NOT_ENFORCED
    served: list = field(default_factory=list)      # one entry per model call: what answered


@dataclass
class ToolCall:
    name: str
    mode: str                   # observe | act | delegate
    args: str                   # fingerprint of the arguments
    outcome: str                # ok | blocked | timeout | readback_mismatch | error | already_done
    elapsed_s: float = 0.0
    readback: bool | None = None


@dataclass
class Candidate:
    artifact: Any = None
    blockers: list = field(default_factory=list)
    partial: bool = False


@dataclass
class Check:
    criterion: str
    object: str                 # outcome | process | effects
    passed: bool | None         # None: abstained, the evidence was not enough to say
    observation: Any = None
    counts: bool = True         # False: recorded but cannot fail the candidate (an uncalibrated judge)
    by: str = ""


@dataclass
class Verdict:
    route: str                  # accept | revise | stop
    checks: list = field(default_factory=list)
    feedback: list = field(default_factory=list)

    def summary(self) -> dict:
        return {"route": self.route,
                "passed": sum(1 for c in self.checks if c.passed is True),
                "failed": sum(1 for c in self.checks if c.passed is False and c.counts),
                "abstained": sum(1 for c in self.checks if c.passed is None and c.counts),
                "advisory": sum(1 for c in self.checks if not c.counts)}


PROBE_FIELDS = ("cost", "elapsed", "tool_calls", "eval_result", "bound_model", "error_class",
                "input_fingerprint", "no_output")


@dataclass
class Probe:
    """The evidence half of an Output. The interface fills every field; an agent fills none."""
    cost: dict
    elapsed: float
    tool_calls: list
    eval_result: dict | None
    bound_model: dict | None
    error_class: str | None
    input_fingerprint: str | None
    no_output: bool


@dataclass
class Output:
    task_id: str
    agent: str
    run_id: str
    status: str                 # accepted | not_accepted | abstained | blocked | stopped | error
    artifact: Any
    probe: Probe
    stages: list = field(default_factory=list)       # the lifecycle stages this run went through
    detail: str = ""
    failed: list = field(default_factory=list)       # the checks it did not pass, with what each one saw

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Proposal:
    """A reusable change put forward by Improve. Adopt change decides what happens to it."""
    id: str
    by: str
    source: str                 # the memory source it changes
    name: str                   # the definition inside that source
    text: str                   # the full new text
    reason: str = ""
    evidence: dict = field(default_factory=dict)     # the comparison with the pinned baseline
