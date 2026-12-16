"""E · Improve, and Adopt change: propose, test, compare; then version, record, roll back.

Reads the `improve` part of one agent file (agents/<name>.yaml):

    improve: {n: 1}                       the improvement loop is off; Act and Evaluate still repeat
    improve: {n: 2, by: ask.evolver}      after an error, hand it to an Evolver once

Improve fixes errors. It starts only after the task loop has produced an Output that is an error,
which Runtime has already written down. It hands the error to an Evolver, which proposes a
reusable change and compares it with the pinned baseline on the regression set Runtime runs; the
change must make the error go away. A supported gain goes to Adopt change; the adopted version is
what the next Create binds. Whatever came of it is written down against the error, which stays
open until a fix is adopted. An error that was not fixed in its run can be fixed later, from the
record (System.fix).

Adopt change is the only way into governed memory. Two kinds of write pass through it:

    run-writeback     an accepted Output, written under the permission package bound at Create:
                      a state copy for the next run and a log a human can read
    reusable-change   a proposal: the proposer's authority, the fence around the protected
                      criteria, Runtime's final check, a human's authorization, the write, the
                      read-back
"""
from __future__ import annotations

import json

from hurm.memory import mint
from records import Proposal

HUMAN_SUPPORT = "human"         # a proposal aimed here is a recommendation and is never adopted


class Improve:
    def __init__(self, spec: dict):
        self.n, self.by = spec["n"], spec.get("by")

    def run(self, agent, run, output, error: dict) -> bool:
        """One improvement step after OUTPUT, which is the ERROR Runtime wrote down. True: a change
        was adopted, so the input is refreshed and the agent goes back to Create. False: no gain,
        or stop."""
        iface = agent.interface
        iface.hurm.runtime.beat(agent.name, run.run_id, "improve")
        back = iface.call(run, self.by, target=agent.name, status=output.status, artifact=output.artifact,
                          failed=output.failed, task=run.assignment.payload, error={"id": error["id"]})
        result = back["artifact"] if isinstance(back["artifact"], dict) else {}
        adopted = back["status"] == "accepted" and result.get("adopted")
        why = back["detail"] or result.get("reason") or result.get("outcome") or "no change proposed"
        iface.hurm.runtime.record_fix(error["id"], fix_record(self.by, back, adopted, why))
        if not adopted:                              # the Output says why nothing changed
            output.detail = f"{output.detail}; improve: {self.by} returned {back['status']}: {why}".lstrip("; ")
        run.stages.append("adopt" if adopted else "no-gain")
        return bool(adopted)


def fix_record(by: str, back: dict, adopted, why: str) -> dict:
    result = back["artifact"] if isinstance(back["artifact"], dict) else {}
    return {"by": by, "adopted": bool(adopted), "status": back["status"], "why": None if adopted else why,
            "proposal": result.get("proposal"), "version": result.get("version")}


# -- Adopt change

def adopt(hurm, proposal: Proposal, writes: list) -> dict:
    """Take one proposal through the gate. Returns what happened to it; `adopted` says whether
    governed memory changed."""
    said = {"proposal": proposal.id, "source": proposal.source, "name": proposal.name, "adopted": False}
    if proposal.source == HUMAN_SUPPORT:             # a change to what the human holds is theirs to make
        hurm.human.hold("adopt_or_rollback", {"recommendation": proposal.__dict__})
        return {**said, "outcome": "recommended", "reason": "a change to the Human support is a recommendation"}
    if proposal.source in hurm.human.protected:      # the fence: the definition of better stays where it is
        hurm.runtime.log("blocked", {"agent": proposal.by, "proposal": proposal.id, "protected": proposal.source})
        return {**said, "outcome": "refused", "reason": f"{proposal.source!r} holds the protected criteria"}
    if proposal.source not in writes:                # outside the proposer's authority: it goes to its owner
        hurm.human.hold("adopt_or_rollback", {"sent_to_owner": proposal.__dict__})
        return {**said, "outcome": "sent_to_owner", "reason": f"{proposal.by} may not write {proposal.source!r}"}
    report = hurm.runtime.final_check(proposal)      # Runtime's final check: the regression set, rerun
    if not report["passed"]:
        return {**said, "outcome": "refused", "reason": "Runtime's final check failed", "report": report}
    decision = hurm.human.ask("adopt_or_rollback", {
        "proposal": proposal.id, "by": proposal.by, "change": {"source": proposal.source, "name": proposal.name,
                                                               "text": proposal.text, "reason": proposal.reason},
        "evidence": proposal.evidence, "report": report})
    if decision.choice != "approve":                 # rejected, or nobody answered: nothing is written
        return {**said, "outcome": "not_authorized", "reason": f"{decision.choice} ({decision.how}, {decision.by})"}
    record = hurm.memory.commit(mint("reusable-change", proposal.id, decision.by),
                                proposal.source, proposal.name, proposal.text)
    hurm.runtime.log("adoptions", {**record, "proposal": proposal.id, "authorized_by": decision.by})
    return {**said, **record, "adopted": True, "outcome": "adopted", "authorized_by": decision.by}


