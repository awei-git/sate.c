"""A JSON project file run by the role engine: Runtime schedules the file's `flow`.

There is one engine (docs/architect.md §1). A JSON project file (framework/project.template.json)
is bound like any other project (satec/project.py `from_template`), and its `flow` is the plan
Runtime carries out with no model call of its own:

| flow step                    | part                                                          |
|------------------------------|---------------------------------------------------------------|
| assign_models                | Runtime: model access; each agent's Create pins what it got   |
| agent_step                   | an assignment to each listed agent, through Contact; the      |
|                              | agent runs its whole lifecycle and its Act is the prompt step |
| agent_step, mode parallel    | C: bounded fan-out, the agents' lifecycles run at once        |
| tool                         | toolUse: Runtime's call through the interface, under the      |
|                              | whitelist, act tools read back (I-13)                         |
| repeat                       | Trust: the route revise, at most lifecycle.revise_max passes  |
| branch                       | a step of the plan: skip ahead (or to `end`) when a stored value says so |

An agent may also call tools by its own choice inside a prompt step: the observe tools in its
`tools` list, at most N times in one step, where N is the Budget line of scope
TOOL_CALLS ("tool calls in one agent step"); without that line it calls none. A reply that is
exactly {"call": TOOL, "args": {...}} is such a call: it goes through the agent's own interface
(whitelist, mode, log), parameters named like a run variable (workdir) take the run's value,
and the result goes into the step's next prompt. Any other reply is the step's answer. Each turn
is one model call, recorded under the step's key like any other, and the tool results are
computed again on replay, so a run with agent tool calls still replays offline.

A file whose one agent calls every tool of its flow itself (execjson.single_agent) runs as that
agent's single lifecycle (docs/architect.md §4): one assignment, whose Act is the whole flow
(prompt steps are model calls, tool steps the agent's own calls through its interface, a
judgment point a builtin `human:POINT` tool) and whose Eval runs the criteria's instruments. A
revise route sends the failures back to Act, where a prompt reads them as `run:feedback`.

`Run` is the run's record: what a value, a reference or a prompt input means, and each agent's
memory rights (the vocabulary satec/execjson.py documents). `Flow` is Runtime carrying the plan
out over it. Reading and checking the file stays in satec/execjson.py.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from .execjson import (AccessDenied, ProjectError, ReplayClient, command, expand_shell, placeholders,
                       resolve, single_agent)
from .hurm.tooluse import Tool
from .interface import ADMITS, ApplicationInterface
from .provider import ModelResponse
from .records import Assignment

RUNTIME = SimpleNamespace(name="runtime", act_tools=True)
TOOL_CALLS = "tool calls in one agent step"     # the Budget line's scope (dimension attempts)


def _tool_call(raw):
    """A reply that asks for a tool: exactly {"call": name, "args": {...}} (args optional), as
    JSON, possibly in one code fence. None for any other reply."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    if not text.startswith("{"):
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return None
    if isinstance(value, dict) and set(value) <= {"call", "args"} and isinstance(value.get("call"), str) \
            and isinstance(value.get("args", {}), dict):
        return {"call": value["call"], "args": value.get("args") or {}}
    return None


# ---------------------------------------------------------------------- the run's record
#
# What the file's references, prompt inputs and memory rights mean during one run. `Flow` below
# is Runtime carrying the plan out over it.

def _fill(value, **names):
    if isinstance(value, str):
        return value.format(**names)
    if isinstance(value, dict):
        return {k: _fill(v, **names) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, **names) for v in value]
    return value


def _parse(raw: str, response: dict):
    if response["format"] != "json":
        return raw
    raw = raw.strip()
    if response["strip_code_fence"] and raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0]
    return json.loads(raw)


