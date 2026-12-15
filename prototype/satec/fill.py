"""Bind a project file to the engine and run it: the lifecycle runs the file, not its `flow`.

    fill.run(doc, repo=BUILT_DIR, variables={"workdir": WORKDIR}, clients=None, answers=None)

`fill` binds what a project file names and hands the engine a running system:
  - its tools: each whitelisted Python tool of the built directory, called through Runtime's
    interface (the tools whose callers the file lists as `runtime`);
  - its worker: Act is one agent run (the command the file gives it, in a copy of its files);
  - its evaluator: its review, one model call, read inside the worker's Eval;
  - its recorded runs: a replay table answers in place of the command or the model; a recorded
    agent run's files pass the write scope again, as a live run's do.

Create puts the working directory back at the restore point (the file's `restore` tool). Eval
runs the checks, the probe and the protected-file check, asks the evaluator, and takes the
verdict without a model (`mechanical_verdict`). A revise goes back to Act within the file's
revise budget. Output writes the run's record (`write_outcome`): what the checks, the probe, the
protected-file check and the verdict said, and how many rounds ran. The engine holds the rest:
the attempt and money lines, the Output and its evidence.

It binds what dupcharge needs and refuses anything else, naming it (`fits`): a judgment point, a
called system, a tool of the package's own, a second worker. Those arrive with the examples
that need them.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import tempfile
import time
from pathlib import Path

from .engine import agentrun, methods
from .engine.records import BindingError, Candidate, CheckResult, HardCapReached, Verdict
from .engine.system import System
from .engine.hurm.human import HumanFrozen
from .execjson import AccessDenied, NotRecorded, ProjectError, ReplayClient, command, expand_shell, in_copy
from .flow import _parse, python_tool, review, runtime_interface
from .project import from_template
from .provider import ModelResponse

KINDS = ("restore", "check_protected", "run_checks", "run_probe", "mechanical_verdict", "write_outcome")


def kind(tool: dict) -> str | None:
    """A built tool's kind: the name of the function its entrypoint names."""
    e = tool["entrypoint"]
    return e["ref"].rpartition(":")[2] if e["kind"] == "python" else None


def fits(doc: dict) -> list:
    """What in DOC this binding does not bind yet. Empty: it runs."""
    why = []
    tools = doc["hurm"]["tooluse"]["whitelist"]
    other = [t["tool"] for t in tools if kind(t) not in KINDS + ("apply_patch",)]
    if other:
        why.append("tools other than the builder's own: " + ", ".join(other))
    if doc["hurm"]["human"]["gates"]:
        why.append("judgment points")
    roles = [a["role"] for a in doc["agents"]]
    workers = [a for a in doc["agents"] if a["role"] == "worker"]
    if len(workers) != 1 or not in_copy(workers[0]):
        why.append("a worker that is one agent run, and only one")
    if roles.count("evaluator") > 1 or set(roles) - {"worker", "evaluator"}:
        why.append("agents other than one worker and at most one evaluator")
    if any(a["role"] == "evaluator" and a["runtime"]["kind"] != "model_call" for a in doc["agents"]):
        why.append("an evaluator that is not one model call")
    missing = {"restore", "mechanical_verdict", "write_outcome"} - {kind(t) for t in tools}
    if missing:
        why.append("the tools " + ", ".join(sorted(missing)))
    return why


