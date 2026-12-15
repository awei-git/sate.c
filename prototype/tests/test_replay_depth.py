"""A record covers every level below it: a run of outer, which calls front-desk, which calls
refund-desk, keeps refund-desk's replies and its owner's answers under their whole path, so the top
record alone replays all three levels; and a recording that ends at some level refuses at the top
(NotRecorded, naming the client by its whole path) instead of taking another path."""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "evolver"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import evolver_tools  # noqa: E402
from test_systems import Priced, _called, _outer, _outer_run, _two_doors  # noqa: E402

from satec import execjson  # noqa: E402
from satec.build import _front, _modules  # noqa: E402

BOTTOM = "system:front-desk/system:refund-desk/"


def _own(built):
    """This build's modules on the path, and none of the same name left by an earlier test's build
    (a module front_tools of another package, without this one's call_facts): a run in a process
    of its own never has one."""
    _front(built.resolve())
    for name in _modules(execjson.load(built / "project.json")) | {x.stem for x in built.glob("*.py")}:
        where = Path(getattr(sys.modules.get(name), "__file__", None) or "/").resolve().parent
        if name in sys.modules and where != built.resolve():
            sys.modules.pop(name)


def _kept(tmp_path, choice):
    """Three levels run with clients that are not replay clients (so the run is kept), the owner
    answering CHOICE two doors down: the run's Output and its kept record."""
    built, tables = _outer(tmp_path, gated=True)
    _own(built)
    out = execjson.run(execjson.load(built / "project.json"),
                       clients={n: Priced(n, t, 0.01) for n, t in tables.items()}, repo=built.resolve(),
                       variables={"workdir": str(tmp_path / "live")}, never_wait=True,
                       answers=_two_doors(choice), state_dir=tmp_path / "state")
    (kept,) = (tmp_path / "state" / "evolution" / "runs").glob("*.json")
    return built, out, json.loads(kept.read_text())


def test_a_three_level_run_replays_whole_from_the_top_record(tmp_path):
    built, live, rec = _kept(tmp_path, "approve")
    assert {n for n in rec["replay"] if n.startswith(BOTTOM)} == {
        BOTTOM + n for n in ("model-judge", "model-replier", "model-reviewer")}
    assert rec["answers"]["system:front-desk"]["system:refund-desk"]["approve_large_refund"][0]["choice"] == "approve"
    again = _outer_run(built, rec["replay"], tmp_path / "again", answers=rec["answers"])
    assert execjson.accepted(again) == execjson.accepted(live) is True
    assert again["output"]["evidence"]["acts"] == live["output"]["evidence"]["acts"] == [BOTTOM + "send_reply"]
    assert again["output"]["evidence"]["answers"] == live["output"]["evidence"]["answers"] == {
        BOTTOM + "approve_large_refund": {"choice": "approve", "authority": "owner"}}
    acc, _, _, path = evolver_tools._run_candidate(built, rec, tmp_path / "candidate")    # as the Evolver replays it
    assert acc is True
    assert [(p, [o["status"] for o in v]) for p, v in sorted(rec["outcomes"].items())] == [
        ("system:front-desk", ["delivered"]), ("system:front-desk/system:refund-desk", ["delivered"])]
    assert path == {"compared": "call outcomes at every level", "same": True, "differs": []}   # not only accepted


def test_a_refusal_two_levels_down_replays_from_the_top_record_and_exits_4(tmp_path):
    built, live, rec = _kept(tmp_path, "reject")
    point = BOTTOM + "approve_large_refund"
    assert execjson.refused_points(live) == [point]
    (tmp_path / "replay.json").write_text(json.dumps(rec["replay"], ensure_ascii=False))
    (tmp_path / "answers.json").write_text(json.dumps(rec["answers"], ensure_ascii=False))
    _own(built)
    code = execjson.main([str(built / "project.json"), "--repo", str(built), "--replay", str(tmp_path / "replay.json"),
                          "--var", f"workdir={tmp_path / 'again'}", "--answers", str(tmp_path / "answers.json"),
                          "--out", str(tmp_path / "o.json")])
    assert code == 4
    again = json.loads((tmp_path / "o.json").read_text())
    assert again["output"]["evidence"]["answers"] == live["output"]["evidence"]["answers"]
    assert "AttributeError" not in json.dumps(again)
    # as the Evolver replays it: the refusal two doors down becomes the trial's own answer, no crash
    acc, _, _, _ = evolver_tools._run_candidate(built, rec, tmp_path / "candidate")
    assert acc is True
    assert _called(tmp_path / "candidate", "front-desk") == [("delivered", None, [])]