class Run:
    def __init__(self, doc, clients=None, data=None, variables=None, repo=None, clock=None, execute=False):
        self.doc, self.clients, self.repo, self.execute = doc, clients or {}, repo, execute
        self.agents = {a["id"]: a for a in doc["agents"]}
        self.sources = {m["id"]: m for m in doc["hurm"]["memory"]["sources"]}
        self.tools = {t["tool"]: t for t in doc["hurm"]["tooluse"]["whitelist"]}
        self.syntax = doc["prompts"]["syntax"]
        self.texts = {k: t["text"] for k, t in doc["prompts"]["texts"].items()}
        self.data = dict(data or {})
        self.vars = dict(variables or {})
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.run = {}                      # step outputs: run["round1"]["macro"] = {...}
        self.assignment = {}               # agent id -> client id
        self.calls = []                    # every model call, in order
        self.commands = []                 # every command line built for a cli agent
        self.events = []                   # failures and skipped steps
        self.tool_results = {}
        self.passes = {}                   # repeat step id -> passes through its loop so far
        self.returncode = None
        self.failures = []                 # what each failed call's on_error.record says, in order
        self.attempts = {}                 # agent id -> every call made for it, with its outcome
        self.answered = {}                 # agent id -> identity of the client whose reply was kept
        self.providers = {c["id"]: c["provider"] for c in doc["hurm"]["runtime"]["clients"]}
        run_s = doc["hurm"]["runtime"]["timeouts"].get("run_s")
        self.deadline_s = float(run_s) if run_s is not None and run_s > 0 else None
        self.deadline = None               # set when the run starts

    # memory, behind each agent's rights
    def read(self, agent, sid):
        if sid not in agent["memory"]["read"]:
            raise AccessDenied(f"{agent['id']} may not read {sid}")
        if sid.startswith("run."):
            return self.run.get(sid[4:], {})
        if sid in self.data:
            return self.data[sid]
        locator = self.sources[sid]["locator"]
        if locator["kind"] in ("constant", "argument"):
            return locator["default"]
        if locator["kind"] == "file" and locator["ref"] is not None:
            return Path(expand_shell(locator["ref"], self.vars)).read_text()
        raise ProjectError(f"no value supplied for memory source {sid}")

    def write(self, agent, sid, value, keyed):
        if sid not in agent["memory"]["write"]:
            raise AccessDenied(f"{agent['id']} may not write {sid}")
        if not sid.startswith("run."):
            raise ProjectError(f"a step can only store its reply in a run.* source, not {sid}")
        if keyed:
            self.run.setdefault(sid[4:], {})[agent["id"]] = value
        else:
            self.run[sid[4:]] = value

    def variable(self, name):
        if name not in self.vars:
            raise ProjectError(f"no value for run variable {name}")
        return self.vars[name]

    def render(self, agent, spec):
        kind, _, sid = spec["from"].partition(":")
        if kind == "var":
            value = self.variable(sid)
        elif kind == "run":
            value = self.read(agent, "run." + sid)
            if spec["select"] == "self":
                value = value[agent["id"]]
            elif spec["select"] == "others":
                value = {k: v for k, v in value.items() if k != agent["id"]}
            elif spec["select"] is not None:
                value = value.get(spec["select"], spec["missing"]) if isinstance(value, dict) else spec["missing"]
        elif kind == "memory":
            value = self.read(agent, sid)
            if spec["select"] == "own_entry":      # a mapping gives each agent its own entry
                value = value.get(agent["id"], spec["missing"]) if isinstance(value, dict) else value
            elif spec["select"] is not None:
                raise ProjectError(f"unknown select {spec['select']} for a memory source")
        else:
            raise ProjectError(f"unknown input source {spec['from']}")
        how = spec["render"]
        if how == "text":
            return str(value)
        if how == "isoformat":
            return value.isoformat()
        if how == "json":
            return json.dumps(value, indent=spec["indent"], default=str if spec["default"] == "str" else None)
        if how == "newline_prefixed_or_empty":
            return ("\n" + value) if value else ""
        if how == "call":
            return resolve(spec["call"], self.repo)(value)
        raise ProjectError(f"unknown render {how}")

    # steps
    def assign(self, step):
        if not self.clients:
            raise ProjectError("no model clients")
        used = set()
        for aid in step["agents"]:
            model = self.agents[aid]["model"]
            if model["policy"] != "preferred_unused_else_first_available":
                raise ProjectError(f"agent {aid}: assign_models cannot apply policy {model['policy']}")
            pick = next((p for p in model["prefer"] if p in self.clients and p not in used), None)
            if pick is None:
                pick = next(iter(self.clients))
            else:
                used.add(pick)
            self.assignment[aid] = pick

    def chain(self, agent):
        model = agent["model"]
        if model["policy"] == "fallback_chain_first_valid_reply":
            names = [n for n in model["prefer"] if n in self.clients] or [next(iter(self.clients))]
            return [self.clients[n] for n in names]
        if agent["id"] not in self.assignment:
            raise ProjectError(f"agent {agent['id']} has no model; the flow has not assigned one")
        return [self.clients[self.assignment[agent["id"]]]]

    def prompt(self, agent, spec):
        inputs = {name: self.render(agent, s) for name, s in spec["inputs"].items()}
        text = self.texts[spec["prompt"]]
        return text.format(**inputs) if self.syntax == "python-format" else expand_shell(text, inputs)

    def identity(self, client):
        return {"client": client.name, "provider": self.providers.get(client.name, client.name),
                "model": getattr(client, "model", None)}

    async def ask(self, client, prompt, system, temperature):
        call = self.doc["hurm"]["runtime"]["call"]
        if call is None:
            return await client.generate(prompt, system=system, temperature=temperature)
        return await resolve(call, self.repo)(client, prompt, system=system, temperature=temperature,
                                              deadline=self.deadline)

    def cli_step(self, step, agent, spec):
        argv = command(agent, {**self.vars, "prompt": self.prompt(agent, spec)})
        self.commands.append({"agent": agent["id"], "step": step["step"], "argv": argv,
                              "timeout_s": agent["runtime"]["timeout_s"]})
        if self.execute:
            done = subprocess.run(argv, stdin=subprocess.DEVNULL, timeout=agent["runtime"]["timeout_s"])
            self.returncode = done.returncode
            if done.returncode != 0:
                self.events.append({"step": step["id"], "agent": agent["id"], "returncode": done.returncode})
                if step["on_error"] == "raise":
                    raise ProjectError(f"{agent['id']} exited {done.returncode}")

    def payload(self):
        return {key: self.value(spec, strict=False) for key, spec in self.doc["output"]["payload"].items()}

    def value(self, ref, strict=True):
        """What a value in a tool's args or in output.payload stands for (the module text lists
        the forms). `strict`: a run variable that was not given is an error, not null."""
        if isinstance(ref, list):
            return [self.value(v, strict) for v in ref]
        if isinstance(ref, dict):
            if set(ref) == {"bool"}:
                return bool(self.value(ref["bool"], strict))
            if set(ref) == {"sha256_json"}:
                value = self.value(ref["sha256_json"], strict)
                return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False)
                                      .encode("utf-8")).hexdigest() if value else None
            if set(ref) == {"any", "where"}:
                return any(isinstance(entry, dict) and all(entry.get(k) == v for k, v in ref["where"].items())
                           for entry in self.value(ref["any"], strict))
            return {k: self.value(v, strict) for k, v in ref.items()}
        if not isinstance(ref, str) or not ref.startswith("$"):
            return ref
        head, _, rest = ref[1:].partition(".")
        if head == "payload":
            spec = self.doc["output"]["payload"]
            if rest and rest not in spec:
                raise ProjectError(f"{ref}: output.payload has no key {rest}")
            return self.value(spec[rest], strict=False) if rest else self.payload()
        if head == "var" and rest:
            return self.variable(rest) if strict else self.vars.get(rest)
        if head == "run" and rest:
            source, _, key = rest.partition(".")
            value = self.run.get(source, {})
            if not key:
                return value
            return value.get(key) if isinstance(value, dict) else None
        if head == "memory" and rest in self.sources:
            return self.data[rest] if rest in self.data else self.sources[rest]["locator"]["default"]
        if ref == "$budget":
            return [dict(line) for line in self.doc["input"]["budget"]["lines"]]
        if ref == "$clients.stats":
            return {n: c.get_stats() for n, c in self.clients.items()}
        if ref == "$agent.returncode":
            return self.returncode
        if ref == "$failures":
            return list(self.failures)
        if ref == "$assigned":
            return {aid: self.identity(self.clients[cid]) for aid, cid in self.assignment.items()}
        if ref == "$deadline.seconds":
            return self.deadline_s
        if head in ("chain", "attempts", "answered") and rest in self.agents:
            if head == "chain":
                return [c.name for c in self.chain(self.agents[rest])]
            return list(self.attempts.get(rest, [])) if head == "attempts" else self.answered.get(rest)
        raise ProjectError(f"unknown reference {ref}")

    def repeat(self, step):
        """True when the flow goes back: the condition holds and a pass is left."""
        done = self.passes.get(step["id"], 1)
        if step["store"] is not None:
            self.run[step["store"][4:]] = done
        again = (self.value(step["args"]["while"]) == step["args"]["equals"]
                 and done < self.doc["lifecycle"]["revise_max"])
        if again:
            self.passes[step["id"]] = done + 1
        return again