class Filled(System):
    """The engine's System for a project file: the worker is the entry agent; its Act and Eval
    are the two methods below."""

    def __init__(self, doc, repo, state_dir, variables, clients, human=None, emit=print):
        project = from_template(doc, Path(repo) / "project.json")
        project.raw["interactions"].pop("assembly", None)   # one entry agent; nothing hands off
        self.worker = next(a for a in doc["agents"] if a["role"] == "worker")
        self.judge = next((a for a in doc["agents"] if a["role"] == "evaluator"), None)
        stages = project.bindings[self.worker["id"]]["stages"]
        stages["act"]["method"], stages["eval"]["method"] = "agent_run", "instruments"
        project.raw["prototype"]["entry"] = self.worker["id"]
        super().__init__(project, state_dir, human=human, emit=emit)
        for entry in doc["hurm"]["tooluse"]["whitelist"]:
            self.registry.register(python_tool(entry, project.root))
        self.runtime_iface = runtime_interface(self)
        self.doc, self.repo, self.vars, self.clients = doc, Path(repo), dict(variables), clients or {}
        self.workdir = Path(self.vars["workdir"])
        self.tool = {kind(t): t["tool"] for t in doc["hurm"]["tooluse"]["whitelist"]}
        self.texts = {k: t["text"] for k, t in doc["prompts"]["texts"].items()}
        self.sources = {s["id"]: s for s in doc["hurm"]["memory"]["sources"]}
        self.record = {"patch": {}, "protected": None, "checks": None, "probe": None,
                       "verdict": None, "rounds": 0}
        self.calls, self.spent_usd, self.run_id, self.model_calls = [], 0.0, None, 0
        self.stopped = self.raised = None
        self.last_cost = 0.0

    def bound_model(self, agent) -> dict:
        argv = self.worker["runtime"]["argv"]
        return {"name": self.worker["runtime"]["kind"], "version": " ".join(argv[:1]) or "-", "family": ""}

    def stop(self, exc):
        """A stop during the run (a cap, a judgment point frozen with no answer): the run ends with
        an Output that says why, as the flow's does (run.stopped). The engine stops on it."""
        self.stopped = self.stopped or f"{type(exc).__name__}: {str(exc)[:300]}"
        return HardCapReached(self.stopped)

    def capped(self):
        """Before each call: the run's model calls so far, each turn of an agent run counted as the
        flow counts it, stop the run at the file's cap."""
        limit = self.doc["hurm"]["runtime"]["limits"].get("model_calls_per_run")
        if limit is not None and self.model_calls >= limit:
            raise HardCapReached(f"model call limit reached: {limit} calls in this run")

    def call(self, kind_, **args):
        name = self.tool.get(kind_)
        if name is None:
            return None
        return self.runtime_iface.call(self.run_id, name, workdir=str(self.workdir), **args)

    # -- rendering a prompt: an input reads a memory source or the run's record so far
    def read(self, sid):
        src = self.sources[sid]["locator"]
        if src["kind"] == "constant":
            return src["default"]
        path = Path(expand_shell(src["ref"], self.vars))
        return path.read_text() if path.exists() else None

    def prompt(self, agent, step):
        spec, inputs = agent["steps"][step], {}
        for name, s in spec["inputs"].items():
            where, _, sid = s["from"].partition(":")
            if (sid if where == "memory" else f"run.{sid}") not in agent["memory"]["read"]:
                raise AccessDenied(f"{agent['id']} may not read {s['from']}")
            if where == "memory":
                value = self.read(sid)
            elif where == "run":
                value = self.record.get(sid)
                value = {} if value is None else value          # nothing yet: an empty record
                if s["select"] is not None:
                    value = value.get(s["select"], s["missing"]) if isinstance(value, dict) else s["missing"]
            else:
                raise ProjectError(f"{agent['id']}: input {name} reads {s['from']}, which fill does not bind")
            inputs[name] = (json.dumps(value, indent=s["indent"], ensure_ascii=False) if s["render"] == "json"
                            else str(value))
        text = self.texts[spec["prompt"]]
        return text.format(**inputs) if self.doc["prompts"]["syntax"] == "python-format" else expand_shell(text, inputs)

    def rel(self, sid):
        """A memory source's file, relative to the working directory."""
        return Path(expand_shell(self.sources[sid]["locator"]["ref"], self.vars)).relative_to(self.workdir).as_posix()

    def scope(self, agent):
        """AGENT's write scope: the files of the memory sources it may write."""
        return [self.rel(sid) for sid in agent["memory"]["write"] if not sid.startswith("run.")]

    def run_copy(self, agent, prompt):
        """The live agent run (satec/engine/agentrun.py): a copy of the files it reads and writes,
        and a `directory` source it reads; given what is left of the money line."""
        from .clients import subscription_env
        rel = self.rel
        kind_of = lambda sid: (self.sources.get(sid) or {}).get("locator", {}).get("kind")  # noqa: E731
        scope = self.scope(agent)
        folder = next((sid for sid in agent["memory"]["read"] if kind_of(sid) == "directory"), None)
        budget = self.runtime.budget
        left = max(budget.lines["money"].hard_cap - budget.spent["money"], 0.0)
        argv = command(agent, {**self.vars, "prompt": prompt, "spend_usd": f"{left:.4f}"})
        given = (folder, expand_shell(self.sources[folder]["locator"]["ref"], self.vars)) if folder else None
        return agentrun.run_copy(argv, self.workdir, scope,
                                 [rel(sid) for sid in agent["memory"]["read"] if kind_of(sid) == "file"], given,
                                 who=agent["id"], left=left, timeout_s=agent["runtime"]["timeout_s"],
                                 env=subscription_env())

    def answer(self, agent, step, prompt, system=None):
        """The recorded or scripted answer to AGENT's call, or None: the live command answers. A
        replay never goes live: a run any of whose clients is a recorded one answers a worker that
        has no recording from an empty table, which refuses."""
        client = self.clients.get(agent["id"]) or self.clients.get(f"model-{agent['id']}")
        if client is None and any(isinstance(c, ReplayClient) for c in self.clients.values()):
            client = ReplayClient(agent["id"], {})
        if client is None:
            return None
        client.current = f"{agent['id']}.{step}"
        before = getattr(client, "cost_usd", None)
        try:
            return asyncio.run(client.generate(prompt, system=system, temperature=None) if system is not None
                               else client.generate(prompt))
        finally:
            after = getattr(client, "cost_usd", None)
            self.last_cost = float(after - before) if isinstance(after, (int, float)) and \
                isinstance(before, (int, float)) else 0.0


