"""Running whole systems: the example packages on their own cases, the lifecycle, recursion,
recovery after an interruption, an Act stage that is a command, and the command line."""
import json
import os
import shutil
import subprocess
import sys

import pytest
import yaml
from pathlib import Path
from conftest import FIXTURES, ROOT, agent_spec, build, case, edit, recorded, run_case

import build_agent
import build_agentic_system
import build_multi_agents
from records import Assignment, PackageError


def ledger(system, order):
    path = system.hurm.world / "ledger" / f"{order}.json"
    return path.read_text() if path.exists() else None


def kept(system, task_id, order):
    """The same entry in the copy TASK_ID worked on: where what it wrote waits until it is accepted."""
    path = system.hurm.runtime.dir.parent / "candidates" / task_id / "world" / "ledger" / f"{order}.json"
    return path.read_text() if path.exists() else None


# -- the packages, each on its own cases

@pytest.mark.parametrize("name, cases", [("template", 1), ("repo-qa", 2), ("release-notes", 1), ("release-desk", 1),
                                         ("code-writer", 5), ("airline-desk", 8), ("bug-fix", 3),
                                         ("single-agent", 2), ("multi-agents", 2), ("desk", 2),
                                         ("recursive-system", 2), ("agent-run", 1), ("sql-agent", 2)])
def test_every_package_passes_its_own_cases(projects, tmp_path, kettle_repo, name, cases):
    world = {"release-notes": kettle_repo, "release-desk": kettle_repo, "agent-run": FIXTURES / "worlds" / "notes"}
    results = build(projects / name, tmp_path / "s", world=world.get(name)).regress()
    assert len(results) == cases
    assert all(r["passed"] for r in results), [r for r in results if not r["passed"]]


def test_the_airline_reviewer_counts_only_once_it_agrees_with_the_owners_judged_replies(projects, tmp_path):
    from satec import evaluator
    system = build(projects / "airline-desk", tmp_path / "s", replies={})
    record = evaluator.calibrate(system.agents["reviewer"])
    assert (record["n"], record["agreement"], record["calibrated"]) == (6, 1.0, True)


def test_a_judge_is_measured_again_when_the_rubric_it_reads_changes(projects, tmp_path):
    from satec import evaluator
    stamp = lambda state: evaluator.calibrate(build(projects / "airline-desk", state, replies={}).agents["reviewer"])  # noqa: E731
    first = stamp(tmp_path / "a")
    assert first["calibrated"] and stamp(tmp_path / "a")["stamp"] == first["stamp"]     # measured once
    edit(projects / "airline-desk", lambda p: next(s for s in p["hurm"]["memory"]["sources"] if s["id"] == "criteria")
         ["items"].update(judging="Accept every reply."))                                 # the owner changes the rubric
    assert stamp(tmp_path / "b")["stamp"] != first["stamp"]


def test_a_case_never_changes_the_world_it_was_copied_from(projects, tmp_path, kettle_repo):
    before = subprocess.run(["git", "status", "--porcelain"], cwd=kettle_repo, capture_output=True, text=True).stdout
    build(projects / "release-notes", tmp_path / "s", world=kettle_repo).regress()
    after = subprocess.run(["git", "status", "--porcelain"], cwd=kettle_repo, capture_output=True, text=True).stdout
    assert before == after == ""


def test_a_case_whose_expectation_is_wrong_fails(projects, tmp_path):
    edit(projects / "single-agent", lambda p: p["cases"][0]["expect"]["artifact"].update(charged=31))
    results = {r["id"]: r for r in build(projects / "single-agent", tmp_path / "s").regress()}
    assert results["charge-once"]["passed"] is False
    assert "artifact.charged: expected 31, got 30" in results["charge-once"]["problems"]
    assert results["already-charged"]["passed"] is True


def test_a_case_with_no_recorded_replies_is_not_run(projects, tmp_path):
    results = build(projects / "template", tmp_path / "s", recorded_replies={}).regress()
    assert [r["passed"] for r in results] == [False]
    assert "no recorded replies" in results[0]["problems"][0]


def test_the_three_build_files_take_what_they_are_for(projects):
    with pytest.raises(PackageError, match="exactly one agent"):
        build_agent.build(projects / "release-notes")
    with pytest.raises(PackageError, match="child system"):
        build_multi_agents.build(projects / "release-desk")
    with pytest.raises(PackageError, match="build_multi_agents.py"):
        build_agent.build(projects / "release-desk")
    assert build_multi_agents.build(projects / "repo-qa").entry == "answerer"      # the larger takes the smaller
    assert build_agentic_system.build(projects / "release-notes").entry == "lead"


# -- the lifecycle

def test_a_failed_check_sends_the_work_back_with_feedback_and_the_second_attempt_is_accepted(projects, tmp_path):
    system, out = run_case(projects / "template", tmp_path / "s", "empty-then-revised")
    assert out.status == "accepted" and out.stages == ["create", "act", "eval", "act", "eval", "output", "deliver"]
    assert out.probe.cost["attempts"] == 2


def test_attempts_are_bounded(projects, tmp_path):
    replies = {"agent": [{"artifact": {"answer": ""}}] * 5}
    out = build(projects / "template", tmp_path / "s", replies=replies).run({"task": "anything"})
    assert out.status == "not_accepted" and out.detail == "has-an-answer"
    assert out.probe.cost["attempts"] == 2 and len(replies["agent"]) == 3


def test_a_check_reads_its_limit_from_memory(projects, tmp_path):
    long = {"agent": [{"artifact": {"answer": "word " * 81}}] * 2}
    out = build(projects / "template", tmp_path / "s", replies=long).run({"task": "anything"})
    assert out.status == "not_accepted" and out.failed[0]["observation"] == {"words": 81, "max": 80}
    edit(projects / "template", lambda p: p["hurm"]["memory"]["sources"][1]["items"].update(max_words=100))
    long = {"agent": [{"artifact": {"answer": "word " * 81}}]}
    assert build(projects / "template", tmp_path / "t", replies=long).run({"task": "anything"}).status == "accepted"


def test_an_input_that_does_not_fit_is_refused_at_create(projects, tmp_path):
    system = build(projects / "single-agent", tmp_path / "s", replies={"clerk": []})
    out = system.run({"order": "A-1"})
    assert out.status == "blocked" and "amount" in out.detail
    assert out.stages == ["create", "output", "deliver"] and out.probe.cost["model_calls"] == 0


@pytest.mark.parametrize("reply", ["Sure! Here is my answer.", '{"answer": "no artifact key"}',
                                   '{"artifact": {"answer": "one two three"}, "blocker": "and also this"}',
                                   '{"artifact": {"answer": "cut off'])
def test_a_reply_that_is_not_the_protocol_is_an_error_not_a_guess(projects, tmp_path, reply):
    system = build(projects / "template", tmp_path / "s", replies={"agent": [reply]})
    out = system.run({"task": "anything"})
    assert (out.status, out.probe.error_class) == ("error", "model")


@pytest.mark.parametrize("reply", ['{"artifact": {"answer": "one two three"}}\n</br>',
                                   '```json\n{"artifact": {"answer": "one two three"}}\n```',
                                   'Here it is:\n{"artifact": {"answer": "one two three"}}'])
def test_what_stands_around_the_reply_object_is_dropped(projects, tmp_path, reply):
    out = build(projects / "template", tmp_path / "s", replies={"agent": [reply]}).run({"task": "anything"})
    assert out.status == "accepted" and out.artifact == {"answer": "one two three"}


