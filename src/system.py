"""One system: agents on one HURM base, with one of them at the door.

Whatever its inside, a system is used one way: hand it a payload, get an Output back. That is
also how one system uses another, which is all recursion is here.
"""
from __future__ import annotations

from types import SimpleNamespace

from hurm import candidate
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
        own caps and never raise them. If anything in the system can write, the task works on a
        copy of the world, and the world gets what changed only when the Output is accepted."""
        if (to or self.entry) not in self.agents:
            raise PackageError(f"{self.name}: no agent {to!r}")
        runtime = self.hurm.runtime
        assignment = Assignment(task_id or runtime.new_task_id(), to or self.entry, sender, payload, budget=budget or {})
        with runtime.budget.reset(budget):            # the task's own ledger; what it spends is its caller's too
            held = candidate.for_task(self, assignment.task_id)
            if held is None:                          # nothing here writes, or the caller's copy is this one's too
                return self.agents[to or self.entry].run(assignment)
            with held:
                output = self.agents[to or self.entry].run(assignment)
                if held.settle(output):               # accepted on the way, and not delivered: the record of every
                    stuck = improve.not_delivered(held.accepted, output)      # such run of the task says so too
                    if stuck:
                        output.detail += f"; the run's record still says accepted and could not be put right in: {', '.join(stuck)}"
                        runtime.persist(output)
                return output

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
        once to the Evolver of the agent it happened at (or, if that agent has none, to the entry
        agent's). An error like one already handed over in this pass (same agent, status and first
        failure) waits for that one. An error whose approved candidate turned out not to be what was
        asked about is frozen: it is handed to nobody until a human deals with it. What came of each
        is written down."""
        runtime, tried, handed = self.hurm.runtime, [], {}
        for error in runtime.open_errors():
            url = runtime.waiting(error["id"])
            decision = self.hurm.human.answered(url) if url else None
            if decision is not None:
                record = {"settles": url, "adopted": decision.choice == "approve",
                          "closed": decision.choice == "closed", "why": decision.note}
                promoted = next((f for f in runtime.logged("fixes") if f["error"] == error["id"]
                                 and f.get("question") == url and f.get("candidate")), None)
                if decision.choice == "approve" and promoted:     # asked as a file: the write is made here,
                    record.update(candidate=promoted["candidate"],          # of what was asked about and nothing else
                                  **improve.adopt_promoted(self.hurm, promoted, decision.by))
                runtime.record_fix(error["id"], record)
                tried.append({"error": error["id"], **record})
        for error in runtime.open_errors():
            if runtime.waiting(error["id"]) or frozen(runtime, error["id"]):
                continue
            if not error.get("agent"):               # a run no agent is named for was the entry agent's: the
                error = {**error, "agent": self.entry}                # one it is handed for, and the one a builder may change
            sign = signature(error)
            if sign in handed:
                runtime.record_fix(error["id"], {"same_as": handed[sign], "adopted": False})
                continue
            handed[sign] = error["id"]
            agent = self.agents.get(error["agent"])
            owner = next((a for a in (agent, self.agents[self.entry]) if a and a.improve.n > 1), None)
            if owner is None:
                tried.append({"error": error["id"], "adopted": False, "why": "no Evolver here"})
                continue
            by = owner.improve.by

            def evolver(tool, error=error):
                out = self.run({"target": error["agent"], "status": error["status"], "artifact": error.get("artifact"),
                                "failed": error["failed"], "tool_calls": error.get("tool_calls", []), "task": error["payload"],
                                "error": {k: error[k] for k in ("id", "case") if k in error}},
                               to=self.hurm.tooluse.get(tool).spec["agent"], sender="runtime")
                return {"status": out.status, "detail": out.detail, "artifact": out.artifact}
            if improve.is_builder(self.hurm, by):     # a child system: it works on a copy of the package
                asked = SimpleNamespace(run_id=f"fix-{error['id']}", tool_calls=[])   # no run of an agent asks: the system does
                with runtime.budget.reset(None):     # its own ledger, as the task handed to an Evolver has
                    back = improve.build_change(self.hurm, by, error, lambda tool, unit, task: improve.asked(
                        owner.interface, asked, tool, unit, task))    # the same assignment, in the same log
                if improve.goes_on(back, owner.improve.then):         # no tool in it: the error goes on to the Evolver
                    record = {**improve.fix_record(self.hurm, by, back, False, improve.came_of(back)[2], error),
                              "handed_on": owner.improve.then}
                    runtime.record_fix(error["id"], record)
                    tried.append({"error": error["id"], **record})
                    by, back = owner.improve.then, evolver(owner.improve.then)
            else:
                back = evolver(by)
            _, adopted, why = improve.came_of(back)
            record = improve.fix_record(self.hurm, by, back, adopted, why, error)
            runtime.record_fix(error["id"], record)
            tried.append({"error": error["id"], **record})
        return tried


def frozen(runtime, error_id: str) -> bool:
    """The last try at fixing ERROR_ID found its candidate tampered with: a human is asked, and
    nothing is tried again before they have answered (a later record for the error)."""
    fixes = [f for f in runtime.logged("fixes") if f["error"] == error_id]
    return bool(fixes) and bool(fixes[-1].get("frozen"))


def signature(error: dict) -> tuple:
    first = (error.get("failed") or [{}])[0]
    return error.get("agent"), error.get("status"), first.get("criterion") or str(first.get("blocker", ""))[:80]
