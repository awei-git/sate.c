"""The contracts between the parts: delegation accounting, the regression set, budgets, the
contained command, package shapes, the human's decisions, regression evidence, the trial world,
failures after the receipt, and ledger writes. Each of the first six tests is a failure found by
review, kept here as it was reproduced."""
import json
import sys
from pathlib import Path

import pytest
from conftest import FIXTURES, agent_spec, build, edit, run_case

import build_agent
import package as packages
from hurm.human import Human
from hurm.runtime import Budget, Runtime, case_world, mismatches
from records import Assignment, Candidate, HardCap, HumanStop, PackageError, Proposal


# -- the six failures found by review

def test_review_1_a_later_accepted_return_does_not_hide_an_earlier_blocked_one(projects, tmp_path):
    """Two different assignments to the same agent: one came back blocked, a later one accepted.
    Keyed by receiver, the accepted one overwrote the blocked one and the check passed."""
    from satec import orchestrator
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    lead, runtime = system.agents["lead"], system.hurm.runtime
    run = lead.interface.open(Assignment("t1", "lead", "human", {"question": "q"}))
    for task, status, args in (("t2", "blocked", "a"), ("t3", "accepted", "b")):
        runtime.log("assignments", {"task_id": task, "to": "writer", "sender_run": run.run_id, "args": args,
                                    "work": True, "retry_of": None})
        runtime.log("returns", {"task_id": task, "to": "writer", "sender_run": run.run_id, "status": status})
    check = orchestrator.accounted(lead, run, None)
    assert check.passed is False and list(check.observation["not_accepted"]) == ["t2"]


def test_review_2_a_proposal_cannot_shadow_a_failing_case_by_reusing_its_id(projects, tmp_path, monkeypatch):
    """The proposal's own case took the id of a case that fails; summarised by id, the failure
    disappeared behind the new case's pass."""
    from satec import evolver
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    tuner, runtime = system.agents["tuner"], system.hurm.runtime
    failing = runtime.cases()[0]["id"]
    monkeypatch.setattr(runtime, "run_cases", lambda cases, overrides=None, live=False, run=None: [
        {"id": c["id"], "passed": c is cases[-1] or c["id"] != failing} for c in cases])
    run = tuner.interface.open(Assignment("t1", "tuner", "lead", {"target": "writer"}))
    proposal = {"source": "prompts", "name": "writer", "text": "new", "reason": "why",
                "case": {"id": failing, "payload": {"question": "q"}, "expect": {"status": "accepted"}}}
    check = evolver.gain(tuner, run, Candidate(artifact=proposal))
    assert check.passed is False and "already in the regression set" in check.observation["problem"]


def test_review_3_a_judged_criterion_with_no_judge_is_refused_when_the_package_is_read(projects):
    edit(projects / "multi-agents", lambda p: agent_spec(p, "lead")["evaluate"]["criteria"].append(
        {"id": "nobody-judges", "object": "outcome", "by": []}))
    with pytest.raises(PackageError, match="non-empty list of judges"):
        packages.load(projects / "multi-agents")


def test_review_4_a_tasks_tighter_cap_does_not_leak_into_the_next_task(tmp_path):
    budget = Budget([{"dimension": "model_calls", "warning": 6, "hard_cap": 8}], human=None)
    budget.reset({"model_calls": 2})
    assert budget.lines["model_calls"]["hard_cap"] == 2
    budget.reset()
    assert budget.lines["model_calls"] == {"warning": 6, "hard_cap": 8}
    assert budget.base["model_calls"] == {"warning": 6, "hard_cap": 8}


def test_review_5_a_case_whose_run_raised_has_not_passed_whatever_it_expects(tmp_path):
    class Raises:
        def run(self, payload, to=None):
            raise RuntimeError("the copy could not be built")
    runtime = Runtime({"models": [], "budget": [], "regression": {"select": 1}, "claim_window_s": 1}, [],
                      tmp_path, human=None)
    runtime.rebuild = lambda **kw: Raises()
    [result] = runtime.run_cases([{"id": "x", "payload": {}, "expect": {}, "replies": {"a": []}}])
    assert result["passed"] is False and result["execution"] == "raised"
    assert "did not run" in result["problems"][0]


