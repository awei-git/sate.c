"""Tests for the wrong-and-right cases. Run from prototype/:  python -m pytest -q

Each test asserts the difference a case prints, from the data the case measured."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from satec import contrast
from satec.bare import BareAgent

REPO = Path(__file__).resolve().parent.parent.parent
ESSAYS = {"Part 1": REPO / "essays" / "part1-needs-hierarchy.md",
          "Part 2": REPO / "essays" / "part2-build.md"}


@pytest.fixture(scope="module")
def cases():
    return dict(contrast.run_cases())


def test_an_interrupted_charge_is_made_once(cases):
    d = cases[1].data
    assert d["wrong_charges"] == 2                       # the bare agent charged twice
    assert d["asked_world"] and d["already_happened"] is True
    assert d["not_repeated"].startswith("not repeated")
    assert d["right_charges"] == 1
    # the other interruption: the request never left, so it is sent, once
    assert d["sent_when_it_had_not"] is False and d["right_charges_before"] == 1


def test_recovery_matches_on_the_arguments(tmp_path):
    """Only the call that already happened is skipped; a different order is still charged."""
    proj = contrast._variant(tmp_path, {"project.yaml": contrast._with_charges,
                                        "agents/writer.yaml": contrast._writer_may_charge})
    s, _ = contrast._system(proj, tmp_path / "state")
    w = s.agents["writer"]
    rec = w.create(contrast._task(s, "writer", "T-charge"))
    s.registry.get("charges.create").readback = contrast._dies
    with pytest.raises(contrast.ProcessDied):
        w.iface.call(rec.run_id, "charges.create", order="order-1", amount=10)
    s2, _ = contrast._system(proj, tmp_path / "state")
    w2 = s2.agents["writer"]
    rec2 = w2.create(contrast._task(s2, "writer", "T-charge"))
    w2.iface.call(rec2.run_id, "charges.create", order="order-2", amount=10)
    w2.iface.call(rec2.run_id, "charges.create", order="order-1", amount=10)
    w2.iface.call(rec2.run_id, "charges.create", order="order-1", amount=10)   # asked for again
    count = lambda o: w2.iface.call(rec2.run_id, "charges.count", order=o)["count"]
    assert count("order-2") == 1
    assert count("order-1") == 2          # the recovered one, plus the one asked for afterwards


def test_a_workspace_write_is_redone_in_the_new_runs_workspace(tmp_path):
    """Recovery skips outside effects only: each run has its own task workspace."""
    proj = contrast._variant(tmp_path)
    s, _ = contrast._system(proj, tmp_path / "state")
    w = s.agents["writer"]
    rec = w.create(contrast._task(s, "writer", "T-brief"))
    s.registry.get("workspace.write").readback = contrast._dies
    with pytest.raises(contrast.ProcessDied):
        w.iface.call(rec.run_id, "workspace.write", name="brief.md", text="- x [retries:2]\n")
    s2, _ = contrast._system(proj, tmp_path / "state")
    w2 = s2.agents["writer"]
    rec2 = w2.create(contrast._task(s2, "writer", "T-brief"))
    assert rec2.restored["interrupted"]["intents"][0]["already_happened"] is True
    got = w2.iface.call(rec2.run_id, "workspace.write", name="brief.md", text="- x [retries:2]\n")
    assert rec2.run_id in got["path"] and Path(got["path"]).exists()


def test_the_bare_agent_delivers_what_eval_sends_back(cases):
    d = cases[2].data
    assert d["wrong_status"] == "delivered" and d["wrong"]["C2"] is False
    assert d["verdicts"][:2] == ["reject", "pass"]
    assert d["right_status"] == "delivered" and all(d["right"].values())


def test_a_failed_run_leaves_a_stamped_record(cases):
    d = cases[3].data
    assert "ConnectionError" in d["wrong_died"] and d["wrong_files"] == []
    pr = d["writer_probe"]
    assert pr["stamped_by"] == "interface" and pr["error_class"] == "error.unhandled"
    assert d["fleet"]["writer"]["runs"] == 1 and d["fleet"]["writer"]["delivered"] == 0
    assert d["right_status"] == "blocked"


def test_the_failure_changes_the_next_run(cases):
    d = cases[4].data
    assert [w["C2"] for w in d["wrong"]] == [False, False]
    assert d["first"] == ["reject", "pass", "pass"] and d["later"] == ["pass"]
    assert d["version"] == "v2" and len(d["case_law"]) == 1


def test_the_rubric_cannot_be_moved(cases):
    d = cases[5].data
    assert d["before"]["C2"] is False
    assert "C2" not in d["wrong"] and all(d["wrong"].values())    # passes: the criterion is gone
    assert "protected" in d["refused"] and d["unchanged"]
    assert d["right"] == d["before"]


def test_the_permission_package_moves_the_questions(cases):
    d = cases[6].data
    assert d["wrong_asked"] == 13 and d["right_asked"] == 4
    assert d["wrong_kinds"]["write-back of a run's state and log"] == 9
    assert "write-back of a run's state and log" not in d["right_kinds"]
    assert d["wrong_kinds"]["adoption of a change"] == d["right_kinds"]["adoption of a change"] == 1
    assert d["logs"] == (9, 9) and d["status"] == ("delivered", "delivered")


def test_an_unlisted_tool_is_never_entered(cases):
    d = cases[7].data
    assert d["wrong_entered"] == 1 and d["url"].startswith("https://example.org/")
    assert d["right_entered"] == 0 and set(d["right_blocked"]) == {"blocked"} and d["held"] == 2


def test_runtime_selects_the_regression_cases(cases):
    d = cases[8].data
    assert d["kept"] == ["seed-wal-two-notes"] and d["dropped"] == ["seed-three-notes"]
    assert d["reg"] == "fail" and d["writer_status"] == "partial" and d["status"] == "partial"


def test_the_bare_agent_has_the_step_1_shape_only():
    """It must stay the wrong side: no Eval, no interface, no gate, no memory of its runs."""
    src = (Path(contrast.__file__).parent / "bare.py").read_text()
    for name in ("interface", "adopt", "core", "methods", "memory", "runtime", "human"):
        assert not re.search(rf"^from \.(hurm\.)?{name} import", src, re.M), name
    assert set(vars(BareAgent)) & {"tool", "params", "run"} == {"tool", "params", "run"}


def test_every_quote_is_in_the_published_essay(cases):
    for n, c in cases.items():
        text = " ".join(ESSAYS[c.source.split(",")[0]].read_text().split())
        assert c.quote in text, f"case {n}: quote not found in {c.source}"


def test_related_incidents_exist_in_part_3_by_stable_id(cases):
    """The case names a Part 3 incident by its stable ID; the title it prints must be the one
    Part 3's table gives that ID, and an incident heading must carry it. Reordering Part 3 changes
    neither."""
    sys.path.insert(0, str(REPO / "tools"))
    import check_samples as cs
    incidents, errors = cs.essay_incidents((REPO / "essays" / "part3-mistakes.md").read_text())
    assert errors == []
    named = {c.incident for c in cases.values() if c.incident}
    assert named == set(contrast.INCIDENTS)
    for n, c in cases.items():
        if c.incident:
            assert c.incident in incidents, f"case {n}: {c.incident} is not in Part 3"
            assert incidents[c.incident][1] == contrast.INCIDENTS[c.incident], f"case {n}"


def test_expected_output_matches_a_fresh_run(cases):
    expected = (Path(contrast.__file__).parent.parent / "examples" / "wrong-and-right.txt")
    assert contrast.render(sorted(cases.items())) == expected.read_text()


def test_the_cli_runs_chosen_cases(capsys):
    from satec.__main__ import main
    assert main(["contrast", "7"]) == 0
    out = capsys.readouterr().out
    assert "7. A document asked for a tool" in out and "1. Charged twice" not in out
