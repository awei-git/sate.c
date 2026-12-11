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

import json
import time
import threading
from pathlib import Path

from ..records import HardCapReached, HumanStop, ToolTimeout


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

    def charge(self, dimension: str, amount: float, where: str):
        if dimension not in self.lines:
            return
        self.spent[dimension] += amount
        self.check(dimension, where)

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

    # ------------------------------------------------------------------ runs and clock

    def new_run_id(self, agent: str) -> str:
        p = self.dir / "counter.json"
        n = json.loads(p.read_text())["n"] + 1 if p.exists() else 1
        p.write_text(json.dumps({"n": n}))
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

    def call(self, fn, *args, timeout_s: float | None = None, what: str = "call", **kw):
        """Run an external call under a timeout (I-15).

        A call that outlives its timeout is a recovery case: the caller gets ToolTimeout and the
        lifecycle records it. Python cannot kill the worker thread; the stuck call is abandoned,
        not stopped (docs/prototype.md, known boundaries).
        """
        limit = float(timeout_s or self.timeout_s)
        box: dict = {}

        def target():
            try:
                box["value"] = fn(*args, **kw)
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

    def charge_model(self, run_id: str, tokens: int, where: str):
        price = float(self.model.get("price_per_1k_tokens", 0))
        cost = tokens / 1000 * price
        self.run_cost[run_id] = self.run_cost.get(run_id, 0.0) + cost
        self.run_tokens[run_id] = self.run_tokens.get(run_id, 0) + tokens
        self.budget.charge("tokens", tokens, where)
        self.budget.charge("money", cost, where)
        self.tick(where)

    def check_running(self, where: str):
        """After a hard cap, Runtime has stopped: no further stage starts until a human widens."""
        if self.budget.stopped:
            raise HardCapReached(f"Runtime stopped ({self.budget.stopped}); refused {where}")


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
        with (self.dir / "probes.jsonl").open("a") as f:
            f.write(json.dumps(probe.as_dict(), default=str) + "\n")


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
