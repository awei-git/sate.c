"""BabyAGI's loop as a system of SATE.C's engine (`src/`).

Upstream's three "agents" are three requests to one model. Here each is a Worker with a lifecycle of its
own, and what the loop itself does is the work of an Orchestrator:

    S  Create binds a Worker's model and its input for one request, and finds what an earlier start left
    A  `Turns`, one task after another, and `Ask`, one request and how its reply is read (turn.py)
    T  Evaluate: upstream asks nothing of a reply, so without a guard (guard.py) there is only the
       engine's own check of scope
    C  each request is an assignment that comes back: the three delegate tools of the Orchestrator
    R  every request is charged to the budget line `model_calls`
    M  the list and the task in hand are the Orchestrator's restore point. Results are where upstream
       keeps them (stores.py)

With no guard this does what upstream does, and its folder is gone with the run.
"""
from __future__ import annotations

import fcntl
import shutil
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[3] / "src")
if SRC not in sys.path:                              # the engine is a folder of modules, not an installed package
    sys.path.insert(0, SRC)

from agent import Agent                              # noqa: E402
from hurm import human, memory, tooluse              # noqa: E402
from hurm.runtime import Runtime                     # noqa: E402
from interface import Hurm, Interface                # noqa: E402
from records import Candidate, Check, Stop, fingerprint                # noqa: E402
from sate import evaluate, improve, recreate         # noqa: E402
from satec import Role                               # noqa: E402
from satec.interaction import Contact                # noqa: E402
from system import System                            # noqa: E402

from . import guard, stores, turn                    # noqa: E402
from .model import GaveUp                            # noqa: E402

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
        self.x.feedback = "; ".join(str(f["observation"]) for f in feedback)
        return Candidate(artifact=self.x.doing(lambda: self.do(self.x, **run.assignment.payload)))


class Turns:
    """Act of the Orchestrator: the loop."""

    def __init__(self, x):
        self.x = x

    def run(self, agent, run, feedback) -> Candidate:
        x = self.x
        x.agent, x.run = agent, run
        x.go_on((run.binding.owed or {}).get("loop"))
        x.doing(lambda: turn.loop(x))
        return Candidate(artifact={"done": x.state["done"]})


