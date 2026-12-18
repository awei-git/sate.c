import json
import subprocess
import sys
from copy import deepcopy

import pytest

from conftest import ROOT, build, case, recorded, world_for
from test_tool_builder import ASK, DESK_CASE, READ, TOLD, built, wired


@pytest.mark.parametrize("omit_conflicts", [True, False], ids=["missed-conflict", "correct-answer"])
def test_real_desk_external_conflict_is_checked_before_counting_a_fix(projects, tmp_path, omit_conflicts):
    desk = wired(projects)
    original = case(desk, DESK_CASE)
    expected = original["replies"]["desk"][-1]
    assert expected["artifact"]["conflicts"]
    retry = deepcopy(expected)
    if omit_conflicts:
        retry["artifact"]["conflicts"] = []
    replay = {**recorded(desk), "retry-e0001": {"desk": [READ, ASK, {"when": TOLD, "reply": retry}]}}
    world = world_for(desk, original, tmp_path / "w")
    world = world.rename(world.with_name(original["payload"]["state"]))
    state = tmp_path / "s"
    system = build(desk, state, world=world, answers={},
                   replies={"desk": [READ, ASK], "toolsmith": {"builder": [{"files": built(desk)}]}},
                   recorded_replies=replay)

    result = system.run(original["payload"])
    assert result.status == "blocked" and "promote" in result.stages, result.detail
    question_path, = (state / "human").glob("*.question.json")
    report = json.loads(question_path.read_bytes())["report"]
    assert report["must_fix"]["retry-e0001"] is True
    retried = next(row for row in report["regression"] if row["id"] == "retry-e0001")
    assert "merge.conflicts" in retried["called"]

    answer = tmp_path / "answer.json"
    answer.write_text(json.dumps(expected["artifact"]))
    confirmation = subprocess.run(
        [sys.executable, str(ROOT / "bench" / "case1" / "confirm_fix.py"), str(state), str(world), str(answer)],
        capture_output=True, text=True,
    )
    assert len(confirmation.stdout.splitlines()) == 1, confirmation.stderr
    verdict = json.loads(confirmation.stdout)
    assert verdict["counted"] is (not omit_conflicts)
    if omit_conflicts:
        assert confirmation.returncode != 0
        assert verdict["conflicts_missed"] > 0
    else:
        assert confirmation.returncode == 0
        assert verdict["conflicts_missed"] == 0
