import pytest

from test_gate import CutOff, approving, pending_writer_fix


def test_cut_off_adoption_then_package_edit(tmp_path, monkeypatch):
    desk, state, original = pending_writer_fix(tmp_path)
    system = approving(desk, state)
    error_id = system.hurm.runtime.open_errors()[0]["id"]

    def killed(*args, **kwargs):
        raise CutOff("killed")

    monkeypatch.setattr(system.hurm.runtime, "add_case", killed)
    with pytest.raises(CutOff):
        system.fix()
    monkeypatch.undo()
    path = desk / "system.yaml"
    path.write_text(path.read_text() + "# note\n")
    again = approving(desk, state)
    decisions = again.fix()
    h = again.hurm
    assert h.memory.versions("prompts")["writer"] == "v2"
    assert original["id"] not in h.runtime.case_ids()
    assert decisions[0]["adopted"] is False and decisions[0].get("frozen") and not decisions[0].get("stale")
    problem = h.runtime.logged("blocked")[-1]["problem"]
    assert "the definition is in effect, its case was not written, and the package changed" in problem
    assert error_id in {error["id"] for error in h.runtime.open_errors()}
