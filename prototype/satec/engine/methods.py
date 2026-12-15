"""Stage methods: what Act, Eval and Improve *mean* for a binding.

The core (satec/engine/core.py) decides when each stage runs, what may stop it, and where its output
goes. A binding file names one method per stage (`stages.act.method`, ...); the role supplies the
default. The methods below follow the role table of P2 ("The four roles through SATE.C"):

| role         | act         | eval             | improve         |
|--------------|-------------|------------------|-----------------|
| worker       | produce     | check_criteria   | none            |
| orchestrator | coordinate  | check_combined   | delegate_target |
| evaluator    | judge       | check_judgment   | none            |
| evolver      | propose     | compare_baseline | none            |

A method never writes governed memory and never stamps evidence; it calls tools through the
agent's interface and returns a Candidate (Act), a Verdict (Eval) or a Proposal (Improve).
"""

from __future__ import annotations

from pathlib import Path

from ..provider import ModelRequest
from .records import Candidate, CheckResult, Proposal, Verdict

# ---------------------------------------------------------------------- shared: criteria tests


def _observe(result: dict) -> str:
    keep = {k: v for k, v in result.items() if k != "passed" and v not in (None, [], {}, "")}
    parts = []
    for k, v in keep.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            v = "; ".join(x.get("why", str(x)) for x in v)
        parts.append(f"{k}={v}")
    return ", ".join(parts)


def run_criteria(ctx, criteria: list, subs: dict, call=None) -> list:
    """Run each criterion's machine test with this agent's instruments.

    No test, no instrument, or missing evidence -> abstain, with the reason (uncertainty is
    explicit; P2 §Evaluator, framework/core.md §3.3)."""
    call = call or (lambda tool, **kw: ctx.iface.call(ctx.run_id, tool, **kw))
    whitelist = ctx.iface.whitelist if ctx is not None else None
    results = []
    for c in criteria:
        test = c.get("test")
        if not test:
            results.append(CheckResult(c["id"], c["check"], None, "no machine test; human review"))
            continue
        tool = test["tool"]
        if whitelist is not None and tool not in whitelist:
            results.append(CheckResult(c["id"], c["check"], None,
                                       f"no instrument: {tool} is not bound to this agent"))
            continue
        args, missing = {}, []
        for k, v in (test.get("args") or {}).items():
            if isinstance(v, str) and v.startswith("$"):
                if v[1:] not in subs:
                    missing.append(v)
                    continue
                v = subs[v[1:]]
            args[k] = v
        if missing:
            results.append(CheckResult(c["id"], c["check"], None, f"missing evidence {missing}"))
            continue
        res = call(tool, **args)
        results.append(CheckResult(c["id"], c["check"], bool(res["passed"]), _observe(res),
                                   {"instrument": tool, "result": res}))
    return results


def feedback_from(results: list) -> list:
    return [{"criterion": r.criterion, "instrument": r.evidence.get("instrument"),
             "why": r.observation, "detail": r.evidence.get("result", {})}
            for r in results if r.passed is False]


def route_for(results: list) -> str:
    return "revise" if any(r.passed is False for r in results) else "accept"


def _show(results):
    return " ".join(f"{r.criterion}:{ {True: 'pass', False: 'FAIL', None: 'abstain'}[r.passed]}"
                    for r in results)


# ====================================================================== Worker


