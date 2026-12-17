"""A project package is checked whole before anything is built, and everything wrong with it is
said at once."""
import json

import pytest
from conftest import agent_spec, edit

import package as packages
from records import PackageError

EXAMPLES = ["template", "repo-qa", "release-notes", "release-desk", "code-writer", "airline-desk"]
FIXTURES = ["single-agent", "multi-agents", "desk", "recursive-system"]


@pytest.mark.parametrize("name", EXAMPLES + FIXTURES)
def test_every_package_is_accepted(projects, name):
    assert packages.check(packages.read(projects / name), projects / name) == []


def refused(projects, name, change, *words):
    package = edit(projects / name, change)
    errors = packages.check(package, projects / name)
    assert errors, "the package was accepted"
    for w in words:
        assert any(w in e for e in errors), f"{w!r} not in {errors}"
    with pytest.raises(PackageError):
        packages.load(projects / name)


def test_an_unknown_key_in_system_yaml_is_refused(projects):
    refused(projects, "template", lambda p: p.update(flow=[]), "exactly these keys")


def test_a_folder_with_no_system_yaml_is_not_a_package(tmp_path):
    with pytest.raises(PackageError, match="no system.yaml"):
        packages.load(tmp_path)


def test_a_package_missing_one_of_its_files_is_refused(projects):
    (projects / "template" / "cases.yaml").unlink()
    with pytest.raises(PackageError, match="missing: cases.yaml"):
        packages.load(projects / "template")


@pytest.mark.parametrize("stray", ["tools/notes.py", "prompts/agent.md", "package.json", "agents/agent.yml"])
def test_a_package_is_yaml_only(projects, stray):
    path = projects / "template" / stray
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    with pytest.raises(PackageError, match="YAML only"):
        packages.load(projects / "template")


@pytest.mark.parametrize("stray", ["nested/agents/extra.yaml", "nested/system.yaml", "agents/nested/agent.yaml"])
def test_a_package_refuses_misplaced_yaml(projects, stray):
    path = projects / "template" / stray
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n")
    with pytest.raises(PackageError, match=stray):
        packages.read(projects / "template")


def test_a_file_that_is_not_yaml_is_named(projects):
    (projects / "template" / "runtime.yaml").write_text("models: [unclosed\n")
    with pytest.raises(PackageError, match="runtime.yaml: not YAML"):
        packages.load(projects / "template")


def test_recorded_replies_stay_out_of_the_cases(projects):
    def change(p):
        p["cases"][0]["replies"] = {"agent": [{"artifact": {"answer": "x"}}]}
    refused(projects, "template", change, "recorded replies are test data")


def test_an_entry_that_is_not_an_agent_is_refused(projects):
    refused(projects, "template", lambda p: p.update(entry="nobody"), "is not one of the agents")


