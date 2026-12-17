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
either way shows nothing about the change. In a copy of the system (a regression case
run for the Evolver itself) nothing is compared or adopted: a proposal of the right form is
what it hands in. A supported change then goes through Adopt change (sate/improve.py), where a human
authorizes it. The Evolver may add a regression case; it cannot remove or soften one, it cannot
touch the protected criteria, and a change to the Human support is a recommendation only.
"""
from __future__ import annotations

from records import Check, Proposal
from sate import improve
from satec import Role

NAME = "evolver"
KEYS = ()
FIELDS = improve.FIELDS


def gain(agent, run, candidate) -> Check:
    """Outcome: benefit, regressions and cost against the baseline, on the same case set."""
    error = run.assignment.payload.get("error")
    return improve.compare(agent.interface.hurm, candidate.artifact, error if isinstance(error, dict) else None, NAME)


def settle(agent, run, candidate, verdict):
    """An accepted proposal is taken to Adopt change. What comes back is what happened to it."""
    hurm, a = agent.interface.hurm, candidate.artifact
    evidence = next(c.observation for c in verdict.checks if c.criterion == "gain-over-baseline")
    if hurm.human.package_dir is None:
        return {"proposal": {k: a[k] for k in FIELDS}, "adopted": False, "outcome": "handed in, in a copy"}
    proposal = Proposal(run.run_id, agent.name, a["source"], a["name"], a["text"], a["reason"], evidence)
    error = run.assignment.payload.get("error")
    error = error if isinstance(error, dict) else None
    case = a.get("case") if isinstance(a.get("case"), dict) else None
    if case and error and isinstance(error.get("case"), dict) and case.get("id") == error["case"]["id"]:
        case = None                                  # the error's own case: it is in the set already
    result = improve.adopt(hurm, proposal, run.binding.writes, case=case, error=error)
    if result["adopted"] and case:
        hurm.runtime.add_case(case)
    improve.writeback(agent, run, "accepted", {"proposal": proposal.id, "outcome": result["outcome"]}, verdict)
    return {"proposal": {k: a[k] for k in FIELDS}, "evidence": evidence, **result}   # `pull_request`, when one was opened


def check(spec: dict, package: dict) -> list:
    return []


def build(spec: dict) -> Role:
    return Role(NAME, "proposals, through the adoption route",
                "an adopted version, a proposal sent to its owner, or no gain", settle, [gain])
