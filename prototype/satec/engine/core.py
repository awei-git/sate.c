"""The core: one lifecycle, run by every agent in every role (framework/core.md §2, I-6).

    Input ─► Create ─► Act ⇄ Eval ─► Output ─► Deliver
               ▲                        │ feedback (improve_n > 1)
               └── refresh ◄── Adopt ◄── Improve

`Agent` is the only agent class. Its role (satec/engine/roles.py) and its binding file decide what each
stage *means*, by naming the stage methods in satec/engine/methods.py; the control flow below, the stop
rules, budgets, the fence, Adopt change and the probe are the same for all four roles.
"""

from __future__ import annotations

from pathlib import Path

from dataclasses import asdict, dataclass, field

from . import methods
from ..project import ROLES as ROLE_NAMES
from .hurm.tooluse import sha as text_sha
from .records import (Assignment, AssignmentBudgetExceeded, BindingError, BindingRecord,
                      Cancelled, Candidate, HardCapReached, Hibernated, HumanStop, Output,
                      ReturnPartial, SatecError, UnhandledError, Verdict, fingerprint)
from .roles import ROLES

LOCKS = ("model_version", "config_version", "seed", "temperature")
# stops that end the task loop with the work as it stands (the candidate, if any, is kept)
STOPS = (HardCapReached, HumanStop, ReturnPartial, AssignmentBudgetExceeded, Cancelled, Hibernated)


@dataclass
class StageContext:
    agent: "Agent"
    record: BindingRecord
    assignment: Assignment
    attempt: int = 0
    feedback: list = field(default_factory=list)
    history: list = field(default_factory=list)       # [(Candidate, Verdict)]
    scratch: dict = field(default_factory=dict)       # per-run working notes (task workspace)

    @property
    def sys(self):
        return self.agent.sys

    @property
    def iface(self):
        return self.agent.iface

    @property
    def run_id(self):
        return self.record.run_id

    def emit(self, stage: str, msg: str):
        self.agent.emit(stage, msg)


