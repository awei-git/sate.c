"""What upstream's swarm does not have, each off until it is named.

    Swarm(client, state_dir="state", agents=[triage, refunds], guard=Guard(
        approve=["refund"],                                 H  a human is asked before each call
        handoffs={"triage": ["refunds"]}, loops="refused",  C  who may hand to whom, and whether back
        criteria={"says a number": lambda r: ...},          T  what an answer has to hold
        limits={"model_calls": 20},                         R  the most one run may spend
        rights={"refunds": ["read messages"]}))             M  what a Worker may do with the conversation

`state_dir` is S: with it, a run is on disk after every step, and can be looked at and gone on with.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .conversation import RIGHTS

LIMITS = ("attempts", "handoffs", "model_calls", "tool_calls")


@dataclass
class Guard:
    """APPROVE names functions, and HANDOFFS and RIGHTS name Agents by their names; an Agent RIGHTS
    does not name has them all, and one HANDOFFS does not name may hand to nobody. A criterion gets
    the Response and returns whether it holds (None: cannot say), or that and what it saw.
    ATTEMPTS is how often the last Agent may answer before the run stops. ANSWERS stands in for the
    human in a test: {"tool_approval": [{"choice": "approve"}]}, one for each question. With WAIT_S a run waits that long for
    an answer; without, it stops at once and is gone on with when the answer is there."""
    approve: list = field(default_factory=list)
    handoffs: dict | None = None
    loops: str = "counted"
    criteria: dict = field(default_factory=dict)
    attempts: int = 1
    limits: dict = field(default_factory=dict)
    rights: dict = field(default_factory=dict)
    answers: dict | None = None
    wait_s: float = 0

    def __post_init__(self):
        wrong = [f"limits: {d!r} is none of {', '.join(LIMITS)}" for d in self.limits if d not in LIMITS]
        wrong += [f"rights of {a}: {r!r} is none of {', '.join(RIGHTS)}" for a, held in self.rights.items() for r in held
                  if r not in RIGHTS]
        if self.loops not in ("counted", "refused"):
            wrong.append(f"loops: {self.loops!r} is neither counted nor refused")
        if type(self.attempts) is not int or self.attempts < 1:
            wrong.append(f"attempts: {self.attempts!r} is no number of answers")
        if wrong:
            raise ValueError("; ".join(wrong))

    @property
    def plain(self) -> bool:
        """Whether nothing is asked that upstream does not have."""
        return self == Guard()

    def words(self) -> dict:
        """What a run is held to, as a kept run's file has it: all but who answers, and how long that is waited for.
        A criterion is a function, and stands there by its name."""
        return {"approve": sorted(self.approve), "handoffs": self.handoffs and {a: sorted(to) for a, to in self.handoffs.items()},
                "loops": self.loops, "criteria": sorted(self.criteria), "attempts": self.attempts, "limits": dict(self.limits),
                "rights": {a: sorted(held) for a, held in self.rights.items()}}


class Stopped(Exception):
    """The run ended and its answer is not one to use. RESPONSE is as far as it came, STATUS and the
    text say why, QUESTION is what a human was asked, and CONVERSATION is the name to go on with it by
    (`Swarm.resume`), if it was kept."""

    def __init__(self, status, why, response, conversation=None, question=None, failed=()):
        super().__init__(f"{status}: {why}")
        self.status, self.why, self.response = status, why, response
        self.conversation, self.question, self.failed = conversation, question, list(failed)
