"""The application interface: the one way HURM reaches an agent's lifecycle.

One interface per agent. Its jobs:

1. one binding with provenance: what this agent may read, write and call, and who decides;
2. the whitelist: a tool, a read or a write that is not listed is blocked, logged, and the
   request is held for a human;
3. the call itself: a timeout on every call, a read-back after every write;
4. admission: an assignment exists once its receipt does;
5. the probe: the evidence half of every Output is stamped here, never by the agent.

Governed writes do not pass through here at all. They enter through Adopt change
(sate/improve.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from os.path import realpath
from pathlib import Path
from unicodedata import normalize

from hurm.candidate import world_of, wrote
from hurm.budget import BUDGET_LOCK, FRAME
from hurm.tooluse import ToolContext, tampered
from records import (Assignment, BadCall, Blocked, HumanStop, Output, Probe, ReadbackMismatch, Receipt, Stop,
                     Timeout, ToolCall, fingerprint)


def protected(runtime, rel, *, world=None) -> bool:
    """Whether REL, a path from the top of the world, lies in a package of the tree: where the
    oracles and the criteria are. No tool writes there, whatever its paths say."""
    if not isinstance(rel, str) or runtime.world is None:
        return False
    root = world if world is not None else world_of(runtime.world)
    root = Path(realpath(root))
    path = root / rel
    paths = (path, Path(realpath(path)))
    packages = [root / place for place in runtime.package_places()]
    packages.extend(Path(realpath(place)) for place in runtime.package_dirs)
    return any(Path(normalize("NFC", str(path))).is_relative_to(Path(normalize("NFC", str(place))))
               for path in paths for place in packages)


@dataclass
class Hurm:
    """The four supports one system stands on."""
    human: object
    tooluse: object
    runtime: object
    memory: object
    world: Path                 # the environment the system's own tools act on


@dataclass
class Run:
    """One run of one agent, while it goes."""
    run_id: str
    assignment: Assignment
    started: float
    spent_before: dict          # what the piece of work it runs under had spent when it began
    frame: object = None        # that piece of work on this ledger: an assignment, or the task; none outside a task
    binding: object = None
    tool_calls: list = field(default_factory=list)
    stages: list = field(default_factory=list)
    failed: list = field(default_factory=list)      # the checks the last evaluation did not pass, with what each saw


def _around():
    """The pieces of work the current thread is spending for, innermost first."""
    frame = FRAME.get()
    while frame is not None:
        yield frame
        frame = frame.parent


class Interface:
    def __init__(self, agent: str, hurm: Hurm, reads: list, writes: list, tools: list, contact=None):
        self.agent, self.hurm, self.contact = agent, hurm, contact
        self.reads, self.writes, self.tools = list(reads), list(writes), list(tools)

    # -- 1. the binding

    def bound(self) -> dict:
        return {"reads": list(self.reads), "writes": list(self.writes), "tools": list(self.tools),
                "authorities": sorted(self.hurm.human.authorities),
                "budget": {d: dict(line) for d, line in self.hurm.runtime.budget.lines.items()}}

    def open(self, assignment: Assignment) -> Run:
        runtime = self.hurm.runtime
        with BUDGET_LOCK:
            frame = next((f for f in _around() if f.budget is runtime.budget), None)
            spent = dict(frame.spent if frame is not None else runtime.budget.spent)
        return Run(runtime.new_run_id(self.agent), assignment, runtime.clock(), spent, frame)

    # -- 2. reads inside the scope

    def read(self, source: str, name: str) -> str:
        if source not in self.reads:
            self.hurm.runtime.log("blocked", {"agent": self.agent, "read": f"{source}/{name}"})
            raise Blocked(f"{self.agent}: reading {source!r} is outside its scope")
        return self.hurm.memory.read(source, name)

    # -- 2 and 3. one tool call

    def call(self, run: Run, name: str, /, **args):
        hurm, tool = self.hurm, self.hurm.tooluse.get(name)
        if tool is None or name not in self.tools:
            self._log(run, ToolCall(name, tool.mode if tool else "unlisted", fingerprint(args), "blocked"))
            hurm.human.hold("unlisted_tool_request", {"agent": self.agent, "tool": name, "run": run.run_id})
            raise Blocked(f"{self.agent}: tool {name!r} is not on its whitelist; blocked, logged, held for a human")
        problem = hurm.tooluse.misfit(name, args)
        if tool.mode == "handoff":
            problem = self.contact.loop(run, tool)
        if problem:                                   # nothing ran; the caller is told and may call again
            self._log(run, ToolCall(name, tool.mode, fingerprint(args), "refused"))
            raise BadCall(f"{self.agent}: {problem}")
        hurm.human.check_stop(f"{self.agent}.{name}")
        if tool.kind == "write_file" and protected(hurm.runtime, args.get("path")):
            self._log(run, ToolCall(name, tool.mode, fingerprint(args), "refused"))
            hurm.runtime.log("blocked", {"agent": self.agent, "run": run.run_id, "outside_write_scope": [args["path"]],
                                         "protected": True})
            hurm.human.freeze({"agent": self.agent, "run": run.run_id, "tool": name, "path": args["path"],
                               "why": "a write into the package, which holds the oracles and the criteria"})
            raise HumanStop(f"{self.agent}: {args['path']} is in the package; no tool writes there")
        if tool.kind == "script" and hurm.tooluse.home is not None and (why := tampered(tool, hurm.tooluse.home)):
            self._log(run, ToolCall(name, tool.mode, fingerprint(args), "blocked"))
            hurm.runtime.log("blocked", {"agent": self.agent, "run": run.run_id, "tool": name, "protected": True,
                                         "script": tool.spec["script"], "problem": why})
            hurm.human.freeze({"agent": self.agent, "run": run.run_id, "tool": name, "why": why})
            raise HumanStop(f"{self.agent}: {name}: {why}; it is not run: frozen until a human answers")
        hurm.runtime.budget.charge({"delegate": "delegations", "handoff": "handoffs"}.get(tool.mode, "tool_calls"), 1,
                                   f"{self.agent}.{name}")
        started, call = hurm.runtime.clock(), ToolCall(name, tool.mode, fingerprint(args), "ok")
        try:
            if tool.mode == "delegate":
                return self.contact.assign(self, run, tool, args)
            if tool.mode == "handoff":
                return self.contact.hand_over(self, run, tool, args)
            ctx = ToolContext(self.agent, run.run_id, run.assignment.task_id, world_of(hurm.world),
                              hurm.memory.workspace(run.run_id), self.read)
            if tool.mode == "act":
                return self._act(run, tool, ctx, args, call)
            if tool.kind in ("run", "script"):        # a command: timed and killed where it runs, not a second time here
                result = tool.function(ctx, **args)
                call.exit = result.get("exit") if isinstance(result, dict) else None
                return result
            return hurm.runtime.call(tool.function, (ctx,), args, timeout_s=tool.timeout_s, what=name)
        except BadCall:                               # the tool found the arguments wrong; nothing changed
            call.outcome = "refused"
            raise
        except Timeout:                               # a write or a handover may still land: not known
            call.outcome = "unknown" if tool.mode in ("act", "delegate") else "timeout"
            raise
        except ReadbackMismatch:
            call.outcome = "readback_mismatch"
            raise
        except Stop:
            call.outcome = "stopped"
            raise
        except Exception as exc:
            call.outcome = "error"
            raise Stop(f"{self.agent}: tool {name} failed: {type(exc).__name__}: {exc}") from exc
        finally:
            call.elapsed_s = hurm.runtime.clock() - started
            self._log(run, call)

    def _act(self, run, tool, ctx, args, call):
        """A write: note it before it starts, make it, read the state back."""
        hurm, key = self.hurm, [tool.name, fingerprint(args)]
        owed = (run.binding.owed or {}).get("pending_act") if run.binding else None
        if owed == key and hurm.runtime.call(tool.readback, (ctx, args, None), timeout_s=tool.timeout_s,
                                             what=f"{tool.name} read-back"):
            call.outcome, call.readback = "already_done", True      # an interrupted run made it; not made twice
            self._restore(run, pending_act=None)
            if tool.kind == "write_file":
                wrote(hurm.world, args.get("path"))
            return {"already_done": True}
        self._restore(run, pending_act=key)
        result = hurm.runtime.call(tool.function, (ctx,), args, timeout_s=tool.timeout_s, what=tool.name)
        call.readback = bool(hurm.runtime.call(tool.readback, (ctx, args, result), timeout_s=tool.timeout_s,
                                               what=f"{tool.name} read-back"))
        if not call.readback:
            raise ReadbackMismatch(f"{self.agent}: {tool.name} returned, and the state read back does not show the change")
        self._restore(run, pending_act=None)
        if tool.kind == "write_file":
            wrote(hurm.world, args.get("path"))
        return result

    def _restore(self, run, **changes):
        memory, task = self.hurm.memory, run.assignment.task_id
        memory.set_restore_point(self.agent, task, {**(memory.restore_point(self.agent, task) or {}),
                                                    "run_id": run.run_id, **changes})

    def _log(self, run, call: ToolCall):
        run.tool_calls.append(call)
        self.hurm.runtime.log("tool-calls", {"agent": self.agent, "run": run.run_id, **call.__dict__})

    # -- 4. admission

    def admit(self, assignment: Assignment) -> Receipt:
        """The receipt: without it the work was never handed over."""
        if assignment.to != self.agent:
            raise Blocked(f"{self.agent}: an assignment addressed to {assignment.to!r} is not admitted")
        receipt = Receipt(assignment.task_id, self.agent, "admitted", self.hurm.runtime.clock())
        self.hurm.runtime.log("receipts", receipt.__dict__)
        return receipt

    # -- 5. the probe

    def stamp(self, run: Run, status: str, artifact, verdict, error: Stop | None, detail: str = "",
              handoff=None) -> Output:
        runtime, binding = self.hurm.runtime, run.binding
        with BUDGET_LOCK:                             # what was spent under its own piece of work since it began: not
            now = run.frame.spent if run.frame is not None else runtime.budget.spent     # what another spent meanwhile
            cost = {d: round(now.get(d, 0.0) - run.spent_before.get(d, 0.0), 6) for d in runtime.budget.spent}
        probe = Probe(
            cost=cost,
            elapsed=runtime.clock() - run.started,
            tool_calls=[c.__dict__ for c in run.tool_calls],
            eval_result=verdict.summary() if verdict else None,
            bound_model=dict(binding.model) if binding else None,
            error_class=error.error_class if error else None,
            input_fingerprint=binding.input_fingerprint if binding else None,
            no_output=artifact is None)
        output = Output(run.assignment.task_id, self.agent, run.run_id, status, artifact, probe,
                        list(run.stages), detail or (str(error) if error else ""),
                        [] if status == "accepted" else list(run.failed), handoff)
        runtime.persist(output)
        return output