def python_tool(entry: dict, repo) -> Tool:
    """A whitelisted Python tool of a JSON file, as the interface calls it: `fn(ctx, **args)`."""
    params = entry["parameters"]

    def fn(ctx, **args):
        target = resolve(entry["entrypoint"]["ref"], repo)
        # by position only up to the first parameter the call leaves out; the rest by name (a
        # positional list that skipped one would bind each later value to the wrong parameter)
        positional = []
        for p in params:
            if p["keyword_only"] or p["name"] not in args:
                break
            positional.append(args.pop(p["name"]))
        return target(*positional, **args)

    return Tool(entry["tool"], entry["mode"], fn, readback=readback(entry, repo),
                doc=entry["contract"] or "")


def readback(entry: dict, repo):
    """The read-back the file declares for a tool (I-13), or None.

    `readback.ref` names the function the tool's own code runs after its write: the Tetra
    ledger's `_read_back`, a built tool's read-back from its doc. It raises when the state it
    reads disagrees with the write, so the call fails there; a call that returns has been read
    back. The interface records which function did it."""
    rb = entry["readback"]
    if rb["when"] == "none" or rb["ref"] is None:
        return None
    note = f"{rb['ref']} ({rb['when']}), run by the tool; it raises when the state disagrees"
    return lambda ctx, args, result: {"matches": True, "by": note}


def human_tool(entry: dict, system) -> Tool:
    """A judgment point as the agent reaches it: a whitelisted tool whose entrypoint is
    `builtin` `human:POINT`. The call asks the system's Human at that point (hurm.human.gates)
    and returns the answer; the point's own timeout, cap and timeout action apply."""
    point = entry["entrypoint"]["ref"][len("human:"):]

    def fn(ctx, **args):
        human = system.human
        if hasattr(human, "ask"):
            return human.ask(point, args)
        d = human.decide(point, args, next(iter(human.authorities), "human"))
        return {"choice": d.choice, "note": d.note, **(d.modified or {})}

    return Tool(entry["tool"], entry["mode"], fn, doc=entry["contract"] or f"ask the human at {point}")