def produce(ctx) -> Candidate:
    """Act for a Worker: plan against the bound criteria, read, draft, write, read back."""
    rec, b = ctx.record, ctx.agent.binding["stages"]["act"]
    plan = {"criteria": [c["id"] for c in rec.criteria],
            "steps": ["list corpus", "read documents", "draft cited bullets",
                      "write brief.md", "read back"]}
    ctx.emit("A", f"plan (attempt {ctx.attempt}): criteria {', '.join(plan['criteria'])} fixed "
                  "before results; " + " -> ".join(plan["steps"]))
    listed = ctx.iface.call(ctx.run_id, "corpus.list")["docs"]
    docs, replans = {}, []
    for d in listed:
        try:
            docs[d["id"]] = ctx.iface.call(ctx.run_id, "corpus.read", doc=d["id"])["lines"]
        except FileNotFoundError as e:
            # P1 §Action: "replan only when reality contradicts the plan". The plan said to
            # read every listed document; this one is gone. The plan changes, with the reason.
            replans.append({"step": "read documents", "expected": f"{d['id']} is readable",
                            "observed": str(e), "change": f"continue without {d['id']}"})
            ctx.emit("A", f"replan: the plan expected {d['id']} to be readable and it is not "
                          f"({e}); continuing without it")
    if replans:
        plan["replans"] = replans
    if not docs:
        return Candidate(None, "blocker", ["no readable document in the corpus"],
                         notes={"plan": plan})
    name = b["definitions"][0]
    definition = rec.definitions[name]
    feedback = list(ctx.assignment.payload.get("feedback") or []) + list(ctx.feedback)
    resp = ctx.sys.infer(ctx, ModelRequest(
        task=b["task"], instructions=ctx.assignment.goal,
        inputs={"goal": ctx.assignment.goal, "documents": docs, "params": definition["params"],
                "feedback": [f["detail"] for f in feedback]},
        response_schema={"bullets": ["- <claim> [doc:line]"], "tool_requests": []}))
    denied = ctx.scratch.setdefault("denied", set())
    for req in resp.content.get("tool_requests") or []:
        if req["tool"] in denied:
            continue
        if ctx.sys.runtime.budget.narrowed and not req["required"]:
            continue                                   # a narrowed plan asks for nothing optional
        got = ctx.iface.request_tool(ctx.run_id, req["tool"], req["args"], req["reason"],
                                     req["required"])
        if got is None:
            denied.add(req["tool"])
    text = "\n".join(resp.content["bullets"]) + "\n"
    w = ctx.iface.call(ctx.run_id, "workspace.write", name="brief.md", text=text)
    ctx.emit("A", f"drafted {len(resp.content['bullets'])} bullets from {len(docs)} documents with "
                  f"{name}@{definition['version']} {definition['params']}; wrote brief.md, "
                  "read-back matches")
    return Candidate({"path": w["path"], "sha": w["sha"], "text": text,
                      "definition": f"{name}@{definition['version']}"}, notes={"plan": plan})


def check_criteria(ctx, cand: Candidate) -> Verdict:
    """Eval for a Worker: requirements, process and actual effects, with its own instruments."""
    rec = ctx.record
    subs = {"candidate": cand.artifact["path"],
            "workspace": str(Path(cand.artifact["path"]).parent),
            "before": (rec.world_snapshot.get("corpus.fingerprint") or {}).get("files"),
            "tool_calls": [c.__dict__ for c in ctx.iface.calls_for(ctx.run_id)],
            "whitelist": rec.whitelist}
    if subs["before"] is None:
        del subs["before"]
    results = run_criteria(ctx, rec.criteria, subs)
    reg = ctx.agent.binding["stages"]["eval"].get("regression")
    if reg:
        results.append(regression_check(ctx, reg))
    route = route_for(results)
    ctx.emit("T", f"self-check {_show(results)} -> {route}")
    return Verdict(route, results, feedback_from(results))


def regression_check(ctx, reg: dict) -> CheckResult:
    """P2 §Regression testing belongs to Runtime: on every run Runtime retrieves the fixed set
    and runs it with the definitions bound at Create; Eval decides whether the results stay
    within the permitted range. The agent under test does not choose the cases (I-7)."""
    s, rec = ctx.sys, ctx.record
    if ctx.scratch.get("regression") is None:          # once per run, not once per attempt
        params = rec.definitions[reg["definition"]]["params"]
        cases = s.runtime.select_cases(s.memory, s.seed_source, s.caselaw_source)
        ctx.scratch["regression"] = s.runtime.run_cases(cases, params, s.trial)
    rows = ctx.scratch["regression"]
    failed = [r["case"] for r in rows if not r["passed"]]
    limit = int(reg.get("max_failures", 0))
    ok = len(failed) <= limit
    ctx.emit("R", f"regression (selected and run by Runtime): {len(rows) - len(failed)}/{len(rows)} "
                  f"fixed cases pass with {reg['definition']}@"
                  f"{rec.definitions[reg['definition']]['version']}; permitted failures {limit}")
    return CheckResult("REG", "process", ok,
                       f"failed {failed or 'none'} of {[r['case'] for r in rows]}",
                       {"instrument": "runtime.regression", "result": {"passed": ok, "rows": rows}})


# ====================================================================== Evaluator