class Agent:
    def __init__(self, agent_id: str, role: str, binding: dict, system, iface):
        if role not in ROLE_NAMES:
            raise BindingError(f"unknown role {role!r}")
        self.id = agent_id
        self.role = ROLES[role]
        self.binding = binding
        self.sys = system
        self.iface = iface
        self._check_binding()
        stages = binding.get("stages") or {}
        self.methods = {s: methods.lookup(s, (stages.get(s) or {}).get("method")
                                          or self.role.default_methods[s])
                        for s in ("act", "eval", "improve")}
        self.depth = 0

    def _check_binding(self):
        """Create refuses a binding that breaks the role's authority (framework/bindings.md §3)."""
        b, r = self.binding, self.role
        stages = set((b.get("stages") or {}).keys())
        want = {"create", "act", "eval", "improve", "adopt_change"}
        if stages != want:
            raise BindingError(f"{self.id}: stages must be exactly {sorted(want)} (I-6)")
        binds = set(((b.get("stages") or {}).get("create") or {}).get("binds") or [])
        if not set(LOCKS) <= binds:
            raise BindingError(f"{self.id}: create.binds lacks {sorted(set(LOCKS) - binds)} (I-4)")
        auth = b.get("authority") or {}
        if not r.writes_candidate and auth.get("writes_candidate"):
            raise BindingError(f"{self.id}: a {r.name} may not write the candidate (I-8)")
        if auth.get("changes_to_human", "none") not in ("none", r.changes_to_human):
            raise BindingError(f"{self.id}: only an Evolver may recommend changes to H (I-14)")
        if auth.get("writes_governed_memory_via") != "adopt_change":
            raise BindingError(f"{self.id}: governed writes must go through adopt_change (I-1)")
        if not r.act_tools and any(self.iface._mode(t) == "act" for t in self.iface.whitelist):
            raise BindingError(f"{self.id}: a {r.name} binding lists an act tool")

    def emit(self, stage: str, msg: str):
        self.sys.emit(f"[{stage} {self.id}] {msg}")

    # ================================================================== the lifecycle

    def run(self, assignment: Assignment, improve_n: int = 1) -> Output:
        steps_left = max(0, improve_n - 1)
        while True:
            record = self.create(assignment)                           # S
            ctx = StageContext(self, record, assignment)
            self.wake(ctx)                                             # a hibernated run resumes
            cand, verdict, error = self.task_loop(ctx)                 # A ⇄ T
            out = self.output(ctx, cand, verdict, error)               # Output (stamped)
            if out.status != "no_output":
                self.sys.gate.writeback(self, ctx, out)                # state + log, via Adopt
            if steps_left <= 0:
                return self.deliver(ctx, out)                          # finish
            if self.sys.runtime.budget.narrowed or isinstance(error, STOPS):
                self.emit("E", "no improvement step: the plan was narrowed or the run was stopped")
                return self.deliver(ctx, out)
            steps_left -= 1
            self.sys.memory.write_journal(self.id, None)               # the run reached Output
            self.emit("E", f"feedback from Output enters Improve ({steps_left + 1} improvement "
                           "step(s) configured)")
            try:
                proposal = self.guard("improve", lambda: self.methods["improve"](ctx, out), ctx)
            except STOPS as e:
                self.emit("E", f"stop: {e}")
                return self.deliver(ctx, out)
            if proposal is None:
                self.emit("E", "no gain / stop -> Deliver")
                return self.deliver(ctx, out)                          # no gain / stop
            try:
                adopted = self.sys.gate.adopt(proposal, ctx)           # Adopt change
            except SatecError as e:                                    # e.g. the fence (I-2)
                self.emit("E", f"Adopt change refused: {e}")
                return self.deliver(ctx, out)
            if not adopted:
                return self.deliver(ctx, out)
            self.emit("E", f"refresh input: next Create binds {proposal.key}@{adopted['version']}")
            # loop: refresh input -> Create, a new run with a new run id

    def guard(self, stage: str, fn, ctx=None):
        """Before every stage: a human pause / stop / hibernate, a cancellation from the
        sender, Runtime still running, and a heartbeat."""
        where = f"{self.id}:{stage}"
        signal = self.sys.human.control(where)
        sent = self.sys.runtime.operator_signal() if signal == "go" else None
        if sent:
            signal = sent["signal"]
            self.emit("H", f"signal from {sent.get('by', 'the operator')}: {signal} "
                           f"(read before {stage})")
        if signal == "stop":
            raise HumanStop(f"human stopped {self.id} before {stage}")
        if signal == "hibernate":
            raise Hibernated(f"human put {self.id} to sleep before {stage}")
        if ctx is not None:
            self.sys.runtime.check_cancelled(ctx.assignment.task_id, where)
            self.sys.runtime.beat(self.id, ctx.run_id, stage, ctx.assignment.task_id)
        self.sys.runtime.check_running(where)
        return fn()

    def method(self, stage: str, ctx):
        """The stage method for this assignment. A Worker asked to review a peer's artifact
        (peer-led assembly) inspects and judges; it does not produce."""
        if ctx.assignment.kind == "review":
            return {"act": methods.review_peer, "eval": methods.check_judgment}[stage]
        return self.methods[stage]

    def wake(self, ctx):
        """A run a human hibernated left a checkpoint in the restore point. The next Create for
        the same goal picks it up: the attempt count and the feedback carry over, so the work
        continues where it stopped; the binding is the new Create's."""
        h = (ctx.record.restored.get("state") or {}).get("hibernated")
        if not h or h.get("goal") != ctx.assignment.goal:
            return
        ctx.attempt = int(h["attempt"])
        ctx.feedback = list(h["feedback"])
        ctx.scratch.update(h.get("scratch") or {})
        self.emit("S", f"woke from hibernation: {h['run']} slept before {h['stage']} of attempt "
                       f"{h['attempt'] + 1}; {len(ctx.feedback)} feedback item(s) carried over")

    # ------------------------------------------------------------------ S · (re)Create

    def create(self, a: Assignment) -> BindingRecord:
        signal = self.sys.human.control(f"{self.id}:create")
        if signal != "go":
            raise HumanStop(f"human stopped {self.id} before create")
        self.sys.runtime.check_cancelled(a.task_id, f"{self.id}:create")
        p, rt = self.sys.project, self.sys.project.hurm["runtime"]
        if not a.criteria:
            raise BindingError(f"{self.id}: refused input without criteria")
        run_id = self.sys.runtime.new_run_id(self.id, a.reserved_run)
        a.reserved_run = None
        bound = self.iface.bind()
        restored = self.restore()
        self.iface.recovered = [dict(i, run=restored["interrupted"]["run"])
                                for i in (restored.get("interrupted") or {}).get("intents") or []
                                if i.get("already_happened")]
        defs = {}
        for name in ((self.binding.get("stages") or {}).get("act") or {}).get("definitions") or []:
            d = self.sys.memory.definition("definitions", name)
            if d is None:
                raise BindingError(f"{self.id}: definition {name!r} not in Memory")
            defs[name] = d
        model = self.sys.bound_model(self)
        criteria = [c for c in p.criteria if c["id"] in a.criteria]
        record = BindingRecord(
            run_id=run_id, agent=self.id, role=self.role.name, project=p.name,
            input_fingerprint=fingerprint({"project": p.fingerprint(), "task": a.task_id,
                                           "goal": a.goal, "criteria": a.criteria,
                                           "definitions": defs}),
            model=model, config_version=str(rt["config_version"]), seed=int(rt["seed"]),
            temperature=float(rt["temperature"]), definitions=defs,
            budget=[asdict(ln) for ln in p.budget_lines()],
            memory_read=bound["memory_read"], memory_write=bound["memory_write"],
            whitelist=bound["whitelist"], authorities=bound["authorities"], criteria=criteria,
            owed=restored.get("owed", []), restored=restored,
        )
        snap = ((self.binding.get("stages") or {}).get("create") or {}).get("snapshot") or []
        for tool in snap:                                  # what the world looked like before Act
            record.world_snapshot[tool] = self.iface.call(run_id, tool)
        veto = ((self.binding.get("authority") or {}).get("veto") or {})
        if veto.get("granted"):
            record.veto = self.sys.calibrate(self, record, veto)
        self.sys.memory.write_journal(self.id, {"run": run_id, "task": a.task_id, "intents": []})
        dv = ", ".join(f"{k}@{v['version']}" for k, v in defs.items()) or "none"
        self.emit("S", f"Create {run_id} ({self.role.name}) task {a.task_id}: model "
                       f"{model['name']}@{model['version']} cfg {record.config_version} seed "
                       f"{record.seed} temp {record.temperature:g}; definitions {dv}; "
                       f"tools {len(record.whitelist)}; input {record.input_fingerprint}")
        if restored.get("note"):
            self.emit("S", restored["note"])
        return record

    def restore(self) -> dict:
        """Restore point: last confirmed state from Memory, plus any run the journal shows was
        interrupted. For an interrupted act call, ask the world (read-back) whether it already
        happened before anything is redone (P1 §Survival)."""
        mem = self.sys.memory
        state = mem.read_state("restore-point", self.id, default=None)
        out = {"state": state,
               "owed": [o["task"] for o in (state or {}).get("owed") or []]}
        last = mem.provenance[-1] if mem.provenance else None
        if last and (last["source"], last["key"]) == ("restore-point", self.id):
            out["consensus"] = last
            self.emit("S", f"restore: the stores disagree about {self.id}'s state; bound the "
                           f"copy in {', '.join(last['chosen'])} ({last['rule']}); not bound: "
                           f"{', '.join(last['rejected'])}. Consensus is not proof")
        window = (mem.sources.get("restore-point") or {}).get("claims_expire_after_s")
        if state and window is not None and state.get("written_at") is not None:
            age = self.sys.runtime.clock() - state["written_at"]
            if age > float(window):
                # I-12: a status claim older than its window stands only if its evidence
                # still does. The artifact is looked at again; the stored word is not enough.
                art = state.get("artifact") or {}
                p = Path(art["path"]) if art.get("path") else None
                holds = bool(p and p.exists() and text_sha(p.read_text()) == art.get("sha"))
                out["claim"] = {"status": state.get("status"), "age_s": round(age, 3),
                                "window_s": float(window), "renewed": holds}
                if holds:
                    self.emit("S", f"restore: the claim '{state.get('status')}' is {age:.0f}s "
                                   f"old, past its {float(window):g}s window; the artifact was "
                                   "read again and still matches: claim renewed")
                else:
                    if state.get("task") and state["task"] not in out["owed"]:
                        out["owed"].append(state["task"])
                    self.emit("S", f"restore: the claim '{state.get('status')}' is {age:.0f}s "
                                   f"old, past its {float(window):g}s window, and its artifact "
                                   f"{'no longer matches' if p else 'was not recorded'}: claim "
                                   f"expired; {state.get('task')} counted as owed")
        if out["owed"]:
            out["note"] = "restore: still owed from the last confirmed state: " + ", ".join(
                f"{o['task']} ({o['status']})" for o in state["owed"])
        if (state or {}).get("instruction"):
            out["instruction"] = state["instruction"]
            self.emit("S", f"restore: instruction left at the last write-back: "
                           f"{state['instruction']}")
        j = self.sys.memory.journal(self.id)
        if not j:
            return out
        if j.get("task") not in out["owed"]:
            out["owed"].append(j.get("task"))
        notes = []
        for intent in j.get("intents") or []:
            if intent["confirmed"]:
                continue
            tool = self.sys.registry.get(intent["tool"])
            happened = None
            if tool and tool.readback:
                from .hurm.tooluse import ToolContext
                ctx = ToolContext(self.sys.project.root, {}, self.sys.memory.workspace(j["run"]),
                                  self.sys.memory.dir, j["run"], self.id, self.sys)
                intent["world"] = tool.readback(ctx, intent["args"], None)
                happened = bool(intent["world"].get("matches"))
            intent["asked_world"] = True
            intent["already_happened"] = happened
            notes.append(f"{intent['tool']} from {j['run']}: "
                         f"{'already happened' if happened else 'did not happen'}")
        out["interrupted"] = j
        out["note"] = (f"restore: run {j['run']} for task {j.get('task')} was interrupted; "
                       + ("; ".join(notes) if notes else "no unconfirmed act calls"))
        return out

    # ------------------------------------------------------------------ A · Act ⇄ T · Eval

    def task_loop(self, ctx: StageContext):
        p = self.sys.project
        limits = ((self.binding.get("hurm") or {}).get("runtime") or {}).get("limits") or {}
        revise_max = min(int(p.lifecycle.get("revise_max", 3)),
                         int(limits.get("revise_max", 10**6)))
        cand, verdict = None, None
        try:
            while True:
                ctx.attempt += 1
                self.sys.runtime.charge_attempt(f"{self.id} attempt {ctx.attempt}")
                ctx.scratch["stage"] = "act"
                cand = self.guard("act", lambda: self.method("act", ctx)(ctx), ctx)
                if cand.kind == "blocker":
                    verdict = Verdict("stop", [], reason="Act returned blockers: "
                                      + "; ".join(cand.blockers))
                    self.emit("T", verdict.reason)
                    break
                ctx.scratch["stage"] = "eval"
                verdict = self.guard("eval", lambda: self.method("eval", ctx)(ctx, cand), ctx)
                ctx.history.append((cand, verdict))
                if verdict.route == "revise":
                    # The agent's own failures spend revise_max. A round sent back only because a
                    # human refused at a judgment point does not: those are bounded by the gate's
                    # daily cap and the run's model-call cap.
                    own = sum(1 for _, v in ctx.history if v.route == "revise" and not v.by_human)
                    if not verdict.by_human and own >= revise_max:
                        verdict.route, verdict.reason = "stop", f"revise budget ({revise_max}) spent"
                        self.emit("T", f"stop: {verdict.reason}")
                        break
                    if self.sys.runtime.budget.narrowed:
                        verdict.route = "stop"
                        verdict.reason = ("plan narrowed at the "
                                          + ", ".join(sorted(self.sys.runtime.budget.narrowed))
                                          + " warning line: no further revision")
                        self.emit("T", f"stop: {verdict.reason}")
                        break
                    ctx.feedback = verdict.feedback
                    self.emit("T", f"revise -> Act (attempt {ctx.attempt + 1}): "
                                   + "; ".join(f["criterion"] + " " + f["why"] for f in verdict.feedback))
                    continue
                break
        except STOPS as e:
            self.emit("T", f"stop: {e}")
            if isinstance(e, Hibernated):                  # the checkpoint a later Create wakes
                keep = {k: v for k, v in ctx.scratch.items() if k in ("last_task",)}
                ctx.scratch["hibernate"] = {
                    "run": ctx.run_id, "task": ctx.assignment.task_id,
                    "goal": ctx.assignment.goal, "stage": ctx.scratch.get("stage", "act"),
                    "attempt": ctx.attempt - 1, "feedback": ctx.feedback, "scratch": keep}
            return cand, Verdict("stop", verdict.checks if verdict else [], reason=str(e)), e
        except SatecError as e:
            self.emit("T", f"stop: {type(e).__name__}: {e}")
            return (Candidate(None, "blocker", [str(e)]),
                    Verdict("stop", [], reason=str(e)), e)
        except Exception as e:      # not anticipated by any rule: the run still ends in an Output
            err = UnhandledError(f"{type(e).__name__}: {e}")
            self.emit("T", f"stop: unhandled {err}")
            return (Candidate(None, "blocker", [str(err)]),
                    Verdict("stop", [], reason=str(err)), err)
        return cand, verdict, None

    # ------------------------------------------------------------------ Output

    def output(self, ctx, cand: Candidate | None, verdict: Verdict | None, error) -> Output:
        if isinstance(error, Hibernated):
            status = "hibernated"                  # asleep with a checkpoint; not finished
        elif cand is not None and cand.kind == "blocker":
            status = "blocked"                     # a blocker is a valid output, never "complete"
        elif cand is None or cand.artifact is None:
            status = "no_output"
        elif verdict and verdict.route == "accept":
            status = "delivered"
        elif isinstance(error, (HardCapReached, HumanStop, AssignmentBudgetExceeded, Cancelled)):
            status = "stopped"
        else:
            status = "partial"
        err = getattr(error, "error_class", None) if error else None
        if status == "partial" and not err:
            err = "eval.not_accepted"
        if status == "blocked" and not err:
            err = "budget.hard_cap" if self.sys.runtime.budget.stopped else "act.blocked"
        artifact = cand.artifact if cand else None
        if status == "blocked":
            artifact = {"blockers": cand.blockers, "partial": cand.artifact}
        out = Output(artifact, status, verdict, err)
        out = self.iface.stamp(out, ctx.record, verdict)               # evidence half (I-5)
        pr = out.evidence
        self.emit("O", f"Output {status}; probe stamped by {pr.stamped_by}: cost ${pr.cost:.4f}, "
                       f"{len(pr.tool_calls)} tool calls, eval {self._eval_str(pr.eval_result)}, "
                       f"model {pr.bound_model}, error {pr.error_class or '-'}")
        return out

    @staticmethod
    def _eval_str(ev):
        if not ev:
            return "-"
        checks = " ".join(f"{k}:{v}" for k, v in ev["checks"].items())
        return f"{ev['route']} [{checks}]" if checks else ev["route"]

    # ------------------------------------------------------------------ Deliver

    def deliver(self, ctx, out: Output) -> Output:
        """The artifact and its evidence leave the lifecycle. Write-back (state + log) already
        went through Adopt change as kind run-writeback when Output formed (framework README,
        reconciliation 1)."""
        if out.status == "no_output":
            self.emit("D", "nothing delivered; the interface's no_output record stands")
        self.sys.memory.write_journal(self.id, None)
        self.sys.runtime.rest(self.id)
        self.emit("D", f"Deliver {out.status}")
        return out
