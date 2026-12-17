"""The seventeen invariants. Each one has at least one test here that fails when the mechanism
behind it is taken out.

    I-1   every write to governed memory enters through Adopt change
    I-2   the protected criteria are owned by a human and are in no agent's write scope
    I-3   the budget has a warning line and a hard cap; at the cap Runtime stops; only a human widens
    I-4   Create declares model, version, configuration version, seed and temperature; what the
          provider can hold is held; what was asked, what answered and what was held are recorded
    I-5   the eight probe fields are stamped by the interface, not reported by the agent
    I-6   every agent runs the one lifecycle; a role adds no stage
    I-7   regression cases are selected and run by Runtime, never by the agent under test
    I-8   an Evaluator cannot write the candidate; rejection and abstention are valid outputs
    I-9   a judge can fail a candidate only after calibration against cases a human judged
    I-10  a tool outside the whitelist is blocked, logged and held for a human
    I-11  an assignment is complete only when its receipt exists
    I-12  a status claim expires unless evidence inside a stated window backs it
    I-13  every write is read back; a call that returned is not a state
    I-14  an Evolver's change to the Human support is a recommendation, never an adoption
    I-15  every external call carries a timeout; a call that does not come back is a recovery case
    I-16  agreement between judges of one model family is recorded as correlated evidence
    I-17  every judgment point has a daily cap, a timeout and a default; an escalation ends in a freeze
"""
import copy
import json
import os
import sys
import time
from pathlib import Path

import yaml

import pytest
from conftest import ROOT, agent_spec, build, case, edit, recorded, run_case, source

import package as packages
from agent import STAGES, Agent
from hurm.human import Human
from hurm.memory import mint
from hurm.runtime import NOT_ENFORCED, Runtime
from hurm.tooluse import ToolContext
from records import PROBE_FIELDS, Assignment, Blocked, HardCap, Proposal, ReadbackMismatch, Timeout
from sate import improve


def errors(projects, name, change):
    return packages.check(edit(projects / name, change), projects / name)


def unanswered(system):
    path = system.hurm.human.dir / "unanswered.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


# -- I-1

def test_i1_a_write_with_no_ticket_is_refused(projects, tmp_path):
    memory = build(projects / "single-agent", tmp_path / "s").hurm.memory
    for not_a_ticket in (None, "run-writeback", {"kind": "run-writeback", "authorized_by": "owner"}):
        with pytest.raises(Blocked, match="Adopt change"):
            memory.commit(not_a_ticket, "results", "x.json", "{}")
    assert memory.names("results") == []


