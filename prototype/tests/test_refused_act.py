"""When the owner refuses an act at its judgment point, the run is accepted and nothing past the
point is carried out: `satec exec` exits 4 (not 0, "sent"; not 3, "not accepted") with a last line
naming the point, and the run is kept as a delivered run, so the owner can still correct it. It is
not a candidate: the gate did its job."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from satec import execjson
from satec.build import _front, build
from satec.flow import candidate, run

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pkgtext import edit, put, text  # noqa: E402


def _always_gated(tmp_path):
    def always(root, index):
        index["human"]["gates"][0]["only_when"] = None
    pkg = put(edit(text("refund-desk"), always), tmp_path / "pkg")
    out = tmp_path / "built"
    assert build(pkg, out)["built"]
    return out


def _exec(built, tmp_path, choice, capsys):
    answers = tmp_path / f"{choice}.json"
    answers.write_text(json.dumps({"approve_large_refund": [{"choice": choice, "note": "not this one", "by": "owner"}]}))
    code = execjson.main(["exec", str(built / "project.json"), "--repo", str(built),
                          "--replay", str(built / "regression" / "replay" / "known-good-accepted.json"),
                          "--answers", str(answers), "--var", f"workdir={tmp_path / choice}",
                          "--out", str(tmp_path / f"{choice}-out.json")][1:])
    return code, capsys.readouterr().err.strip().splitlines(), json.loads((tmp_path / f"{choice}-out.json").read_text())


def test_an_act_the_owner_refused_exits_4_and_names_the_point(tmp_path, capsys):
    built = _always_gated(tmp_path)
    code, err, out = _exec(built, tmp_path, "reject", capsys)
    assert code == 4 and out["payload"]["verdict"]["route"] == "accept"
    assert err[-1] == "accepted, not carried out: the owner refused at judgment point approve_large_refund"
    assert not (tmp_path / "reject" / "outbox").exists()                 # send_reply did not run
    code, err, out = _exec(built, tmp_path, "approve", capsys)
    assert code == 0 and not err and (tmp_path / "approve" / "outbox" / "outbox.json").is_file()


def test_the_refused_run_is_kept_as_delivered_so_the_owner_can_correct_it(tmp_path):
    built = _always_gated(tmp_path)
    project = execjson.load(built / "project.json")
    replay = execjson.load_replay(built / "regression" / "replay" / "known-good-accepted.json")
    work = tmp_path / "work"
    names = [m for m in sys.modules if m.startswith("refund_desk")]
    for m in names:
        del sys.modules[m]
    sys.path.insert(0, str(built))
    try:
        out = run(project, repo=built, variables={"workdir": str(work)},
                  clients={n: execjson.ReplayClient(n, r) for n, r in replay.items()},
                  answers={"approve_large_refund": [{"choice": "reject", "note": "not this one", "by": "owner"}]})
    finally:
        sys.path.remove(str(built))
    assert execjson.refused_points(out) == ["approve_large_refund"]

    class Live:
        def __init__(self, model):
            self.model = model
    flow = SimpleNamespace(clients={c["id"]: Live(c["model"]) for c in project["hurm"]["runtime"]["clients"]},
                           vars={"workdir": str(work)}, sys=SimpleNamespace(emit=lambda m: None), doc=project)
    assert candidate(out, flow, tmp_path / "state") is None              # not a candidate
    kept = json.loads((tmp_path / "state" / "evolution" / "runs" / "001.json").read_text())
    assert kept["accepted"] and kept["sent_back_by"] == []
    assert kept["verdict"]["route"] == "accept"
    assert kept["answers"]["approve_large_refund"][0]["choice"] == "reject"     # the refusal, recorded
    assert not (tmp_path / "state" / "evolution" / "candidates").exists()


def _candidate(built, answers):
    replay = execjson.load_replay(built / "regression" / "replay" / "known-good-accepted.json")
    files = {"ticket.json": (built / "seed" / "ticket.json").read_text()}    # the run's input, as recorded
    return {"replay": replay, "answers": answers, "files": files, "variables": {}}


def test_a_trial_carries_out_no_gated_act_whatever_the_owner_answered_then(tmp_path):
    """A trial cannot authorize an act, nor reuse an authorization given for another run: at a
    judgment point that guards an act, the recorded approval, the recorded refusal and no answer at
    all end the same way. The work is accepted, the act is not carried out, the run says so, and
    nothing is put to a person or waited for."""
    import time
    sys.path.insert(0, str(HERE / "evolver"))
    import evolver_tools
    built = _always_gated(tmp_path)
    answered = {"approve": [{"choice": "approve", "by": "owner"}],
                "reject": [{"choice": "reject", "note": "not this one", "by": "owner"}], "none": []}
    for case, answers in answered.items():
        start, held = time.monotonic(), []
        got = evolver_tools._run_candidate(built, _candidate(built, {"approve_large_refund": answers}),
                                           tmp_path / f"replay-{case}", held)
        assert time.monotonic() - start < 30 and got[0] is True, (case, got)
        assert not (tmp_path / f"replay-{case}" / "outbox" / "outbox.json").exists(), case
        assert held == [{"point": "approve_large_refund", "act": "refund-desk.send_reply"}], (case, held)
        assert not list((tmp_path / f"replay-{case}").glob("**/*.question.json"))
    # outside a trial the recorded approval stands, and the act runs
    _front(built)
    try:
        out = execjson.run(execjson.load(built / "project.json"), repo=built, never_wait=True,
                           clients={n: execjson.ReplayClient(n, t) for n, t in _candidate(built, {})["replay"].items()},
                           variables={"workdir": str(tmp_path / "not-a-trial")},
                           answers={"approve_large_refund": answered["approve"]})
    finally:
        sys.path.remove(str(built))
    assert execjson.accepted(out) and "held_in_trial" not in out
    assert (tmp_path / "not-a-trial" / "outbox" / "outbox.json").is_file()


def test_a_live_trial_carries_out_no_gated_act_and_the_adopt_question_says_so(tmp_path, monkeypatch):
    sys.path.insert(0, str(HERE / "evolver"))
    import evolver_tools
    built = _always_gated(tmp_path)
    kg = execjson.load_replay(built / "regression" / "replay" / "known-good-accepted.json")
    tables = {n: {k: ([v] if isinstance(v, str) else list(v)) * 3 for k, v in t.items()} for n, t in kg.items()}
    doc = execjson.load(built / "project.json")
    monkeypatch.setattr(evolver_tools, "_live_clients",
                        lambda d: {c["id"]: execjson.ReplayClient(c["id"], tables[c["id"]], model=c["model"])
                                   for c in d["hurm"]["runtime"]["clients"]})
    monkeypatch.setattr(evolver_tools, "_sandbox", lambda argv, root: list(argv))
    cand = {"files": {}, "replay": {}, "variables": {}, "answers": {"approve_large_refund": [
        {"choice": "approve", "by": "owner"}] * 3},
            "models": {c["id"]: c["model"] for c in doc["hurm"]["runtime"]["clients"]}}
    got = evolver_tools.live_trial(tmp_path / "live", built, cand, built, {"runs": 2, "cap_usd": 0.10, "accepted": 2})
    assert [r["accepted"] for r in got["runs"]] == [True, True], got
    assert got["not_carried_out"] == [f"live run {i}: refund-desk.send_reply (at approve_large_refund)" for i in (1, 2)]
    assert got["owner_judges"].startswith("not carried out because this was a trial: live run 1")
    assert not list((tmp_path / "live").glob("**/outbox/outbox.json"))


def test_a_point_that_authorizes_no_act_keeps_its_trial_answers(tmp_path):
    """The architect's points (details, criteria) authorize no act: in a trial they get the owner's
    recorded answers, and trial_only where those cannot stand, as before."""
    sys.path.insert(0, str(HERE / "evolver"))
    import evolver_tools
    doc = execjson.load(HERE / "architect" / "project.json")
    got = evolver_tools.trial_answers({"answers": {"criteria": [{"choice": "reject", "note": "no"}],
                                                   "details": [{"choice": "answered", "answers": {"q1": "x"}}]}},
                                      doc, evolver_tools.ARCHITECT)
    assert got["criteria"][0]["trial_only"] and got["details"][0]["answers"] == {"q1": "x"}
    for case in ("accepted-first-round", "refused-then-approved"):
        assert evolver_tools._architect_case(HERE / "architect", HERE / "architect" / "cases" / f"{case}.json",
                                             tmp_path / case) == []


def test_a_judgment_point_with_no_answer_stops_a_trial_at_once(tmp_path):
    import time

    from satec.engine.hurm.human import FileHuman, HumanFrozen
    gates = [{"id": "approve_large_refund", "timeout_s": 86400, "on_timeout": "freeze"},
             {"id": "details", "timeout_s": 86400, "on_timeout": "apply_rule", "rule": "the default of each"}]
    human = FileHuman([{"id": "owner"}], tmp_path / "human", gates, {}, emit=lambda m: None, never_wait=True)
    start = time.monotonic()
    try:
        human.ask("approve_large_refund", {"q": 1})
        raise AssertionError("a point with no answer did not stop the trial")
    except HumanFrozen as exc:
        assert "a trial never waits for a person" in str(exc)
    assert human.ask("details", {"q": 2}) == {"choice": "rule", "rule": "the default of each", "timed_out": True}
    assert time.monotonic() - start < 2


# Deliver is held by place: the steps after Eval (and its repeat) and before write_outcome run only
# when the Output is delivered. No generated branch does it; the walker does, for any file.
def _with_second_act(built):
    """refund-desk, always gated, with a second act after send_reply in Deliver (send_reply again,
    as `send_reply_2`): the flow is ... again → point → send_reply → send_reply_2 → outcome."""
    doc = execjson.load(built / "project.json")
    flow = doc["flow"]
    i = next(k for k, s in enumerate(flow) if s["id"] == "send_reply")
    flow.insert(i + 1, {**json.loads(json.dumps(flow[i])), "id": "send_reply_2"})
    return doc


def _deliver_run(built, doc, tmp_path, choice):
    replay = execjson.load_replay(built / "regression" / "replay" / "known-good-accepted.json")
    _front(built.resolve())
    answers = {"approve_large_refund": [{"choice": choice, "note": "n", "by": "owner"}]}
    return execjson.run(doc, clients={n: execjson.ReplayClient(n, t) for n, t in replay.items()},
                        repo=built.resolve(), variables={"workdir": str(tmp_path / choice)}, answers=answers,
                        never_wait=True)


def test_the_built_flow_has_no_accepted_branch_and_the_walker_holds_deliver():
    doc = execjson.load(HERE / "examples" / "built" / "refund-desk" / "project.json")
    assert "accepted" not in [s["id"] for s in doc["flow"]]
    first, end = execjson.deliver(doc)
    assert [s["id"] for s in doc["flow"][first:end]] == [
        "approve_large_refund-needed", "approve_large_refund-work", "approve_large_refund",
        "approve_large_refund-approved", "send_reply"]
    assert doc["flow"][end]["id"] == "outcome"


def test_a_refusal_at_the_first_act_s_point_stops_the_rest_of_deliver_and_the_output_says_so(tmp_path):
    """Two acts in Deliver, the first behind the owner's judgment point. The owner refuses: the
    point's branch goes to write_outcome, so the second act does not run either. The run is still
    delivered (exit 4); its Output names both acts as not carried out, and why."""
    built = _always_gated(tmp_path)
    doc = _with_second_act(built)
    assert execjson.check(doc) == []
    out = _deliver_run(built, doc, tmp_path, "reject")
    o = out["output"]
    assert o["status"] == "delivered" and o["evidence"]["acts"] == []
    assert o["evidence"]["not_carried_out"] == [
        {"step": s, "act": "send_reply", "why": "the owner did not approve at approve_large_refund"}
        for s in ("send_reply", "send_reply_2")]
    assert not (tmp_path / "reject" / "outbox").exists()


def test_a_run_not_delivered_skips_deliver_and_names_its_acts(tmp_path):
    built = _always_gated(tmp_path)
    replay = execjson.load_replay(built / "regression" / "replay" / "starting-artifact-refused.json")
    _front(built.resolve())
    out = execjson.run(execjson.load(built / "project.json"),
                       clients={n: execjson.ReplayClient(n, t) for n, t in replay.items()},
                       repo=built.resolve(), variables={"workdir": str(tmp_path / "w")}, never_wait=True)
    assert out["output"]["status"] == "partial"
    doc = execjson.load(built / "project.json")
    first, _ = execjson.deliver(doc)
    assert [e for e in out["events"] if "held" in e] == [
        {"step": doc["flow"][first]["id"], "held": "the Output is not delivered: Deliver does not run"}]
    assert out["output"]["evidence"]["not_carried_out"] == [
        {"step": "send_reply", "act": "send_reply", "why": "the Output is not delivered"}]


def test_the_file_check_refuses_a_gated_act_placed_before_eval(tmp_path):
    """Position is what holds an act now, so a judgment point that guards an act placed before the
    step that writes the verdict must not pass silently."""
    built = _always_gated(tmp_path)
    doc = execjson.load(built / "project.json")
    flow = doc["flow"]
    moved = [s for s in flow if s["id"] in ("approve_large_refund-work", "approve_large_refund", "send_reply")]
    rest = [s for s in flow if s not in moved]
    j = next(k for k, s in enumerate(rest) if s["id"] == "judge")
    doc["flow"] = rest[:j] + moved + rest[j:]
    said = " ".join(execjson.check(doc))
    assert "the judgment point guards send_reply, which is not in Deliver" in said