def recorded(s, agent, got) -> dict:
    """A recorded agent run's files go through the write scope as a live run's do: a file outside
    it, or the removal of one in it, is refused and logged, never written."""
    scope, files, refused = s.scope(agent), {}, list(got.get("refused") or [])
    for rel, text in (got.get("files") or {}).items():
        if rel not in scope:
            refused.append(f"{rel}: outside {agent['id']}'s write scope")
        elif not isinstance(text, str):
            refused.append(f"{rel}: removed, but this system reads it")
        else:
            files[rel] = text
    return {**got, "files": files, "refused": refused}


def agent_run(ctx) -> Candidate:
    """Act: the worker's one agent run. What changed in its write scope comes back, written and
    read back here; everything else it changed is refused."""
    s, a = ctx.sys, ctx.sys.worker
    step, t0 = next(iter(a["steps"])), time.monotonic()
    s.run_id = ctx.run_id
    try:
        s.capped()
        prompt = s.prompt(a, step)
        reply = s.answer(a, step, prompt)
        got = s.run_copy(a, prompt) if reply is None else recorded(s, a, json.loads(reply))
    except (HumanFrozen, HardCapReached) as exc:
        raise s.stop(exc) from exc
    except ProjectError as exc:              # a replay not covering this path: the run stops, as the flow's
        s.raised = exc
        raise
    s.calls.append({"agent": a["id"], "step": step, "client": a["id"], "prompt": prompt,
                    "reply": json.dumps(got), "turns": got.get("turns", 1)})
    for rel, text in got["files"].items():
        path = s.workdir / rel
        if text is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        if (path.read_text() if path.exists() else None) != text:
            raise ProjectError(f"{rel}: the copy of {a['id']}'s work did not read back")
    entry = {"files": {rel: hashlib.sha256(t.encode()).hexdigest() if t is not None else None
                       for rel, t in got["files"].items()}}
    if got.get("error"):
        entry["failed"] = got["error"] + "; nothing taken back"
    if got.get("reported"):
        entry["reported"] = got["reported"]
    log = [{"tool": a["id"], "result": entry}]
    log += [{"tool": a["id"], "result": {"refused": f"{why}; not taken back"}} for why in got.get("refused", [])]
    log += [{"tool": f"{a['id']}/{d}", "result": {"refused": "blocked by its command line"}}
            for d in got.get("denied", [])]
    with open(s.workdir / "tool-log.jsonl", "a") as f:
        f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in log)
    s.model_calls += got.get("turns", 1)
    s.spent_usd += got.get("cost_usd", 0.0)
    resp = ModelResponse(content={}, tokens=0, model=a["id"], version="-", family="",
                         call={"served_model": ",".join(got.get("models", [])) or None,
                               "outcome": got.get("error") or got.get("reported") or "ok",
                               "cost_usd": got.get("cost_usd", 0.0), "cost_basis": got.get("basis")})
    try:
        s.runtime.charge_model(ctx.run_id, resp, f"{a['id']}.{step}", time.monotonic() - t0)
    except (HumanFrozen, HardCapReached) as exc:
        raise s.stop(exc) from exc
    s.record["rounds"] += 1
    return Candidate({"files": entry["files"]})


