"""Evaluator: inspect, test, form a verdict.

Reads one agent file whose `role` is `evaluator`:

    role: evaluator
    calibration: {references: {source: references, name: judged}, min_agreement: 0.8}
    recreate: ...

It owns a judgment and nothing else. It has no act tool and writes no definition, so it cannot
change the candidate it judges: the evidence has to carry the judgment. Its artifact is

    {"verdict": "accept" | "reject" | "abstain", "evidence": [...]}

and a rejection and an abstention are both valid results.

Its verdict can fail somebody's candidate only after calibration: Runtime runs it on cases a
human has already judged and counts how often it agrees. The references stay out of its own
reads. With `calibration: null` it is never calibrated, and its verdicts are recorded and do
not count.
"""
from __future__ import annotations

from records import Check, fingerprint
from sate import improve
from satec import Role

NAME = "evaluator"
KEYS = ("calibration",)
VERDICTS = ("accept", "reject", "abstain")


def supported(agent, run, candidate) -> Check:
    """Outcome: the judgment is one of the three verdicts, and a verdict that is not an
    abstention rests on evidence."""
    a = candidate.artifact if isinstance(candidate.artifact, dict) else {}
    verdict, evidence = a.get("verdict"), a.get("evidence")
    ok = verdict in VERDICTS and (verdict == "abstain" or (isinstance(evidence, list) and len(evidence) > 0))
    return Check("judgment-supported", "outcome", ok,
                 {"verdict": verdict, "evidence_items": len(evidence) if isinstance(evidence, list) else 0}, by=NAME)


def settle(agent, run, candidate, verdict):
    improve.writeback(agent, run, "accepted", candidate.artifact, verdict)       # the evaluation record
    return candidate.artifact


def calibrate(agent) -> dict:
    """Run the judge on references a human already judged and record how often it agrees. The
    record holds for the model as Runtime serves it (its id, version and effort, not only the name
    the agent gives it), the version of every definition the judge reads (its prompt and the rubric
    among them) and the references it was measured with. Whether the agreement is enough is read
    against the package's threshold as it is now."""
    hurm, spec = agent.interface.hurm, agent.role.extras["calibration"]
    if not spec:
        return {"judge": agent.name, "calibrated": False, "reason": "no calibration in the package"}
    ref, live = spec["references"], hurm.runtime.replies is None
    references = hurm.memory.read_json(ref["source"], ref["name"])
    reads = {sid: texts for sid, texts in hurm.memory.definitions().items() if sid in agent.interface.reads}
    served = hurm.runtime.models.get(agent.recreate.spec["model"])
    stamp = fingerprint([agent.recreate.spec, served, reads, references, live])
    for record in reversed(hurm.runtime.logged("calibrations")):
        if record["judge"] == agent.name and record["stamp"] == stamp:
            return {**record, "min_agreement": spec["min_agreement"],
                    "calibrated": record["agreement"] >= spec["min_agreement"]}
    if hurm.runtime.rebuild is None:
        return {"judge": agent.name, "calibrated": False, "reason": "a trial copy does not calibrate"}
    cases = [{"id": r["id"], "payload": r["payload"], "to": agent.name,
              "expect": {"status": "accepted", "artifact": {"verdict": r["human"]}}} for r in references]
    results = hurm.runtime.run_cases(cases, live=live)     # live: the judge that will be used is the one measured
    agreement = sum(r["passed"] for r in results) / len(results) if results else 0.0
    record = {"judge": agent.name, "stamp": stamp, "live": live, "n": len(results), "agreement": agreement,
              "min_agreement": spec["min_agreement"], "calibrated": agreement >= spec["min_agreement"]}
    hurm.runtime.log("calibrations", record)
    return record


def check(spec: dict, package: dict) -> list:
    errors, name = [], spec["name"]
    tools = {t["name"]: t for t in package["hurm"]["tooluse"]["tools"]}
    sources = {s["id"]: s for s in package["hurm"]["memory"]["sources"]}
    rc = spec["sate"]["recreate"]
    if any(tools[n]["kind"] == "write_file" for n in rc.get("tools", []) if n in tools):
        errors.append(f"{name}: an evaluator has no act tool; it reads the candidate and cannot change it")
    if any(sources[s]["form"] == "definitions" for s in rc.get("writes", []) if s in sources):
        errors.append(f"{name}: an evaluator writes its evaluation record and nothing else")
    if "calibration" not in spec:
        errors.append(f"{name}: an evaluator declares `calibration` (null: its verdicts never count)")
    elif spec["calibration"] is not None:
        c = spec["calibration"]
        ref = c.get("references") if isinstance(c, dict) else None
        if not isinstance(ref, dict) or ref.get("source") not in sources:
            errors.append(f"{name}: calibration.references names a memory source and a name in it")
        elif ref["source"] in rc.get("reads", []):
            errors.append(f"{name}: the references it is calibrated on must not be in its own reads")
        if not isinstance(c, dict) or not isinstance(c.get("min_agreement"), (int, float)) or not 0 < c["min_agreement"] <= 1:
            errors.append(f"{name}: calibration.min_agreement is a share between 0 and 1")
    return errors


def build(spec: dict) -> Role:
    return Role(NAME, "a judgment", "a verdict, a sound rejection, or an abstention", settle,
                [supported], {"calibration": spec["calibration"]})
