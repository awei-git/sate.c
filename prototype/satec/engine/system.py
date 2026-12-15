"""Assemble a system from one project file: HURM base + interfaces + agents + the C contact.

"Prepare the support once, implement the core once, and every new system after that is a
project file away." (P2 §The interface). Nothing in this file knows about any particular
project; swapping the project file swaps the system.
"""

from __future__ import annotations

import contextvars
import dataclasses
import os
import time
from pathlib import Path

from ..adopt import AdoptGate
from .core import Agent
from .hurm.human import ScriptedHuman
from .hurm.memory import Memory
from .hurm.runtime import Runtime
from .hurm.tooluse import Tool, ToolContext, base_registry, load_corpus
from . import methods
from .interaction import Contact
from .interface import ADMITS, ApplicationInterface
from .methods import run_criteria
from ..project import Project, load_project
from ..provider import ExternalProvider, ModelRequest, StubProvider, provider_from_env
from .records import Assignment, BindingError, Output, SatecError
from .roles import ROLES


def provider_for(project):
    m = project.hurm["runtime"]["model"]
    if m.get("provider", "stub") == "stub":
        p = StubProvider(version=str(m["version"]))
        if m["name"] != p.name:
            raise BindingError(f"the stub provider is {p.name!r}; the project pins {m['name']!r}")
        return p
    raise BindingError(f"provider {m.get('provider')!r} is not wired in this prototype; a real "
                       "model is chosen by the environment (SATEC_PROVIDER, satec/provider.py)")


def bind_external(project, provider: ExternalProvider, timeout_s: str | None) -> str:
    """Put the environment's model in the project's model line before anything binds it, so
    Create pins (and the probe stamps) the model that will answer. The stub's made-up price
    goes with it: a real model's cost comes from its own call record."""
    rt = project.hurm["runtime"]
    was = rt["model"]
    rt["model"] = {"name": provider.name, "version": provider.version,
                   "provider": provider.transport.name, "family": provider.family}
    if timeout_s:
        rt.setdefault("timeouts", {})["external_call_s"] = float(timeout_s)
    # the transport gives up when Runtime does, so an abandoned call does not run on unseen
    provider.transport.timeout_s = float((rt.get("timeouts") or {}).get("external_call_s", 60))
    return (f"[U] model from the environment: {provider.name}@{provider.version} (family "
            f"{provider.family}) in place of the project's {was['name']}@{was['version']}"
            + (f"; model calls time out at {float(timeout_s):g}s" if timeout_s else ""))


