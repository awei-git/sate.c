"""Package write protection, using recorded replies and a substitute oracle."""
import json
import shutil
import unicodedata

import pytest

import interface
from conftest import build, case, edit, world_for
from hurm.candidate import CANDIDATE
from hurm.human import Human
from interface import protected
from test_oracles import FIXED, ORACLE


def package_system(projects, tmp_path, replies, *, folder="pkg", model=False):
    source = projects / "bug-fix"
    spec = case(source, "median-of-an-even-list")
    world = world_for(source, spec, tmp_path / "world")
    package = world / folder
    shutil.copytree(source, package)

    def configure(spec):
        spec["hurm"]["tooluse"]["tools"][0]["paths"] = ["**/*.py"]
        agent = spec["agents"][0]
        if model:
            agent["act"] = {"kind": "model", "max_steps": 4, "prompt": "{tools}\n{observations}"}
        else:
            agent["act"]["files"] = ["**/*.py"]

    edit(package, configure)
    return build(package, tmp_path / "state", replies={"fixer": replies}, world=world), spec["payload"], world


def test_package_aliases_and_unicode_are_protected(projects, tmp_path):
    nfc = "café"
    nfd = unicodedata.normalize("NFD", nfc)
    system, _, world = package_system(projects, tmp_path, [], folder=nfc)
    (world / "alias").symlink_to(nfc, target_is_directory=True)
    runtime = system.hurm.runtime
    assert protected(runtime, f"{nfd}/{ORACLE}")
    assert protected(runtime, f"alias/{ORACLE}")
    assert not protected(runtime, f"{nfc}-other/{ORACLE}")


@pytest.mark.parametrize("folder, alternate", [("pkg", "alias"), ("café", "cafe\u0301")])
def test_agent_run_refuses_a_package_alias(projects, tmp_path, folder, alternate):
    name = f"{alternate}/{ORACLE}"
    system, payload, world = package_system(projects, tmp_path, [{"files": {name: "changed"}}], folder=folder)
    if alternate == "alias":
        (world / alternate).symlink_to(folder, target_is_directory=True)
    before = (world / folder / ORACLE).read_bytes()
    out = system.run(payload)
    assert system.hurm.runtime.logged("blocked")[0]["protected"] == [name]
    assert out.status != "accepted"
    assert (world / folder / ORACLE).read_bytes() == before


@pytest.mark.parametrize("folder", ["pkg", "alias"])
def test_a_protected_write_stops_act_before_the_next_reply(projects, tmp_path, folder):
    untouched = {"artifact": {"written": ["src/stats.py"]}}
    path = f"{folder}/{ORACLE}"
    system, payload, world = package_system(projects, tmp_path, [
        {"call": {"tool": "code.write", "args": {"path": path, "text": "changed"}}},
        untouched,
    ], model=True)
    if folder == "alias":
        (world / folder).symlink_to("pkg", target_is_directory=True)
    before = (world / "pkg" / ORACLE).read_bytes()
    out = system.run(payload)
    assert out.status == "stopped" and out.probe.error_class == "human_stop"
    assert system.hurm.runtime.replies["fixer"] == [untouched]
    assert (world / "pkg" / ORACLE).read_bytes() == before
    question = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert question["protected"]["path"] == path


@pytest.mark.parametrize("delete", [False, True])
def test_delivery_refuses_package_changes(projects, tmp_path, monkeypatch, delete):
    system, payload, world = package_system(projects, tmp_path, [FIXED])
    before = (world / "pkg" / ORACLE).read_bytes()
    code = (world / "src/stats.py").read_bytes()
    agent = system.agents["fixer"]
    run = agent.run

    def change_after_evaluate(assignment):
        out = run(assignment)
        assert out.status == "accepted"
        target = CANDIDATE.get().dir / "pkg" / ORACLE
        if delete:
            target.unlink()
        else:
            target.write_text("changed")
        return out

    monkeypatch.setattr(agent, "run", change_after_evaluate)
    out = system.run(payload)
    assert out.status == "blocked" and f"pkg/{ORACLE}" in out.detail
    assert (world / "pkg" / ORACLE).read_bytes() == before
    assert (world / "src/stats.py").read_bytes() == code
    question = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert question["protected"]["files"] == [f"pkg/{ORACLE}"]


def test_freeze_puts_an_answerable_question_until_the_daily_cap(tmp_path):
    point = "adopt_or_rollback"
    human = Human({"authorities": [{"id": "owner", "holds": [point]}],
                   "judgment_points": [{"point": point, "daily_cap": 1, "timeout_s": 60,
                                        "on_timeout": "escalate", "escalate_to": ["deputy"]}]},
                  tmp_path, clock=lambda: 0)
    first, second = {"path": "pkg/first.py"}, {"path": "pkg/second.py"}
    human.freeze(first)
    question, = human.dir.glob("*.question.json")
    record = json.loads(question.read_text())
    assert (record["point"], record["to"], record["protected"]) == (point, "owner", first)
    stem = question.name.removesuffix(".question.json")
    (human.dir / f"{stem}.answer.json").write_text(json.dumps({"choice": "reject"}))
    assert human.answered(stem).choice == "reject"

    human.freeze(second)
    assert list(human.dir.glob("*.question.json")) == [question]
    fallback = json.loads((human.dir / "unanswered.jsonl").read_text().splitlines()[-1])
    assert fallback["how"] == "held" and fallback["question"]["protected"] == second


def test_oracle_is_hidden_and_refused_in_act_but_runs_in_evaluate(projects, tmp_path, monkeypatch):
    system, payload, _ = package_system(projects, tmp_path, [
        {"call": {"tool": "check.run", "args": {"file": "checks/check_stats.py"}}},
        {"artifact": {"written": ["src/stats.py"]}},
    ], model=True)
    agent = system.agents["fixer"]
    criterion = agent.evaluate.spec["criteria"][1]
    criterion["check"] = "oracle"
    prompts, calls = [], []
    runtime = system.hurm.runtime
    infer = runtime.infer

    def record_prompt(binding, prompt):
        prompts.append(prompt)
        return infer(binding, prompt)

    def oracle(ctx, **args):
        calls.append(args)
        return {"exit": 0, "stdout": ""}

    monkeypatch.setattr(runtime, "infer", record_prompt)
    monkeypatch.setattr(system.hurm.tooluse.get("check.run"), "function", oracle)
    out = system.run(payload)
    assert "check.run" not in prompts[0] and "code.write" in prompts[0]
    assert "refused" in prompts[1]
    assert out.status == "accepted"
    assert [c["name"] for c in out.probe.tool_calls] == ["check.run"] and len(calls) == 1


def test_a_tampered_script_is_checked_once(projects, tmp_path, monkeypatch):
    system, payload, _ = package_system(projects, tmp_path, [FIXED])
    checked = []

    def tampered(tool, home):
        checked.append(tool.name)
        return "script changed"

    monkeypatch.setattr(interface, "tampered", tampered)
    out = system.run(payload)
    assert out.status == "stopped" and "script changed" in out.detail
    assert checked == ["check.run"]