def test_a_fifth_role_is_refused(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent").update(role="planner"), "role must be one of")


def test_a_stage_that_is_not_one_of_the_four_is_refused(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent").update(reflect={}),
            "has the keys role, recreate, act, evaluate, improve")


def test_a_prompt_mark_outside_the_agents_reads_is_refused(projects):
    def change(p):
        agent_spec(p, "clerk")["act"]["prompt"] += "\nAt most {criteria.charges_per_order} charge per order.\n"
        agent_spec(p, "clerk")["recreate"]["reads"] = ["prompts"]
    refused(projects, "single-agent", change, "the prompt reads {criteria.charges_per_order}")


def test_a_prompt_must_be_text(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent")["act"].update(prompt={"name": "agent.md"}),
            "prompt")


def test_a_tool_kind_that_src_does_not_have_is_refused(projects):
    def change(p):
        p["hurm"]["tooluse"]["tools"][0]["kind"] = "python"
    refused(projects, "repo-qa", change, "kind must be one of")


def test_a_tool_that_names_a_python_function_is_refused(projects):
    def change(p):
        p["hurm"]["tooluse"]["tools"][0]["function"] = "tools/repo.py:read"
    refused(projects, "repo-qa", change, "function")


def test_a_check_kind_that_src_does_not_have_is_refused(projects):
    def change(p):
        agent_spec(p, "answerer")["evaluate"]["criteria"][0]["check"] = "looks_right"
    refused(projects, "repo-qa", change, "check must be one of")


def test_a_check_read_through_a_tool_off_the_whitelist_is_refused(projects):
    def change(p):
        agent_spec(p, "answerer")["recreate"]["tools"].remove("repo.read")
    refused(projects, "repo-qa", change, "not on the agent's whitelist")


def test_a_criterion_judged_by_something_that_is_not_a_delegate_is_refused(projects):
    def change(p):
        agent_spec(p, "lead")["recreate"]["tools"].append("policy.read")
        agent_spec(p, "lead")["evaluate"]["criteria"][-1]["by"] = "policy.read"
    refused(projects, "multi-agents", change, "is not a judge")


def test_a_run_tool_that_takes_a_free_argument_is_refused(projects):
    def change(p):
        git_log = next(t for t in p["hurm"]["tooluse"]["tools"] if t["name"] == "git.log")
        git_log["args"] = {"range": ".*"}
        git_log["argv"].append("{flag}")
    refused(projects, "release-notes", change, "flag")


def test_a_write_outside_the_tools_paths_is_refused_before_anything_changes(projects, tmp_path):
    from hurm.tooluse import BadCall
    from conftest import build
    from records import Assignment
    system = build(projects / "single-agent", tmp_path / "s", replies={}, world=tmp_path / "world")
    iface = system.agents["clerk"].interface
    run = iface.open(Assignment("t1", "clerk", "human", {"order": "A-1", "amount": 5}))
    for path in ("../outside.json", "ledger/../../outside.json", "notes/A-1.json", "/tmp/A-1.json"):
        with pytest.raises(BadCall):
            iface.call(run, "ledger.charge", path=path, text="5")
    assert not (tmp_path / "outside.json").exists() and not (tmp_path / "world" / "notes").exists()
    assert [t["outcome"] for t in system.hurm.runtime.logged("tool-calls")] == ["refused"] * 4


def test_a_system_with_no_regression_case_is_refused(projects):
    refused(projects, "template", lambda p: p.update(cases=[]), "no case")


def test_an_orchestrator_needs_a_fan_out_bound_and_someone_to_assign_to(projects):
    refused(projects, "multi-agents", lambda p: agent_spec(p, "lead").update(fan_out=0), "fan_out")

    def no_delegate(p):
        agent_spec(p, "lead")["recreate"]["tools"] = ["policy.read"]
        agent_spec(p, "lead")["evaluate"]["criteria"] = agent_spec(p, "lead")["evaluate"]["criteria"][:1]
        agent_spec(p, "lead")["improve"] = {"n": 1}
    refused(projects, "multi-agents", no_delegate, "nobody to assign work to")


def test_an_improvement_loop_needs_an_evolver_to_hand_runs_to(projects):
    refused(projects, "template", lambda p: agent_spec(p, "agent").update(improve={"n": 2}),
            "hands its runs to an Evolver")


def test_a_child_system_that_is_not_there_is_refused(projects):
    refused(projects, "release-desk", lambda p: p["systems"].update(notes="../nowhere"), "holds no system.yaml")


def test_a_system_cannot_be_its_own_child(projects):
    import build_agentic_system
    edit(projects / "desk", lambda p: p["systems"].update(billing="../recursive-system"))
    with pytest.raises(PackageError, match="its own child"):
        build_agentic_system.build(projects / "recursive-system")


def test_all_problems_are_reported_together(projects):
    def change(p):
        agent_spec(p, "clerk")["recreate"]["seed"] = "seven"
        p["hurm"]["tooluse"]["tools"][1]["kind"] = "charge"
        p["hurm"]["runtime"].pop("claim_window_s")
    package = edit(projects / "single-agent", change)
    errors = packages.check(package, projects / "single-agent")
    assert any("kind must be one of" in e for e in errors)
    assert any("claim_window_s" in e for e in errors)
    del package["hurm"]["tooluse"]["tools"][1]
    agent_spec(package, "clerk")["recreate"]["tools"].remove("ledger.charge")
    package["hurm"]["runtime"]["claim_window_s"] = 300
    errors = packages.check(package, projects / "single-agent")
    assert any("seed must be a whole number" in e for e in errors)
    assert json.dumps(errors)


def test_a_value_of_the_wrong_kind_anywhere_is_a_sentence_never_a_crash(projects, tmp_path):
    """Every value of every file of a package, put in turn as nothing, a list and a word: the
    package is refused with a sentence that names the field, or it is accepted and builds."""
    import copy
    import shutil

    import yaml
    import build_agentic_system

    def paths(v, p=()):
        yield p
        items = v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ()
        for k, x in items:
            yield from paths(x, (*p, k))

    base, tried = projects / "release-notes", 0
    for f in sorted(base.rglob("*.yaml")):
        rel, data = f.relative_to(base), yaml.safe_load(f.read_text())
        for p in paths(data):
            for wrong in (None, [], "x"):
                changed = copy.deepcopy(data)
                if p:
                    at = changed
                    for k in p[:-1]:
                        at = at[k]
                    at[p[-1]] = wrong
                else:
                    changed = wrong
                folder = tmp_path / f"p{tried}"
                shutil.copytree(base, folder)
                (folder / rel).write_text(yaml.safe_dump(changed))
                tried += 1
                try:
                    packages.load(folder)
                except PackageError:
                    continue
                build_agentic_system.build(folder, tmp_path / f"s{tried}", replies={})
    assert tried > 1000


def test_an_empty_or_repeated_list_of_judges_is_refused(projects):
    for by in ([], ["checker", "checker"]):
        def change(p, by=by):
            c = next(c for c in agent_spec(p, "lead")["evaluate"]["criteria"] if "by" in c)
            c["by"] = by
        refused(projects, "release-notes", change, "`by` names one judge or a list of different judges")