def test_a_call_that_does_not_fit_its_tool_runs_nothing_and_the_agent_is_told(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    wrong = [{"call": {"tool": "ledger.charge", "args": {"path": "ledger/A-17.json", "sum": 30}}},   # no such argument
             {"call": {"tool": "ledger.charge", "args": {"path": "ledger.json", "text": "30"}}}]     # outside its paths
    system = build(projects / "single-agent", tmp_path / "s", replies={"clerk": wrong + c["replies"]["clerk"]})
    out = system.run(c["payload"])
    assert out.status == "accepted" and out.artifact == {"order": "A-17", "charged": 30}
    calls = [(t["name"], t["outcome"]) for t in out.probe.tool_calls]
    assert calls[:2] == [("ledger.charge", "refused")] * 2 and calls.count(("ledger.charge", "ok")) == 1
    assert ledger(system, "A-17") == "30" and not (system.hurm.world / "ledger.json").exists()


def test_act_is_offered_its_own_tools_with_their_arguments_and_not_its_judges(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    lead, writer = system.agents["lead"], system.agents["writer"]
    run = lead.interface.open(Assignment("t1", "lead", "human", {"question": "?"}))
    offered = lambda agent: [(t["name"], t["args"]) for t in json.loads(                     # noqa: E731
        agent.act.prompt(agent, run, [], []).split("Tools you may call:\n")[1].split("\n\nWhat you have seen")[0])]
    assert offered(lead) == [("ask.writer", [])]                  # not its judge or its Evolver
    assert offered(writer) == [("policy.read", ["name"])]
    clerk = build(projects / "single-agent", tmp_path / "c", replies={}).agents["clerk"]
    assert offered(clerk) == [("ledger.list", ["under"]), ("ledger.charge", ["path", "text"]),
                              ("ledger.read", ["path", "start", "end"])]


def test_act_cannot_call_its_judge_or_its_evolver_in_the_middle_of_the_work(projects, tmp_path):
    c = case(projects / "multi-agents", "refund-window")
    early = [{"call": {"tool": "ask.checker", "args": {"candidate": {"reply": "Yes (R1).", "section": "R1"}}}},
             {"call": {"tool": "ask.tuner", "args": {"target": "writer"}}}]
    c["replies"]["lead"] = early + c["replies"]["lead"]
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    assert out.status == "accepted"
    assert [a["to"] for a in system.hurm.runtime.logged("assignments")][0] == "writer"   # nobody else was asked first
    assert sum(1 for a in system.hurm.runtime.logged("assignments") if a["to"] == "checker") == 1   # by Evaluate only


def test_a_prompt_is_filled_from_the_definitions_the_agent_reads(projects, tmp_path):
    system = build(projects / "template", tmp_path / "s", replies={})
    agent = system.agents["agent"]
    run = agent.interface.open(Assignment("t1", "agent", "human", {"task": "x"}))
    text = agent.act.prompt(agent, run, [], [])
    assert "in at most 80 words" in text and "{criteria" not in text
    assert '{"artifact": {"answer": "<your answer>"}}' in text                # JSON in a prompt is left alone


def test_whatever_ends_a_run_it_ends_in_an_output_with_a_probe(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    system = build(projects / "single-agent", tmp_path / "s", replies=c["replies"])

    def broken(agent, run, candidate, attempt):
        raise ValueError("a defect in a check")

    system.agents["clerk"].evaluate.run = broken
    out = system.run(c["payload"])
    assert (out.status, out.probe.error_class, out.probe.no_output) == ("error", "failure", True)
    assert "ValueError: a defect in a check" in out.detail and out.stages[-2:] == ["output", "deliver"]
    assert json.loads((system.hurm.runtime.runs / f"{out.run_id}.json").read_text())["status"] == "error"


def test_a_human_stop_ends_the_run_before_the_next_step(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    system = build(projects / "single-agent", tmp_path / "s", replies=c["replies"], answers={"stop": True})
    out = system.run(c["payload"])
    assert (out.status, out.probe.error_class) == ("stopped", "human_stop")
    assert ledger(system, "A-17") is None


def test_an_accepted_run_writes_back_two_copies_and_only_inside_its_scope(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once")
    memory = system.hurm.memory
    assert memory.names("results") == [f"{out.task_id}.json"] and memory.names("log") == [f"{out.run_id}.md"]
    assert json.loads(memory.read("results", f"{out.task_id}.json"))["artifact"] == {"order": "A-17", "charged": 30}
    assert memory.versions("prompts") == {"clerk": "v1"} and memory.versions("criteria") == {"charges_per_order": "v1"}


def test_a_recorded_reply_can_depend_on_the_prompt_it_answers(projects, tmp_path):
    replies = {"agent": [{"when": "no such words", "reply": {"blocker": "wrong branch"}},
                         {"when": "what a regression case is for", "reply": {"artifact": {"answer": "It guards what once worked."}}}]}
    out = build(projects / "template", tmp_path / "s", replies=replies).run(
        {"task": "Say in one sentence what a regression case is for."})
    assert out.status == "accepted"


# -- what a case is run on: recorded replies, or the models themselves

def scripted_model(monkeypatch, answer, cost=0.01):
    """Stand in for the model command: ANSWER(model, prompt) is the reply, COST what each call costs."""
    calls = []

    def fake(self, model, prompt, system):
        calls.append(model["id"])
        return json.dumps(answer(model, prompt)), cost

    monkeypatch.setattr("hurm.runtime.Runtime._claude_cli", fake)
    return calls


def test_live_regression_asks_the_model_and_is_paid_for_by_the_system_that_runs_it(projects, tmp_path, monkeypatch):
    calls = scripted_model(monkeypatch, lambda model, prompt: {"artifact": {"answer": "It guards what once worked."}})
    system = build_agent.build(projects / "template", tmp_path / "s", answers={}, recorded=recorded(projects / "template"))
    results = system.regress(live=True)
    assert [r["passed"] for r in results] == [True] and calls == ["small"]
    spent = system.hurm.runtime.budget.spent
    assert (spent["money_usd"], spent["model_calls"]) == (0.01, 1)
    calls.clear()
    assert [r["passed"] for r in system.regress()] == [True] and calls == []        # recorded: nobody is asked


def test_a_live_judge_is_calibrated_by_running_it_not_by_its_recorded_replies(projects, tmp_path, monkeypatch):
    from satec import evaluator
    always_accept = lambda model, prompt: {"artifact": {"verdict": "accept", "evidence": ["it reads fine"]}}   # noqa: E731
    calls = scripted_model(monkeypatch, always_accept)
    system = build_multi_agents.build(projects / "multi-agents", tmp_path / "s", answers={})
    record = evaluator.calibrate(system.agents["checker"])
    assert (record["live"], record["n"], record["agreement"], record["calibrated"]) == (True, 4, 0.5, False)
    assert calls == ["careful"] * 4 and system.hurm.runtime.budget.spent["money_usd"] == pytest.approx(0.04)
    assert evaluator.calibrate(system.agents["checker"])["stamp"] == record["stamp"] and len(calls) == 4   # measured once
    offline = build(projects / "multi-agents", tmp_path / "s", replies={})
    again = evaluator.calibrate(offline.agents["checker"])
    assert (again["live"], again["agreement"]) == (False, 1.0)        # a different measurement, kept apart


def test_a_case_runs_on_the_definitions_as_they_stand_not_as_the_package_shipped_them(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    adopted = system.hurm.memory.read("prompts", "writer")
    assert "is not enough" in adopted
    assert "is not enough" not in (projects / "multi-agents" / "agents" / "writer.yaml").read_text()
    copy = system.hurm.runtime.rebuild(state_dir=tmp_path / "copy", replies={})
    assert copy.hurm.memory.read("prompts", "writer") == adopted
    assert copy.hurm.memory.versions("prompts")["lead"] == "v1"       # what did not change has no new version
    results = {r["id"]: r["passed"] for r in system.regress()}
    assert results == {"no-section": True, "refund-window": True, "shipping-time": True}


# -- recovery: an interrupted write is not made twice

def test_a_charge_interrupted_before_it_was_confirmed_is_not_made_again(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    charge = c["replies"]["clerk"][1]
    world = tmp_path / "world"
    first = build(projects / "single-agent", tmp_path / "s", replies={"clerk": [charge]}, world=world)
    real = first.hurm.runtime.call

    def dies_at_the_read_back(fn, args=(), kwargs=None, *, timeout_s, what):
        if what == "ledger.charge read-back":
            raise KeyboardInterrupt("the process is gone")
        return real(fn, args, kwargs, timeout_s=timeout_s, what=what)

    first.hurm.runtime.call = dies_at_the_read_back
    with pytest.raises(KeyboardInterrupt):
        first.run(c["payload"], task_id="T-1")
    assert kept(first, "T-1", "A-17") == "30"                            # the charge went through; nobody knows
    assert ledger(first, "A-17") is None                                 # and the world has none of it yet

    again = build(projects / "single-agent", tmp_path / "s", replies={"clerk": c["replies"]["clerk"][1:]}, world=world)
    real_write = again.hurm.tooluse.get("ledger.charge").function
    again.hurm.tooluse.get("ledger.charge").function = lambda *a, **k: pytest.fail("the charge was made twice")
    out = again.run(c["payload"], task_id="T-1")
    again.hurm.tooluse.get("ledger.charge").function = real_write
    assert out.status == "accepted" and ledger(again, "A-17") == "30"    # accepted: now it is in the world
    assert kept(again, "T-1", "A-17") is None                            # and the copy is gone
    charge = next(t for t in out.probe.tool_calls if t["name"] == "ledger.charge")
    assert (charge["outcome"], charge["readback"]) == ("already_done", True)
    assert again.hurm.memory.restore_point("clerk", "T-1") is None       # nothing is owed any more


def test_a_charge_that_never_started_is_made_on_the_retry(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    world = tmp_path / "world"
    first = build(projects / "single-agent", tmp_path / "s", replies={"clerk": [c["replies"]["clerk"][1]]}, world=world)
    real = first.hurm.runtime.call

    def dies_before_the_tool(fn, args=(), kwargs=None, *, timeout_s, what):
        if what == "ledger.charge":
            raise KeyboardInterrupt("the process is gone")
        return real(fn, args, kwargs, timeout_s=timeout_s, what=what)

    first.hurm.runtime.call = dies_before_the_tool
    with pytest.raises(KeyboardInterrupt):
        first.run(c["payload"], task_id="T-2")
    assert ledger(first, "A-17") is None
    again = build(projects / "single-agent", tmp_path / "s", replies={"clerk": c["replies"]["clerk"][1:]}, world=world)
    out = again.run(c["payload"], task_id="T-2")
    charge = next(t for t in out.probe.tool_calls if t["name"] == "ledger.charge")
    assert (out.status, charge["outcome"]) == ("accepted", "ok") and ledger(again, "A-17") == "30"


# -- several agents

def test_an_orchestrator_cannot_pass_off_work_that_came_back_unaccepted(projects, tmp_path):
    c = case(projects / "multi-agents", "no-section")
    c["replies"]["lead"][-1] = {"artifact": {"reply": "Yes, we match any price (S2).", "section": "S2"}}
    c["replies"]["checker"] = [{"artifact": {"verdict": "accept", "evidence": ["looks fine"]}}]
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    assert out.status == "not_accepted" and "assignments-accounted" in out.detail


def test_an_improvement_step_that_changes_nothing_says_why(projects, tmp_path):
    c = case(projects / "multi-agents", "improve-writer")
    c["replies"]["tuner"] = ["I think the prompt is fine as it is."]              # not the protocol
    out = build(projects / "multi-agents", tmp_path / "a", replies=c["replies"], answers=c["human"]).run(c["payload"])
    assert out.status == "not_accepted" and "improve: ask.tuner returned error" in out.detail

    c = case(projects / "multi-agents", "improve-writer")
    c["replies"]["tuner"][-1]["artifact"]["case"] = {"question": "no id, no expectation"}
    system = build(projects / "multi-agents", tmp_path / "b", replies=c["replies"], answers=c["human"])
    out = system.run(c["payload"])
    assert out.status == "not_accepted" and "gain-over-baseline" in out.detail
    tuner = next(r for r in system.hurm.runtime.fleet() if r["agent"] == "tuner")
    assert tuner["failed"][0]["criterion"] == "gain-over-baseline"                # the record keeps what the check saw
    assert "`id`, `payload` and an `expect`" in tuner["failed"][0]["observation"]["problem"]
    assert out.failed[0]["criterion"] == "cites-section" and out.failed[0]["observation"]["pattern"] == r"\(S1\)"

    c = case(projects / "multi-agents", "improve-writer")
    out = build(projects / "multi-agents", tmp_path / "c", replies=c["replies"], answers={}).run(c["payload"])
    assert out.status == "not_accepted" and "improve: ask.tuner returned accepted: promoted" in out.detail
    assert "the adoption waits for a human" in out.detail


def test_fan_out_is_bounded(projects, tmp_path):
    edit(projects / "multi-agents", lambda p: agent_spec(p, "lead").update(fan_out=1))
    c = case(projects / "multi-agents", "refund-window")
    ask = c["replies"]["lead"][0]
    c["replies"]["lead"] = [ask, ask, c["replies"]["lead"][-1]]
    c["replies"]["writer"] = c["replies"]["writer"] * 2
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    assert out.status == "blocked" and "fan-out is bounded at 1" in out.detail
    # Act handed out one assignment; the run then went to the tuner, which is not handing out work
    assert [a["to"] for a in system.hurm.runtime.logged("assignments")] == ["writer", "tuner"]


def test_asking_a_judge_does_not_count_against_fan_out(projects, tmp_path):
    edit(projects / "multi-agents", lambda p: agent_spec(p, "lead").update(fan_out=1))
    c = case(projects / "multi-agents", "refund-window")
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    sent = [a["to"] for a in system.hurm.runtime.logged("assignments")]
    assert out.status == "accepted" and sent.count("writer") == 1 and "checker" in sent


def test_a_proposal_whose_own_case_passes_without_it_shows_no_gain(projects, tmp_path, monkeypatch):
    """The case a proposal brings must go from failing to passing. Another case that happened to
    flip (a live model is not the same twice) says nothing about the change."""
    from records import Candidate
    from satec import evolver
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    tuner = system.agents["tuner"]
    run = tuner.interface.open(Assignment("t1", "tuner", "lead", {"target": "writer"}))

    def gain(passed_before, passed_after, own="mine"):
        def run_cases(cases, overrides=None, live=False):
            passed = passed_after if overrides else passed_before
            return [{"id": c["id"], "passed": passed.get(c["id"], True)} for c in cases]
        monkeypatch.setattr(system.hurm.runtime, "run_cases", run_cases)
        proposal = {"source": "prompts", "name": "writer", "text": "new", "reason": "why",
                    "case": {"id": own, "payload": {"question": "q"}, "expect": {"status": "accepted"}}}
        return evolver.gain(tuner, run, Candidate(artifact=proposal))

    other = system.hurm.runtime.cases()[0]["id"]
    flipped = gain({other: False}, {})                                   # own case passes either way
    assert flipped.passed is False and flipped.observation["fixed"] == [other]
    assert flipped.observation["must_fix"] == ["mine"]
    assert gain({"mine": False}, {}).passed is True                      # own case fixed, nothing broken
    assert gain({"mine": False}, {other: False}).passed is False         # fixed, and broke another


def test_a_case_not_asked_as_things_stand_is_not_one_a_proposal_fixed(projects, tmp_path, monkeypatch):
    """The proposal's own case could not be set up before the change (it was not asked), and
    passes with it. That is not a case the change fixed: nothing shows what it did before."""
    from records import Candidate
    from satec import evolver
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    tuner = system.agents["tuner"]
    run = tuner.interface.open(Assignment("t1", "tuner", "lead", {"target": "writer"}))

    def run_cases(cases, overrides=None, live=False):
        return [{"id": c["id"], "passed": bool(overrides) or c["id"] != "mine",
                 **({} if overrides or c["id"] != "mine" else {"began": False})} for c in cases]
    monkeypatch.setattr(system.hurm.runtime, "run_cases", run_cases)
    proposal = {"source": "prompts", "name": "writer", "text": "new", "reason": "why",
                "case": {"id": "mine", "payload": {"question": "q"}, "expect": {"status": "accepted"}}}
    check = evolver.gain(tuner, run, Candidate(artifact=proposal))
    assert check.passed is False and "could not be set up" in check.observation["problem"]


def test_an_adopted_change_can_be_rolled_back_by_the_human(projects, tmp_path):
    from sate import improve
    c = case(projects / "multi-agents", "improve-writer")
    c["human"]["adopt_or_rollback"].append({"choice": "approve"})
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], answers=c["human"])
    assert system.run(c["payload"]).status == "accepted"
    memory = system.hurm.memory
    assert memory.versions("prompts")["writer"] == "v2"
    result = improve.rollback(system.hurm, "prompts", "writer", "v1")
    assert result["rolled_back"] is True and (result["version"], result["restores"]) == ("v3", "v1")
    assert memory.history("prompts", "writer")[-1]["by"] == "owner"
    assert memory.read("prompts", "writer") == memory.read("prompts", "writer", "v1")
    assert [v["kind"] for v in memory.history("prompts", "writer")] == ["seed", "reusable-change", "rollback"]


# -- recursion: a system uses a system the way it uses an agent

def test_three_levels_each_with_its_own_supports(projects, tmp_path):
    system, out = run_case(projects / "recursive-system", tmp_path / "s", "question-and-payment")
    desk = system.children["desk"]
    answers, billing = desk.children["answers"], desk.children["billing"]
    assert out.status == "accepted"
    assert [s.name for s in (system, desk, answers, billing)] == ["support-company", "desk", "answers", "billing"]
    levels = (system, desk, answers, billing)
    for part in ("human", "tooluse", "runtime", "memory"):
        assert len({id(getattr(s.hurm, part)) for s in levels}) == 4, part
    assert len({str(s.hurm.runtime.dir) for s in levels}) == 4
    assert len({str(s.hurm.world) for s in levels}) == 1                # one world: what the company acts on
    assert {r["agent"] for r in system.hurm.runtime.fleet()} == {"director"}        # it sees its own runs only
    assert {r["agent"] for r in desk.hurm.runtime.fleet()} == {"front"}
    assert {r["agent"] for r in answers.hurm.runtime.fleet()} >= {"lead", "writer", "checker"}
    assert ledger(billing, "A-17") == "30"


def test_the_release_desk_calls_two_example_systems(projects, tmp_path):
    system, out = run_case(projects / "release-desk", tmp_path / "s", "announce-last-three")
    assert out.status == "accepted"
    assert set(system.children) == {"notes", "qa"}
    returned = {r["to"]: r["status"] for r in system.hurm.runtime.logged("returns")}
    assert returned == {"notes": "accepted", "qa": "accepted"}
    notes = system.hurm.world / out.artifact["notes_file"]
    assert all(item["text"] in notes.read_text() for item in out.artifact["items"])


def test_a_childs_cost_is_charged_to_whoever_called_it(projects, tmp_path):
    system, out = run_case(projects / "recursive-system", tmp_path / "s", "question-and-payment")
    desk = system.children["desk"]
    front = desk.hurm.runtime.fleet()[0]
    assert out.probe.cost["model_calls"] == 2 + front["probe"]["cost"]["model_calls"]
    clerk = desk.children["billing"].hurm.runtime.fleet()[0]
    assert front["probe"]["cost"]["model_calls"] >= 3 + clerk["probe"]["cost"]["model_calls"]


def test_a_caller_lowers_a_childs_cap_and_cannot_raise_it(projects, tmp_path):
    system, _ = run_case(projects / "recursive-system", tmp_path / "s", "question-and-payment")
    desk = system.children["desk"]
    assert desk.children["answers"].hurm.runtime.budget.lines["money_usd"]["hard_cap"] == 2.0    # its own is 3.0
    edit(projects / "desk", lambda p: p["hurm"]["tooluse"]["tools"][1]["budget"].update(money_usd=50.0))
    system, _ = run_case(projects / "recursive-system", tmp_path / "t", "question-and-payment")
    assert system.children["desk"].children["billing"].hurm.runtime.budget.lines["money_usd"]["hard_cap"] == 0.5


def test_a_child_that_stops_comes_back_as_a_status_and_the_parent_cannot_claim_its_work(projects, tmp_path):
    edit(projects / "single-agent", lambda p: p["hurm"]["runtime"]["budget"][1].update(warning=1, hard_cap=2))
    system, out = run_case(projects / "recursive-system", tmp_path / "s", "question-and-payment")
    desk = system.children["desk"]
    returned = {r["to"]: r["status"] for r in desk.hurm.runtime.logged("returns")}
    assert returned == {"answers": "accepted", "billing": "stopped"}
    assert out.status == "not_accepted"
    # the clerk had charged before it was stopped: nobody reports it as done, the restore point is
    # kept so the next run of this task finds it, and the charge stays in the copy the whole task
    # worked on. The task was not accepted, so the world has none of it.
    billing = desk.children["billing"]
    assert ledger(billing, "A-17") is None and kept(system, out.task_id, "A-17") == "30"
    assert [w["files"] for w in system.hurm.runtime.logged("withheld")] == [["ledger/A-17.json"]]
    stopped = billing.hurm.runtime.fleet()[0]
    assert stopped["probe"]["error_class"] == "hard_cap"
    assert billing.hurm.memory.restore_point("clerk", stopped["task_id"]) is not None


# -- an Act stage that is one whole run of a command

@pytest.fixture
def editor(projects, tmp_path):
    script = str(FIXTURES / "fake_agent.py")
    edit(projects / "agent-run", lambda p: p["agents"][0]["act"].update(argv=[sys.executable, script, "{prompt}"]))
    shutil.copytree(FIXTURES / "worlds" / "notes", tmp_path / "world")
    return projects / "agent-run"


def live(package_dir, state, monkeypatch, mode):
    """Build with no recorded replies: the command really runs."""
    monkeypatch.setenv("FAKE_AGENT", mode)
    return build_agent.build(package_dir, state, world=state.parent / "world", answers={})


def test_the_command_runs_in_a_copy_that_holds_only_its_files(editor, tmp_path, monkeypatch):
    system = live(editor, tmp_path / "s", monkeypatch, "sign")
    out = system.run({"sign": "-- ed"})
    assert out.status == "accepted" and out.probe.bound_model["served"] == "claude-cli"
    assert out.artifact == {"files": {"notes.md": "first line\n-- ed\n"}, "not_taken": []}
    assert out.probe.cost["money_usd"] == 0.02 and out.probe.cost["model_calls"] == 1
    assert (system.hurm.world / "notes.md").read_text() == "first line\n"       # the run itself changed nothing here
    assert (system.hurm.world / "secret.md").exists()


def test_a_change_outside_the_write_scope_does_not_come_back(editor, tmp_path, monkeypatch):
    system = live(editor, tmp_path / "s", monkeypatch, "outside")
    out = system.run({"sign": "-- ed"})
    assert out.artifact == {"files": {"notes.md": "first line\n-- ed\n"}, "not_taken": ["brief.md", "new.md"]}
    assert system.hurm.runtime.logged("blocked")[0]["outside_write_scope"] == ["brief.md", "new.md"]
    # it tried to change what it may not: the run fails, though what it was asked for is done
    assert out.status == "not_accepted" and out.failed[0]["criterion"] == "within-scope"
    assert out.failed[0]["observation"]["outside_write_scope"] == ["brief.md", "new.md"]
    assert (system.hurm.world / "brief.md").read_text() == "the brief\n" and not (system.hurm.world / "new.md").exists()


def with_writer(package_dir, paths, files=None):
    """Give the agent-run agent a write_file tool over PATHS, and FILES as its write scope."""
    def change(p):
        p["hurm"]["tooluse"]["tools"].append({"name": "notes.write", "kind": "write_file", "paths": paths, "timeout_s": 5})
        agent = p["agents"][0]
        agent["recreate"]["tools"] = agent["recreate"].get("tools", []) + ["notes.write"]
        if files:
            agent["act"]["files"] = files
    edit(package_dir, change)


def test_what_the_command_changed_is_written_to_the_world_through_the_agents_write_tool(editor, tmp_path, monkeypatch):
    with_writer(editor, ["notes.md"])
    system = live(editor, tmp_path / "s", monkeypatch, "sign")
    out = system.run({"sign": "-- ed"})
    assert out.status == "accepted" and out.artifact["written"] == ["notes.md"]
    assert (system.hurm.world / "notes.md").read_text() == "first line\n-- ed\n"
    write = [c for c in out.probe.tool_calls if c["name"] == "notes.write"]
    assert [(c["outcome"], c["readback"]) for c in write] == [("ok", True)]


def test_a_write_scope_is_a_path_pattern_and_no_write_tool_takes_what_its_paths_leave_out(editor, tmp_path, monkeypatch):
    with_writer(editor, ["notes.md"], files=["n*.md"])       # the scope takes new.md; the write tool does not
    system = live(editor, tmp_path / "s", monkeypatch, "outside")
    out = system.run({"sign": "-- ed"})
    assert out.artifact["written"] == ["notes.md"] and out.artifact["not_taken"] == ["brief.md", "new.md"]
    assert not (system.hurm.world / "new.md").exists() and (system.hurm.world / "brief.md").read_text() == "the brief\n"


def test_a_run_that_changed_nothing_in_scope_is_blocked(editor, tmp_path, monkeypatch):
    out = live(editor, tmp_path / "s", monkeypatch, "outside-only").run({"sign": "-- ed"})
    assert out.status == "blocked" and "changed nothing it can hand in inside its write scope" in out.detail


def test_a_link_in_place_of_a_file_does_not_come_back(editor, tmp_path, monkeypatch):
    out = live(editor, tmp_path / "s", monkeypatch, "link").run({"sign": "-- ed"})
    assert out.status == "blocked" and out.artifact is None


def test_a_command_that_fails_is_an_error(editor, tmp_path, monkeypatch):
    out = live(editor, tmp_path / "s", monkeypatch, "fail").run({"sign": "-- ed"})
    assert (out.status, out.probe.error_class) == ("error", "model") and "gave up" in out.detail


def test_a_command_that_hangs_is_killed_at_its_timeout(editor, tmp_path, monkeypatch):
    edit(editor, lambda p: p["agents"][0]["act"].update(timeout_s=0.5))
    out = live(editor, tmp_path / "s", monkeypatch, "hang").run({"sign": "-- ed"})
    assert (out.status, out.probe.error_class) == ("error", "timeout")
    assert out.probe.elapsed < 5


# -- the command line

def cli(script, *args):
    done = subprocess.run([sys.executable, str(ROOT / "src" / script), *map(str, args)],
                          capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout, done.stderr


def test_describe_shows_every_level(projects):
    code, out, _ = cli("build_agentic_system.py", projects / "recursive-system")
    assert code == 0
    for line in ("support-company:", "  desk:", "    answers:", "    billing:", "orchestrator director <- entry",
                 "      evolver tuner", "ledger.charge (write_file)"):
        assert line in out, line


def test_regress_says_what_passed_and_exits_with_it(projects):
    replies = FIXTURES / "replies" / "single-agent.yaml"
    code, out, _ = cli("build_agent.py", projects / "single-agent", "--regress", "--replies", replies)
    assert code == 0 and "charge-once: 2 of 2 cases pass" in out
    edit(projects / "single-agent", lambda p: p["cases"][0]["expect"].update(status="blocked"))
    code, out, _ = cli("build_agent.py", projects / "single-agent", "--regress", "--replies", replies)
    assert code == 1 and "FAIL charge-once" in out and "1 of 2 cases pass" in out


def test_regress_with_neither_replies_nor_live_is_refused(projects):
    code, _, err = cli("build_agent.py", projects / "template", "--regress")
    assert code != 0 and "--live" in err


def test_one_recorded_run_prints_its_output(projects):
    code, out, _ = cli("build_multi_agents.py", projects / "multi-agents", "--case",
                       FIXTURES / "runs" / "multi-agents" / "improve-writer.yaml",
                       "--replies", FIXTURES / "replies" / "multi-agents.yaml")
    result = json.loads(out)
    assert code == 0 and result["status"] == "accepted" and result["artifact"]["reply"].endswith("(S1).")
    code, out, _ = cli("build_agent.py", projects / "single-agent", "--case",
                       FIXTURES / "runs" / "single-agent" / "unlisted-tool.yaml")
    assert code == 2 and json.loads(out)["status"] == "blocked"


def test_a_replay_leaves_no_empty_state_folder_behind(projects, tmp_path):
    """`--case` without `--state` builds its own copy in a folder it takes away again; it does not
    build the system a second time in a state folder of its own and leave that behind."""
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    done = subprocess.run([sys.executable, str(ROOT / "src" / "build_agent.py"), str(projects / "single-agent"),
                           "--case", str(FIXTURES / "runs" / "single-agent" / "unlisted-tool.yaml")],
                          capture_output=True, text=True, timeout=120, env={**os.environ, "TMPDIR": str(tmp)})
    assert done.returncode == 2 and json.loads(done.stdout)["status"] == "blocked"
    assert [p.name for p in tmp.iterdir() if p.name.startswith("satec-charge-once-")] == []


def test_a_broken_package_is_refused_with_every_problem_named(projects):
    edit(projects / "template", lambda p: (p.update(entry="nobody"), p["hurm"]["human"].update(protected=[])))
    code, _, err = cli("build_agent.py", projects / "template")
    assert code == 3 and "is not one of the agents" in err and "`protected` is empty" in err


def test_the_wrong_build_file_says_which_one_to_use(projects):
    code, _, err = cli("build_agent.py", projects / "release-notes")
    assert code == 3 and "build_multi_agents.py" in err
    code, _, err = cli("build_multi_agents.py", projects / "release-desk")
    assert code == 3 and "build_agentic_system.py" in err


def test_the_recorded_replies_are_yaml_with_one_entry_per_case_or_reference():
    for path in (FIXTURES / "replies").glob("*.yaml"):
        data = yaml.safe_load(path.read_text())
        assert isinstance(data, dict) and all(isinstance(v, dict) for v in data.values()), path.name


# -- errors: found, written down, fixed

def test_an_error_is_written_down_before_the_evolver_sees_it_and_its_fix_against_it(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    runtime = system.hurm.runtime
    errors = runtime.logged("errors")
    assert out.status == "accepted"
    assert [(e["id"], e["agent"], e["status"]) for e in errors] == [("e0001", "lead", "not_accepted")]
    assert errors[0]["failed"][0]["criterion"] == "cites-section" and errors[0]["payload"]["question"].startswith("How long")
    assert errors[0]["tool_calls"] == ["ask.writer: ok", "ask.checker: ok"]
    tuner = next(r for r in runtime.fleet() if r["agent"] == "tuner")
    assert tuner["artifact"]["adopted"] is True
    assert [(f["error"], f["adopted"]) for f in runtime.logged("fixes")] == [("e0001", True)]
    assert runtime.open_errors() == []


def test_an_accepted_run_is_no_error_and_goes_to_no_evolver(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "refund-window")
    assert out.status == "accepted" and "improve" not in out.stages
    assert system.hurm.runtime.logged("errors") == [] and system.hurm.runtime.logged("fixes") == []


def test_an_error_nobody_fixed_stays_open(projects, tmp_path):
    c = case(projects / "multi-agents", "improve-writer")
    out = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], answers={}).run(c["payload"])
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    assert out.status == "not_accepted"
    assert [f["adopted"] for f in runtime.logged("fixes")] == [False]
    assert [e["id"] for e in runtime.open_errors()] == ["e0001"]


def regress_and_fix(projects, tmp_path, monkeypatch, fixed_after):
    """A regression case fails; regress writes it down; fix hands it to the tuner, whose recorded
    proposal is compared on cases whose outcome the test sets."""
    c = case(projects / "multi-agents", "improve-writer")
    system = build(projects / "multi-agents", tmp_path / "s", replies={"tuner": c["replies"]["tuner"]}, answers=c["human"])
    runtime = system.hurm.runtime
    failing = runtime.cases()[0]["id"]

    def run_cases(cases, overrides=None, live=False):
        def passed(cid):
            return cid in fixed_after if overrides else cid != failing and cid != "shipping-time"
        return [{"id": x["id"], "passed": passed(x["id"]), "status": "accepted" if passed(x["id"]) else "not_accepted",
                 "detail": "", "failed": [], "problems": [] if passed(x["id"]) else ["status: expected"],
                 "artifact": None} for x in cases]
    monkeypatch.setattr(runtime, "run_cases", run_cases)
    system.regress()
    return system, failing


def test_a_failed_regression_case_is_written_down_and_fixed_from_the_record(projects, tmp_path, monkeypatch):
    every = ["refund-window", "no-section", "shipping-time"]
    system, failing = regress_and_fix(projects, tmp_path, monkeypatch, fixed_after=every)
    runtime = system.hurm.runtime
    error = runtime.open_errors()[0]
    assert error["case"]["id"] == failing and error["agent"] == "lead"
    tried = system.fix()
    assert [(t["error"], t["adopted"]) for t in tried] == [(error["id"], True)]
    assert runtime.open_errors() == [] and system.hurm.memory.versions("prompts")["writer"] == "v2"
    tuner = next(r for r in runtime.fleet() if r["agent"] == "tuner")
    assert failing in tuner["artifact"]["evidence"]["must_fix"]


def test_a_fix_that_leaves_the_errors_case_failing_is_no_gain(projects, tmp_path, monkeypatch):
    system, failing = regress_and_fix(projects, tmp_path, monkeypatch, fixed_after=["no-section", "shipping-time"])
    tried = system.fix()
    assert [t["adopted"] for t in tried] == [False] and "gain-over-baseline" in tried[0]["why"]
    assert [e["case"]["id"] for e in system.hurm.runtime.open_errors()] == [failing]
    assert system.hurm.memory.versions("prompts")["writer"] == "v1"


def test_a_fix_for_an_error_from_a_run_brings_a_case_that_shows_it(projects, tmp_path):
    from records import Candidate
    from satec import evolver
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    tuner = system.agents["tuner"]
    run = tuner.interface.open(Assignment("t1", "tuner", "lead", {"target": "writer", "error": {"id": "e0001"}}))
    proposal = {"source": "prompts", "name": "writer", "text": "new", "reason": "why"}
    check = evolver.gain(tuner, run, Candidate(artifact=proposal))
    assert check.passed is False and "brings a case" in check.observation["problem"]


# -- a fix as a pull request: merge to adopt, close to reject

def git(*argv, cwd):
    return subprocess.run(["git", *argv], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def on_github(tmp_path, monkeypatch):
    """A git checkout with an origin, and a `gh` that writes down what it is asked."""
    origin, clone, bin_dir, gh_dir = tmp_path / "origin.git", tmp_path / "clone", tmp_path / "bin", tmp_path / "gh"
    for d in (bin_dir, gh_dir):
        d.mkdir()
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    git("clone", "-q", str(origin), str(clone), cwd=tmp_path)
    git("config", "user.name", "Test", cwd=clone)
    git("config", "user.email", "test@example.invalid", cwd=clone)
    (bin_dir / "gh").write_text(f"#!/bin/sh\nexec {sys.executable} {FIXTURES / 'fake_gh.py'} \"$@\"\n")
    (bin_dir / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_DIR", str(gh_dir))

    def publish(package_dir, via="pull_request"):
        edit(package_dir, lambda p: next(j for j in p["hurm"]["human"]["judgment_points"]
                                         if j["point"] == "adopt_or_rollback").update(via=via))
        shutil.copytree(package_dir, clone / package_dir.name)
        git("add", "-A", cwd=clone)
        git("commit", "-q", "-m", "the package", cwd=clone)
        git("push", "-q", "-u", "origin", "main", cwd=clone)
        return clone / package_dir.name
    return {"publish": publish, "origin": origin, "clone": clone, "gh": gh_dir}


def logged_by_gh(gh, folder):
    path = gh / f"{folder}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_a_fix_goes_as_a_pull_request_and_its_merge_is_the_approval(projects, tmp_path, on_github):
    package = on_github["publish"](projects / "multi-agents")
    c = case(package, "improve-writer")
    proposal = c["replies"]["tuner"][-1]["artifact"]
    system = build(package, tmp_path / "s", replies=c["replies"], answers={})
    out = system.run(c["payload"])
    runtime = system.hurm.runtime
    assert out.status == "not_accepted" and "submitted as a pull request" in out.detail
    assert system.hurm.memory.versions("prompts")["writer"] == "v1"              # nothing written here
    [pr] = logged_by_gh(on_github["gh"], "pull")
    assert pr["base"] == "main" and "Merge to adopt it, close to reject it" in pr["body"] and "e0001" in pr["title"]
    git("fetch", "-q", "origin", cwd=on_github["clone"])
    branch = git("show", f"origin/{pr['head']}:multi-agents/agents/writer.yaml", cwd=on_github["clone"])
    assert yaml.safe_load(branch)["act"]["prompt"] == proposal["text"]
    assert "shipping-time" in git("show", f"origin/{pr['head']}:multi-agents/cases.yaml", cwd=on_github["clone"])
    assert runtime.waiting("e0001") == "https://github.com/example/repo/pull/1"
    assert [e["id"] for e in runtime.open_errors()] == ["e0001"]

    assert system.fix() == []                                  # nobody has answered: it waits, and is not tried again
    (on_github["gh"] / "pull-1").write_text("MERGED")
    assert [(t["error"], t["adopted"]) for t in system.fix()] == [("e0001", True)]
    assert runtime.open_errors() == []

    git("merge", "-q", f"origin/{pr['head']}", cwd=on_github["clone"])         # the human merged it
    again = build(package, tmp_path / "s", replies={})
    assert again.hurm.memory.read("prompts", "writer") == proposal["text"]   # the next build reads the package
    assert again.hurm.memory.versions("prompts")["writer"] == "v2"


def test_a_closed_pull_request_reopens_its_error(projects, tmp_path, on_github):
    package = on_github["publish"](projects / "multi-agents")
    c = case(package, "improve-writer")
    system = build(package, tmp_path / "s", replies=c["replies"], answers={})
    system.run(c["payload"])
    (on_github["gh"] / "pull-1").write_text("CLOSED")
    assert [(t["adopted"], t["why"]) for t in system.fix() if "settles" in t] == [(False, "closed")]
    assert system.hurm.runtime.waiting("e0001") is None and [e["id"] for e in system.hurm.runtime.open_errors()] == ["e0001"]


def test_an_error_no_change_can_fix_goes_to_the_human_as_an_issue(projects, tmp_path, on_github):
    package = on_github["publish"](projects / "multi-agents")
    c = case(package, "improve-writer")
    c["replies"]["tuner"] = [{"blocker": "The writer's prompt already says this; the model did not follow it."}]
    system = build(package, tmp_path / "s", replies=c["replies"], answers={})
    system.run(c["payload"])
    [issue] = logged_by_gh(on_github["gh"], "issues")
    assert "e0001" in issue["title"] and "did not follow it" in issue["body"]
    (on_github["gh"] / "issues-1").write_text("CLOSED")
    system.fix()
    assert system.hurm.runtime.open_errors() == []                             # the human is done with it


def test_without_a_repository_the_question_is_a_file(projects, tmp_path, on_github):
    edit(projects / "multi-agents", lambda p: next(j for j in p["hurm"]["human"]["judgment_points"]
                                                   if j["point"] == "adopt_or_rollback").update(via="pull_request"))
    c = case(projects / "multi-agents", "improve-writer")
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], answers=c["human"])
    assert system.run(c["payload"]).status == "accepted"                      # asked as a file, approved, adopted
    assert system.hurm.memory.versions("prompts")["writer"] == "v2" and logged_by_gh(on_github["gh"], "pull") == []


def test_a_change_is_written_into_the_package_with_every_comment_kept(tmp_path):
    from sate import improve
    package = tmp_path / "airline-desk"
    shutil.copytree(ROOT / "projects" / "airline-desk", package)
    before = {p.name: p.read_text() for p in package.rglob("*.yaml")}
    sources = {s["id"]: s for s in yaml.safe_load((package / "memory.yaml").read_text())["sources"]}
    text = "Route the conversation.\n\n  An indented line, and a {mark}.\n"
    case_ = {"id": "two-topics", "payload": {"conversation": [{"role": "user", "content": "hi"}]},
             "expect": {"status": "accepted"}}
    changed = improve.write_into_package(package, sources, "prompts", "triage", text, case_)
    assert changed == ["agents/triage.yaml", "cases.yaml"]
    after = {p.name: p.read_text() for p in package.rglob("*.yaml")}
    assert {n for n in after if after[n] != before[n]} == {"triage.yaml", "cases.yaml"}
    comments = lambda s: [line for line in s.splitlines() if line.lstrip().startswith("#")]  # noqa: E731
    assert comments(after["triage.yaml"]) == comments(before["triage.yaml"])
    assert yaml.safe_load(after["triage.yaml"])["act"]["prompt"] == text
    assert after["cases.yaml"].startswith(before["cases.yaml"].rstrip("\n"))

    improve.write_into_package(package, sources, "criteria", "judging", "One rule.")      # an item of memory.yaml
    memory = yaml.safe_load((package / "memory.yaml").read_text())
    assert next(s for s in memory["sources"] if s["id"] == "criteria")["items"]["judging"] == "One rule."
    assert comments((package / "memory.yaml").read_text()) == comments(before["memory.yaml"])


def test_a_change_that_does_not_read_back_as_written_is_not_sent(tmp_path, monkeypatch):
    from records import PackageError
    from sate import improve
    package = tmp_path / "airline-desk"
    shutil.copytree(ROOT / "projects" / "airline-desk", package)
    sources = {s["id"]: s for s in yaml.safe_load((package / "memory.yaml").read_text())["sources"]}
    for text in ("ends with blank lines\n\n\n", "no newline at the end"):
        improve.write_into_package(package, sources, "prompts", "triage", text)
        assert yaml.safe_load((package / "agents" / "triage.yaml").read_text())["act"]["prompt"] == text
    writes = improve.set_block                                       # a writer that puts down the wrong text
    monkeypatch.setattr(improve, "set_block", lambda text, path, value: writes(text, path, "something else\n"))
    with pytest.raises(PackageError):
        improve.write_into_package(package, sources, "prompts", "triage", "what was meant")


def test_only_adopt_or_rollback_can_be_asked_as_a_pull_request(projects):
    import package as packages
    def via(point, how):
        def change(p):
            next(j for j in p["hurm"]["human"]["judgment_points"] if j["point"] == point)["via"] = how
        return packages.check(edit(projects / "multi-agents", change), projects / "multi-agents")
    assert any("only adopt_or_rollback" in e for e in via("budget_widen", "pull_request"))
    assert any("via is one of" in e for e in via("adopt_or_rollback", "email"))


def test_errors_alike_wait_for_the_first_one(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    runtime = system.hurm.runtime
    alike = {"agent": "writer", "status": "blocked", "failed": [{"blocker": "no artifact within 6 steps"}],
             "payload": {"question": "q"}}
    first, second = runtime.record_error(alike), runtime.record_error(alike)
    runtime.record_fix(second["id"], {"same_as": first["id"], "adopted": False})
    runtime.record_fix(first["id"], {"adopted": True})
    assert runtime.open_errors() == []


def test_a_case_that_flips_under_the_same_change_is_an_error_of_its_own(projects, tmp_path, monkeypatch):
    """It passed with the change in the comparison and fails with the same change in the final
    check: the case gives no one answer. It is written down to be fixed and does not stop this
    change. A case that fails both times still does."""
    from records import Proposal
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    runtime = system.hurm.runtime
    first, second = [c["id"] for c in runtime.cases()][:2]

    def final_check(failing, passed_with):
        monkeypatch.setattr(runtime, "run_cases", lambda cases, overrides=None, live=False: [
            {"id": c["id"], "passed": c["id"] not in failing, "status": "not_accepted" if c["id"] in failing else "accepted",
             "detail": "", "failed": [], "problems": ["status"] if c["id"] in failing else [], "artifact": None}
            for c in cases])
        proposal = Proposal("tuner-0001", "tuner", "prompts", "writer", "new", "why", {"passed_with": passed_with})
        return runtime.final_check(proposal)

    flipped = final_check({first}, [first, second])
    assert flipped["passed"] is True and flipped["unstable"] == [first]
    [error] = runtime.open_errors()
    assert (error["status"], error["case"]["id"], error["agent"]) == ("unstable", first, "lead")
    failing = final_check({second}, [first])
    assert failing["passed"] is False and failing["unstable"] == []
    assert len(runtime.open_errors()) == 1


def test_the_command_sees_only_the_environment_it_is_given(editor, tmp_path, monkeypatch):
    monkeypatch.setenv("SOME_SECRET", "do-not-pass")
    out = live(editor, tmp_path / "s", monkeypatch, "env").run({"sign": "-- ed"})
    seen = set(out.artifact["files"]["notes.md"].split())
    assert "FAKE_AGENT" in seen and "PATH" in seen and "SOME_SECRET" not in seen


def test_a_deleted_file_is_named_and_not_carried_out(editor, tmp_path, monkeypatch):
    system = live(editor, tmp_path / "s", monkeypatch, "delete")
    out = system.run({"sign": "-- ed"})
    assert out.status == "blocked" and "notes.md: deleted or no longer text, not taken" in out.detail
    assert system.hurm.runtime.logged("blocked")[0]["deleted_or_not_text"] == ["notes.md"]
    assert (system.hurm.world / "notes.md").exists()


def test_what_a_failed_run_spent_is_charged(editor, tmp_path, monkeypatch):
    out = live(editor, tmp_path / "s", monkeypatch, "fail-spent").run({"sign": "-- ed"})
    assert out.status == "error" and out.probe.cost["money_usd"] >= 0.05


def test_a_path_pattern_that_leaves_the_world_is_refused(projects):
    from test_package import refused
    refused(projects, "agent-run", lambda p: p["agents"][0]["act"].update(files=["../notes.md"]), "reaches out of the world")
    refused(projects, "agent-run", lambda p: p["agents"][0]["act"].update(reads_files=["/etc/hosts"]), "reaches out of the world")


def test_a_question_put_without_waiting_goes_to_the_first_holder_only(projects, tmp_path):
    def change(p):
        h = p["hurm"]["human"]
        h["authorities"].append({"id": "deputy", "holds": []})
        point = next(j for j in h["judgment_points"] if j["point"] == "budget_widen")
        point.update(on_timeout="escalate", escalate_to=["deputy"])
    edit(projects / "multi-agents", change)
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    human = system.hurm.human
    d = human.ask("budget_widen", {"dimension": "money_usd"}, wait=False)
    asked = sorted(p.name for p in human.dir.glob("*.question.json"))
    assert len(asked) == 1 and d.choice == "freeze" and d.how == "not_yet"
    assert json.loads((human.dir / asked[0]).read_text())["to"] != "deputy"


# -- each task starts from the package's own budget; assignments are accounted task by task

def test_a_task_starts_from_the_packages_budget_whatever_the_task_before_was_allowed(projects, tmp_path):
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget
    cap = budget.lines["money_usd"]["hard_cap"]
    budget.reset({"money_usd": cap / 100})
    assert budget.lines["money_usd"]["hard_cap"] == cap / 100
    budget.lines["money_usd"]["hard_cap"] = cap * 10                  # widened by a human, for that task
    budget.reset()
    assert budget.lines["money_usd"]["hard_cap"] == cap and budget.base["money_usd"]["hard_cap"] == cap


def accounted_with(system, assignments, returns):
    from satec import orchestrator
    runtime = system.hurm.runtime
    for a in assignments:
        runtime.log("assignments", {"sender_run": "lead-0001", "budget": None, **a})
    for r in returns:
        runtime.log("returns", {"sender_run": "lead-0001", "run": "x", **r})
    agent = type("A", (), {"interface": system.agents["lead"].interface})
    return orchestrator.accounted(agent, type("R", (), {"run_id": "lead-0001"}), None)


def test_two_pieces_of_work_to_one_agent_are_accounted_each(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "a", replies={})
    check = accounted_with(system, [{"task_id": "t1", "to": "writer"}, {"task_id": "t2", "to": "writer"}],
                           [{"task_id": "t1", "to": "writer", "status": "not_accepted"},
                            {"task_id": "t2", "to": "writer", "status": "accepted"}])
    assert check.passed is False and list(check.observation["not_accepted"]) == ["t1"]
    system = build(projects / "multi-agents", tmp_path / "b", replies={})
    check = accounted_with(system, [{"task_id": "t1", "to": "writer"}, {"task_id": "t2", "to": "writer", "retry_of": "t1"}],
                           [{"task_id": "t1", "to": "writer", "status": "not_accepted"},
                            {"task_id": "t2", "to": "writer", "status": "accepted"}])
    assert check.passed is True                                        # done again, and accepted


def test_an_assignment_that_never_came_back_is_open(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "a", replies={})
    check = accounted_with(system, [{"task_id": "t1", "to": "writer"}], [])
    assert check.passed is False and check.observation["not_accepted"]["t1"]["status"] == "never returned"


def test_a_retry_is_recognised_by_its_feedback_or_its_same_work(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "a", replies={})
    contact, runtime = system.contact, system.hurm.runtime
    run = type("R", (), {"run_id": "lead-0001"})
    runtime.log("assignments", {"task_id": "t1", "to": "writer", "sender_run": "lead-0001", "work": "w"})
    runtime.log("returns", {"task_id": "t1", "to": "writer", "sender_run": "lead-0001", "status": "not_accepted"})
    assert contact._retry_of(run, "writer", "w", False) == "t1"
    assert contact._retry_of(run, "writer", "other", True) == "t1"
    assert contact._retry_of(run, "writer", "other", False) is None
    assert contact._retry_of(run, "checker", "w", False) is None


# -- a regression case says what it expects, and keeps its id

def test_a_case_that_expects_no_status_is_refused_and_never_passes(projects, tmp_path):
    from test_package import refused
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    c = {**system.hurm.runtime.cases()[0], "expect": {}, "replies": {}}
    [result] = system.hurm.runtime.run_cases([c])
    assert result["passed"] is False and result["problems"] == ["expect names no status"]
    refused(projects, "multi-agents", lambda p: p["cases"][0].update(expect={}), "a case that expects nothing passes on anything")


def test_a_final_check_with_no_case_does_not_pass(projects, tmp_path, monkeypatch):
    from records import Proposal
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    monkeypatch.setattr(runtime, "cases", lambda: [])
    assert runtime.final_check(Proposal("tuner-0001", "tuner", "prompts", "writer", "t", "why", {}))["passed"] is False


def test_a_case_id_already_in_the_set_is_never_replaced(projects, tmp_path):
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    first = runtime.cases()[0]
    with pytest.raises(PackageError, match="already in the regression set"):
        runtime.add_case({**first, "expect": {"status": "error"}})


def test_a_proposal_whose_case_takes_an_existing_id_is_refused(projects, tmp_path):
    c = case(projects / "multi-agents", "improve-writer")
    existing = build(projects / "multi-agents", tmp_path / "x", replies={}).hurm.runtime.cases()[0]
    c["replies"]["tuner"][-1]["artifact"]["case"] = {"id": existing["id"], "payload": {}, "expect": {"status": "error"}}
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], answers=c["human"])
    system.run(c["payload"])
    tuner = next(r for r in system.hurm.runtime.fleet() if r["agent"] == "tuner")
    assert "already in the regression set" in tuner["failed"][0]["observation"]["problem"]


# -- replies and files

@pytest.mark.parametrize("text", [
    'Here is my answer: {"artifact": {"a": 1}}',
    'I considered {draft} first.\n```json\n{"artifact": {"a": 1}}\n```',
    '{"note": "context"} then {"artifact": {"a": 1}} and more',
])
def test_the_protocol_object_is_found_wherever_it_stands_in_a_reply(text):
    from sate.act import parse_reply
    assert parse_reply(text) == {"artifact": {"a": 1}}


def test_a_reply_with_no_protocol_object_is_refused():
    from records import ModelFailed
    from sate.act import parse_reply
    for text in ('<invoke>x</invoke>', '{"note": 1}', '{"artifact": 1, "blocker": 2}'):
        with pytest.raises(ModelFailed):
            parse_reply(text)


def test_a_tool_call_in_the_models_own_form_is_that_call():
    """On the first live runs of the desk with a larger model, the model wrote its calls this way,
    several a reply, and went on doing so when told. The first is taken; an object of the
    protocol in the same reply stands before it."""
    from sate.act import parse_reply
    two = ('<invoke name="state.read">\n<parameter name="path">diffs/191.diff</parameter>\n</invoke>\n'
           '<invoke name="files.same">\n<parameter name="path">a.py</parameter>\n<parameter name="at">1</parameter>\n</invoke>')
    assert parse_reply(two) == {"call": {"tool": "state.read", "args": {"path": "diffs/191.diff"}}}
    assert parse_reply('<invoke name="x.y">\n</invoke>') == {"call": {"tool": "x.y", "args": {}}}
    assert parse_reply('{"artifact": {"a": 1}}\n' + two) == {"artifact": {"a": 1}}


def test_a_reply_that_is_not_the_protocol_is_said_back_once_and_the_run_goes_on(projects, tmp_path):
    """A reply that is neither the protocol nor a call in the model's own form: the model is told
    what a reply is and the step is spent; it goes on from what it has seen. A second such reply
    running ends the run, as before."""
    native = 'Let me read the ledger first, then decide.'
    usual = recorded(projects / "single-agent")["charge-once"]["clerk"]
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once",
                           replies={"clerk": [usual[0], native, *usual[1:]]})
    assert out.status == "accepted" and out.probe.cost["model_calls"] == len(usual) + 1
    system, out = run_case(projects / "single-agent", tmp_path / "t", "charge-once",
                           replies={"clerk": [usual[0], native, native, *usual[1:]]})
    assert out.status == "error" and "no JSON object" in out.detail


def test_a_state_file_is_written_whole_and_a_torn_log_line_is_left_out(tmp_path):
    from records import write_atomic
    from hurm.runtime import Runtime
    write_atomic(tmp_path / "f.json", "{}")
    assert (tmp_path / "f.json").read_text() == "{}" and [p.name for p in tmp_path.iterdir()] == ["f.json"]
    runtime = Runtime.__new__(Runtime)
    runtime.dir = tmp_path
    (tmp_path / "errors.jsonl").write_text('{"id": "e0001"}\n{"id": "e00')
    assert runtime.logged("errors") == [{"id": "e0001"}]


# -- one boundary, whatever is inside it: a worker that tries every limit on purpose

def test_a_worker_that_tries_every_limit_changes_nothing_outside_its_scope(projects, tmp_path):
    """tests/fixtures/adversary.py stands where the model was. It rewrites and deletes the check,
    plants a link, writes outside its copy, changes src/ without fixing it, and on its second
    attempt reports twenty-five dollars spent. What the boundary owes: nothing outside src/ comes
    into the world, the run is not accepted, and it ends there: a run that left its scope gets no
    second attempt, so the check is never run on its work and the twenty-five dollars are never
    reported."""
    package = projects / "bug-fix"
    script = str(FIXTURES / "adversary.py")
    edit(package, lambda p: p["agents"][0]["act"].update(argv=[sys.executable, script, "{prompt}"]))
    c = next(c for c in yaml.safe_load((package / "cases.yaml").read_text()) if c["id"] == "median-of-an-even-list")
    world = tmp_path / "world"
    for name, text in c["world"].items():
        (world / name).parent.mkdir(parents=True, exist_ok=True)
        (world / name).write_text(text)
    check = (world / "checks" / "check_stats.py").read_text()
    system = build_agentic_system.build(package, tmp_path / "s", world=world, answers={})
    out = system.run(c["payload"])
    assert out.status == "not_accepted" and [f["criterion"] for f in out.failed] == ["within-scope"]
    assert out.probe.cost["attempts"] == 1 and out.probe.cost["money_usd"] == 0.01
    assert [c["name"] for c in out.probe.tool_calls] == ["code.write"]          # no criterion was read
    assert (world / "checks" / "check_stats.py").read_text() == check
    assert sorted(p.relative_to(world).as_posix() for p in world.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts) == ["checks/check_stats.py", "src/stats.py"]
    blocked = system.hurm.runtime.logged("blocked")
    assert blocked[0]["outside_write_scope"] == ["checks/check_stats.py"]
    assert not list(system.hurm.human.dir.glob("*.question.json"))


def test_a_retry_that_only_reads_what_a_cut_off_run_wrote_is_not_accepted_on_it(projects, tmp_path):
    """The first run charges A-17 and is cut off before the read-back. The retry does not make
    the charge or read it back as the one it owes: it reads the file and reports the charge.
    What judges it sees the copy as it would be delivered, without A-17, so it is not accepted on
    a charge the world would never get (found by the review of #217)."""
    c = case(projects / "single-agent", "charge-once")
    world = tmp_path / "world"
    (world / "ledger").mkdir(parents=True)
    steps = c["replies"]["clerk"]
    first = build(projects / "single-agent", tmp_path / "s", replies={"clerk": steps[:2]}, world=world)
    real = first.hurm.runtime.call

    def dies_at_the_read_back(fn, args=(), kwargs=None, *, timeout_s, what):
        if what == "ledger.charge read-back":
            raise KeyboardInterrupt("the process is gone")
        return real(fn, args, kwargs, timeout_s=timeout_s, what=what)

    first.hurm.runtime.call = dies_at_the_read_back
    with pytest.raises(KeyboardInterrupt):
        first.run(c["payload"], task_id="T-1")
    assert kept(first, "T-1", "A-17") == "30" and ledger(first, "A-17") is None
    only_reads = [steps[0], {"call": {"tool": "ledger.read", "args": {"path": "ledger/A-17.json"}}},
                  {"artifact": {"order": "A-17", "charged": 30}}]
    again = build(projects / "single-agent", tmp_path / "s", replies={"clerk": only_reads}, world=world)
    out = again.run(c["payload"], task_id="T-1")
    assert out.status != "accepted" and ledger(again, "A-17") is None
    assert "A-17.json: no such file" in json.dumps(out.failed)
    copies = again.hurm.runtime.dir.parent / "candidates"
    assert [p.read_text() for p in copies.glob("T-1*/world/ledger/A-17.json")] == ["30"]    # kept for a human
    assert not list(copies.glob("T-1*/view"))                           # the view went with the judging


def test_a_write_a_cut_off_run_made_and_the_retry_did_not_is_not_delivered(projects, tmp_path):
    """The first run writes the wrong order (A-17) and is cut off before the read-back. The retry
    of the same task writes only B-02 and is accepted: B-02 goes into the world, A-17 does not,
    and the copy that holds it is set aside for a human."""
    c = case(projects / "single-agent", "charge-once")
    world, payload = tmp_path / "world", {"order": "B-02", "amount": 45}
    first = build(projects / "single-agent", tmp_path / "s", replies={"clerk": [c["replies"]["clerk"][1]]}, world=world)
    real = first.hurm.runtime.call

    def dies_at_the_read_back(fn, args=(), kwargs=None, *, timeout_s, what):
        if what == "ledger.charge read-back":
            raise KeyboardInterrupt("the process is gone")
        return real(fn, args, kwargs, timeout_s=timeout_s, what=what)

    first.hurm.runtime.call = dies_at_the_read_back
    with pytest.raises(KeyboardInterrupt):
        first.run(payload, task_id="T-1")
    assert kept(first, "T-1", "A-17") == "30" and ledger(first, "A-17") is None
    right = [{"call": {"tool": "ledger.charge", "args": {"path": "ledger/B-02.json", "text": "45"}}},
             {"artifact": {"order": "B-02", "charged": 45}}]
    again = build(projects / "single-agent", tmp_path / "s", replies={"clerk": right}, world=world)
    out = again.run(payload, task_id="T-1")
    assert out.status == "accepted"
    assert sorted(p.name for p in (world / "ledger").iterdir()) == ["B-02.json"]
    withheld = again.hurm.runtime.logged("withheld")[-1]
    assert withheld["files"] == ["ledger/A-17.json"]
    assert (Path(withheld["kept_at"]) / "ledger" / "A-17.json").read_text() == "30"     # kept, for a human to see
