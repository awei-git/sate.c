""".C: what happens when agents meet. A property of contact, not a lifecycle stage.

P1 hangs C off the four needs "by a dot, like a property on an object — not a layer". The
prototype implements it the same way: no stage is added to the core; `Contact` sits on the
delegate path every agent-to-agent exchange already uses (an agent is a scoped tool, P2
§Interface, recursion, and defence) and keeps the records the framework requires.

What is implemented:

* communicate: every exchange carries a task id, criteria and scope; an assignment exists only
  once its receipt exists (admission confirmed, status, owner; I-11); returns carry status and
  the stamped evidence;
* collaborate: ownership is recorded per task; fan-out is bounded and may run in parallel, with
  a bounded wait and cancellation; a role may be a pool; a corrected task gets a new task id that
  names the one it supersedes; failed assignments are reported, retried or handed to another
  owner, and a handoff names the contexts built on the old owner's work; Workers may give each
  other read-only copies of artifacts;
* collide: when two agents judge the same criterion differently, a disagreement trace records the
  judges, their model family, both conclusions and whether a rerun preserved the conflict (P3 INC-split-judges);
  agreement between judges of one model family is recorded as correlated evidence (I-16).

* commutation: P1 defines it ("Agents exchanging"; what it tends to produce: "Memories no longer
  fully their own") and neither published essay gives a protocol. `Commutation` below is a
  prototype choice, stated as one: what is exchanged is an adopted method with the failures
  that justified it; what arrives is a proposal, never a write; it passes the receiver's own
  Adopt change; what is adopted keeps the name of where it came from.
"""

from __future__ import annotations

import contextvars
import json
import shutil
import threading
import time
from pathlib import Path

from .hurm.tooluse import sha as text_sha
from .interface import GROUP_WAIT
from .records import Assignment, DisagreementTrace, Receipt