def runtime_interface(system) -> ApplicationInterface:
    """The interface Runtime calls the flow's tools through: the tools whose callers the file
    lists as `runtime`, nothing else."""
    doc = system.project.doc
    allow = [t["tool"] for t in doc["hurm"]["tooluse"]["whitelist"] if "runtime" in t["callers"]]
    return ApplicationInterface("runtime", RUNTIME, system.project,
                                {"hurm": {"tooluse": {"allow": allow}}}, system.registry,
                                system.runtime, system.memory, system.human, system, system.emit)


class Flow(Run):
    def __init__(self, system, clients=None, data=None, variables=None, repo=None, clock=None,
                 execute=False):
        super().__init__(system.project.doc, clients, data, variables, repo, clock, execute)
        self.sys = system
        self.lock = threading.Lock()
        self.raised: dict = {}          # task id -> the error that stops the flow
        self.outputs: list = []         # (assignment, Output) for every agent step, in order
        self.run_id = None
        self.failed_by: list = []       # the agent of each entry of self.failures
        self.steps = {s["id"]: s for s in self.doc["flow"]}
        self.single = single_agent(self.doc)
        self.rounds: list = []          # one agent's Eval, round by round: route and checks
        self.spent_before: dict = {}    # client -> its cost figure before the call in flight
        self.enable, self.tool_args = (), {}
        system.flow = self

    async def go(self, enable=(), tool_args=None):
        flow, i = self.doc["flow"], 0
        self.run_id = self.sys.runtime.new_run_id("runtime")
        self.deadline = time.monotonic() + self.deadline_s if self.deadline_s is not None else None
        self.enable, self.tool_args = enable, tool_args or {}
        if self.single:
            for step in flow:
                if step["op"] == "assign_models":
                    self.assign(step)
            aid = self.doc["agents"][0]["id"]
            await asyncio.to_thread(self.dispatch, aid, {"plan": True, "step": None, "keyed": False},
                                    "the whole flow, as its Act")
            return self.result()
        while i < len(flow):
            step = flow[i]
            i += 1
            if step["optional"] and step["id"] not in enable:
                self.events.append({"step": step["id"], "skipped": "optional step not enabled"})
            elif step["op"] == "assign_models":
                self.assign(step)
            elif step["op"] == "agent_step":
                await self.agent_step(step)
            elif step["op"] == "tool":
                self.tool(step, (tool_args or {}).get(step["id"]))
            elif step["op"] == "repeat" and self.repeat(step):
                i = next(k for k, s in enumerate(flow) if s["id"] == step["args"]["to"])
            elif step["op"] == "branch" and self.value(step["args"]["when"]) == step["args"]["equals"]:
                self.events.append({"step": step["id"], "branch": step["args"]["to"]})
                i = len(flow) if step["args"]["to"] == "end" else next(
                    k for k, s in enumerate(flow) if s["id"] == step["args"]["to"])
        return self.result()

    def result(self) -> dict:
        out = {"assignment": dict(self.assignment), "run": self.run, "payload": self.payload(),
               "calls": self.calls, "commands": self.commands, "events": self.events,
               "tool_results": self.tool_results}
        if self.single:
            a, o = self.outputs[-1]
            out["lifecycle"] = {"task": a.task_id, "status": o.status, "error": o.error_class,
                                "rounds": list(self.rounds)}
            human = self.sys.human
            out["human"] = list(getattr(human, "asked", []))
        return out

    def plan(self, ctx) -> dict:
        """The one agent's Act: the whole flow, in order. Prompt steps are its model calls; tool
        steps are its own calls through its interface; a branch skips ahead. On a revise round
        the Eval's failures are in run:feedback before the first step."""
        flow, i = self.doc["flow"], 0
        agent = self.entry(ctx.agent.id)
        if self.bound(agent)["name"] != ctx.record.model["name"]:
            raise ProjectError(f"{agent['id']}: the clients changed after Create (I-4)")
        self.run["feedback"] = [{"criterion": f["criterion"], "why": f["why"]} for f in ctx.feedback]
        self.run["attempt"] = ctx.attempt
        while i < len(flow):
            step = flow[i]
            i += 1
            if step["op"] == "assign_models":
                continue
            if step["optional"] and step["id"] not in self.enable:
                self.events.append({"step": step["id"], "skipped": "optional step not enabled"})
            elif step["op"] == "agent_step":
                asyncio.run(self.model_step(step, agent, agent["steps"][step["step"]], False, ctx))
            elif step["op"] == "tool":
                self.tool(step, self.tool_args.get(step["id"]), ctx)
            elif step["op"] == "branch" and self.value(step["args"]["when"]) == step["args"]["equals"]:
                self.events.append({"step": step["id"], "branch": step["args"]["to"]})
                i = len(flow) if step["args"]["to"] == "end" else next(
                    k for k, s in enumerate(flow) if s["id"] == step["args"]["to"])
        return {"step": "plan", "writes": None, "keyed": False, "value": dict(self.run)}

    # ------------------------------------------------------------------ agent steps (C)

    async def agent_step(self, step):
        keyed = len(step["agents"]) > 1
        agents = [self.agents[aid] for aid in step["agents"]]
        if step["mode"] == "parallel" and keyed and all(a["runtime"]["kind"] == "model_call" for a in agents):
            marks = len(self.calls), len(self.failures), len(self.events)
            await asyncio.gather(*(asyncio.to_thread(self.assign_step, step, a["id"], keyed) for a in agents))
            self._in_order(marks, step["agents"])
            return
        for a in agents:
            if a["runtime"]["kind"] not in ("model_call", "cli"):
                raise ProjectError(f"agent {a['id']} runs outside this file; it cannot be stepped from here")
            await asyncio.to_thread(self.assign_step, step, a["id"], keyed)

    def assign_step(self, step, aid, keyed):
        """One agent step is one assignment: admitted by the agent's interface, run through
        Create, Act ⇄ Eval, Output and Deliver, returned with its evidence stamped."""
        self.dispatch(aid, {"flow_step": step["id"], "step": step["step"], "keyed": keyed},
                      f"flow {step['id']}", f" (step {step['step']})")

    def dispatch(self, aid, payload, label, what=""):
        member = self.sys.contact.pick(aid)            # a pool's next member, or the agent
        agent = self.sys.agents[member]
        a = Assignment(self.sys.contact.new_task_id(), "runtime", member, ADMITS[agent.role.name],
                       self.sys.project.goal, [c["id"] for c in self.sys.project.criteria], payload)
        self.sys.emit(f"[R] {label}: {a.task_id} to {member}{what}")
        res = self.sys.dispatch(a, 0)
        with self.lock:
            self.outputs.append((a, res["output"]))
        err = self.raised.pop(a.task_id, None)
        if err is not None:
            raise err
        out = res["output"]
        if out is None:
            raise ProjectError(f"{member} did not admit {a.task_id}: {res['receipt'].note}")
        if out.status == "no_output":
            raise ProjectError(f"{member} returned no output for {a.task_id}: {out.error_class}")

    def _in_order(self, marks, order):
        """A fan-out's records in the order the file lists its agents, whichever ran first."""
        rank = {aid: i for i, aid in enumerate(order)}
        c, f, e = marks
        self.calls[c:] = sorted(self.calls[c:], key=lambda x: rank.get(x["agent"], len(rank)))
        pairs = sorted(zip(self.failed_by[f:], self.failures[f:]), key=lambda x: rank.get(x[0], len(rank)))
        self.failed_by[f:] = [x[0] for x in pairs]
        self.failures[f:] = [x[1] for x in pairs]
        self.events[e:] = sorted(self.events[e:], key=lambda x: rank.get(x.get("agent"), len(rank)))

    # ------------------------------------------------------------------ an agent's Act

    def entry(self, agent_id: str) -> dict:
        """The file's entry for an agent; a pool's members share their pool's entry."""
        return self.agents[agent_id if agent_id in self.agents else agent_id.rsplit(".", 1)[0]]

    def bound(self, agent: dict) -> dict:
        """What Create pins for an agent (I-4): the clients it will try, in order, or its
        command line."""
        kind = agent["runtime"]["kind"]
        if kind != "model_call":
            return {"name": kind, "version": " ".join(agent["runtime"]["argv"][:1]) or "-", "family": ""}
        chain = self.chain(agent)
        first = self.identity(chain[0])
        return {"name": ",".join(c.name for c in chain), "version": str(first["model"]),
                "family": first["provider"]}

    def act(self, ctx) -> dict:
        """The prompt step of the assignment, as the agent's Act. The flow stops on what the
        file says stops it; the agent's run still ends in an Output that records it."""
        p = ctx.assignment.payload
        agent = self.entry(ctx.agent.id)
        spec = agent["steps"][p["step"]]
        step = self.steps[p["flow_step"]]
        try:
            if agent["runtime"]["kind"] == "model_call":
                if self.bound(agent)["name"] != ctx.record.model["name"]:
                    raise ProjectError(f"{agent['id']}: the clients changed after Create (I-4)")
                value = asyncio.run(self.model_step(step, agent, spec, p["keyed"], ctx))
            else:
                value = self.cli_step(step, agent, spec)
        except Exception as e:  # noqa: BLE001 - handed to the flow, which stops on it
            self.raised[ctx.assignment.task_id] = e
            raise
        return {"step": p["step"], "writes": spec["writes"], "keyed": p["keyed"], "value": value}

    def plan_act(self, ctx) -> dict:
        try:
            return self.plan(ctx)
        except Exception as e:  # noqa: BLE001 - handed to the run, which stops on it
            self.raised[ctx.assignment.task_id] = e
            raise

    def stored(self, sid: str, agent_id: str, keyed: bool):
        held = self.run.get(sid[4:], {})
        return held.get(self.entry(agent_id)["id"]) if keyed else held

    def agent_tools(self, agent):
        """The tools an agent may call by its own choice, and how many calls one step may make."""
        n = next((ln["hard_cap"] for ln in self.doc["input"]["budget"]["lines"]
                  if ln["scope"] == TOOL_CALLS and ln["dimension"] == "attempts" and ln["hard_cap"] is not None), 0)
        tools = [t for t in agent["tools"] if (self.tools.get(t) or {}).get("mode") == "observe"]
        return (tools, int(n)) if tools and n else ([], 0)

    def agent_tool(self, ctx, agent, call, allowed):
        """One tool call the agent asked for, through its own interface. The result, or what went
        wrong, is what the agent reads next."""
        name = call["call"]
        if name not in allowed:                      # a tool's short name, as the prompt lists it
            name = next((t for t in allowed if t.rsplit(".", 1)[-1] == name), name)
        if name not in allowed:
            return {"error": f"{call['call']} is not a tool you may call; yours: "
                             + ", ".join(t.rsplit('.', 1)[-1] for t in allowed)}
        params = {p["name"] for p in self.tools[name]["parameters"]}
        fixed = {k: self.vars[k] for k in params if k in self.vars}
        given = call["args"]
        if set(given) & set(fixed):
            return {"error": "set by the run, not by you: " + ", ".join(sorted(set(given) & set(fixed)))}
        if set(given) - params:
            return {"error": "not parameters of " + call["call"] + ": " + ", ".join(sorted(set(given) - params))}
        if ctx is None:
            return {"error": "no interface to call through outside an assignment"}
        try:
            return ctx.iface.call(ctx.run_id, name, **given, **fixed)
        except Exception as exc:  # noqa: BLE001 - the agent reads what went wrong
            return {"error": f"{type(exc).__name__}: {str(exc)[:500]}"}

    @staticmethod
    def follow_up(prompt, made, left):
        """The step's prompt again, with the tool calls made so far and their results."""
        lines = [prompt, "", "Your tool calls in this step, with their results:"]
        for i, c in enumerate(made, 1):
            result = json.dumps(c["result"], ensure_ascii=False, default=str)
            lines += [f"{i}. {json.dumps({'call': c['call'], 'args': c['args']}, ensure_ascii=False)}",
                      "   result: " + (result if len(result) <= 20000 else result[:20000] + " ...")]
        lines += ["", f"You may make {left} more tool call(s) the same way, or reply with your final answer."
                  if left else "No tool calls are left in this step: reply with your final answer."]
        return "\n".join(lines)

    async def model_step(self, step, agent, spec, keyed, ctx=None):
        prompt = self.prompt(agent, spec)
        allowed, per_step = self.agent_tools(agent)
        system = self.texts[agent["system_prompt"]] if agent["system_prompt"] else None
        value, last = None, None
        limit = self.doc["hurm"]["runtime"]["limits"].get("model_calls_per_run")
        attempts = self.attempts.setdefault(agent["id"], [])
        self.answered[agent["id"]] = None
        for client in self.chain(agent):
            made, turn = [], prompt
            try:
                while True:                          # one model call a turn; a tool call adds a turn
                    with self.lock:
                        if limit is not None and len(self.calls) >= limit:
                            raise ProjectError(f"model call limit reached: {limit} calls in this run")
                        self.calls.append({"agent": agent["id"], "step": step["step"], "client": client.name,
                                           "system": system, "prompt": turn, "temperature": spec["temperature"]})
                        mine = self.calls[-1]
                    if isinstance(client, ReplayClient):
                        client.current = f"{agent['id']}.{step['step']}"
                    t0 = time.monotonic()
                    self.spent_before[id(client)] = getattr(client, "cost_usd", None)
                    raw = await self.ask(client, turn, system, spec["temperature"])
                    mine["reply"] = raw
                    call = _tool_call(raw) if allowed and len(made) < per_step else None
                    if call is None:
                        break
                    self._charge(ctx, client, step, "ok", t0)
                    result = await asyncio.to_thread(self.agent_tool, ctx, agent, call, allowed)
                    made.append({**call, "result": result})
                    mine["tool_call"] = made[-1]
                    turn = self.follow_up(prompt, made, per_step - len(made))
                value = _parse(raw, spec["response"])
                attempts.append({**self.identity(client), "outcome": "ok", "error_class": None})
                self.answered[agent["id"]] = self.identity(client)
                self._charge(ctx, client, step, "ok", t0)
                break
            except ProjectError:
                raise
            except Exception as exc:  # noqa: BLE001 - the file says what a failed call stores
                last = exc
                skipped = getattr(exc, "started", True) is False
                if skipped:
                    with self.lock:
                        self.calls.remove(mine)        # the call never began
                else:
                    self._charge(ctx, client, step, type(exc).__name__, t0)
                attempts.append({**self.identity(client), "outcome": "skipped" if skipped else "failed",
                                 "error_class": type(exc).__name__})
                if spec["on_error"]["record"] is not None:
                    with self.lock:
                        self.failed_by.append(agent["id"])
                        self.failures.append(_fill(spec["on_error"]["record"], client=client.name,
                                                   error_class=type(exc).__name__, error=str(exc)))
                self.events.append({"step": step["id"], "agent": agent["id"], "client": client.name,
                                    "error": type(exc).__name__, "message": str(exc)[:300]})
        if value is None:
            value = _fill(spec["on_error"]["store"], error=str(last))
        if spec["writes"] is not None:
            self.write(agent, spec["writes"], value, keyed)
        return value

    def _charge(self, ctx, client, step, outcome, t0):
        """Runtime keeps every model call against the run that made it."""
        if ctx is None:
            return
        who = self.identity(client)
        before, after = self.spent_before.get(id(client)), getattr(client, "cost_usd", None)
        cost = (after - before) if isinstance(before, (int, float)) and isinstance(after, (int, float)) else None
        resp = ModelResponse(content={}, tokens=0, model=client.name, version=str(who["model"]),
                             family=who["provider"], call={"served_model": who["model"], "outcome": outcome,
                                                           "cost_usd": round(cost, 6) if cost is not None else 0.0,
                                                           "cost_basis": "the client's own figure" if cost is not None
                                                           else "not reported"})
        self.sys.runtime.charge_model(ctx.run_id, resp, f"{ctx.agent.id}.{step['step']}",
                                      time.monotonic() - t0)

    # ------------------------------------------------------------------ Runtime's tool calls

    def tool(self, step, extra, ctx=None):
        """A tool step: Runtime's call through its interface, or, when one agent runs the whole
        flow (`ctx`), that agent's own call through its interface."""
        tool = self.tools[step["tool"]]
        ep = tool["entrypoint"]
        if ep["kind"] != "python" and not (ep["kind"] == "builtin" and (ep["ref"] or "").startswith("human:")):
            raise ProjectError(f"flow {step['id']}: only python tools and judgment points run inside a flow")
        names = {}                         # as_of and known_at, read once for the whole call

        def name(key):
            if key not in names:
                names[key] = self.variable("as_of") if key == "as_of" else self.clock().isoformat()
            return names[key]

        args = {}
        for key, ref in step["args"].items():
            if not isinstance(ref, str):
                args[key] = self.value(ref)
            elif ref in ("$as_of", "$known_at"):
                args[key] = name(ref[1:])
            elif ref.startswith("$"):
                args[key] = self.value(ref)
            else:
                args[key] = ref.format(**{n: name(n) for n in placeholders(ref, "python-format")})
        args.update(extra or {})
        unknown = set(args) - {p["name"] for p in tool["parameters"]}
        if unknown:
            raise ProjectError(f"tool {step['tool']}: unknown arguments {sorted(unknown)}")
        iface, run_id = (ctx.iface, ctx.run_id) if ctx is not None else (self.sys.runtime_iface, self.run_id)
        try:
            self.tool_results[step["id"]] = iface.call(run_id, step["tool"], **args)
        except Exception as exc:  # noqa: BLE001
            if step["on_error"] != "log_and_continue":
                raise
            self.events.append({"step": step["id"], "tool": step["tool"],
                                "error": type(exc).__name__, "message": str(exc)[:300]})
            return
        if step["store"] is not None:
            self.run[step["store"][4:]] = self.tool_results[step["id"]]


