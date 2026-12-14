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
| branch                       | a step of the plan: skip ahead when a stored value says so    |

What a value, a reference or a prompt input means is unchanged from satec/execjson.py, whose
`Run` this class extends: the file's own vocabulary is not written a second time.
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from .execjson import ProjectError, ReplayClient, Run, _fill, _parse, placeholders, resolve
from .hurm.tooluse import Tool
from .interface import ADMITS, ApplicationInterface
from .provider import ModelResponse
from .records import Assignment

RUNTIME = SimpleNamespace(name="runtime", act_tools=True)


def python_tool(entry: dict, repo) -> Tool:
    """A whitelisted Python tool of a JSON file, as the interface calls it: `fn(ctx, **args)`."""
    params = entry["parameters"]

    def fn(ctx, **args):
        target = resolve(entry["entrypoint"]["ref"], repo)
        positional = [args.pop(p["name"]) for p in params if not p["keyword_only"] and p["name"] in args]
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
        system.flow = self

    async def go(self, enable=(), tool_args=None):
        self.run_id = self.sys.runtime.new_run_id("runtime")
        return await super().go(enable, tool_args)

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
        member = self.sys.contact.pick(aid)            # a pool's next member, or the agent
        agent = self.sys.agents[member]
        a = Assignment(self.sys.contact.new_task_id(), "runtime", member, ADMITS[agent.role.name],
                       self.sys.project.goal, [c["id"] for c in self.sys.project.criteria],
                       {"flow_step": step["id"], "step": step["step"], "keyed": keyed})
        self.sys.emit(f"[R] flow {step['id']}: {a.task_id} to {member} (step {step['step']})")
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

    def stored(self, sid: str, agent_id: str, keyed: bool):
        held = self.run.get(sid[4:], {})
        return held.get(self.entry(agent_id)["id"]) if keyed else held

    async def model_step(self, step, agent, spec, keyed, ctx=None):
        prompt = self.prompt(agent, spec)
        system = self.texts[agent["system_prompt"]] if agent["system_prompt"] else None
        value, last = None, None
        limit = self.doc["hurm"]["runtime"]["limits"].get("model_calls_per_run")
        attempts = self.attempts.setdefault(agent["id"], [])
        self.answered[agent["id"]] = None
        for client in self.chain(agent):
            with self.lock:
                if limit is not None and len(self.calls) >= limit:
                    raise ProjectError(f"model call limit reached: {limit} calls in this run")
                self.calls.append({"agent": agent["id"], "step": step["step"], "client": client.name,
                                   "system": system, "prompt": prompt, "temperature": spec["temperature"]})
                mine = self.calls[-1]
            if isinstance(client, ReplayClient):
                client.current = f"{agent['id']}.{step['step']}"
            t0 = time.monotonic()
            try:
                value = _parse(await self.ask(client, prompt, system, spec["temperature"]), spec["response"])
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
        resp = ModelResponse(content={}, tokens=0, model=client.name, version=str(who["model"]),
                             family=who["provider"], call={"served_model": who["model"], "outcome": outcome,
                                                           "cost_usd": 0.0, "cost_basis": "not reported"})
        self.sys.runtime.charge_model(ctx.run_id, resp, f"{ctx.agent.id}.{step['step']}",
                                      time.monotonic() - t0)

    # ------------------------------------------------------------------ Runtime's tool calls

    def tool(self, step, extra):
        tool = self.tools[step["tool"]]
        if tool["entrypoint"]["kind"] != "python":
            raise ProjectError(f"flow {step['id']}: only python tools run inside a flow")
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
        try:
            self.tool_results[step["id"]] = self.sys.runtime_iface.call(self.run_id, step["tool"], **args)
        except Exception as exc:  # noqa: BLE001
            if step["on_error"] != "log_and_continue":
                raise
            self.events.append({"step": step["id"], "tool": step["tool"],
                                "error": type(exc).__name__, "message": str(exc)[:300]})
            return
        if step["store"] is not None:
            self.run[step["store"][4:]] = self.tool_results[step["id"]]


def run(doc, *, clients=None, data=None, variables=None, repo=None, clock=None, enable=(),
        tool_args=None, execute=False, state_dir=None, emit=None, keep=None):
    """Run a JSON project file on the role engine. The result has the keys satec/execjson.py's
    `run` returns. `keep`, a dict, receives the system and the flow for inspection."""
    from .project import from_template
    from .system import System
    project = from_template(doc, Path(repo or ".") / "project.json")
    scratch = None
    if state_dir is None:
        scratch = state_dir = tempfile.mkdtemp(prefix="satec-flow-")
    try:
        system = System(project, state_dir, emit=emit or (lambda line: None))
        flow = Flow(system, clients, data, variables, repo, clock, execute)
        if keep is not None:
            keep.update(system=system, flow=flow)
        return asyncio.run(flow.go(enable, tool_args))
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)
