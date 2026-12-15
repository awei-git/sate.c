"""Contract check: registry, harness directories, sample verdicts and coverage agree."""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]  # evals/
sys.path.insert(0, str(ROOT / "contract"))

import check_contract  # noqa: E402

DRAFT = ROOT / "harnesses" / "draft-eval" / "samples"
REVIEW = ROOT / "harnesses" / "review-eval" / "samples"


def copy_repo(tmp_path):
    dst = tmp_path / "evals"
    shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return dst


def edit_registry(repo, fn):
    path = repo / check_contract.REGISTRY
    registry = yaml.safe_load(path.read_text(encoding="utf-8"))
    fn(registry["harnesses"])
    path.write_text(yaml.safe_dump(registry), encoding="utf-8")


def test_repo_passes_contract():
    assert check_contract.problems(ROOT) == []


def test_cli_reports_ok(capsys):
    assert check_contract.main(["check_contract.py", str(ROOT)]) == 0
    assert capsys.readouterr().out.strip() == "contract: ok"


def test_sample_hash_binds_the_artifact():
    verdict = json.loads((DRAFT / "queue-migration.verdict.json").read_text(encoding="utf-8"))
    draft = (DRAFT.parent / verdict["artifact_ref"]).read_bytes()
    assert verdict["artifact_hash"] == "sha256:" + hashlib.sha256(draft).hexdigest()
    fails = [(c["criterion"], c["set"]) for c in verdict["criteria"] if c["verdict"] == "fail"]
    assert fails == [("title_repeated_in_body", "must_fix"), ("placeholder_line", "new")]
    assert verdict["overall"] == "revise"


def test_bad_verdict_is_rejected(tmp_path):
    repo = copy_repo(tmp_path)
    path = repo / "harnesses" / "draft-eval" / "samples" / "queue-migration.verdict.json"
    verdict = json.loads(path.read_text(encoding="utf-8"))
    verdict["overall"] = "great"
    del verdict["artifact_hash"]
    verdict["criteria"][0]["verdict"] = "ok"
    path.write_text(json.dumps(verdict), encoding="utf-8")
    found = check_contract.problems(repo)
    assert any("'artifact_hash' is a required property" in p for p in found)
    assert any("'great' is not one of" in p and p.endswith("/overall") for p in found)
    assert any("'ok' is not one of" in p and p.endswith("/criteria/0/verdict") for p in found)


def test_not_evaluated_criterion_can_never_pass(tmp_path):
    repo = copy_repo(tmp_path)
    path = repo / "harnesses" / "review-eval" / "samples" / "retry-budget-patch.verdict.json"
    verdict = json.loads(path.read_text(encoding="utf-8"))
    verdict["overall"] = "pass"
    path.write_text(json.dumps(verdict), encoding="utf-8")
    assert any(p.endswith("/overall") for p in check_contract.problems(repo))
    verdict["overall"] = "incomplete"
    del verdict["coverage"]
    path.write_text(json.dumps(verdict), encoding="utf-8")
    assert any("'coverage' is a required property" in p for p in check_contract.problems(repo))


def test_incomplete_with_a_failed_criterion_is_rejected(tmp_path):
    repo = copy_repo(tmp_path)
    path = repo / "harnesses" / "review-eval" / "samples" / "retry-budget-patch.verdict.json"
    verdict = json.loads(path.read_text(encoding="utf-8"))
    verdict["criteria"][1]["verdict"] = "fail"
    path.write_text(json.dumps(verdict), encoding="utf-8")
    assert check_contract.problems(repo)


def test_coverage_must_match_criteria(tmp_path):
    repo = copy_repo(tmp_path)
    path = repo / "harnesses" / "review-eval" / "samples" / "retry-budget-patch.verdict.json"
    verdict = json.loads(path.read_text(encoding="utf-8"))
    verdict["coverage"]["evaluated"] = ["tests_cover_change"]
    path.write_text(json.dumps(verdict), encoding="utf-8")
    rel = "harnesses/review-eval/samples/retry-budget-patch.verdict.json"
    assert check_contract.problems(repo) == [
        f"{rel}: coverage.evaluated ['tests_cover_change'] != evaluated criteria "
        "['no_secrets_committed', 'tests_cover_change']"]


def test_registry_and_directories_must_agree(tmp_path):
    repo = copy_repo(tmp_path)
    shutil.rmtree(repo / "harnesses" / "review-eval")
    (repo / "harnesses" / "stray-eval").mkdir()
    found = check_contract.problems(repo)
    assert "registry: review-eval has no harnesses/review-eval/README.md" in found
    assert "harnesses/stray-eval: not in registry.yaml" in found


@pytest.mark.parametrize("change,expected", [
    (lambda hs: hs.append(dict(hs[0])), "registry: duplicate slug draft-eval"),
    (lambda hs: hs[0].update(status="shipping"), "registry: draft-eval unknown status 'shipping'"),
    (lambda hs: hs[0].update(data_class="secret"), "registry: draft-eval unknown data_class 'secret'"),
    (lambda hs: hs[0].update(entrypoint="evals/draft-eval"),
     "registry: draft-eval entrypoint 'evals/draft-eval' is not harnesses/draft-eval"),
    (lambda hs: hs[0].pop("artifact"), "registry: draft-eval missing artifact"),
])
def test_registry_rules(tmp_path, change, expected):
    repo = copy_repo(tmp_path)
    edit_registry(repo, change)
    assert expected in check_contract.problems(repo)


def test_harness_needs_sample_or_pending_slot(tmp_path):
    repo = copy_repo(tmp_path)
    (repo / "harnesses" / "dispatch-eval" / "samples" / "PENDING.md").unlink()
    assert check_contract.problems(repo) == [
        "harnesses/dispatch-eval: no samples/*.verdict.json and no samples/PENDING.md"]


def test_sample_must_name_its_harness(tmp_path):
    repo = copy_repo(tmp_path)
    src = repo / "harnesses" / "draft-eval" / "samples" / "queue-migration.verdict.json"
    shutil.copy(src, repo / "harnesses" / "dispatch-eval" / "samples" / "x.verdict.json")
    assert check_contract.problems(repo) == [
        "harnesses/dispatch-eval/samples/x.verdict.json: harness is 'draft-eval', expected 'dispatch-eval'"]


def test_registry_can_be_passed_explicitly(tmp_path):
    other = tmp_path / "registry.yaml"
    other.write_text((ROOT / check_contract.REGISTRY).read_text(encoding="utf-8"), encoding="utf-8")
    assert check_contract.problems(ROOT, other) == []
