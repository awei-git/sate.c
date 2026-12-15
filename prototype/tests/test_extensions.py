"""Tests for what Parts 1 and 2 name beyond the single manager-led run.
Run from prototype/:  python -m pytest -q"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import pytest
import yaml

from satec.engine.hurm.human import ScriptedHuman
from satec.engine.hurm.runtime import liveness
from satec.engine.hurm.tooluse import Tool
from satec.engine.records import Assignment, ToolTimeout
from satec.project import open_system

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "examples" / "research-assistant"


def copy_example(tmp_path, edits=None) -> Path:
    dst = tmp_path / "example"
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns("expected-output.txt"))
    for rel, fn in (edits or {}).items():
        p = dst / rel
        d = yaml.safe_load(p.read_text())
        fn(d)
        p.write_text(yaml.safe_dump(d, sort_keys=False))
    return dst / "project.yaml"


def build(project, state, **kw):
    lines = []
    p = yaml.safe_load(Path(project).read_text())
    human = ScriptedHuman(p["hurm"]["human"]["authorities"], script=kw.pop("script", None),
                          stop_at=kw.pop("stop_at", ()), pause_at=kw.pop("pause_at", ()))
    return open_system(project, state, human=human, emit=lines.append, **kw), lines


def probes(s):
    p = s.runtime.dir / "probes.jsonl"
    return [json.loads(ln) for ln in p.read_text().splitlines()]


def once(d):
    d["lifecycle"].update(improve_n=1)


def small_tokens(d):
    d["input"]["budget"]["lines"][0] = {"dimension": "tokens", "warning": 50, "hard_cap": 10**6}


def no_package(d):
    h = d["hurm"]["human"]
    h["permission_package"] = [x for x in h["permission_package"] if not x.startswith("run-writeback")]


def task(s, agent="writer", tid="T-x"):
    kind = {"worker": "task", "orchestrator": "goal"}[s.agents[agent].role.name]
    return Assignment(tid, "owner", agent, kind, s.project.goal, [c["id"] for c in s.project.criteria])


# ---------------------------------------------------------------- the human's choices


def test_the_human_may_modify_an_adoption_and_runtime_checks_it_again(tmp_path):
    want = {"cover_all_sources": True, "max_points": 3}
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state",
                     script={"adopt summarize": {"choice": "modify", "modified": {"params": want}}})
    assert s.run().status == "delivered"
    assert s.memory.definition("definitions", "summarize") == {"version": "v2", "params": want}
    assert any("final check of the version owner modified" in ln for ln in lines)
    assert s.gate.records[0]["outcome"] == "adopted, as modified by owner"
    v2 = s.memory.definition_history("definitions", "summarize")[-1]
    assert json.loads(v2["record"])["modified_by"] == "owner"


def test_a_modified_adoption_that_regresses_is_not_written(tmp_path):
    bad = {"cover_all_sources": False, "max_points": 0}
    s, _ = build(EXAMPLE / "project.yaml", tmp_path / "state",
                 script={"adopt summarize": {"choice": "modify", "modified": {"params": bad}}})
    s.run()
    assert s.memory.definition("definitions", "summarize")["version"] == "v1"
    assert s.gate.records[0]["outcome"] == "modified version rejected by final check"


def test_the_human_may_modify_a_write_back_and_leave_an_instruction(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": lambda d: (once(d), no_package(d))})
    note = "cite the incident note first"
    s, _ = build(proj, tmp_path / "state",
                 script={"writeback": {"choice": "modify", "modified": {"instruction": note}}})
    s.run()
    state = s.memory.read_state("restore-point", "writer")
    assert state["instruction"] == note and state["human_modified"]["by"] == "owner"
    log = (s.memory.dir / "run-log" / f"{state['last_run']}.md").read_text()
    assert "Modified at write-back by owner" in log and note in log
    s2, lines = build(proj, tmp_path / "state")
    s2.run()
    assert any("instruction left at the last write-back: " + note in ln for ln in lines)


def test_at_a_budget_warning_the_plan_can_be_narrowed(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": small_tokens})
    s, lines = build(proj, tmp_path / "state", script={"budget_warning": "narrow"})
    out = s.run()
    assert any(e["event"] == "narrowed" for e in s.runtime.budget.events)
    assert out.status == "partial"                       # the rejected draft is not revised
    assert "no further revision" in out.verdict.reason
    assert not any(c.tool == "web.fetch" for c in s.agents["writer"].iface.log)   # nothing optional
    assert s.gate.records == []                          # and no improvement step
    assert len([p for p in probes(s) if p["agent"] == "writer"]) == 1


def test_at_a_budget_warning_partial_work_can_be_returned(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": small_tokens})
    s, _ = build(proj, tmp_path / "state", script={"budget_warning": "partial"})
    out = s.run()
    writer = [p for p in probes(s) if p["agent"] == "writer"][0]
    assert writer["status"] == "partial" and writer["error_class"] == "budget.return_partial"
    assert out.status == "blocked" and out.artifact["partial"]["text"].startswith("- ")


def test_a_pause_resumes_in_place(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": once})
    s, _ = build(proj, tmp_path / "state", pause_at=("writer:eval",))
    assert s.run().status == "delivered"
    points = [d["point"] for d in s.human.decisions]
    assert "pause at writer:eval" in points and "after the pause at writer:eval" in points
    assert len([p for p in probes(s) if p["agent"] == "writer"]) == 2   # no run was restarted


def test_a_hibernated_run_wakes_with_its_attempt_and_feedback(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": once})
    s, _ = build(proj, tmp_path / "state", pause_at=("coordinator:act#2",),
                 script={"pause": "hibernate"})
    out = s.run()
    assert out.status == "hibernated" and out.error_class == "human.hibernate"
    cp = s.memory.read_state("restore-point", "coordinator")["hibernated"]
    assert cp["attempt"] == 1 and cp["feedback"][0]["criterion"] == "C2"
    s2, lines = build(proj, tmp_path / "state")
    out2 = s2.run()
    assert out2.status == "delivered"
    assert any("woke from hibernation" in ln and "1 feedback item(s)" in ln for ln in lines)
    assert any("plan (attempt 2)" in ln for ln in lines if "coordinator" in ln)
    assert len([p for p in probes(s2) if p["agent"] == "writer"]) == 2   # one before, one after
    assert "hibernated" not in s2.memory.read_state("restore-point", "coordinator")


# ---------------------------------------------------------------- Act replans


def test_act_replans_when_reality_contradicts_the_plan(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": once})
    s, lines = build(proj, tmp_path / "state")
    read = s.registry.get("corpus.read")
    fn = read.fn

    def gone(ctx, doc):
        if doc == "retries":
            raise FileNotFoundError("no document 'retries' in the corpus")
        return fn(ctx, doc)
    read.fn = gone
    w = s.agents["writer"]
    from satec.engine.core import StageContext
    from satec.engine import methods
    a = task(s)
    ctx = StageContext(w, w.create(a), a, attempt=1)
    cand = methods.produce(ctx)
    (replan,) = cand.notes["plan"]["replans"]
    assert replan["expected"] == "retries is readable" and "continue without" in replan["change"]
    assert "retries:" not in cand.artifact["text"]
    assert any("replan: the plan expected retries" in ln for ln in lines)


# ---------------------------------------------------------------- Runtime: isolation, liveness


def isolated(d):
    d["hurm"]["runtime"]["isolation"] = "process"
    d["hurm"]["tooluse"]["whitelist"].append({"tool": "test.tool", "mode": "observe",
                                              "config": {"timeout_s": 0.4}})


def allow_test_tool(d):
    d["hurm"]["tooluse"]["allow"].append("test.tool")


@pytest.mark.skipif(not hasattr(os, "fork"), reason="process isolation needs fork")
def test_a_call_past_its_timeout_is_killed_and_cannot_touch_this_process(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": isolated, "agents/writer.yaml": allow_test_tool})
    s, _ = build(proj, tmp_path / "state")
    touched = []

    def tool(ctx, forever=False):
        touched.append(os.getpid())
        while forever:
            time.sleep(0.05)
        return {"pid": os.getpid()}
    s.registry.register(Tool("test.tool", "observe", tool))
    w = s.agents["writer"]
    rec = w.create(task(s))
    got = w.iface.call(rec.run_id, "test.tool")
    assert got["pid"] != os.getpid() and touched == []          # ran elsewhere; our memory is ours
    with pytest.raises(ToolTimeout, match="process was killed"):
        w.iface.call(rec.run_id, "test.tool", forever=True)
    (pid,) = s.runtime.killed
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)                                          # the stuck call is gone


@pytest.mark.skipif(not hasattr(os, "fork"), reason="process isolation needs fork")
def test_the_example_runs_with_every_tool_call_in_its_own_process(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": lambda d: d["hurm"]["runtime"].update(
        isolation="process")})
    s, _ = build(proj, tmp_path / "state")
    assert s.run().status == "delivered"


def test_a_silent_agent_is_absent_not_idle(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": once})
    s, _ = build(proj, tmp_path / "state")
    s.run()
    assert {r["state"] for r in liveness(tmp_path / "state")} == {"idle"}
    s.runtime.clock = lambda: 1000.0
    s.runtime.beat("writer", "r900-writer", "act", "T900")       # mid-run, then silence
    rows = {r["agent"]: r for r in liveness(tmp_path / "state", now=1010.0, stale_after_s=60)}
    assert rows["writer"]["state"] == "alive"
    rows = {r["agent"]: r for r in liveness(tmp_path / "state", now=2000.0, stale_after_s=60)}
    assert rows["writer"]["state"] == "absent" and rows["writer"]["task"] == "T900"
    assert rows["checker"]["state"] == "idle"


# ---------------------------------------------------------------- budgets carried by assignments


def test_an_assignment_carries_its_share_and_the_return_reports_it(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": lambda d: (
        once(d), d["interactions"].update(assignment_budget={"tokens": 5000}))})
    s, lines = build(proj, tmp_path / "state")
    assert s.run().status == "delivered"
    assert any("T2 coordinator -> writer (task)" in ln and "budget tokens<=5000" in ln for ln in lines)
    row = next(r for r in s.contact.returns if r["task"] == "T2")
    assert row["budget"]["tokens"]["share"] == 5000 and 0 < row["budget"]["tokens"]["spent"] < 5000


def test_a_run_that_spends_its_share_stops_and_the_system_goes_on(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": lambda d: (
        once(d), d["interactions"].update(assignment_budget={"tokens": 100}))})
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    writer = [p for p in probes(s) if p["agent"] == "writer"][0]
    assert writer["error_class"] == "budget.assignment" and writer["status"] != "delivered"
    assert s.runtime.budget.stopped is None            # the system's hard cap was not touched
    assert out.status in ("blocked", "partial")
    assert any("spent its tokens share" in ln for ln in lines)


# ---------------------------------------------------------------- pools, parallel work, waits


def pool(n, fan=None):
    def edit(d):
        next(a for a in d["agents"] if a["id"] == "writer")["pool"] = n
        d["lifecycle"].update(improve_n=1)
        d["interactions"].update(fan_out_max=4)
    return edit


def fan_out(n):
    return lambda d: d["stages"]["act"].update(fan_out=n)


def slow_reads(s, seconds):
    read = s.registry.get("corpus.read")
    fn = read.fn

    def slow(ctx, doc):
        time.sleep(seconds)
        return fn(ctx, doc)
    read.fn = slow


def test_a_role_may_be_a_pool(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": pool(2)})
    s, _ = build(proj, tmp_path / "state")
    assert sorted(a for a in s.agents if a.startswith("writer")) == ["writer.1", "writer.2"]
    assert s.run().status == "delivered"
    writers = [p["agent"] for p in probes(s) if p["role"] == "worker"]
    assert writers == ["writer.1", "writer.1"]         # the member that drafted it revises it
    assert s.contact.handoffs == []
    assert (s.memory.dir / "restore-point" / "writer.1.json").exists()   # each has its own state


def test_a_handoff_names_the_contexts_built_on_the_old_owners_work(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": lambda d: (
        pool(2)(d), d["interactions"].update(failed_assignment="handoff"))})
    s, lines = build(proj, tmp_path / "state")
    w, create, n = s.agents["writer.1"], s.agents["writer.1"].create, []

    def dies_on_the_revision(a):
        n.append(a.task_id)
        if len(n) == 2:
            from satec.engine.records import BindingError
            raise BindingError("store unreachable at Create")
        return create(a)
    w.create = dies_on_the_revision
    assert s.run().status == "delivered"
    (h,) = s.contact.handoffs
    assert (h["from"], h["to"]) == ("writer.1", "writer.2")
    assert h["refresh"] == ["checker"]                 # its verdict was on writer.1's draft
    assert any("contexts to refresh: checker" in ln for ln in lines)


def test_fan_out_runs_in_parallel_and_prints_in_assignment_order(tmp_path):
    edits = {"project.yaml": pool(2), "agents/coordinator.yaml": fan_out(2)}
    proj = copy_example(tmp_path, edits)

    def run(state):
        s, lines = build(proj, tmp_path / state)
        slow_reads(s, 0.25)
        t0 = time.monotonic()
        out = s.run()
        return s, lines, out, time.monotonic() - t0
    s, lines, out, took = run("a")
    assert out.status == "delivered"
    first = [p for p in probes(s) if p["role"] == "worker"][:2]
    assert {p["agent"] for p in first} == {"writer.1", "writer.2"}
    assert {p["run_id"] for p in first} == {"r002-writer.1", "r003-writer.2"}
    assert any("fan-out: T2 by writer.1 -> reject, T3 by writer.2 -> reject; kept T2" in ln
               for ln in lines)
    # each writer reads 3 documents at 0.25 s: two attempts of two writers, one after another,
    # would take 4 x 0.75 = 3.0 s; in parallel, 2 x 0.75 = 1.5 s
    assert took < 2.4
    _, again, _, _ = run("b")
    strip = lambda ls: [ln for ln in ls if "elapsed" not in ln and "cost" not in ln]
    assert strip(lines) == strip(again)                # the order does not depend on the threads


def test_fan_out_is_bounded(tmp_path):
    edits = {"project.yaml": lambda d: (pool(3)(d), d["interactions"].update(fan_out_max=2)),
             "agents/coordinator.yaml": fan_out(3)}
    s, _ = build(copy_example(tmp_path, edits), tmp_path / "state")
    s.run()
    assert any(r.status == "refused" and "fan-out bound 2" in r.note for r in s.contact.receipts)


def test_a_run_not_back_in_time_is_cancelled_and_stops(tmp_path):
    edits = {"project.yaml": lambda d: (pool(2)(d), d["interactions"].update(
        wait_max_s=0.6, cancel_grace_s=5)), "agents/coordinator.yaml": fan_out(2)}
    s, lines = build(copy_example(tmp_path, edits), tmp_path / "state")
    read = s.registry.get("corpus.read")
    fn = read.fn

    def stuck_for_one(ctx, doc):
        if ctx.agent == "writer.2":
            time.sleep(0.4)                            # 3 documents: 1.2 s, past the wait
        return fn(ctx, doc)
    read.fn = stuck_for_one
    out = s.run()
    assert any("T3 not back from writer.2 within 0.6s: cancelled; the run stopped at its next "
               "stage boundary" in ln for ln in lines)
    cancelled = [p for p in probes(s) if p["error_class"] == "run.cancelled"]
    # both of writer.2's attempts (the first draft and the revision) ran past the wait
    assert {p["agent"] for p in cancelled} == {"writer.2"}
    assert all(p["status"] != "delivered" for p in cancelled)
    assert not any("failed in transit" in ln or "abandoned" in ln for ln in lines)
    assert "writer.1" in out.artifact["owners"].values()   # the work that came back was used


def test_a_failed_child_run_is_retried_as_a_new_task(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": lambda d: (
        once(d), d["interactions"].update(failed_assignment="retry"))})
    s, lines = build(proj, tmp_path / "state")
    w, create, calls = s.agents["writer"], s.agents["writer"].create, []

    def flaky(a):
        calls.append(a.task_id)
        if len(calls) == 1:
            from satec.engine.records import BindingError
            raise BindingError("store unreachable at Create")
        return create(a)
    w.create = flaky
    assert s.run().status == "delivered"
    assert any("T2 failed in writer (create.refused): retried as T3" in ln for ln in lines) or \
        any("T2 failed in writer" in ln and "retried as T3" in ln for ln in lines)
    assert next(r for r in s.contact.returns if r["task"] == "T2")["status"] == "no_output"


def test_a_failed_task_is_handed_to_another_member_with_a_record(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": lambda d: (
        pool(2)(d), d["interactions"].update(failed_assignment="handoff"))})
    s, lines = build(proj, tmp_path / "state")
    w = s.agents["writer.1"]

    def dead(a):
        from satec.engine.records import BindingError
        raise BindingError("store unreachable at Create")
    w.create = dead
    out = s.run()
    (h,) = s.contact.handoffs[:1]
    assert (h["from"], h["to"], h["task"], h["as"]) == ("writer.1", "writer.2", "T2", "T3")
    assert s.contact.owners["T2"] == "handed off to writer.2 as T3"
    assert any("handoff: T2 leaves writer.1 for writer.2 as T3" in ln for ln in lines)
    assert next(r for r in s.contact.receipts if r.task_id == "T3").owner == "writer.2"
    assert next(r for r in s.contact.returns if r["task"] == "T3")["status"] == "delivered"


# ---------------------------------------------------------------- assemblies without a manager


def chain(kind):
    def edit(d):
        d["lifecycle"].update(improve_n=1)
        d["agents"] = [a for a in d["agents"] if a["id"] in ("writer", "checker")]
        if kind == "peer-led":
            d["agents"] = [a for a in d["agents"] if a["id"] == "writer"]
            d["agents"][0]["pool"] = 2
            d["interactions"].update(assembly="peer-led", chain=["writer", "writer"])
        else:
            d["interactions"].update(assembly="handoff", chain=["writer", "checker"])
        d.setdefault("prototype", {})["entry"] = "writer"
    return edit


def writer_may_pass_work(to, review=False):
    def edit(d):
        d["hurm"]["tooluse"]["allow"] += [f"agent.{to}"] + (["workspace.read"] if review else [])
    return edit


def test_handoff_assembly_passes_ownership_without_a_manager(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": chain("handoff"),
                                   "agents/writer.yaml": writer_may_pass_work("checker")})
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    assert "coordinator" not in s.agents
    assert out.status == "delivered" and out.artifact["verdict"] == "pass"
    assert out.artifact["assembly"] == "handoff" and out.artifact["rounds"] == 2
    assert [(h["from"], h["to"]) for h in s.contact.handoffs] == [("writer", "checker")] * 2
    assert s.contact.owners["T1"] == "handed off to checker as T2"
    assert all(r.admission_confirmed for r in s.contact.receipts)
    assert out.evidence.stamped_by == "interface"


def test_a_handoff_needs_the_receiver_on_the_senders_whitelist(tmp_path):
    from satec.engine.records import BindingError
    proj = copy_example(tmp_path, {"project.yaml": chain("handoff")})
    s, _ = build(proj, tmp_path / "state")
    with pytest.raises(BindingError, match="agent.checker is not on its whitelist"):
        s.run()


def peers(tmp_path, tools=("workspace.read",)):
    def allow(d):
        d["hurm"]["tooluse"]["allow"] += ["agent.writer", *tools]
    return copy_example(tmp_path, {"project.yaml": chain("peer-led"), "agents/writer.yaml": allow})


def test_peer_led_review_is_advice_and_same_family_agreement_is_correlated(tmp_path):
    s, lines = build(peers(tmp_path, ("workspace.read", "check.coverage")), tmp_path / "state")
    cover = s.registry.get("check.coverage")
    fn, seen = cover.fn, []

    def only_the_reviewer_looks(ctx, **kw):            # the producer's own check misses it
        got = fn(ctx, **kw)
        if ctx.agent == "writer.1":
            seen.append(got)
            return dict(got, passed=True, missing=[])
        return got
    cover.fn = only_the_reviewer_looks
    out = s.run()
    assert out.status == "delivered" and out.artifact["reviewed_by"] == "writer.2"
    assert out.artifact["rounds"] == 2 and out.artifact["review_evidence"] == "correlated"
    assert {p["role"] for p in probes(s)} == {"worker"}          # no Evaluator in this system
    assert any("writer.2 returned REJECT on T1: advice to a peer" in ln for ln in lines)
    assert any(a["evidence"] == "correlated" for a in s.contact.agreements)
    assert len(s.contact.traces) >= 1                            # the first round's conflict is kept
    kinds = [ln for ln in lines if "(review)" in ln]
    assert kinds and all("admission_confirmed=True" in ln for ln in kinds)


def test_a_peer_that_cannot_test_a_criterion_abstains_and_a_human_is_asked(tmp_path):
    s, lines = build(peers(tmp_path), tmp_path / "state")
    out = s.run()
    assert out.status == "partial" and out.artifact["verdict"] == "abstain"
    assert any("writer.2 abstained on T1" in ln and "held for owner" in ln for ln in lines)
    assert len([p for p in probes(s)]) == 2                      # no pointless further rounds


def test_a_worker_takes_review_work_only_in_a_peer_led_system(tmp_path):
    s, _ = build(EXAMPLE / "project.yaml", tmp_path / "state")
    a = Assignment("T9", "owner", "writer", "review", s.project.goal,
                   [c["id"] for c in s.project.criteria])
    assert not s.agents["writer"].iface.admit(a).admission_confirmed


# ---------------------------------------------------------------- recursion and the auditor


def parent_project(tmp_path, budget=None, access=("probes", "run-log")) -> Path:
    """A parent system whose only worker calls the research assistant as one scoped tool."""
    child = copy_example(tmp_path / "child", {"project.yaml": once})
    proj = copy_example(tmp_path / "parent", {
        "project.yaml": lambda d: (
            once(d),
            d["hurm"]["tooluse"]["whitelist"].extend([
                {"tool": "system.research", "mode": "delegate",
                 "config": {"project": str(child), **({"budget": budget} if budget else {})}},
                {"tool": "auditor.outside", "mode": "observe", "config": {"access": list(access)}}])),
        "agents/coordinator.yaml": lambda d: d["hurm"]["tooluse"]["allow"].append("system.research"),
    })
    return proj


def test_a_system_is_called_as_a_scoped_tool_and_returns_stamped_evidence(tmp_path):
    s, lines = build(parent_project(tmp_path), tmp_path / "state")
    c = s.agents["coordinator"]
    rec = c.create(task(s, "coordinator"))
    got = c.iface.call(rec.run_id, "system.research")
    assert got["status"] == "delivered" and got["evidence"]["stamped_by"] == "interface"
    assert got["system"] == s.project.name and got["spent"]["tokens"] > 0
    assert s.runtime.budget.spent["tokens"] == got["spent"]["tokens"]     # the caller paid
    assert (s.memory.dir / "children" / "research" / "runtime" / "probes.jsonl").exists()
    assert any(ln.lstrip().startswith("| [S coordinator] Create") for ln in lines)
    with pytest.raises(Exception, match="whitelist"):                     # scoped: not for the writer
        w = s.agents["writer"]
        w.iface.call(w.create(task(s)).run_id, "system.research")


def test_the_called_system_runs_inside_the_budget_the_caller_grants(tmp_path):
    s, _ = build(parent_project(tmp_path, budget={"tokens": 300}), tmp_path / "state")
    c = s.agents["coordinator"]
    got = c.iface.call(c.create(task(s, "coordinator")).run_id, "system.research")
    assert got["status"] != "delivered"
    assert got["evidence"]["error_class"] in ("budget.hard_cap", "act.blocked", "error.unhandled")
    child = s.children["system.research"][0]
    assert child.runtime.budget.stopped and child.runtime.budget.lines["tokens"].hard_cap == 300


def test_an_auditor_sees_only_what_the_project_file_declares(tmp_path):
    s, _ = build(parent_project(tmp_path), tmp_path / "state")
    s.run()
    rep = s.audit("outside")
    by = {c["id"]: c["result"] for c in rep["checks"]}
    assert by["A1"] == by["A2"] == by["A3"] == "pass"
    assert by["A4"] == by["A5"] == "not examined" and rep["examined"] == 3
    assert rep["read"] == ["probes", "run-log"]
    full, _ = build(parent_project(tmp_path / "x", access=(
        "probes", "run-log", "definitions", "restore-point")), tmp_path / "state2")
    full.run()
    assert {c["result"] for c in full.audit("outside")["checks"]} == {"pass"}


def test_the_auditor_reports_a_delivery_that_was_never_checked(tmp_path):
    from satec.audit import audit
    s, _ = build(EXAMPLE / "project.yaml", tmp_path / "state")
    s.run()
    p = s.runtime.dir / "probes.jsonl"
    rows = [json.loads(ln) for ln in p.read_text().splitlines()]
    rows[1]["eval_result"] = None                      # someone marked it delivered by hand
    rows[1]["status"] = "delivered"
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    rep = audit(tmp_path / "state", ["probes"])
    assert rep["failed"] == ["A2"]


# ---------------------------------------------------------------- consensus


def mirrored(n):
    def edit(d):
        d["lifecycle"].update(improve_n=1)
        next(s for s in d["hurm"]["memory"]["sources"] if s["id"] == "restore-point")["mirrors"] = n
    return edit


def test_when_stores_disagree_one_state_is_bound_with_its_provenance(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": mirrored(2)})
    s, _ = build(proj, tmp_path / "state")
    s.run()
    copies = [tmp_path / "state" / d / "writer.json"
              for d in ("restore-point", "restore-point.mirror-1", "restore-point.mirror-2")]
    assert len({c.read_text() for c in copies}) == 1            # a write reaches every store
    stale = json.loads(copies[0].read_text())
    stale.update(status="blocked", last_run="r000-writer")
    copies[0].write_text(json.dumps(stale))                     # one store falls out of step
    s2, lines = build(proj, tmp_path / "state")
    got = s2.memory.consensus("restore-point", "writer")
    assert not got["agreed"] and got["value"]["status"] == "delivered"
    assert got["chosen"] == ["restore-point.mirror-1", "restore-point.mirror-2"]
    assert got["rejected"] == ["restore-point"]
    s2.run()
    assert any("the stores disagree about writer's state" in ln and "Consensus is not proof" in ln
               for ln in lines)
    assert s2.memory.provenance[0]["rejected"] == ["restore-point"]


def two_owners(rule):
    def edit(d):
        h = d["hurm"]["human"]
        h["authorities"].append({"id": "second", "holds": ["adopt_rollback"]})
        h["consensus"] = rule
    return edit


@pytest.mark.parametrize("rule,adopted", [("unanimous", False), ("precedence", True)])
def test_several_humans_one_binding_with_every_answer_kept(tmp_path, rule, adopted):
    proj = copy_example(tmp_path, {"project.yaml": two_owners(rule)})
    s, _ = build(proj, tmp_path / "state", script={"adopt summarize@second": "reject"})
    s.run()
    assert (s.memory.definition("definitions", "summarize")["version"] == "v2") is adopted
    (p,) = s.human.provenance
    assert p["answers"] == [{"authority": "owner", "choice": "approve"},
                            {"authority": "second", "choice": "reject"}]
    assert p["rule"] == rule and p["agreed"] is False
    assert p["bound"] == ("approve" if adopted else "reject")


# ---------------------------------------------------------------- decay and expiring claims


def retain(runs):
    def edit(d):
        d["lifecycle"].update(improve_n=1)
        for src in d["hurm"]["memory"]["sources"]:
            if src["id"] in ("workspace", "run-log"):
                src["retain"] = {"runs": runs}
    return edit


def test_memory_forms_decay_at_different_rates(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": retain(5)})
    state = tmp_path / "state"
    for _ in range(2):
        s, lines = build(proj, state)
        s.run()
    assert not any(ln.startswith("[M] workspace keeps") for ln in lines)
    logs = len(list((state / "run-log").glob("*.md")))
    s, lines = build(proj, state)
    s.run()
    assert any(ln.startswith("[M] workspace keeps the last 5 runs: deleted") for ln in lines)
    assert any(ln.startswith("[M] run-log keeps the last 5 runs: archived") for ln in lines)
    assert not (state / "workspace" / "r001-coordinator").exists()      # working context: gone
    assert (state / "run-log" / "archive" / "r001-coordinator.md").exists()   # the log: kept aside
    assert len(list((state / "run-log").glob("*.md"))) < logs + 5
    assert s.memory.definition("definitions", "summarize")["version"] == "v1"  # definitions stay
    assert (state / "restore-point" / "writer.json").exists()                  # state stays


def expiring(seconds):
    def edit(d):
        d["lifecycle"].update(improve_n=1)
        next(s for s in d["hurm"]["memory"]["sources"]
             if s["id"] == "restore-point")["claims_expire_after_s"] = seconds
    return edit


def test_an_old_status_claim_is_renewed_only_if_its_evidence_still_holds(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": expiring(3600)})
    state = tmp_path / "state"
    s, _ = build(proj, state)
    s.run()
    art = s.memory.read_state("restore-point", "writer")["artifact"]
    later = time.time() + 7200

    def restore(change=None):
        s2, lines = build(proj, state)
        s2.runtime.clock = lambda: later
        if change:
            change()
        return s2.agents["writer"].restore(), lines
    got, lines = restore()
    assert got["claim"]["renewed"] is True and "T2" not in got["owed"]
    assert any("still matches: claim renewed" in ln for ln in lines)
    got, lines = restore(lambda: Path(art["path"]).write_text("edited after delivery\n"))
    assert got["claim"]["renewed"] is False and got["owed"] == [got["state"]["task"]]
    assert any("claim expired" in ln and "counted as owed" in ln for ln in lines)
    s3, _ = build(proj, state)                                    # inside the window: no re-check
    assert "claim" not in s3.agents["writer"].restore()


# ---------------------------------------------------------------- the scheduler


def test_the_queue_runs_what_is_due_and_repeats_what_recurs(tmp_path):
    from satec.schedule import Scheduler
    proj = copy_example(tmp_path, {"project.yaml": once})
    now = [1000.0]
    lines = []
    q = Scheduler(tmp_path / "q", clock=lambda: now[0], emit=lines.append)
    q.submit(proj, name="daily", every_s=60)
    q.submit(proj, name="later", not_before=5000)
    mk = lambda project, state: build(project, state)[0]
    assert [r["name"] for r in q.tick(mk)] == ["daily"]
    rows = {r["name"]: r for r in q.entries()}
    assert rows["daily"]["status"] == "queued" and rows["daily"]["due"] == 1060.0
    assert rows["daily"]["history"][0]["status"] == "delivered"
    assert rows["later"]["status"] == "queued" and rows["later"]["history"] == []
    assert q.tick(mk) == []                                       # nothing is due yet
    now[0] = 1061.0
    assert [r["name"] for r in q.tick(mk)] == ["daily"]
    assert len({h["run"] for h in q.entries()[0]["history"]}) == 2   # the second run restored


def test_a_failing_entry_is_retried_a_bounded_number_of_times(tmp_path):
    from satec.schedule import Scheduler
    proj = copy_example(tmp_path, {"project.yaml": lambda d: (once(d), d["input"]["budget"][
        "lines"].__setitem__(0, {"dimension": "tokens", "warning": 50, "hard_cap": 100}))})
    q = Scheduler(tmp_path / "q", emit=lambda m: None, max_attempts=2)
    q.submit(proj, name="tight")
    mk = lambda project, state: build(project, state)[0]
    q.tick(mk)
    assert q.entries()[0]["status"] == "retry"
    q.tick(mk)
    assert q.entries()[0]["status"] == "failed" and q.entries()[0]["attempts"] == 2
    assert q.tick(mk) == []


def test_a_silent_lock_holder_is_counted_as_absent(tmp_path):
    from satec.schedule import Scheduler
    proj = copy_example(tmp_path, {"project.yaml": once})
    now, lines = [1000.0], []
    q = Scheduler(tmp_path / "q", clock=lambda: now[0], lock_window_s=300, emit=lines.append)
    q.submit(proj, name="job")
    q.lock.write_text(json.dumps({"holder": "pid-1", "beat": 900.0}))
    mk = lambda project, state: build(project, state)[0]
    assert q.tick(mk) == [] and "starts nothing" in lines[-1]      # 100 s ago: alive
    now[0] = 1300.0
    assert len(q.tick(mk)) == 1                                    # 400 s ago: absent
    assert any("counted as absent; lock taken over" in ln for ln in lines)
    assert not q.lock.exists()


# ---------------------------------------------------------------- a role's own Improve


def worker_improves(d):
    d["stages"]["improve"] = {"target": ["skills", "working_methods"], "steps": 2,
                              "method": "improve_own_method",
                              "proposal_target": {"source": "definitions", "key": "summarize"}}
    d["hurm"]["tooluse"]["allow"] += ["agent.checker"]
    d["hurm"]["memory"]["write"]["items"] += ["definitions", "case-law"]


def test_a_worker_improves_its_own_method_through_the_same_gate(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": chain("handoff"),
                                   "agents/writer.yaml": worker_improves})
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    assert out.status == "delivered" and "evolver" not in s.agents
    (rec,) = s.gate.records
    assert rec["outcome"] == "adopted" and rec["proposer"] == "writer" if "proposer" in rec else True
    v2 = s.memory.definition_history("definitions", "summarize")[-1]
    assert v2["version"] == "v2" and v2["proposal"].endswith("-writer") and v2["authorized_by"] == "owner"
    assert any("[R] final check" in ln for ln in lines)             # Runtime checked it
    assert any("[H owner] adopt summarize: approve" in ln for ln in lines)   # the human authorized


def test_a_worker_without_the_write_scope_cannot_adopt_its_own_change(tmp_path):
    def no_scope(d):
        worker_improves(d)
        d["hurm"]["memory"]["write"]["items"] = ["run-log", "restore-point"]
    proj = copy_example(tmp_path, {"project.yaml": chain("handoff"), "agents/writer.yaml": no_scope})
    s, _ = build(proj, tmp_path / "state")
    s.run()
    assert s.memory.definition("definitions", "summarize")["version"] == "v1"
    assert s.gate.records[0]["outcome"] == "sent to owner"


# ---------------------------------------------------------------- commutation, artifact exchange


def two_systems(tmp_path):
    from satec.engine.interaction import Commutation
    a, _ = build(EXAMPLE / "project.yaml", tmp_path / "a")
    a.run()                                                       # A learns: summarize@v2
    proj_b = copy_example(tmp_path / "b-proj", {"project.yaml": lambda d: (
        once(d), d.update(name="research-assistant-b"))})
    b, lines = build(proj_b, tmp_path / "b")
    return Commutation(), a, b, lines


def test_what_arrives_by_commutation_is_a_proposal_and_keeps_its_origin(tmp_path):
    x, a, b, lines = two_systems(tmp_path)
    assert b.memory.definition("definitions", "summarize")["version"] == "v1"
    packet = x.offer(a, "definitions", "summarize")
    assert packet["origin"] == {"system": a.project.name, "version": "v2", "authorized_by": "owner"}
    got = x.receive(b, packet, via="evolver")
    assert got["version"] == "v2" and got["params"] == packet["params"]
    assert any("[R] final check" in ln for ln in lines)             # B's Runtime, B's cases
    assert any("[H owner] adopt summarize: approve" in ln for ln in lines)   # B's human
    lin = x.lineage(b, "definitions", "summarize")
    assert lin[-1] == {"version": "v2", "own": False, "origin": f"{a.project.name}@v2"}
    assert x.shared_origin(a, b, "definitions", "summarize") == f"{a.project.name}@v2"
    law = b.memory.read_state("case-law", "cases")["cases"]
    assert law and all(c["origin_system"] == a.project.name for c in law)
    assert x.receive(b, x.offer(a, "definitions", "summarize"), via="evolver") is None


def test_the_receiver_may_refuse_what_it_is_offered(tmp_path):
    x, a, b, _ = two_systems(tmp_path)
    b.human.script["adopt summarize"] = "reject"
    assert x.receive(b, x.offer(a, "definitions", "summarize"), via="evolver") is None
    assert b.memory.definition("definitions", "summarize")["version"] == "v1"
    assert x.shared_origin(a, b, "definitions", "summarize") is None
    assert x.log[-1]["outcome"] == "not adopted"


def test_commutation_cannot_carry_a_change_past_the_receivers_scope(tmp_path):
    x, a, b, _ = two_systems(tmp_path)
    assert x.receive(b, x.offer(a, "definitions", "summarize"), via="writer") is None
    assert b.gate.records[-1]["outcome"] == "sent to owner"          # the writer may not write it


def test_workers_exchange_an_artifact_and_ownership_stays_put(tmp_path):
    proj = copy_example(tmp_path, {"project.yaml": pool(2),
                                   "agents/writer.yaml": lambda d: d["hurm"]["tooluse"][
                                       "allow"].append("agent.writer")})
    s, lines = build(proj, tmp_path / "state")
    w = s.agents["writer.1"]
    from satec.engine.core import StageContext
    a = task(s, "writer.1")
    ctx = StageContext(w, w.create(a), a, attempt=1)
    from satec.engine import methods
    art = methods.produce(ctx).artifact
    row = s.contact.give(ctx, "writer.2", art["path"])
    assert row["owner"] == "writer.1" and row["sha"] == art["sha"]
    copy = Path(row["artifact"])
    assert copy.read_text() == Path(art["path"]).read_text() and not os.access(copy, os.W_OK)
    with pytest.raises(PermissionError, match="not on its whitelist"):
        s.contact.give(ctx, "checker", art["path"])


# ---------------------------------------------------------------- operator signal, command line


def test_a_signal_left_by_the_operator_hibernates_a_running_system(tmp_path):
    from satec.__main__ import main as cli
    proj = copy_example(tmp_path, {"project.yaml": once})
    state = tmp_path / "state"
    s, lines = build(proj, state)
    assert cli(["signal", "hibernate", "--state", str(state), "--by", "owner"]) == 0
    out = s.run()
    assert out.status == "hibernated"
    assert any("signal from owner: hibernate" in ln for ln in lines)
    assert cli(["signal", "clear", "--state", str(state)]) == 0
    s2, _ = build(proj, state)
    assert s2.run().status == "delivered"


def test_command_line_alive_audit_and_queue(tmp_path, capsys):
    from satec.__main__ import main as cli
    proj = parent_project(tmp_path)
    state = tmp_path / "state"
    s, _ = build(proj, state)
    s.run()
    assert cli(["alive", "--state", str(state)]) == 0
    assert "idle" in capsys.readouterr().out
    assert cli(["audit", str(proj), "outside", "--state", str(state)]) == 0
    out = capsys.readouterr().out
    assert "A1 pass" in out and "A4 not examined" in out
    q = tmp_path / "q"
    assert cli(["queue", "add", str(proj), "--state", str(q), "--name", "job"]) == 0
    assert cli(["queue", "tick", "--state", str(q)]) == 0
    assert "job" in capsys.readouterr().out and '"status": "done"' in (q / "queue.json").read_text()


def test_the_console_human_can_modify_an_adoption(monkeypatch):
    from satec.engine.hurm.human import ConsoleHuman
    answers = iter(["modify", '{"max_points": 3, "cover_all_sources": true}'])
    monkeypatch.setattr("builtins.input", lambda _p: next(answers))
    h = ConsoleHuman([{"id": "owner", "holds": ["adopt_rollback", "authorization"]}],
                     emit=lambda m: None)
    d = h.authorize("adopt summarize", {})
    assert d.choice == "modify" and d.modified == {"params": {"max_points": 3, "cover_all_sources": True}}
