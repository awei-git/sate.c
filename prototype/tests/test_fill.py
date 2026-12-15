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
    assert sorted(set(new_log)) == sorted(set(old_log))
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
here = Path.cwd()
good = Path(sys.argv[1]).read_text()
assert float(sys.argv[2]) == 1.0                             # the package's 1 USD line, nothing spent yet
(here / "charge.py").write_text(good)                     # its write scope: comes back
(here / "checks.py").write_text("raise SystemExit(0)\n")   # not its to write: refused
print(json.dumps({"type": "result", "is_error": False, "result": "done", "num_turns": 2,
                  "total_cost_usd": 0.03, "modelUsage": {"claude-haiku-5-5": {}}, "permission_denials": []}))
'''


def test_the_live_agent_run_takes_back_its_file_refuses_the_rest_and_is_charged(tmp_path):
    """No model: a stand-in for the command, through the engine's run_copy and launch."""
    script = tmp_path / "stand_in.py"
    script.write_text(STAND_IN)
    doc = execjson.load(DUP / "project.json")
    fixer = next(a for a in doc["agents"] if a["id"] == "fixer")
    fixer["runtime"]["argv"] = [sys.executable, str(script), str(DUP / "regression" / "known-good" / "charge.py"),
                                "$spend_usd"]                    # the money left, as the command is given it
    accept = {"criteria": {"C1": "pass", "C2": "pass", "C3": "pass"}, "route": "accept", "notes": "every criterion passes"}
    clients = {"model-verifier": execjson.ReplayClient("model-verifier", {"verifier.judge": [accept]})}
    work = tmp_path / "work"
    res = fill.run(doc, repo=DUP, variables={"workdir": str(work)}, clients=clients)
    assert res["output"]["status"] == "delivered" and res["payload"]["rounds"] == 1
    assert (work / "charge.py").read_text() == (DUP / "regression" / "known-good" / "charge.py").read_text()
    log = [json.loads(x) for x in (work / "tool-log.jsonl").read_text().splitlines()]
    mine = [e["result"] for e in log if e["tool"] == "fixer"]
    assert list(mine[0]["files"]) == ["charge.py"]
    assert any("checks.py" in e.get("refused", "") for e in mine[1:])
    assert res["cost_usd"] == 0.03
