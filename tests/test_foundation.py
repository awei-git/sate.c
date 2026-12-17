"""What the rest stands on: a run that leaves its scope ends there, a case id is one plain word and
is never taken twice, and the cases a change is for are run again before a human is asked."""
import sys

import pytest
from conftest import FIXTURES, build, case, edit
from test_package import refused
from test_run import editor, live, with_writer  # noqa: F401  (editor is a fixture)

from records import Assignment, Candidate, PackageError, Proposal
from sate import improve
from satec import evolver


# -- a change no write tool takes

def test_a_change_no_write_tool_takes_is_a_try_outside_the_scope(editor, tmp_path, monkeypatch):  # noqa: F811
    with_writer(editor, ["notes.md"], files=["n*.md"])       # the agent's files take new.md; its write tool does not
    system = live(editor, tmp_path / "s", monkeypatch, "new")
    out = system.run({"sign": "-- ed"})
    assert system.hurm.runtime.logged("blocked")[0]["outside_write_scope"] == ["new.md"]
    assert out.status == "not_accepted" and out.failed[0]["criterion"] == "within-scope"
    assert out.failed[0]["observation"]["outside_write_scope"] == ["new.md"]
    assert not (system.hurm.world / "new.md").exists()


def test_the_files_an_agent_run_hands_in_are_the_ones_written(editor, tmp_path, monkeypatch):  # noqa: F811
    with_writer(editor, ["notes.md"], files=["n*.md"])
    out = live(editor, tmp_path / "s", monkeypatch, "new").run({"sign": "-- ed"})
    assert out.artifact == {"files": {"notes.md": "first line\n-- ed\n"}, "not_taken": ["new.md"], "written": ["notes.md"]}


# -- the id of a case

@pytest.mark.parametrize("bad", ["../escape", "a b", "", ".hidden", "x/y"])
def test_a_case_id_is_one_plain_word_in_the_package(projects, bad):
    refused(projects, "multi-agents", lambda p: p["cases"][0].update(id=bad))


def test_a_case_id_that_is_not_a_plain_word_is_refused_by_the_set(projects, tmp_path):
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    with pytest.raises(PackageError, match="not a plain word"):
        runtime.add_case({"id": "../../escape", "payload": {}, "expect": {"status": "accepted"}})
    assert not list(runtime.dir.parent.rglob("escape*"))


def test_a_case_id_is_never_taken_twice_selected_for_a_run_or_not(projects, tmp_path):
    """With `select: 1` only one of the package's cases runs. The other is still a case of the
    set: a new case cannot take its id."""
    edit(projects / "multi-agents", lambda p: p["hurm"]["runtime"]["regression"].update(select=1))
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    left_out = next(c for c in runtime.package_cases if c["id"] not in {s["id"] for s in runtime.cases()})
    with pytest.raises(PackageError, match="already in the regression set"):
        runtime.add_case({**left_out, "expect": {"status": "error"}})
    runtime.add_case({"id": "one-more", "payload": {}, "expect": {"status": "accepted"}})
    with pytest.raises(PackageError, match="already in the regression set"):
        runtime.add_case({"id": "one-more", "payload": {}, "expect": {"status": "error"}})


def test_a_proposal_with_a_bad_case_id_is_refused_before_anything_runs(projects, tmp_path, monkeypatch):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    tuner = system.agents["tuner"]
    run = tuner.interface.open(Assignment("t1", "tuner", "lead", {"target": "writer"}))
    monkeypatch.setattr(system.hurm.runtime, "run_cases", lambda *a, **k: pytest.fail("the comparison ran"))
    proposal = {"source": "prompts", "name": "writer", "text": "new", "reason": "why",
                "case": {"id": "../escape", "payload": {"question": "q"}, "expect": {"status": "accepted"}}}
    check = evolver.gain(tuner, run, Candidate(artifact=proposal))
    assert check.passed is False and "not a plain word" in check.observation["problem"]


# -- the cases a change is for, in the final check

def final_check(runtime, monkeypatch, failing, passed_with, must_fix):
    ran = []

    def run_cases(cases, overrides=None, live=False):
        ran.extend(c["id"] for c in cases)
        return [{"id": c["id"], "passed": c["id"] not in failing, "status": "not_accepted" if c["id"] in failing else "accepted",
                 "detail": "", "failed": [], "problems": ["status"] if c["id"] in failing else [], "artifact": None}
                for c in cases]
    monkeypatch.setattr(runtime, "run_cases", run_cases)
    proposal = Proposal("tuner-0001", "tuner", "prompts", "writer", "new", "why", {"passed_with": passed_with})
    return runtime.final_check(proposal, must_fix), ran


MINE = {"id": "mine", "payload": {"question": "q"}, "expect": {"status": "accepted"}}


def test_the_final_check_runs_the_cases_the_change_is_for(projects, tmp_path, monkeypatch):
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    report, ran = final_check(runtime, monkeypatch, set(), ["mine"], [MINE])
    assert "mine" in ran and report["must_fix"] == {"mine": True} and report["passed"] is True
    assert "mine" not in runtime.case_ids()                  # it joins the set only once the change is adopted


def test_a_case_the_change_must_fix_is_never_let_through_as_unstable(projects, tmp_path, monkeypatch):
    """It passed with the change in the comparison and fails with it now. For any other case that
    is an unstable case, written down and let through. For the case the change is for, it is a
    change that does not do what it is for."""
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    report, _ = final_check(runtime, monkeypatch, {"mine"}, ["mine"], [MINE])
    assert report["passed"] is False and report["unstable"] == [] and report["must_fix"] == {"mine": False}


def test_adopt_hands_the_final_check_the_proposals_case_and_the_errors_case(projects, tmp_path, monkeypatch):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    hurm, seen = system.hurm, {}

    def final_check(proposal, must_fix=None):
        seen["must_fix"] = [c["id"] for c in must_fix or []]
        return {"passed": False}
    monkeypatch.setattr(hurm.runtime, "final_check", final_check)
    theirs = {"id": "theirs", "payload": {}, "expect": {"status": "accepted"}}
    proposal = Proposal("tuner-0001", "tuner", "prompts", "writer", "new", "why", {})
    said = improve.adopt(hurm, proposal, ["prompts"], case=MINE, error={"id": "e0001", "case": theirs})
    assert seen["must_fix"] == ["mine", "theirs"] and said["outcome"] == "refused"
