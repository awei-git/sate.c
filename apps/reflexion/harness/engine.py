"""Reflexion's loops as systems of SATE.C's engine (`src/`).

Upstream has functions that call each other. Here one item, one question or one trial is a `Unit`: a
small system of `Part`s, each with a lifecycle of its own, and one of them at the door.

    S  Create binds a part's model and its input; the attempts so far are the run's own
    A  the part's `do`: one request and how its reply is read, or the asking of other parts
    T  the part's `checks`. A check that does not hold sends the part round again, with what the check
       saw as its feedback: that is upstream's retry with its test results
    C  every request to another part is an assignment that comes back
    R  every request to a model is charged to the budget line `model_calls`
    H  unasked without a guard (guard.py)
    M  what a run leaves is upstream's log. The unit's folder is gone with it unless a guard keeps it
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[3] / "src")
if SRC not in sys.path:                              # at the end: upstream's own modules have plain names too
    sys.path.append(SRC)

from agent import Agent                              # noqa: E402
from hurm import human, memory, tooluse              # noqa: E402
from hurm.runtime import Runtime                     # noqa: E402
from interface import Hurm, Interface                # noqa: E402
from records import Candidate, Check, Stop           # noqa: E402
from sate import evaluate, improve, recreate         # noqa: E402
from satec import Role                               # noqa: E402
from satec.interaction import Contact                # noqa: E402
from system import System                            # noqa: E402

OWNER, MODEL = "owner", "asked"
ANSWERED = ("accepted", "not_accepted", "abstained")


class InPlace(Runtime):
    """The engine calls a tool on a thread of its own, so that it can stop waiting for it. Upstream
    waits for as long as a search takes."""

    def call(self, fn, args=(), kwargs=None, *, timeout_s, what):
        if timeout_s is None:
            return fn(*args, **(kwargs or {}))
        return super().call(fn, args, kwargs, timeout_s=timeout_s, what=what)


@dataclass
class Part:
    name: str
    owns: str
    do: object                                       # do(turn) -> what it delivers
    attempts: int = 1
    checks: dict = field(default_factory=dict)       # name -> check(turn, delivered) -> (passed, what it saw)
    asks: tuple = ()                                 # the parts it may ask
    tools: dict = field(default_factory=dict)        # name -> (its arguments, function(**arguments))


@dataclass
class Back:
    """What came back of a part: its last answer, and whether its checks held."""
    ok: bool
    answer: object


class Turn:
    """One part at work on one assignment, over all its attempts."""

    def __init__(self, unit, agent, run):
        self.unit, self.agent, self.run, self.attempt, self.feedback = unit, agent, run, 0, ""
        self.given = run.assignment.payload
        self.last = None                             # what the attempt before this one delivered

    def ask(self, part: str, **given) -> Back:
        back = self.agent.interface.call(self.run, part, **given)
        if self.unit.raised is not None:
            raise self.unit.raised
        if back["status"] not in ANSWERED:
            raise Stop(back["detail"])
        return Back(back["status"] == "accepted", back["artifact"])

    def use(self, tool: str, **args):
        return self.agent.interface.call(self.run, tool, **args)


class Act:
    def __init__(self, unit, part):
        self.unit, self.part = unit, part

    def run(self, agent, run, feedback) -> Candidate:
        turn = self.unit.turn(agent, run)
        turn.attempt += 1
        turn.feedback = feedback[0]["observation"] if feedback else ""
        turn.last = self.unit.doing(lambda: self.part.do(turn))
        return Candidate(artifact=turn.last)


class Unit:
    """One piece of work: NAME, its PARTS with the one at the door first."""

    def __init__(self, name: str, parts: list):
        self.name, self.parts = name, parts
        self.requests = 0
        self.raised = None                           # what ended it, when it was not the engine that stopped it
        self.turns = {}

    def go(self, **given) -> Back:
        self.dir = Path(tempfile.mkdtemp(prefix="reflexion-"))
        try:
            self._build()
            output = self.system.run(given, task_id=self.name)
        finally:
            shutil.rmtree(self.dir, ignore_errors=True)
        if self.raised is not None:
            raise self.raised from None
        if output.status not in ANSWERED:
            raise RuntimeError(f"{self.name}: {output.detail}")
        return Back(output.status == "accepted", output.artifact)

    def doing(self, fn):
        """FN. The lifecycle turns whatever it raises into a record; this keeps it, to be raised again."""
        try:
            return fn()
        except Stop:
            raise
        except Exception as failure:
            self.raised = self.raised or failure
            raise

    def request(self, send, *args, **kwargs):
        """One request to a model, charged before it is sent."""
        self.hurm.runtime.budget.charge("model_calls", 1, self.name)
        self.requests += 1
        return send(*args, **kwargs)

    def turn(self, agent, run) -> Turn:
        return self.turns.setdefault(run.run_id, Turn(self, agent, run))

    # -- the system

    def _build(self):
        h = human.build({"authorities": [{"id": OWNER, "holds": ["budget_widen", "unlisted_tool_request"]}], "protected": [],
                         "judgment_points": [{"point": p, "daily_cap": 1000, "on_timeout": "freeze", "timeout_s": 0}
                                             for p in ("budget_widen", "unlisted_tool_request")]}, self.dir, answers={})
        world = self.dir / "world"                   # nothing here writes a file for the engine to watch
        world.mkdir(exist_ok=True)
        r = InPlace({"models": [], "budget": [], "claim_window_s": 3600}, [], self.dir, h, name="reflexion", world=world)
        r.models[MODEL] = {"id": MODEL, "model": "as upstream names it", "version": "not pinned", "family": "unknown",
                           "provider": "upstream's own client"}
        u = tooluse.build({"tools": []})
        u.runtime = r
        self.hurm = Hurm(human=h, tooluse=u, runtime=r, memory=memory.build({"sources": []}, self.dir), world=world)
        self.contact = Contact(self.hurm, "reflexion")
        for part in self.parts:
            for name, (takes, fn) in part.tools.items():
                u.tools[name] = tooluse.Tool(name, "in_place", "observe", None, takes=list(takes), needs=list(takes),
                                             function=lambda ctx, fn=fn, **args: fn(**args))
            self.contact.agents[part.name] = agent = self._agent(part)
            u.tools[part.name] = tooluse.Tool(part.name, "delegate", "delegate", None, target=part.name, unit=agent)
        entry = self.parts[0].name
        self.system = System("reflexion", {"name": "reflexion", "entry": entry}, self.hurm, self.contact.agents, self.contact, {})

    def _agent(self, part) -> Agent:
        tools = [*part.asks, *part.tools]
        role = Role("orchestrator" if part.asks else "worker", part.owns, "its checks, or its attempts", _settle,
                    checks=[self._check(name, fn) for name, fn in part.checks.items()])
        create = {"model": MODEL, "config_version": "1", "seed": 0, "temperature": 0.0, "requires": [], "reads": [],
                  "writes": [], "tools": tools}
        return Agent(part.name, role, recreate.build(create), Act(self, part),
                     evaluate.build({"max_attempts": part.attempts, "criteria": []}), improve.build({"n": 1}),
                     Interface(part.name, self.hurm, [], [], tools, self.contact))

    def _check(self, name, fn):
        def check(agent, run, candidate) -> Check:
            passed, saw = self.doing(lambda: fn(self.turn(agent, run), candidate.artifact))
            return Check(name, "outcome", passed, saw, by=agent.name)
        return check


def _settle(agent, run, candidate, verdict):
    return candidate.artifact