def writeback(agent, run, status: str, artifact, verdict) -> list:
    """An accepted run's two copies: state for the next run, a log for the human. Written only to
    the sources the agent's permission package lists."""
    hurm, written = agent.interface.hurm, []
    ticket = mint("run-writeback", run.run_id, "permission package bound at Create")
    for sid in run.binding.writes:
        form = hurm.memory.sources[sid]["form"]
        if form == "state":
            text = json.dumps({"task": run.assignment.task_id, "status": status, "artifact": artifact},
                              ensure_ascii=False, sort_keys=True, default=str)
            written.append(hurm.memory.commit(ticket, sid, f"{run.assignment.task_id}.json", text))
        elif form == "log":
            lines = [f"# {run.run_id}: {status}", "",
                     f"- agent: {agent.name} ({agent.role.name})",
                     f"- task: {run.assignment.task_id}, from {run.assignment.sender}",
                     f"- model: {run.binding.model['model']} {run.binding.model['version']}, "
                     f"configuration {run.binding.config_version}, seed {run.binding.seed}",
                     f"- definitions: {json.dumps(run.binding.definitions, sort_keys=True)}",
                     f"- tool calls: {', '.join(f'{c.name} ({c.outcome})' for c in run.tool_calls) or 'none'}", ""]
            lines += [f"- {c.criterion} [{c.object}] by {c.by}: "
                      f"{'pass' if c.passed else 'abstain' if c.passed is None else 'fail'}"
                      + ("" if c.counts else " (recorded, does not count)") for c in (verdict.checks if verdict else [])]
            written.append(hurm.memory.commit(ticket, sid, f"{run.run_id}.md", "\n".join(lines) + "\n"))
    return written


def rollback(hurm, source: str, name: str, to_version: str) -> dict:
    """Put an earlier version back. A human decides, as for an adoption."""
    decision = hurm.human.ask("adopt_or_rollback", {"rollback": {"source": source, "name": name, "to": to_version}})
    if decision.choice != "approve":
        return {"rolled_back": False, "reason": f"{decision.choice} ({decision.how}, {decision.by})"}
    record = hurm.memory.rollback(mint("rollback", f"{source}/{name}", decision.by), source, name, to_version)
    hurm.runtime.log("adoptions", {**record, "rollback": True, "authorized_by": decision.by})
    return {"rolled_back": True, **record}


def check(spec: dict, agent: str, whitelist=(), tools=None) -> list:
    """What is wrong with this agent's `sate.improve` part. Empty: nothing."""
    n, by = spec.get("n"), spec.get("by")
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        return [f"{agent}.improve: n is the number of passes through the task loop, 1 or more"]
    if n == 1:
        return [f"{agent}.improve: with n = 1 the loop is off; `by` has no use"] if by else []
    if by not in whitelist:
        return [f"{agent}.improve: with n > 1 it hands its runs to an Evolver, a delegate tool on its whitelist"]
    if tools is not None and tools[by]["kind"] != "delegate":
        return [f"{agent}.improve: {by!r} is not a delegate tool"]
    return []


def build(spec: dict) -> Improve:
    return Improve(spec)