def judge(ctx) -> Candidate:
    """Act for an Evaluator: inspect, test, form a verdict. Read-only on the candidate."""
    p, rec = ctx.assignment.payload, ctx.record
    seen = ctx.iface.call(ctx.run_id, "workspace.read", path=p["candidate"]["path"])
    if seen["sha"] != p["candidate"]["sha"]:
        return Candidate(None, "blocker", ["candidate changed after handoff"])
    subs = {"candidate": p["candidate"]["path"],
            "workspace": str(Path(p["candidate"]["path"]).parent),
            "tool_calls": p["evidence"]["tool_calls"],      # the producer's stamped evidence
            "whitelist": p["scope"]["whitelist"]}
    if p.get("before") is not None:
        subs["before"] = p["before"]
    results = run_criteria(ctx, rec.criteria, subs)
    if any(r.passed is False for r in results):
        verdict = "reject"
    elif any(r.passed is None for r in results):
        verdict = "abstain"
    else:
        verdict = "pass"
    ctx.emit("A", f"inspected {Path(p['candidate']['path']).name} (sha {seen['sha']}); tested "
                  f"{_show(results)}; verdict {verdict.upper()}"
                  + (f" (veto: {'granted' if rec.veto.get('granted') else 'not granted'}, "
                     f"calibration {rec.veto.get('agreement')})" if rec.veto else ""))
    return Candidate({"verdict": verdict,
                      "checks": {r.criterion: {True: "pass", False: "fail", None: "abstain"}[r.passed]
                                 for r in results},
                      "evidence": {r.criterion: {"observation": r.observation, **r.evidence}
                                   for r in results},
                      "failures": feedback_from(results),
                      "veto": rec.veto},
                     notes={"results": results})


def check_judgment(ctx, cand: Candidate) -> Verdict:
    """Eval for an Evaluator: the evidence supports the verdict; uncertainty is explicit."""
    art, rec = cand.artifact, ctx.record
    bound = {c["id"] for c in rec.criteria}
    j1 = all(v == "abstain" or art["evidence"][k].get("result") for k, v in art["checks"].items())
    j2 = set(art["checks"]) == bound
    j3 = all(art["evidence"][k]["observation"] for k, v in art["checks"].items() if v == "abstain")
    checks = [CheckResult("J1", "outcome", j1, "every decided line cites its instrument result"),
              CheckResult("J2", "process", j2, "judged against the criteria bound at Create"),
              CheckResult("J3", "outcome", j3, "every abstention states why")]
    route = "accept" if all(c.passed for c in checks) else "revise"
    ctx.emit("T", f"judgment check {_show(checks)} -> {route}")
    return Verdict(route, checks, [] if route == "accept" else
                   [{"criterion": c.criterion, "instrument": None, "why": c.observation,
                     "detail": {}} for c in checks if not c.passed])


def review_peer(ctx) -> Candidate:
    """Act for a Worker asked to review a peer's artifact (peer-led assembly): the same
    inspection an Evaluator makes, by a peer that holds no veto."""
    return judge(ctx)


# ====================================================================== Orchestrator


def candidate_payload(s, receipt, out, before=None) -> dict:
    """What travels to whoever judges a returned artifact: the artifact's identity, its
    producer, the producer's stamped evidence and the scope the producer was bound to."""
    producer = s.agents[receipt.owner]
    return {"candidate": {"path": out.artifact["path"], "sha": out.artifact["sha"]},
            "producer": producer.id, "evidence": out.evidence.as_dict(),
            "scope": {"whitelist": producer.iface.bind()["whitelist"]},
            "before": before, "depends_on": receipt.task_id}


