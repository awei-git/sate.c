"""tools/fleet.py: the fleet view of a system's state, read and never written."""
import json
import subprocess
import sys

import pytest
from conftest import ROOT, agent_spec, build, case, edit, run_case

sys.path.insert(0, str(ROOT / "tools"))

import fleet  # noqa: E402


def files(folder):
    """Every file and folder under FOLDER, with what is in it and when it last changed."""
    return {p.relative_to(folder).as_posix(): (p.is_dir(), p.stat().st_mtime_ns, None if p.is_dir() else p.read_bytes())
            for p in sorted(folder.rglob("*"))}


def test_the_summary_counts_runs_statuses_and_what_one_task_spent(projects, tmp_path):
    system, out = run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    s = fleet.summary(tmp_path / "s")
    assert s["system"] == "answer-desk" and s["runs"] == len(system.hurm.runtime.fleet()) == 7
    assert s["status"] == {"accepted": 6, "not_accepted": 1}
    # a run that hands out work is stamped with what its workers spent too; it is counted once
    spent = system.hurm.runtime.budget.spent
    assert s["cost"] == {d: round(v, 6) for d, v in spent.items()}
    assert s["blocked"] == {"runs": 0, "tool_calls": 0}


def test_blocked_runs_and_blocked_tool_calls_are_counted(projects, tmp_path):
    run_case(projects / "single-agent", tmp_path / "s", "unlisted-tool")
    s = fleet.summary(tmp_path / "s")
    assert s["status"].get("blocked") == s["runs"] == 1
    assert s["blocked"] == {"runs": 1, "tool_calls": 1}


def test_what_the_evolver_spends_after_the_stamp_is_not_taken_off_the_run_that_called_it(projects, tmp_path):
    edit(projects / "multi-agents", lambda p: agent_spec(p, "lead").update(fan_out=1))
    c = case(projects / "multi-agents", "refund-window")
    ask = c["replies"]["lead"][0]
    c["replies"]["lead"] = [ask, ask, c["replies"]["lead"][-1]]
    c["replies"]["writer"] = c["replies"]["writer"] * 2
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    assert system.run(c["payload"]).status == "blocked"
    s = fleet.summary(tmp_path / "s")
    assert s["cost"] == {d: round(v, 6) for d, v in system.hurm.runtime.budget.spent.items()}
    assert s["blocked"]["runs"] == 1


def test_the_summary_writes_nothing(projects, tmp_path):
    run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    before = files(tmp_path / "s")
    assert fleet.main([str(tmp_path / "s")]) == 0
    assert fleet.main([str(tmp_path / "s"), "--json"]) == 0
    assert files(tmp_path / "s") == before


def test_a_folder_that_is_not_a_systems_state_is_refused_and_left_as_it_was(tmp_path, capsys):
    assert fleet.main([str(tmp_path / "nothing")]) == 2
    assert not (tmp_path / "nothing").exists()
    (tmp_path / "empty").mkdir()
    assert fleet.main([str(tmp_path / "empty")]) == 2
    assert list((tmp_path / "empty").iterdir()) == []
    assert "no runs" in capsys.readouterr().err


def test_a_child_system_is_named_and_not_added_in(projects, tmp_path):
    system, out = run_case(projects / "recursive-system", tmp_path / "s", "question-and-payment")
    s = fleet.summary(tmp_path / "s")
    assert s["system"] == "support-company" and s["children"] == ["desk"]
    assert s["runs"] == len(system.hurm.runtime.fleet()) == 1          # the director's own; the desk keeps its own
    # what the desk spent was charged to the director, and is in the director's cost already
    assert s["cost"]["model_calls"] == out.probe.cost["model_calls"]
    desk = fleet.summary(tmp_path / "s" / "systems" / "desk")
    assert desk["system"] == "desk" and desk["children"] == ["answers", "billing"]


def test_the_command_prints_the_summary(projects, tmp_path):
    run_case(projects / "multi-agents", tmp_path / "s", "improve-writer")
    shown = subprocess.run([sys.executable, str(ROOT / "tools" / "fleet.py"), str(tmp_path / "s")],
                           capture_output=True, text=True, check=True).stdout
    assert "7 runs" in shown and "accepted 6" in shown and "not_accepted 1" in shown and "model_calls 12" in shown
    data = json.loads(subprocess.run([sys.executable, str(ROOT / "tools" / "fleet.py"), str(tmp_path / "s"), "--json"],
                                     capture_output=True, text=True, check=True).stdout)
    assert data["runs"] == 7 and data["cost"]["model_calls"] == 12


@pytest.mark.parametrize("name", ["improve-writer"])
def test_the_fleet_is_read_through_runtime(projects, tmp_path, name, monkeypatch):
    run_case(projects / "multi-agents", tmp_path / "s", name)
    seen = []
    monkeypatch.setattr(fleet.Runtime, "fleet", lambda self: seen.append(self) or [])
    assert fleet.summary(tmp_path / "s")["runs"] == 0 and seen
