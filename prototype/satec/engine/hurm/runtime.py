"""R · Runtime: inference and execution, scheduling and budgets, recovery and controls.

What this prototype's Runtime does:

* allocates run ids and keeps the clock each run is measured against;
* keeps the budget ledger: warning line and hard cap per dimension, the human decides whether to
  widen (P2 budget table; I-3);
* puts a timeout on every external call (I-15);
* selects and runs the regression set; the tested agent never picks the cases (I-7);
* performs the final check before Adopt change and writes the report the human reads (P2 §Step 4);
* persists the interface-stamped probe records; the fleet view queries them (P2 §The probe).
"""

from __future__ import annotations

import contextvars
import json
import multiprocessing
import os
import pickle
import time
import threading
from pathlib import Path

from ..records import (AssignmentBudgetExceeded, Cancelled, HardCapReached, HumanStop,
                       ReturnPartial, ToolTimeout)


class Budget:
    def __init__(self, lines, human, widen_authority: str, emit):
        self.lines = {ln.dimension: ln for ln in lines}
        self.spent = {d: 0.0 for d in self.lines}
        self.warned = set()
        self.human = human
        self.widen_authority = widen_authority
        self.emit = emit
        self.events = []
        self.stopped: str | None = None
        self.narrowed: set = set()             # dimensions whose warning narrowed the plan
        self.return_partial: str | None = None
        self.lock = threading.RLock()
        # the assignment shares open in this context; a call thread inherits its caller's
        self._open = contextvars.ContextVar("satec_shares", default=())

    # -- an assignment's share of the budget (P2: "Assignments carry ... budgets") ----------

    def open_share(self, task_id: str, limits: dict) -> dict:
        share = {"task": task_id, "limits": {k: float(v) for k, v in (limits or {}).items()},
                 "spent": {}}
        share["token"] = self._open.set(self._open.get() + (share,))
        return share

    def close_share(self, share: dict):
        self._open.reset(share.pop("token"))

    def charge(self, dimension: str, amount: float, where: str):
        if dimension not in self.lines:
            return
        with self.lock:
            self.spent[dimension] += amount
            self.check(dimension, where)
        for share in self._open.get():
            share["spent"][dimension] = share["spent"].get(dimension, 0.0) + amount
            limit = share["limits"].get(dimension)
            if limit is not None and share["spent"][dimension] > limit:
                self.events.append({"line": dimension, "event": "assignment_share",
                                    "task": share["task"], "spent": share["spent"][dimension],
                                    "at": where})
                self.emit(f"[R] {share['task']} spent its {dimension} share "
                          f"({share['spent'][dimension]:g} > {limit:g}) at {where}: this run "
                          "stops; the system's budget is untouched")
                raise AssignmentBudgetExceeded(f"{share['task']}: {dimension} share {limit:g} spent")

    def set(self, dimension: str, value: float, where: str):
        if dimension in self.lines:
            self.spent[dimension] = value
            self.check(dimension, where)

    def check(self, dimension: str, where: str):
        ln, spent = self.lines[dimension], self.spent[dimension]
        # the warning comes first even when one charge jumps past both lines: the human may
        # widen the cap there, and only a human widens (P2 budget table)
        if spent > ln.warning and dimension not in self.warned:
            self.warned.add(dimension)
            self.events.append({"line": dimension, "event": "warning", "spent": spent, "at": where})
            self.emit(f"[R] {dimension} warning line crossed ({spent:g} > {ln.warning:g}) at {where}")
            d = self.human.on_budget_warning(dimension, spent, ln.hard_cap)
            if d.choice == "stop":
                self.stopped = f"{d.authority} stopped at the {dimension} warning line"
                raise HumanStop(self.stopped)
            if d.choice == "narrow":
                self.narrowed.add(dimension)
                self.events.append({"line": dimension, "event": "narrowed", "by": d.authority})
                self.emit(f"[R] plan narrowed at the {dimension} warning line: no further "
                          "revision, no optional tool request, no improvement step")
            if d.choice == "partial":
                self.return_partial = f"partial work returned at the {dimension} warning line"
                self.events.append({"line": dimension, "event": "return_partial",
                                    "by": d.authority})
            new_cap = (d.modified or {}).get("hard_cap")
            if d.choice == "widen" and new_cap and new_cap > ln.hard_cap:
                self.events.append({"line": dimension, "event": "widened", "to": new_cap,
                                    "by": d.authority})
                ln.hard_cap = new_cap
        if spent > ln.hard_cap:
            self.events.append({"line": dimension, "event": "hard_cap", "spent": spent, "at": where})
            self.emit(f"[R] {dimension} hard cap crossed ({spent:g} > {ln.hard_cap:g}) at {where}: "
                      f"Runtime stops; widening is {self.widen_authority}'s decision")
            self.stopped = f"{dimension} hard cap {ln.hard_cap:g} crossed at {where}"
            raise HardCapReached(self.stopped)

    def snapshot(self) -> dict:
        return {d: round(v, 6) for d, v in self.spent.items()}


