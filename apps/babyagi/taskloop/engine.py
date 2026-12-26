"""BabyAGI's loop as a system of SATE.C's engine (`src/`).

Upstream's three "agents" are three requests to one model. Here each is a Worker with a lifecycle of its
own, and what the loop itself does is the work of an Orchestrator:

    S  Create binds a Worker's model and its input for one request, and finds what an earlier start left
    A  `Turns`, one task after another, and `Ask`, one request and how its reply is read (turn.py)
    T  Evaluate: upstream asks nothing of a reply, so there is only the engine's own check of scope
    C  each request is an assignment that comes back: the three delegate tools of the Orchestrator
    R  every request is charged to the budget line `model_calls`
    M  the list and the task in hand are the Orchestrator's restore point. Results are where upstream
       keeps them (stores.py)
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[3] / "src")
if SRC not in sys.path:                              # the engine is a folder of modules, not an installed package
    sys.path.insert(0, SRC)

from agent import Agent                              # noqa: E402
from hurm import human, memory, tooluse              # noqa: E402
from hurm.runtime import Runtime                     # noqa: E402
from interface import Hurm, Interface                # noqa: E402
from records import Candidate, Stop, fingerprint     # noqa: E402
from sate import evaluate, improve, recreate         # noqa: E402
from satec import Role                               # noqa: E402
from satec.interaction import Contact                # noqa: E402
from system import System                            # noqa: E402

from . import turn                                   # noqa: E402

NAME, LOOP, OWNER, MODEL = "babyagi", "loop", "owner", "asked"
WORKERS = {"execute": ("the result of one task", turn.execute), "create": ("the tasks that follow from it", turn.create),
           "rank": ("the order of the tasks that wait", turn.rank)}


class InPlace(Runtime):
    """The engine calls a tool on a thread of its own, so that it can stop waiting for it. Upstream
    has one thread and waits for as long as a request takes."""

    def call(self, fn, args=(), kwargs=None, *, timeout_s, what):
        if timeout_s is None:
            return fn(*args, **(kwargs or {}))
        return super().call(fn, args, kwargs, timeout_s=timeout_s, what=what)


class Ask:
    """Act of a Worker: DO, one of the three requests of turn.py."""

    def __init__(self, x, do):
        self.x, self.do = x, do

    def run(self, agent, run, feedback) -> Candidate:
        return Candidate(artifact=self.x.doing(lambda: self.do(self.x, **run.assignment.payload)))


class Turns:
    """Act of the Orchestrator: the loop."""

    def __init__(self, x):
        self.x = x

    def run(self, agent, run, feedback) -> Candidate:
        x = self.x
        x.agent, x.run = agent, run
        x.doing(lambda: turn.loop(x))
        return Candidate(artifact={"done": x.state["done"]})


class Exchange:
    """One run: SETTINGS, the MODEL, and where RESULTS and TASKS are kept."""

    def __init__(self, settings, model, results, tasks):
        self.settings, self.model, self.results, self.tasks = settings, model, results, tasks
        self.task = f"{NAME}-{fingerprint([settings.objective, settings.first_task])}"     # a file name in the state
        self.state = {"doing": None, "done": 0}
        self.raised = None                           # what ended the run, when it was not the engine that stopped it

    def doing(self, fn):
        """FN. The lifecycle turns whatever it raises into a record; this keeps it, to be raised again."""
        try:
            return fn()
        except Stop:
            raise
        except Exception as failure:
            self.raised = self.raised or failure
            raise

    def ask(self, prompt: str) -> str:
        return self.model.ask(prompt, before=lambda: self.hurm.runtime.budget.charge("model_calls", 1, NAME))

    def go(self):
        with self._folder() as self.dir:
            self._build()
            self.system.run({"objective": self.settings.objective}, task_id=self.task)
            if self.raised is not None:
                raise self.raised from None

    def send(self, name: str, **payload):
        """What came back of the request NAME: the artifact its Worker delivered."""
        back = self.agent.interface.call(self.run, name, **payload)
        if self.raised is not None:
            raise self.raised
        return back["artifact"]

    def save(self, **changes):
        """Write down where the loop stands: after every step, so that no more than one is ever lost."""
        self.state.update(changes)
        self.hurm.memory.set_restore_point(LOOP, self.task, {"run_id": self.run.run_id, "stage": "act", "loop": {
            **self.state, "tasks": self.tasks.dump()}})

    @contextmanager
    def _folder(self):
        """The folder of the engine's state, gone when the run is over."""
        place = Path(tempfile.mkdtemp(prefix="babyagi-"))
        try:
            yield place
        finally:
            shutil.rmtree(place, ignore_errors=True)

    # -- the system

    def _build(self):
        h = human.build({"authorities": [{"id": OWNER, "holds": ["budget_widen"]}], "protected": [], "judgment_points": [
            {"point": "budget_widen", "daily_cap": 1000, "on_timeout": "freeze", "timeout_s": 0}]}, self.dir, answers={})
        world = self.dir / "world"                   # nothing here writes a file: the engine has none to watch
        world.mkdir(exist_ok=True)
        r = InPlace({"models": [], "budget": [], "claim_window_s": 3600}, [], self.dir, h, name=NAME, world=world)
        r.models[MODEL] = {"id": MODEL, "model": self.settings.model, "version": "not pinned", "family": "unknown",
                           "provider": "babyagi's own client"}
        u = tooluse.build({"tools": []})
        u.runtime = r
        self.hurm = Hurm(human=h, tooluse=u, runtime=r, memory=memory.build({"sources": []}, self.dir), world=world)
        self.contact = Contact(self.hurm, NAME)
        for name, (owns, do) in WORKERS.items():
            self.contact.agents[name] = self._agent(name, Role("worker", owns, "a reply, as it was read", _settle), Ask(self, do))
            u.tools[name] = tooluse.Tool(name, "delegate", "delegate", None, target=name, unit=self.contact.agents[name])
        self.contact.agents[LOOP] = self._agent(LOOP, Role("orchestrator", "the list of tasks", "an empty list", _settle),
                                                Turns(self), list(WORKERS))
        self.system = System(NAME, {"name": NAME, "entry": LOOP}, self.hurm, self.contact.agents, self.contact, {})

    def _agent(self, name, role, act, tools=(), attempts=1) -> Agent:
        create = {"model": MODEL, "config_version": "1", "seed": 0, "temperature": self.settings.temperature, "requires": [],
                  "reads": [], "writes": [], "tools": list(tools)}
        return Agent(name, role, recreate.build(create), act, evaluate.build({"max_attempts": attempts, "criteria": []}),
                     improve.build({"n": 1}), Interface(name, self.hurm, [], [], tools, self.contact))


def _settle(agent, run, candidate, verdict):
    return candidate.artifact
