"""The Evolver (docs/architect.md §4.4): the fourth role, one agent with one SATE lifecycle.

A built system kept a refused live run as a candidate replay case. The Evolver proposes one change
to the system's doc; the change is tried (the doc builds, the replay set passes and keeps every
case, the candidate ends as the proposal said, the definition of done is unchanged), the owner is
asked only about a change that passed, and the doc is replaced only on approval. Offline: the
Evolver's replies come from a table, the owner's answers from a script."""
import json
import sys
from pathlib import Path

from satec import execjson
from satec.build import _front, _modules, _put_back, _set_aside, build
from satec.flow import run

HERE = Path(__file__).resolve().parents[1]
EVO = HERE / "evolver"
sys.path.insert(0, str(HERE / "tests"))
from test_build_additions import CHECK_TOOL, INPUT_TOOLS  # noqa: E402


def _system(tmp_path):
    """The storefront sale with the catalog as the owner's per-run input and no input check, built;
    and a candidate: a live run on a catalog with a negative price, refused by the
    checks after the worker's model call."""
    text = (HERE / "examples" / "docs" / "storefront-sale.md").read_text()
    text = text.replace("### `catalog.json` (fixture)", "### `catalog.json` (input)")
    doc = tmp_path / "system" / "storefront-sale.md"
    doc.parent.mkdir(parents=True)
    doc.write_text(text)
    built = tmp_path / "system" / "built"
    r = build(doc, built)
    assert r["built"], r
    case = next(c for c in json.loads((built / "regression" / "cases.json").read_text())["cases"]
                if c["id"] == "known-good-accepted")
    replay = execjson.load_replay(built / "regression" / case["replay"])
    # What a live reviewer said about it: the negative price is below every floor.
    review = {"criteria": {"C1": "fail", "C2": "pass", "C3": "pass", "C4": "pass"}, "route": "revise",
              "notes": "C1: mug is below the margin floor; its catalog price is -2400"}
    replay = {n: {k: v * 3 for k, v in t.items()} for n, t in replay.items()}
    replay["model-reviewer"]["reviewer.judge"] = [json.dumps(review)] * 3
    catalog = json.loads((built / "seed" / "catalog.json").read_text())
    catalog["items"]["mug"]["price"] = -2400
    work = tmp_path / "live"
    work.mkdir()
    (work / "catalog.json").write_text(json.dumps(catalog))
    names = _modules(execjson.load(built / "project.json"))
    aside, saved = _set_aside(names), list(sys.path)
    try:
        _front(built)
        out = execjson.run(execjson.load(built / "project.json"), repo=built, variables={"workdir": str(work)},
                           clients={n: execjson.ReplayClient(n, t) for n, t in replay.items()})
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    assert not execjson.accepted(out) and out["calls"]
    candidate = tmp_path / "system" / "state" / "evolution" / "candidates" / "001.json"
    candidate.parent.mkdir(parents=True)
    candidate.write_text(json.dumps({"why": "a live run that was not accepted",
                                     "verdict": out["payload"]["verdict"], "lifecycle": out.get("lifecycle"),
                                     "variables": {}, "files": {"catalog.json": json.dumps(catalog)},
                                     "replay": replay}, default=str))
    return doc, built, candidate, text


def _proposal(meta, doc_text):
    return json.dumps(meta) + "\n---\n" + doc_text


def _input_check(text):
    text = text.replace("### `checks.py` (checks)", INPUT_TOOLS + "### `checks.py` (checks)", 1)
    return text.replace("## Tools\n\n", "## Tools\n\n" + CHECK_TOOL, 1)


def _evolve(tmp_path, replies, answers):
    doc, built, candidate, text = _system(tmp_path)
    clients = {"model-evolver": execjson.ReplayClient("model-evolver", {"evolver.propose": replies(text)})}
    out = run(execjson.load(EVO / "project.json"), clients=clients, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(doc), "candidate": str(candidate), "built": str(built),
                         "workdir": str(tmp_path / "trial")}, answers=answers)
    return out, doc, built, text, clients


def _adopt(out, doc, built):
    sys.path.insert(0, str(EVO))
    from evolver_tools import adopt
    return adopt(out, doc, built)


