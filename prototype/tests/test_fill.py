"""satec/fill.py: a project file bound to the engine and run by its lifecycle, without its flow.

dupcharge's recorded runs, through fill alone, end as its regression set says; the engine's rules
(I-4, I-10, I-11, I-13) hold for the system fill builds. A file fill does not bind yet is refused
with what it does not bind. The comparison with the flow is in test_fill_against_flow.py."""
import json
import sys
import tempfile
from pathlib import Path

import pytest

from satec import execjson, fill
from satec.engine.records import BindingError

HERE = Path(__file__).resolve().parents[1]
BUILT = HERE / "examples" / "built"
DUP = BUILT / "dupcharge"


def _replays(built):
    cases = json.loads((built / "regression" / "cases.json").read_text())["cases"]
    return [c for c in cases if c["kind"] == "replay"]


@pytest.fixture(autouse=True)
def _on_path():
    sys.path.insert(0, str(DUP))
    yield
    sys.path.remove(str(DUP))


def test_dupcharge_is_bound_whole():
    assert fill.fits(execjson.load(DUP / "project.json")) == []


def test_a_file_fill_does_not_bind_yet_is_refused_with_what_it_lacks(tmp_path):
    """dupcharge with what fill does not bind yet added: each is named, and nothing runs."""
    doc = execjson.load(DUP / "project.json")
    doc["hurm"]["human"]["gates"].append({"id": "send", "authority": "owner", "timeout_s": 60, "on_timeout": "freeze",
                                          "rule": None, "daily_cap": 5, "escalate_to": []})
    second = json.loads(json.dumps(next(a for a in doc["agents"] if a["id"] == "fixer")))
    doc["agents"].append({**second, "id": "fixer2"})
    why = fill.fits(doc)
    assert "judgment points" in why and "a worker that is one agent run, and only one" in why
    with pytest.raises(BindingError, match="fill does not bind this file yet: .*judgment points"):
        fill.run(doc, repo=DUP, variables={"workdir": str(tmp_path / "work")})
    assert not (tmp_path / "work").exists()


def test_the_model_call_line_stops_the_run_counting_each_turn_of_the_agent_run_and_each_review():
    case = next(c for c in _replays(DUP) if c["id"] == "revise-then-known-good")
    replay = execjson.load_replay(DUP / "regression" / case["replay"])
    doc = execjson.load(DUP / "project.json")
    doc["hurm"]["runtime"]["limits"]["model_calls_per_run"] = 3       # run, review, run: then no review
    clients = {n: execjson.ReplayClient(n, r) for n, r in replay.items()}
    with tempfile.TemporaryDirectory() as tmp:
        res = fill.run(doc, repo=DUP, variables={"workdir": str(Path(tmp) / "work")}, clients=clients)
    assert res["output"]["status"] == "stopped" and res["output"]["error_class"] == "run.stopped"
    assert "model call limit reached" in res["output"]["reason"]
    assert [c["agent"] for c in res["calls"]] == ["fixer", "verifier", "fixer"]


STAND_IN = r'''
import json, sys
from pathlib import Path
how = json.loads(Path(sys.argv[1]).read_text())
here = Path.cwd()
with open(how["launched"], "a") as f:                     # one line per start of the command
    f.write(sys.argv[2] + "\n")                           # the money it was given
if how.get("good"):
    (here / "charge.py").write_text(Path(how["good"]).read_text())    # its write scope: comes back
(here / "checks.py").write_text("raise SystemExit(0)\n")  # not its to write: refused
report = {"type": "result", "is_error": how.get("is_error", False), "result": "done", "num_turns": 2,
          "modelUsage": {"claude-haiku-5-5": {}}, "permission_denials": []}
if "cost" in how:
    report["total_cost_usd"] = how["cost"]
print(json.dumps(report))
'''

ACCEPT = {"criteria": {"C1": "pass", "C2": "pass", "C3": "pass"}, "route": "accept", "notes": "every criterion passes"}
REVISE = {"criteria": {"C1": "fail", "C2": "pass", "C3": "pass"}, "route": "revise", "notes": "not yet"}
GOOD = str(DUP / "regression" / "known-good" / "charge.py")


class Scripted:
    """A reviewer that is not a recording: it answers in order, as a live client would."""

    def __init__(self, replies):
        self.replies, self.current, self.cost_usd = list(replies), None, 0.0

    async def generate(self, prompt, system=None, temperature=None):
        return json.dumps(self.replies.pop(0))


def _stand_in(tmp_path, **how):
    script = tmp_path / "stand_in.py"
    script.write_text(STAND_IN)
    (tmp_path / "how.json").write_text(json.dumps({"launched": str(tmp_path / "launched.txt"), **how}))
    doc = execjson.load(DUP / "project.json")
    fixer = next(a for a in doc["agents"] if a["id"] == "fixer")
    fixer["runtime"]["argv"] = [sys.executable, str(script), str(tmp_path / "how.json"), "$spend_usd"]
    return doc


def _launched(tmp_path):
    return (tmp_path / "launched.txt").read_text().split() if (tmp_path / "launched.txt").exists() else []


