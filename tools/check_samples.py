#!/usr/bin/env python3
"""Check SATE.C samples against framework/core.md §6 (invariants I-1…I-17).

Usage:
    python tools/check_samples.py                 # every sample, self-test, links, Part 3 evidence lines
    python tools/check_samples.py FILE...         # only these files
    python tools/check_samples.py --strict FILE   # declared gaps fail too

Needs PyYAML (pip install pyyaml).

A value written as {gap: "...", source: "..."} is a declared gap (framework/project-file.md §11).
Gaps are listed, wherever they sit in the file; they fail unless the file sets
`gaps_allowed: true` (only the two reference implementations do), and they always fail under
--strict.
"""

import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
STAGES = {"create", "act", "eval", "improve", "adopt_change"}
LOCKS = {"model_version", "config_version", "seed", "temperature"}
PROBE = ["cost", "elapsed", "tool_calls", "eval_result", "bound_model",
         "error_class", "input_fingerprint", "no_output"]
ADOPT_SEQUENCE = ["improve_proposes", "runtime_final_check", "human_authorizes", "write_back"]
ROLES = {"worker", "orchestrator", "evaluator", "evolver"}
CHECKS = {"outcome", "process", "real_effects"}
RECEIPT = {"admission_confirmed", "status", "owner"}
TRACE = {"judge", "family", "conclusions", "rerun_preserved"}
# Archived drafts keep the relative links of the place they were written in; not checked.
FORMS = {"log", "state", "definitions", "workspace"}   # P2 §Memory has four forms
ON_TIMEOUT = {"apply_rule", "freeze", "escalate"}       # framework/support.md §2.1
HUMAN_ONLY_POINTS = {"adopt_or_rollback", "budget_widen", "unlisted_tool_request"}   # I-2, I-3, I-10, I-14


def is_gap(v):
    return isinstance(v, dict) and "gap" in v


class Report:
    def __init__(self, path):
        self.path = path
        self.errors = []
        self.gaps = []

    def err(self, inv, msg):
        self.errors.append((inv, msg))

    def gap(self, where, v):
        self.gaps.append((where, v.get("gap", "")))


def get(d, dotted):
    cur = d
    for part in dotted.split("."):
        if is_gap(cur) or not isinstance(cur, dict) or part not in cur:
            return cur if is_gap(cur) else None
        cur = cur[part]
    return cur


def need(rep, d, dotted, inv="schema"):
    """Return the value at `dotted`; record a gap or an error if it is missing."""
    v = get(d, dotted)
    if is_gap(v):
        rep.gap(dotted, v)
        return None
    if v is None or v == "" or v == []:
        rep.err(inv, f"missing {dotted}")
        return None
    return v


LIST_KEYS = ("id", "tool", "claim", "dimension", "point")


