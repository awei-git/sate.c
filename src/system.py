"""One system: agents on one HURM base, with one of them at the door.

Whatever its inside, a system is used one way: hand it a payload, get an Output back. That is
also how one system uses another, which is all recursion is here.
"""
from __future__ import annotations

from records import Assignment, Output, PackageError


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
        models the package names."""
        return self.hurm.runtime.run_cases(self.hurm.runtime.cases(), live=live)
