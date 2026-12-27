"""One `Swarm.run` as one task of a SATE.C system.

A swarm has no package to build a system from: its Agents are Python objects, and which of them
there are shows only when one returns another. So the system is put together here, for one run,
from the engine's own parts (`src/`), and grows while it runs:

    S  Create binds each Worker when the task comes to it: its model, its tools, its rights
    A  `ChatAct`: one model call after another, and the calls each reply asks for
    T  Evaluate, on the Agent that finishes the task: the criteria of the `Guard`. Upstream asks
       nothing of an answer, so without one there is only the engine's own check, that the run
       stayed in its scope
    C  an Agent returned by a tool is a handoff: the task is the other Agent's, and does not come back
    H U R M   the owner, the functions, the ledger and the records, the shared conversation

Upstream's behaviour is what this does with no `Guard` and no folder to keep the run in.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import sys
import tempfile
from collections import defaultdict
from contextlib import contextmanager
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
from records import BadCall, Blocked, Candidate, Check, HumanStop, Stop, case_id_problem, write_atomic   # noqa: E402,F401  (core.py)
from sate import evaluate, improve, recreate         # noqa: E402
from satec import Role                               # noqa: E402
from satec.interaction import Contact                # noqa: E402
from system import System                            # noqa: E402

from . import kept                                   # noqa: E402
from .conversation import PARTS, RIGHTS, Conversation        # noqa: E402
from .guard import Stopped                           # noqa: E402
from .tools import Calls, invoke                     # noqa: E402
from .types import Agent, ChatCompletionMessageToolCall, Function, Response, Result       # noqa: E402
from .util import debug_print, merge_chunk           # noqa: E402

CALLS = ContextVar("swarm-calls", default=None)      # how the run that is on carries out the calls of a message
OWNER = "owner"                                      # the human of a swarm: whoever runs it
CONVERSATION = "conversation"                        # its name in the engine's records: a folder holds one
APPROVAL = "tool_approval"                           # the judgment point before a call a human has to approve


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
    there is), or a call returned another Agent (a handoff). A run that is gone on with is entered
    where it was cut off: at the calls that are not answered, or the handoff that was not made."""
    spec = {}

    def __init__(self, exchange, worker):
        self.x, self.worker = exchange, worker

    def run(self, agent, run, feedback) -> Candidate:
        x = self.x
        try:
            return self._turns(agent.interface, run, feedback)
        except Exception as failure:                 # the lifecycle turns it into an Output; the caller gets it as it was
            if failure is x.theirs or not isinstance(failure, Stop):
                x.raised = failure
            elif type(failure) is Stop and failure.__cause__ is not None:     # Interface.call's own words around it
                x.raised = failure.__cause__
            raise

    def _turns(self, iface, run, feedback) -> Candidate:
        x, talk, asked, me = self.x, self.x.talk, self.x.asked, self.worker.name
        x.hurm.runtime.beat(iface.agent, run.run_id, "act")
        if feedback:
            talk.say({"role": "system", "content": "The last answer is not accepted. What it does not hold:\n" + "\n".join(
                f"- {f['criterion']}: {json.dumps(f['observation'], default=str)}" for f in feedback)})
        else:
            talk.held(me, run.assignment.had, run.assignment.payload.get("handoff"))
            talk.at = talk.at or me
        answered = bool(talk.by) and talk.messages[-1].get("role") == "assistant" and talk.batch is None and talk.at == me
        #   True at the start only for a run cut off between its answer and the evaluation of it
        while not answered:
            if talk.batch is not None:
                self._carry_out(iface, run, called(talk.messages[-1]))
            if talk.at != me:
                target = x.named(talk.at)
                try:
                    return Candidate(handoff=iface.call(run, x.edge(iface, target), agent=target.name))
                except BadCall as refused:
                    talk.stays(str(refused))
            if not len(talk.added()) < asked.max_turns:
                break
            x.hurm.runtime.budget.charge("model_calls", 1, f"{iface.agent}, {self.worker.agent.model}")
            calls = self._reply(iface)
            if not calls or not asked.execute_tools:
                debug_print(asked.debug, "Ending turn.")
                break
            self._carry_out(iface, run, calls)
        return Candidate({"messages": len(talk.added())})      # what is delivered is the conversation; this says how much of it

    def _context(self, iface) -> dict:
        """The context as this Worker has it: the one there is, if it may read and write it."""
        reads, writes = PARTS[1] in iface.reads, PARTS[1] in iface.writes
        return self.x.talk.context if reads and writes else copy.deepcopy(self.x.talk.context) if reads else {}

    def _reply(self, iface):
        """One model call: what it said is added to the conversation, and the calls it asks for are returned."""
        x, talk, asked = self.x, self.x.talk, self.x.asked
        history = talk.messages if PARTS[0] in iface.reads else talk.seen_by(self.worker.name)
        completion = x.do(lambda: x.swarm.get_chat_completion(
            agent=self.worker.agent, history=history, context_variables=self._context(iface),
            model_override=asked.model_override, stream=x.link.emit is not None, debug=asked.debug))
        if x.link.emit is not None:
            message = self._streamed(completion)
            debug_print(asked.debug, "Received completion:", message)
            talk.say(message, calls=bool(message["tool_calls"]) and asked.execute_tools)
            return called(message)
        message = completion.choices[0].message
        debug_print(asked.debug, "Received completion:", message)
        message.sender = self.worker.agent.name
        talk.say(json.loads(message.model_dump_json()),      # to avoid OpenAI types (?), says upstream
                 calls=bool(message.tool_calls) and asked.execute_tools)
        return message.tool_calls

    def _streamed(self, completion) -> dict:
        """The message the chunks of COMPLETION add up to, each chunk handed to the caller on the way.
        Its sender is the Agent the run started at, whoever speaks: so upstream has it, and the
        chunks have it right."""
        x, over = self.x, object()
        message = {"content": "", "sender": x.first.name, "role": "assistant", "function_call": None,
                   "tool_calls": defaultdict(lambda: {"function": {"arguments": "", "name": ""}, "id": "", "type": ""})}
        x.link.emit({"delim": "start"})
        chunks = x.do(lambda: iter(completion))
        while (chunk := x.do(lambda: next(chunks, over))) is not over:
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
        """The calls of one message, through the interface, and what they came to in the conversation."""
        x, talk, context = self.x, self.x.talk, self._context(iface)
        copied = context is not talk.context
        calls, before = Governed(self, iface, run), marks(context) if copied else {}
        token = CALLS.set(calls)
        try:
            partial = x.swarm.handle_tool_calls(tool_calls, self.worker.agent.functions, context, x.asked.debug)
        finally:
            CALLS.reset(token)
        if copied:
            set_here = {k: context[k] for k, mark in marks(context).items() if before.get(k) != mark}
            partial.context_variables = {**set_here, **partial.context_variables}
            if partial.context_variables and PARTS[1] not in iface.writes:
                x.hurm.runtime.log("blocked", {"agent": iface.agent, "run": run.run_id, "outside_write_scope": [PARTS[1]]})
                raise Blocked(f"{iface.agent}: it set {', '.join(map(str, partial.context_variables))} in the context, which it "
                              "has no right to write; nothing of it was taken over")
        if partial.agent:
            talk.settle(partial, x.worker(partial.agent).name, calls.named)
        else:
            talk.settle(partial)


