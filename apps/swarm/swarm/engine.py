"""One `Swarm.run` as one task of a SATE.C system.

A swarm has no package to build a system from: its Agents are Python objects, and which of them
there are shows only when one returns another. So the system is put together here, for one run,
from the engine's own parts (`src/`), and grows while it runs:

    S  Create binds each Worker when the task comes to it: its model, its tools, its rights
    A  `ChatAct`: one model call after another, and the calls each reply asks for
    T  Evaluate, on the Agent that finishes the task. Upstream asks nothing of an answer, so here
       the only check is the engine's own, that the run stayed in its scope
    C  an Agent returned by a tool is a handoff: the task is the other Agent's, and does not come back
    H U R M   the owner, the functions, the ledger and the records, the shared conversation
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from collections import defaultdict
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[3] / "src")
if SRC not in sys.path:                              # the engine is a folder of modules, not an installed package
    sys.path.insert(0, SRC)

from agent import Agent as Lifecycle                 # noqa: E402
from hurm.budget import FRAME                       # noqa: E402,F401  (lockstep.py reads it from here)
from hurm import human, memory, tooluse              # noqa: E402
from hurm.runtime import Runtime                     # noqa: E402
from interface import Hurm, Interface                # noqa: E402
from records import Candidate, Stop                  # noqa: E402
from sate import evaluate, improve, recreate         # noqa: E402
from satec import Role                               # noqa: E402
from satec.interaction import Contact                # noqa: E402
from system import System                            # noqa: E402

from .conversation import PARTS, Conversation        # noqa: E402
from .tools import Calls, invoke                     # noqa: E402
from .types import Agent, ChatCompletionMessageToolCall, Function, Response       # noqa: E402
from .util import debug_print, merge_chunk           # noqa: E402

CALLS = ContextVar("swarm-calls", default=None)      # how the run that is on carries out the calls of a message
OWNER = "owner"                                      # the human of a swarm: whoever runs it


class InPlace(Runtime):
    """The engine calls every tool on a thread of its own, so that it can stop waiting for it. A
    swarm's function runs on the thread `run` was called on, as a database connection or an event
    loop may need; it has no timeout upstream, so there is nothing to stop waiting for."""

    def call(self, fn, args=(), kwargs=None, *, timeout_s, what):
        if timeout_s is None:
            return fn(*args, **(kwargs or {}))
        return super().call(fn, args, kwargs, timeout_s=timeout_s, what=what)


class Here:
    """A run that streams nothing: it is on the caller's own thread, and the caller's code just runs."""
    emit = None

    def do(self, fn):
        token = CALLS.set(None)                      # calls the caller's code makes are its own, not this run's
        try:
            return fn()
        finally:
            CALLS.reset(token)


@dataclass
class Asked:
    """What a caller of `run` may choose, as upstream names it."""
    model_override: str | None = None
    debug: bool = False
    max_turns: float = float("inf")
    execute_tools: bool = True


def called(message: dict) -> list:
    """The calls MESSAGE, as the conversation keeps it, asks for, as the objects a client gives."""
    return [ChatCompletionMessageToolCall(id=c["id"], type=c["type"], function=Function(**c["function"]))
            for c in message["tool_calls"] or []]


class ChatAct:
    """A · Act of one Worker: ask the model, carry out the calls it asks for, ask again, until it asks
    for none (a candidate), the caller's `max_turns` is reached (also one: upstream returns what
    there is), or a call returned another Agent (a handoff)."""
    spec = {}

    def __init__(self, exchange, worker):
        self.x, self.worker = exchange, worker

    def run(self, agent, run, feedback) -> Candidate:
        try:
            return self._turns(agent.interface, run)
        except Exception as failure:                 # the lifecycle turns it into an Output; the caller gets it as it was
            wrapped = type(failure) is Stop and failure.__cause__ is not None        # Interface.call's own words around it
            self.x.raised = failure.__cause__ if wrapped else failure
            raise

    def _turns(self, iface, run) -> Candidate:
        x, talk, asked = self.x, self.x.talk, self.x.asked
        x.hurm.runtime.beat(iface.agent, run.run_id, "act")
        while len(talk.added()) < asked.max_turns:
            x.hurm.runtime.budget.charge("model_calls", 1, f"{iface.agent}, {self.worker.agent.model}")
            calls = self._reply()
            if not calls or not asked.execute_tools:
                debug_print(asked.debug, "Ending turn.")
                break
            taken = self._carry_out(iface, run, calls)
            if taken is not None:
                return Candidate(handoff=taken)
        return Candidate({"messages": len(talk.added())})      # what is delivered is the conversation; this says how much of it

    def _reply(self):
        """One model call: what it said is added to the conversation, and the calls it asks for are returned."""
        x, talk, asked = self.x, self.x.talk, self.x.asked
        completion = x.link.do(lambda: x.swarm.get_chat_completion(
            agent=self.worker.agent, history=talk.messages, context_variables=talk.context,
            model_override=asked.model_override, stream=x.link.emit is not None, debug=asked.debug))
        if x.link.emit is not None:
            message = self._streamed(completion)
            debug_print(asked.debug, "Received completion:", message)
            talk.say(message)
            return called(message)
        message = completion.choices[0].message
        debug_print(asked.debug, "Received completion:", message)
        message.sender = self.worker.agent.name
        talk.say(json.loads(message.model_dump_json()))      # to avoid OpenAI types (?), says upstream
        return message.tool_calls

    def _streamed(self, completion) -> dict:
        """The message the chunks of COMPLETION add up to, each chunk handed to the caller on the way.
        Its sender is the Agent the run started at, whoever speaks: so upstream has it, and the
        chunks have it right."""
        x, over = self.x, object()
        message = {"content": "", "sender": x.first.name, "role": "assistant", "function_call": None,
                   "tool_calls": defaultdict(lambda: {"function": {"arguments": "", "name": ""}, "id": "", "type": ""})}
        x.link.emit({"delim": "start"})
        chunks = x.link.do(lambda: iter(completion))
        while (chunk := x.link.do(lambda: next(chunks, over))) is not over:
            delta = json.loads(chunk.choices[0].delta.json())
            if delta["role"] == "assistant":
                delta["sender"] = self.worker.agent.name
            x.link.emit(delta)
            delta.pop("role", None)
            delta.pop("sender", None)
            merge_chunk(message, delta)
        x.link.emit({"delim": "end"})
        message["tool_calls"] = list(message["tool_calls"].values()) or None
        return message

    def _carry_out(self, iface, run, tool_calls):
        """The calls of one message, through the interface. The handoff, if one of them returned an Agent."""
        x, agent = self.x, self.worker.agent
        token = CALLS.set(Governed(self, iface, run))
        try:
            partial = x.swarm.handle_tool_calls(tool_calls, agent.functions, x.talk.context, x.asked.debug)
        finally:
            CALLS.reset(token)
        x.talk.settle(partial)
        if not partial.agent:
            return None
        target = x.worker(partial.agent)
        return iface.call(run, x.edge(iface, target), agent=target.name)


class Governed(Calls):
    """The calls of one message, each through the Worker's interface: on its whitelist, charged, and
    written down with how it ended."""

    def __init__(self, act, iface, run):
        self.act, self.iface, self.run = act, iface, run

    def make(self, place, name, func, arguments, context_variables, cast):
        x = self.act.x

        def function(ctx, arguments):
            return x.link.do(lambda: cast(invoke(func, arguments, context_variables)))
        return self.iface.call(self.run, x.function(self.iface, name, function), arguments=arguments)


@dataclass
class Worker:
    """An Agent of the swarm as the engine knows it. NAME is a plain word, of its own in this run:
    an Agent's name is a label, and two Agents may carry the same one."""
    name: str
    agent: Agent


