"""The model assignment: one file per system, runtime/models.json, naming each agent's model and
effort; agents it does not name take its default. The architect and the Evolver have theirs in the
same form, and the owner sees each agent's model and effort, with the Budget lines, at the
criteria question."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from satec.build import build
from satec.package import check_models, read_package

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pkgtext import edit, put, text  # noqa: E402


def _clients(project):
    doc = json.loads(Path(project).read_text())
    return {c["id"]: (c["model"], c["effort"], c["model_env"]) for c in doc["hurm"]["runtime"]["clients"]}


def test_two_agents_on_two_models_build_to_two_clients_and_run(tmp_path):
    r = build(HERE / "examples" / "packages" / "refund-desk", tmp_path / "built")
    assert r["built"] and all(ok for _, ok, _ in r["regression"])
    got = _clients(tmp_path / "built" / "project.json")
    assert got["model-judge"][:2] == ("claude-sonnet-5-5", "medium")
    assert got["model-replier"][:2] == got["model-reviewer"][:2] == ("claude-haiku-5-5", "low")
    assert "`claude-sonnet-5-5` (medium effort) for judge" in (tmp_path / "built" / "BUILD.md").read_text()


def test_an_agent_the_file_leaves_out_takes_the_default_and_a_null_takes_the_default_s(tmp_path):
    def assign(root, index):
        (root / "runtime" / "models.json").write_text(json.dumps(
            {"default": {"model": "claude-sonnet-5-5", "effort": "high"},
             "agents": {"verifier": {"model": "claude-opus-5-5", "effort": None}}}))
    pkg = put(edit(text("dupcharge"), assign), tmp_path / "p")
    doc, problems = read_package(pkg)
    assert not problems and doc["models"] == {"verifier": {"model": "claude-opus-5-5", "effort": "high"}}
    assert build(pkg, tmp_path / "b")["built"]
    got = _clients(tmp_path / "b" / "project.json")
    assert got["model-fixer"][:2] == ("claude-sonnet-5-5", "high")
    assert got["model-verifier"][:2] == ("claude-opus-5-5", "high")


@pytest.mark.parametrize("models, says", [
    ({"default": {"model": "claude-haiku-5-5", "effort": "low"}, "agents": {"nobody": {"model": None, "effort": None}}},
     "agents.nobody is not an agent of the package"),
    ({"default": {"model": "gpt-9", "effort": "low"}, "agents": {}}, '"gpt-9" is not one of'),
    ({"default": {"model": "claude-haiku-5-5", "effort": "huge"}, "agents": {}}, '"huge" is not one of'),
    ({"default": {"model": "claude-haiku-5-5"}, "agents": {}}, "missing key effort"),
])
def test_a_wrong_assignment_is_refused_before_the_build(tmp_path, models, says):
    assert any(says in p for p in check_models(models, ["fixer", "verifier"]))
    pkg = put(edit(text("dupcharge"), lambda root, index: (root / "runtime" / "models.json").write_text(
        json.dumps(models))), tmp_path / "p")
    r = build(pkg, tmp_path / "b")
    assert not r["built"] and any(says in n["what"] and n["blocking"] for n in r["needs_human"])


def test_the_architect_and_the_evolver_are_set_by_their_own_file():
    arch, evo = _clients(HERE / "architect" / "project.json"), _clients(HERE / "evolver" / "project.json")
    assert arch == {"model-architect": ("claude-opus-5-5", "medium", None)}
    assert evo == {"model-evolver": ("claude-sonnet-5-5", "medium", None)}
    for who in ("architect", "evolver"):
        models = json.loads((HERE / who / "models.json").read_text())
        assert check_models(models, [who]) == []


def test_editing_the_architect_s_file_is_the_one_change_that_moves_its_model(tmp_path):
    """The project file is generated from models.json; make.py --check fails until it is run."""
    import shutil
    root = tmp_path / "repo"
    shutil.copytree(HERE.parent, root, ignore=shutil.ignore_patterns(".git", "built", "__pycache__", "evidence"))
    models = root / "prototype" / "architect" / "models.json"
    models.write_text(json.dumps({"default": {"model": "claude-sonnet-5-5", "effort": "high"}, "agents": {}}))
    make = [sys.executable, str(root / "prototype" / "architect" / "make.py")]
    assert subprocess.run(make + ["--check"], capture_output=True).returncode != 0
    assert subprocess.run(make, capture_output=True).returncode == 0
    assert _clients(root / "prototype" / "architect" / "project.json") == {
        "model-architect": ("claude-sonnet-5-5", "high", None)}


def test_the_owner_sees_each_agent_s_model_and_the_budget_at_the_criteria_question(tmp_path):
    from satec import execjson
    from satec.flow import run
    arch = HERE / "architect"
    c = json.loads((arch / "cases" / "accepted-first-round.json").read_text())
    run(execjson.load(arch / "project.json"), repo=arch, state_dir=tmp_path / "state",
        clients={n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()},
        variables={"idea": c["idea"], "workdir": str(tmp_path / "work")}, answers=c["answers"])
    q = next(json.loads(p.read_text()) for p in (tmp_path / "state" / "human").glob("*-criteria.question.json"))
    assert q["question"]["agents"] == ["fixer (worker): claude-haiku-5-5, low effort; tools: none",
                                       "verifier (evaluator): claude-haiku-5-5, low effort; tools: none"]
    assert "model calls in one run: at most 6 calls" in q["question"]["budget"]


def test_the_lists_follow_the_idea_s_language(tmp_path):
    from satec.package import agents_and_budget
    got = agents_and_budget(HERE / "examples" / "packages" / "refund-desk",
                            {"judge": ("claude-sonnet-5-5", "medium")}, "退款请求的回复")
    assert got["agents"][0] == "judge（执行者）：claude-sonnet-5-5，medium 强度；工具：无"
    assert all("最多" in line for line in got["budget"])


def test_a_package_in_the_earlier_form_builds_with_defaults_and_converts(tmp_path):
    from satec.convert import main as convert_main
    old = put(text("refund-desk"), tmp_path / "old")
    index = json.loads((old / "project.json").read_text())
    del index["memory"]["keep_delivered"]
    index["runtime"] = {"model": "claude-haiku-5-5", "effort": "low", "scheduler": []}
    (old / "project.json").write_text(json.dumps(index, indent=2))
    (old / "runtime" / "models.json").unlink()
    (old / "runtime").rmdir()
    doc, problems = read_package(old)                       # read with the defaults, each an assumption
    assert not problems and doc["model"] == {"model": "claude-haiku-5-5", "effort": "low"}
    r = build(old, tmp_path / "old-built")
    assert r["built"] and not any(n["blocking"] for n in r["needs_human"])
    fields = {a["field"]: a["why"] for a in r["assumptions"]}
    assert "earlier form" in fields["runtime.models"] and "added later" in fields["memory.keep_delivered"]
    assert _clients(tmp_path / "old-built" / "project.json")["model-judge"][:2] == ("claude-haiku-5-5", "low")
    from satec.build import main as build_main
    assert build_main([str(old), "--out", str(tmp_path / "strict"), "--strict"]) == 1   # --strict refuses them
    assert convert_main([str(old), "--out", str(tmp_path / "new")]) == 0
    doc, problems = read_package(tmp_path / "new")
    assert not problems and doc["model"] == {"model": "claude-haiku-5-5", "effort": "low"}
    assert doc["keep_delivered"] is None and build(tmp_path / "new", tmp_path / "b")["built"]
    assert json.loads((old / "project.json").read_text())["runtime"]["model"] == "claude-haiku-5-5"
    assert convert_main([str(old), "--out", str(tmp_path / "new")]) == 2      # an existing directory is refused
