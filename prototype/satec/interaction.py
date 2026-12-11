""".C: what happens when agents meet. A property of contact, not a lifecycle stage.

P1 hangs C off the four needs "by a dot, like a property on an object — not a layer". The
prototype implements it the same way: no stage is added to the core; `Contact` sits on the
delegate path every agent-to-agent exchange already uses (an agent is a scoped tool, P2
§Interface, recursion, and defence) and keeps the records the framework requires.

What is implemented:

* communicate: every exchange carries a task id, criteria and scope; an assignment exists only
  once its receipt exists (admission confirmed, status, owner; I-11); returns carry status and
  the stamped evidence;
* collaborate: ownership is recorded per task; fan-out is bounded; a corrected task gets a new
  task id that names the one it supersedes; failed assignments are recovered or reported;
* collide: when two agents judge the same criterion differently, a disagreement trace records the
  judges, their model family, both conclusions and whether a rerun preserved the conflict (P3 #6);
  agreement between judges of one model family is recorded as correlated evidence (I-16).

What is not: commutation. P1 defines it ("Agents exchanging"; what it tends to produce: "Memories
no longer fully their own") but neither published essay specifies a protocol. `Commutation`
below is the interface a protocol would implement; it raises.
"""

from __future__ import annotations

import json

from .records import Assignment, DisagreementTrace, Receipt


class Commutation:
    """Interface only. "Agents exchanging, each altered by what it receives" (P1 §C).

    A protocol would have to say what may be exchanged, how a received memory is marked as not
    the agent's own, and how convergence on a common error is detected. The essays leave all
    three open; the prototype does not pretend to answer them.
    """

    def exchange(self, a: str, b: str, payload: dict) -> dict:
        raise NotImplementedError("commutation has no protocol in SATE.C as published; "
                                  "see docs/prototype.md §Known boundaries")


class Contact:
    def __init__(self, system):
        self.sys = system
        ia = system.project.interactions
        self.fan_out_max = int(ia.get("fan_out_max", 4))
        self.wait_max_s = float(ia.get("wait_max_s", 3600))
        self.failed_assignment = ia.get("failed_assignment", "report")
        self.receipts: list = []
        self.returns: list = []
        self.owners: dict = {}
        self.traces: list = []
        self.agreements: list = []
        self.open: dict = {}

    def new_task_id(self) -> str:
        """Task ids are unique across runs on one state dir (a corrected task gets a new one)."""
        p = self.sys.runtime.dir / "tasks.json"
        n = json.loads(p.read_text())["n"] + 1 if p.exists() else 1
        p.write_text(json.dumps({"n": n}))
        return f"T{n}"

    # ------------------------------------------------------------------ communicate

    def assign(self, ctx, to: str, kind: str, payload: dict, criteria: list,
               supersedes: str | None = None):
        """Send an assignment through the sender's delegate tool. Returns (receipt, output)."""
        sender = ctx.agent
        if len(self.open.get(sender.id, ())) >= self.fan_out_max:
            r = Receipt("-", False, "refused", sender.id, f"fan-out bound {self.fan_out_max} reached")
            self.receipts.append(r)
            return r, None
        a = Assignment(self.new_task_id(), sender.id, to, kind, ctx.assignment.goal, criteria,
                       payload, supersedes)
        self.open.setdefault(sender.id, set()).add(a.task_id)
        try:
            res = sender.iface.call(ctx.run_id, f"agent.{to}", assignment=a, depth=sender.depth + 1)
        finally:
            self.open[sender.id].discard(a.task_id)
        return res["receipt"], res["output"]

    def admit(self, a: Assignment, receiver) -> Receipt:
        r = receiver.iface.admit(a)
        self.receipts.append(r)
        sup = f" (supersedes {a.supersedes})" if a.supersedes else ""
        self.sys.emit(f"[C] {a.task_id} {a.from_agent} -> {a.to_agent} "
                      f"({a.kind}){sup}: receipt admission_confirmed={r.admission_confirmed} "
                      f"status={r.status} owner={r.owner}" + (f" ({r.note})" if r.note else ""))
        if r.admission_confirmed:
            self.owners[a.task_id] = r.owner
        return r

    def returned(self, a: Assignment, receiver, out, elapsed: float):
        late = elapsed > self.wait_max_s
        art = out.artifact if out else None
        row = {"task": a.task_id, "from": receiver.id, "status": out.status if out else "none",
               "evidence": bool(out and out.evidence), "late": late,
               "verdict": art.get("verdict") if isinstance(art, dict) else None}
        self.returns.append(row)
        self.sys.emit(f"[C] {a.task_id} returned by {receiver.id}: "
                      f"{row['status']}, evidence stamped={row['evidence']}"
                      + (f", LATE (> {self.wait_max_s:g}s): {self.failed_assignment}" if late else ""))
        return row

    # ------------------------------------------------------------------ collide / agree

    def compare(self, task_id: str, judgments: list, rerun=None) -> dict:
        """judgments: [{agent, family, checks: {criterion: pass|fail|abstain}}]. Records a trace
        for each conflicting criterion and marks same-family agreement as correlated."""
        out = {"conflicts": [], "agreements": []}
        crits = sorted(set().union(*(j["checks"] for j in judgments)))
        for c in crits:
            views = [(j["agent"], j["family"], j["checks"].get(c, "abstain")) for j in judgments]
            decided = {v for _, _, v in views if v != "abstain"}
            if len(decided) > 1:
                preserved = None
                if rerun:
                    again = rerun().get(c)
                    preserved = again is not None and again != views[0][2]
                t = DisagreementTrace(task_id, c, [{"agent": a, "family": f, "conclusion": v}
                                                   for a, f, v in views], preserved,
                                      "unresolved")
                self.traces.append(t)
                out["conflicts"].append(t)
            elif len(decided) == 1 and all(v != "abstain" for _, _, v in views):
                fams = {f for _, f, _ in views}
                row = {"task": task_id, "criterion": c, "agents": [a for a, _, _ in views],
                       "conclusion": decided.pop(),
                       "evidence": "correlated" if len(fams) == 1 else "independent"}
                self.agreements.append(row)
                out["agreements"].append(row)
        return out