class Exchange:
    def __init__(self, swarm, link, agent, messages, context_variables, asked: Asked):
        self.swarm, self.link, self.asked = swarm, link, asked
        self.talk = Conversation(messages, context_variables)
        self.workers, self.raised, self.first = {}, None, agent

    def go(self) -> Response:
        """The run, from the first Agent to the one that finishes. What the caller's code raised is raised again."""
        self.home = Path(tempfile.mkdtemp(prefix="swarm-"))
        try:
            self._build()
            output = self.system.run({"messages": self.talk.begins}, to=self.worker(self.first).name)
        finally:
            shutil.rmtree(self.home, ignore_errors=True)
        if self.raised is not None:
            raise self.raised
        return self.response(self.workers[output.agent].agent)

    def response(self, agent) -> Response:
        return Response(messages=self.talk.added(), agent=agent, context_variables=self.talk.context)

    # -- the system

    def _build(self):
        points = ("budget_widen", "unlisted_tool_request")
        h = human.build({"authorities": [{"id": OWNER, "holds": list(points)}], "protected": [],
                         "judgment_points": [{"point": p, "daily_cap": 1000, "timeout_s": 0, "on_timeout": "freeze"}
                                             for p in points]}, self.home)
        world = self.home / "world"                  # what a function changes is outside anything the engine watches
        world.mkdir(exist_ok=True)
        r = InPlace({"models": [], "budget": [], "claim_window_s": 3600}, [], self.home, h, name="swarm", world=world)
        u = tooluse.build({"tools": []})
        u.runtime = r
        m = memory.build({"sources": [{"id": f"conversation.{part}", "form": "workspace"} for part in PARTS]}, self.home)
        self.hurm = Hurm(human=h, tooluse=u, runtime=r, memory=m, world=world)
        self.contact = Contact(self.hurm, "swarm")
        agents = self.contact.agents                 # filled as the Agents are met
        first = self.worker(self.first)
        self.system = System("swarm", {"name": "swarm", "entry": first.name}, self.hurm, agents, self.contact, {})

    def worker(self, agent) -> Worker:
        """The Worker that AGENT, this very object, is; bound now if it was not met before."""
        found = next((w for w in self.workers.values() if w.agent is agent), None)
        if found is not None:
            return found
        plain = re.sub(r"[^A-Za-z0-9_-]+", "_", agent.name).strip("_-")[:60] or "agent"
        taken, name, n = {w.casefold() for w in self.workers}, plain, 1       # it is a file name in the state
        while name.casefold() in taken:
            n += 1
            name = f"{plain}-{n}"
        worker = self.workers[name] = Worker(name, agent)
        self.contact.agents[name] = self._lifecycle(worker)
        return worker

    def _lifecycle(self, worker) -> Lifecycle:
        model, parts = self.asked.model_override or worker.agent.model, [f"conversation.{p}" for p in PARTS]
        self.hurm.runtime.models[worker.name] = {"id": worker.name, "model": model, "version": "not pinned",
                                                 "family": "unknown", "provider": "the caller's client"}
        create = {"model": worker.name, "config_version": "1", "seed": 0, "temperature": 0, "requires": ["messages"],
                  "reads": parts, "writes": parts, "tools": []}
        return Lifecycle(worker.name, Role("worker", "its turns in the conversation", "an answer, or a handoff",
                                           lambda agent, run, candidate, verdict: candidate.artifact),
                         recreate.build(create), ChatAct(self, worker), evaluate.build({"max_attempts": 1, "criteria": []}),
                         improve.build({"n": 1}),
                         Interface(worker.name, self.hurm, create["reads"], create["writes"], [], self.contact))

    def _admit(self, iface, tool) -> str:
        self.hurm.tooluse.tools[tool.name] = tool
        if tool.name not in iface.tools:
            iface.tools.append(tool.name)
        return tool.name

    def function(self, iface, name, function) -> str:
        """The Worker's function NAME as a tool on its whitelist. What it does to the world is its own
        affair: the engine is told no more than that it is called."""
        return self._admit(iface, tooluse.Tool(f"{iface.agent}/{name}", "function", "observe", None,
                                               takes=["arguments"], needs=["arguments"], function=function))

    def edge(self, iface, target) -> str:
        """The handoff from the Worker of IFACE to TARGET, as a tool on its whitelist."""
        return self._admit(iface, tooluse.Tool(f"{iface.agent}->{target.name}", "handoff", "handoff", None, target=target.name))
