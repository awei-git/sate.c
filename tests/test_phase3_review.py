"""Six things found reviewing main at 7f1fc44, each as a test that fails there, and two controls
that pass. From the repo root: python -m pytest -q -s tests/test_phase3_review.py

    P1  test_deferred_fix_retries_the_failed_input
    P1  test_explicitly_protected_prompt_survives_tree_approval
    P1  test_owner_prompt_edit_on_other_agent_is_preserved
    P1  test_real_desk_external_conflict_is_checked_before_counting_a_fix
    P2  test_evolver_handoff_can_rebuild_what_was_promoted
    P2  test_case_selection_uses_one_authoritative_version

Every package edit happens under pytest's temporary directory.
"""
import json
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path.cwd() / "tests"))
from conftest import build, projects, recorded  # noqa: F401
from test_tree import (TASK, TELLER, NOTE, answer, change, case_world, handed_on,
                       prompt_alone, proposed, promoted, run)
from sate import tree


def test_evolver_handoff_can_rebuild_what_was_promoted(projects, tmp_path):
    system, result = handed_on(projects, tmp_path, [prompt_alone], [proposed])
    assert "promote" in result.stages
    assert system.hurm.runtime.logged("fixes")[0]["handed_on"] == "ask.tuner"
    fresh = build(promoted(system) / "package", tmp_path / "clean", replies={})
    assert "smith" in fresh.children


def test_non_prompt_definition_control(projects, tmp_path):
    target = projects / "tree-target"
    memory = target / "memory.yaml"
    memory.write_text(yaml.safe_dump(yaml.safe_load(memory.read_text()), sort_keys=False))
    world = case_world(tmp_path / "w", None, {"world": NOTE})
    system = build(target, tmp_path / "s", replies={
        "teller": TELLER.copy(), "smith": {"smith": [{"files": change(projects)}]}},
        answers={}, world=world)
    assert "criteria" in system.hurm.human.protected
    assert "The number given" in memory.read_text()
    memory.write_text(memory.read_text().replace("The number given", "The exact number given"))
    expected = memory.read_text()
    result = system.run(dict(TASK))
    if "promote" in result.stages:
        print("owner edit shown in diff", "exact number given" in (promoted(system) / "change.diff").read_text())
        answer(system)
        print("adoption", system.fix()[0].get("adopted"))
    else:
        print("refusal", result.detail)
    assert memory.read_text() == expected, "a protected definition was reverted"


def test_builder_replays_the_same_snapshot_control(projects, tmp_path):
    system, result = run(projects, tmp_path, [change(projects)])
    assert "promote" in result.stages
    answer(system)
    assert system.fix()[0]["adopted"]
    package = projects / "tree-target"
    saved = next(c for c in yaml.safe_load((package / "cases.yaml").read_text()) if c["id"] == "retry-e0001")
    print("saved", saved)
    world = case_world(tmp_path / "same", None, {"world": NOTE})
    fresh = build(package, tmp_path / "same-state", replies={}, world=world)
    replay = fresh.hurm.runtime.run_cases([saved])[0]
    assert replay["passed"], replay


def test_case_selection_uses_one_authoritative_version(projects, tmp_path):
    package = projects / "tree-target"
    state = tmp_path / "state"
    system = build(package, state, replies={})
    old = {"id": "once", "payload": {"note": "old.txt"}, "expect": {"status": "accepted"}}
    system.hurm.runtime.add_case(old)
    tree.materialize(system.hurm, tmp_path / "copy")
    tree.write_into(package, tmp_path / "copy")
    cases = package / "cases.yaml"
    cases.write_text(cases.read_text().replace("old.txt", "new.txt"))
    runtime = build(package, state, replies={}).hurm.runtime
    selected = next(c for c in runtime.cases() if c["id"] == "once")
    assert selected["payload"] == {"note": "new.txt"}
    print("selected", selected["payload"], "known", runtime.known_case("once")["payload"])
    from records import Proposal
    proposal = Proposal("check", "fixture", "prompts", "teller", "unchanged", "test", {})
    report = runtime.final_check(proposal, [selected], package_dir=package)
    assert not report["clashes"], report["clashes"]
    assert selected == runtime.known_case("once")


def test_explicitly_protected_prompt_survives_tree_approval(projects, tmp_path):
    target = projects / "tree-target"
    human = target / "human.yaml"
    human.write_text(human.read_text().replace("protected: [criteria]", "protected: [criteria, prompts]"))
    prompt = target / "agents/teller.yaml"
    before = yaml.safe_load(prompt.read_text())["act"]["prompt"]
    files = change(projects, {"tree/target/agents/teller.yaml":
                             lambda text: text.replace("do not guess", "use lines.count")})
    system, out = run(projects, tmp_path, [files])
    assert "prompts" in system.hurm.human.protected
    print("stages", out.stages, "blocked", system.hurm.runtime.logged("blocked"))
    if "promote" in out.stages:
        answer(system)
        print("decision", system.fix()[0].get("adopted"))
    assert yaml.safe_load(prompt.read_text())["act"]["prompt"] == before
    assert system.hurm.runtime.logged("blocked")


