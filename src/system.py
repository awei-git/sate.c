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
        hurm.runtime.entry = self.entry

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
        """First what the human decided since: a merged pull request closes its error, a closed one
        reopens it, a closed issue is done with. Then each open error that waits for nobody, handed
        once to the agent it happened at, which improves itself or hands it to its Evolver (an agent
        with its improvement loop off: to the entry agent's Evolver). An Evolver's own errors go
        first: it fixes the others. An error like one already handed over in this pass (same agent,
        status and first failure) waits for that one. What came of each is written down."""
        runtime, tried, handed = self.hurm.runtime, [], {}
        for error in runtime.open_errors():
            url = runtime.waiting(error["id"])
            decision = self.hurm.human.answered(url) if url else None
            if decision is not None:
                record = {"settles": url, "adopted": decision.choice == "approve",
                          "closed": decision.choice == "closed", "why": decision.note}
                runtime.record_fix(error["id"], record)
                tried.append({"error": error["id"], **record})
        evolvers = {n for n, a in self.agents.items() if a.role.name == "evolver"}
        for error in sorted(runtime.open_errors(), key=lambda e: e["agent"] not in evolvers):   # an Evolver's own first
            if runtime.waiting(error["id"]):
                continue
            sign = signature(error)
            if sign in handed:
                runtime.record_fix(error["id"], {"same_as": handed[sign], "adopted": False})
                continue
            handed[sign] = error["id"]
            agent = self.agents.get(error["agent"])
            if agent is not None and agent.improve.n > 1 and not agent.improve.by:     # it improves itself
                run = agent.interface.open(Assignment(f"fix-{error['id']}", agent.name, "runtime", error["payload"]))
                try:
                    run.binding = agent.recreate.run(agent, run)
                    seen = {k: error.get(k) for k in ("status", "artifact", "failed", "detail", "tool_calls")}
                    _, _, record = agent.improve.attempt(agent, run, seen, error)
                finally:
                    self.hurm.memory.set_restore_point(agent.name, run.assignment.task_id, None)
                tried.append({"error": error["id"], **record})
                continue
            by = next((a.improve.by for a in (agent, self.agents[self.entry]) if a and a.improve.n > 1), None)
            if by is None:
                tried.append({"error": error["id"], "adopted": False, "why": "no Evolver here"})
                continue
            evolver = self.hurm.tooluse.get(by).spec["agent"]
            out = self.run({"target": error["agent"], "status": error["status"], "artifact": error.get("artifact"),
                            "failed": error["failed"], "tool_calls": error.get("tool_calls", []), "task": error["payload"],
                            "error": {k: error[k] for k in ("id", "case") if k in error}}, to=evolver, sender="runtime")
            back = {"status": out.status, "detail": out.detail, "artifact": out.artifact}
            result = out.artifact if isinstance(out.artifact, dict) else {}
            adopted = out.status == "accepted" and bool(result.get("adopted"))
            why = out.detail or result.get("reason") or result.get("outcome") or "no change proposed"
            record = improve.fix_record(self.hurm, by, back, adopted, why, error)
            runtime.record_fix(error["id"], record)
            tried.append({"error": error["id"], **record})
        return tried


def signature(error: dict) -> tuple:
    first = (error.get("failed") or [{}])[0]
    return error.get("agent"), error.get("status"), first.get("criterion") or str(first.get("blocker", ""))[:80]