def escalating(tmp_path, answers=None, timeout_s=3600):
    spec = {"authorities": [{"id": "owner", "holds": ["budget_widen"]}, {"id": "deputy", "holds": []}],
            "protected": ["criteria"],
            "judgment_points": [{"point": "budget_widen", "daily_cap": 5, "timeout_s": timeout_s,
                                 "on_timeout": "escalate", "escalate_to": ["deputy"]}]}
    clock = {"now": 1000.0}
    human = Human(spec, tmp_path, answers, clock=lambda: clock["now"],
                  sleep=lambda s: pytest.fail("a question put without waiting waited"))
    return human, clock


def test_review_6_a_question_put_without_waiting_keeps_the_primary_holders_late_answer(tmp_path):
    """Without waiting, the question went to the owner and to every escalation target at once,
    and only the last one was kept: the owner's answer was never looked at."""
    human, _ = escalating(tmp_path)
    d = human.ask("budget_widen", {"hard_cap": 2}, wait=False)
    assert (d.choice, d.by) == ("pending", "owner")
    asked = sorted(human.dir.glob("*.question.json"))
    assert [json.loads(p.read_text())["to"] for p in asked] == ["owner"]       # one question, to the owner
    assert not (human.dir / "unanswered.jsonl").exists()                        # nothing escalated, no rule
    Path(str(asked[0]).replace(".question.json", ".answer.json")).write_text(
        json.dumps({"choice": "widen", "modified": {"hard_cap": 4}}))
    late = human.answered(d.id)
    assert (late.choice, late.by, late.modified, late.id) == ("widen", "owner", {"hard_cap": 4}, d.id)


# -- 1. delegation accounting

def test_a_retry_with_the_same_arguments_answers_for_the_failed_assignment(projects, tmp_path):
    from satec import orchestrator
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    lead, runtime = system.agents["lead"], system.hurm.runtime
    run = lead.interface.open(Assignment("t1", "lead", "human", {"question": "q"}))
    runtime.log("assignments", {"task_id": "t2", "to": "writer", "sender_run": run.run_id, "args": "a", "work": True})
    runtime.log("returns", {"task_id": "t2", "to": "writer", "sender_run": run.run_id, "status": "blocked"})
    runtime.log("assignments", {"task_id": "t3", "to": "writer", "sender_run": run.run_id, "args": "a", "work": True,
                                "retry_of": "t2"})
    runtime.log("returns", {"task_id": "t3", "to": "writer", "sender_run": run.run_id, "status": "accepted"})
    check = orchestrator.accounted(lead, run, None)
    assert check.passed is True and check.observation["assignments"]["t2"]["retried_by"] == "t3"


def test_an_assignment_that_never_came_back_is_open(projects, tmp_path):
    from satec import orchestrator
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    lead, runtime = system.agents["lead"], system.hurm.runtime
    run = lead.interface.open(Assignment("t1", "lead", "human", {"question": "q"}))
    runtime.log("assignments", {"task_id": "t2", "to": "writer", "sender_run": run.run_id, "args": "a", "work": True})
    check = orchestrator.accounted(lead, run, None)
    assert check.passed is False and check.observation["not_accepted"]["t2"]["status"] == "no return"


def test_assignments_are_logged_with_their_stage_and_asking_a_judge_is_not_work(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "refund-window")
    made = system.hurm.runtime.logged("assignments")
    assert out.status == "accepted"
    assert {(a["to"], a["work"]) for a in made} == {("writer", True), ("checker", False)}
    assert all(a["task_id"] for a in made) and {a["stage"] for a in made} == {"act", "eval"}


# -- 2. the regression set and the adoption

def adopt_with_case(projects, tmp_path, monkeypatch, case_id="new-case"):
    from sate import improve
    system = build(projects / "multi-agents", tmp_path / "s", replies={}, answers={"adopt_or_rollback": [{"choice": "approve"}]})
    runtime, checked = system.hurm.runtime, []
    monkeypatch.setattr(runtime, "run_cases", lambda cases, overrides=None, live=False, run=None: checked.extend(
        c["id"] for c in cases) or [{"id": c["id"], "passed": True, "execution": "ok", "status": "accepted", "detail": "",
                                     "failed": [], "problems": [], "artifact": None} for c in cases])
    system.checked = checked
    case = {"id": case_id, "payload": {"question": "q"}, "expect": {"status": "accepted"}}
    proposal = Proposal("tuner-0001", "tuner", "prompts", "writer", "new text", "why", {})
    return system, improve.adopt(system.hurm, proposal, ["prompts"], case=case), case