def test_a_record_that_ends_one_level_short_refuses_at_the_top_naming_the_client_s_whole_path(tmp_path):
    built, _, rec = _kept(tmp_path, "approve")
    short = {**rec, "replay": {n: t for n, t in rec["replay"].items() if not n.startswith(BOTTOM)}}
    with pytest.raises(execjson.NotRecorded, match=f"client {BOTTOM}model-"):
        evolver_tools._run_candidate(built, short, tmp_path / "candidate")


def test_a_record_whose_answers_below_are_not_a_table_refuses_at_the_top_naming_that_system(tmp_path):
    """A record made before every level was kept holds the owner's answer two doors down flattened
    to its point names; handed to refund-desk, they are not a table it can read. The replay does
    not cover that system: NotRecorded at the top, not a stop inside it and another path."""
    built, _, rec = _kept(tmp_path, "approve")
    old = json.loads(json.dumps(rec))
    old["answers"]["system:front-desk"]["system:refund-desk"] = ["approve_large_refund"]
    with pytest.raises(execjson.NotRecorded, match="answers recorded for system:front-desk/system:refund-desk are not"):
        evolver_tools._run_candidate(built, old, tmp_path / "candidate")


def test_a_replay_that_stops_inside_a_system_where_the_live_run_did_not_refuses_with_the_path(tmp_path, monkeypatch):
    """Whatever breaks a replay inside a called system (here: its run raises), the call ends as
    run.stopped where the live run's record says delivered: the replay's own failure, refused at
    the top with the path and both outcomes, never acceptance by another path."""
    import satec.flow as F
    built, _, rec = _kept(tmp_path, "approve")
    real = F.run

    def broken(doc, *a, **k):
        if doc.get("name") == "refund-desk":
            raise RuntimeError("the replay itself broke")
        return real(doc, *a, **k)
    monkeypatch.setattr(F, "run", broken)
    with pytest.raises(execjson.NotRecorded, match=r"the replay stopped in system:front-desk/system:refund-desk "
                                                   r"\(call 1\) where the live run did not: RuntimeError: the replay "
                                                   r"itself broke; live: delivered"):
        evolver_tools._run_candidate(built, rec, tmp_path / "candidate")


def test_a_replay_reports_what_it_compared_so_another_path_is_never_taken_for_the_live_one(tmp_path):
    built, _, rec = _kept(tmp_path, "approve")
    other = json.loads(json.dumps(rec))                    # as if the live run's bottom call had not been accepted
    other["outcomes"]["system:front-desk/system:refund-desk"][0].update(status="no_output", error_class="eval.not_accepted")
    acc, _, _, path = evolver_tools._run_candidate(built, other, tmp_path / "a")
    assert acc is True and path["same"] is False
    assert path["differs"] == ["system:front-desk/system:refund-desk call 1: live no_output (eval.not_accepted), "
                               "replay delivered"]
    old = {k: v for k, v in rec.items() if k != "outcomes"}   # a record made before outcomes were kept
    acc, _, _, path = evolver_tools._run_candidate(built, old, tmp_path / "b")
    assert acc is True and path == {"compared": "acceptance only: the record keeps no call outcomes", "same": None,
                                    "differs": []}


def test_a_record_that_lacks_an_input_file_refuses_instead_of_replaying_on_the_built_system_s_copy(tmp_path):
    """A record without one of the run's input files is a short record: without this the replay ran
    on the built system's own copy of the file and could compare the same as live."""
    built, _, rec = _kept(tmp_path, "approve")
    assert "message.txt" in rec["files"]
    short = {**rec, "files": {k: v for k, v in rec["files"].items() if k != "message.txt"}}
    with pytest.raises(execjson.NotRecorded, match=r"the record lacks the run's input or state file message.txt"):
        evolver_tools._run_candidate(built, short, tmp_path / "candidate")
