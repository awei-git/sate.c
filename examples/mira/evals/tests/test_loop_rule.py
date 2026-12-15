"""The loop rule: a round is complete iff the must-fix set and the no-regression set all pass."""
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]  # evals/
sys.path.insert(0, str(ROOT / "contract"))

import check_contract  # noqa: E402
import loop_rule  # noqa: E402

SAMPLES = ROOT / "harnesses"


def verdict(*rows, overall="revise"):
    """rows: (criterion, verdict) or (criterion, verdict, set)."""
    criteria = [dict(zip(("criterion", "verdict", "set"), row)) for row in rows]
    return {"harness": "draft-eval", "harness_version": "1", "artifact_hash": "sha256:0",
            "criteria": criteria, "overall": overall}


def blocking(state, name):
    return [(entry["criterion"], entry["verdict"]) for entry in state[name]["blocking"]]


def test_all_pass_is_complete():
    state = loop_rule.round_state(verdict(("a", "pass", "must_fix"), ("b", "pass", "must_fix"),
                                          ("c", "pass", "no_regression"), overall="pass"))
    assert state["state"] == "complete" and state["complete"] is True and state["vacuous"] is False
    assert state["must_fix"] == {"total": 2, "blocking": []}
    assert state["no_regression"] == {"total": 1, "blocking": []}
    assert state["new_open"] == [] and state["unassigned"] == []


def test_one_must_fix_failure_blocks_whatever_else_passed():
    state = loop_rule.round_state(verdict(("a", "fail", "must_fix"), ("b", "pass", "must_fix"),
                                          ("c", "pass", "no_regression"), ("d", "pass", "no_regression")))
    assert state["state"] == "incomplete" and state["complete"] is False
    assert blocking(state, "must_fix") == [("a", "fail")] and blocking(state, "no_regression") == []


def test_a_regression_blocks_even_when_every_must_fix_passes():
    state = loop_rule.round_state(verdict(("a", "pass", "must_fix"), ("c", "fail", "no_regression")))
    assert state["state"] == "incomplete"
    assert blocking(state, "must_fix") == [] and blocking(state, "no_regression") == [("c", "fail")]


@pytest.mark.parametrize("value", ["partial", "not_evaluated"])
@pytest.mark.parametrize("name", ["must_fix", "no_regression"])
def test_only_pass_counts(value, name):
    state = loop_rule.round_state(verdict(("a", value, name), ("b", "pass", "must_fix"),
                                          ("c", "pass", "no_regression")))
    assert state["state"] == "incomplete" and blocking(state, name) == [("a", value)]


def test_new_criteria_are_reported_and_do_not_block():
    state = loop_rule.round_state(verdict(("a", "pass", "must_fix"), ("n", "fail", "new"),
                                          ("m", "partial", "new"), ("k", "pass", "new")))
    assert state["state"] == "complete" and state["vacuous"] is False
    assert state["new_open"] == [{"criterion": "n", "verdict": "fail"}, {"criterion": "m", "verdict": "partial"}]


def test_criterion_without_a_set_is_never_guessed_into_one():
    passing = loop_rule.round_state(verdict(("a", "pass", "must_fix"), ("u", "pass")))
    assert passing["state"] == "complete"  # a pass satisfies the rule whichever set it belongs to
    assert passing["unassigned"] == [{"criterion": "u", "verdict": "pass"}]

    for value in ("fail", "partial", "not_evaluated"):
        open_ = loop_rule.round_state(verdict(("a", "pass", "must_fix"), ("u", value)))
        assert open_["state"] == "undetermined" and open_["complete"] is False
        assert open_["unassigned"] == [{"criterion": "u", "verdict": value}]
        assert open_["must_fix"]["blocking"] == [] and open_["no_regression"]["blocking"] == []

    blocked = loop_rule.round_state(verdict(("a", "fail", "must_fix"), ("u", "fail")))
    assert blocked["state"] == "incomplete"  # already blocked, whatever set u belongs to
    assert blocked["unassigned"] == [{"criterion": "u", "verdict": "fail"}]


