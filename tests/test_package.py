"""A project package is checked whole before anything is built, and everything wrong with it is
said at once."""
import json

import pytest
from conftest import agent_spec, edit

import package as packages
from records import PackageError


@pytest.mark.parametrize("name", ["template", "single-agent", "multi-agents", "recursive-system",
                                  "recursive-system/systems/desk"])
def test_every_project_package_is_accepted(projects, name):
    assert packages.check(packages.read(projects / name), projects / name) == []


def refused(projects, name, change, *words):
    package = edit(projects / name, change)
    errors = packages.check(package, projects / name)
    assert errors, "the package was accepted"
    for w in words:
        assert any(w in e for e in errors), f"{w!r} not in {errors}"
    with pytest.raises(PackageError):
        packages.load(projects / name)


def test_an_unknown_top_level_key_is_refused(projects):
    refused(projects, "template", lambda p: p.update(flow=[]), "exactly these keys")


def test_a_folder_with_no_package_json_is_not_a_package(tmp_path):
    with pytest.raises(PackageError, match="no package.json"):
        packages.load(tmp_path)


def test_an_entry_that_is_not_an_agent_is_refused(projects):
    refused(projects, "template", lambda p: p.update(entry="nobody"), "is not one of the agents")


def test_a_fifth_role_is_refused(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent").update(role="planner"), "role must be one of")


def test_a_stage_that_is_not_one_of_the_four_is_refused(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent")["sate"].update(reflect={}), "sate has recreate, act, evaluate, improve")


def test_a_prompt_outside_the_agents_reads_is_refused(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent")["sate"]["recreate"].update(reads=["criteria"]),
            "not in its reads")


def test_a_prompt_that_is_not_in_the_package_is_refused(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent")["sate"]["act"]["prompt"].update(name="missing.md"),
            "is not in the package")


def test_a_criterion_read_by_a_tool_off_the_whitelist_is_refused(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent")["sate"]["recreate"].update(tools=[]),
            "not on the agent's whitelist")


def test_a_criterion_read_by_an_act_tool_is_refused(projects):
    def change(p):
        agent_spec(p, "clerk")["sate"]["evaluate"]["criteria"][0]["by"] = "ledger.charge"
    refused(projects, "single-agent", change, "a criterion is read, not acted")


def test_a_system_with_no_regression_case_is_refused(projects):
    for f in (projects / "template" / "cases").glob("*.json"):
        f.unlink()
    refused(projects, "template", lambda p: None, "no case in cases/")


def test_an_orchestrator_needs_a_fan_out_bound_and_someone_to_assign_to(projects):
    refused(projects, "multi-agents", lambda p: agent_spec(p, "lead").update(fan_out=0), "fan_out")

    def no_delegate(p):
        agent_spec(p, "lead")["sate"]["recreate"]["tools"] = ["reply.cites"]
        agent_spec(p, "lead")["sate"]["evaluate"]["criteria"] = []
        agent_spec(p, "lead")["sate"]["improve"] = {"n": 1}
    refused(projects, "multi-agents", no_delegate, "nobody to assign work to")


def test_an_improvement_loop_needs_an_evolver_to_hand_runs_to(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent")["sate"].update(improve={"n": 2}),
            "hands its runs to an Evolver")


def test_a_child_system_that_is_not_there_is_refused(projects):
    refused(projects, "recursive-system", lambda p: p["systems"].update(desk="systems/nowhere"), "holds no package.json")


def test_a_system_cannot_be_its_own_child(projects):
    import build_agentic_system
    desk = projects / "recursive-system" / "systems" / "desk"
    edit(desk, lambda p: p["systems"].update(billing="../.."))
    with pytest.raises(PackageError, match="its own child"):
        build_agentic_system.build(projects / "recursive-system")


def test_all_problems_are_reported_together(projects):
    def change(p):
        a = agent_spec(p, "clerk")["sate"]
        a["recreate"]["seed"] = "seven"
        del p["hurm"]["tooluse"]["tools"][1]["readback"]
    package = edit(projects / "single-agent", change)
    errors = packages.check(package, projects / "single-agent")
    assert any("readback" in e for e in errors)
    del package["hurm"]["tooluse"]["tools"][1]
    agent_spec(package, "clerk")["sate"]["recreate"]["tools"].remove("ledger.charge")
    errors = packages.check(package, projects / "single-agent")
    assert any("seed must be a whole number" in e for e in errors)
    assert json.dumps(errors)