KEEP_DELIVERED = 30          # delivered runs kept for a later correction (STATE/evolution/runs/), unless
                             # the project file's Memory has the constant delivered-runs.keep


def keep_delivered(doc) -> int:
    """How many delivered runs the system keeps for a later correction: the project file's Memory
    constant delivered-runs.keep, else KEEP_DELIVERED."""
    for s in ((doc or {}).get("hurm") or {}).get("memory", {}).get("sources") or []:
        if s.get("id") == "delivered-runs.keep" and isinstance(s["locator"].get("default"), int):
            return s["locator"]["default"]
    return KEEP_DELIVERED


def _artifacts(doc, work) -> dict:
    """The files a run's workers wrote (the Memory sources artifact and artifact.*), as the run left them."""
    out = {}
    for s in ((doc or {}).get("hurm") or {}).get("memory", {}).get("sources") or []:
        ref = (s.get("locator") or {}).get("ref") or ""
        if ref.startswith("$workdir/") and (s["id"] == "artifact" or s["id"].startswith("artifact.")):
            path = Path(work) / ref[len("$workdir/"):]
            if path.is_file():
                out[ref[len("$workdir/"):]] = path.read_text(errors="replace")
    return out


def _record(out: dict, flow) -> dict:
    """What a live run leaves for Evolution: every model reply it got, the model each client ran on,
    the owner's answers at each judgment point in order, its variables, the files its restore
    recorded that are still as they were (the run's inputs and protected files), each state file as
    the run started it (the copy restore kept), and the files its workers wrote."""
    replay = {}
    for call in out["calls"]:
        if "reply" in call:
            replay.setdefault(call["client"], {}).setdefault(f"{call['agent']}.{call['step']}", []).append(call["reply"])
    files = {}
    work = flow.vars.get("workdir")
    log = Path(work) / "tool-log.jsonl" if work else None
    if log is not None and log.is_file():
        for line in log.read_text().splitlines():
            entry = json.loads(line)
            if entry["tool"] == "restore":
                from .build import RUN_START
                for name, sha in (entry["result"].get("files") or {}).items():
                    path = Path(work) / name
                    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
                        files[name] = path.read_text(errors="replace")
                # each state file as the run started it (restore kept a copy), not as the run left it
                for name, sha in (entry["result"].get("state") or {}).items():
                    path = Path(work) / RUN_START / name
                    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
                        files[name] = path.read_text(errors="replace")
                break
    answers = {}
    for h in out.get("human") or []:
        if h.get("answer") is not None:
            answers.setdefault(h["point"], []).append(h["answer"])
        elif h.get("on_timeout") == "apply_rule":           # the point's rule answered, as it would again
            rule = next((g.get("rule") for g in flow.doc["hurm"]["human"]["gates"] if g["id"] == h["point"]), None)
            answers.setdefault(h["point"], []).append({"choice": "rule", "rule": rule, "timed_out": True})
    if not out.get("human"):                    # a built system: each judgment point's answer is in its payload
        gates = {re.sub(r"[^A-Za-z0-9]+", "_", g["id"]).strip("_").lower(): g["id"]
                 for g in ((getattr(flow, "doc", None) or {}).get("hurm") or {}).get("human", {}).get("gates") or []}
        for key, answer in (out.get("payload") or {}).items():
            if key.startswith("point_") and isinstance(answer, dict) and answer:
                answers.setdefault(gates.get(key[len("point_"):], key[len("point_"):]), []).append(answer)
    rounds = (out.get("lifecycle") or {}).get("rounds") or []
    back = [r for r in rounds if r.get("route") == "revise"]
    return {"accepted": accepted_out(out), "rounds": len(rounds),
            "sent_back_by": sorted({"owner" if r.get("by_human") else "itself" for r in back}),
            "models": {n: getattr(c, "model", None) for n, c in flow.clients.items()},
            "answers": answers,
            "verdict": (out.get("payload") or {}).get("verdict"), "lifecycle": out.get("lifecycle"),
            "variables": {k: v for k, v in flow.vars.items() if k != "workdir"},
            "files": files, "outputs": _artifacts(getattr(flow, "doc", None), work) if work else {},
            "payload": {k: v for k, v in (out.get("payload") or {}).items() if k != "verdict"},
            "replay": replay}