class Exchange:
    """One run: SETTINGS, the MODEL, where RESULTS and TASKS are kept, and what is ASKED of it beyond
    upstream, a `Guard`."""

    def __init__(self, settings, model, results, tasks, asked):
        self.settings, self.model, self.results, self.tasks, self.asked = settings, model, results, tasks, asked
        if asked.keep and not isinstance(tasks, stores.TaskList):
            raise ValueError("guard: keep is for a list of this run's own, and this one is shared")
        if asked.own_results and not isinstance(results, stores.ChromaResults):
            raise ValueError("guard: own_results is for the results store in ./chroma")
        model.plain, self.feedback = asked.check, ""
        self.task = f"{NAME}-{fingerprint([settings.objective, settings.first_task])}"     # a file name in the state
        self.state = {"run": uuid.uuid4().hex[:8], "doing": None, "done": 0, "calls": 0, "aside": []}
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
        if self.feedback:
            prompt += f"\n\nYour last answer to this could not be used: {self.feedback}. Answer again."
        try:
            return self.model.ask(prompt, self._charge, self.asked.tries)
        except GaveUp as failed:
            raise Stop(str(failed)) from failed

    def _charge(self):
        self.hurm.runtime.budget.charge("model_calls", 1, NAME)
        self.save(calls=self.state["calls"] + 1)     # before the request: one that is cut off is counted

    def go(self):
        with self._folder() as self.dir:
            self._build()
            most, owed = self.asked.model_calls, self.hurm.memory.restore_point(LOOP, self.task) or {}
            used = owed.get("loop", {}).get("calls", 0)
            output = self.system.run({"objective": self.settings.objective}, task_id=self.task,
                                     budget={"model_calls": most - used} if most else None)
            if self.raised is not None:
                raise self.raised from None
            if output.status != "accepted":
                print(f"Not finished: {output.detail}. {self._left()}")
                raise SystemExit(guard.UNFINISHED)

    def _left(self) -> str:
        aside = [t["task_name"] for t in self.state["aside"]]
        return (f"Set aside: {aside}. " if aside else "") + (f"Started again, it goes on from {self.asked.keep}."
                                                             if self.asked.keep else "Nothing was kept to go on with.")

    def go_on(self, kept: dict | None):
        """Take up what an earlier start left. With nothing left to do but what was set aside, that is tried again."""
        if kept is None:
            return
        self.tasks.load(kept.pop("tasks"))
        self.state = kept
        if self.tasks.is_empty() and not kept["doing"]:
            self.tasks.replace(kept["aside"])
            kept["aside"] = []

    def send(self, name: str, **payload):
        """What came back of the request NAME: the artifact its Worker delivered. None: no reply to it
        was accepted."""
        back = self.agent.interface.call(self.run, name, **payload)
        if self.raised is not None:
            raise self.raised
        if back["status"] not in ("accepted", "not_accepted"):
            raise Stop(back["detail"])
        return back["artifact"] if back["status"] == "accepted" else None

    def save(self, **changes):
        """Write down where the loop stands: after every step, so that no more than one is ever lost."""
        self.state.update(changes)
        self.hurm.memory.set_restore_point(LOOP, self.task, {"run_id": self.run.run_id, "stage": "act", "loop": {
            **self.state, "tasks": self.tasks.dump()}})

    @contextmanager
    def _folder(self):
        """The folder of the engine's state: the one to keep, held by one run at a time, or one that is gone
        when the run is over."""
        if self.asked.keep:
            place = Path(self.asked.keep)
            place.mkdir(parents=True, exist_ok=True)
            with (place / "lock").open("w") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise RuntimeError(f"another run is going on in {place}") from None
                yield place
            return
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
        most = self.asked.model_calls
        lines = [{"dimension": "model_calls", "warning": most, "hard_cap": most}] if most else []
        r = InPlace({"models": [], "budget": lines, "claim_window_s": 3600}, [], self.dir, h, name=NAME, world=world)
        r.models[MODEL] = {"id": MODEL, "model": self.settings.model, "version": "not pinned", "family": "unknown",
                           "provider": "babyagi's own client"}
        u = tooluse.build({"tools": []})
        u.runtime = r
        self.hurm = Hurm(human=h, tooluse=u, runtime=r, memory=memory.build({"sources": []}, self.dir), world=world)
        self.contact = Contact(self.hurm, NAME)
        for name, (owns, do) in WORKERS.items():
            self.contact.agents[name] = self._agent(name, Role("worker", owns, "a reply, as it was read", _settle, checks=[_usable(name)] if self.asked.check else []),
                                                    Ask(self, do), attempts=self.asked.attempts)
            u.tools[name] = tooluse.Tool(name, "delegate", "delegate", None, target=name, unit=self.contact.agents[name])
        self.contact.agents[LOOP] = self._agent(LOOP, Role("orchestrator", "the list of tasks", "an empty list", _settle, checks=[self._nothing_aside]),
                                                Turns(self), list(WORKERS))
        self.system = System(NAME, {"name": NAME, "entry": LOOP}, self.hurm, self.contact.agents, self.contact, {})

    def _nothing_aside(self, agent, run, candidate) -> Check:
        """The engine's own check of an Orchestrator (`accounted`) has every assignment come back accepted.
        Here one that did not may be done with: a ranking that was not used leaves the list as it was."""
        return Check("nothing-set-aside", "outcome", not self.state["aside"], self.state["aside"], by=LOOP)

    def _agent(self, name, role, act, tools=(), attempts=1) -> Agent:
        create = {"model": MODEL, "config_version": "1", "seed": 0, "temperature": self.settings.temperature, "requires": [],
                  "reads": [], "writes": [], "tools": list(tools)}
        return Agent(name, role, recreate.build(create), act, evaluate.build({"max_attempts": attempts, "criteria": []}),
                     improve.build({"n": 1}), Interface(name, self.hurm, [], [], tools, self.contact))


def _usable(name):
    def check(agent, run, candidate) -> Check:
        problem = guard.CHECKS[name](run.assignment.payload, candidate.artifact)
        return Check("usable", "outcome", problem is None, problem, by="guard")
    return check


def _settle(agent, run, candidate, verdict):
    return candidate.artifact