class Runtime:
    def __init__(self, state_dir: Path, project, human, emit):
        self.dir = Path(state_dir) / "runtime"
        self.dir.mkdir(parents=True, exist_ok=True)
        rt = project.hurm["runtime"]
        self.model = dict(rt["model"])
        self.timeout_s = float((rt.get("timeouts") or {}).get("external_call_s", 60))
        self.emit = emit
        self.budget = Budget(project.budget_lines(), human,
                             project.raw["input"]["budget"]["widen_authority"], emit)
        self._t0 = time.monotonic()
        self.run_started: dict = {}
        self.run_cost: dict = {}
        self.run_tokens: dict = {}
        self.model_calls: dict = {}                          # run id -> the provider's call records
        self.model_log: list = []                            # the same records, in call order
        self.isolation = rt.get("isolation", "thread")       # thread | process
        self.killed: list = []                               # pids of calls killed at timeout
        self.cancelled: set = set()                          # task ids a sender cancelled
        self.clock = time.time                               # wall clock; tests replace it
        self.lock = threading.RLock()

    # ------------------------------------------------------------------ runs and clock

    def reserve_run(self) -> int:
        """Take the next run number. A sender that dispatches in parallel reserves the numbers
        in assignment order, so run ids do not depend on which thread starts first."""
        with self.lock:
            p = self.dir / "counter.json"
            n = json.loads(p.read_text())["n"] + 1 if p.exists() else 1
            p.write_text(json.dumps({"n": n}))
        return n

    def new_run_id(self, agent: str, reserved: int | None = None) -> str:
        n = reserved or self.reserve_run()
        rid = f"r{n:03d}-{agent}"
        self.run_started[rid] = time.monotonic()
        self.run_cost[rid] = 0.0
        self.run_tokens[rid] = 0
        return rid

    def elapsed(self, run_id: str) -> float:
        return time.monotonic() - self.run_started.get(run_id, self._t0)

    def tick(self, where: str):
        """Charge wall time against the time line."""
        self.budget.set("time", time.monotonic() - self._t0, where)

    # ------------------------------------------------------------------ calls

    def call(self, fn, *args, timeout_s: float | None = None, what: str = "call",
             isolate: bool = False, **kw):
        """Run an external call under a timeout (I-15).

        A call that outlives its timeout is a recovery case: the caller gets ToolTimeout and the
        lifecycle records it. With `hurm.runtime.isolation: process`, a call the interface marks
        `isolate` runs in its own process, which is killed at the timeout. Otherwise it runs in
        a thread, and Python cannot kill a thread: the stuck call is abandoned, not stopped.
        """
        limit = float(timeout_s or self.timeout_s)
        if isolate and self.isolation == "process" and hasattr(os, "fork"):
            return self._call_in_process(fn, args, kw, limit, what)
        box: dict = {}
        context = contextvars.copy_context()    # budget shares and the emit buffer travel along

        def target():
            try:
                box["value"] = context.run(fn, *args, **kw)
            except BaseException as e:          # re-raised in the caller's thread
                box["error"] = e

        t = threading.Thread(target=target, name=f"satec:{what}", daemon=True)
        t.start()
        t.join(limit)
        if t.is_alive():
            raise ToolTimeout(f"{what} exceeded {limit:g}s")
        if "error" in box:
            raise box["error"]
        return box["value"]

    def _call_in_process(self, fn, args, kw, limit: float, what: str):
        """One call, one process. The child gets a copy of this process's memory and cannot
        change it; only its return value (or its exception) comes back. At the timeout the
        process is terminated. This isolates memory and bounds time. It does not confine the
        file system or the network: that needs a container behind the same call."""
        ctx = multiprocessing.get_context("fork")
        recv, send = ctx.Pipe(duplex=False)

        def child():
            try:
                out = ("ok", fn(*args, **kw))
            except BaseException as e:
                try:
                    pickle.dumps(e)
                    out = ("error", e)
                except Exception:
                    out = ("error", RuntimeError(f"{type(e).__name__}: {e}"))
            try:
                send.send(out)
            finally:
                os._exit(0)

        proc = ctx.Process(target=child, name=f"satec:{what}", daemon=True)
        proc.start()
        send.close()
        if not recv.poll(limit):
            proc.terminate()
            proc.join(2)
            if proc.is_alive():
                proc.kill()
                proc.join(2)
            self.killed.append(proc.pid)
            raise ToolTimeout(f"{what} exceeded {limit:g}s; its process was killed")
        tag, value = recv.recv()
        proc.join(2)
        if tag == "error":
            raise value
        return value

    # ------------------------------------------------------------------ liveness and cancellation

    def beat(self, agent: str, run_id: str, stage: str, task: str):
        """A heartbeat at every stage boundary: who is alive, in which run, since when."""
        with self.lock:
            p = self.dir / "heartbeat.json"
            beats = json.loads(p.read_text()) if p.exists() else {}
            beats[agent] = {"run": run_id, "stage": stage, "task": task, "at": self.clock()}
            p.write_text(json.dumps(beats, indent=2))

    def rest(self, agent: str):
        """The run ended in an Output: the agent is idle, and says so."""
        with self.lock:
            p = self.dir / "heartbeat.json"
            beats = json.loads(p.read_text()) if p.exists() else {}
            if agent in beats:
                beats[agent] = dict(beats[agent], stage="idle", at=self.clock())
                p.write_text(json.dumps(beats, indent=2))

    def cancel(self, task_id: str):
        self.cancelled.add(task_id)

    def operator_signal(self) -> dict | None:
        """A human outside the process leaves a signal for a running system:
        `python -m satec signal --state DIR stop|hibernate`. Read before every stage."""
        p = self.dir / "control.json"
        try:
            return json.loads(p.read_text()) if p.exists() else None
        except ValueError:
            return None

    def check_cancelled(self, task_id: str, where: str):
        if task_id in self.cancelled:
            raise Cancelled(f"{task_id} was cancelled by its sender; stopped before {where}")

    def charge_model(self, run_id: str, resp, where: str, duration_s: float):
        """Charge one model call and keep its record. The cost is the provider's own when it
        reports one (a real model); otherwise the tokens are priced at `price_per_1k_tokens`."""
        tokens, call = resp.tokens, dict(resp.call)
        cost = call.get("cost_usd")
        if cost is None:
            price = float(self.model.get("price_per_1k_tokens", 0))
            cost = tokens / 1000 * price
            call["cost_basis"] = f"tokens x price_per_1k_tokens {price:g}"
        call.update(run=run_id, where=where, tokens=tokens, cost_usd=round(cost, 6),
                    duration_s=round(duration_s, 3), bound=f"{resp.model}@{resp.version}")
        with self.lock:
            self.model_calls.setdefault(run_id, []).append(call)
            self.model_log.append(call)
            with (self.dir / "model-calls.jsonl").open("a") as f:
                f.write(json.dumps(call, default=str) + "\n")
        self.run_cost[run_id] = self.run_cost.get(run_id, 0.0) + cost
        self.run_tokens[run_id] = self.run_tokens.get(run_id, 0) + tokens
        self.budget.charge("tokens", tokens, where)
        self.budget.charge("money", cost, where)
        self.tick(where)

    def check_running(self, where: str):
        """After a hard cap, Runtime has stopped: no further stage starts until a human widens."""
        if self.budget.stopped:
            raise HardCapReached(f"Runtime stopped ({self.budget.stopped}); refused {where}")
        if self.budget.return_partial:
            raise ReturnPartial(f"{self.budget.return_partial}; refused {where}")


    def charge_attempt(self, where: str):
        self.budget.charge("attempts", 1, where)
        self.tick(where)

    # ------------------------------------------------------------------ regression and final check

    def select_cases(self, memory, seed_source: str, caselaw_source: str) -> list:
        """The fixed set: the human-seeded cases plus adopted case law. Chosen here, never by
        the agent under test (I-7)."""
        seed = memory.read_reference(seed_source) if seed_source else {"cases": []}
        law = memory.read_state(caselaw_source, "cases", default={"cases": []}) if caselaw_source else {"cases": []}
        return list(seed.get("cases") or []) + list(law.get("cases") or [])

    def run_cases(self, cases: list, params: dict, trial) -> list:
        """`trial(case, params)` runs one isolated first attempt and returns {case, passed, checks,
        tokens}. Eval judges inside the trial; Runtime only selects and runs."""
        return [trial(case, params) for case in cases]

    def final_check(self, proposal, memory, seed_source, caselaw_source, trial) -> dict:
        """Before Adopt change: run the fixed set on the pinned baseline and on the candidate,
        plus the cases the proposal would add, and report (P2 §Step 4, step 2)."""
        fixed = self.select_cases(memory, seed_source, caselaw_source)
        added = list(proposal.additions)
        base = proposal.baseline["params"]
        cand = proposal.candidate["params"]
        rows = []
        for label, cases in (("fixed", fixed), ("proposed", added)):
            for case in cases:
                b, c = trial(case, base), trial(case, cand)
                rows.append({"set": label, "case": case["id"], "baseline": b["passed"],
                             "candidate": c["passed"], "baseline_tokens": b["tokens"],
                             "candidate_tokens": c["tokens"]})
        regressions = [r["case"] for r in rows if r["baseline"] and not r["candidate"]]
        gains = [r["case"] for r in rows if r["candidate"] and not r["baseline"]]
        report = {
            "proposal": proposal.proposal_id,
            "baseline": proposal.baseline["version"],
            "rows": rows,
            "fixed_cases": len(fixed),
            "regressions": regressions,
            "gains": gains,
            "token_delta": sum(r["candidate_tokens"] - r["baseline_tokens"] for r in rows),
            "recommend": "adopt" if gains and not regressions else "reject",
        }
        (self.dir / f"final-check-{proposal.proposal_id}.json").write_text(json.dumps(report, indent=2))
        return report

    # ------------------------------------------------------------------ probe persistence

    def persist_probe(self, probe):
        with self.lock, (self.dir / "probes.jsonl").open("a") as f:
            f.write(json.dumps(probe.as_dict(), default=str) + "\n")