def marks(context) -> dict:
    """What tells whether a value of CONTEXT was changed: its text, or which object it is if it has none."""
    def mark(value):
        try:
            return json.dumps(value, sort_keys=True)
        except (TypeError, ValueError, RecursionError):
            return id(value)
    return {k: mark(v) for k, v in context.items()}


class Governed(Calls):
    """The calls of one message, each through the Worker's interface: on its whitelist, charged, and
    written down with how it ended. One a human has to approve is asked about first; one that was
    made before the run was cut off is not made again."""

    def __init__(self, act, iface, run):
        self.x, self.iface, self.run = act.x, iface, run
        self.named = None                            # the last call that named another Agent

    def kept(self, place):
        batch = self.x.talk.batch
        if batch["started"] == place:                # nobody knows how far it came, and it may not be one to make twice
            self.x.talk.came_to(place, "Error: the run was cut off during this call. It is not known whether it took "
                                       "effect, and it was not made again.")
        found = batch["results"].get(str(place))
        if found is None:
            return None
        agent = self.x.named(found["agent"]).agent if found["agent"] else None
        return Result(value=found["value"], context_variables=found["context_variables"], agent=agent)

    def read(self, place, text):
        try:
            return super().read(place, text)
        except Exception as failure:
            self._failed(place, failure)
            raise

    def make(self, place, name, func, arguments, context_variables, cast):
        x, talk = self.x, self.x.talk
        if name in x.guard.approve:
            refused = self._approval(place, name, arguments)
            if refused is not None:
                talk.came_to(place, refused)
                return Result(value=refused)

        def function(ctx, arguments):
            return x.do(lambda: cast(invoke(func, arguments, context_variables)))
        tool = x.function(self.iface, name, function)
        talk.starts(place)
        try:
            result = self.iface.call(self.run, tool, arguments=arguments)
        except Stop as stop:
            if stop.__cause__ is not None or stop is x.theirs:       # the function raised; else it was not started
                self._failed(place, stop.__cause__ or stop)
            else:
                talk.batch["started"] = None
                talk.save()
            raise
        talk.came_to(place, result.value, result.context_variables, x.worker(result.agent).name if result.agent else None)
        return result

    def note(self, place, result):
        if result.agent:
            self.named = place

    def _failed(self, place, failure):
        self.x.talk.came_to(place, f"Error: {type(failure).__name__}: {failure}")

    def _approval(self, place, name, arguments) -> str | None:
        """None: a human approved this call, with these arguments. A text: they did not, and this is
        what the model is told. With no answer yet the run stops, and is gone on with at this call."""
        x, human = self.x, self.x.hurm.human
        asked = x.talk.batch["asked"].get(str(place))
        decision = human.answered(asked) if asked else None
        if decision is None and (not asked or (human.dir / f"{asked}.invalid.json").exists()):
            decision = human.ask(APPROVAL, {"agent": self.iface.agent, "function": name, "arguments": arguments,
                                            "choices": ["approve", "reject"]})
            x.talk.asks(place, decision.question)
        if decision is None or decision.choice == "freeze":
            x.question = x.talk.batch["asked"][str(place)]
            raise HumanStop(f"{self.iface.agent}: {name} waits for a human's approval; it was not called")
        x.hurm.runtime.log("approvals", {"run": self.run.run_id, "function": name, "arguments": arguments,
                                         "choice": decision.choice, "by": decision.by, "question": decision.question})
        if decision.choice == "approve":
            return None
        return f"Error: a human did not approve this call; it was not made. {decision.note}".strip()