class Commutation:
    """Commutation: "Agents exchanging", producing "Memories no longer fully their own" (P1 §C).

    A prototype choice, not the essays' protocol (they give none). Three questions a protocol
    has to answer, and the answers taken here:

    1. What may be exchanged? An adopted definition version, with the case law recorded when
       it was adopted. Criteria, authorities and anything behind the fence are not offered and
       are refused on arrival.
    2. How is a received memory marked as not the agent's own? It arrives as a proposal whose
       `origin` names the system, version and authorizing human it came from. It passes the
       receiver's Adopt change in full (Runtime's final check on the receiver's own fixed
       cases, the receiver's human). The version written keeps the origin in its record.
    3. How is convergence on a common error noticed? `lineage` reads those records. Two systems
       whose method shares an origin are not independent witnesses: `shared_origin` says so,
       the way same-family agreement is marked correlated (I-16).
    """

    def __init__(self):
        self.log: list = []

    @staticmethod
    def offer(system, source: str, key: str) -> dict:
        """What a system may send: its current version of one definition, and its case law."""
        doc = system.memory.read_state(source, key)
        cur = next(v for v in doc["versions"] if v["version"] == doc["current"])
        own = json.loads(cur["record"]) if cur["record"].startswith("{") else {}
        law = (system.memory.read_state(system.caselaw_source, "cases", default={"cases": []})
               if system.caselaw_source else {"cases": []})
        origin = own.get("origin") or {"system": system.project.name, "version": cur["version"],
                                       "authorized_by": cur["authorized_by"]}
        return {"kind": "definition", "source": source, "key": key, "params": cur["params"],
                "origin": origin, "sent_by": system.project.name,
                "cases": [dict(c, origin_system=c.get("origin_system", system.project.name))
                          for c in law["cases"]]}

    def receive(self, system, packet: dict, via: str) -> dict | None:
        """The receiving side. `via` is the agent that proposes on arrival; the change must be
        inside that agent's write scope, as for any proposal. Returns the adopted version, or
        None when the receiver's gate did not adopt it."""
        from .records import Proposal
        agent = system.agents[via]
        base = system.memory.definition(packet["source"], packet["key"])
        row = {"to": system.project.name, "from": packet["sent_by"], "key": packet["key"],
               "origin": packet["origin"]}
        if base["params"] == packet["params"]:
            row["outcome"] = "nothing to exchange: the two hold the same method"
            self.log.append(row)
            system.emit(f"[C] commutation: {packet['key']} from {packet['sent_by']}: "
                        f"{row['outcome']}")
            return None
        have = {c["id"] for c in (system.memory.read_state(
            system.caselaw_source, "cases", default={"cases": []}) if system.caselaw_source
            else {"cases": []})["cases"]}
        n = len(self.log) + 1
        prop = Proposal(proposal_id=f"X-{n}-{packet['sent_by']}", kind="reusable-change",
                        target=packet["source"], key=packet["key"], baseline=base,
                        candidate={"params": dict(packet["params"])},
                        rationale=f"received from {packet['sent_by']} "
                                  f"({packet['origin']['system']}@{packet['origin']['version']})",
                        proposer=agent.id,
                        additions=[c for c in packet["cases"] if c["id"] not in have],
                        origin=dict(packet["origin"], received_from=packet["sent_by"]))
        system.emit(f"[C] commutation: {packet['key']} offered by {packet['sent_by']} (origin "
                    f"{packet['origin']['system']}@{packet['origin']['version']}, authorized "
                    f"there by {packet['origin']['authorized_by']}); it enters as a proposal")

        class _Ctx:                                   # Adopt change needs to know who proposes
            pass
        ctx = _Ctx()
        ctx.agent = agent
        adopted = system.gate.adopt(prop, ctx)
        row["outcome"] = f"adopted as {adopted['version']}" if adopted else "not adopted"
        self.log.append(row)
        return adopted

    def exchange(self, a, b, source: str, key: str, via: str) -> dict:
        """Both directions. Each side decides for itself; one may adopt and the other not."""
        to_b, to_a = self.offer(a, source, key), self.offer(b, source, key)
        return {"a_received": self.receive(a, to_a, via), "b_received": self.receive(b, to_b, via)}

    @staticmethod
    def lineage(system, source: str, key: str) -> list:
        """Where each version of a definition came from: this system, or another."""
        out = []
        for v in system.memory.read_state(source, key)["versions"]:
            rec = json.loads(v["record"]) if v["record"].startswith("{") else {}
            o = rec.get("origin")
            out.append({"version": v["version"], "own": o is None,
                        "origin": f"{o['system']}@{o['version']}" if o
                        else f"{system.project.name}@{v['version']}"})
        return out

    @classmethod
    def shared_origin(cls, a, b, source: str, key: str) -> str | None:
        """The common origin of the two systems' current methods, if they have one."""
        def current(s):
            doc = s.memory.read_state(source, key)
            return next(r["origin"] for r in cls.lineage(s, source, key)
                        if r["version"] == doc["current"])
        return current(a) if current(a) == current(b) else None


