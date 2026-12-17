"""Two kinds of step. What can be taken back is done without asking anyone: the proposal, its
trial in copies, the final check, and the promotion of a change that passed into a candidate
package. What cannot be taken back is a human's: the adoption, a change to the criteria or an
oracle, a budget past its hard cap. There the work stops and a human is asked."""
import json
from pathlib import Path

from conftest import build, case, edit, run_case

import package as packages
from records import Proposal
from sate import improve


def questions(system) -> list:
    """Every question put to a human, in order: point, and what it asked about."""
    path = system.hurm.human.dir / "unanswered.jsonl"
    held = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    put = [json.loads(p.read_text()) for p in sorted(system.hurm.human.dir.glob("*.question.json"))]
    return [q["point"] for q in put] + [h["point"] for h in held if h.get("how") == "held"]


def test_a_failure_is_fixed_in_a_candidate_with_nobody_asked(projects, tmp_path, monkeypatch):
    """The closed loop, on recorded replies, with nobody at the keyboard: the writer's reply
    fails a check; the tuner proposes a new prompt and a case; the change is tried in copies of
    the system and passes Runtime's final check; it is promoted to a candidate package. Until that
    moment no question has been put to anyone. Then one is, for the adoption, and the run does not
    wait for it: the package and the standing prompt are as they were."""
    seen = {}
    promote = improve.promote

    def watched(hurm, *args, **kwargs):
        seen["questions_before"] = len(list(hurm.human.dir.glob("*.question.json")))
        return promote(hurm, *args, **kwargs)
    monkeypatch.setattr(improve, "promote", watched)
    package = projects / "multi-agents"
    before = {p.name: p.read_text() for p in package.rglob("*.yaml")}
    system, out = run_case(package, tmp_path / "s", "improve-writer", human={})
    assert seen == {"questions_before": 0}
    assert out.status == "not_accepted" and "promote" in out.stages
    assert questions(system) == ["adopt_or_rollback"]                    # the one irreversible step, asked once
    asked = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    at = Path(asked["candidate"])
    assert at.parent == tmp_path / "s" / "promoted"
    diff = (at / "change.diff").read_text()
    assert diff.startswith("--- a/agents/writer.yaml") and "+    - End the reply with the id" in diff
    assert "+- id: shipping-time" in diff                              # the case it brings joins cases.yaml there
    assert {p.name: p.read_text() for p in package.rglob("*.yaml")} == before      # the package itself: untouched
    assert system.hurm.memory.versions("prompts")["writer"] == "v1"                # the standing prompt: untouched
    assert [e["files"] for e in system.hurm.runtime.logged("promoted")] == [["agents/writer.yaml", "cases.yaml"]]
    candidate = packages.load(at / "package")                           # a package, and it does what it is for
    assert "the id has to stand in the reply text itself" in next(
        a for a in candidate["agents"] if a["name"] == "writer")["sate"]["act"]["prompt"]
    error = system.hurm.runtime.open_errors()[0]                        # the error stays open, waiting for that answer
    stem = next(system.hurm.human.dir.glob("*.question.json")).name.removesuffix(".question.json")
    assert system.hurm.runtime.waiting(error["id"]) == stem


def test_the_candidate_passes_what_the_standing_package_fails(projects, tmp_path):
    """Built from the candidate package, the case the change brings passes; built from the package
    as it stands, it fails."""
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer", human={})
    at = Path(system.hurm.runtime.logged("promoted")[0]["at"])
    brought = case(projects / "multi-agents", "improve-writer")["replies"]["tuner"][-1]["artifact"]["case"]
    results = {}
    for name, folder in (("standing", projects / "multi-agents"), ("candidate", at / "package")):
        unit = build(folder, tmp_path / name, replies={})
        results[name] = unit.hurm.runtime.run_cases([brought])[0]["passed"]
    assert results == {"standing": False, "candidate": True}


def test_an_answer_that_comes_later_adopts_the_candidate(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer", human={})
    error = system.hurm.runtime.open_errors()[0]
    assert system.hurm.runtime.waiting(error["id"])
    system.hurm.human.answers["adopt_or_rollback"] = [{"choice": "approve"}]     # the owner, some time later
    tried = system.fix()
    assert [t["adopted"] for t in tried if t.get("settles")] == [True]
    assert system.hurm.memory.versions("prompts")["writer"] == "v2"
    assert "the id has to stand in the reply text itself" in system.hurm.memory.read("prompts", "writer")
    assert "shipping-time" in system.hurm.runtime.case_ids()
    assert error["id"] not in [e["id"] for e in system.hurm.runtime.open_errors()]
    assert system.hurm.runtime.logged("adoptions")[0]["authorized_by"] == "owner"


def test_a_rejected_candidate_is_not_adopted(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer", human={})
    system.hurm.human.answers["adopt_or_rollback"] = [{"choice": "reject"}]
    system.fix()
    assert system.hurm.memory.versions("prompts")["writer"] == "v1"
    assert system.hurm.runtime.logged("adoptions") == []


def test_an_answer_already_there_adopts_in_the_run(projects, tmp_path):
    """The owner answered before the run looked: the change is adopted and the task goes again,
    as before; the candidate it was adopted from is named."""
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    assert out.status == "accepted"
    assert any("adopt" in r["stages"] for r in system.hurm.runtime.fleet() if r["agent"] == "lead")
    assert system.hurm.memory.versions("prompts")["writer"] == "v2"
    assert system.hurm.runtime.logged("promoted")


def test_a_change_the_owner_rejects_in_the_run_is_not_adopted(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer",
                           human={"adopt_or_rollback": [{"choice": "reject"}]})
    assert out.status == "not_accepted" and system.hurm.memory.versions("prompts")["writer"] == "v1"
    assert system.hurm.runtime.logged("adoptions") == [] and system.hurm.runtime.logged("promoted")


def test_a_change_to_the_protected_criteria_freezes_and_asks(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={}, answers={})
    before = system.hurm.memory.versions("criteria")
    result = improve.adopt(system.hurm, Proposal("p1", "tuner", "criteria", "max_words", "999"),
                           writes=["criteria", "prompts"])
    assert (result["adopted"], result["outcome"]) == (False, "refused")
    assert system.hurm.memory.versions("criteria") == before
    assert questions(system) == ["adopt_or_rollback"]
    assert system.hurm.runtime.logged("promoted") == []                 # nothing of it is made, not even a candidate


def test_past_the_hard_cap_the_work_stops_and_a_human_is_asked_to_widen(projects, tmp_path):
    """The warning was answered "go on". At the hard cap the run stops, and a new question is
    put: only a human moves the cap."""
    edit(projects / "single-agent", lambda p: p["hurm"]["runtime"]["budget"][1].update(warning=1, hard_cap=2))
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once",
                           human={"budget_widen": [{"choice": "continue"}]})
    assert out.status == "stopped" and out.probe.error_class == "hard_cap"
    put = [json.loads(p.read_text()) for p in sorted(system.hurm.human.dir.glob("*.question.json"))]
    assert [(q["point"], q.get("stopped", False)) for q in put] == [("budget_widen", False), ("budget_widen", True)]


def test_past_the_hard_cap_an_open_question_is_not_put_twice(projects, tmp_path):
    edit(projects / "single-agent", lambda p: p["hurm"]["runtime"]["budget"][1].update(warning=1, hard_cap=2))
    system, out = run_case(projects / "single-agent", tmp_path / "s", "charge-once", human={})
    assert out.status == "stopped"
    assert questions(system) == ["budget_widen"]
