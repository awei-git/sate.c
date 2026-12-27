"""C: what happens when one agent meets another.

C is no stage of the lifecycle. It is the rules on work that passes between agents. It passes in
one of two ways, each a tool call on the sender's whitelist:

    delegate   an assignment. The receiver does it, its Output comes back, and the sender goes on.
               An agent of this system and a whole child system are reached the same way.
    handoff    the task itself, given to another agent of this system for good. The sender's run
               ends `handed_off`, nothing comes back to it, and the Output of the agent that
               finishes the task is the Output of the task (system.py passes it from one to the next).

Who may hand to whom is the whitelist: an agent holds a handoff tool for each agent it may hand to,
and no other. Every hop is charged to the budget's `handoffs`, whose hard cap is the most hops one
task may make. Whether a task may go back to an agent that had it is said in system.yaml,
`handoffs: {loops: counted}` (it may, and the hop counts like any other) or `{loops: refused}` (the
sender is told, nothing is spent, and it goes on).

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

import threading

from hurm import candidate
from hurm.budget import CARRIED, COUNTED
from records import Assignment, Blocked, Disagreement, Handoff, NotSent, Timeout, fingerprint
from sate.act import Act
from satec import evaluator


class Contact:
    def __init__(self, hurm, system: str):
        self.hurm, self.system = hurm, system
        self.agents = {}                          # name -> Agent, the agents of this system
        self.loops = None                         # what a handoff back to an agent that had the task is: counted, refused

    def assign(self, sender, run, tool, args: dict, unit=None) -> dict:
        """Hand ARGS to the agent or child system TOOL reaches, and bring back what it returns.
        UNIT, when given, is that child system built again somewhere else (a builder, on a copy
        of the package): the work goes to it, by the same rules."""
        runtime, unit = self.hurm.runtime, unit or tool.unit
        agent = self.agents[sender.agent]
        most, others = (agent.role.extras or {}).get("fan_out"), Act.reserved(agent)
        made = sum(1 for c in run.tool_calls if c.mode == "delegate" and c.name not in others)
        if most is not None and tool.name not in others and made >= most:
            raise Blocked(f"{sender.agent}: fan-out is bounded at {most} assignments a run")
        inner, where = tool.target in self.agents, f"{sender.agent} -> {tool.target}"
        given = self._given(tool, unit, inner)
        frame = runtime.budget.allot(given, where,   # Blocked: what is left does not cover it, and it is not sent
                                     counted=COUNTED if inner else tuple(d for d in COUNTED if d in CARRIED))
        begun = threading.Event()                 # set by the work itself: it runs, whatever its sender does next
        try:
            task_id = runtime.new_task_id()
            work = fingerprint({k: v for k, v in args.items() if k != "feedback"})
            runtime.log("assignments", {"task_id": task_id, "from": sender.agent, "to": tool.target,
                                        "sender_run": run.run_id, "budget": given, "work": work,
                                        "retry_of": self._retry_of(run, tool.target, work, "feedback" in args)})

            def handed_over():
                begun.set()
                try:
                    with frame:                   # what the receiver spends from here on is spent under this assignment
                        if inner:                 # an agent of this system: same HURM, same ledger
                            return unit.run(Assignment(task_id, tool.target, sender.agent, args, budget=given))
                        return unit.run(args, task_id=task_id, budget=given,     # a child system: its own HURM, and what
                                        sender=f"{self.system}.{sender.agent}")  # it spends is written here as it spends
                finally:
                    if runtime.budget.close(frame):   # it ended after its sender stopped waiting
                        runtime.log("late", {"task_id": task_id, "to": tool.target, "spent": dict(frame.spent)})
            out = runtime.call(handed_over, timeout_s=tool.timeout_s,
                               what=where if inner else f"{sender.agent} -> system {tool.target}")
        except BaseException as stopped:
            if begun.is_set() or isinstance(stopped, Timeout):   # the work is out: its budget stays held until it
                runtime.budget.abandon(frame)         # really ends; work that has ended closed it itself
            else:                                     # it never began (not sent, or no thread for it): nothing stays held
                runtime.budget.close(frame)
            raise
        if not unit.received(task_id):
            raise NotSent(f"{sender.agent} -> {tool.target}: no receipt for {task_id}; the work was never handed over")
        runtime.log("returns", {"task_id": task_id, "to": tool.target, "sender_run": run.run_id,
                                "status": out.status, "run": out.run_id, "artifact": out.artifact})
        return {"task_id": task_id, "status": out.status, "artifact": out.artifact, "detail": out.detail,
                "failed": out.failed}

    # -- a handoff

    def loop(self, run, tool) -> str | None:
        """Why this task may not go to the agent TOOL reaches: it had the task, and the package
        refuses loops. None: it may."""
        if self.loops == "refused" and tool.target in run.assignment.had:
            return f"{tool.target} had this task and handed it over; this package refuses loops"
        return None

    def hand_over(self, sender, run, tool, args: dict) -> Handoff:
        """Pass the task of RUN to the agent TOOL reaches, with ARGS as what it is told. The hop is
        written down, and so is what the task has written so far; the system starts the receiver when
        the sender's run has ended."""
        candidate.hand_over(self.hurm.world, run.run_id)
        self.hurm.runtime.log("handoffs", {"task_id": run.assignment.task_id, "hop": len(run.assignment.had) + 1,
                                           "from": sender.agent, "to": tool.target, "sender_run": run.run_id, "said": args})
        return Handoff(tool.target, args)

    # -- an assignment's budget, and the one before it

    def _given(self, tool, unit, inner: bool) -> dict:
        """What one assignment through TOOL may spend. To an agent of this system: what the tool
        says. To a child system, for each dimension its spending is carried up in: what the tool
        says or the child's own cap, the lower; where the tool says nothing, what is left here, up
        to the child's own cap. So a child can never spend past what its caller has."""
        if inner:
            return dict(tool.budget)
        mine, theirs = self.hurm.runtime.budget, unit.hurm.runtime.budget.base
        given = {d: v for d, v in tool.budget.items() if d not in CARRIED}
        for d in CARRIED:
            if d in theirs and d in mine.lines:
                given[d] = (min(tool.budget[d], theirs[d]["hard_cap"]) if d in tool.budget
                            else max(min(theirs[d]["hard_cap"], mine.left(d)), 0.0))   # nothing left: it is given nothing
            elif d in tool.budget:
                given[d] = tool.budget[d]
        return given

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
