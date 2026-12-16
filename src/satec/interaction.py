"""C: what happens when one agent meets another.

C is no stage of the lifecycle. It is the rules on a handoff, and every handoff here is one
delegate tool call: an agent of this system and a whole child system are reached the same way.

Two records are kept whenever agents meet:

    the receipt        an assignment exists once the receiver has admitted it; until then the
                       work has not been sent
    the disagreement   when judges differ: who judged, of which model family, and what each
                       said. Judges of one family agreeing is one piece of evidence, not several.

Fan-out is bounded, every assignment carries a budget and a timeout, and what a child system
spends is charged to the system that called it. Fan-out counts the work an orchestrator hands
out in Act; asking its judges and its Evolver is not handing out work.
"""
from __future__ import annotations

from records import Assignment, Blocked, Disagreement, NotSent, fingerprint
from sate.act import Act
from satec import evaluator


class Contact:
    def __init__(self, hurm, system: str):
        self.hurm, self.system = hurm, system
        self.agents = {}                          # name -> Agent, the agents of this system

    def assign(self, sender, run, tool, args: dict) -> dict:
        """Hand ARGS to the agent or child system TOOL reaches, and bring back what it returns."""
        runtime, unit = self.hurm.runtime, tool.unit
        agent = self.agents[sender.agent]
        most, others = (agent.role.extras or {}).get("fan_out"), Act.reserved(agent)
        made = sum(1 for c in run.tool_calls if c.mode == "delegate" and c.name not in others)
        if most is not None and tool.name not in others and made >= most:
            raise Blocked(f"{sender.agent}: fan-out is bounded at {most} assignments a run")
        task_id = runtime.new_task_id()
        work = fingerprint({k: v for k, v in args.items() if k != "feedback"})
        runtime.log("assignments", {"task_id": task_id, "from": sender.agent, "to": tool.target,
                                    "sender_run": run.run_id, "budget": tool.budget, "work": work,
                                    "retry_of": self._retry_of(run, tool.target, work, "feedback" in args)})
        if tool.target in self.agents:            # an agent of this system: same HURM, same budget
            out = runtime.call(unit.run, (Assignment(task_id, tool.target, sender.agent, args, budget=tool.budget),),
                               timeout_s=tool.timeout_s, what=f"{sender.agent} -> {tool.target}")
        else:                                     # a child system: its own HURM; its cost is charged here
            out = runtime.call(unit.run, (args,), {"task_id": task_id, "budget": tool.budget,
                                                   "sender": f"{self.system}.{sender.agent}"},
                               timeout_s=tool.timeout_s, what=f"{sender.agent} -> system {tool.target}")
            for dimension in ("money_usd", "model_calls"):
                runtime.budget.charge(dimension, out.probe.cost.get(dimension, 0.0), f"{tool.target} for {sender.agent}")
        if not unit.received(task_id):
            raise NotSent(f"{sender.agent} -> {tool.target}: no receipt for {task_id}; the work was never handed over")
        runtime.log("returns", {"task_id": task_id, "to": tool.target, "sender_run": run.run_id,
                                "status": out.status, "run": out.run_id})
        return {"task_id": task_id, "status": out.status, "artifact": out.artifact, "detail": out.detail,
                "failed": out.failed}

    def _retry_of(self, run, target: str, work: str, feedback: bool) -> str | None:
        """The task this one does again: the last one of this run to the same target that did not
        come back accepted, when this one carries the check's feedback or the same work. Anything
        else is new work, and the one before it stays to be accounted for."""
        runtime = self.hurm.runtime
        returned = {r["task_id"]: r["status"] for r in runtime.logged("returns") if r["sender_run"] == run.run_id}
        mine = [a for a in runtime.logged("assignments") if a["sender_run"] == run.run_id and a["to"] == target]
        if not mine or returned.get(mine[-1]["task_id"]) == "accepted":
            return None
        return mine[-1]["task_id"] if feedback or mine[-1].get("work") == work else None

    # -- judges

    def family(self, target: str) -> str:
        """The model family behind a judge. A child system is its own family as far as we can tell."""
        agent = self.agents.get(target)
        if agent is None:
            return f"system:{target}"
        return self.hurm.runtime.models[agent.recreate.spec["model"]]["family"]

    def calibrated(self, target: str) -> bool:
        """Whether this judge's rejection may fail a candidate."""
        agent = self.agents.get(target)
        if agent is None or agent.role.name != evaluator.NAME:
            return False
        return bool(evaluator.calibrate(agent)["calibrated"])

    def compare(self, task_id: str, judgments: list) -> Disagreement:
        """Set several judges' verdicts side by side and keep the record."""
        families = {j["family"] for j in judgments}
        trace = Disagreement(task_id, [{k: j[k] for k in ("judge", "family", "verdict")} for j in judgments],
                             conflict=len({j["verdict"] for j in judgments}) > 1,
                             correlated=len(families) == 1 and len(judgments) > 1)
        self.hurm.runtime.log("disagreements", trace.__dict__)
        return trace
