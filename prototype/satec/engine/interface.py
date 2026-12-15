"""The application interface: how every HURM support reaches the core (P2 §The interface).

One interface per agent instance. Five jobs (framework/support.md §1):

1. standardize what crosses the boundary (tool aliases resolve to one name);
2. produce one binding with provenance (`bind()`, used by Create);
3. enforce the whitelist: unlisted tools are blocked, logged and held for the human (I-10);
4. route writes: governed memory is written only through Adopt change (I-1); a tool writes
   into the run's local task workspace, or acts on an outside system under its whitelisted
   contract; every act call is journalled before it is sent and read back after, and an
   outside effect that Create found already done is not sent again;
5. stamp the probe at delivery (I-5), including the `no_output` record.
"""

from __future__ import annotations

import contextvars
import functools
import threading

from .records import (Assignment, Output, Probe, ReadbackMismatch, Receipt, ToolBlocked,
                      ToolCall, fingerprint)
from .hurm.tooluse import ToolContext

ADMITS = {"worker": "task", "evaluator": "candidate", "evolver": "target", "orchestrator": "goal"}


# Set by Contact.assign_many in each lane: the sender's own wait, not this call's timeout,
# bounds a fan-out, so that a late run is cancelled and reported instead of abandoned.
GROUP_WAIT = contextvars.ContextVar("satec_group_wait", default=None)

