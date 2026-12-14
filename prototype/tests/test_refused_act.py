"""When the owner refuses an act at its judgment point, the run is accepted and nothing past the
point is carried out: `satec exec` exits 4 (not 0, "sent"; not 3, "not accepted") with a last line
naming the point, and the run is kept as a delivered run, so the owner can still correct it. It is
not a candidate: the gate did its job."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from satec import execjson
from satec.build import build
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
    assert err[-1] == "accepted, not carried out: the owner refused at judgment point approve_large_refund (not this one)"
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
    assert execjson.refused_points(out) == {"approve_large_refund": "not this one"}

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
