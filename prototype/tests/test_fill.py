"""satec/fill.py: a project file bound to the engine and run by its lifecycle, without its flow.

dupcharge's recorded runs go through fill and through the flow, and end the same way: the same
verdict, the same rounds, the same record in outcome.json, the same prompts. A file fill does not
bind yet is refused with what it does not bind."""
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


def _go(through, built, case):
    replay = execjson.load_replay(built / "regression" / case["replay"])
    clients = {n: execjson.ReplayClient(n, r) for n, r in replay.items()}
    doc = execjson.load(built / "project.json")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "work"
        if through == "fill":
            res = fill.run(doc, repo=built, variables={"workdir": str(work)}, clients=clients)
        else:
            res = execjson.run(doc, clients=clients, variables={"workdir": str(work)}, repo=built, never_wait=True)
        outcome = json.loads((work / "outcome.json").read_text())
        log = [json.loads(x)["tool"] for x in (work / "tool-log.jsonl").read_text().splitlines()]
    return res, outcome, log


@pytest.fixture(autouse=True)
def _on_path():
    sys.path.insert(0, str(DUP))
    yield
    sys.path.remove(str(DUP))


def test_dupcharge_is_bound_whole():
    assert fill.fits(execjson.load(DUP / "project.json")) == []


@pytest.mark.parametrize("case", _replays(DUP), ids=lambda c: c["id"])
def test_each_recorded_run_ends_through_fill_as_through_the_flow(case):
    (old, old_out, old_log), (new, new_out, new_log) = _go("flow", DUP, case), _go("fill", DUP, case)
    for key in ("verdict", "rounds", "checks", "probe", "protected", "refused_files"):
        assert new_out.get(key) == old_out.get(key), key
    assert new["output"]["status"] == old["output"]["status"]
    assert [c["prompt"] for c in new["calls"]] == [c["prompt"] for c in old["calls"]]
    assert new_log == old_log                      # the same tools, as often, in the same order
    for key, want in case["expect"].items():
        if "." in key and key.split(".")[0] in new_out:
            head, _, tail = key.partition(".")
            assert (new_out[head] or {}).get(tail) == want, key
        elif key == "rounds":
            assert new_out["rounds"] == want


def test_a_file_fill_does_not_bind_yet_is_refused_with_what_it_lacks(tmp_path):
    doc = execjson.load(BUILT / "refund-desk" / "project.json")
    why = fill.fits(doc)
    assert why
    with pytest.raises(BindingError, match="fill does not bind this file yet"):
        fill.run(doc, repo=BUILT / "refund-desk", variables={"workdir": str(tmp_path)})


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