def test_i1_every_version_in_governed_memory_came_through_adopt_change(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    assert out.status == "accepted"
    memory, kinds = system.hurm.memory, set()
    for sid in memory.sources:
        for name in memory.names(sid):
            for version in memory.history(sid, name):
                kinds.add(version["kind"])
                assert version["kind"] in ("seed", "run-writeback", "reusable-change", "rollback")
                assert version["by"], f"{sid}/{name} {version['version']} has no author"
    assert kinds == {"seed", "run-writeback", "reusable-change"}
    assert memory.history("prompts", "writer")[-1]["by"] == "owner"


def test_i1_a_tool_is_handed_no_way_to_write_memory():
    assert set(ToolContext.__dataclass_fields__) == {"agent", "run_id", "task_id", "world", "workspace", "read"}


def test_i1_only_adopt_change_mints_a_ticket():
    callers = [p.relative_to(ROOT).as_posix() for p in (ROOT / "src").rglob("*.py")
               if "mint(" in p.read_text().replace("def mint(", "")]
    assert callers == ["src/sate/improve.py"]
    with pytest.raises(Blocked):
        mint("anything-else", "r1", "owner")


# -- I-2

def test_i2_the_protected_criteria_in_an_agents_write_scope_refuse_the_package(projects):
    found = errors(projects, "multi-agents", lambda p: agent_spec(p, "tuner")["recreate"]["writes"].append("criteria"))
    assert any("protected criteria" in e for e in found)


def test_i2_a_package_names_what_is_protected(projects):
    assert any("protected" in e for e in errors(projects, "template", lambda p: p["hurm"]["human"].update(protected=[])))


def test_i2_a_proposal_against_the_protected_criteria_is_refused_and_nothing_is_written(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={}, answers={"adopt_or_rollback": [{"choice": "approve"}]})
    before = system.hurm.memory.versions("criteria")
    result = improve.adopt(system.hurm, Proposal("p1", "tuner", "criteria", "max_words", "999"),
                           writes=["criteria", "prompts"])
    assert (result["adopted"], result["outcome"]) == (False, "refused")
    assert system.hurm.memory.versions("criteria") == before
    with pytest.raises(Blocked, match="protected"):
        system.hurm.memory.commit(mint("reusable-change", "p1", "owner"), "criteria", "max_words", "999")


# -- I-3

def tight(p):
    p["hurm"]["runtime"]["budget"][1].update(warning=1, hard_cap=2)      # model_calls; charge-once needs three


def test_i3_a_budget_line_needs_both_a_warning_line_and_a_hard_cap(projects):
    assert any("warning line and a hard cap" in e
               for e in errors(projects, "template", lambda p: p["hurm"]["runtime"]["budget"][0].pop("hard_cap")))
    assert any("no line for 'money_usd'" in e
               for e in errors(projects, "template", lambda p: p["hurm"]["runtime"]["budget"].pop(0)))


def test_i3_at_the_hard_cap_runtime_stops_and_the_warning_went_to_a_human_first(projects, tmp_path):
    edit(projects / "single-agent", tight)
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once")
    assert (out.status, out.probe.error_class) == ("stopped", "hard_cap")
    events = [e["event"] for e in system.hurm.runtime.budget.events]
    assert events == ["warning", "hard_cap"]
    asked = json.loads(next(system.hurm.human.dir.glob("*-budget_widen.question.json")).read_text())
    assert (asked["dimension"], asked["to"]) == ("model_calls", "owner")


def test_i3_only_a_humans_answer_moves_the_cap(projects, tmp_path):
    edit(projects / "single-agent", tight)
    widen = {"budget_widen": [{"choice": "widen", "modified": {"hard_cap": 6}}]}
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once", human=widen)
    assert out.status == "accepted"
    assert {"line": "model_calls", "event": "widened", "to": 6, "by": "owner"} in system.hurm.runtime.budget.events


def test_i3_a_widen_that_names_no_new_cap_is_no_answer(projects, tmp_path):
    edit(projects / "single-agent", tight)
    malformed = {"budget_widen": [{"choice": "widen", "hard_cap": 6}]}
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once", human=malformed)
    assert (out.status, out.probe.error_class) == ("stopped", "hard_cap")
    assert list(system.hurm.human.dir.glob("*.invalid.json"))


def test_i3_the_warning_asks_and_does_not_wait_and_an_answer_that_comes_before_the_cap_counts(tmp_path):
    from hurm.runtime import Budget
    spec = {"authorities": [{"id": "owner", "holds": ["budget_widen"]}], "protected": ["criteria"],
            "judgment_points": [{"point": "budget_widen", "daily_cap": 3, "timeout_s": 3600, "on_timeout": "freeze"}]}
    owner = Human(spec, tmp_path, None, sleep=lambda s: pytest.fail("the run waited for the human at a warning line"))
    budget = Budget([{"dimension": "model_calls", "warning": 1, "hard_cap": 2}], owner)
    budget.charge("model_calls", 2, "step 1")                       # over the warning line: asked, and on it goes
    asked = next(owner.dir.glob("*-budget_widen.question.json"))
    assert [e["event"] for e in budget.events] == ["warning"]
    Path(str(asked).replace(".question.json", ".answer.json")).write_text(
        json.dumps({"choice": "widen", "modified": {"hard_cap": 5}}))
    budget.charge("model_calls", 1, "step 2")                       # over the old cap: the answer has come
    assert budget.events[-1] == {"line": "model_calls", "event": "widened", "to": 5, "by": "owner"}
    with pytest.raises(HardCap):
        budget.charge("model_calls", 3, "step 3")                   # over the new cap: nothing more to find


def test_i3_a_caller_can_lower_a_cap_and_never_raise_it(projects, tmp_path):
    system = build(projects / "single-agent", tmp_path / "s", replies={})
    system.hurm.runtime.budget.reset({"money_usd": 99.0, "model_calls": 1})
    lines = system.hurm.runtime.budget.lines
    assert lines["money_usd"]["hard_cap"] == 0.5 and lines["model_calls"]["hard_cap"] == 1


# -- I-4

def test_i4_create_refuses_a_package_that_leaves_a_lock_open(projects):
    for key in ("model", "config_version", "seed", "temperature"):
        found = errors(projects, "template", lambda p: agent_spec(p, "agent")["recreate"].pop(key))
        assert any(f"`{key}` is missing" in e for e in found), key


def test_i4_what_create_fixed_does_not_move_during_the_run(projects, tmp_path):
    system = build(projects / "single-agent", tmp_path / "s", replies={})
    clerk = system.agents["clerk"]
    run = clerk.interface.open(Assignment("t1", "clerk", "human", {"order": "A-1", "amount": 5}))
    binding = clerk.recreate.run(clerk, run)
    assert (binding.requested["model"], binding.requested["version"]) == ("claude-haiku-5-5", "5.5")
    assert (binding.config_version, binding.seed, binding.temperature) == ("1", 7, 0)
    assert binding.definitions["prompts"] == {"clerk": "v1"}
    system.hurm.runtime.models["small"]["version"] = "9.9"
    system.hurm.memory.commit(mint("reusable-change", "p", "owner"), "prompts", "clerk", "new text")
    assert binding.requested["version"] == "5.5" and binding.definitions["prompts"] == {"clerk": "v1"}


def test_i4_the_binding_says_what_was_asked_what_answered_and_what_was_held(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once")
    bound = out.probe.bound_model
    assert bound["requested"] == {"id": "small", "model": "claude-haiku-5-5", "version": "5.5", "family": "claude"}
    assert bound["served"] == ["recorded"] * int(out.probe.cost["model_calls"])       # a recording answered, every call
    assert bound["enforced"]["model"] == bound["enforced"]["config_version"] == "enforced"
    for lock in ("version", "seed", "temperature"):                                 # the command takes no such flag
        assert bound["enforced"][lock] == NOT_ENFORCED, lock


@pytest.fixture
def claude_on_path(tmp_path, monkeypatch):
    """A `claude` that answers like `claude -p --output-format json`; SERVED(name) sets what its
    reply says answered."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "claude").write_text(f"#!/bin/sh\nexec {sys.executable} {ROOT / 'tests' / 'fixtures' / 'fake_claude.py'}\n")
    (bin_dir / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return lambda name: monkeypatch.setenv("FAKE_CLAUDE_SERVED", name)


def test_i4_served_is_read_from_the_reply_and_unknown_when_it_says_nothing(projects, tmp_path, claude_on_path):
    system = build(projects / "single-agent", tmp_path / "s", recorded_replies={})
    assert system.hurm.runtime.replies is None                                     # live: the command runs
    clerk = system.agents["clerk"]
    run = clerk.interface.open(Assignment("t1", "clerk", "human", {"order": "A-1", "amount": 5}))
    binding = clerk.recreate.run(clerk, run)
    assert binding.served == []                                                    # nothing has answered yet
    claude_on_path("claude-haiku-5-5-20261101")
    assert system.hurm.runtime.infer(binding, "hello") == "fine"
    claude_on_path("")
    system.hurm.runtime.infer(binding, "hello")
    assert binding.served == ["claude-haiku-5-5-20261101", "unknown"]              # never the provider's name
    assert binding.requested["model"] == "claude-haiku-5-5"


def test_i4_the_next_create_binds_the_adopted_version(projects, tmp_path):
    system, _ = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    logs = [system.hurm.memory.read("log", n) for n in system.hurm.memory.names("log") if n.startswith("writer-")]
    bound = ['"writer": "v2"' in text for text in logs]
    assert bound == [False, True]


def test_i4_a_different_input_has_a_different_fingerprint(projects, tmp_path):
    a = run_case(projects / "single-agent", tmp_path / "a", "charge-once")[1]
    b = run_case(projects / "single-agent", tmp_path / "b", "already-charged")[1]
    again = run_case(projects / "single-agent", tmp_path / "c", "charge-once")[1]
    assert a.probe.input_fingerprint == again.probe.input_fingerprint != b.probe.input_fingerprint


# -- I-5

def test_i5_the_probe_has_the_eight_fields_and_the_agent_fills_none(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    claimed = {"order": "A-17", "charged": 30, "cost": {"money_usd": -5}, "tool_calls": [], "eval_result": "perfect"}
    c["replies"]["clerk"][-1] = {"artifact": claimed}
    system = build(projects / "single-agent", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    assert tuple(out.probe.__dataclass_fields__) == PROBE_FIELDS
    assert [t["name"] for t in out.probe.tool_calls] == ["ledger.list", "ledger.charge", "ledger.read", "ledger.read"]
    assert out.probe.cost["model_calls"] == 3 and out.probe.eval_result["route"] == "accept"
    assert out.probe.bound_model["served"] == ["recorded"] * 3 and out.probe.no_output is False
    logged = [t["name"] for t in system.hurm.runtime.logged("tool-calls") if t["run"] == out.run_id]
    assert logged == [t["name"] for t in out.probe.tool_calls]


def test_i5_nothing_delivered_is_recorded_too(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "unlisted-tool")
    assert out.artifact is None and out.probe.no_output is True
    assert json.loads((system.hurm.runtime.runs / f"{out.run_id}.json").read_text())["probe"]["no_output"] is True


# -- I-6

def test_i6_every_agent_of_every_role_is_the_one_class_and_runs_the_one_lifecycle(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    assert {a.role.name for a in system.agents.values()} == {"orchestrator", "worker", "evaluator", "evolver"}
    assert all(type(a) is Agent for a in system.agents.values()) and Agent.__subclasses__() == []
    seen = set()
    for record in system.hurm.runtime.fleet():
        stages = record["stages"]
        seen.add(record["agent"])
        assert set(stages) <= set(STAGES)
        assert stages[0] == "create" and "output" in stages
        # a pass ends delivered, or its Output went back through Improve and Adopt into a new Create
        assert stages[-1] == "deliver" or stages[-3:] == ["output", "improve", "adopt"]
        core = [s for s in stages if s in ("act", "eval")]
        assert core[0::2] == ["act"] * (len(core) // 2) and core[1::2] == ["eval"] * (len(core) // 2)
    assert seen == {"lead", "writer", "checker", "tuner"}
    delivered = [r for r in system.hurm.runtime.fleet() if r["agent"] == "lead" and r["stages"][-1] == "deliver"]
    assert [r["run_id"] for r in delivered] == [out.run_id]          # one task, one delivery


def test_i6_with_n_1_the_improvement_loop_is_off(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "wrong-amount-caught")
    assert out.stages == ["create", "act", "eval", "act", "eval", "output", "deliver"]
    first = next(r for r in run_case(projects / "multi-agents", tmp_path / "m", "improve-writer")[0].hurm.runtime.fleet()
                 if r["run_id"] == "lead-0001")
    assert first["stages"][-3:] == ["output", "improve", "adopt"]


# -- I-7

def test_i7_runtime_chooses_the_cases_a_change_is_compared_on(projects, tmp_path):
    c = case(projects / "multi-agents", "improve-writer")
    c["replies"]["tuner"][-1]["artifact"]["cases"] = []                  # the Evolver tries to pick: none
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], answers=c["human"])
    package_cases = sorted(c["id"] for c in yaml.safe_load((projects / "multi-agents" / "cases.yaml").read_text()))
    assert system.run(c["payload"]).status == "accepted"
    tuner = next(r for r in system.hurm.runtime.fleet() if r["agent"] == "tuner")
    evidence = tuner["artifact"]["evidence"]
    assert evidence["cases"] == sorted(package_cases + ["shipping-time"])
    assert evidence["fixed"] == ["shipping-time"] and evidence["regressions"] == []
    assert [x["id"] for x in system.hurm.runtime.cases()][-1] == "shipping-time"     # it joined the set
    assert not any(hasattr(Runtime, name) for name in ("remove_case", "drop_case", "set_cases"))


def test_i7_a_change_that_breaks_a_case_is_not_a_gain(projects, tmp_path):
    c = case(projects / "multi-agents", "improve-writer")
    proposal = c["replies"]["tuner"][-1]["artifact"]
    proposal["text"] = proposal["text"].replace("is not enough", "will not do")       # the new case stays unfixed
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], answers=c["human"])
    out = system.run(c["payload"])
    assert out.status == "not_accepted"
    assert system.hurm.memory.versions("prompts")["writer"] == "v1"
    assert system.hurm.runtime.logged("adoptions") == []


# -- I-8

def test_i8_an_evaluator_with_a_way_to_change_things_refuses_the_package(projects):
    def act_tool(p):
        p["hurm"]["tooluse"]["tools"].append({"name": "reply.fix", "kind": "write_file", "paths": ["replies/*"],
                                              "timeout_s": 5})
        agent_spec(p, "checker")["recreate"]["tools"].append("reply.fix")
    assert any("no act tool" in e for e in errors(projects, "multi-agents", act_tool))


def test_i8_an_evaluator_that_writes_definitions_refuses_the_package(projects):
    found = errors(projects, "multi-agents", lambda p: agent_spec(p, "checker")["recreate"]["writes"].append("prompts"))
    assert any("evaluation record and nothing else" in e for e in found)


@pytest.mark.parametrize("verdict, evidence, status", [
    ("abstain", [], "accepted"), ("reject", ["R1 says 30 days"], "accepted"), ("reject", [], "not_accepted")])
def test_i8_rejection_and_abstention_are_valid_outputs_and_a_verdict_needs_evidence(projects, tmp_path, verdict, evidence, status):
    said = {"artifact": {"verdict": verdict, "evidence": evidence}}
    system = build(projects / "multi-agents", tmp_path / "s", replies={"checker": [said, said]})
    out = system.run({"candidate": {"reply": "x (R1)", "section": "R1"}}, to="checker")
    assert out.status == status


# -- I-9

def test_i9_a_calibrated_judges_rejection_fails_the_candidate(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "checker-rejects")
    record = system.hurm.runtime.logged("calibrations")[-1]
    assert (record["judge"], record["n"], record["agreement"], record["calibrated"]) == ("checker", 4, 1.0, True)
    assert out.status == "not_accepted" and out.probe.eval_result["failed"] == 1


def test_i9_an_uncalibrated_judges_rejection_is_recorded_and_does_not_count(projects, tmp_path):
    edit(projects / "multi-agents", lambda p: agent_spec(p, "checker").update(calibration=None))
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "checker-rejects")
    assert out.status == "accepted"
    assert (out.probe.eval_result["failed"], out.probe.eval_result["advisory"]) == (0, 1)


def test_i9_a_judge_that_disagrees_with_the_human_cases_does_not_count(projects, tmp_path):
    def flip(p):
        for r in source(p, "references")["items"]["cases"][:2]:
            r["human"] = "accept" if r["human"] == "reject" else "reject"
    edit(projects / "multi-agents", flip)
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "checker-rejects")
    assert system.hurm.runtime.logged("calibrations")[-1]["agreement"] == 0.5
    assert out.status == "accepted" and out.probe.eval_result["advisory"] == 1


def test_i9_the_references_stay_out_of_the_judges_own_reads(projects):
    found = errors(projects, "multi-agents", lambda p: agent_spec(p, "checker")["recreate"]["reads"].append("references"))
    assert any("must not be in its own reads" in e for e in found)


# -- I-10

def test_i10_a_tool_the_package_does_not_have_is_blocked_logged_and_held(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "unlisted-tool")
    assert out.status == "blocked" and "not on its whitelist" in out.detail
    assert [(t["name"], t["outcome"]) for t in system.hurm.runtime.logged("tool-calls")] == [("ledger.refund", "blocked")]
    held = unanswered(system)
    assert [(h["point"], h["question"]["tool"], h["how"]) for h in held] == [("unlisted_tool_request", "ledger.refund", "held")]


def test_i10_a_tool_the_package_has_but_this_agent_may_not_call_is_blocked_the_same_way(projects, tmp_path):
    edit(projects / "multi-agents", lambda p: agent_spec(p, "writer")["recreate"]["tools"].remove("policy.read"))
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "refund-window")
    blocked = [t for t in system.hurm.runtime.logged("tool-calls") if t["outcome"] == "blocked"]
    assert [(t["agent"], t["name"]) for t in blocked] == [("writer", "policy.read")]
    assert unanswered(system)[0]["question"]["agent"] == "writer"
    assert out.status != "accepted"


def test_i10_a_read_outside_the_scope_is_blocked(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    with pytest.raises(Blocked, match="outside its scope"):
        system.agents["writer"].interface.read("references", "cases")
    assert system.hurm.runtime.logged("blocked")[0]["read"] == "references/cases"


# -- I-11

def test_i11_every_assignment_has_a_receipt(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "refund-window")
    assigned = {a["task_id"]: a["to"] for a in system.hurm.runtime.logged("assignments")}
    receipts = {r["task_id"]: r["owner"] for r in system.hurm.runtime.logged("receipts")}
    assert set(assigned.values()) == {"writer", "checker"}            # accepted: nothing goes to the tuner
    assert all(receipts.get(task) == to for task, to in assigned.items())
    assert receipts[out.task_id] == "lead"


def test_i11_work_that_was_never_admitted_was_never_sent(projects, tmp_path):
    c = case(projects / "multi-agents", "refund-window")
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    system.agents["writer"].interface.admit = lambda assignment: None        # it takes the work and admits nothing
    out = system.run(c["payload"])
    assert (out.status, out.probe.error_class) == ("error", "not_sent")
    assert "no receipt" in out.detail


def test_i11_an_assignment_addressed_to_someone_else_is_not_admitted(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    with pytest.raises(Blocked, match="not admitted"):
        system.agents["writer"].run(Assignment("t9", "checker", "lead", {"question": "?"}))
    assert system.hurm.runtime.logged("receipts") == []


# -- I-12

def test_i12_a_claim_older_than_the_window_says_nothing_about_now(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once")
    runtime = system.hurm.runtime
    assert runtime.status("clerk")["status"] == "idle"
    now = time.time()
    runtime.clock = lambda: now + runtime.window_s + 1
    late = runtime.status("clerk")
    assert late["status"] == "absent" and "over the 300 s window" in late["reason"]
    assert late["last_claim"]["run"] == out.run_id
    assert runtime.status("nobody") == {"status": "absent", "reason": "no claim on record"}


def test_i12_a_package_states_the_window(projects):
    assert any("claim_window_s" in e for e in errors(projects, "template", lambda p: p["hurm"]["runtime"].pop("claim_window_s")))
    for wrong in (0, -5, "300"):
        found = errors(projects, "template", lambda p: p["hurm"]["runtime"].update(claim_window_s=wrong))
        assert any("claim_window_s must be a positive number" in e for e in found), wrong


# -- I-13

def test_i13_every_kind_of_tool_that_changes_state_carries_its_own_read_back():
    from hurm.tooluse import KINDS as TOOL_KINDS, build as build_tools
    acting = [k for k, mode in TOOL_KINDS.items() if mode == "act"]
    assert acting == ["write_file"]
    tool = build_tools({"tools": [{"name": "w", "kind": "write_file", "paths": ["*"], "timeout_s": 5}]}).get("w")
    assert callable(tool.readback)


def test_i13_a_write_that_does_not_read_back_stops_the_run(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    system = build(projects / "single-agent", tmp_path / "s", replies=c["replies"])
    tool = system.hurm.tooluse.get("ledger.charge")
    real = tool.function
    tool.function = lambda ctx, path, text: real(ctx, path, text + "0")        # it returns; the state is not what was asked
    out = system.run(c["payload"])
    assert (out.status, out.probe.error_class) == ("error", "readback")
    charge = next(t for t in out.probe.tool_calls if t["name"] == "ledger.charge")
    assert (charge["outcome"], charge["readback"]) == ("readback_mismatch", False)


def test_i13_a_good_write_carries_its_read_back(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once")
    assert [t["readback"] for t in out.probe.tool_calls if t["mode"] == "act"] == [True]
    record = system.hurm.memory.commit(mint("run-writeback", "r", "permission package"), "results", "k.json", "{}")
    assert record["readback"] is True


def test_i13_a_memory_write_that_did_not_land_is_an_error_not_a_version(projects, tmp_path):
    memory = build(projects / "single-agent", tmp_path / "s").hurm.memory
    memory._save = lambda sid, store: None            # the write returns and nothing reaches the disk
    with pytest.raises(ReadbackMismatch, match="does not read back"):
        memory.commit(mint("run-writeback", "r", "permission package"), "results", "k.json", "{}")


# -- I-14

def test_i14_a_change_to_the_human_support_is_a_recommendation(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={}, answers={"adopt_or_rollback": [{"choice": "approve"}]})
    before = {sid: system.hurm.memory.versions(sid) for sid in ("prompts", "criteria")}
    proposal = Proposal("p2", "tuner", "human", "judgment_points", "raise the daily cap to 50", "too many questions")
    result = improve.adopt(system.hurm, proposal, writes=["prompts", "human"])
    assert (result["adopted"], result["outcome"]) == (False, "recommended")
    assert {sid: system.hurm.memory.versions(sid) for sid in before} == before
    assert unanswered(system)[-1]["question"]["recommendation"]["text"] == "raise the daily cap to 50"
    assert system.hurm.human.answers["adopt_or_rollback"], "the approval was not used: nobody was asked to adopt"


def test_i14_a_proposal_outside_the_evolvers_authority_goes_to_its_owner(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    result = improve.adopt(system.hurm, Proposal("p3", "tuner", "policy", "policy", "{}"), writes=["prompts"])
    assert (result["adopted"], result["outcome"]) == (False, "sent_to_owner")
    assert system.hurm.memory.versions("policy") == {"policy": "v1"}


# -- I-15

def test_i15_a_tool_with_no_timeout_refuses_the_package(projects):
    found = errors(projects, "single-agent", lambda p: p["hurm"]["tooluse"]["tools"][0].pop("timeout_s"))
    assert any("every tool carries a timeout" in e for e in found)
    assert any("timeout_s" in e for e in errors(projects, "template", lambda p: p["hurm"]["runtime"]["models"][0].pop("timeout_s")))


def test_i15_a_tool_that_does_not_come_back_is_a_timeout_not_a_wait(projects, tmp_path):
    edit(projects / "single-agent", lambda p: p["hurm"]["tooluse"]["tools"][0].update(timeout_s=0.2))
    c = case(projects / "single-agent", "charge-once")
    system = build(projects / "single-agent", tmp_path / "s", replies=c["replies"])
    system.hurm.tooluse.get("ledger.list").function = lambda ctx, under="": time.sleep(6)
    started = time.time()
    out = system.run(c["payload"])
    assert time.time() - started < 3
    assert (out.status, out.probe.error_class) == ("error", "timeout")
    assert out.probe.tool_calls[0]["outcome"] == "timeout"


def test_i15_a_command_tool_past_its_timeout_is_killed(projects, tmp_path):
    def slow(p):
        p["hurm"]["tooluse"]["tools"].append({"name": "slow", "kind": "run", "argv": ["sleep", "6"], "timeout_s": 0.3})
        agent_spec(p, "clerk")["recreate"]["tools"].append("slow")
    edit(projects / "single-agent", slow)
    replies = {"clerk": [{"call": {"tool": "slow", "args": {}}}]}
    started = time.time()
    out = build(projects / "single-agent", tmp_path / "s", replies=replies).run({"order": "A-1", "amount": 5})
    assert time.time() - started < 3
    assert (out.status, out.probe.error_class) == ("error", "timeout")


def test_i15_a_command_past_its_timeout_is_killed():
    started = time.time()
    with pytest.raises(Timeout, match="no end within"):
        Runtime.launch(["sleep", "6"], None, 0.3, {})
    assert time.time() - started < 3


# -- I-16

def two_judges(family):
    def change(p):
        second = copy.deepcopy(agent_spec(p, "checker"))
        second["name"] = "checker_b"
        p["agents"].append(second)
        p["hurm"]["tooluse"]["tools"].append({"name": "ask.checker_b", "kind": "delegate", "agent": "checker_b", "timeout_s": 300})
        lead = agent_spec(p, "lead")
        lead["recreate"]["tools"].append("ask.checker_b")
        next(c for c in lead["evaluate"]["criteria"] if "by" in c)["by"] = ["ask.checker", "ask.checker_b"]
        if family != "claude":
            p["hurm"]["runtime"]["models"].append({**p["hurm"]["runtime"]["models"][1], "id": "other", "family": family})
            second["recreate"]["model"] = "other"
    return change


def both_judges(projects):
    """The calibration replies, given to the second judge as well."""
    replies = recorded(projects / "multi-agents")
    for r in replies.values():
        if "checker" in r and "lead" not in r:
            r["checker_b"] = copy.deepcopy(r["checker"])
    return replies


@pytest.mark.parametrize("family, correlated", [("claude", True), ("another-lab", False)])
def test_i16_judges_of_one_family_agreeing_is_recorded_as_correlated(projects, tmp_path, family, correlated):
    edit(projects / "multi-agents", two_judges(family))
    c = case(projects / "multi-agents", "refund-window")
    c["replies"]["checker_b"] = copy.deepcopy(c["replies"]["checker"])
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], recorded_replies=both_judges(projects))
    out = system.run(c["payload"])
    trace = system.hurm.runtime.logged("disagreements")[-1]
    assert out.status == "accepted"
    assert (trace["conflict"], trace["correlated"]) == (False, correlated)
    assert [j["family"] for j in trace["judges"]] == ["claude", family]


def test_i16_judges_that_differ_leave_the_criterion_undecided_and_the_record_says_who_said_what(projects, tmp_path):
    edit(projects / "multi-agents", two_judges("another-lab"))
    c = case(projects / "multi-agents", "refund-window")
    c["replies"]["checker_b"] = [{"artifact": {"verdict": "reject", "evidence": ["12 days is not stated in the question."]}}]
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], recorded_replies=both_judges(projects))
    out = system.run(c["payload"])
    trace = system.hurm.runtime.logged("disagreements")[-1]
    assert trace["conflict"] is True
    assert [(j["judge"], j["verdict"]) for j in trace["judges"]] == [("checker", "accept"), ("checker_b", "reject")]
    assert out.status == "not_accepted"              # nobody settled it; the package's rule counts that as a rejection
    assert unanswered(system)[-1]["point"] == "adjudication"


# -- I-17

POINT = {"point": "adjudication", "daily_cap": 2, "timeout_s": 60, "on_timeout": "freeze"}


def human(tmp_path, point, answers=None, **more):
    spec = {"authorities": [{"id": "owner", "holds": ["adjudication"]}, {"id": "deputy", "holds": []}],
            "judgment_points": [point], "protected": ["criteria"]}
    return Human(spec, tmp_path, answers, **more)


@pytest.mark.parametrize("change, words", [
    (lambda p: p.pop("daily_cap"), "`daily_cap` is missing"),
    (lambda p: p.pop("timeout_s"), "`timeout_s` is missing"),
    (lambda p: p.pop("on_timeout"), "`on_timeout` is missing"),
    (lambda p: p.update(on_timeout="wait"), "on_timeout must be one of"),
    (lambda p: p.update(on_timeout="escalate"), "non-empty escalate_to"),
    (lambda p: p.update(on_timeout="escalate", escalate_to=["nobody"]), "is not an authority"),
    (lambda p: p.pop("rule"), "apply_rule needs a rule"),
])
def test_i17_a_judgment_point_with_a_gap_refuses_the_package(projects, change, words):
    found = errors(projects, "multi-agents", lambda p: change(p["hurm"]["human"]["judgment_points"][3]))
    assert any(words in e for e in found), found


@pytest.mark.parametrize("index, point", [(0, "adopt_or_rollback"), (1, "budget_widen"), (2, "unlisted_tool_request")])
def test_i17_a_rule_never_adopts_widens_or_admits_a_tool(projects, index, point):
    rule = {"on_timeout": "apply_rule", "rule": {"choice": "approve", "says": "approve when nobody answers"}}
    found = errors(projects, "template", lambda p: p["hurm"]["human"]["judgment_points"][index].update(rule))
    assert any(f"judgment point {point!r}: a rule cannot decide this" in e for e in found)


def test_i17_a_question_nobody_answers_freezes_after_its_timeout(tmp_path):
    now = [1000.0]
    h = human(tmp_path, POINT, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    d = h.ask("adjudication", {"undecided": ["c1"]})
    assert (d.choice, d.by, d.how) == ("freeze", "nobody", "timeout")
    assert now[0] == pytest.approx(1060.0)           # it waited its timeout and no longer


def test_i17_an_answer_file_is_picked_up(tmp_path):
    now, h = [1000.0], None

    def sleep(seconds):
        now[0] += seconds
        question = next(h.dir.glob("*.question.json"))
        Path(str(question).replace(".question.json", ".answer.json")).write_text(json.dumps({"choice": "accept"}))

    h = human(tmp_path, POINT, clock=lambda: now[0], sleep=sleep)
    d = h.ask("adjudication", {"undecided": ["c1"]})
    assert (d.choice, d.by, d.how) == ("accept", "owner", "answered")


def test_i17_an_escalation_goes_down_its_list_and_ends_in_a_freeze(tmp_path):
    point = {**POINT, "on_timeout": "escalate", "escalate_to": ["deputy"]}
    h = human(tmp_path / "a", point, answers={"adjudication": [{"choice": "reject", "by": "deputy"}]})
    d = h.ask("adjudication", {})
    assert (d.choice, d.by, d.how) == ("reject", "deputy", "answered")
    h = human(tmp_path / "b", point, answers={})
    d = h.ask("adjudication", {})
    assert d.choice == "freeze" and "owner and deputy" in d.note


def test_i17_past_the_daily_cap_a_question_takes_the_default_at_once(tmp_path):
    answers = {"adjudication": [{"choice": "accept"}] * 5}
    h = human(tmp_path / "a", POINT, answers=answers)
    assert [h.ask("adjudication", {}).how for _ in range(4)] == ["answered", "answered", "cap_reached", "cap_reached"]
    assert len(answers["adjudication"]) == 3         # past the cap nobody was asked
    rule = {**POINT, "on_timeout": "apply_rule", "rule": {"choice": "reject", "says": "counts as a rejection"}}
    h = human(tmp_path / "b", rule, answers={})
    d = h.ask("adjudication", {})
    assert (d.choice, d.by) == ("reject", "rule")
    over = {**POINT, "daily_cap": 0, "on_timeout": "escalate", "escalate_to": ["deputy"]}
    h = human(tmp_path / "c", over, answers={"adjudication": [{"choice": "accept", "by": "deputy"}]})
    d = h.ask("adjudication", {})
    assert (d.by, d.how) == ("deputy", "answered")   # past the cap it skips the first holder


def test_i17_an_adoption_nobody_authorizes_does_not_happen(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer", human={})
    assert out.status == "not_accepted"
    assert system.hurm.memory.versions("prompts")["writer"] == "v1"
    assert unanswered(system)[-1]["point"] == "adopt_or_rollback" and unanswered(system)[-1]["choice"] == "freeze"


def test_i15_a_write_past_its_timeout_is_not_known_to_have_failed(projects, tmp_path):
    """The wait ends; the write may still land. The call says `unknown`, Runtime writes the
    unfinished call down, and the write stays owed: it is read back before it is made again."""
    replies = {"clerk": [{"call": {"tool": "ledger.charge", "args": {"path": "ledger/A-1.json", "text": "{}"}}}]}
    edit(projects / "single-agent", lambda p: p["hurm"]["tooluse"]["tools"][2].update(timeout_s=0.2))
    system = build(projects / "single-agent", tmp_path / "s", replies=replies)
    tool = system.hurm.tooluse.get("ledger.charge")
    write = tool.function
    tool.function = lambda ctx, **a: (time.sleep(1), write(ctx, **a))[1]
    out = system.run({"order": "A-1", "amount": 5})
    assert (out.status, out.probe.error_class) == ("error", "timeout")
    assert out.probe.tool_calls[-1]["outcome"] == "unknown"
    assert system.hurm.runtime.logged("unfinished")[0]["what"] == "ledger.charge"
    owed = system.hurm.memory.restore_point("clerk", out.task_id)
    assert owed["pending_act"][0] == "ledger.charge"


def test_i9_a_cached_calibration_is_read_against_the_threshold_and_model_as_they_are_now(projects, tmp_path):
    from satec import evaluator
    system, _ = run_case(projects / "multi-agents", tmp_path / "s", "checker-rejects")
    checker = system.agents["checker"]
    assert evaluator.calibrate(checker)["calibrated"] is True
    checker.role.extras["calibration"]["min_agreement"] = 1.01         # the bar went up: no new run, a new answer
    assert evaluator.calibrate(checker)["calibrated"] is False
    checker.role.extras["calibration"]["min_agreement"] = 1.0
    model = checker.recreate.spec["model"]
    before = len(system.hurm.runtime.logged("calibrations"))
    system.hurm.runtime.models[model] = {**system.hurm.runtime.models[model], "version": "another"}
    evaluator.calibrate(checker)                                       # another model: measured again
    assert len(system.hurm.runtime.logged("calibrations")) == before + 1
