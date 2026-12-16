"""One system: agents on one HURM base, with one of them at the door.

Whatever its inside, a system is used one way: hand it a payload, get an Output back. That is
also how one system uses another, which is all recursion is here.
"""
from __future__ import annotations

from records import Assignment, Output, PackageError
from sate import improve


class System:
    def __init__(self, name: str, package: dict, hurm, agents: dict, contact, children: dict):
        self.name, self.package, self.hurm = name, package, hurm
        self.agents, self.contact, self.children = agents, contact, children
        self.entry = package["entry"]

    def run(self, payload: dict, task_id: str | None = None, budget: dict | None = None,
            sender: str = "human", to: str | None = None) -> Output:
        """One task from outside. BUDGET is what the caller allows it; it can lower this system's
        own caps and never raise them."""
        if (to or self.entry) not in self.agents:
            raise PackageError(f"{self.name}: no agent {to!r}")
        runtime = self.hurm.runtime
        runtime.budget.reset(budget)
        assignment = Assignment(task_id or runtime.new_task_id(), to or self.entry, sender, payload, budget=budget or {})
        return self.agents[to or self.entry].run(assignment)

    def received(self, task_id: str) -> bool:
        return any(r["task_id"] == task_id for r in self.hurm.runtime.logged("receipts"))

    def regress(self, live: bool = False) -> list:
        """The regression set, selected and run by Runtime: on recorded replies, or LIVE on the
        models the package names. A case that fails is an error, and is written down."""
        runtime = self.hurm.runtime
        cases = runtime.cases()
        results = runtime.run_cases(cases, live=live)
        for case, result in zip(cases, results):
            if not result["passed"] and result["status"] != "not run":
                runtime.record_error({"agent": case.get("to") or self.entry, "case": case, "status": result["status"],
                                      "detail": result["detail"], "failed": result["failed"] + [
                                          {"criterion": "expect", "observation": p} for p in result["problems"]],
                                      "artifact": result["artifact"], "payload": case["payload"]})
        return results

    def fix(self) -> list:
        """Each open error, handed once to the Evolver of the agent it happened at (or, if that
        agent has none, to the entry agent's). What came of each try is written down."""
        runtime, tried = self.hurm.runtime, []
        for error in runtime.open_errors():
            agent = self.agents.get(error["agent"])
            by = next((a.improve.by for a in (agent, self.agents[self.entry]) if a and a.improve.n > 1), None)
            if by is None:
                tried.append({"error": error["id"], "adopted": False, "why": "no Evolver here"})
                continue
            evolver = self.hurm.tooluse.get(by).spec["agent"]
            out = self.run({"target": error["agent"], "status": error["status"], "artifact": error.get("artifact"),
                            "failed": error["failed"], "task": error["payload"],
                            "error": {k: error[k] for k in ("id", "case") if k in error}}, to=evolver, sender="runtime")
            back = {"status": out.status, "detail": out.detail, "artifact": out.artifact}
            result = out.artifact if isinstance(out.artifact, dict) else {}
            adopted = out.status == "accepted" and bool(result.get("adopted"))
            why = out.detail or result.get("reason") or result.get("outcome") or "no change proposed"
            record = improve.fix_record(by, back, adopted, why)
            runtime.record_fix(error["id"], record)
            tried.append({"error": error["id"], **record})
        return tried