def coordinate(ctx) -> Candidate:
    """Act for an Orchestrator: plan -> assign -> collect -> combine."""
    s, rec, b = ctx.sys, ctx.record, ctx.agent.binding["stages"]["act"]
    route = b["route"]
    crit = [c["id"] for c in rec.criteria]
    ctx.emit("A", f"plan (attempt {ctx.attempt}): task -> {route['task']}, candidate -> "
                  f"{route['candidate']}, combine; criteria {', '.join(crit)}")
    prev = ctx.scratch.get("last_task")
    before = (rec.world_snapshot.get("corpus.fingerprint") or {}).get("files")
    fan = int(b.get("fan_out", 1))
    if fan > 1:
        # Bounded fan-out (P2 §Orchestrator): the same task goes to several members of the
        # pool at once; each return is judged; the first one the judge passes is kept.
        task = {"to": route["task"], "kind": "task", "payload": {"feedback": ctx.feedback},
                "criteria": crit, "supersedes": prev}
        made = [(r, o) for r, o in s.contact.assign_many(ctx, [dict(task) for _ in range(fan)])
                if r.admission_confirmed and o is not None and o.artifact is not None
                and o.status not in ("blocked", "no_output")]
        if not made:
            return Candidate(None, "blocker", [f"no usable return from {fan} assignments to "
                                               f"{route['task']}"])
        judged = s.contact.assign_many(ctx, [
            {"to": route["candidate"], "kind": "candidate", "criteria": crit,
             "payload": candidate_payload(s, r, o, before)} for r, o in made])
        verdicts = [(o.artifact or {}).get("verdict") if o else None for _, o in judged]
        keep = verdicts.index("pass") if "pass" in verdicts else 0
        ctx.emit("A", "fan-out: " + ", ".join(
            f"{r.task_id} by {r.owner} -> {v or 'no verdict'}" for (r, _), v in zip(made, verdicts))
            + f"; kept {made[keep][0].task_id}")
        (r1, out1), (r2, out2) = made[keep], judged[keep]
        ctx.scratch["last_task"] = r1.task_id
    else:
        r1, out1 = s.contact.assign(ctx, route["task"], "task", {"feedback": ctx.feedback}, crit,
                                    supersedes=prev)
        if not r1.admission_confirmed or out1 is None:
            return Candidate(None, "blocker", [f"task not assigned: {r1.note or 'no return'}"])
        ctx.scratch["last_task"] = r1.task_id
        if out1.status in ("blocked", "no_output") or out1.artifact is None:
            why = "; ".join((out1.artifact or {}).get("blockers") or [])
            return Candidate(None, "blocker", [f"{route['task']} returned {out1.status}"
                                               + (f": {why}" if why else "")])
        r2, out2 = s.contact.assign(ctx, route["candidate"], "candidate",
                                    candidate_payload(s, r1, out1, before), crit)
    writer = s.agents[r1.owner]
    payload = candidate_payload(s, r1, out1, before)
    if (not r2.admission_confirmed or out2 is None or out2.artifact is None
            or "verdict" not in out2.artifact):
        why = "; ".join(((out2.artifact if out2 else None) or {}).get("blockers") or [])
        # the unjudged work travels with the blocker (Output keeps it as `partial`)
        return Candidate(out1.artifact, "blocker", [f"no verdict from {route['candidate']}"
                                                    + (f": {why}" if why else "")])
    verdict = out2.artifact
    fam = s.project.hurm["runtime"]["model"].get("family", "")

    def rerun():
        _, again = s.contact.assign(ctx, route["candidate"], "candidate", payload, crit)
        return (again.artifact or {}).get("checks", {}) if again else {}

    cmp = s.contact.compare(r1.task_id, [
        {"agent": writer.id, "family": fam, "checks": out1.evidence.eval_result["checks"]},
        {"agent": r2.owner, "family": fam, "checks": verdict["checks"]}], rerun=rerun)
    for t in cmp["conflicts"]:
        if verdict["veto"].get("granted"):
            t.resolution = f"{route['candidate']} veto (calibrated {verdict['veto']['agreement']})"
        else:
            d = s.human.adjudicate(t.__dict__)
            t.resolution = f"human {d.authority}: {d.choice}"
        ctx.emit("C", f"disagreement on {t.criterion}: " + ", ".join(
            f"{j['agent']}({j['family']})={j['conclusion']}" for j in t.judges)
            + f"; rerun preserved={t.rerun_preserved}; resolved by {t.resolution}")
    if cmp["agreements"]:
        same = [a["criterion"] for a in cmp["agreements"] if a["evidence"] == "correlated"]
        if same:
            ctx.emit("C", f"agreement on {', '.join(same)} between {writer.id} and "
                          f"{route['candidate']}: same model family ({fam}) -> recorded as "
                          "correlated evidence (I-16)")
    abst = [k for k, v in out1.evidence.eval_result["checks"].items() if v == "abstain"]
    if abst:
        ctx.emit("C", f"{writer.id} abstained on {', '.join(abst)}; {route['candidate']}: "
                      + ", ".join(f"{k}={verdict['checks'].get(k)}" for k in abst))
    owners = {r1.task_id: r1.owner, r2.task_id: r2.owner}
    return Candidate({"path": out1.artifact["path"], "sha": out1.artifact["sha"],
                      "text": out1.artifact["text"], "verdict": verdict["verdict"],
                      "owners": owners, "decisions": {
                          "conflicts": [t.__dict__ for t in cmp["conflicts"]],
                          "agreements": cmp["agreements"]}},
                     notes={"verdict": verdict, "tasks": [r1.task_id, r2.task_id]})