def accepted_out(out):
    from .execjson import accepted
    return accepted(out)


def _write(folder: Path, record: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    numbers = [int(p.stem) for p in folder.glob("*.json") if p.stem.isdigit()]
    target = folder / f"{max(numbers, default=0) + 1:03d}.json"
    target.write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str) + "\n")
    return target


def candidate(out: dict, flow, state_dir: Path):
    """Evolution's input: a live run that was sent back is kept as a candidate replay case, in
    STATE/evolution/candidates/: one that was not accepted, or one accepted after a round was sent
    back (by the owner at a judgment point, or by the system's own checks: `sent_back_by`). It
    holds what `_record` keeps. Replayed, it reproduces the run offline; a change is adopted only
    if the replay set, with this case added, stays green and the owner approves.

    A live run accepted with no round sent back is delivered: its record is kept in
    STATE/evolution/runs/ (the last `keep_delivered(doc)` of them), so the owner can still correct it
    later (`python -m satec correct`); a corrected run becomes a candidate then. Replay runs keep
    nothing."""
    from .execjson import ReplayClient
    live = [c for c in flow.clients.values() if not isinstance(c, ReplayClient)]
    if not live or not out.get("calls"):
        return None
    rec = _record(out, flow)
    if rec["accepted"] and not rec["sent_back_by"]:
        folder = state_dir / "evolution" / "runs"
        target = _write(folder, {"why": "a delivered run", "corrected": None, **rec})
        kept = sorted((p for p in folder.glob("*.json") if p.stem.isdigit()), key=lambda p: int(p.stem))
        for old in kept[:-keep_delivered(getattr(flow, "doc", None))]:
            old.unlink()
        flow.sys.emit(f"[E] delivered: kept for a later correction, {target}")
        return None
    target = _write(state_dir / "evolution" / "candidates", {
        "why": "a live run that was not accepted" if not rec["accepted"] else
               f"a live run accepted after {sum(r.get('route') == 'revise' for r in (rec['lifecycle'] or {}).get('rounds') or [])} "
               f"of its {rec['rounds']} rounds were sent back", **rec})
    flow.sys.emit(f"[E] {'sent back' if rec['accepted'] else 'not accepted'}: kept as a candidate replay case, {target}")
    return target


