"""Evolver: diagnose, propose a change.

Reads one agent file whose `role` is `evolver`:

    role: evolver
    recreate: ...

It owns proposals, and nothing it proposes takes effect on its say alone. Its artifact is a
reusable change to one definition:

    {"source": "prompts", "name": "writer", "text": "<the full new text>", "reason": "...",
     "case": {<a new regression case the change must pass>}}

It is handed an error Runtime wrote down (`error` in its payload) and proposes the change that
fixes it. Its Evaluate compares the change with the pinned baseline: Runtime runs the regression
set once as things are and once with the change in place, and the change must fix the error and
break nothing. The error is fixed when its case fails as things are and passes with the change:
the case the error came from, when a regression case failed, and the case the proposal brings.
An error from a run has no case of its own, so a proposal for it brings one. A case that passes
either way shows nothing about the change. A supported change then goes through Adopt change (sate/improve.py): it is
promoted to a candidate package without asking anyone, and a human authorizes its adoption. The Evolver may add a regression case; it cannot remove or soften one, it cannot
touch the protected criteria, and a change to the Human support is a recommendation only.
"""
from __future__ import annotations

from hurm import runtime as runtimes
from records import Check, Proposal
from sate import improve
from satec import Role

NAME = "evolver"
KEYS = ()
FIELDS = ("source", "name", "text", "reason")


def gain(agent, run, candidate) -> Check:
    """Outcome: benefit, regressions and cost against the baseline, on the same case set."""
    hurm, a = agent.interface.hurm, candidate.artifact
    if not isinstance(a, dict) or any(not isinstance(a.get(k), str) or not a[k] for k in FIELDS):
        return Check("gain-over-baseline", "outcome", False, {"problem": f"a proposal gives {', '.join(FIELDS)}"}, by=NAME)
    if a["source"] == improve.HUMAN_SUPPORT:         # nothing to run: it can only be recommended
        return Check("gain-over-baseline", "outcome", True, {"recommendation": True}, by=NAME)
    if a["source"] in hurm.human.protected:          # the definition of better is not tried out by what it measures
        hurm.runtime.log("blocked", {"agent": agent.name, "proposal": run.run_id, "protected": a["source"]})
        hurm.human.freeze({"proposal": run.run_id, "by": agent.name, "source": a["source"], "name": a["name"],
                           "why": "a change to the protected criteria is the human's to make; it is not tried"})
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": f"{a['source']!r} holds the protected criteria: a change to it is a human's, and "
                                 "no case is run with it"}, by=NAME)
    if hurm.runtime.rebuild is None:
        return Check("gain-over-baseline", "outcome", None, {"problem": "a trial copy runs no comparison"}, by=NAME)
    case = a.get("case")
    if case is not None and not (isinstance(case, dict) and isinstance(case.get("id"), str)
                                 and isinstance(case.get("payload"), dict) and isinstance(case.get("expect"), dict)
                                 and "status" in case["expect"]):
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": "the case that comes with a proposal gives `id`, `payload` and an `expect` "
                                 "that names a status"}, by=NAME)
    if case is not None and hurm.runtime.case_problem(case):
        return Check("gain-over-baseline", "outcome", False, {"problem": hurm.runtime.case_problem(case)}, by=NAME)
    error = run.assignment.payload.get("error")
    error = error if isinstance(error, dict) else None
    own = [a["case"]] if isinstance(a.get("case"), dict) else []
    if own and given(hurm, error) is not None:
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": "the error brings the task a change must fix, as someone outside gave it: "
                                 "a proposal for it brings no case of its own"}, by=NAME)
    if error is not None and not own and not isinstance(error.get("case"), dict):
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": "the error came from a run, not a case: a fix brings a case that shows it"}, by=NAME)
    cases = hurm.runtime.cases() + own
    if error is not None and isinstance(error.get("case"), dict) and error["case"]["id"] not in {c["id"] for c in cases}:
        cases.append(error["case"])
    must = [c["id"] for c in own] + ([error["case"]["id"]] if error and isinstance(error.get("case"), dict) else [])
    live = hurm.runtime.replies is None
    stood = hurm.runtime.run_cases(cases, live=live)
    if runtimes.unasked(stood):                      # not failed: not asked. Nothing shows what a change would fix
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": f"cases that could not be set up as things stand: {', '.join(runtimes.unasked(stood))}"}, by=NAME)
    before = {r["id"]: r["passed"] for r in stood}
    after = {r["id"]: r["passed"] for r in hurm.runtime.run_cases(cases, {a["source"]: {a["name"]: a["text"]}}, live=live)}
    evidence = {"baseline": hurm.memory.versions(a["source"]).get(a["name"]), "cases": sorted(before),
                "baseline_passed": sum(before.values()), "candidate_passed": sum(after.values()),
                "fixed": sorted(c for c in before if after[c] and not before[c]),
                "regressions": sorted(c for c in before if before[c] and not after[c]),
                "passed_with": sorted(c for c in after if after[c])}
    evidence["must_fix"] = must
    gained = all(c in evidence["fixed"] for c in must) if must else bool(evidence["fixed"])
    return Check("gain-over-baseline", "outcome", bool(gained) and not evidence["regressions"], evidence, by=NAME)


def given(hurm, error) -> dict | None:
    """The case an error brings that the regression set does not hold: the task of an answer
    someone outside said was wrong, with what they expect of it. It comes with the change as a
    case of the proposal's own would, and joins the set when the change is adopted."""
    case = error.get("case") if isinstance(error, dict) else None
    return case if isinstance(case, dict) and hurm.runtime.known_case(case.get("id")) is None else None


def settle(agent, run, candidate, verdict):
    """An accepted proposal is taken to Adopt change. What comes back is what happened to it."""
    hurm, a = agent.interface.hurm, candidate.artifact
    evidence = next(c.observation for c in verdict.checks if c.criterion == "gain-over-baseline")
    proposal = Proposal(run.run_id, agent.name, a["source"], a["name"], a["text"], a["reason"], evidence)
    error = run.assignment.payload.get("error")
    error = error if isinstance(error, dict) else None
    case = a.get("case") if isinstance(a.get("case"), dict) else given(hurm, error)
    result = improve.adopt(hurm, proposal, run.binding.writes, case=case, error=error)
    if result["adopted"] and case is not None:
        hurm.runtime.add_case(case)
    improve.writeback(agent, run, "accepted", {"proposal": proposal.id, "outcome": result["outcome"]}, verdict)
    return {"proposal": {k: a[k] for k in FIELDS}, "evidence": evidence, **result}   # `pull_request`, when one was opened


def check(spec: dict, package: dict) -> list:
    return []


def build(spec: dict) -> Role:
    return Role(NAME, "proposals, through the adoption route",
                "an adopted version, a proposal sent to its owner, or no gain", settle, [gain])
