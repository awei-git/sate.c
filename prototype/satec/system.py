"""Assemble a system from one project file: HURM base + interfaces + agents + the C contact.

"Prepare the support once, implement the core once, and every new system after that is a
project file away." (P2 §The interface). Nothing in this file knows about any particular
project; swapping the project file swaps the system.
"""

from __future__ import annotations

import time
from pathlib import Path

from .adopt import AdoptGate
from .core import Agent
from .hurm.human import ScriptedHuman
from .hurm.memory import Memory
from .hurm.runtime import Runtime
from .hurm.tooluse import Tool, ToolContext, base_registry, load_corpus
from .interaction import Contact
from .interface import ADMITS, ApplicationInterface
from .methods import run_criteria
from .project import load_project
from .provider import ModelRequest, StubProvider
from .records import Assignment, BindingError, Output, SatecError
from .roles import ROLES


def provider_for(project):
    m = project.hurm["runtime"]["model"]
    if m.get("provider", "stub") == "stub":
        p = StubProvider(version=str(m["version"]))
        if m["name"] != p.name:
            raise BindingError(f"the stub provider is {p.name!r}; the project pins {m['name']!r}")
        return p
    raise BindingError(f"provider {m.get('provider')!r} is not wired in this prototype "
                       "(see satec/provider.py ExternalProvider)")


class System:
    def __init__(self, project_path, state_dir, human=None, provider=None, emit=print):
        self.project = load_project(project_path)
        self._out = emit
        self._depth = 0
        emit = self.emit
        p = self.project
        self.human = human or ScriptedHuman(p.hurm["human"]["authorities"])
        self.human.emit = emit
        self.memory = Memory(Path(state_dir), p.hurm["memory"]["sources"], p.root, p.protected)
        self.runtime = Runtime(Path(state_dir), p, self.human, emit)
        self.provider = provider or provider_for(p)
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
        for a in p.agents:                       # an agent is a scoped tool for other agents
            self.registry.register(Tool(f"agent.{a['id']}", "delegate", self._delegate_fn(a["id"]),
                                        doc=f"assign work to {a['id']} ({a['role']})"))
        self.agents = {}
        for a in p.agents:
            iface = ApplicationInterface(a["id"], ROLES[a["role"]], p, p.bindings[a["id"]],
                                         self.registry, self.runtime, self.memory, self.human,
                                         self, emit)
            self.agents[a["id"]] = Agent(a["id"], a["role"], p.bindings[a["id"]], self, iface)
        self.entry = proto.get("entry") or p.agents[0]["id"]

    def emit(self, msg: str):
        """Every support and agent prints through here, indented by delegation depth."""
        self._out("  " * self._depth + msg)

    # ------------------------------------------------------------------ running

    def run(self) -> Output:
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
            try:
                out = receiver.run(a, improve_n=1)
            except SatecError as e:
                out = receiver.iface.stamp_failure(a, e)
                self.emit(f"[O {receiver.id}] no output: {e.error_class}: {e}")
            self.contact.returned(a, receiver, out, time.monotonic() - t0)
            return {"receipt": receipt, "output": out}
        finally:
            self._depth = outer

    # ------------------------------------------------------------------ Runtime services

    def infer(self, ctx, request: ModelRequest):
        """Inference through Runtime: timeout, locked model, tokens and cost charged."""
        rec = ctx.record
        request.seed, request.temperature = rec.seed, rec.temperature
        resp = self.runtime.call(self.provider.complete, request, what=f"model:{request.task}")
        if (resp.model, resp.version) != (rec.model["name"], rec.model["version"]):
            raise BindingError("the provider answered with a model other than the one bound at "
                               "Create (I-4)")
        self.runtime.charge_model(rec.run_id, resp.tokens, f"{ctx.agent.id} {request.task}")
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
        resp = self.runtime.call(self.provider.complete, ModelRequest(
            task="summarize_with_citations", instructions=case["goal"],
            inputs={"goal": case["goal"], "documents": docs, "params": params, "feedback": []}),
            what="trial")
        self.runtime.charge_model("trials", resp.tokens, f"trial {case['id']}")
        work = self.memory.dir / "runtime" / "trials" / f"{case['id']}-{fingerprint(params)[7:15]}"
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