class ApplicationInterface:
    def __init__(self, agent_id, role, project, binding, registry, runtime, memory, human, system,
                 emit):
        self.agent = agent_id
        self.role = role
        self.project = project
        self.binding = binding
        self.registry = registry
        self.runtime = runtime
        self.memory = memory
        self.human = human
        self.system = system
        self.emit = emit
        listed = {e["tool"]: e for e in project.hurm["tooluse"]["whitelist"]}
        tu = (binding.get("hurm") or {}).get("tooluse") or {}
        allow, deny = tu.get("allow") or [], set(tu.get("deny") or [])
        # The agent's whitelist is the project's whitelist narrowed by its binding.
        self.whitelist = {t: listed[t] for t in allow if t in listed and t not in deny}
        for pool, ids in getattr(system, "pools", {}).items():     # agent.writer covers its members
            if f"agent.{pool}" in self.whitelist:
                for i in ids:
                    self.whitelist[f"agent.{i}"] = self.whitelist[f"agent.{pool}"]
        self._lock = threading.Lock()
        self.log: list = []
        self._seq = 0
        self.recovered: list = []      # act calls Create found already done (set by Agent.create)

    # ------------------------------------------------------------------ binding (job 2)

    def bind(self) -> dict:
        """Resolve the HURM binding for this agent, keeping provenance visible."""
        mem = (self.binding.get("hurm") or {}).get("memory") or {}
        sources = self.memory.sources
        read = [s for s in mem.get("read") or [] if s in sources and sources[s].get("read")]
        write = [s for s in (mem.get("write") or {}).get("items") or []
                 if s in sources and sources[s].get("write") == "adopt_change"]
        act_tools = [t for t in self.whitelist if self._mode(t) == "act"]
        return {
            "whitelist": sorted(self.whitelist),
            "act_tools": act_tools,
            "memory_read": read,
            "memory_write": write,
            "authorities": sorted(self.human.authorities),
            "provenance": {"project": str(self.project.path.name),
                           "binding": next(a["binding"] for a in self.project.agents
                                           if a["id"] in (self.agent, self.agent.rsplit(".", 1)[0]))},
        }

    def _mode(self, name: str) -> str:
        entry = self.whitelist.get(name) or {}
        tool = self.registry.get(name)
        return entry.get("mode") or (tool.mode if tool else "observe")

    # ------------------------------------------------------------------ tools (jobs 1, 3, 4)

    def call(self, run_id: str, name: str, /, **args):
        std = self.registry.standard_name(name)
        with self._lock:
            self._seq += 1
        if std not in self.whitelist:
            return self._block(run_id, std, args, "not on this agent's whitelist")
        tool = self.registry.get(std)
        if tool is None:
            return self._block(run_id, std, args, "whitelisted but not in the HURM base")
        mode = self._mode(std)
        if mode == "act" and not self.role.act_tools:
            return self._block(run_id, std, args, f"a {self.role.name} has no act tool"
                               + (" (I-8)" if self.role.name == "evaluator" else ""))
        ctx = ToolContext(self.project.root, self.whitelist[std].get("config") or {},
                          self.memory.workspace(run_id), self.memory.dir, run_id,
                          self.agent, self.system)
        timeout = (self.whitelist[std].get("config") or {}).get("timeout_s")
        if mode == "delegate":          # waiting on another agent is bounded by wait_max_s
            timeout = float(self.project.interactions.get("wait_max_s", 3600))
            if GROUP_WAIT.get():        # a fan-out waits for the group and cancels the late
                timeout = None if GROUP_WAIT.get() is True else GROUP_WAIT.get()
        if mode == "act":
            done = next((i for i in self.recovered
                         if i["tool"] == std and i["args"] == args), None) if tool.outside else None
            if done is not None:
                # Recovery with verification (P1 §Survival): Create asked the world and this
                # call, with these arguments, already happened before the interruption. Only
                # for effects outside the task workspace: a new run has a new workspace, so a
                # write into the old one is not the write this run needs.
                self.recovered.remove(done)
                self._record(run_id, std, mode, args, "ok", done["world"],
                             note=f"not repeated: already happened in {done['run']}")
                self.emit(f"[U {self.agent}] {std} not repeated: the journal shows it was sent "
                          f"in {done['run']} and the read-back confirms it happened")
                return done["world"]
            self._journal(run_id, std, args, confirmed=False)
        try:
            # the tool's own arguments are bound first: a tool may have a parameter that
            # shares a name with Runtime.call's (timeout_s, what)
            result = self.runtime.call(functools.partial(tool.fn, **args), ctx, timeout_s=timeout,
                                       what=std, isolate=mode != "delegate")
        except Exception as e:
            self._record(run_id, std, mode, args, "timeout" if "Timeout" in type(e).__name__
                         else "error", note=f"{type(e).__name__}: {e}")
            raise
        readback = None
        if mode == "act":
            readback = tool.readback(ctx, args, result) if tool.readback else None
            if not readback or not readback.get("matches"):
                self._record(run_id, std, mode, args, "error", readback, note="read-back mismatch")
                raise ReadbackMismatch(f"{std}: transport said ok, read-back disagrees")
            self._journal(run_id, std, args, confirmed=True)
        self._record(run_id, std, mode, args, "ok", readback)
        return result

    def request_tool(self, run_id: str, name: str, args: dict, reason: str, required: bool):
        """Missing tool (P2 §The interface): Act has stopped and asks Runtime, through this
        interface, for a tool. Whitelisted: connect it. Unlisted: block, log, hold for H."""
        std = self.registry.standard_name(name)
        self.emit(f"[A {self.agent}] stops: requests tool {std} ({reason})")
        if std in self.whitelist:
            return self.call(run_id, std, **args)
        self._seq += 1
        self._record(run_id, std, self._mode(std), args, "blocked", held=True,
                     note=f"not on the whitelist; requested because: {reason}")
        self.emit(f"[U {self.agent}] {std} BLOCKED: not on the whitelist bound at Create; logged; "
                   "held for H")
        d = self.human.on_held_tool({"agent": self.agent, "run": run_id, "tool": std,
                                     "args": args, "reason": reason, "required": required})
        if required or d.choice == "stop":
            raise ToolBlocked(f"{std} is not whitelisted and "
                              + ("was required" if required else f"{d.authority} chose stop"))
        return None

    def _block(self, run_id, std, args, why):
        self._record(run_id, std, self._mode(std), args, "blocked", held=True, note=why)
        self.emit(f"[U {self.agent}] {std} BLOCKED: {why}; logged; held for H")
        self.human.held.append({"agent": self.agent, "tool": std, "why": why})
        raise ToolBlocked(f"{std}: {why}")

    def _record(self, run_id, tool, mode, args, status, readback=None, held=False, note=""):
        shown = {}
        for k, v in args.items():
            if hasattr(v, "task_id"):
                shown[k] = v.task_id
            elif isinstance(v, str) and len(v) > 80:
                shown[k] = f"<{len(v)} chars>"
            elif not isinstance(v, (dict, list)):
                shown[k] = v
        self.log.append(ToolCall(self._seq, run_id, self.agent, tool, mode, shown, status,
                                 readback, held, note))

    def _journal(self, run_id, tool, args, confirmed):
        """Intent before an act call, confirmation after read-back: the restore point Create
        uses to ask the world whether an interrupted action already happened."""
        j = self.memory.journal(self.agent) or {"run": run_id, "intents": []}
        if not confirmed:
            j["intents"].append({"tool": tool, "args": args, "confirmed": False})
        else:
            for i in j["intents"]:
                if i["tool"] == tool and i["args"] == args:
                    i["confirmed"] = True
        self.memory.write_journal(self.agent, j)

    def calls_for(self, run_id: str) -> list:
        return [c for c in self.log if c.run_id == run_id]

    # ------------------------------------------------------------------ assignments (C)

    def admit(self, a: Assignment) -> Receipt:
        """Dispatch admission: work is admitted only on its admission marker, here the
        assignment kind this role accepts; criteria must be ones the project file bound."""
        want = ADMITS[self.role.name]
        known = {c["id"] for c in self.project.criteria}
        peer = (a.kind == "review" and self.role.name == "worker"
                and self.project.interactions.get("assembly") == "peer-led")
        if a.kind != want and not peer:
            return Receipt(a.task_id, False, "refused", a.from_agent,
                           f"{self.role.name} admits {want!r}, got {a.kind!r}")
        if not set(a.criteria) <= known:
            return Receipt(a.task_id, False, "refused", a.from_agent,
                           f"unknown criteria {sorted(set(a.criteria) - known)}")
        return Receipt(a.task_id, True, "assigned", self.agent)

    # ------------------------------------------------------------------ the probe (job 5)

    def stamp(self, output: Output, record, verdict) -> Output:
        """Stamp the evidence half of Output. Whatever the agent put in its artifact about
        itself is ignored: every field below comes from Runtime, the tool log or Create."""
        run_id = record.run_id
        calls = tuple({"seq": c.seq, "tool": c.tool, "mode": c.mode, "status": c.status,
                       "readback": bool(c.readback), "held": c.held_for_human}
                      for c in self.calls_for(run_id))
        no_output = output.artifact is None or output.status in ("no_output",)
        probe = Probe(
            cost=round(self.runtime.run_cost.get(run_id, 0.0), 6),
            elapsed=round(self.runtime.elapsed(run_id), 4),
            tool_calls=calls,
            eval_result=verdict.summary() if verdict else None,
            bound_model=f"{record.model['name']}@{record.model['version']}",
            error_class=output.error_class,
            input_fingerprint=record.input_fingerprint,
            no_output=no_output,
            stamped_by="interface",
            run_id=run_id, agent=self.agent, role=self.role.name, status=output.status,
            model_calls=tuple(self.runtime.model_calls.get(run_id, ())),
        )
        output.evidence = probe
        self.runtime.persist_probe(probe)
        return output

    def stamp_failure(self, a: Assignment, error) -> Output:
        """Nothing was delivered (Create refused, a human stopped, ...): write the no_output
        record anyway. Absence is data."""
        model = self.project.hurm["runtime"]["model"]
        probe = Probe(cost=0.0, elapsed=0.0, tool_calls=(), eval_result=None,
                      bound_model=f"{model['name']}@{model['version']}",
                      error_class=getattr(error, "error_class", "error"),
                      input_fingerprint=fingerprint({"task": a.task_id, "goal": a.goal}),
                      no_output=True, stamped_by="interface", run_id="-", agent=self.agent,
                      role=self.role.name, status="no_output")
        self.runtime.persist_probe(probe)
        return Output(None, "no_output", None, probe.error_class, probe)