def instruments(ctx, cand: Candidate) -> Verdict:
    """Eval: the checks, the probe and the protected-file check; the evaluator's review; then the
    verdict without a model, which stands unless an instrument failed."""
    s, rec = ctx.sys, ctx.sys.record
    rec["checks"], rec["probe"] = s.call("run_checks"), s.call("run_probe")
    rec["protected"] = s.call("check_protected")
    reviewed = None
    if s.judge is not None:
        step = next(iter(s.judge["steps"]))
        spec = s.judge["steps"][step]
        prompt = s.prompt(s.judge, step)
        t0 = time.monotonic()
        try:
            s.capped()
            s.model_calls += 1
            raw = s.answer(s.judge, step, prompt, system=s.texts.get(s.judge["system_prompt"], ""))
            if raw is None:
                raise ProjectError(f"{s.judge['id']}: no client answers its review")
        except (HumanFrozen, HardCapReached) as exc:
            raise s.stop(exc) from exc
        except (ProjectError, NotRecorded) as exc:   # no recording, no client: the run stops, as the flow's
            s.raised = exc
            raise
        except Exception as exc:  # noqa: BLE001  the call failed: a failed review, as the file says
            raw, failed = None, exc
        try:
            if raw is None:
                raise failed
            reviewed = review(_parse(raw, spec["response"]))
        except Exception as exc:  # noqa: BLE001  a failed review is a revise, as the file says
            reviewed = json.loads(json.dumps(spec["on_error"]["store"]).replace("{error}", str(exc)[:300]))
        resp = ModelResponse(content={}, tokens=0, model=s.judge["id"], version="-", family="",
                             call={"served_model": None, "outcome": "ok", "cost_usd": s.last_cost,
                                   "cost_basis": "the client's own figure"})
        try:                                 # the review's cost, as its client reports it
            s.runtime.charge_model(ctx.run_id, resp, f"{s.judge['id']}.{step}", time.monotonic() - t0)
        except (HumanFrozen, HardCapReached) as exc:
            raise s.stop(exc) from exc
        s.calls.append({"agent": s.judge["id"], "step": step, "client": s.judge["id"], "prompt": prompt,
                        "reply": json.dumps(reviewed)})
    v = s.call("mechanical_verdict", protected=rec["protected"], checks=rec["checks"], probe=rec["probe"],
               review=reviewed)
    rec["verdict"] = v
    kinds = {c["id"]: c["check"] for c in s.doc["input"]["criteria"]}
    checks = [CheckResult(c, kinds.get(c, "outcome"), m == "pass", str(m))
              for c, m in (v.get("criteria") or {}).items()]
    feedback = [{"criterion": c.criterion, "why": v.get("notes") or ""} for c in checks if not c.passed]
    return Verdict(v["route"] if v["route"] in ("accept", "revise") else "stop", checks, feedback,
                   reason=v.get("notes") or "")


methods.ACT["agent_run"] = agent_run
methods.EVAL["instruments"] = instruments


def run(doc, *, repo, variables, clients=None, answers=None, state_dir=None, emit=None) -> dict:
    """Run DOC through the engine. The result has the keys the replay set reads: payload (the
    run's record, as write_outcome wrote it), calls and output."""
    why = fits(doc)
    if why:
        raise BindingError("fill does not bind this file yet: " + "; ".join(why))
    with tempfile.TemporaryDirectory(prefix="satec-fill-") as scratch:
        from .engine.hurm.human import FileHuman
        state = Path(state_dir or scratch)
        human = FileHuman(doc["hurm"]["human"]["authorities"], state / "human", [], answers,
                          emit or (lambda line: None), never_wait=True)
        system = Filled(doc, repo, state, variables, clients, human=human, emit=emit or (lambda line: None))
        system.run_id = system.runtime.new_run_id("runtime")
        system.call("restore")
        out = system.run()
        if system.raised is not None:        # a replay that does not cover this path, a missing client
            raise system.raised
        system.call("write_outcome", payload=system.record)
        reason = system.stopped or (out.verdict.reason if out.verdict else None)
        # a run stopped on its way (a cap, a judgment point frozen) ends as the flow's does: run.stopped
        error = "run.stopped" if system.stopped or out.status == "stopped" else out.error_class
        return {"payload": dict(system.record), "calls": system.calls, "cost_usd": round(system.spent_usd, 6),
                "output": {"status": out.status, "error_class": error, "reason": reason}}
