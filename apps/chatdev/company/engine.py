"""ChatDev's company as one system of SATE.C's engine (`src/`).

Upstream's roles are two agent objects made for each talk and thrown away after it. Here the company is the part
at the door and every role is a part of its own, with a lifecycle for each message it answers.

    S  Create binds a role's model; what it has heard is the input of its assignment, and goes back with its reply
    A  the company's: the phases in order (chain.py, phases.py, talk.py). A role's: one request (model.py)
    T  none of the engine's: upstream has the program started and its error output read, inside a phase
    C  one message to a role is one assignment, and comes back before the next one goes out
    H  the person is asked by a tool, in a config that has them; the engine itself asks nobody
    U  starting the program, installing a package, ordering a picture, asking the person: the company's four tools
    R  every request to the model is charged
    M  what a run leaves is upstream's folder and log. The engine's own folder is gone with the run
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

_HERE = Path(__file__).resolve()
SRC = next((str(p) for p in (_HERE.parents[1] / "src", _HERE.parents[3] / "src") if p.is_dir()), "")
if SRC not in sys.path:
    sys.path.append(SRC)

from agent import Agent                              # noqa: E402
from hurm import human, memory, tooluse              # noqa: E402
from hurm.runtime import Runtime                     # noqa: E402
from interface import Hurm, Interface                # noqa: E402
from records import Candidate, Stop                  # noqa: E402
from sate import evaluate, improve, recreate         # noqa: E402
from satec import Role                               # noqa: E402
from satec.interaction import Contact                # noqa: E402
from system import System                            # noqa: E402

from . import model as models                        # noqa: E402
from . import tools                                  # noqa: E402

OWNER, MODEL, COMPANY = "owner", "asked", "company"
POINTS = ("budget_widen", "unlisted_tool_request")
ANSWERED = ("accepted", "not_accepted", "abstained")


class InPlace(Runtime):
    """The engine calls a tool on a thread of its own, so that it can stop waiting for it. Upstream waits for as
    long as an installation or a person takes."""

    def call(self, fn, args=(), kwargs=None, *, timeout_s, what):
        if timeout_s is None:
            return fn(*args, **(kwargs or {}))
        return super().call(fn, args, kwargs, timeout_s=timeout_s, what=what)


@dataclass
class Part:
    name: str
    owns: str
    do: object                                       # do(agent, run) -> what it delivers
    asks: tuple = ()                                 # the parts it may ask
    tools: dict = field(default_factory=dict)        # name -> (its arguments, function(**arguments))


class Act:
    def __init__(self, unit, part):
        self.unit, self.part = unit, part

    def run(self, agent, run, feedback) -> Candidate:
        return Candidate(artifact=self.unit.doing(lambda: self.part.do(agent, run)))


class Run:
    """One run of a `Company` (chain.py)."""

    def __init__(self, company):
        self.company, self.raised, self.requests = company, None, 0
        roles = tuple(company.roles)
        self.parts = [Part(COMPANY, "the program, from the task to the folder", self._work, asks=roles, tools={
            "program.start": (("folder",), tools.start), "package.install": (("module",), tools.install),
            "picture.order": (("name", "wanted"), lambda name, wanted: tools.picture(wanted)), "person.ask": ((), tools.listen)})]
        self.parts += [Part(role, "its side of a talk", self._role) for role in roles]

    def go(self) -> str:
        """The folder of the program. What ends upstream's run ends this one, with the same error."""
        self.dir = Path(tempfile.mkdtemp(prefix="chatdev-"))
        try:
            self._build()
            output = self.system.run({}, task_id="program")
        finally:
            shutil.rmtree(self.dir, ignore_errors=True)
        if self.raised is not None:
            raise self.raised from None
        if output.status not in ANSWERED:
            raise RuntimeError(output.detail)
        return output.artifact

    def _work(self, agent, run) -> str:
        def ask(role, phase, heard, said):
            back = agent.interface.call(run, role, phase=phase, heard=heard, said=said)
            if self.raised is not None:
                raise self.raised
            if back["status"] not in ANSWERED:
                raise Stop(back["detail"])
            return back["artifact"]

        def use(tool, **args):
            try:
                return agent.interface.call(run, tool, **args)
            except Exception as failure:             # the engine's word for it; upstream's run ends on the tool's own
                raise (self.raised or failure) from None
        return self.company.work(ask, use)

    def _role(self, agent, run) -> dict:
        given = run.assignment.payload
        heard = list(given["heard"])
        text = models.answer(self.company.model, heard, given["said"], self.request)
        return {"text": text, "heard": heard, "ends": models.ends(text)}

    def request(self, model, messages: list) -> str:
        """One request to the model, charged before it is sent."""
        self.hurm.runtime.budget.charge("model_calls", 1, "program")
        self.requests += 1
        return models._ask(model, messages)

    def doing(self, fn):
        """FN. The lifecycle turns whatever it raises into a record; this keeps it, to be raised again."""
        try:
            return fn()
        except Stop:
            raise
        except Exception as failure:
            self.raised = self.raised or failure
            raise

    # -- the system

    def _build(self) -> None:
        h = human.build({"authorities": [{"id": OWNER, "holds": list(POINTS)}], "protected": [],
                         "judgment_points": [{"point": p, "daily_cap": 1000, "on_timeout": "freeze", "timeout_s": 0}
                                             for p in POINTS]}, self.dir, answers={})
        world = self.dir / "world"                   # nothing here writes a file for the engine to watch
        world.mkdir()
        r = InPlace({"models": [], "budget": [], "claim_window_s": 3600}, [], self.dir, h, name="chatdev", world=world)
        r.models[MODEL] = {"id": MODEL, "model": self.company.model.id, "version": "not pinned", "family": "unknown",
                           "provider": "upstream's own client"}
        u = tooluse.build({"tools": []})
        u.runtime = r
        self.hurm = Hurm(human=h, tooluse=u, runtime=r, memory=memory.build({"sources": []}, self.dir), world=world)
        self.contact = Contact(self.hurm, "chatdev")
        for part in self.parts:
            for name, (takes, fn) in part.tools.items():
                u.tools[name] = tooluse.Tool(name, "in_place", "observe", None, takes=list(takes), needs=list(takes),
                                             function=lambda ctx, fn=fn, **args: self.doing(lambda: fn(**args)))
            self.contact.agents[part.name] = agent = self._agent(part)
            u.tools[part.name] = tooluse.Tool(part.name, "delegate", "delegate", None, target=part.name, unit=agent)
        self.system = System("chatdev", {"name": "chatdev", "entry": COMPANY}, self.hurm, self.contact.agents, self.contact, {})

    def _agent(self, part) -> Agent:
        named = [*part.asks, *part.tools]
        role = Role("orchestrator" if part.asks else "worker", part.owns, "one attempt", _settle, checks=[])
        create = {"model": MODEL, "config_version": "1", "seed": 0, "temperature": 0.0, "requires": [], "reads": [],
                  "writes": [], "tools": named}
        return Agent(part.name, role, recreate.build(create), Act(self, part), evaluate.build({"max_attempts": 1, "criteria": []}),
                     improve.build({"n": 1}), Interface(part.name, self.hurm, [], [], named, self.contact))


def _settle(agent, run, candidate, verdict):
    return candidate.artifact