def run(doc, *, clients=None, data=None, variables=None, repo=None, clock=None, enable=(),
        tool_args=None, execute=False, state_dir=None, emit=None, keep=None, answers=None, never_wait=False):
    """Run a JSON project file on the role engine. The result has the keys satec/execjson.py's
    `run` returns. `keep`, a dict, receives the system and the flow for inspection. `never_wait`:
    a judgment point with no answer in ANSWERS takes its on_timeout at once (a trial: nobody answers)."""
    from .project import from_template
    from .system import System
    project = from_template(doc, Path(repo or ".") / "project.json")
    scratch = None
    if state_dir is None:
        scratch = state_dir = tempfile.mkdtemp(prefix="satec-flow-")
    try:
        from .hurm.human import FileHuman
        emit = emit or (lambda line: None)
        human = FileHuman(doc["hurm"]["human"]["authorities"], Path(state_dir) / "human",
                          doc["hurm"]["human"]["gates"], answers, emit, never_wait=never_wait)
        system = System(project, state_dir, human=human, emit=emit)
        flow = Flow(system, clients, data, variables, repo, clock, execute)
        if keep is not None:
            keep.update(system=system, flow=flow)
        out = asyncio.run(flow.go(enable, tool_args))
        if scratch is None:
            candidate(out, flow, Path(state_dir))
        return out
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)
