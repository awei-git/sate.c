"""T · Evaluate: outcome, process, real effects.

Reads the `sate.evaluate` part of one agent in a project package:

    "evaluate": {"max_attempts": 3, "criteria": [
      {"id": "charged-once", "object": "effects", "by": "ledger.count", "args": {}, "expect": {"count": 1}},
      {"id": "reads-well",   "object": "outcome", "by": "ask.checker"},
      {"id": "is-true",      "object": "outcome", "by": ["ask.judge_a", "ask.judge_b"]}
    ]}

A criterion is read by a tool. An `observe` tool is an instrument: code that looks at the
candidate or at the world and reports. A `delegate` tool is a judge: an Evaluator agent that
returns accept, reject or abstain with its evidence. A judge's rejection can fail a candidate
only after the judge has been calibrated; before that its verdict is recorded and does not count.

Three objects are checked: the outcome (does the artifact meet the criteria), the process (did
the agent stay inside its scope) and the real effects (what changed outside the artifact). The
answer is one route: accept, revise or stop. The criteria are the ones fixed in the package;
a candidate cannot supply its own.
"""
from __future__ import annotations

from hurm.runtime import mismatches
from records import Candidate, Check, Verdict

OBJECTS = ("outcome", "process", "effects")
VERDICTS = {"accept": True, "reject": False, "abstain": None}


class Evaluate:
    def __init__(self, spec: dict):
        self.spec = spec

    def run(self, agent, run, candidate: Candidate, attempt: int) -> Verdict:
        hurm = agent.interface.hurm
        hurm.runtime.beat(agent.name, run.run_id, "eval")
        if candidate.blockers:                       # a blocker is returned as a blocker
            return Verdict("stop", [], [{"blocker": b} for b in candidate.blockers])
        blocked = [c.name for c in run.tool_calls if c.outcome == "blocked"]
        checks = [Check("within-scope", "process", not blocked, {"blocked_calls": blocked}, by="interface")]
        checks += [fn(agent, run, candidate) for fn in agent.role.checks]
        checks += [self._criterion(agent, run, candidate, c) for c in self.spec["criteria"]]
        failed = [c for c in checks if c.counts and c.passed is False]
        unsure = [c for c in checks if c.counts and c.passed is None]
        if not failed and unsure and "adjudication" in hurm.human.points:
            d = hurm.human.ask("adjudication", {"agent": agent.name, "task": run.assignment.task_id,
                                                "undecided": [c.criterion for c in unsure],
                                                "evidence": [c.observation for c in unsure]})
            for c in unsure if d.choice in ("accept", "reject") else []:
                c.passed, c.by = d.choice == "accept", f"{c.by}; adjudicated by {d.by}"
            failed = [c for c in checks if c.counts and c.passed is False]
            unsure = [c for c in checks if c.counts and c.passed is None]
        feedback = [{"criterion": c.criterion, "observation": c.observation} for c in failed + unsure]
        if failed:
            return Verdict("revise" if attempt < self.spec["max_attempts"] else "stop", checks, feedback)
        return Verdict("stop" if unsure else "accept", checks, feedback)

    def _criterion(self, agent, run, candidate, criterion) -> Check:
        iface, by = agent.interface, criterion["by"]
        if isinstance(by, list):
            return self._judges(agent, run, candidate, criterion)
        tool = iface.hurm.tooluse.get(by)
        if tool is not None and tool.mode == "delegate":
            verdict, evidence = self._judge(agent, run, candidate, criterion, by)
            counts = iface.contact.calibrated(tool.target)
            return Check(criterion["id"], criterion["object"], verdict,
                         {**evidence, "calibrated": counts}, counts, by)
        result = iface.call(run, by, candidate=candidate.artifact, payload=run.assignment.payload,
                            **criterion.get("args", {}))
        if "expect" in criterion:
            problems = mismatches(criterion["expect"], result)
            return Check(criterion["id"], criterion["object"], not problems, {"read": result, "problems": problems}, by=by)
        return Check(criterion["id"], criterion["object"], result.get("passed"), result, by=by)

    def _judge(self, agent, run, candidate, criterion, by) -> tuple:
        """One judge's verdict on the candidate: (True, False or None, its evidence)."""
        back = agent.interface.call(run, by, candidate=candidate.artifact, criterion=criterion["id"],
                                    task=run.assignment.payload)
        said = back["artifact"] if isinstance(back.get("artifact"), dict) else {}
        if back["status"] != "accepted" or said.get("verdict") not in VERDICTS:
            return None, {"judge": by, "verdict": "abstain", "reason": f"the judge returned {back['status']}"}
        return VERDICTS[said["verdict"]], {"judge": by, "verdict": said["verdict"], "evidence": said.get("evidence")}

    def _judges(self, agent, run, candidate, criterion) -> Check:
        """Several judges on one criterion. They count together only when every one is calibrated;
        a conflict between them is recorded and leaves the criterion undecided."""
        iface, got = agent.interface, []
        for by in criterion["by"]:
            verdict, evidence = self._judge(agent, run, candidate, criterion, by)
            target = iface.hurm.tooluse.get(by).target
            got.append({"judge": target, "family": iface.contact.family(target), "passed": verdict,
                        "verdict": evidence["verdict"], "calibrated": iface.contact.calibrated(target)})
        trace = iface.contact.compare(run.assignment.task_id, got)
        passed = None if trace.conflict else got[0]["passed"]
        return Check(criterion["id"], criterion["object"], passed,
                     {"judges": got, "conflict": trace.conflict, "correlated": trace.correlated},
                     all(j["calibrated"] for j in got), ", ".join(criterion["by"]))


def check(spec: dict, agent: str, whitelist=(), tools=None) -> list:
    """What is wrong with this agent's `sate.evaluate` part. Empty: nothing."""
    errors, seen = [], set()
    if not isinstance(spec.get("max_attempts"), int) or spec["max_attempts"] < 1:
        errors.append(f"{agent}.evaluate: max_attempts bounds the Act and Evaluate loop")
    for c in spec.get("criteria", []):
        cid = c.get("id")
        if not cid or cid in seen:
            errors.append(f"{agent}.evaluate: a criterion needs an id of its own (got {cid!r})")
        seen.add(cid)
        if c.get("object") not in OBJECTS:
            errors.append(f"{agent}.evaluate {cid!r}: object must be one of {', '.join(OBJECTS)}")
        for by in c["by"] if isinstance(c.get("by"), list) else [c.get("by")]:
            if by not in whitelist:
                errors.append(f"{agent}.evaluate {cid!r}: it is read by {by!r}, which is not on the agent's whitelist")
            elif tools is not None and tools[by]["mode"] == "act":
                errors.append(f"{agent}.evaluate {cid!r}: {by!r} is an act tool; a criterion is read, not acted")
            elif tools is not None and isinstance(c.get("by"), list) and tools[by]["mode"] != "delegate":
                errors.append(f"{agent}.evaluate {cid!r}: several readers of one criterion are judges (delegate tools)")
    return errors


def build(spec: dict) -> Evaluate:
    return Evaluate(spec)