@dataclass
class Worker:
    """An Agent of the swarm as the engine knows it. NAME is a plain word, of its own in this run:
    an Agent's name is a label, and two Agents may carry the same one."""
    name: str
    agent: Agent


def plain_name(agent) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", agent.name).strip("_-")[:60] or "agent"


class Exchange:
    """One run. OPENS(this) returns its Conversation. GUARD is what is asked of it beyond upstream (guard.py),
    HOME the folder it is kept in, or None, and KNOWN the Agents that a name in that folder may mean."""

    def __init__(self, swarm, link, opens, asked: Asked, guard, first=None, home=None, known=None):
        self.swarm, self.link, self.opens, self.asked, self.guard = swarm, link, opens, asked, guard
        self.home, self.known, self.strict = home, {} if known is None else known, home is not None or not guard.plain
        self.workers, self.first = {}, first
        self.theirs, self.raised, self.question = None, None, None     # what the caller's code raised; what the run ended
                                                                       # with because of it; what a human was asked

    def do(self, fn):
        """FN, a piece of the caller's code, where the caller's code runs."""
        try:
            return self.link.do(fn)
        except Exception as failure:
            self.theirs = failure
            raise

    def go(self) -> Response:
        """The run, from the Agent that has the task to the one that finishes it. What the caller's code
        raised is raised again; any other end but an accepted answer is a `Stopped`."""
        with self._folder() as self.dir:
            self.talk = self.opens(self)
            if self.talk.over:                       # gone on with, and finished before
                return self.response(self.agent(self.talk.holder))
            self._build()
            output = self.system.run({"messages": self.talk.begins}, task_id=self.talk.task, conversation=CONVERSATION)
            if self.raised is not None:
                raise self.raised
            response = self.response(self.workers[output.agent].agent)
            if output.status != "accepted":
                raise Stopped(output.status, output.detail, response, self.home and self.home.name, self.question, output.failed)
            self.talk.over = True
            self.talk.save()
        return response

    def response(self, agent) -> Response:
        return Response(messages=self.talk.added(), agent=agent, context_variables=self.talk.context)

    @contextmanager
    def _folder(self):
        """The folder of the engine's state: HOME, or one that is gone when the run is over."""
        if self.home is not None:
            with kept.alone(self.home):
                yield self.home
            return
        place = Path(tempfile.mkdtemp(prefix="swarm-"))
        try:
            yield place
        finally:
            shutil.rmtree(place, ignore_errors=True)

    # -- the system

    def _build(self):
        guard, points = self.guard, ("budget_widen", "unlisted_tool_request", APPROVAL)
        h = human.build({"authorities": [{"id": OWNER, "holds": list(points)}], "protected": [],
                         "judgment_points": [{"point": p, "daily_cap": 1000, "on_timeout": "freeze",
                                              "timeout_s": guard.wait_s if p == APPROVAL else 0} for p in points]},
                        self.dir, answers=guard.answers)
        world = self.dir / "world"                   # what a function changes is outside anything the engine watches
        world.mkdir(exist_ok=True)
        lines = [{"dimension": d, "warning": most, "hard_cap": most} for d, most in guard.limits.items()]
        r = InPlace({"models": [], "budget": lines, "claim_window_s": 3600}, [], self.dir, h, name="swarm", world=world)
        u = tooluse.build({"tools": []})
        u.runtime = r
        m = memory.build({"sources": [{"id": part, "form": "workspace"} for part in PARTS]}, self.dir)
        self.hurm = Hurm(human=h, tooluse=u, runtime=r, memory=m, world=world)
        self.contact = Contact(self.hurm, "swarm")   # its agents are filled in as the Agents are met
        self.contact.loops = guard.loops
        talk = self.talk
        if talk.holder is None:                      # a new task
            talk.first = talk.holder = talk.at = self.worker(self.first).name
            talk.task = r.new_task_id()
        self.first, holder = self.agent(talk.first), self.named(talk.holder).name
        # The engine takes a task that stopped for one that is over, and forgets who had it. It is told again.
        m.set_owner(CONVERSATION, {"agent": holder, "task_id": talk.task, "had": talk.had, "handoff": talk.handed})
        talk.save()
        self.system = System("swarm", {"name": "swarm", "entry": holder}, self.hurm, self.contact.agents, self.contact, {})

    def worker(self, agent) -> Worker:
        """The Worker that AGENT is; bound now if it was not met before. Upstream knows an Agent by the
        object. Where a name decides something (a right, an edge, who goes on after a break) it has
        to mean one Agent, and a second one of the same name is refused."""
        found = next((w for w in self.workers.values() if w.agent is agent or (self.strict and w.agent == agent)), None)
        if found is not None:
            return found
        name = plain = plain_name(agent)
        taken, n = {w.casefold() for w in self.workers}, 1       # it is a file name in the state
        while name.casefold() in taken:
            if self.strict:
                raise ValueError(f"two different Agents are named {agent.name!r}; in a run that is guarded or kept, a name is one Agent")
            n += 1
            name = f"{plain}-{n}"
        worker = self.workers[name] = Worker(name, agent)
        self.known[name] = agent
        self.contact.agents[name] = self._lifecycle(worker)
        return worker

    def named(self, name: str) -> Worker:
        """The Worker of this NAME, which may be from a run that was cut off."""
        return self.workers.get(name) or self.worker(self.agent(name))

    def agent(self, name: str) -> Agent:
        if name not in self.known:
            raise ValueError(f"the conversation is with {name!r}, and no such Agent is known here: name it in Swarm(agents=[...])")
        return self.known[name]

    def _lifecycle(self, worker) -> Lifecycle:
        model, guard = self.asked.model_override or worker.agent.model, self.guard
        self.hurm.runtime.models[worker.name] = {"id": worker.name, "model": model, "version": "not pinned",
                                                 "family": "unknown", "provider": "the caller's client"}
        rights = guard.rights.get(worker.agent.name, RIGHTS)
        reads = [p for p, right in zip(PARTS, RIGHTS) if right in rights]
        writes = [PARTS[0]] + [PARTS[1]] * ("write context" in rights)
        create = {"model": worker.name, "config_version": "1", "seed": 0, "temperature": 0, "requires": ["messages"],
                  "reads": reads, "writes": writes, "tools": []}
        return Lifecycle(worker.name, Role("worker", "its turns in the conversation", "an answer, or a handoff",
                                           lambda agent, run, candidate, verdict: candidate.artifact,
                                           checks=[self._criterion(worker, *c) for c in guard.criteria.items()]),
                         recreate.build(create), ChatAct(self, worker),
                         evaluate.build({"max_attempts": guard.attempts, "criteria": []}), improve.build({"n": 1}),
                         Interface(worker.name, self.hurm, reads, writes, [], self.contact))

    def _criterion(self, worker, name, holds):
        """HOLDS, a function of the Response, as a check of Evaluate. It is shown a copy."""
        def check(agent, run, candidate) -> Check:
            try:
                seen = self.link.do(lambda: holds(copy.deepcopy(self.response(None)).model_copy(update={"agent": worker.agent})))
            except Exception as failure:             # it cannot say, and what nobody can say is not accepted
                seen = None, f"{type(failure).__name__}: {failure}"
            passed, seen = seen if isinstance(seen, tuple) else (seen, None)
            return Check(name, "outcome", None if passed is None else bool(passed), seen, by="the caller's criterion")
        return check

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
        """The handoff from the Worker of IFACE to TARGET, as a tool: on its whitelist, unless the guard
        names who it may hand to and TARGET is not among them."""
        name, edges = f"{iface.agent}->{target.name}", self.guard.handoffs
        if edges is not None and target.agent.name not in edges.get(self.workers[iface.agent].agent.name, ()):
            return name
        return self._admit(iface, tooluse.Tool(name, "handoff", "handoff", None, target=target.name))