class Contact:
    def __init__(self, system):
        self.sys = system
        ia = system.project.interactions
        self.fan_out_max = int(ia.get("fan_out_max", 4))
        self.wait_max_s = float(ia.get("wait_max_s", 3600))
        self.failed_assignment = ia.get("failed_assignment", "report")   # report | retry | handoff
        self.retry_max = int(ia.get("retry_max", 1))
        self.cancel_grace_s = float(ia.get("cancel_grace_s", 5))
        self.assignment_budget = dict(ia.get("assignment_budget") or {})  # default share per task
        self.receipts: list = []
        self.returns: list = []
        self.owners: dict = {}
        self.traces: list = []
        self.agreements: list = []
        self.open: dict = {}
        self.handoffs: list = []
        self.exchanges: list = []
        self._turn: dict = {}                      # pool name -> next member, round-robin
        self.sent: dict = {}                       # task id -> Assignment, for lineage

    def new_task_id(self) -> str:
        """Task ids are unique across runs on one state dir (a corrected task gets a new one)."""
        with self.sys.runtime.lock:
            p = self.sys.runtime.dir / "tasks.json"
            n = json.loads(p.read_text())["n"] + 1 if p.exists() else 1
            p.write_text(json.dumps({"n": n}))
        return f"T{n}"

    # ------------------------------------------------------------------ pools

    def members(self, name: str) -> list:
        """The instances behind a route name: a pool's members, or the one agent."""
        return list(self.sys.pools.get(name, [name]))

    def pick(self, name: str, avoid: tuple = ()) -> str:
        """The next member of a pool, round-robin, skipping `avoid` when another is free."""
        ids = self.members(name)
        for _ in ids:
            i = self._turn.get(name, 0)
            self._turn[name] = (i + 1) % len(ids)
            if ids[i] not in avoid or len(ids) == 1:
                return ids[i]
        return ids[0]

    # ------------------------------------------------------------------ communicate

    def _refused(self, sender, why: str) -> Receipt:
        r = Receipt("-", False, "refused", sender.id, why)
        self.receipts.append(r)
        return r

    def _new(self, ctx, to, kind, payload, criteria, supersedes=None, budget=None) -> Assignment:
        a = Assignment(self.new_task_id(), ctx.agent.id, to, kind, ctx.assignment.goal,
                       criteria, payload, supersedes,
                       dict(self.assignment_budget if budget is None else budget))
        self.sent[a.task_id] = a
        return a

    def lineage(self, task_id: str) -> list:
        """A task and every task it superseded, newest first."""
        out = []
        while task_id and task_id not in out:
            out.append(task_id)
            task_id = self.sent[task_id].supersedes if task_id in self.sent else None
        return out

    def _target(self, to: str, supersedes: str | None, avoid: tuple = ()) -> str:
        """A corrected task goes back to the member that did the work it corrects, when that
        member belongs to the pool: a change of owner is a handoff and is recorded as one."""
        before = self.sent.get(supersedes)
        if before is not None and before.to_agent in self.members(to) and before.to_agent not in avoid:
            return before.to_agent
        return self.pick(to, avoid=avoid)

    def _send(self, ctx, a: Assignment):
        sender = ctx.agent
        self.open.setdefault(sender.id, set()).add(a.task_id)
        try:
            res = sender.iface.call(ctx.run_id, f"agent.{a.to_agent}", assignment=a,
                                    depth=sender.depth + 1)
        finally:
            self.open[sender.id].discard(a.task_id)
        return res["receipt"], res["output"]

    def assign(self, ctx, to: str, kind: str, payload: dict, criteria: list,
               supersedes: str | None = None, budget: dict | None = None):
        """Send an assignment through the sender's delegate tool. Returns (receipt, output).

        `to` may name a pool; a member is picked. A child run that fails without an output is
        recovered as the project file says (P2: the Orchestrator "recovers failed child runs"):
        `report` returns the failure, `retry` sends the task again to the same agent, `handoff`
        passes it to another member of the pool. Each new attempt is a new task that names the
        one it supersedes."""
        sender = ctx.agent
        if len(self.open.get(sender.id, ())) >= self.fan_out_max:
            return self._refused(sender, f"fan-out bound {self.fan_out_max} reached"), None
        target = self._target(to, supersedes)
        a = self._new(ctx, target, kind, payload, criteria, supersedes, budget)
        receipt, out = self._send(ctx, a)
        tries = 0
        while (receipt.admission_confirmed and out is not None and out.status == "no_output"
               and self.failed_assignment in ("retry", "handoff") and tries < self.retry_max):
            tries += 1
            failed = a
            if self.failed_assignment == "handoff" and len(self.members(to)) > 1:
                target = self.pick(to, avoid=(failed.to_agent,))
                a = self.handoff(ctx, failed, target, f"{failed.to_agent} returned no output "
                                                      f"({out.error_class})")
            else:
                a = self._new(ctx, failed.to_agent, kind, payload, criteria, failed.task_id, budget)
                self.sys.emit(f"[C] {failed.task_id} failed in {failed.to_agent} "
                              f"({out.error_class}): retried as {a.task_id} "
                              f"(attempt {tries + 1} of {self.retry_max + 1})")
            receipt, out = self._send(ctx, a)
        return receipt, out

    def handoff(self, ctx, old: Assignment, to: str, reason: str) -> Assignment:
        """Pass a task to another owner. The record names both owners and the contexts that
        were built on the old one and must be refreshed (P2 §Orchestrator)."""
        line = self.lineage(old.task_id)             # the work this task continues
        refresh = sorted({r["from"] for r in self.returns
                          if r.get("depends_on") in line and r["from"] != to})
        payload = dict(old.payload, handoff={"from": old.to_agent, "task": old.task_id,
                                             "reason": reason})
        a = self._new(ctx, to, old.kind, payload, old.criteria, old.task_id, old.budget)
        row = {"task": old.task_id, "from": old.to_agent, "to": to, "as": a.task_id,
               "reason": reason, "refresh": refresh}
        self.handoffs.append(row)
        self.owners[old.task_id] = f"handed off to {to} as {a.task_id}"
        self.sys.emit(f"[C] handoff: {old.task_id} leaves {old.to_agent} for {to} as "
                      f"{a.task_id} ({reason}); contexts to refresh: "
                      f"{', '.join(refresh) or 'none'}")
        return a

    def assign_many(self, ctx, items: list) -> list:
        """Bounded fan-out: send several assignments at once and wait, at most `wait_max_s`,
        for all of them. Items are dicts {to, kind, payload, criteria[, supersedes, budget]}.

        Task ids, run numbers and printed lines follow the order of `items`, whichever run
        finishes first. One agent instance runs one task at a time: items that resolve to the
        same instance run one after another. A run that is not back in time is cancelled; it
        stops at its next stage boundary. Returns [(receipt, output)] in the order given."""
        sender, s = ctx.agent, self.sys
        room = max(0, self.fan_out_max - len(self.open.get(sender.id, ())))
        jobs = []
        for n, it in enumerate(items):
            if n >= room:
                jobs.append({"refused": self._refused(
                    sender, f"fan-out bound {self.fan_out_max} reached")})
                continue
            busy = tuple(j["a"].to_agent for j in jobs if "a" in j)
            a = self._new(ctx, self._target(it["to"], it.get("supersedes"), avoid=busy),
                          it["kind"], it["payload"],
                          it["criteria"], it.get("supersedes"), it.get("budget"))
            a.reserved_run = s.runtime.reserve_run()
            jobs.append({"a": a, "buf": [], "done": threading.Event(), "res": None, "err": None})
        live = [j for j in jobs if "a" in j]
        lanes: dict = {}
        for j in live:
            lanes.setdefault(j["a"].to_agent, []).append(j)

        def lane(queue):
            GROUP_WAIT.set(self.wait_max_s + self.cancel_grace_s + 60)
            for j in queue:
                s._buffer.set(j["buf"])
                try:
                    j["res"] = self._send(ctx, j["a"])
                except BaseException as e:             # reported below, in assignment order
                    j["err"] = e
                finally:
                    j["done"].set()

        t0 = time.monotonic()
        for queue in lanes.values():
            threading.Thread(target=contextvars.copy_context().run, args=(lane, queue),
                             daemon=True, name=f"satec:{queue[0]['a'].to_agent}").start()
        out = []
        for j in jobs:
            if "refused" in j:
                out.append((j["refused"], None))
                continue
            a = j["a"]
            if not j["done"].wait(max(0.0, self.wait_max_s - (time.monotonic() - t0))):
                s.runtime.cancel(a.task_id)
                stopped = j["done"].wait(self.cancel_grace_s)
                for line in j["buf"]:
                    s._out(line)
                s.emit(f"[C] {a.task_id} not back from {a.to_agent} within "
                       f"{self.wait_max_s:g}s: cancelled; "
                       + ("the run stopped at its next stage boundary" if stopped
                          else "the run has not stopped yet and is abandoned"))
                if not stopped:
                    self.returns.append({"task": a.task_id, "from": a.to_agent,
                                         "status": "cancelled", "evidence": False, "late": True,
                                         "verdict": None})
                    out.append((next((r for r in self.receipts if r.task_id == a.task_id),
                                     self._refused(sender, "no receipt before the wait ended")),
                                None))
                    continue
            else:
                for line in j["buf"]:
                    s._out(line)
            if j["err"] is not None:
                s.emit(f"[C] {a.task_id} to {a.to_agent} failed in transit: "
                       f"{type(j['err']).__name__}: {j['err']}")
                out.append((self._refused(sender, f"{type(j['err']).__name__}: {j['err']}"), None))
            else:
                out.append(j["res"])
        return out

    def give(self, ctx, to: str, path: str) -> dict:
        """Workers may exchange artifacts, "but ownership and write scope stay explicit" (P2
        §Worker). The giver must have the receiver on its whitelist. The receiver gets a
        read-only copy; the original, and the ownership of the task, stay with the giver."""
        giver, s = ctx.agent, self.sys
        if f"agent.{to}" not in giver.iface.whitelist:
            raise PermissionError(f"{giver.id} may not give work to {to}: agent.{to} is not "
                                  "on its whitelist")
        src = Path(path)
        dst = s.memory.dir / "workspace" / "_received" / to / f"{ctx.run_id}-{src.name}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst.chmod(0o644)
        shutil.copyfile(src, dst)
        dst.chmod(0o444)
        row = {"from": giver.id, "to": to, "artifact": str(dst), "original": str(src),
               "sha": text_sha(dst.read_text()), "owner": giver.id, "task": ctx.assignment.task_id,
               "write_scope": f"{to} reads the copy; only {giver.id} writes the original"}
        self.exchanges.append(row)
        s.emit(f"[C] {giver.id} gave {src.name} (sha {row['sha']}) to {to}: read-only copy; "
               f"owner of {row['task']} is still {giver.id}")
        return row

    def cancel(self, task_id: str, by: str):
        """The sender withdraws a task. The run stops before its next stage."""
        self.sys.runtime.cancel(task_id)
        self.sys.emit(f"[C] {task_id} cancelled by {by}")

    def admit(self, a: Assignment, receiver) -> Receipt:
        r = receiver.iface.admit(a)
        self.receipts.append(r)
        sup = f" (supersedes {a.supersedes})" if a.supersedes else ""
        self.sys.emit(f"[C] {a.task_id} {a.from_agent} -> {a.to_agent} "
                      f"({a.kind}){sup}: receipt admission_confirmed={r.admission_confirmed} "
                      f"status={r.status} owner={r.owner}" + (f" ({r.note})" if r.note else "")
                      + (" budget " + ", ".join(f"{k}<={v:g}" for k, v in sorted(a.budget.items()))
                         if a.budget else ""))
        if r.admission_confirmed:
            self.owners[a.task_id] = r.owner
        return r

    def returned(self, a: Assignment, receiver, out, elapsed: float, spent: dict | None = None):
        late = elapsed > self.wait_max_s
        art = out.artifact if out else None
        row = {"task": a.task_id, "from": receiver.id, "status": out.status if out else "none",
               "evidence": bool(out and out.evidence), "late": late,
               "verdict": art.get("verdict") if isinstance(art, dict) else None,
               "depends_on": (a.payload or {}).get("depends_on")}
        if a.budget:
            row["budget"] = {k: {"share": v, "spent": (spent or {}).get(k, 0.0)}
                             for k, v in sorted(a.budget.items())}
        self.returns.append(row)
        self.sys.emit(f"[C] {a.task_id} returned by {receiver.id}: "
                      f"{row['status']}, evidence stamped={row['evidence']}"
                      + (", spent " + ", ".join(f"{k} {v['spent']:g} of {v['share']:g}"
                                                for k, v in row["budget"].items())
                         if a.budget else "")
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