def test_owner_prompt_edit_on_other_agent_is_preserved(projects, tmp_path):
    from test_tree import with_tuner, change_with_tuner
    target = with_tuner(projects)
    world = case_world(tmp_path / "w", None, {"world": NOTE})
    system = build(target, tmp_path / "s", replies={
        "teller": TELLER.copy(), "smith": {"smith": [{"files": change_with_tuner(projects)}]}},
        answers={}, world=world)
    tuner = target / "agents/tuner.yaml"
    tuner.write_text(tuner.read_text().replace("Propose the teller", "Carefully propose the teller"))
    assert "Carefully" in tuner.read_text()
    result = system.run(dict(TASK))
    if "promote" in result.stages:
        answer(system)
        decision = system.fix()[0]
        print("adopted", decision.get("adopted"), "files", decision.get("files"))
    else:
        print("refusal", result.detail)
    assert "Carefully" in tuner.read_text()


def test_real_desk_external_conflict_is_checked_before_counting_a_fix(projects, tmp_path):
    """Keep the shipped tool and state. Change only the recorded answer after the tool ran."""
    from conftest import case, world_for
    from test_tool_builder import DESK_CASE, ASK, READ, TOLD, wired, built
    sys.path.insert(0, str(Path.cwd()))
    from bench.case1 import baseline, judge
    desk = wired(projects)
    original = case(desk, DESK_CASE)
    wrong = json.loads(json.dumps(original["replies"]["desk"][-1]))
    assert wrong["artifact"]["conflicts"]
    wrong["artifact"]["conflicts"] = []
    replay = {**recorded(desk), "retry-e0001": {"desk": [READ, ASK, {"when": TOLD, "reply": wrong}]}}
    world = world_for(desk, original, tmp_path / "w")
    system = build(desk, tmp_path / "s", world=world, answers={},
                   replies={"desk": [READ, ASK], "toolsmith": {"builder": [{"files": built(desk)}]}},
                   recorded_replies=replay)
    result = system.run(original["payload"])
    assert result.status == "blocked"
    if "promote" not in result.stages:
        print("refusal", result.detail)
        return
    question = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    one = next(c for c in question["report"]["regression"] if c["id"] == "retry-e0001")
    assert "merge.conflicts" in one["called"]
    snapshot = tmp_path / original["payload"]["state"]
    shutil.copytree(world, snapshot)
    state = baseline.State(snapshot)
    expected = original["replies"]["desk"][-1]["artifact"]
    report = judge.score(state, expected, one["artifact"])
    print("internal", question["report"]["must_fix"], "external", report)
    assert not (question["report"]["must_fix"]["retry-e0001"] and report["conflicts_missed"])


def test_deferred_fix_retries_the_failed_input(projects, tmp_path):
    """A tool that works only on the second version must not close the first error."""
    from test_tree import OTHER_NAME
    package = projects / "tree-target"
    original = {"long.txt": "one\ntwo\n"}
    world = case_world(tmp_path / "original", None, {"world": original})
    constant = change(projects, {"tree/target/tools/count.py": "print('counted 5')\n"})
    replies = {"teller": json.loads(json.dumps(TELLER)),
               "smith": {"smith": [{"files": change(projects, OTHER_NAME)}, {"files": constant}]}}
    system = build(package, tmp_path / "s", replies=replies, answers={}, world=world)
    out = system.run(dict(TASK))
    assert out.status == "blocked" and not system.hurm.runtime.logged("promoted")
    original_id = system.hurm.runtime.open_errors()[0]["id"]
    (world / "long.txt").write_text(NOTE["long.txt"])
    system.fix()
    if not system.hurm.runtime.logged("promoted"):
        return
    answer(system)
    decision = system.fix()[0]
    if not decision.get("adopted"):
        return
    assert original_id not in [e["id"] for e in system.hurm.runtime.open_errors()]
    retry_world = case_world(tmp_path / "replay", None, {"world": original})
    fresh = build(package, tmp_path / "replay-state", replies={}, world=retry_world)
    case = fresh.hurm.runtime.known_case("retry-" + original_id)
    assert case
    replay = fresh.hurm.runtime.run_cases([case])[0]
    print("closed", original_id, "original replay", replay["status"], replay["detail"])
    assert replay["passed"], replay