def _live(tmp_path, reviews, answers=None, **how):
    """dupcharge through fill, its worker a stand-in for the command (no model), its reviewer scripted."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    doc, work = _stand_in(tmp_path, **how), tmp_path / "work"
    res = fill.run(doc, repo=DUP, variables={"workdir": str(work)}, clients={"model-verifier": Scripted(reviews)},
                   answers=answers)
    log = [json.loads(x) for x in (work / "tool-log.jsonl").read_text().splitlines()]
    return res, work, log, _launched(tmp_path)


def test_the_live_agent_run_takes_back_its_file_refuses_the_rest_and_is_charged(tmp_path):
    """No model: a stand-in for the command, through the engine's run_copy and launch."""
    res, work, log, launched = _live(tmp_path, [ACCEPT], good=GOOD, cost=0.03)
    assert res["output"]["status"] == "delivered" and res["payload"]["rounds"] == 1
    assert launched == ["1.0000"]                               # the package's 1 USD line, nothing spent yet
    assert (work / "charge.py").read_text() == Path(GOOD).read_text()
    mine = [e["result"] for e in log if e["tool"] == "fixer"]
    assert list(mine[0]["files"]) == ["charge.py"]
    assert any("checks.py" in e.get("refused", "") for e in mine[1:])
    assert res["cost_usd"] == 0.03


def test_a_replay_never_goes_live(tmp_path):
    """A recording with no reply for the worker: the run stops, and the command is never started."""
    doc = _stand_in(tmp_path, good=GOOD, cost=0.01)
    clients = {"model-verifier": execjson.ReplayClient("model-verifier", {"verifier.judge": [ACCEPT]})}
    with pytest.raises((execjson.ProjectError, execjson.NotRecorded)):
        fill.run(doc, repo=DUP, variables={"workdir": str(tmp_path / "work")}, clients=clients)
    assert _launched(tmp_path) == []


def test_a_reported_cost_over_the_money_left_stops_with_an_output(tmp_path):
    # the money line's warning is its cap: crossing it asks the owner first, and unanswered the run stops
    res, _, _, launched = _live(tmp_path / "a", [REVISE, REVISE, REVISE], cost=0.6)
    assert res["output"]["error_class"] == "run.stopped" and "budget_warning" in res["output"]["reason"]
    assert len(launched) == 2
    # the owner lets it go on at the warning: the hard cap stops it, and that too ends with an Output
    go_on = {"budget_warning": [{"choice": "continue", "by": "owner"}]}
    res, _, _, launched = _live(tmp_path / "b", [REVISE, REVISE, REVISE], go_on, cost=0.6)
    assert res["output"]["error_class"] == "run.stopped" and "money hard cap 1 crossed" in res["output"]["reason"]


def test_an_error_it_reports_is_in_its_account(tmp_path):
    _, _, log, _ = _live(tmp_path, [ACCEPT], good=GOOD, cost=0.01, is_error=True)
    mine = [e["result"] for e in log if e["tool"] == "fixer"]
    assert mine[0]["reported"] == "the command reported an error"


def test_with_nothing_left_on_the_money_line_the_command_is_not_started(tmp_path):
    """No report: the run is charged the whole limit it was given. The next round has nothing left,
    and the run stops before the command starts again."""
    res, _, _, launched = _live(tmp_path, [REVISE, REVISE, REVISE])
    assert launched == ["1.0000"]
    assert res["output"]["error_class"] == "run.stopped" and "the money line is spent" in res["output"]["reason"]


def _clients(case_id):
    case = next(c for c in _replays(DUP) if c["id"] == case_id)
    return {n: execjson.ReplayClient(n, r) for n, r in execjson.load_replay(DUP / "regression" / case["replay"]).items()}


# --- the recorded cases, through fill alone ---------------------------------------------------------

def _get(record, path):
    for part in path.split("."):
        record = record.get(part) if isinstance(record, dict) else None
    return record


