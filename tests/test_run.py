"""Running whole systems: the project packages on their own cases, recursion, recovery after an
interruption, an Act stage that is a command, and the command line."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ROOT, agent_spec, build, case, edit, run_case

import build_agent
import build_agentic_system
import build_multi_agents
from records import PackageError

FIXTURES = ROOT / "tests" / "fixtures"


# -- the project packages

@pytest.mark.parametrize("name, cases", [("template", 2), ("single-agent", 4), ("multi-agents", 3),
                                         ("recursive-system", 2), ("recursive-system/systems/desk", 2)])
def test_every_project_passes_its_own_cases(projects, tmp_path, name, cases):
    results = build(projects / name, tmp_path / "s").regress()
    assert len(results) == cases
    assert all(r["passed"] for r in results), [r for r in results if not r["passed"]]


def test_a_case_whose_expectation_is_wrong_fails(projects, tmp_path):
    path = projects / "single-agent" / "cases" / "charge-once.json"
    c = json.loads(path.read_text())
    c["expect"]["artifact"]["charged"] = 31
    path.write_text(json.dumps(c))
    results = {r["id"]: r for r in build(projects / "single-agent", tmp_path / "s").regress()}
    assert results["charge-once"]["passed"] is False
    assert "artifact.charged: expected 31, got 30" in results["charge-once"]["problems"]
    assert results["already-charged"]["passed"] is True


def test_the_three_build_files_take_what_they_are_for(projects):
    with pytest.raises(PackageError, match="exactly one agent"):
        build_agent.build(projects / "multi-agents")
    with pytest.raises(PackageError, match="child system"):
        build_multi_agents.build(projects / "recursive-system")
    with pytest.raises(PackageError, match="build_multi_agents.py"):
        build_agent.build(projects / "recursive-system")
    assert build_multi_agents.build(projects / "single-agent").entry == "clerk"       # the larger takes the smaller
    assert build_agentic_system.build(projects / "multi-agents").entry == "lead"


# -- the lifecycle

def test_a_failed_check_sends_the_work_back_with_feedback_and_the_second_attempt_is_accepted(projects, tmp_path):
    system, out = run_case(projects / "template", tmp_path / "s", "too-short-then-revised")
    assert out.status == "accepted" and out.stages == ["create", "act", "eval", "act", "eval", "output", "deliver"]
    assert out.probe.cost["attempts"] == 2


def test_attempts_are_bounded(projects, tmp_path):
    c = case(projects / "template", "too-short-then-revised")
    c["replies"]["agent"] = [{"artifact": {"answer": "No."}}] * 5
    system = build(projects / "template", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    assert out.status == "not_accepted" and out.detail == "answer-given"
    assert out.probe.cost["attempts"] == 2 and len(c["replies"]["agent"]) == 3


def test_an_input_that_does_not_fit_is_refused_at_create(projects, tmp_path):
    system = build(projects / "single-agent", tmp_path / "s", replies={"clerk": []})
    out = system.run({"order": "A-1"})
    assert out.status == "blocked" and "amount" in out.detail
    assert out.stages == ["create", "output", "deliver"] and out.probe.cost["model_calls"] == 0


def test_a_reply_that_is_not_the_protocol_is_an_error_not_a_guess(projects, tmp_path):
    system = build(projects / "template", tmp_path / "s", replies={"agent": ["Sure! Here is my answer."]})
    out = system.run({"task": "anything"})
    assert (out.status, out.probe.error_class) == ("error", "model")


def test_a_human_stop_ends_the_run_before_the_next_step(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    system = build(projects / "single-agent", tmp_path / "s", replies=c["replies"], answers={"stop": True})
    out = system.run(c["payload"])
    assert (out.status, out.probe.error_class) == ("stopped", "human_stop")
    assert json.loads((system.hurm.world / "ledger.json").read_text()) == {"charges": []}


def test_an_accepted_run_writes_back_two_copies_and_only_inside_its_scope(projects, tmp_path):
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once")
    memory = system.hurm.memory
    assert memory.names("results") == [f"{out.task_id}.json"] and memory.names("log") == [f"{out.run_id}.md"]
    assert json.loads(memory.read("results", f"{out.task_id}.json"))["artifact"] == {"order": "A-17", "charged": 30}
    assert memory.versions("prompts") == {"clerk.md": "v1"} and memory.versions("criteria") == {"criteria.json": "v1"}


def test_a_recorded_reply_can_depend_on_the_prompt_it_answers(projects, tmp_path):
    replies = {"agent": [{"when": "no such words", "reply": {"blocker": "wrong branch"}},
                         {"when": "what a regression case is for", "reply": {"artifact": {"answer": "It guards what once worked."}}}]}
    out = build(projects / "template", tmp_path / "s", replies=replies).run(
        {"task": "Say in one sentence what a regression case is for."})
    assert out.status == "accepted"


# -- recovery: an interrupted write is not made twice

def test_a_charge_interrupted_before_it_was_confirmed_is_not_made_again(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    charge_then_die = [c["replies"]["clerk"][1]]
    first = build(projects / "single-agent", tmp_path / "s", replies={"clerk": charge_then_die})
    real = first.hurm.runtime.call

    def dies_at_the_read_back(fn, args=(), kwargs=None, *, timeout_s, what):
        if what == "ledger.charge read-back":
            raise KeyboardInterrupt("the process is gone")
        return real(fn, args, kwargs, timeout_s=timeout_s, what=what)

    first.hurm.runtime.call = dies_at_the_read_back
    with pytest.raises(KeyboardInterrupt):
        first.run(c["payload"], task_id="T-1")
    ledger = first.hurm.world / "ledger.json"
    assert len(json.loads(ledger.read_text())["charges"]) == 1           # the charge went through; nobody knows

    again = build(projects / "single-agent", tmp_path / "s", replies={"clerk": [c["replies"]["clerk"][1], c["replies"]["clerk"][2]]})
    out = again.run(c["payload"], task_id="T-1")
    assert out.status == "accepted"
    assert json.loads(ledger.read_text())["charges"] == [{"order": "A-17", "amount": 30}]
    charge = next(t for t in out.probe.tool_calls if t["name"] == "ledger.charge")
    assert (charge["outcome"], charge["readback"]) == ("already_done", True)
    assert again.hurm.memory.restore_point("clerk", "T-1") is None       # nothing is owed any more


def test_a_charge_that_never_started_is_made_on_the_retry(projects, tmp_path):
    c = case(projects / "single-agent", "charge-once")
    first = build(projects / "single-agent", tmp_path / "s", replies={"clerk": [c["replies"]["clerk"][1]]})
    real = first.hurm.runtime.call

    def dies_before_the_tool(fn, args=(), kwargs=None, *, timeout_s, what):
        if what == "ledger.charge":
            raise KeyboardInterrupt("the process is gone")
        return real(fn, args, kwargs, timeout_s=timeout_s, what=what)

    first.hurm.runtime.call = dies_before_the_tool
    with pytest.raises(KeyboardInterrupt):
        first.run(c["payload"], task_id="T-2")
    again = build(projects / "single-agent", tmp_path / "s", replies={"clerk": c["replies"]["clerk"][1:]})
    out = again.run(c["payload"], task_id="T-2")
    charge = next(t for t in out.probe.tool_calls if t["name"] == "ledger.charge")
    assert (out.status, charge["outcome"]) == ("accepted", "ok")
    assert len(json.loads((again.hurm.world / "ledger.json").read_text())["charges"]) == 1


# -- several agents

def test_an_orchestrator_cannot_pass_off_work_that_came_back_unaccepted(projects, tmp_path):
    c = case(projects / "multi-agents", "no-section")
    c["replies"]["lead"][-1] = {"artifact": {"reply": "Yes, we match any price (S2).", "section": "S2"}}
    c["replies"]["checker"] = [{"artifact": {"verdict": "accept", "evidence": ["looks fine"]}}]
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    assert out.status == "not_accepted" and "assignments-accounted" in out.detail


def test_fan_out_is_bounded(projects, tmp_path):
    edit(projects / "multi-agents", lambda p: agent_spec(p, "lead").update(fan_out=1))
    c = case(projects / "multi-agents", "refund-window")
    ask = c["replies"]["lead"][0]
    c["replies"]["lead"] = [ask, ask, c["replies"]["lead"][-1]]
    c["replies"]["writer"] = c["replies"]["writer"] * 2
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    assert out.status == "blocked" and "fan-out is bounded at 1" in out.detail
    assert [a["to"] for a in system.hurm.runtime.logged("assignments")] == ["writer"]


def test_an_adopted_change_can_be_rolled_back_by_the_human(projects, tmp_path):
    from sate import improve
    c = case(projects / "multi-agents", "improve-writer")
    c["human"]["adopt_or_rollback"].append({"choice": "approve"})
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"], answers=c["human"])
    assert system.run(c["payload"]).status == "accepted"
    memory = system.hurm.memory
    assert memory.versions("prompts")["writer.md"] == "v2"
    result = improve.rollback(system.hurm, "prompts", "writer.md", "v1")
    assert result["rolled_back"] is True and (result["version"], result["restores"]) == ("v3", "v1")
    assert memory.history("prompts", "writer.md")[-1]["by"] == "owner"
    assert memory.read("prompts", "writer.md") == memory.read("prompts", "writer.md", "v1")
    assert [v["kind"] for v in memory.history("prompts", "writer.md")] == ["seed", "reusable-change", "rollback"]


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
    assert {r["agent"] for r in system.hurm.runtime.fleet()} == {"director"}        # it sees its own runs only
    assert {r["agent"] for r in desk.hurm.runtime.fleet()} == {"front"}
    assert {r["agent"] for r in answers.hurm.runtime.fleet()} >= {"lead", "writer", "checker"}
    assert json.loads((billing.hurm.world / "ledger.json").read_text())["charges"] == [{"order": "A-17", "amount": 30}]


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
    edit(projects / "recursive-system" / "systems" / "desk",
         lambda p: p["hurm"]["tooluse"]["tools"][2]["budget"].update(money_usd=50.0))
    system, _ = run_case(projects / "recursive-system", tmp_path / "t", "question-and-payment")
    assert system.children["desk"].children["billing"].hurm.runtime.budget.lines["money_usd"]["hard_cap"] == 0.5


def test_a_child_that_stops_comes_back_as_a_status_and_the_parent_cannot_claim_its_work(projects, tmp_path):
    edit(projects / "single-agent", lambda p: p["hurm"]["runtime"]["budget"][1].update(warning=1, hard_cap=2))
    system, out = run_case(projects / "recursive-system", tmp_path / "s", "question-and-payment")
    desk = system.children["desk"]
    returned = {r["to"]: r["status"] for r in desk.hurm.runtime.logged("returns")}
    assert returned == {"answers": "accepted", "billing": "stopped"}
    assert out.status == "not_accepted"
    # the clerk had charged before it was stopped: the charge stands, nobody reports it as done,
    # and the restore point is kept so the next run of this task finds it
    billing = desk.children["billing"]
    assert len(json.loads((billing.hurm.world / "ledger.json").read_text())["charges"]) == 1
    stopped = billing.hurm.runtime.fleet()[0]
    assert stopped["probe"]["error_class"] == "hard_cap"
    assert billing.hurm.memory.restore_point("clerk", stopped["task_id"]) is not None


# -- an Act stage that is one whole run of a command

@pytest.fixture
def editor(tmp_path):
    shutil.copytree(FIXTURES / "agent-run", tmp_path / "pkg")
    script = str(tmp_path / "pkg" / "fake_agent.py")
    edit(tmp_path / "pkg", lambda p: p["agents"][0]["sate"]["act"].update(argv=[sys.executable, script, "{prompt}"]))
    return tmp_path / "pkg"


def live(package_dir, state, monkeypatch, mode):
    """Build with no recorded replies: the command really runs."""
    monkeypatch.setenv("FAKE_AGENT", mode)
    return build_agent.build(package_dir, state, answers={})


def test_the_fixture_package_passes_its_recorded_case(editor, tmp_path):
    assert all(r["passed"] for r in build(editor, tmp_path / "s").regress())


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
    assert (system.hurm.world / "brief.md").read_text() == "the brief\n" and not (system.hurm.world / "new.md").exists()


def test_a_run_that_changed_nothing_in_scope_is_blocked(editor, tmp_path, monkeypatch):
    out = live(editor, tmp_path / "s", monkeypatch, "outside-only").run({"sign": "-- ed"})
    assert out.status == "blocked" and "changed nothing inside its write scope" in out.detail


def test_a_link_in_place_of_a_file_does_not_come_back(editor, tmp_path, monkeypatch):
    out = live(editor, tmp_path / "s", monkeypatch, "link").run({"sign": "-- ed"})
    assert out.status == "blocked" and out.artifact is None


def test_a_command_that_fails_is_an_error(editor, tmp_path, monkeypatch):
    out = live(editor, tmp_path / "s", monkeypatch, "fail").run({"sign": "-- ed"})
    assert (out.status, out.probe.error_class) == ("error", "model") and "gave up" in out.detail


def test_a_command_that_hangs_is_killed_at_its_timeout(editor, tmp_path, monkeypatch):
    edit(editor, lambda p: p["agents"][0]["sate"]["act"].update(timeout_s=0.5))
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
    for line in ("support-company:", "  desk:", "    answers:", "    billing:", "orchestrator director <- entry", "      evolver tuner"):
        assert line in out, line


def test_regress_says_what_passed_and_exits_with_it(projects):
    code, out, _ = cli("build_agent.py", projects / "single-agent", "--regress")
    assert code == 0 and "charge-once: 4 of 4 cases pass" in out
    path = projects / "single-agent" / "cases" / "charge-once.json"
    path.write_text(path.read_text().replace('"status": "accepted"', '"status": "blocked"'))
    code, out, _ = cli("build_agent.py", projects / "single-agent", "--regress")
    assert code == 1 and "FAIL charge-once" in out and "3 of 4 cases pass" in out


def test_one_case_prints_its_output(projects):
    code, out, _ = cli("build_multi_agents.py", projects / "multi-agents", "--case",
                       projects / "multi-agents" / "runs" / "improve-writer.json")
    result = json.loads(out)
    assert code == 0 and result["status"] == "accepted" and result["artifact"]["reply"].endswith("(S1).")
    code, out, _ = cli("build_agent.py", projects / "single-agent", "--case", "unlisted-tool")
    assert code == 2 and json.loads(out)["status"] == "blocked"


def test_a_broken_package_is_refused_with_every_problem_named(projects):
    edit(projects / "template", lambda p: (p.update(entry="nobody"), p["hurm"]["human"].update(protected=[])))
    code, _, err = cli("build_agent.py", projects / "template")
    assert code == 3 and "is not one of the agents" in err and "`protected` is empty" in err


def test_the_wrong_build_file_says_which_one_to_use(projects):
    code, _, err = cli("build_agent.py", projects / "multi-agents")
    assert code == 3 and "build_multi_agents.py" in err
    code, _, err = cli("build_multi_agents.py", projects / "recursive-system")
    assert code == 3 and "build_agentic_system.py" in err