def walk_gaps(rep, node, path=""):
    """List every declared gap in the document, wherever it sits, so that a gap inside a field
    the checks above accept (a budget line, a model version) is still counted."""
    if is_gap(node):
        if path not in {where for where, _ in rep.gaps}:
            rep.gap(path, node)
        return
    if isinstance(node, dict):
        for k, v in node.items():
            walk_gaps(rep, v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            name = next((v[k] for k in LIST_KEYS if isinstance(v, dict) and k in v), i)
            walk_gaps(rep, v, f"{path}[{name}]")


# ---------------------------------------------------------------- agent bindings

def check_binding(rep, b, protected=frozenset()):
    role = b.get("role")
    if role not in ROLES:
        rep.err("schema", f"role {role!r} is not one of {sorted(ROLES)}")
    stages = b.get("stages") or {}
    if set(stages) != STAGES:
        rep.err("I-6", f"stages must be exactly {sorted(STAGES)}, got {sorted(stages)}")
    binds = set((stages.get("create") or {}).get("binds") or [])
    if not LOCKS <= binds:
        rep.err("I-4", f"create.binds lacks {sorted(LOCKS - binds)}")
    act = stages.get("act") or {}
    if act.get("observe") != "readback_after_every_write":
        rep.err("I-13", "act.observe must be readback_after_every_write")
    if act.get("on_missing_tool") != "stop_and_request":
        rep.err("I-10", "act.on_missing_tool must be stop_and_request")
    seq = (stages.get("adopt_change") or {}).get("sequence")
    if seq != ADOPT_SEQUENCE:
        rep.err("I-1", f"adopt_change.sequence must be {ADOPT_SEQUENCE}")
    mem = (b.get("hurm") or {}).get("memory") or {}
    write = mem.get("write") or {}
    if write.get("route") != "adopt_change":
        rep.err("I-1", "hurm.memory.write.route must be adopt_change")
    hit = set(write.get("items") or []) & protected
    if hit:
        rep.err("I-2", f"protected criteria in write scope: {sorted(hit)}")
    rt = (b.get("hurm") or {}).get("runtime") or {}
    if "live_but_stuck" not in (rt.get("recovery") or []):
        rep.err("I-15", "hurm.runtime.recovery must include live_but_stuck")
    if not (rt.get("limits") or {}).get("external_call_timeout_s"):
        rep.err("I-15", "hurm.runtime.limits.external_call_timeout_s missing")
    auth = b.get("authority") or {}
    if auth.get("writes_governed_memory_via") != "adopt_change":
        rep.err("I-1", "authority.writes_governed_memory_via must be adopt_change")
    veto = auth.get("veto") or {}
    if veto.get("granted") and not (veto.get("requires") == "calibration"
                                    and (veto.get("calibration") or {}).get("ref")):
        rep.err("I-9", "veto granted without a calibration reference")
    if role == "evaluator":
        if auth.get("writes_candidate") is not False:
            rep.err("I-8", "an Evaluator must have writes_candidate: false")
        if "abstention" not in ((b.get("output") or {}).get("stops_with") or []):
            rep.err("I-8", "an Evaluator must list abstention as a valid stop")
    if role == "evolver" and auth.get("changes_to_human") != "recommend_only":
        rep.err("I-14", "an Evolver's changes to H must be recommend_only")
    if role != "evolver" and auth.get("changes_to_human") not in ("none", None):
        rep.err("I-14", "only an Evolver may recommend changes to H")


# ---------------------------------------------------------------- projects

def check_judgment_points(rep, points, humans, delegates, where, bare_is_gap):
    """I-17: every judgment point says how many questions it takes a day and what happens to a
    question nobody answers (framework/support.md §2.1). A bare name has no limits on record:
    a declared gap in a project file, an error in a part sample."""
    for jp in points or []:
        if is_gap(jp):
            continue
        if isinstance(jp, str):
            if bare_is_gap:
                rep.gap(f"{where}[{jp}]", {"gap": "no daily_cap, timeout_s or on_timeout on record"})
            else:
                rep.err("I-17", f"judgment point {jp} has no daily_cap, timeout_s or on_timeout")
            continue
        name = jp.get("point")
        for k in ("daily_cap", "timeout_s"):
            v = jp.get(k)
            if is_gap(v):
                rep.gap(f"{where}[{name}].{k}", v)
            elif not (isinstance(v, int) and not isinstance(v, bool) and v > 0):
                rep.err("I-17", f"judgment point {name}: {k} must be a positive integer")
        action = jp.get("on_timeout")
        if is_gap(action):
            rep.gap(f"{where}[{name}].on_timeout", action)
            continue
        if action not in ON_TIMEOUT:
            rep.err("I-17", f"judgment point {name}: on_timeout must be one of {sorted(ON_TIMEOUT)}")
        if action == "apply_rule":
            if name in HUMAN_ONLY_POINTS:
                rep.err("I-17", f"judgment point {name}: a rule cannot decide it; freeze or escalate")
            if not jp.get("rule"):
                rep.err("I-17", f"judgment point {name}: apply_rule needs a rule")
        targets = jp.get("escalate_to") or []
        if action == "escalate" and not targets:
            rep.err("I-17", f"judgment point {name}: escalate needs escalate_to")
        for t in targets:
            ok = t in humans if not str(t).startswith("system:") else t[len("system:"):] in delegates
            if not ok:
                rep.err("I-17", f"judgment point {name}: escalation target {t} is neither an authority "
                                "nor a whitelisted delegate tool")


def check_project(rep, p, path, strict):
    need(rep, p, "input.goal")
    crit = need(rep, p, "input.criteria") or []
    for c in crit:
        if c.get("check") not in CHECKS:
            rep.err("schema", f"criterion {c.get('id')}: check must be one of {sorted(CHECKS)}")
        for k in ("id", "text", "evidence"):
            if not c.get(k):
                rep.err("schema", f"criterion {c.get('id')}: missing {k}")
    for k in ("may_read", "may_write", "out_of_bounds"):
        need(rep, p, f"input.scope.{k}")

    # I-3 budget
    budget = get(p, "input.budget")
    if is_gap(budget):
        rep.gap("input.budget", budget)
    else:
        humans = {a.get("id") for a in (get(p, "hurm.human.authorities") or []) if isinstance(a, dict)}
        lines = need(rep, p, "input.budget.lines", "I-3") or []
        for ln in lines:
            if is_gap(ln):              # a whole line may be a declared gap; walk_gaps lists it
                continue
            if not (ln.get("warning") and ln.get("hard_cap")):
                rep.err("I-3", f"budget line {ln.get('dimension')}: needs warning and hard_cap")
        if get(p, "input.budget.on_hard_cap") != "runtime_stops":
            rep.err("I-3", "input.budget.on_hard_cap must be runtime_stops")
        if get(p, "input.budget.widen_authority") not in humans:
            rep.err("I-3", "input.budget.widen_authority must be a human authority id")

    authorities = need(rep, p, "hurm.human.authorities") or []
    humans = {a.get("id"): set(a.get("holds") or []) for a in authorities}
    delegates = {t.get("tool") for t in (get(p, "hurm.tooluse.whitelist") or [])
                 if isinstance(t, dict) and t.get("mode") == "delegate"}
    jps = get(p, "hurm.human.judgment_points")
    if is_gap(jps):
        rep.gap("hurm.human.judgment_points", jps)
    else:
        check_judgment_points(rep, jps, set(humans), delegates, "hurm.human.judgment_points", True)

    # I-10, I-13 tooluse
    wl = need(rep, p, "hurm.tooluse.whitelist") or []
    for t in wl:
        if t.get("mode") not in ("observe", "act", "delegate"):
            rep.err("schema", f"tool {t.get('tool')}: mode must be observe|act|delegate")
        if t.get("mode") == "act":
            if t.get("readback") != "required":
                rep.err("I-13", f"act tool {t.get('tool')} must have readback: required")
            if not t.get("contract"):
                rep.err("I-13", f"act tool {t.get('tool')} needs a call contract")
            elif isinstance(t["contract"], str):
                check_contract_ref(rep, path, t["contract"])
    unl = get(p, "hurm.tooluse.on_unlisted")
    if is_gap(unl):
        rep.gap("hurm.tooluse.on_unlisted", unl)
    elif unl != "block_log_hold":
        rep.err("I-10", "hurm.tooluse.on_unlisted must be block_log_hold")

    # I-4, I-7, I-15 runtime
    for k in ("model", "config_version", "seed", "temperature"):
        v = get(p, f"hurm.runtime.{k}")
        if is_gap(v):
            rep.gap(f"hurm.runtime.{k}", v)
        elif v is None or v == "":
            rep.err("I-4", f"hurm.runtime.{k} must be pinned")
    model = get(p, "hurm.runtime.model")
    if isinstance(model, dict) and not is_gap(model) and not model.get("version"):
        rep.err("I-4", "hurm.runtime.model.version must be pinned")
    to = get(p, "hurm.runtime.timeouts.external_call_s")
    if is_gap(to):
        rep.gap("hurm.runtime.timeouts.external_call_s", to)
    elif not to:
        rep.err("I-15", "hurm.runtime.timeouts.external_call_s missing")
    if "live_but_stuck" not in (get(p, "hurm.runtime.recovery") or []):
        rep.err("I-15", "hurm.runtime.recovery must include live_but_stuck")
    if get(p, "hurm.runtime.regression_set.selected_by") != "runtime":
        rep.err("I-7", "hurm.runtime.regression_set.selected_by must be runtime")

    # I-1, I-12 memory
    sources = need(rep, p, "hurm.memory.sources") or []
    writable = set()
    for s in sources:
        w = s.get("write")
        if is_gap(w):
            rep.gap(f"hurm.memory.sources[{s.get('id')}].write", w)
            continue
        if w not in ("adopt_change", "none", "local"):
            rep.err("I-1", f"memory source {s.get('id')}: write must be adopt_change|none|local")
        if s.get("form") not in FORMS:
            rep.err("M", f"memory source {s.get('id')}: form must be one of {sorted(FORMS)}")
        if w == "local" and s.get("form") != "workspace":
            rep.err("I-1", f"memory source {s.get('id')}: only a workspace may be written locally")
        if w == "adopt_change":
            writable.add(s.get("id"))
    need(rep, p, "hurm.memory.restore_point")
    for c in get(p, "hurm.memory.claims") or []:
        if not c.get("evidence"):
            rep.err("I-12", f"claim {c.get('claim')!r} has no evidence")
        exp = c.get("expires_after")
        if is_gap(exp):
            rep.gap(f"hurm.memory.claims[{c.get('claim')}].expires_after", exp)
        elif not exp:
            rep.err("I-12", f"claim {c.get('claim')!r} never expires")

    # I-2 the fence
    owner = need(rep, p, "protected_criteria.owner", "I-2")
    if owner and "rubric" not in humans.get(owner, set()):
        rep.err("I-2", "protected_criteria.owner must be a human authority holding rubric")
    protected = set(get(p, "protected_criteria.items") or []) | set(get(p, "protected_criteria.instruments") or [])
    if not protected:
        rep.err("I-2", "protected_criteria lists no items or instruments")
    may_write = get(p, "input.scope.may_write")
    hit = protected & (writable | set(may_write if isinstance(may_write, list) else []))
    if hit:
        rep.err("I-2", f"protected criteria are writable: {sorted(hit)}")

    # agents
    agents = need(rep, p, "agents") or []
    for a in agents:
        if a.get("role") not in ROLES:
            rep.err("schema", f"agent {a.get('id')}: role must be one of {sorted(ROLES)}")
        b = a.get("binding")
        if isinstance(b, str):
            bp = (path.parent / b).resolve()
            if not bp.exists():
                rep.err("schema", f"agent {a.get('id')}: binding {b} not found")
                continue
            bd = yaml.safe_load(bp.read_text())
            if bd.get("role") != a.get("role"):
                rep.err("schema", f"agent {a.get('id')}: binding role {bd.get('role')} != {a.get('role')}")
            check_binding(rep, bd, frozenset(protected))
        elif isinstance(b, dict):
            if is_gap(b):
                rep.gap(f"agents[{a.get('id')}].binding", b)
            elif not b.get("evidence"):
                rep.err("schema", f"agent {a.get('id')}: inline binding needs evidence")
            veto = b.get("veto") or {}
            if veto.get("granted") and veto.get("requires") != "calibration":
                rep.err("I-9", f"agent {a.get('id')}: veto without calibration")
        else:
            rep.err("schema", f"agent {a.get('id')}: binding missing")

    for k in ("revise_max", "improve_n"):
        v = get(p, f"lifecycle.{k}")
        if is_gap(v):
            rep.gap(f"lifecycle.{k}", v)
        elif not isinstance(v, int) or v < 1:
            rep.err("schema", f"lifecycle.{k} must be an integer ≥ 1")

    # C: I-11, I-16
    if len(agents) > 1:
        if not RECEIPT <= set(get(p, "interactions.assignment_receipt") or []):
            rep.err("I-11", f"interactions.assignment_receipt must include {sorted(RECEIPT)}")
        if not TRACE <= set(get(p, "interactions.disagreement_trace") or []):
            rep.err("C", f"interactions.disagreement_trace must include {sorted(TRACE)}")
        if get(p, "interactions.same_family_agreement") != "correlated":
            rep.err("I-16", "interactions.same_family_agreement must be correlated")
        for k in ("fan_out_max", "wait_max_s"):
            v = get(p, f"interactions.{k}")
            if is_gap(v):
                rep.gap(f"interactions.{k}", v)
            elif not v:
                rep.err("C", f"interactions.{k} missing (Complexity bound)")

    # I-5 output
    if list(get(p, "output.probe") or []) != PROBE:
        rep.err("I-5", f"output.probe must be exactly {PROBE}")
    if get(p, "output.stamped_by") != "interface":
        rep.err("I-5", "output.stamped_by must be interface")
    if get(p, "output.writeback.route") != "adopt_change":
        rep.err("I-1", "output.writeback.route must be adopt_change")
    if get(p, "output.writeback.approval") not in humans:
        rep.err("I-1", "output.writeback.approval must be a human authority id")


def check_contract_ref(rep, path, ref):
    file_part, _, key = ref.partition("#")
    target = (path.parent / file_part).resolve()
    if not target.exists():
        rep.err("I-13", f"contract file {file_part} not found")
        return
    doc = yaml.safe_load(target.read_text())
    contracts = ((doc.get("example") or {}).get("contracts") or {})
    if key and key not in contracts:
        rep.err("I-13", f"contract {key!r} not in {file_part}")


# ---------------------------------------------------------------- part samples

def check_part(rep, d):
    part, ex = d.get("part"), d.get("example") or {}
    if part == "S":
        locks = set((ex.get("locks") or {}).keys())
        want = {"model", "model_version", "config_version", "seed", "temperature"}
        if not want <= locks:
            rep.err("I-4", f"locks lacks {sorted(want - locks)}")
        for k in ("restored", "budget", "scope", "m_bound"):
            if k not in ex:
                rep.err("schema", f"S sample missing {k}")
        if (ex.get("restored") or {}).get("interrupted_action", {}).get("asked_world") is not True:
            rep.err("S", "restore must ask the world whether the interrupted action happened")
    elif part == "A":
        if not (ex.get("plan") or {}).get("criteria"):
            rep.err("A", "plan must carry criteria before results")
        for call in ex.get("execute") or []:
            if not call.get("readback"):
                rep.err("I-13", f"call {call.get('call')} has no read-back")
        if (ex.get("missing_tool") or {}).get("result") != "blocked_logged_held":
            rep.err("I-10", "missing tool must be blocked_logged_held")
    elif part == "T":
        if set((ex.get("checks") or {}).keys()) != CHECKS:
            rep.err("T", f"checks must be exactly {sorted(CHECKS)}")
        if set((ex.get("routes") or {}).keys()) != {"accept", "revise", "stop"}:
            rep.err("T", "routes must be accept, revise, stop")
        veto = ex.get("veto") or {}
        if veto.get("granted") and not (veto.get("calibration") or {}).get("ref"):
            rep.err("I-9", "veto granted without calibration")
        if (ex.get("regression") or {}).get("selected_by") != "runtime":
            rep.err("I-7", "regression.selected_by must be runtime")
    elif part == "E":
        steps = [s.get("step") for s in (ex.get("adopt_change") or {}).get("sequence") or []]
        if steps != ADOPT_SEQUENCE:
            rep.err("I-1", f"adopt sequence must be {ADOPT_SEQUENCE}")
        if not (ex.get("comparison") or {}).get("baseline"):
            rep.err("E", "comparison needs a pinned baseline")
        if "edit_rubric" not in ((ex.get("fence") or {}).get("may_not") or []):
            rep.err("I-2", "fence.may_not must include edit_rubric")
    elif part == "C":
        receipt = (ex.get("assignment") or {}).get("receipt") or {}
        if not RECEIPT <= {k for k, v in receipt.items() if v}:
            rep.err("I-11", f"receipt must confirm {sorted(RECEIPT)}")
        if (ex.get("disagreement_trace") or {}).get("same_family_agreement") != "correlated":
            rep.err("I-16", "same_family_agreement must be correlated")
        for k in ("fan_out_max", "wait_max_s"):
            if not (ex.get("bounds") or {}).get(k):
                rep.err("C", f"bounds.{k} missing")
    elif part == "H":
        if (ex.get("fence") or {}).get("writable_by_agents") != []:
            rep.err("I-2", "fence.writable_by_agents must be empty")
        owner = ((ex.get("fence") or {}).get("protected_criteria") or {}).get("owner")
        holders = {a["id"] for a in ex.get("authorities") or [] if "rubric" in (a.get("holds") or [])}
        if owner not in holders:
            rep.err("I-2", "protected criteria owner must hold rubric")
        if not ex.get("judgment_points"):
            rep.err("H", "judgment_points missing")
        check_judgment_points(rep, ex.get("judgment_points"),
                              {a.get("id") for a in ex.get("authorities") or []},
                              {t.get("tool") for t in ex.get("delegates") or [] if t.get("mode") == "delegate"},
                              "judgment_points", False)
    elif part == "U":
        contracts = ex.get("contracts") or {}
        for t in ex.get("whitelist") or []:
            if t.get("mode") == "act":
                if t.get("readback") != "required":
                    rep.err("I-13", f"act tool {t.get('tool')} must have readback: required")
                key = (t.get("contract") or "").partition("#contracts/")[2]
                if key not in contracts or "readback" not in contracts[key]:
                    rep.err("I-13", f"act tool {t.get('tool')} needs a contract with readback")
        if ex.get("on_unlisted") != "block_log_hold":
            rep.err("I-10", "on_unlisted must be block_log_hold")
        for name, c in contracts.items():
            if not c.get("timeout_s"):
                rep.err("I-15", f"contract {name} has no timeout")
    elif part == "R":
        if not (ex.get("timeouts") or {}).get("external_call_s"):
            rep.err("I-15", "timeouts.external_call_s missing")
        if "live_but_stuck" not in (ex.get("recovery") or {}):
            rep.err("I-15", "recovery.live_but_stuck missing")
        b = ex.get("budget") or {}
        for ln in b.get("lines") or []:
            if not (ln.get("warning") and ln.get("hard_cap")):
                rep.err("I-3", f"budget line {ln.get('dimension')} needs warning and hard_cap")
        if b.get("on_hard_cap") != "runtime_stops" or not b.get("widen_authority"):
            rep.err("I-3", "on_hard_cap must be runtime_stops with a human widen_authority")
        if (ex.get("regression") or {}).get("selected_by") != "runtime":
            rep.err("I-7", "regression.selected_by must be runtime")
    elif part == "M":
        for s in ex.get("sources") or []:
            if s.get("form") not in FORMS:
                rep.err("M", f"source {s.get('id')}: form must be one of {sorted(FORMS)}")
            w = s.get("write")
            if w not in ("adopt_change", "none", "local") or (w == "local" and s.get("form") != "workspace"):
                rep.err("I-1", f"source {s.get('id')}: bad write route {w!r}")
        for c in ex.get("claims") or []:
            if not (c.get("evidence") and c.get("expires_after")):
                rep.err("I-12", f"claim {c.get('claim')!r} needs evidence and expires_after")
        if not ex.get("restore_point"):
            rep.err("M", "restore_point missing")
    elif part == "interface":
        if (ex.get("admission") or {}).get("writes") != "adopt_change_only":
            rep.err("I-1", "admission.writes must be adopt_change_only")
        if list(ex.get("stamps") or []) != PROBE:
            rep.err("I-5", f"stamps must be exactly {PROBE}")
    elif part == "output":
        for case in ("delivered", "not_delivered"):
            probe = (ex.get(case) or {}).get("probe") or {}
            if probe.get("stamped_by") != "interface":
                rep.err("I-5", f"{case}: probe must be stamped_by interface")
            missing = [f for f in PROBE if f not in probe]
            if missing:
                rep.err("I-5", f"{case}: probe lacks {missing}")
        if (ex.get("not_delivered") or {}).get("probe", {}).get("no_output") is not True:
            rep.err("I-5", "not_delivered must record no_output: true")
    else:
        rep.err("schema", f"unknown part {part!r}")


# ---------------------------------------------------------------- driver

def check_file(path, strict=False):
    rep = Report(path)
    try:
        d = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        rep.err("yaml", str(e).splitlines()[0])
        return rep
    if not isinstance(d, dict) or d.get("sate_c") != 1:
        rep.err("schema", "top level must be a mapping with sate_c: 1")
        return rep
    kind = d.get("kind")
    if kind == "project":
        check_project(rep, d, path, strict)
        walk_gaps(rep, d)
    elif kind == "agent-binding":
        check_binding(rep, d)
    elif kind == "part-sample":
        check_part(rep, d)
    else:
        rep.err("schema", f"unknown kind {kind!r}")
    if rep.gaps and (strict or not d.get("gaps_allowed")):
        for where, why in rep.gaps:
            rep.err("gap", f"{where}: {why}")
    return rep


def sample_files():
    return sorted((ROOT / "samples").rglob("*.yaml"))


def self_test():
    """Every fixture must trigger the invariant named in its `# expect:` header."""
    ok = True
    fixtures = sorted((ROOT / "tools" / "fixtures").glob("*.yaml"))
    for f in fixtures:
        m = re.search(r"^# expect: (\S+)", f.read_text(), re.M)
        expect = m.group(1) if m else None
        rep = check_file(f)
        fired = {inv for inv, _ in rep.errors}
        hit = expect in fired
        ok &= hit
        print(f"  {'ok ' if hit else 'MISS'} {f.relative_to(ROOT)}  expect {expect}  fired {sorted(fired)}")
    return ok, len(fixtures)


def check_links():
    bad = []
    for md in sorted(ROOT.rglob("*.md")):
        if ".git" in md.parts:
            continue
        for target in re.findall(r"\]\(([^)\s]+)\)", md.read_text()):
            if re.match(r"[a-z]+:", target):
                continue
            rel, _, frag = target.partition("#")
            dest = (md.parent / rel).resolve() if rel else md
            # table anchors are what the published pages' "text version" links point at
            if frag.startswith("table-"):
                if not (dest.is_file() and f'<a id="{frag}"></a>' in dest.read_text()):
                    bad.append(f"{md.relative_to(ROOT)} -> {target} (no such table anchor)")
                continue
            if not rel or dest.exists():
                continue
            bad.append(f"{md.relative_to(ROOT)} -> {target}")
    return bad


# ---------------------------------------------------------------- source tags

ESSAYS = {"P1": "essays/part1-needs-hierarchy.md", "P2": "essays/part2-build.md",
          "P3": "essays/part3-mistakes.md", "P4": "essays/part4-outside.md"}
SOURCE_SCAN = ("framework", "samples", "prototype/satec", "tools/fixtures", "docs/prototype.md",
               "README.md")


def _plain(s):
    return s.replace("\u2019", "'").replace("\u2018", "'")


def essay_headings(text):
    """Every way a heading may be cited: in full, without its number, or up to its colon."""
    keys = set()
    for h in re.findall(r"^#{1,6}\s+(.+?)\s*$", _plain(text), re.M):
        bare = re.sub(r"^\d+\.\s+", "", h)
        keys |= {h, bare, bare.split(":")[0]}
    return keys


INCIDENT_ID = r"INC-[a-z0-9]+(?:-[a-z0-9]+)*"


def _cells(line):
    return [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]


def essay_incidents(text):
    """Part 3's incident table: stable ID -> (number, title), and what is wrong with the table.

    The table is the one whose header has `#`, `ID` and `Symptom` columns, found by name so that
    another column may be added. The ID is the citation; the number only follows the essay's
    order. A row's title must be the title of an incident heading (`## n. Title`) carrying the
    same number, every incident heading must have a row, and an ID is used once."""
    text = _plain(text)
    heads = {}
    for n, title in re.findall(r"^#{2,4}\s+(\d+)\.\s+(.+?)\s*$", text, re.M):
        heads.setdefault(title, []).append(int(n))
    incidents, errors, cols = {}, [], None
    for line in text.splitlines():
        if not line.startswith("|"):
            cols = None
            continue
        cells = _cells(line)
        if cols is None:
            if {"#", "ID", "Symptom"} <= set(cells):
                cols = (cells.index("#"), cells.index("ID"), cells.index("Symptom"))
            continue
        if not re.fullmatch(r"\d+", cells[cols[0]] if len(cells) > max(cols) else ""):
            continue                                        # the separator row
        n, iid, title = (cells[i] for i in cols)
        if not re.fullmatch(INCIDENT_ID, iid):
            errors.append(f"incident {n}: \"{iid}\" is not an ID of the form INC-lower-case-words")
            continue
        if iid in incidents:
            errors.append(f"{iid}: two rows of the incident table use this ID")
        incidents[iid] = (int(n), title)
        if title not in heads:
            errors.append(f"{iid}: the table's title \"{title}\" is not an incident heading")
        elif int(n) not in heads[title]:
            errors.append(f"{iid}: the table numbers \"{title}\" {n}, its heading {heads[title]}")
    titled = {t for _, t in incidents.values()}
    for title, ns in heads.items():
        if title not in titled:
            errors.append(f"incident {ns[0]}. \"{title}\" has no ID in the incident table")
    return incidents, errors


def source_errors(text, headings, incidents):
    """Section references (`P2 §Step 3`) must match a heading of the essay they name, in full
    or as a leading part cut at a word boundary. Part 3 incidents are cited by stable ID
    (`P3 INC-ghost-worker`): the ID must be in Part 3's incident table, whose title the table
    check holds to the incident heading. A numbered reference (`P3 #2`, `Part 3 #2`) is refused
    outright: the number moves when the essay is reordered."""
    errors = []
    flat = _plain(re.sub(r"\n[ \t]*(#|\|)?[ \t]*", " ", text))
    for m in re.finditer(r"\b(P[1-4])\s*§\s*", flat):      # several references may share a line
        tag, rest = m.group(1), flat[m.end():m.end() + 90]
        keys = headings.get(tag, set())
        full = any(rest.startswith(k) and not rest[len(k):len(k) + 1].isalnum() for k in keys)
        short = re.split(r"[(),;.|\"`]", rest)[0].strip()
        lead = len(short) >= 4 and any(k.startswith(short) and not k[len(short):len(short) + 1].isalnum()
                                       for k in keys)
        if not (full or lead):
            errors.append(f"{tag} §{short or rest[:30]}: no such heading in {ESSAYS[tag]}")
    for m in re.finditer(r"\b(?:P3|Part 3)\s+#\d+", flat):
        errors.append(f"{m.group(0)}: a Part 3 number is not stable; cite the incident ID from "
                      f"the table in {ESSAYS['P3']}")
    for iid in re.findall(r"(?<![\w-])" + INCIDENT_ID + r"(?![\w-])", flat):
        if iid not in incidents:
            errors.append(f"{iid}: no such incident ID in {ESSAYS['P3']}")
    return errors


def check_sources():
    headings = {t: essay_headings((ROOT / f).read_text()) for t, f in ESSAYS.items()}
    incidents, bad = essay_incidents((ROOT / ESSAYS["P3"]).read_text())
    bad = [f"{ESSAYS['P3']}: {e}" for e in bad]
    if not incidents:
        bad.append(f"{ESSAYS['P3']}: no incident table with stable IDs")
    for entry in SOURCE_SCAN:
        base = ROOT / entry
        files = [base] if base.is_file() else sorted(
            f for f in base.rglob("*") if f.suffix in (".md", ".yaml", ".py"))
        for f in files:
            for e in source_errors(f.read_text(), headings, incidents):
                bad.append(f"{f.relative_to(ROOT)}: {e}")
    return bad


EVIDENCE_LINE = re.compile(r"^- \*\*Evidence files:\*\* `(evidence/part3/[^`/]+/)`", re.M)


def check_evidence():
    """evidence/README.md rule 8: every Part 3 incident ends with an `Evidence files` line whose
    directory exists and holds a MANIFEST.md."""
    text = (ROOT / ESSAYS["P3"]).read_text()
    heads = list(re.finditer(r"^## (\d+)\. .+$", text, re.M))
    bad = []
    for k, h in enumerate(heads):
        stop = heads[k + 1].start() if k + 1 < len(heads) else len(text)
        section = text[h.start():stop].split("\n## ", 1)[0] if k + 1 == len(heads) else text[h.start():stop]
        found = EVIDENCE_LINE.findall(section)
        if not found:
            bad.append(f"incident {h.group(1)}: no Evidence files line")
        for d in found:
            if not (ROOT / d / "MANIFEST.md").is_file():
                bad.append(f"incident {h.group(1)}: {d}MANIFEST.md missing")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--strict", action="store_true", help="declared gaps fail")
    args = ap.parse_args()

    files = [f.resolve() for f in args.files] or sample_files()
    failed = 0
    for f in files:
        rep = check_file(f, args.strict)
        name = f.relative_to(ROOT) if f.is_relative_to(ROOT) else f
        status = "FAIL" if rep.errors else "ok"
        extra = f"  ({len(rep.gaps)} declared gaps)" if rep.gaps else ""
        print(f"{status:4} {name}{extra}")
        for inv, msg in rep.errors:
            print(f"     [{inv}] {msg}")
        if rep.gaps and not rep.errors:
            for where, why in rep.gaps:
                print(f"     gap  {where}: {why}")
        failed += bool(rep.errors)

    if not args.files:
        print("self-test (each fixture must fire its invariant):")
        ok, n = self_test()
        failed += not ok
        bad = check_links()
        print(f"markdown links: {len(bad)} broken")
        for b in bad:
            print(f"     broken  {b}")
        failed += bool(bad)
        stale = check_sources()
        print(f"source tags: {len(stale)} stale")
        for b in stale:
            print(f"     stale   {b}")
        failed += bool(stale)
        missing = check_evidence()
        print(f"evidence archive: {len(missing)} missing")
        for b in missing:
            print(f"     missing {b}")
        failed += bool(missing)

    print("PASS" if not failed else f"FAIL ({failed})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