def check_combined(ctx, cand: Candidate) -> Verdict:
    """Eval for an Orchestrator: goal coverage, conflicts and combined effects."""
    s, v = ctx.sys, cand.notes["verdict"]
    tasks = cand.notes["tasks"]
    covered = all(any(r.task_id == t and r.admission_confirmed for r in s.contact.receipts)
                  and any(x["task"] == t for x in s.contact.returns) for t in tasks)
    unresolved = [t for t in cand.artifact["decisions"]["conflicts"] if t["resolution"] == "unresolved"]
    combined = {"pass": True, "reject": False, "abstain": None}[v["verdict"]]
    if combined is False and not v["veto"].get("granted"):
        d = s.human.adjudicate({"criterion": "verdict", "verdict": v["verdict"],
                                "why": "rejection from an uncalibrated judge"})
        combined = False if d.choice == "uphold_rejection" else True
    checks = [CheckResult("G1", "process", covered, f"tasks {', '.join(tasks)}: receipt and return"),
              CheckResult("G2", "process", not unresolved, f"{len(unresolved)} unresolved conflicts"),
              CheckResult("G3", "outcome", combined, f"verdict {v['verdict']}")]
    if combined is None:
        d = s.human.adjudicate({"criterion": "verdict", "verdict": "abstain"})
        route = "stop"
        reason = f"evaluator abstained; held for {d.authority}"
    else:
        route = route_for(checks)
        reason = ""
    ctx.emit("T", f"combined check {_show(checks)} -> {route}")
    return Verdict(route, checks, v["failures"] if route == "revise" else [], reason)


def failure_case(ctx, failures: list) -> dict:
    """A recorded failure becomes a fixed case: the goal, the corpus and the outcome criteria
    it was judged by."""
    root = ctx.sys.tool_config("corpus.read").get("root")
    outcome = [c["id"] for c in ctx.record.criteria if c["check"] == "outcome"]
    return {"id": f"caselaw-{ctx.run_id}", "goal": ctx.assignment.goal, "corpus": root,
            "criteria": outcome,
            "origin": f"first attempt rejected in {ctx.run_id}: "
                      + "; ".join(f"{f['criterion']} {f['why']}" for f in failures)}


def improve_own_method(ctx, out):
    """Improve for a Worker: "skills and working methods" (P2 roles table). The Worker
    diagnoses the failures it was sent back with and proposes a change to the method it is
    bound to. The comparison runs on Runtime's fixed cases; the proposal then meets the same
    Adopt change as any other. The Worker needs the target in its own write scope."""
    s, b = ctx.sys, ctx.agent.binding["stages"]["improve"]
    seen, failures = set(), []
    for f in list(ctx.assignment.payload.get("feedback") or []) + [
            f for _, v in ctx.history for f in v.feedback]:
        if (f["criterion"], f["why"]) not in seen:
            seen.add((f["criterion"], f["why"]))
            failures.append(f)
    if not failures:
        ctx.emit("E", "no failure reached this run; nothing to improve")
        return None
    t = b["proposal_target"]
    base = s.memory.definition(t["source"], t["key"])
    resp = s.infer(ctx, ModelRequest(
        task="diagnose_and_propose", instructions="propose a reusable change",
        inputs={"failures": failures, "definition": base},
        response_schema={"propose": "bool", "params": {}, "diagnosis": ""}))
    c = resp.content
    if not c["propose"]:
        ctx.emit("E", f"diagnosis: {c['diagnosis']}; no proposal")
        return None
    prop = Proposal(proposal_id=f"P-{ctx.run_id}", kind="reusable-change", target=t["source"],
                    key=t["key"], baseline=base, candidate={"params": c["params"]},
                    rationale=c["diagnosis"], proposer=ctx.agent.id,
                    additions=[failure_case(ctx, failures)])
    ctx.emit("E", f"own method: {c['diagnosis']}")
    ctx.emit("E", f"proposal {prop.proposal_id}: {t['key']} {base['version']} {base['params']} "
                  f"-> {c['params']}")
    verdict = compare_baseline(ctx, Candidate({"proposal": prop}))
    return prop if verdict.route == "accept" else None


