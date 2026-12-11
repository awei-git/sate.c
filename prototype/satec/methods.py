"""Stage methods: what Act, Eval and Improve *mean* for a binding.

The core (satec/core.py) decides when each stage runs, what may stop it, and where its output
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

from .provider import ModelRequest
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
    docs = {d["id"]: ctx.iface.call(ctx.run_id, "corpus.read", doc=d["id"])["lines"] for d in listed}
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


# ====================================================================== Orchestrator


def coordinate(ctx) -> Candidate:
    """Act for an Orchestrator: plan -> assign -> collect -> combine."""
    s, rec, b = ctx.sys, ctx.record, ctx.agent.binding["stages"]["act"]
    route = b["route"]
    crit = [c["id"] for c in rec.criteria]
    ctx.emit("A", f"plan (attempt {ctx.attempt}): task -> {route['task']}, candidate -> "
                  f"{route['candidate']}, combine; criteria {', '.join(crit)}")
    prev = ctx.scratch.get("last_task")
    r1, out1 = s.contact.assign(ctx, route["task"], "task", {"feedback": ctx.feedback}, crit,
                                supersedes=prev)
    if not r1.admission_confirmed or out1 is None:
        return Candidate(None, "blocker", [f"task not assigned: {r1.note or 'no return'}"])
    ctx.scratch["last_task"] = r1.task_id
    if out1.status in ("blocked", "no_output") or out1.artifact is None:
        why = "; ".join((out1.artifact or {}).get("blockers") or [])
        return Candidate(None, "blocker", [f"{route['task']} returned {out1.status}"
                                           + (f": {why}" if why else "")])
    writer = s.agents[route["task"]]
    payload = {"candidate": {"path": out1.artifact["path"], "sha": out1.artifact["sha"]},
               "producer": writer.id, "evidence": out1.evidence.as_dict(),
               "scope": {"whitelist": writer.iface.bind()["whitelist"]},
               "before": (rec.world_snapshot.get("corpus.fingerprint") or {}).get("files")}
    r2, out2 = s.contact.assign(ctx, route["candidate"], "candidate", payload, crit)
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
        {"agent": route["candidate"], "family": fam, "checks": verdict["checks"]}], rerun=rerun)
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


def delegate_target(ctx, out):
    """Improve for an Orchestrator: hand the run's failures to the Evolver as a target."""
    s, b = ctx.sys, ctx.agent.binding["stages"]["improve"]
    failures = [f for _, v in ctx.history for f in v.feedback]
    if not failures:
        ctx.emit("E", "no failure in this run's history; nothing to improve")
        return None
    root = s.tool_config("corpus.read").get("root")
    outcome = [c["id"] for c in ctx.record.criteria if c["check"] == "outcome"]
    case = {"id": f"caselaw-{ctx.run_id}", "goal": ctx.assignment.goal, "corpus": root,
            "criteria": outcome,
            "origin": f"first attempt rejected in {ctx.run_id}: "
                      + "; ".join(f"{f['criterion']} {f['why']}" for f in failures)}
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


ACT = {"produce": produce, "judge": judge, "coordinate": coordinate, "propose": propose}
EVAL = {"check_criteria": check_criteria, "check_judgment": check_judgment,
        "check_combined": check_combined, "compare_baseline": compare_baseline}
IMPROVE = {"delegate_target": delegate_target, "none": none}


def lookup(stage: str, name: str):
    table = {"act": ACT, "eval": EVAL, "improve": IMPROVE}[stage]
    if name not in table:
        raise KeyError(f"no {stage} method {name!r}; known: {sorted(table)}")
    return table[name]