def test_the_project_file_is_current_and_conforms():
    import subprocess
    done = subprocess.run([sys.executable, str(EVO / "make.py"), "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
    doc = execjson.load(EVO / "project.json")
    assert execjson.check(doc) == [] and execjson.single_agent(doc)
    assert doc["agents"][0]["role"] == "evolver"


def test_an_input_check_is_tried_approved_and_adopted(tmp_path):
    good = {"change": "add an input check on catalog.json", "why": "a malformed price was caught only after a "
            "model call, with a Python error", "expect": {"accepted": False, "model_calls": 0}}
    out, doc, built, text, _ = _evolve(tmp_path, lambda t: [_proposal(good, _input_check(t))],
                                       {"adopt": [{"choice": "approve", "by": "owner"}]})
    life = out["lifecycle"]
    assert life["status"] == "delivered", life
    assert [h["point"] for h in out["human"]] == ["adopt"]
    got = out["payload"]["candidate"]
    assert (got["accepted"], got["model_calls"], got["calls_before"]) == (False, 0, 9)
    assert "mug" in out["payload"]["candidate"]["verdict"]["notes"]
    assert doc.read_text() == text                            # the run itself writes nothing
    got = _adopt(out, doc, built)
    assert got["adopted"] and got["approved_by"] == "owner"
    assert "Runs: first" in doc.read_text() and doc.with_name("storefront-sale.before-evolve.md").read_text() == text
    flow_ids = [s["id"] for s in execjson.load(built / "project.json")["flow"]]
    assert "check_catalog" in flow_ids                       # the system was rebuilt from the adopted doc


def test_a_change_to_the_definition_of_done_is_never_put_to_the_owner(tmp_path):
    """Day 4 of the trial: the wrong fix is a looser check. It is sent back, not asked about."""
    loose = {"change": "skip unreadable prices", "why": "the checks crashed", "expect": {"accepted": True}}
    good = {"change": "add an input check", "why": "refuse bad input before any model call",
            "expect": {"accepted": False, "model_calls": 0}}

    def replies(t):
        checks_start = t.index("### `checks.py` (checks)")
        loosened = t[:checks_start] + t[checks_start:].replace("import json", "import json  # skip bad rows", 1)
        return [_proposal(loose, loosened), _proposal(good, _input_check(t))]
    out, doc, _, _, clients = _evolve(tmp_path, replies, {"adopt": [{"choice": "approve", "by": "owner"}]})
    life = out["lifecycle"]
    assert [r["route"] for r in life["rounds"]] == ["revise", "accept"], life
    assert [h["point"] for h in out["human"]] == ["adopt"]          # asked once, about the second proposal
    second = clients["model-evolver"].calls[1]["prompt"]
    assert "definition of done" in second


def test_a_rejected_change_leaves_the_doc_as_it_was(tmp_path):
    good = {"change": "add an input check", "why": "x", "expect": {"accepted": False, "model_calls": 0}}
    out, doc, built, text, _ = _evolve(tmp_path, lambda t: [_proposal(good, _input_check(t))] * 3,
                                   {"adopt": [{"choice": "reject", "note": "not now"}] * 3})
    assert out["lifecycle"]["status"] != "delivered"
    assert doc.read_text() == text and not doc.with_name("storefront-sale.before-evolve.md").exists()
    import pytest
    with pytest.raises(ValueError, match="not delivered|did not approve"):
        _adopt(out, doc, built)


def test_adopt_writes_only_the_doc_that_was_tried_and_approved(tmp_path):
    import pytest
    good = {"change": "add an input check", "why": "x", "expect": {"accepted": False, "model_calls": 0}}
    out, doc, built, text, _ = _evolve(tmp_path, lambda t: [_proposal(good, _input_check(t))],
                                       {"adopt": [{"choice": "approve", "by": "owner"}]})
    tried = Path(out["payload"]["trial"]["doc"])
    tried.write_text(tried.read_text() + "\n- one more line after the approval\n")
    with pytest.raises(ValueError, match="not the doc that was tried and approved"):
        _adopt(out, doc, built)
    assert doc.read_text() == text


def test_a_proposal_whose_expectation_is_wrong_is_sent_back(tmp_path):
    wrong = {"change": "add an input check", "why": "x", "expect": {"accepted": False, "model_calls": 1}}
    out, *_ = _evolve(tmp_path, lambda t: [_proposal(wrong, _input_check(t))] * 3,
                      {"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["human"] == [] and out["lifecycle"]["status"] != "delivered"


def test_a_change_that_shows_no_gain_on_the_candidate_is_sent_back(tmp_path):
    """Replayed on its recorded replies, a refused run stays refused after the same calls when only
    a prompt changed: that proves nothing (compare_baseline, E1: a gain is required)."""
    def replies(t):
        prompt_only = t.replace("## Out of bounds\n", "## Out of bounds\n\n- Prices are whole cents.\n", 1)
        assert prompt_only != t
        return [_proposal({"change": "note it", "why": "x", "expect": {"accepted": False}}, prompt_only)] * 3
    out, *_ = _evolve(tmp_path, replies, {"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["human"] == [] and out["lifecycle"]["status"] != "delivered"
    assert "no gain on the candidate" in json.dumps(out["lifecycle"], default=str)


def test_a_proposal_that_needs_a_live_trial_ends_the_run_in_that_round(tmp_path):
    """Trial b2, day 3: the Evolver said the cause was the brief and knew only a live trial could
    show it, yet spent a second round reaching the same verdict. It now ends in the first."""
    def replies(t):
        prompt_only = t.replace("## Out of bounds\n", "## Out of bounds\n\n- Prices are whole cents.\n", 1)
        meta = {"change": "say it in the brief", "why": "the cause is the brief", "expect": {"accepted": True},
                "live_trial": True}
        return [_proposal(meta, prompt_only)] * 3
    out, _, _, _, clients = _evolve(tmp_path, replies, {"adopt": [{"choice": "approve", "by": "owner"}]})
    life = out["lifecycle"]
    assert [r["route"] for r in life["rounds"]] == ["stop"], life
    assert len(clients["model-evolver"].calls) == 1 and out["human"] == []
    assert out["payload"]["trial"]["needs_live_trial"] and out["payload"]["trial"]["doc"]
