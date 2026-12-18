import yaml

from conftest import build, case
from hurm.runtime import case_world
from sate.improve import input_evidence


def test_old_wrong_case_uses_system_world(projects, tmp_path):
    package = projects / "repo-qa"
    setting = case(package, "finds-a-setting")
    world = case_world(tmp_path, None, setting)
    old_wrong = {"id": "wrong-answerer-0001", "payload": setting["payload"],
                 "to": "answerer", "expect": setting["expect"]}
    runtime = build(package, tmp_path / "state", world=world,
                    recorded_replies={old_wrong["id"]: setting["replies"]}).hurm.runtime
    runtime.add_case(old_wrong)
    stored = next(c for c in runtime.cases() if c["id"] == old_wrong["id"])

    result, = runtime.run_cases([stored])
    assert result["passed"], result
    assert input_evidence(None, stored) == {}                       # a case of the set: nothing is said of a run's input
    assert input_evidence({"run": "answerer-0001"}, stored) == {"original_input": False}


def test_handwritten_retry_case_overlays_system_world(projects, tmp_path):
    package = projects / "repo-qa"
    setting = case(package, "finds-a-setting")
    world = case_world(tmp_path, None, setting)
    hand_retry = {"id": "retry-e0001", "payload": setting["payload"], "world": {"extra.txt": "1"},
                  "expect": setting["expect"]}
    (package / "cases.yaml").write_text(yaml.safe_dump([hand_retry]))
    replies = setting["replies"]
    replies["answerer"][-1]["artifact"]["sources"].append({"path": "extra.txt", "line": 1, "quote": "1"})
    runtime = build(package, tmp_path / "state", world=world,
                    recorded_replies={hand_retry["id"]: replies}).hurm.runtime
    stored, = runtime.cases()

    result, = runtime.run_cases([stored])
    assert result["passed"], result
    assert input_evidence(None, stored) == {}                       # a case of the set: nothing is said of a run's input
    assert input_evidence({"run": "answerer-0001"}, stored) == {"original_input": False}
