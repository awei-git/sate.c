"""The records that cross a boundary: between stages, between agents, between the core and HURM.

Everything here is plain data. Nothing here decides anything.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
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


CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def case_id_problem(case_id) -> str | None:
    """What is wrong with CASE_ID as the id of a regression case. None: nothing. An id is also a
    file name in the state and a key in the recorded replies, so it is one plain word."""
    if not isinstance(case_id, str) or not CASE_ID.fullmatch(case_id):
        return (f"the case id {case_id!r} is not a plain word: letters, digits, `.`, `_` and `-`, "
                "starting with a letter or a digit")
    return None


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


class NoService(ModelFailed):
    """The model's service gave no reply: nothing is known of what the model would have said."""
    error_class = "service"


# -- between agents (C)

@dataclass
class Assignment:
    task_id: str
    to: str
    sender: str
    payload: dict
    criteria: list = field(default_factory=list)
    budget: dict = field(default_factory=dict)       # dimension -> the most this task may spend
    had: list = field(default_factory=list)          # the agents that held this task and handed it over, in order


@dataclass
class Handoff:
    """A task passed on for good: TO has it now, and nothing comes back to the agent that had it."""
    to: str
    said: dict             # what the agent that had it tells the one that takes it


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
    """What Create fixes for one run. Nothing in it changes until the next Create."""
    run_id: str
    agent: str
    role: str
    task_id: str
    input_fingerprint: str
    model: dict                 # {"id", "model", "version", "family", "served"}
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


@dataclass
class ToolCall:
    name: str
    mode: str                   # observe | act | delegate | handoff
    args: str                   # fingerprint of the arguments
    outcome: str                # ok | blocked | timeout | readback_mismatch | error | already_done
    elapsed_s: float = 0.0
    readback: bool | None = None
    exit: int | None = None     # of a command: 0, or 1 when it failed. The call itself went through either way


@dataclass
class Candidate:
    artifact: Any = None
    blockers: list = field(default_factory=list)
    partial: bool = False
    handoff: Handoff | None = None     # the task went to another agent: there is no candidate here to evaluate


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
    status: str                 # accepted | not_accepted | abstained | blocked | stopped | error | handed_off
    artifact: Any
    probe: Probe
    stages: list = field(default_factory=list)       # the lifecycle stages this run went through
    detail: str = ""
    failed: list = field(default_factory=list)       # the checks it did not pass, with what each one saw
    handoff: Handoff | None = None                   # handed_off: who has the task now, and what it was told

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