def delegate_target(ctx, out):
    """Improve for an Orchestrator: hand the run's failures to the Evolver as a target."""
    s, b = ctx.sys, ctx.agent.binding["stages"]["improve"]
    failures = [f for _, v in ctx.history for f in v.feedback]
    if not failures:
        ctx.emit("E", "no failure in this run's history; nothing to improve")
        return None
    case = failure_case(ctx, failures)
    target = dict(b["proposal_target"])
    r, o = s.contact.assign(ctx, b["evolver"], "target",
                            {"target": target, "failures": failures, "case": case},
                            [c["id"] for c in ctx.record.criteria])
    if not r.admission_confirmed or o is None or o.status != "delivered":
        ctx.emit("E", f"no supported gain from {b['evolver']} ({o.status if o else r.note})")
        return None
    return o.artifact["proposal"]


# ====================================================================== Evolver


def propose(ctx) -> Candidate:
    """Act for an Evolver: diagnose recorded failures, propose a change to a reusable method."""
    s, p = ctx.sys, ctx.assignment.payload
    t = p["target"]
    base = s.memory.definition(t["source"], t["key"])
    resp = s.infer(ctx, ModelRequest(
        task="diagnose_and_propose", instructions="propose a reusable change",
        inputs={"failures": p["failures"], "definition": base},
        response_schema={"propose": "bool", "params": {}, "diagnosis": ""}))
    c = resp.content
    if not c["propose"]:
        ctx.emit("A", f"diagnosis: {c['diagnosis']}; no proposal")
        return Candidate({"proposal": None, "diagnosis": c["diagnosis"]})
    prop = Proposal(proposal_id=f"P-{ctx.run_id}", kind="reusable-change", target=t["source"],
                    key=t["key"], baseline=base, candidate={"params": c["params"]},
                    rationale=c["diagnosis"], proposer=ctx.agent.id, additions=[p["case"]])
    ctx.emit("A", f"diagnosis: {c['diagnosis']}")
    ctx.emit("A", f"proposal {prop.proposal_id}: {t['key']} {base['version']} {base['params']} -> "
                  f"{c['params']}; record failure as case law {p['case']['id']}")
    return Candidate({"proposal": prop, "diagnosis": c["diagnosis"]})


def compare_baseline(ctx, cand: Candidate) -> Verdict:
    """Eval for an Evolver: benefit, regressions and cost against the pinned baseline. Runtime
    selects the fixed cases; the Evolver only adds the failure it was handed."""
    s = ctx.sys
    prop = cand.artifact["proposal"]
    if prop is None:
        return Verdict("stop", [CheckResult("E1", "outcome", False, "no proposal")], reason="no gain")
    fixed = s.runtime.select_cases(s.memory, s.seed_source, s.caselaw_source)
    rows = []
    for case in fixed + prop.additions:
        b, c = s.trial(case, prop.baseline["params"]), s.trial(case, prop.candidate["params"])
        rows.append({"case": case["id"], "baseline": b["passed"], "candidate": c["passed"],
                     "tokens": c["tokens"] - b["tokens"]})
    gains = [r["case"] for r in rows if r["candidate"] and not r["baseline"]]
    regressions = [r["case"] for r in rows if r["baseline"] and not r["candidate"]]
    limit = int(ctx.agent.binding["stages"]["eval"].get("max_token_increase", 10**9))
    delta = sum(r["tokens"] for r in rows)
    checks = [CheckResult("E1", "outcome", bool(gains), f"gains on {gains or 'no case'}"),
              CheckResult("E2", "outcome", not regressions, f"regressions {regressions or 'none'}"),
              CheckResult("E3", "process", delta <= limit, f"token delta {delta:+d} (limit {limit})")]
    prop.comparison = {"baseline": prop.baseline["version"], "rows": rows,
                       "summary": {"gains": gains, "regressions": regressions, "token_delta": delta}}
    route = "accept" if all(c.passed for c in checks) else "stop"
    ctx.emit("T", f"against pinned baseline {prop.baseline['version']} on {len(rows)} cases: "
                  f"{_show(checks)} -> {'supported gain' if route == 'accept' else 'no gain'}")
    return Verdict(route, checks, [], "" if route == "accept" else "no gain")


