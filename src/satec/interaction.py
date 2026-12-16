"""C: what happens when one agent meets another.

C is no stage of the lifecycle. It is the rules on a handoff, and every handoff here is one
delegate tool call: an agent of this system and a whole child system are reached the same way.

Two records are kept whenever agents meet:

    the receipt        an assignment exists once the receiver has admitted it; until then the
                       work has not been sent
    the disagreement   when judges differ: who judged, of which model family, and what each
                       said. Judges of one family agreeing is one piece of evidence, not several.

Fan-out is bounded, every assignment carries a budget and a timeout, and what a child system
spends is charged to the system that called it, out of what the caller has left. Fan-out counts
the work an agent hands out in Act; asking its judges (Evaluate) and its Evolver (Improve) is
governance, recorded apart, and not handing out work.

Every assignment is written down by its task id when it is made, and its return when it comes
back, so the two can be read against each other. An assignment that repeats an earlier one of the
same run (same receiver, same arguments) after that one came back not accepted says so
(`retry_of`): the later one answers for the earlier.

A delegate tool may name other delegate tools it comes `after`: it is reached only once each of
those has returned accepted work in the same run. Paying for an answer only after the answer was
accepted is held here, on the structured status of the return, and not in a prompt.
"""
from __future__ import annotations

from records import Assignment, BadCall, Blocked, Disagreement, NotSent, fingerprint
from sate.act import Act
from satec import evaluator

CHARGED_UP = ("money_usd", "model_calls")       # what a child system spends, charged to its caller


class Contact:
    def __init__(self, hurm, system: str):
        self.hurm, self.system = hurm, system
        self.agents = {}                          # name -> Agent, the agents of this system

    def assign(self, sender, run, tool, args: dict) -> dict:
        """Hand ARGS to the agent or child system TOOL reaches, and bring back what it returns."""
        runtime, unit = self.hurm.runtime, tool.unit
        agent = self.agents[sender.agent]
        stage = run.stages[-1] if run.stages else "act"
        work = stage == "act" and tool.name not in Act.reserved(agent)
        mine = [a for a in runtime.logged("assignments") if a["sender_run"] == run.run_id]
        most = (agent.role.extras or {}).get("fan_out")
        if work and most is not None and sum(1 for a in mine if a.get("work")) >= most:
            raise Blocked(f"{sender.agent}: fan-out is bounded at {most} assignments a run")
        back = {r["task_id"]: r["status"] for r in runtime.logged("returns") if r["sender_run"] == run.run_id}
        for before in tool.spec.get("after") or []:
            target = self.hurm.tooluse.get(before).target
            if not any(a["to"] == target and back.get(a["task_id"]) == "accepted" for a in mine):
                raise BadCall(f"{tool.name} is called only after {before} has returned accepted work in this run")
        args_fp = fingerprint(args)
        retry_of = next((a["task_id"] for a in reversed(mine) if a["to"] == tool.target and a.get("args") == args_fp
                         and back.get(a["task_id"]) != "accepted"), None)
        task_id = runtime.new_task_id()
        runtime.log("assignments", {"task_id": task_id, "from": sender.agent, "to": tool.target, "sender_run": run.run_id,
                                    "budget": tool.budget, "args": args_fp, "stage": stage, "work": work,
                                    "retry_of": retry_of})
        if tool.target in self.agents:            # an agent of this system: same HURM, same budget
            out = runtime.call(unit.run, (Assignment(task_id, tool.target, sender.agent, args, budget=tool.budget),),
                               timeout_s=tool.timeout_s, what=f"{sender.agent} -> {tool.target}")
            for dimension, spent in out.probe.cost.items():      # charged already; it counts in this run's cost
                run.cost[dimension] = run.cost.get(dimension, 0.0) + spent
        else:                                     # a child system: its own HURM; its cost is charged here
            allowed = dict(tool.budget)           # drawn from what this system has left
            for dimension in CHARGED_UP:
                if dimension in runtime.budget.lines:
                    allowed[dimension] = min(allowed.get(dimension, float("inf")), max(runtime.budget.left(dimension), 0.0))
            out = runtime.call(unit.run, (args,), {"task_id": task_id, "budget": allowed,
                                                   "sender": f"{self.system}.{sender.agent}"},
                               timeout_s=tool.timeout_s, what=f"{sender.agent} -> system {tool.target}")
            spent = unit.hurm.runtime.budget.spent              # the child's own ledger for this one task
            for dimension in CHARGED_UP:
                runtime.budget.charge(dimension, spent.get(dimension, 0.0), f"{tool.target} for {sender.agent}", run)
        if not unit.received(task_id):
            raise NotSent(f"{sender.agent} -> {tool.target}: no receipt for {task_id}; the work was never handed over")
        runtime.log("returns", {"task_id": task_id, "to": tool.target, "sender_run": run.run_id,
                                "status": out.status, "run": out.run_id})
        return {"task_id": task_id, "status": out.status, "artifact": out.artifact, "detail": out.detail,
                "failed": out.failed}

    # -- judges

    def family(self, target: str) -> str:
        """The model family behind a judge. A child system is its own family as far as we can tell."""
        agent = self.agents.get(target)
        if agent is None:
            return f"system:{target}"
        return self.hurm.runtime.models[agent.recreate.spec["model"]]["family"]

    def calibrated(self, target: str, run=None) -> bool:
        """Whether this judge's rejection may fail a candidate."""
        agent = self.agents.get(target)
        if agent is None or agent.role.name != evaluator.NAME:
            return False
        return bool(evaluator.calibrate(agent, run)["calibrated"])     # its cost is RUN's: the run that asked

    def compare(self, task_id: str, judgments: list) -> Disagreement:
        """Set several judges' verdicts side by side and keep the record."""
        families = {j["family"] for j in judgments}
        trace = Disagreement(task_id, [{k: j[k] for k in ("judge", "family", "verdict")} for j in judgments],
                             conflict=len({j["verdict"] for j in judgments}) > 1,
                             correlated=len(families) == 1 and len(judgments) > 1)
        self.hurm.runtime.log("disagreements", trace.__dict__)
        return trace