class System:
    def __init__(self, project_path, state_dir, human=None, provider=None, emit=print):
        self.project = project_path if isinstance(project_path, Project) else load_project(project_path)
        template = self.project.doc is not None   # a JSON project file: its clients answer
        if provider is None and not template:  # SATEC_PROVIDER picks a real model; unset = stub
            provider = provider_from_env()
            if provider is not None:
                emit(bind_external(self.project, provider, os.environ.get("SATEC_TIMEOUT_S")))
        self._out = emit
        self._depth_var = contextvars.ContextVar("satec_depth", default=0)
        self._buffer = contextvars.ContextVar("satec_emit_buffer", default=None)
        emit = self.emit
        p = self.project
        self.human = human or ScriptedHuman(p.hurm["human"]["authorities"])
        self.human.emit = emit
        self.human.consensus = p.hurm["human"].get("consensus", "precedence")
        self.memory = Memory(Path(state_dir), p.hurm["memory"]["sources"], p.root, p.protected)
        self.runtime = Runtime(Path(state_dir), p, self.human, emit)
        self.provider = None if template else (provider or provider_for(p))
        self.flow = None                      # a JSON file's flow, while it runs (satec/flow.py)
        self.registry = base_registry()
        self.contact = Contact(self)
        self.gate = AdoptGate(self)
        proto = p.proto
        self.seed_source = proto.get("regression_seed")
        self.caselaw_source = proto.get("case_law")
        seeded = self.memory.seed_definitions("definitions", proto.get("definitions") or {},
                                              f"seeded from {p.path.name}")
        if seeded:
            emit(f"[M] definitions seeded from the project file: {', '.join(seeded)} "
                 "(first Create on an empty store)")
        # "A role may be a pool" (P2 §A system of agents): `pool: n` on an agent entry makes n
        # instances of one binding, each with its own interface, journal and restore point.
        self.pools: dict = {}
        members = []
        for a in p.agents:
            n = int(a.get("pool", 1))
            ids = [a["id"]] if n <= 1 else [f"{a['id']}.{i}" for i in range(1, n + 1)]
            if n > 1:
                self.pools[a["id"]] = ids
            members += [(i, a) for i in ids]
        for aid, a in members:                   # an agent is a scoped tool for other agents
            self.registry.register(Tool(f"agent.{aid}", "delegate", self._delegate_fn(aid),
                                        doc=f"assign work to {aid} ({a['role']})"))
        self.agents = {}
        for aid, a in members:
            iface = ApplicationInterface(aid, ROLES[a["role"]], p, p.bindings[a["id"]],
                                         self.registry, self.runtime, self.memory, self.human,
                                         self, emit)
            self.agents[aid] = Agent(aid, a["role"], p.bindings[a["id"]], self, iface)
        self.entry = proto.get("entry") or p.agents[0]["id"]
        if template:                          # the file's Python tools, called through interfaces
            from ..flow import human_tool, python_tool, runtime_interface, system_tool
            for entry in p.doc["hurm"]["tooluse"]["whitelist"]:
                if entry["entrypoint"]["kind"] == "python":
                    self.registry.register(python_tool(entry, p.root))
                elif entry["entrypoint"]["kind"] == "builtin" and (entry["entrypoint"]["ref"] or "").startswith("human:"):
                    self.registry.register(human_tool(entry, self))
                elif entry["entrypoint"]["kind"] == "builtin" and (entry["entrypoint"]["ref"] or "").startswith("system:"):
                    self.registry.register(system_tool(entry, self))
            self.runtime_iface = runtime_interface(self)
        # Recursion follows from toolUse (P2 §Interface, recursion, and defence): a whitelist
        # entry `system.<name>` is another system, built from its own project file and called
        # as a scoped tool; `auditor.<name>` attaches an external auditor by the same route.
        self.children: dict = {}
        self.audits: list = []
        for entry in p.hurm["tooluse"]["whitelist"]:
            name, cfg = entry["tool"], entry.get("config") or {}
            if name.startswith("system."):
                self.registry.register(Tool(name, "delegate", self._system_fn(name, cfg),
                                            doc=f"call the system in {cfg.get('project')}"))
            elif name.startswith("auditor."):
                self.registry.register(Tool(name, "observe", self._audit_fn(name, cfg),
                                            doc="external audit with declared access"))

    def bound_model(self, agent) -> dict:
        """The model Create pins for an agent (I-4). A YAML project pins one model, and the
        provider that answers must be it. A JSON project file pins, per agent, the clients the
        flow gave it."""
        if self.project.doc is not None:
            if self.flow is None:
                raise BindingError("a JSON project file runs through its flow (satec/flow.py)")
            return self.flow.bound(self.flow.entry(agent.id))
        m = self.project.hurm["runtime"]["model"]
        model = {"name": m["name"], "version": str(m["version"]), "family": m.get("family", "")}
        prov = self.provider
        if (prov.name, prov.version) != (model["name"], model["version"]):
            raise BindingError(f"provider {prov.name}@{prov.version} does not match the pinned "
                               f"model {model['name']}@{model['version']} (I-4)")
        return model

    def _system_fn(self, name: str, cfg: dict):
        def fn(ctx):
            """The called system exposes an interface (this tool), an input contract (its own
            project file: goal, criteria, scope), a budget (its own lines, capped by what the
            caller grants) and returned evidence (its stamped probe)."""
            path = self.project.resolve(cfg["project"])
            n = len(self.children.setdefault(name, [])) + 1
            child = System(path, self.memory.dir / "children" / name.split(".", 1)[1],
                           human=self.human.scoped(load_project(path).hurm["human"]["authorities"]),
                           provider=self.provider if cfg.get("share_provider") else None,
                           emit=lambda m: self.emit("  | " + m))
            granted = {k: float(v) for k, v in (cfg.get("budget") or {}).items()}
            for dim, cap in granted.items():
                line = child.runtime.budget.lines.get(dim)
                if line is not None:
                    hard = min(float(line.hard_cap), cap)
                    child.runtime.budget.lines[dim] = dataclasses.replace(
                        line, hard_cap=hard, warning=min(float(line.warning), hard))
            self.emit(f"[U] {name}: calling the system '{child.project.name}' "
                      f"({len(child.agents)} agents) from {cfg['project']}"
                      + (", granted " + ", ".join(f"{k}<={v:g}" for k, v in sorted(granted.items()))
                         if granted else ""))
            out = child.run()
            spent = child.runtime.budget.snapshot()
            for dim in ("tokens", "money", "attempts"):          # the caller pays for the call
                if spent.get(dim):
                    self.runtime.budget.charge(dim, spent[dim], name)
            self.children[name].append(child)
            self.emit(f"[U] {name}: returned {out.status}; evidence stamped by its own "
                      f"interface; spent {spent}")
            return {"system": child.project.name, "call": n, "status": out.status,
                    "artifact": out.artifact, "evidence": out.evidence.as_dict(),
                    "spent": spent, "project_fingerprint": child.project.fingerprint()}
        return fn

    def _audit_fn(self, name: str, cfg: dict):
        def fn(ctx):
            from ..audit import audit
            report = audit(self.memory.dir, cfg.get("access") or [], auditor=name)
            self.audits.append(report)
            self.emit(f"[U] {name}: access {', '.join(report['access']) or 'none'}; "
                      + "; ".join(f"{c['id']} {c['result']}" for c in report["checks"]))
            return report
        return fn

    def audit(self, name: str) -> dict:
        """A human asks the attached auditor for its report."""
        std = name if name.startswith("auditor.") else f"auditor.{name}"
        tool = self.registry.get(std)
        if tool is None:
            raise KeyError(f"no auditor {std!r} is declared in the project file's whitelist")
        return tool.fn(None)

    @property
    def _depth(self) -> int:
        return self._depth_var.get()

    @_depth.setter
    def _depth(self, value: int):
        self._depth_var.set(value)

    def emit(self, msg: str):
        """Every support and agent prints through here, indented by delegation depth. A run
        dispatched in parallel writes to its own buffer, flushed in assignment order."""
        line = "  " * self._depth + msg
        buf = self._buffer.get()
        if buf is not None:
            buf.append(line)
        else:
            self._out(line)

    # ------------------------------------------------------------------ running

    def run(self) -> Output:
        for d in self.memory.decay():
            self.emit(f"[M] {d['source']} keeps the last {d['kept_runs']} runs: "
                      f"{d['action']} {len(d['items'])} older item(s)")
        if self.project.interactions.get("assembly", "manager-led") in ("handoff", "peer-led"):
            return self.run_chain()
        p, entry = self.project, self.agents[self.entry]
        owner = self.human.holder("direction")
        a = Assignment(self.contact.new_task_id(), owner, entry.id, ADMITS[entry.role.name],
                       p.goal, [c["id"] for c in p.criteria])
        self.emit(f"[H {owner}] project file {p.path.name}: goal + {len(p.criteria)} criteria + "
                  f"scope + budget, HURM binding via the interface")
        r = self.contact.admit(a, entry)
        if not r.admission_confirmed:
            raise BindingError(r.note)
        t0 = time.monotonic()
        try:
            out = entry.run(a, improve_n=int(p.lifecycle.get("improve_n", 1)))
        except SatecError as e:                    # nothing delivered: absence is data (I-5)
            out = entry.iface.stamp_failure(a, e)
            self.emit(f"[O {entry.id}] no output: {e.error_class}: {e}")
            if isinstance(e, BindingError):        # the caller still hears that Create refused
                raise
        self.contact.returned(a, entry, out, time.monotonic() - t0)
        return out

    def run_chain(self) -> Output:
        """Handoff and peer-led assemblies: no manager (P2: "handoffs and peer-led
        arrangements can use the same lifecycle").

        handoff: the producer delivers and passes the work on to the next agent in
        `interactions.chain`, an Evaluator; ownership moves with it. peer-led: two Workers;
        one produces, the other reviews, and a peer's verdict is advice, never a veto. In both,
        every transfer goes out through the sender's own interface (the receiving agent must be
        on its whitelist), carries a receipt, and is recorded as a handoff. The loop itself is
        Runtime scheduling: there is no agent above the two."""
        p, ia = self.project, self.project.interactions
        peer = ia["assembly"] == "peer-led"
        chain = list(ia.get("chain") or [])
        if len(chain) != 2:
            raise BindingError("interactions.chain must name two agents (producer, reviewer)")
        owner = self.human.holder("direction")
        crit = [c["id"] for c in p.criteria]
        rounds = int(p.lifecycle.get("revise_max", 3))
        self.emit(f"[H {owner}] project file {p.path.name}: goal + {len(p.criteria)} criteria + "
                  f"scope + budget, HURM binding via the interface; assembly {ia['assembly']}: "
                  f"{chain[0]} -> {chain[1]}")
        feedback, prev, out, verdict = [], None, None, None
        for n in range(1, rounds + 1):
            producer = self.agents[self.contact.pick(chain[0])]
            a = Assignment(self.contact.new_task_id(), owner if prev is None else verdict_from,
                           producer.id, "task", p.goal, crit, {"feedback": feedback}, prev,
                           dict(self.contact.assignment_budget))
            res = self.dispatch(a, 0)
            out, prev = res["output"], a.task_id
            if out is None or out.artifact is None or out.status in ("blocked", "no_output"):
                break
            reviewer_id = self.contact.pick(chain[1], avoid=(producer.id,))
            if f"agent.{reviewer_id}" not in producer.iface.whitelist:
                raise BindingError(f"{producer.id} may not hand work to {reviewer_id}: "
                                   f"agent.{reviewer_id} is not on its whitelist")
            before = self.registry.get("corpus.fingerprint").fn(
                self._tool_ctx(self.tool_config("corpus.read").get("root"), self.memory.dir))["files"]
            b = Assignment(self.contact.new_task_id(), producer.id, reviewer_id,
                           "review" if peer else "candidate", p.goal, crit,
                           methods.candidate_payload(self, res["receipt"], out, before), None,
                           dict(self.contact.assignment_budget))
            row = {"task": a.task_id, "from": producer.id, "to": reviewer_id, "as": b.task_id,
                   "reason": "review by a peer" if peer else "work delivered; ownership passes on",
                   "refresh": []}
            self.contact.handoffs.append(row)
            if not peer:
                self.contact.owners[a.task_id] = f"handed off to {reviewer_id} as {b.task_id}"
            self.emit(f"[C] handoff: {a.task_id} from {producer.id} to {reviewer_id} as "
                      f"{b.task_id} ({row['reason']})")
            got = producer.iface.call(out.evidence.run_id, f"agent.{reviewer_id}", assignment=b,
                                      depth=0)
            judged = got["output"]
            verdict = (judged.artifact or {}).get("verdict") if judged else None
            verdict_from = reviewer_id
            if verdict is None:
                out.status = "partial"
                break
            if verdict == "abstain":
                d = self.human.adjudicate({"criterion": "verdict", "verdict": "abstain"})
                out.artifact = dict(out.artifact, verdict=verdict, reviewed_by=reviewer_id,
                                    assembly=ia["assembly"], rounds=n)
                out.status = "partial"
                self.emit(f"[C] {reviewer_id} abstained on {a.task_id}: not accepted, not "
                          f"rejected; held for {d.authority}")
                break
            fam = p.hurm["runtime"]["model"].get("family", "")
            cmp = self.contact.compare(a.task_id, [
                {"agent": producer.id, "family": fam, "checks": out.evidence.eval_result["checks"]},
                {"agent": reviewer_id, "family": fam, "checks": judged.artifact["checks"]}])
            same = [x["criterion"] for x in cmp["agreements"] if x["evidence"] == "correlated"]
            if same:
                self.emit(f"[C] agreement on {', '.join(same)} between {producer.id} and "
                          f"{reviewer_id}: same model family ({fam}) -> recorded as correlated "
                          "evidence (I-16)")
            out.artifact = dict(out.artifact, verdict=verdict, reviewed_by=reviewer_id,
                                assembly=ia["assembly"], rounds=n,
                                review_evidence="correlated" if same and peer else "separate judge")
            if verdict == "pass":
                break
            feedback = judged.artifact["failures"]
            out.status = "partial"                      # delivered by its producer, not accepted
            self.emit(f"[C] {reviewer_id} returned {verdict.upper()} on {a.task_id}: "
                      + ("advice to a peer; " if peer else "")
                      + (f"back to {chain[0]} with {len(feedback)} finding(s)" if n < rounds
                         else f"revise budget ({rounds}) spent"))
        return out

    def _delegate_fn(self, agent_id):
        def fn(ctx, assignment, depth=1):
            return self.dispatch(assignment, depth)
        return fn

    def dispatch(self, a: Assignment, depth: int) -> dict:
        receiver = self.agents[a.to_agent]
        outer, self._depth = self._depth, depth
        receiver.depth = depth
        try:
            receipt = self.contact.admit(a, receiver)
            if not receipt.admission_confirmed:
                return {"receipt": receipt, "output": None}
            t0 = time.monotonic()
            share = self.runtime.budget.open_share(a.task_id, a.budget)   # this task's share
            try:
                # a role's own improvement loop: `stages.improve.steps` in its binding
                steps = int((receiver.binding["stages"].get("improve") or {}).get("steps", 1))
                out = receiver.run(a, improve_n=steps)
            except SatecError as e:
                out = receiver.iface.stamp_failure(a, e)
                self.emit(f"[O {receiver.id}] no output: {e.error_class}: {e}")
            finally:
                self.runtime.budget.close_share(share)
            self.contact.returned(a, receiver, out, time.monotonic() - t0, share["spent"])
            return {"receipt": receipt, "output": out}
        finally:
            self._depth = outer

    # ------------------------------------------------------------------ Runtime services

    def infer(self, ctx, request: ModelRequest):
        """Inference through Runtime: timeout, locked model, tokens and cost charged."""
        rec = ctx.record
        request.seed, request.temperature = rec.seed, rec.temperature
        t0 = time.monotonic()
        resp = self.runtime.call(self.provider.complete, request, what=f"model:{request.task}")
        self.runtime.charge_model(rec.run_id, resp, f"{ctx.agent.id} {request.task}",
                                  time.monotonic() - t0)
        if (resp.model, resp.version) != (rec.model["name"], rec.model["version"]):
            raise BindingError(f"the provider answered with {resp.model}@{resp.version}, not the "
                               f"model bound at Create (I-4)")
        return resp

    def tool_config(self, name: str) -> dict:
        for e in self.project.hurm["tooluse"]["whitelist"]:
            if e["tool"] == name:
                return e.get("config") or {}
        return {}

    def _tool_ctx(self, root: str, work: Path) -> ToolContext:
        return ToolContext(self.project.root, {"root": root}, work, self.memory.dir, "trial",
                           "runtime", self)

    def _outcome_checks(self, criteria_ids, brief: Path, root: str):
        crit = [c for c in self.project.criteria
                if c["id"] in criteria_ids and c["check"] == "outcome"]
        ctx = self._tool_ctx(root, brief.parent)

        def call(tool, **kw):
            return self.registry.get(tool).fn(ctx, **kw)
        return run_criteria(None, crit, {"candidate": str(brief)}, call=call)

    def trial(self, case: dict, params: dict) -> dict:
        """Runtime's isolated trial: one first attempt of the bound act task on a fixed case,
        judged by the outcome instruments. No tools, no write-back, its own workspace."""
        from .records import fingerprint
        docs = load_corpus(self.project.resolve(case["corpus"]))
        t0 = time.monotonic()
        resp = self.runtime.call(self.provider.complete, ModelRequest(
            task="summarize_with_citations", instructions=case["goal"],
            inputs={"goal": case["goal"], "documents": docs, "params": params, "feedback": []}),
            what="trial")
        self.runtime.charge_model("trials", resp, f"trial {case['id']}", time.monotonic() - t0)
        work = self.memory.dir / "runtime" / "trials" / f"{case['id']}-{fingerprint(params)[7:15]}"
        with self.runtime.lock:                    # two runs may try the same case at once
            work.mkdir(parents=True, exist_ok=True)
            brief = work / "brief.md"
            brief.write_text("\n".join(resp.content["bullets"]) + "\n")
            results = self._outcome_checks(case["criteria"], brief, case["corpus"])
        return {"case": case["id"], "passed": all(r.passed for r in results),
                "checks": {r.criterion: r.passed for r in results}, "tokens": resp.tokens}

    def calibrate(self, agent, record, veto: dict) -> dict:
        """Before a judge may veto, score it against cases a human already judged (I-9).
        Runtime runs the judge's outcome instruments on each reference brief in isolation."""
        cal = veto["calibration"]
        ref = self.memory.read_reference(cal["ref"])
        agree, rows = 0, []
        for case in ref["cases"]:
            work = self.memory.dir / "runtime" / "calibration" / case["id"]
            work.mkdir(parents=True, exist_ok=True)
            brief = work / "brief.md"
            brief.write_text(case["brief"])
            results = self._outcome_checks([c["id"] for c in record.criteria], brief, case["corpus"])
            got = "pass" if all(r.passed for r in results) else "fail"
            agree += got == case["human_label"]
            rows.append({"case": case["id"], "human": case["human_label"], "judge": got})
        n = len(ref["cases"])
        need = float(cal.get("min_agreement", 1.0))
        granted = n > 0 and agree / n >= need
        agent.emit("S", f"calibration against {cal['ref']}: {agree}/{n} agree with the human "
                        f"labels (need {need:.0%}) -> veto {'granted' if granted else 'NOT granted'}")
        return {"granted": granted, "agreement": f"{agree}/{n}", "rows": rows}