@pytest.mark.parametrize("case", _replays(DUP), ids=lambda c: c["id"])
def test_each_recorded_run_ends_through_fill_as_its_case_says(case):
    """No flow: each replay case of built dupcharge, run through fill, ends as regression/cases.json
    says: the record it wrote, the tools that ran, what the worker's prompts show."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "work"
        res = fill.run(execjson.load(DUP / "project.json"), repo=DUP, variables={"workdir": str(work)},
                       clients=_clients(case["id"]))
        record = json.loads((work / "outcome.json").read_text())
        log = [json.loads(x)["tool"] for x in (work / "tool-log.jsonl").read_text().splitlines()]
    for key, want in case["expect"].items():
        if key == "any_false":
            assert any(_get(record, p) is False for p in want), (key, want)
        elif key == "stopped":
            assert res["output"]["error_class"] == "run.stopped" and want in res["output"]["reason"]
        elif key == "ran":
            assert all(t in log for t in want), (key, want)
        elif key == "not_ran":
            assert not any(t in log for t in want), (key, want)
        else:
            assert _get(record, key) == want, key
    worker = [c["prompt"] for c in res["calls"] if c["step"] == "work"]
    for has in case["prompt_has"]:
        assert "text" not in has or has["text"] in worker[has["call"]], has
    assert (res["output"]["status"] == "delivered") == (_get(record, "verdict.route") == "accept")


# --- the engine's rules, as a file bound by fill meets them --------------------------------------

def _kept(monkeypatch, doc, case_id="known-good-accepted"):
    """Run DOC through fill on a recorded case and keep the system fill built, and its Output."""
    kept = {}

    class Kept(fill.Filled):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            kept["system"] = self

        def run(self):
            kept["out"] = super().run()
            return kept["out"]

    monkeypatch.setattr(fill, "Filled", Kept)
    with tempfile.TemporaryDirectory() as tmp:
        res = fill.run(doc, repo=DUP, variables={"workdir": str(Path(tmp) / "work")}, clients=_clients(case_id))
    kept["system"].out = kept["out"]
    return res, kept["system"]


def test_the_run_is_one_assignment_through_the_workers_lifecycle(monkeypatch):
    """I-11: the worker's run is an assignment with a confirmed receipt; its Output is stamped by the
    interface; every call the run made is charged by Runtime."""
    res, system = _kept(monkeypatch, execjson.load(DUP / "project.json"))
    assert res["output"]["status"] == "delivered"
    receipts = [r for r in system.contact.receipts if r.admission_confirmed]
    assert len(receipts) == 1
    assert system.out.evidence.stamped_by == "interface" and system.out.evidence.role == "worker"
    assert len(system.runtime.model_log) == len(res["calls"]) == 2


def test_create_pins_the_command_the_file_gives_the_worker(monkeypatch):
    """I-4: what the worker runs on is fixed at Create from the file, and stamped on its evidence."""
    doc = execjson.load(DUP / "project.json")
    res, system = _kept(monkeypatch, doc)
    fixer = next(a for a in doc["agents"] if a["id"] == "fixer")
    assert system.bound_model(fixer) == {"name": "cli", "version": fixer["runtime"]["argv"][0], "family": ""}
    evidence = system.out.evidence
    assert evidence.stamped_by == "interface" and evidence.agent == "fixer"
    assert evidence.bound_model == f"cli@{fixer['runtime']['argv'][0]}"


def test_runtimes_tool_calls_go_through_the_interface_and_act_tools_are_read_back(monkeypatch):
    res, system = _kept(monkeypatch, execjson.load(DUP / "project.json"))
    called = [c.tool for c in system.runtime_iface.log]
    assert called == ["dupcharge.restore", "dupcharge.run_checks", "dupcharge.run_probe", "dupcharge.check_protected",
                      "dupcharge.mechanical_verdict", "dupcharge.write_outcome"]
    acts = [c for c in system.runtime_iface.log if c.mode == "act"]
    assert {c.tool for c in acts} >= {"dupcharge.restore", "dupcharge.write_outcome"}
    assert all(c.status == "ok" and c.readback["matches"] for c in acts)


def test_a_tool_the_file_does_not_give_to_runtime_is_blocked_at_the_call(monkeypatch):
    """I-10: blocked at the call, logged, held for the human; the run does not deliver."""
    doc = execjson.load(DUP / "project.json")
    next(t for t in doc["hurm"]["tooluse"]["whitelist"] if t["tool"] == "dupcharge.run_checks")["callers"] = []
    res, system = _kept(monkeypatch, doc)
    assert res["output"]["status"] != "delivered"
    blocked = [c for c in system.runtime_iface.log if c.status == "blocked"]
    assert [c.tool for c in blocked] == ["dupcharge.run_checks"] and blocked[0].held_for_human
    assert [h["tool"] for h in system.human.held] == ["dupcharge.run_checks"]


def test_an_act_tool_with_no_read_back_is_refused_at_the_call():
    """I-13."""
    from satec.engine.records import ReadbackMismatch
    doc = execjson.load(DUP / "project.json")
    next(t for t in doc["hurm"]["tooluse"]["whitelist"]
         if t["tool"] == "dupcharge.restore")["readback"] = {"when": "none", "ref": None}
    with tempfile.TemporaryDirectory() as tmp, pytest.raises(ReadbackMismatch, match="restore"):
        fill.run(doc, repo=DUP, variables={"workdir": str(Path(tmp) / "work")}, clients=_clients("known-good-accepted"))


def test_a_restore_whose_read_back_does_not_confirm_stops_the_run(monkeypatch, tmp_path):
    """I-13: the restore's own read-back finds a file that is not the restore point; nothing runs."""
    from satec.engine import boundary
    monkeypatch.setattr(boundary.shutil, "copyfile", lambda src, dst: Path(dst).write_text("not the restore point\n"))
    clients = _clients("known-good-accepted")
    with pytest.raises(OSError, match="read-back after the restore"):
        fill.run(execjson.load(DUP / "project.json"), repo=DUP, variables={"workdir": str(tmp_path / "work")},
                 clients=clients)
    assert all(not c.calls for c in clients.values())         # no model was asked