def test_empty_sets_are_complete_and_flagged_vacuous():
    for document in (verdict(), verdict(("n", "fail", "new")), verdict(("u", "pass"))):
        state = loop_rule.round_state(document)
        assert state["state"] == "complete" and state["vacuous"] is True
        assert state["must_fix"] == {"total": 0, "blocking": []}
        assert state["no_regression"] == {"total": 0, "blocking": []}
    one_empty = loop_rule.round_state(verdict(("c", "pass", "no_regression")))
    assert one_empty["state"] == "complete" and one_empty["vacuous"] is False


@pytest.mark.parametrize("document", [
    None, [], {}, {"criteria": "a"}, {"criteria": ["a"]}, {"criteria": [{"verdict": "pass"}]},
    {"criteria": [{"criterion": "a"}]}, {"criteria": [{"criterion": "a", "verdict": "ok"}]},
    {"criteria": [{"criterion": "a", "verdict": "pass", "set": "later"}]},
    {"criteria": [{"criterion": "a", "verdict": "pass", "set": None}]},
])
def test_malformed_documents_raise(document):
    with pytest.raises(ValueError):
        loop_rule.round_state(document)


def test_sample_verdicts():
    draft = json.loads((SAMPLES / "draft-eval/samples/queue-migration.verdict.json").read_text(encoding="utf-8"))
    state = loop_rule.round_state(draft)
    assert state["state"] == "incomplete"
    assert blocking(state, "must_fix") == [("title_repeated_in_body", "fail")]
    assert state["new_open"] == [{"criterion": "placeholder_line", "verdict": "fail"}]

    review = json.loads((SAMPLES / "review-eval/samples/retry-budget-patch.verdict.json").read_text(encoding="utf-8"))
    state = loop_rule.round_state(review)
    # The round is complete (both sets pass) while the verdict's overall stays incomplete:
    # the criterion that was not evaluated is new, and the rule is not acceptance.
    assert state["state"] == "complete" and review["overall"] == "incomplete"
    assert state["new_open"] == [{"criterion": "latency_regression", "verdict": "not_evaluated"}]


def test_cli_exit_codes(tmp_path, capsys):
    paths = {}
    for name, document in (("complete", verdict(("a", "pass", "must_fix"))),
                           ("incomplete", verdict(("a", "fail", "must_fix"))),
                           ("undetermined", verdict(("u", "fail")))):
        paths[name] = tmp_path / (name + ".verdict.json")
        paths[name].write_text(json.dumps(document), encoding="utf-8")
    broken = tmp_path / "broken.verdict.json"
    broken.write_text("{", encoding="utf-8")

    assert loop_rule.main(["loop_rule.py", str(paths["complete"])]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == str(paths["complete"]) and out["state"] == "complete" and out["complete"] is True
    assert loop_rule.main(["loop_rule.py", str(paths["complete"]), str(paths["incomplete"])]) == 1
    assert loop_rule.main(["loop_rule.py", str(paths["incomplete"]), str(paths["undetermined"])]) == 2
    capsys.readouterr()
    assert loop_rule.main(["loop_rule.py", str(broken)]) == 2
    assert json.loads(capsys.readouterr().out)["state"] == "error"
    assert loop_rule.main(["loop_rule.py", str(tmp_path / "missing.json")]) == 2
    assert loop_rule.main(["loop_rule.py"]) == 2


def test_contract_rejects_overall_pass_that_breaks_the_rule(tmp_path):
    repo = tmp_path / "evals"
    shutil.copytree(ROOT, repo, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    path = repo / "harnesses" / "draft-eval" / "samples" / "queue-migration.verdict.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["overall"] = "pass"  # the must-fix criterion still fails
    path.write_text(json.dumps(document), encoding="utf-8")
    rel = "harnesses/draft-eval/samples/queue-migration.verdict.json"
    assert check_contract.problems(repo) == [
        f"{rel}: overall is pass but must_fix criterion title_repeated_in_body is fail"]
    document["criteria"][0]["verdict"] = "pass"  # a failing new criterion does not contradict the rule
    document["criteria"][2]["verdict"] = "partial"  # a no-regression criterion that slipped does
    path.write_text(json.dumps(document), encoding="utf-8")
    assert check_contract.problems(repo) == [
        f"{rel}: overall is pass but no_regression criterion empty_section is partial"]