def liveness(state_dir, now: float | None = None, stale_after_s: float = 300.0) -> list:
    """Who is alive. An agent in the middle of a run whose last heartbeat is older than the
    window is counted as absent, not idle (I-12, I-15): silence is not a status."""
    p = Path(state_dir) / "runtime" / "heartbeat.json"
    now = time.time() if now is None else now
    rows = []
    for agent, b in sorted((json.loads(p.read_text()) if p.exists() else {}).items()):
        age = now - b["at"]
        state = "idle" if b["stage"] == "idle" else "alive" if age <= stale_after_s else "absent"
        rows.append({"agent": agent, "run": b["run"], "task": b.get("task"), "stage": b["stage"],
                     "age_s": round(age, 3), "state": state})
    return rows


def fleet_view(state_dir) -> list:
    """The fleet view is an aggregate query over stamped outputs; no Observer agent (P2)."""
    p = Path(state_dir) / "runtime" / "probes.jsonl"
    if not p.exists():
        return []
    rows: dict = {}
    for line in p.read_text().splitlines():
        pr = json.loads(line)
        r = rows.setdefault(pr["agent"], {"agent": pr["agent"], "role": pr["role"], "runs": 0,
                                          "delivered": 0, "no_output": 0, "cost": 0.0,
                                          "tool_calls": 0, "errors": {}})
        r["runs"] += 1
        r["delivered"] += pr["status"] == "delivered"
        r["no_output"] += bool(pr["no_output"])
        r["cost"] += pr["cost"]
        r["tool_calls"] += len(pr["tool_calls"])
        if pr["error_class"]:
            r["errors"][pr["error_class"]] = r["errors"].get(pr["error_class"], 0) + 1
    return list(rows.values())
