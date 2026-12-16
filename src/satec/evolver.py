"""Evolver: diagnose, propose a change.

Reads one agent file whose `role` is `evolver`:

    role: evolver
    recreate: ...

It owns proposals, and nothing it proposes takes effect on its say alone. Its artifact is a
reusable change to one definition:

    {"source": "prompts", "name": "writer", "text": "<the full new text>", "reason": "...",
     "case": {<a new regression case the change must pass>}}

Its Evaluate compares the change with the pinned baseline: Runtime runs the regression set once
as things are and once with the change in place, and the change must fix something and break
nothing. A proposal that brings a case must fix that case: it fails as things are and passes with
the change; a case that passes either way shows nothing about the change. A supported change then goes through Adopt change (sate/improve.py), where a human
authorizes it. The Evolver may add a regression case; it cannot remove or soften one, it cannot
touch the protected criteria, and a change to the Human support is a recommendation only.
"""
from __future__ import annotations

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
    if hurm.runtime.rebuild is None:
        return Check("gain-over-baseline", "outcome", None, {"problem": "a trial copy runs no comparison"}, by=NAME)
    case = a.get("case")
    if case is not None and not (isinstance(case, dict) and isinstance(case.get("id"), str)
                                 and isinstance(case.get("payload"), dict) and isinstance(case.get("expect"), dict)):
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": "the case that comes with a proposal gives `id`, `payload` and `expect`"}, by=NAME)
    cases = hurm.runtime.cases() + ([a["case"]] if isinstance(a.get("case"), dict) else [])
    live = hurm.runtime.replies is None
    before = {r["id"]: r["passed"] for r in hurm.runtime.run_cases(cases, live=live)}
    after = {r["id"]: r["passed"] for r in hurm.runtime.run_cases(cases, {a["source"]: {a["name"]: a["text"]}}, live=live)}
    evidence = {"baseline": hurm.memory.versions(a["source"]).get(a["name"]), "cases": sorted(before),
                "baseline_passed": sum(before.values()), "candidate_passed": sum(after.values()),
                "fixed": sorted(c for c in before if after[c] and not before[c]),
                "regressions": sorted(c for c in before if before[c] and not after[c])}
    own = a["case"]["id"] if isinstance(a.get("case"), dict) else None
    evidence["own_case_fixed"] = None if own is None else own in evidence["fixed"]
    gained = evidence["own_case_fixed"] if own is not None else bool(evidence["fixed"])
    return Check("gain-over-baseline", "outcome", bool(gained) and not evidence["regressions"], evidence, by=NAME)


def settle(agent, run, candidate, verdict):
    """An accepted proposal is taken to Adopt change. What comes back is what happened to it."""
    hurm, a = agent.interface.hurm, candidate.artifact
    evidence = next(c.observation for c in verdict.checks if c.criterion == "gain-over-baseline")
    proposal = Proposal(run.run_id, agent.name, a["source"], a["name"], a["text"], a["reason"], evidence)
    result = improve.adopt(hurm, proposal, run.binding.writes)
    if result["adopted"] and isinstance(a.get("case"), dict):
        hurm.runtime.add_case(a["case"])
    improve.writeback(agent, run, "accepted", {"proposal": proposal.id, "outcome": result["outcome"]}, verdict)
    return {"proposal": {k: a[k] for k in FIELDS}, "evidence": evidence, **result}


def check(spec: dict, package: dict) -> list:
    return []


def build(spec: dict) -> Role:
    return Role(NAME, "proposals, through the adoption route",
                "an adopted version, a proposal sent to its owner, or no gain", settle, [gain])