def test_a_proposals_case_is_in_the_final_check_and_joins_with_the_change(projects, tmp_path, monkeypatch):
    system, result, case = adopt_with_case(projects, tmp_path, monkeypatch)
    assert result["adopted"] and case["id"] in system.checked            # Runtime's final check ran it
    assert case["id"] in system.hurm.runtime.case_ids()
    assert [c["id"] for c in system.hurm.runtime.cases()].count(case["id"]) == 1
    assert not list((system.hurm.runtime.dir / "cases-staged").glob("*.json"))


def test_a_case_is_not_registered_when_the_definition_did_not_land(projects, tmp_path, monkeypatch):
    from hurm.memory import Memory
    def fails(self, *a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(Memory, "commit", fails)
    with pytest.raises(OSError):
        adopt_with_case(projects, tmp_path, monkeypatch)
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    assert "new-case" not in runtime.case_ids() and not list((runtime.dir / "cases-staged").glob("*.json"))


def test_a_staged_case_is_finished_when_the_adoption_is_on_record(tmp_path):
    runtime = Runtime({"models": [], "budget": [], "regression": {"select": 1}, "claim_window_s": 1}, [],
                      tmp_path, human=None)
    case = {"id": "c1", "payload": {}, "expect": {"status": "accepted"}}
    runtime.stage_case(case, "p1")
    assert runtime.cases() == []                              # a stop here: the adoption is not on record
    runtime.log("adoptions", {"proposal": "p1"})
    assert runtime.cases() == [case]


def test_a_case_already_in_the_set_is_never_replaced(tmp_path):
    runtime = Runtime({"models": [], "budget": [], "regression": {"select": 1}, "claim_window_s": 1},
                      [{"id": "c1", "payload": {}, "expect": {"status": "accepted"}}], tmp_path, human=None)
    runtime.add_case({"id": "c1", "payload": {}, "expect": {"status": "accepted"}})        # the same case: nothing to do
    with pytest.raises(PackageError, match="never replaced"):
        runtime.add_case({"id": "c1", "payload": {}, "expect": {}})


def test_a_rollback_keeps_the_same_fences_as_an_adoption(projects, tmp_path):
    from sate import improve
    system = build(projects / "multi-agents", tmp_path / "s", replies={}, answers={"adopt_or_rollback": [{"choice": "approve"}] * 2})
    assert "protected" in improve.rollback(system.hurm, "criteria", "x", "v1")["reason"]
    assert "recommendation" in improve.rollback(system.hurm, "human", "x", "v1")["reason"]
    assert not list(system.hurm.human.dir.glob("*.question.json"))       # nobody was asked


# -- 3. budgets

def test_a_widened_cap_moves_the_warning_line_and_the_human_is_asked_again(tmp_path):
    human, _ = escalating(tmp_path, answers={"budget_widen": [{"choice": "widen", "modified": {"hard_cap": 10}}]})
    budget = Budget([{"dimension": "model_calls", "warning": 3, "hard_cap": 4}], human)
    budget.charge("model_calls", 4, "step 1")                     # over the warning: asked, widened at once
    assert budget.lines["model_calls"] == {"warning": 9, "hard_cap": 10}
    budget.charge("model_calls", 6, "step 2")                     # over the new warning line: asked again
    assert [e["event"] for e in budget.events] == ["warning", "widened", "warning"]


def test_money_is_reserved_before_a_call_and_a_call_that_cannot_fit_is_not_made(projects, tmp_path, monkeypatch):
    bounds = []
    def fake(self, model, prompt, system, bound=None):
        bounds.append(bound)
        return json.dumps({"artifact": {"answer": "x"}}), 0.01
    monkeypatch.setattr("hurm.runtime.Runtime._claude_cli", fake)
    system = build_agent.build(projects / "template", tmp_path / "s", answers={})
    runtime = system.hurm.runtime
    cap = runtime.budget.lines["money_usd"]["hard_cap"]
    system.run({"task": "t"})
    assert bounds[0] == pytest.approx(cap) and runtime.budget.held["money_usd"] == 0.0
    runtime.budget.spent["money_usd"] = cap                       # nothing left: the call is not sent
    with pytest.raises(HardCap):
        runtime.infer(_binding(), "p")
    assert len(bounds) == 1


def _binding():
    from records import Binding
    return Binding("r", "agent", "worker", "t", "", {"id": "small"}, "1", 0, 0.0, {}, {}, [], [], [], [])


def test_a_failed_model_call_is_charged_what_it_cost(projects, tmp_path, monkeypatch):
    from records import ModelFailed
    def fake(self, model, prompt, system, bound=None):
        failed = ModelFailed("bad")
        failed.cost = 0.03
        raise failed
    monkeypatch.setattr("hurm.runtime.Runtime._claude_cli", fake)
    system = build_agent.build(projects / "template", tmp_path / "s", answers={})
    out = system.run({"task": "t"})
    assert out.probe.error_class == "model" and out.probe.cost["money_usd"] == pytest.approx(0.03)


def test_a_child_system_is_given_what_its_caller_has_left_at_most(projects, tmp_path):
    from satec.interaction import Contact
    system = build(projects / "desk", tmp_path / "s", replies={})
    given = {}
    child = system.children["billing"]
    child.run = lambda payload, task_id=None, budget=None, sender="": given.update(budget) or (_ for _ in ()).throw(RuntimeError("stop"))
    system.hurm.runtime.budget.spent["money_usd"] = system.hurm.runtime.budget.lines["money_usd"]["hard_cap"] - 0.1
    tool = system.hurm.tooluse.get("ask.billing")
    front = system.agents["front"]
    run = front.interface.open(Assignment("t1", "front", "human", {}))
    run.stages.append("act")
    tool.spec = {k: v for k, v in tool.spec.items() if k != "after"}
    with pytest.raises(RuntimeError):
        Contact.assign(system.contact, front.interface, run, tool, {"order": "A", "amount": 1})
    assert given["money_usd"] == pytest.approx(0.1)


def test_a_runs_cost_is_what_was_charged_to_it(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once")
    calls = [c for c in out.probe.tool_calls]
    assert out.probe.cost["tool_calls"] == len(calls) and out.probe.cost["attempts"] == 1


# -- 4. the contained command

@pytest.fixture
def notes(projects, tmp_path):
    def make(code, env=None, files=None):
        edit(projects / "agent-run", lambda p: p["agents"][0]["act"].update(
            argv=[sys.executable, "-c", code], **({"env": env} if env else {}), **({"files": files} if files else {})))
        world = tmp_path / "world"
        if not world.exists():
            import shutil
            shutil.copytree(FIXTURES / "worlds" / "notes", world)
        return build_agent.build(projects / "agent-run", tmp_path / "s", world=world, answers={})
    return make


def test_the_command_sees_only_the_environment_it_is_granted(notes, monkeypatch):
    monkeypatch.setenv("SATEC_SECRET", "s3cret")
    monkeypatch.setenv("SATEC_GRANTED", "yes")
    system = notes("import os, json; open('notes.md', 'a').write(json.dumps(sorted(os.environ)) + '\\n-- ed\\n');"
                   "print(json.dumps({'total_cost_usd': 0.01}))", env=["SATEC_GRANTED"])
    out = system.run({"sign": "-- ed"})
    seen = json.loads(out.artifact["files"]["notes.md"].splitlines()[1])
    assert "SATEC_GRANTED" in seen and "SATEC_SECRET" not in seen and "PATH" in seen


def test_a_deleted_file_is_handed_back_as_deleted(notes):
    out = notes("import os; os.remove('notes.md')").run({"sign": "-- ed"})
    assert out.status == "blocked" and "notes.md: deleted" in out.detail


def test_a_command_that_times_out_is_charged_its_whole_bound(notes):
    out = notes("import time; time.sleep(30)")
    edit_timeout = out.agents["editor"].act.spec
    edit_timeout["timeout_s"] = 1
    result = out.run({"sign": "-- ed"})
    assert result.probe.error_class == "timeout" and result.probe.cost["money_usd"] == pytest.approx(1.0)


def test_a_failed_command_is_charged_what_it_reports(notes):
    out = notes("import json, sys; print(json.dumps({'total_cost_usd': 0.04})); sys.exit(1)").run({"sign": "-- ed"})
    assert out.probe.error_class == "model" and out.probe.cost["money_usd"] == pytest.approx(0.04)


def test_a_stop_before_the_command_starts_runs_nothing(notes, tmp_path):
    system = notes("open('ran', 'w').write('x')")
    (system.hurm.human.dir / "stop").write_text("")
    system.hurm.human.answers = None
    out = system.run({"sign": "-- ed"})
    assert out.status == "stopped" and out.probe.cost.get("money_usd", 0) == 0


def test_a_write_scope_that_leads_outside_the_world_is_refused(projects):
    edit(projects / "agent-run", lambda p: p["agents"][0]["act"].update(files=["../outside.md"]))
    with pytest.raises(PackageError, match="leads outside the world"):
        packages.load(projects / "agent-run")


def test_a_recorded_change_set_cannot_name_a_path_outside(projects, tmp_path):
    system = build_agent.build(projects / "agent-run", tmp_path / "s", answers={},
                               replies={"editor": [{"files": {"../notes.md": "x", "notes.md": "first line\n-- ed\n"}}]})
    out = system.run({"sign": "-- ed"})
    assert out.artifact["not_taken"] == ["../notes.md"]


def test_only_a_worker_runs_a_command(projects):
    def change(p):
        p["agents"][0]["role"] = "evaluator"
        p["agents"][0]["calibration"] = None
    edit(projects / "agent-run", change)
    with pytest.raises(PackageError, match="only a worker"):
        packages.load(projects / "agent-run")


# -- 5. shapes first

@pytest.mark.parametrize("where, value", [
    (("hurm", "runtime", "budget"), "x"), (("hurm", "human", "judgment_points"), None),
    (("hurm", "tooluse", "tools", 0, "kind"), []), (("cases", 0, "id"), ["x"]),
    (("hurm", "human", "authorities", 0, "holds"), None), (("hurm", "runtime", "regression", "select"), True)])
def test_a_value_of_the_wrong_type_is_refused_with_its_path_and_no_crash(projects, where, value):
    def change(p):
        node = p
        for k in where[:-1]:
            node = node[k]
        node[where[-1]] = value
    package = edit(projects / "single-agent", change)
    errors = packages.check(package, projects / "single-agent")
    assert errors and any(f"{where[-2] if isinstance(where[-1], int) else where[-1]}" in e for e in errors), errors


def test_a_whole_number_is_not_a_yes(projects):
    edit(projects / "single-agent", lambda p: agent_spec(p, "clerk")["evaluate"].update(max_attempts=True))
    with pytest.raises(PackageError, match="max_attempts: a whole number, not yes/no"):
        packages.load(projects / "single-agent")


# -- 6. the human's decisions

def test_an_answer_that_cannot_be_acted_on_can_be_corrected(tmp_path):
    human, _ = escalating(tmp_path)
    d = human.ask("budget_widen", {"hard_cap": 2}, wait=False)
    answer = Path(str(next(human.dir.glob("*.question.json"))).replace(".question.json", ".answer.json"))
    answer.write_text("{not json")
    assert human.answered(d.id) is None and list(human.dir.glob("*.invalid.json"))
    answer.write_text(json.dumps({"choice": "widen", "modified": {"hard_cap": 9}, "extra": 1}))
    assert human.answered(d.id) is None
    answer.write_text(json.dumps({"choice": "widen", "modified": {"hard_cap": 9}}))
    assert human.answered(d.id).modified == {"hard_cap": 9}


def test_an_unanswered_question_escalates_once_its_deadline_passes(tmp_path):
    human, clock = escalating(tmp_path, timeout_s=60)
    d = human.ask("budget_widen", {"hard_cap": 2}, wait=False)
    assert human.answered(d.id) is None
    clock["now"] += 61
    assert human.answered(d.id) is None                           # gone on to the deputy
    asked = sorted(human.dir.glob("*.question.json"))
    assert [json.loads(p.read_text())["to"] for p in asked] == ["owner", "deputy"]
    clock["now"] += 61
    assert human.answered(d.id).choice == "freeze"                # nobody: the point's on_timeout


def test_an_answer_is_used_once(tmp_path):
    human, _ = escalating(tmp_path, answers={"budget_widen": [{"choice": "continue"}]})
    d = human.ask("budget_widen", {"hard_cap": 2}, wait=False)
    assert d.choice == "continue"
    assert human.consume(d.id).choice == "continue" and human.consume(d.id) is None


def test_a_human_can_stop_a_run_that_waits_for_an_answer(tmp_path):
    spec = {"authorities": [{"id": "owner", "holds": ["adopt_or_rollback"]}], "protected": ["criteria"],
            "judgment_points": [{"point": "adopt_or_rollback", "daily_cap": 5, "timeout_s": 3600, "on_timeout": "freeze"}]}
    clock = {"now": 0.0}

    def sleep(s):
        clock["now"] += s
        (tmp_path / "human" / "stop").write_text("")
    human = Human(spec, tmp_path, None, clock=lambda: clock["now"], sleep=sleep)
    with pytest.raises(HumanStop):
        human.ask("adopt_or_rollback", {"proposal": "p"})


# -- 7. regression evidence

def test_a_run_that_was_not_accepted_passes_only_a_case_that_names_its_status(projects, tmp_path):
    system = build(projects / "single-agent", tmp_path / "s")
    runtime = system.hurm.runtime
    replies = {"clerk": [{"blocker": "the ledger cannot be read"}]}
    vague, named = ({"id": i, "payload": {"order": "A", "amount": 1}, "expect": e, "replies": replies}
                    for i, e in (("vague", {}), ("named", {"status": "blocked"})))
    results = runtime.run_cases([vague, json.loads(json.dumps(named))])
    assert [r["passed"] for r in results] == [False, True]


def test_a_missing_key_is_not_a_null():
    assert mismatches({"artifact": {"note": None}}, {"artifact": {}}) != []
    assert mismatches({"artifact": {"note": None}}, {"artifact": {"note": None}}) == []


def test_a_change_checked_against_an_empty_set_does_not_pass(tmp_path):
    runtime = Runtime({"models": [], "budget": [], "regression": {"select": 1}, "claim_window_s": 1}, [], tmp_path, human=None)
    runtime.rebuild = lambda **kw: None
    report = runtime.final_check(Proposal("p", "tuner", "prompts", "writer", "x"))
    assert report["passed"] is False and "empty" in report["problem"]


def test_a_regression_set_holds_each_id_once(tmp_path):
    runtime = Runtime({"models": [], "budget": [], "regression": {"select": 1}, "claim_window_s": 1}, [], tmp_path, human=None)
    runtime.rebuild = lambda **kw: None
    with pytest.raises(PackageError, match="every id once"):
        runtime.run_cases([{"id": "a", "payload": {}, "expect": {}}] * 2)


# -- 8. the world and the definitions a trial runs on

def test_a_case_world_keeps_the_baseline_and_lays_its_own_files_over_it(tmp_path):
    base = tmp_path / "base"
    (base / "keep").mkdir(parents=True)
    (base / "keep" / "a.md").write_text("kept\n")
    (base / "b.md").write_text("old\n")
    world = case_world(tmp_path / "case", base, {"world": {"b.md": "new\n", "c.json": {"n": 1}, "d.txt": "plain"}})
    assert (world / "keep" / "a.md").read_text() == "kept\n" and (world / "b.md").read_text() == "new\n"
    assert json.loads((world / "c.json").read_text()) == {"n": 1} and (world / "d.txt").read_text() == "plain"
    assert (base / "b.md").read_text() == "old\n"


def test_a_trial_copy_builds_each_child_with_its_definitions_as_they_stand(projects, tmp_path):
    import build_agentic_system
    from hurm.memory import mint
    system = build(projects / "desk", tmp_path / "s", replies={})
    billing = system.children["billing"]
    billing.hurm.memory.commit(mint("reusable-change", "p1", "owner"), "prompts", "clerk", "adopted in the child")
    copy = system.hurm.runtime.rebuild(state_dir=tmp_path / "copy", world=tmp_path / "w", replies={}, answers={})
    assert copy.children["billing"].hurm.memory.read("prompts", "clerk") == "adopted in the child"
    theirs = {"systems": {"billing": {"prompts": {"clerk": "proposed for the child"}}}}
    copy = system.hurm.runtime.rebuild(state_dir=tmp_path / "copy2", world=tmp_path / "w2", overrides=theirs,
                                       replies={}, answers={})
    assert copy.children["billing"].hurm.memory.read("prompts", "clerk") == "proposed for the child"
    del build_agentic_system


# -- 9. failures after the receipt

def test_a_tool_that_raises_is_a_failure_not_a_stop(projects, tmp_path):
    system = build(projects / "single-agent", tmp_path / "s", replies={"clerk": [
        {"call": {"tool": "ledger.list", "args": {}}}]})
    def broken(ctx, **args):
        raise ZeroDivisionError("defect")
    system.hurm.tooluse.get("ledger.list").function = broken
    out = system.run({"order": "A-17", "amount": 30})
    assert (out.status, out.probe.error_class) == ("error", "failure")
    assert out.probe.tool_calls[-1]["outcome"] == "error"


def test_an_improvement_step_that_raises_still_delivers_an_output(projects, tmp_path, monkeypatch):
    from sate.improve import Improve
    monkeypatch.setattr(Improve, "run", lambda *a, **k: 1 / 0)
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    assert out.stages[-1] == "deliver" and "improve: ZeroDivisionError" in out.detail


def test_a_failure_after_the_receipt_still_ends_in_an_output(projects, tmp_path, monkeypatch):
    system = build(projects / "single-agent", tmp_path / "s", replies={})
    monkeypatch.setattr(system.agents["clerk"].interface, "open", lambda a: 1 / 0)
    out = system.run({"order": "A-17", "amount": 30})
    assert (out.status, out.probe.error_class, out.stages[-1]) == ("error", "failure", "deliver")


def test_an_improvement_loop_of_no_passes_is_refused():
    from sate.improve import Improve
    with pytest.raises(PackageError):
        Improve({"n": 0})


# -- 10. ledger writes and billing after an accepted answer

def test_a_ledger_entry_is_written_once(projects, tmp_path):
    from hurm.tooluse import ToolContext
    from records import BadCall
    system = build(projects / "single-agent", tmp_path / "s", replies={})
    tool, world = system.hurm.tooluse.get("ledger.charge"), system.hurm.world
    ctx = ToolContext("clerk", "r", "t", world, tmp_path, None)
    assert "already" not in tool.function(ctx, path="ledger/A.json", text="30")
    assert tool.function(ctx, path="ledger/A.json", text="30")["already"] is True       # the same: the receipt there
    with pytest.raises(BadCall, match="written once"):
        tool.function(ctx, path="ledger/A.json", text="45")                         # another amount: a conflict
    for amount in ("0", "-5", "true", "3x"):
        with pytest.raises(BadCall, match="does not match"):
            tool.function(ctx, path="ledger/B.json", text=amount)
    assert (world / "ledger" / "A.json").read_text() == "30" and not (world / "ledger" / "B.json").exists()
    assert not [p for p in (world / "ledger").iterdir() if p.name.endswith(".tmp")]


def test_an_amount_inside_another_is_not_the_amount_charged(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "already-charged",
                           world={"ledger/B-02.json": "145"})
    assert out.status != "accepted"


@pytest.mark.parametrize("package", ["desk", "recursive-system"])
def test_a_message_that_could_not_be_answered_charges_nothing(projects, tmp_path, package):
    system, out = run_case(projects / package, tmp_path / "s", "unanswerable-takes-no-payment")
    assert out.status == "blocked"
    assert not list((system.hurm.world / "ledger").glob("*")) if (system.hurm.world / "ledger").exists() else True


def test_billing_is_not_reached_before_the_answer_was_accepted(projects, tmp_path):
    system = build(projects / "desk", tmp_path / "s", replies={"front": [
        {"call": {"tool": "ask.billing", "args": {"order": "A-17", "amount": 30}}},
        {"blocker": "no answer yet"}]})
    out = system.run({"question": "q", "order": "A-17", "amount": 30})
    calls = [(c["name"], c["outcome"]) for c in out.probe.tool_calls]
    assert ("ask.billing", "refused") in calls and not (system.hurm.world / "ledger").exists()
    assert not system.children["billing"].hurm.runtime.logged("receipts")