def none(ctx, out):
    return None


# ====================================================================== a JSON project file


def prompt_step(ctx) -> Candidate:
    """Act for an agent of a JSON project file (satec/flow.py): the prompt step its assignment
    names, through the clients Create pinned; the reply is stored where the file says."""
    art = ctx.sys.flow.act(ctx)
    ctx.emit("A", f"step {art['step']}: reply "
                  + (f"stored in {art['writes']}" if art["writes"] else "not stored"))
    return Candidate(art)


def check_reply(ctx, cand: Candidate) -> Verdict:
    """Eval for a prompt step: the stored reply reads back as the reply Act received (I-13).
    What the reply is worth is judged where the file judges it: by an Evaluator's step and the
    flow's repeat, against the criteria."""
    art = cand.artifact
    if art["writes"] is None:
        ctx.emit("T", "nothing stored -> accept")
        return Verdict("accept", [])
    held = ctx.sys.flow.stored(art["writes"], ctx.agent.id, art["keyed"])
    ok = held == art["value"]
    check = CheckResult("STORED", "process", ok,
                        f"{art['writes']} read back {'matches' if ok else 'differs from'} the reply")
    ctx.emit("T", f"read-back {_show([check])} -> {'accept' if ok else 'stop'}")
    return Verdict("accept" if ok else "stop", [check], reason="" if ok else check.observation)


def run_plan(ctx) -> Candidate:
    """Act for the one agent of a JSON project file (satec/flow.py `plan`): the whole flow, its
    prompt steps as model calls and its tool steps as its own calls through its interface."""
    art = ctx.sys.flow.plan_act(ctx)
    ctx.emit("A", f"plan done (attempt {ctx.attempt}): stored {', '.join(sorted(art['value'])) or 'nothing'}")
    return Candidate(art)


def check_plan(ctx, cand: Candidate) -> Verdict:
    """Eval for the one agent: each criterion's instrument, run through its own interface on
    what its Act stored (`$run`). A failure sends the failures back to Act (route revise)."""
    flow = ctx.sys.flow
    subs = {"run": dict(flow.run), "tool_calls": [c.__dict__ for c in ctx.iface.calls_for(ctx.run_id)],
            "whitelist": ctx.record.whitelist}
    if "workdir" in flow.vars:
        subs["workspace"] = flow.vars["workdir"]
    results = run_criteria(ctx, ctx.record.criteria, subs)
    route = route_for(results)
    flow.rounds.append({"attempt": ctx.attempt, "route": route,
                        "checks": {r.criterion: {True: "pass", False: "fail", None: "abstain"}[r.passed]
                                   for r in results},
                        "why": {r.criterion: r.observation for r in results if r.passed is not True}})
    failing = [r for r in results if r.passed is False]
    by_human = route == "revise" and bool(failing) and all(
        (r.evidence.get("result") or {}).get("refused_by_human") for r in failing)
    flow.rounds[-1]["by_human"] = by_human
    # An instrument may say no revision of this run can pass it (`stop`: its reason), as an
    # Evolver's trial does when only a live trial could show a gain: the run stops in this round.
    stop = next(((r.evidence.get("result") or {}).get("stop") for r in failing
                 if (r.evidence.get("result") or {}).get("stop")), None)
    if stop:
        flow.rounds[-1]["route"] = "stop"
        ctx.emit("T", f"self-check {_show(results)} -> stop: {stop}")
        return Verdict("stop", results, feedback_from(results), reason=stop)
    ctx.emit("T", f"self-check {_show(results)} -> {route}" + (" (a human refused)" if by_human else ""))
    return Verdict(route, results, feedback_from(results), by_human=by_human)


ACT = {"produce": produce, "judge": judge, "coordinate": coordinate, "propose": propose,
       "prompt_step": prompt_step, "run_plan": run_plan}
EVAL = {"check_criteria": check_criteria, "check_judgment": check_judgment,
        "check_combined": check_combined, "compare_baseline": compare_baseline,
        "check_reply": check_reply, "check_plan": check_plan}
IMPROVE = {"delegate_target": delegate_target, "improve_own_method": improve_own_method,
           "none": none}


def lookup(stage: str, name: str):
    table = {"act": ACT, "eval": EVAL, "improve": IMPROVE}[stage]
    if name not in table:
        raise KeyError(f"no {stage} method {name!r}; known: {sorted(table)}")
    return table[name]
