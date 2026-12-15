"""Adopt change: version · record · rollback. The only gate for governed writes (I-1).

Two kinds go through it (framework README, reconciliation 1):

* `reusable-change` from Improve: proposer authority -> fence -> Runtime final check ->
  human authorization -> write -> read-back -> refresh input (P2 §Step 4, four steps);
* `run-writeback` at Deliver: machine-readable state + human-readable log, approved by a human,
  either at the judgment point or under the permission package bound at Create (the rubber-stamp approver story in the pre-publication Part 3 draft, not in the published text).
"""

from __future__ import annotations

import json

from .engine.hurm.memory import mint_ticket
from .engine.records import FenceViolation, Proposal


class AdoptGate:
    def __init__(self, system):
        self.sys = system
        self.records: list = []

    # ------------------------------------------------------------------ reusable change

    def adopt(self, proposal: Proposal, ctx) -> dict | None:
        s, emit = self.sys, ctx.agent.emit
        proposer = s.agents[proposal.proposer]
        emit("E", f"Adopt change for {proposal.proposal_id}: {proposal.target}/{proposal.key} "
                  f"{proposal.baseline['version']} -> candidate (proposed by {proposer.id})")
        # authority: the target must be inside the proposer's write scope, and not protected
        scope = set(proposer.iface.bind()["memory_write"])
        if proposal.target == "hurm.human" or proposal.target.startswith("human"):
            emit("E", "change to the Human support: recommendation only (I-14); sent to owner")
            self._record(proposal, "recommended", None)
            return None
        if proposal.target in s.project.protected or proposal.key in s.project.protected:
            self._record(proposal, "refused: fence", None)
            raise FenceViolation(f"{proposal.target}/{proposal.key} is protected (I-2)")
        if proposal.target not in scope:
            emit("E", f"{proposal.target} is outside {proposer.id}'s authority; sent to its owner")
            self._record(proposal, "sent to owner", None)
            return None
        # the cases a proposal adds are a second governed write: same checks, before any write
        if proposal.additions:
            law = s.caselaw_source
            if law in s.project.protected:
                self._record(proposal, "refused: fence", None)
                raise FenceViolation(f"{law} is protected (I-2)")
            if not law or s.memory.sources.get(law, {}).get("write") != "adopt_change":
                emit("E", f"no writable case-law source ({law or 'none configured'}): the added "
                          "cases cannot be recorded; nothing adopted")
                self._record(proposal, "refused: case law cannot be recorded", None)
                return None
            if law not in scope:
                emit("E", f"{law} is outside {proposer.id}'s authority; sent to its owner")
                self._record(proposal, "sent to owner", None)
                return None
        # 1. Improve proposed.  2. Runtime performs the final check and produces a report.
        report = s.runtime.final_check(proposal, s.memory, s.seed_source, s.caselaw_source,
                                       s.trial)
        s.emit(f"[R] final check: fixed cases {report['fixed_cases']}, proposed "
                  f"{len(proposal.additions)}; gains {report['gains'] or '-'}; regressions "
                  f"{report['regressions'] or '-'}; token delta {report['token_delta']:+d}; "
                  f"recommend {report['recommend']}")
        for r in report["rows"]:
            s.emit(f"[R]   {r['set']:8} {r['case']:28} baseline {'pass' if r['baseline'] else 'FAIL'}"
                      f"  candidate {'pass' if r['candidate'] else 'FAIL'}")
        if report["recommend"] != "adopt":
            self._record(proposal, "rejected by final check", report)
            return None
        # 3. The human reads the report and gives final authorization.
        d = s.human.authorize(f"adopt {proposal.key}", {"proposal": proposal.__dict__,
                                                         "report": report})
        modified_by = None
        if d.choice == "modify" and (d.modified or {}).get("params"):
            # P2 §Step 3: the human "may accept, reject, or modify the write". A modified
            # change is a different change: Runtime checks it again before it is written.
            proposal.candidate = {"params": dict(d.modified["params"])}
            report = s.runtime.final_check(proposal, s.memory, s.seed_source, s.caselaw_source,
                                           s.trial)
            s.emit(f"[R] final check of the version {d.authority} modified: gains "
                   f"{report['gains'] or '-'}; regressions {report['regressions'] or '-'}; "
                   f"recommend {report['recommend']}")
            if report["regressions"]:
                self._record(proposal, "modified version rejected by final check", report)
                return None
            modified_by = d.authority
        elif d.choice != "approve":
            self._record(proposal, f"human: {d.choice}", report)
            return None
        # 4. Only then may the change be written back: version, record, rollback path.
        ticket = mint_ticket(proposal.proposal_id, proposal.kind, d.authority)
        rec = json.dumps({"rationale": proposal.rationale, "final_check": report["proposal"],
                          "comparison": proposal.comparison.get("summary"),
                          **({"modified_by": modified_by} if modified_by else {}),
                          **({"origin": proposal.origin} if proposal.origin else {})})
        adopted = s.memory.commit_definition(ticket, proposal.target, proposal.key,
                                             proposal.candidate["params"], rec)
        if adopted["params"] != proposal.candidate["params"]:
            raise FenceViolation("read-back after adoption disagrees with the proposal (I-13)")
        for case in proposal.additions:
            law = s.memory.read_state(s.caselaw_source, "cases", default={"cases": []})
            law["cases"].append(case)
            got = s.memory.commit_state(ticket, s.caselaw_source, "cases", law)
            assert any(c["id"] == case["id"] for c in got["cases"])
        emit("E", f"adopted {proposal.key}@{adopted['version']} (rollback to "
                  f"{proposal.baseline['version']} kept); case law +{len(proposal.additions)}; "
                  f"authorized by {d.authority}")
        self._record(proposal, "adopted, as modified by " + modified_by if modified_by
                     else "adopted", report, adopted["version"])
        return adopted

    def rollback(self, name: str, to_version: str, authority: str) -> dict:
        """Roll a definition back. Called by a human (CLI `rollback`), never by an agent."""
        if "adopt_rollback" not in self.sys.human.authorities.get(authority, set()):
            raise PermissionError(f"{authority} does not hold adopt_rollback")
        ticket = mint_ticket(f"rollback-{name}-{to_version}", "rollback", authority)
        return self.sys.memory.rollback_definition(ticket, "definitions", name, to_version)

    def _record(self, proposal, outcome, report, version=None):
        self.records.append({"proposal": proposal.proposal_id, "key": proposal.key,
                             "outcome": outcome, "version": version,
                             "regressions": (report or {}).get("regressions")})

    # ------------------------------------------------------------------ run write-back

    def writeback(self, agent, ctx, out):
        s = self.sys
        scope = set(ctx.record.memory_write)
        if not scope & {"restore-point", "run-log"}:
            agent.emit("D", "write-back: no state or log source in this agent's write scope; "
                            "nothing to write, nothing to approve")
            return
        package = {str(x).split(":")[0].strip()
                   for x in s.project.hurm["human"].get("permission_package") or []}
        approval = s.project.raw["output"]["writeback"]["approval"]
        changed = {}
        if "run-writeback" in package:
            authority, how = approval, "permission package bound at Create"
        else:
            d = s.human.authorize("writeback", {"agent": agent.id, "run": ctx.run_id,
                                                "status": out.status})
            if d.choice == "modify":
                # the human "may accept, reject, or modify the write and issue the next
                # instruction" (P2 §Step 3): a corrected status and an instruction for the
                # next Create are the two things a human may change here
                changed = {k: v for k, v in (d.modified or {}).items()
                           if k in ("status", "instruction")}
            elif d.choice != "approve":
                agent.emit("D", f"write-back rejected by {d.authority}; nothing written")
                return
            authority, how = d.authority, "judgment point" + (", modified" if changed else "")
        ticket = mint_ticket(f"wb-{ctx.run_id}", "run-writeback", authority)
        written = []
        if "restore-point" in scope:
            # owed work: a run that did not deliver leaves its task owed; delivering a goal
            # settles what was owed for that goal and nothing else
            prev = (s.memory.read_state("restore-point", agent.id) or {}).get("owed") or []
            owed = [o for o in prev if o.get("goal") != ctx.assignment.goal]
            if out.status != "delivered":
                owed.append({"task": ctx.assignment.task_id, "status": out.status,
                             "goal": ctx.assignment.goal})
            state = {"last_run": ctx.run_id, "task": ctx.assignment.task_id,
                     "status": out.status, "definitions": ctx.record.definitions,
                     "evidence": out.evidence.as_dict(), "owed": owed,
                     "written_at": s.runtime.clock()}
            if isinstance(out.artifact, dict) and out.artifact.get("sha"):
                state["artifact"] = {"path": out.artifact.get("path"), "sha": out.artifact["sha"]}
            if ctx.scratch.get("hibernate"):
                state["hibernated"] = ctx.scratch["hibernate"]
            if changed:
                state["human_modified"] = dict(changed, by=authority)
                if "status" in changed:
                    state["status"] = changed["status"]
                if "instruction" in changed:
                    state["instruction"] = changed["instruction"]
            got = s.memory.commit_state(ticket, "restore-point", agent.id, state)
            assert got["last_run"] == ctx.run_id                      # read-back
            written.append("state")
        if "run-log" in scope:
            text = render_log(agent, ctx, out)
            if changed:
                text += f"\n## Modified at write-back by {authority}\n\n" + "".join(
                    f"- {k}: {v}\n" for k, v in changed.items())
            s.memory.commit_log(ticket, "run-log", ctx.run_id, text)
            written.append("log")
        agent.emit("D", f"write-back ({' + '.join(written) or 'nothing in scope'}) through "
                        f"Adopt change, approved by {authority} ({how})")


def render_log(agent, ctx, out) -> str:
    """The human-readable copy: what changed, the evidence, the relevant versions."""
    r, pr = ctx.record, out.evidence
    lines = [f"# {r.run_id} · {agent.id} ({r.role})", "",
             f"- task: {ctx.assignment.task_id} from {ctx.assignment.from_agent}",
             f"- status: **{out.status}**",
             f"- model: {pr.bound_model}; config {r.config_version}; seed {r.seed}; "
             f"temperature {r.temperature:g}",
             f"- definitions: {json.dumps(r.definitions)}",
             f"- input fingerprint: {r.input_fingerprint}", "", "## Evidence (stamped by the interface)",
             "", "```json", json.dumps(pr.as_dict(), indent=2, default=str), "```", ""]
    if out.verdict:
        lines += ["## Eval", ""]
        for c in out.verdict.checks:
            mark = {True: "pass", False: "FAIL", None: "abstain"}[c.passed]
            lines.append(f"- {c.criterion} ({c.check}) {mark}: {c.observation}")
        lines.append("")
    art = out.artifact
    if isinstance(art, dict) and art.get("text"):
        lines += ["## Artifact", "", art["text"], ""]
    return "\n".join(lines)
