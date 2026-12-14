"""The architect (docs/architect.md §4): one agent, one SATE lifecycle, run by the role engine.

Its project file is generated from the template (architect/make.py) and must be current. Its
replay cases run offline: model replies from a table, the owner's answers from a script that
writes the answer files the way the Terminal front end does. Also tested: the file-based Human
(timeout rules, daily cap) and the engine's single-agent form."""
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from satec import execjson
from satec.flow import run
from satec.hurm.human import FileHuman, HumanFrozen, open_questions

HERE = Path(__file__).resolve().parents[1]
ARCH = HERE / "architect"
CASES = sorted((ARCH / "cases").glob("*.json"))


def _run(case, tmp_path):
    c = json.loads(case.read_text())
    doc = execjson.load(ARCH / "project.json")
    clients = {n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()}
    out = run(doc, clients=clients, variables={"idea": c["idea"], "workdir": str(tmp_path / "work")},
              repo=ARCH, state_dir=tmp_path / "state", answers=c["answers"])
    return c, out, clients


def test_the_project_file_is_current_and_conforms():
    done = subprocess.run([sys.executable, str(ARCH / "make.py"), "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
    pf = subprocess.run([sys.executable, str(HERE.parent / "tools" / "project_file.py"), "check",
                         str(ARCH / "project.json")], capture_output=True, text=True)
    assert pf.returncode == 0, pf.stdout + pf.stderr
    doc = execjson.load(ARCH / "project.json")
    assert execjson.single_agent(doc)
    assert [a["role"] for a in doc["agents"]] == ["worker"]


@pytest.mark.parametrize("case", CASES, ids=[c.stem for c in CASES])
def test_replay_case(case, tmp_path):
    c, out, clients = _run(case, tmp_path)
    exp, life = c["expect"], out["lifecycle"]
    if "status" in exp:
        assert life["status"] == exp["status"], life
    if "status_not" in exp:
        assert life["status"] != exp["status_not"], life
    if "rounds" in exp:
        assert [r["route"] for r in life["rounds"]] == exp["rounds"][:len(life["rounds"])]
    if "calls" in exp:
        assert len(out["calls"]) == exp["calls"]
    if "asked" in exp:
        assert [h["point"] for h in out["human"]] == exp["asked"]
    if "failed" in exp:
        assert all(r["checks"][exp["failed"]] == "fail" for r in life["rounds"])
    if "feedback_has" in exp:
        second = [x for x in clients["model-architect"].calls if x["key"] == "architect.write"][1]
        assert exp["feedback_has"] in second["prompt"]


def test_accepted_run_leaves_a_built_system_that_regresses(tmp_path):
    _, out, _ = _run(ARCH / "cases" / "accepted-first-round.json", tmp_path)
    built = Path(out["payload"]["built"])
    assert (built / "project.json").exists()
    rows = subprocess.run([sys.executable, "-m", "satec", "regress", str(built)], cwd=HERE,
                          capture_output=True, text=True)
    assert rows.returncode == 0, rows.stdout + rows.stderr
    q = sorted((tmp_path / "state" / "human").glob("*.question.json"))
    assert [json.loads(p.read_text())["point"] for p in q] == ["details", "criteria"]


def test_questions_are_not_asked_again_on_a_revise_round(tmp_path):
    _, out, clients = _run(ARCH / "cases" / "refused-then-approved.json", tmp_path)
    keys = [x["key"] for x in clients["model-architect"].calls]
    assert keys.count("architect.questions") == 1 and keys.count("architect.write") == 2


def test_an_unlisted_tool_is_blocked(tmp_path):
    doc = execjson.load(ARCH / "project.json")
    doc["agents"][0]["tools"].remove("calibrated")
    out = run(doc, clients={"model-architect": execjson.ReplayClient("model-architect", json.loads(
        (ARCH / "cases" / "accepted-first-round.json").read_text())["replay"]["model-architect"])},
              variables={"idea": "x", "workdir": str(tmp_path / "w")}, repo=ARCH, state_dir=tmp_path / "s",
              answers=json.loads((ARCH / "cases" / "accepted-first-round.json").read_text())["answers"])
    # A3's instrument is not bound to the agent: Eval abstains instead of passing
    assert out["lifecycle"]["rounds"][0]["checks"]["A3"] == "abstain"


# ---------------------------------------------------------------- the file-based Human


GATES = [{"id": "soft", "authority": "owner", "timeout_s": 0.2, "on_timeout": "apply_rule", "rule": "use the default",
          "daily_cap": None, "escalate_to": []},
         {"id": "hard", "authority": "owner", "timeout_s": 0.2, "on_timeout": "freeze", "rule": None,
          "daily_cap": 1, "escalate_to": []}]
OWNER = [{"id": "owner", "holds": ["direction"]}]


def test_file_human_applies_the_rule_at_timeout(tmp_path):
    h = FileHuman(OWNER, tmp_path, GATES, emit=lambda m: None)
    got = h.ask("soft", {"q": "?"})
    assert got == {"choice": "rule", "rule": "use the default", "timed_out": True}


def test_file_human_freezes_at_timeout(tmp_path):
    h = FileHuman(OWNER, tmp_path, GATES, emit=lambda m: None)
    with pytest.raises(HumanFrozen):
        h.ask("hard", {"q": "?"})


def test_file_human_reads_an_answer_written_by_another_process(tmp_path):
    gates = [dict(GATES[1], timeout_s=10)]
    h = FileHuman(OWNER, tmp_path, gates, emit=lambda m: None)

    def front_end():
        for _ in range(100):
            waiting = open_questions(tmp_path)
            if waiting:
                subprocess.run([sys.executable, "-m", "satec", "answer", "--state", str(tmp_path),
                                "--json", '{"choice": "approve", "by": "owner"}'], cwd=HERE, check=True,
                               capture_output=True)
                return
            time.sleep(0.05)

    t = threading.Thread(target=front_end)
    t.start()
    got = h.ask("hard", {"q": "approve?"})
    t.join()
    assert got["choice"] == "approve"
    assert open_questions(tmp_path) == []


def test_file_human_over_the_daily_cap_takes_the_timeout_action_at_once(tmp_path):
    gates = [dict(GATES[1], timeout_s=30)]
    h = FileHuman(OWNER, tmp_path, gates, script={"hard": [{"choice": "approve"}]}, emit=lambda m: None)
    assert h.ask("hard", {})["choice"] == "approve"
    t0 = time.monotonic()
    with pytest.raises(HumanFrozen, match="daily cap"):
        h.ask("hard", {})
    assert time.monotonic() - t0 < 5


def test_calibration_judges_each_example_by_its_own_criterions_instrument(tmp_path):
    """Found in the first live run: an example of a protected-file criterion was judged by the
    checks, which do not enforce it. Each example goes to the instrument of its criterion."""
    sys.path.insert(0, str(ARCH))
    try:
        import architect_tools as t
    finally:
        sys.path.remove(str(ARCH))
    _, out, _ = _run(ARCH / "cases" / "accepted-first-round.json", tmp_path)
    built = out["payload"]["built"]
    known = json.loads((ARCH / "cases" / "accepted-first-round.json").read_text())
    examples = known["replay"]["model-architect"]["architect.criteria"]["examples"]
    changed = {"id": "e3", "criterion": "C2", "expect": "fail", "files": {"checks.py": "# emptied\n"}}
    got = t.calibrated({"build": {"ok": True, "dir": built}, "plain": {"examples": examples + [changed]}})
    assert got["passed"], got
    row = next(r for r in got["rows"] if r["id"] == "e3")
    assert row["instrument"] == "check_protected" and row["said"] is False
    wrong = dict(changed, expect="pass")
    refused = t.calibrated({"build": {"ok": True, "dir": built}, "plain": {"examples": examples + [wrong]}})
    assert not refused["passed"]
    assert "checks.py" in refused["why"], refused["why"]      # the instrument's own summary is in the feedback


def test_a_refused_known_good_is_explained_in_the_feedback(tmp_path):
    """Found in the fixed-point trial: the doc's checks imported a tool file, which the working
    directory does not hold, and the feedback said only that the known-good was refused."""
    sys.path.insert(0, str(ARCH))
    try:
        import architect_tools as t
    finally:
        sys.path.remove(str(ARCH))
    doc = (HERE / "examples" / "docs" / "dupcharge.md").read_text()
    doc = doc.replace("import unittest\n\nfrom charge import", "import unittest\n\nimport charge_tools  # noqa\nfrom charge import", 1)
    got = t.build_system(str(tmp_path / "w"), doc)
    assert not got["ok"]
    assert any("No module named 'charge_tools'" in f for f in got["failed"]), got["failed"]


def test_a_built_tools_module_named_like_the_architects_own_is_its_own(tmp_path):
    """Found in the fixed-point trial: the architect's doc built a system whose tools module is
    also called architect_tools. Judging it must import the built one, and leave this one loaded."""
    sys.path.insert(0, str(ARCH))
    try:
        import architect_tools as t
    finally:
        sys.path.remove(str(ARCH))
    built = tmp_path / "built"
    shutil.copytree(HERE / "examples" / "built" / "dupcharge", built)
    doc = json.loads((built / "project.json").read_text())
    names = {t_["entrypoint"]["ref"].split(":")[0] for t_ in doc["hurm"]["tooluse"]["whitelist"]
             if t_["entrypoint"]["kind"] == "python"}
    mod = next(n for n in names if n.endswith("_built_tools"))
    (built / f"{mod}.py").rename(built / "architect_tools.py")
    text = (built / "project.json").read_text().replace(f"{mod}:", "architect_tools:")
    (built / "project.json").write_text(text)
    before = sys.modules.get("architect_tools")
    with t._Imported(built) as imp:
        assert imp.module("architect_tools").__file__ == str(built / "architect_tools.py")
    assert sys.modules.get("architect_tools") is before


def test_an_example_the_architect_wrote_never_crashes_the_architect(tmp_path):
    """Found in trial (c): an example file in a subdirectory crashed calibration (FileNotFoundError).
    A file in a subdirectory is written; an example that cannot be judged is an A3 failure."""
    sys.path.insert(0, str(ARCH))
    try:
        import architect_tools as t
    finally:
        sys.path.remove(str(ARCH))
    _, out, _ = _run(ARCH / "cases" / "accepted-first-round.json", tmp_path)
    built = out["payload"]["built"]
    known = json.loads((ARCH / "cases" / "accepted-first-round.json").read_text())
    examples = known["replay"]["model-architect"]["architect.criteria"]["examples"]
    nested = {"id": "e9", "criterion": "C2", "expect": "pass", "files": {"outbox/T-1.json": "{}"}}
    got = t.calibrated({"build": {"ok": True, "dir": built}, "plain": {"examples": examples + [nested]}})
    assert got["passed"], got
    outside = {"id": "e9", "criterion": "C2", "expect": "fail", "files": {"../escape.txt": "x"}}
    got = t.calibrated({"build": {"ok": True, "dir": built}, "plain": {"examples": examples + [outside]}})
    assert not got["passed"] and "outside the working directory" in got["why"], got


def test_a4_refuses_an_email_address_anywhere_the_architect_wrote(tmp_path):
    """Found in trials (b) and (c) on Sonnet: the command line gives the model the signed-in
    account's address, and the model proposed it as the owner id. (The address is assembled here,
    so this file holds none.)"""
    sys.path.insert(0, str(ARCH))
    try:
        import architect_tools as t
    finally:
        sys.path.remove(str(ARCH))
    address = "someone" + "@" + "example" + ".org"
    assert t.no_personal_data({"questions": {"questions": [{"ask": "Owner?"}]}, "doc": "- Owner: owner"})["passed"]
    got = t.no_personal_data({"questions": {"questions": [{"default": f"Owner: {address}"}]}})
    assert not got["passed"] and "questions" in got["why"] and address not in got["why"]
    built = tmp_path / "built"
    (built / "seed").mkdir(parents=True)
    (built / "seed" / "notes.md").write_text(f"contact {address}\n")
    got = t.no_personal_data({"build": {"ok": True, "dir": str(built)}})
    assert not got["passed"] and "seed/notes.md" in got["why"]


def _case_file(tmp_path, change):
    c = json.loads((ARCH / "cases" / "refused-then-approved.json").read_text())
    change(c)
    path = tmp_path / "case.json"
    path.write_text(json.dumps(c))
    return path


def test_owner_rejections_do_not_spend_the_architects_own_revisions(tmp_path):
    """Trials (b) and (c): one rejection used one of the two revisions, and the architect had no
    attempt left for its own build failure. Two rejections, then an approval: delivered."""
    def change(c):
        r = c["replay"]["model-architect"]
        r["architect.write"].insert(1, r["architect.write"][1])
        second = dict(r["architect.criteria"][1])
        r["architect.criteria"].insert(1, second)
        c["answers"]["criteria"].insert(0, {"choice": "reject", "note": "say it in plain words"})
    c, out, _ = _run(_case_file(tmp_path, change), tmp_path)
    life = out["lifecycle"]
    assert life["status"] == "delivered", life
    assert [r["route"] for r in life["rounds"]] == ["revise", "revise", "accept"]
    assert [r.get("by_human") for r in life["rounds"][:2]] == [True, True]


def test_the_owner_is_not_asked_to_approve_criteria_for_a_build_that_failed(tmp_path):
    _, out, clients = _run(ARCH / "cases" / "broken-doc-refused.json", tmp_path)
    asked = [json.loads(p.read_text())["point"] for p in sorted((tmp_path / "state" / "human").glob("*.question.json"))]
    assert "criteria" not in asked
    assert "architect.criteria" not in [x["key"] for x in clients["model-architect"].calls]
    assert "not asked" in out["lifecycle"]["rounds"][0]["why"]["A2"]


def test_a_rejection_note_must_be_answered_point_by_point(tmp_path):
    def change(c):
        c["replay"]["model-architect"]["architect.criteria"][1].pop("note_answers")
    _, out, _ = _run(_case_file(tmp_path, change), tmp_path)
    rounds = out["lifecycle"]["rounds"]
    assert rounds[1]["checks"]["A2"] == "fail" and not rounds[1]["by_human"]
    assert "point by point" in rounds[1]["why"]["A2"]


def test_the_approver_comes_from_the_owners_answer_not_from_the_model(tmp_path):
    sys.path.insert(0, str(ARCH))
    try:
        import architect_tools as t
    finally:
        sys.path.remove(str(ARCH))
    doc = "# x: y\n\n## Human\n\n- Owner: owner\n- Criteria approved by: none yet; to approve\n\n## Budget\n"
    assert "Criteria approved by" not in t.with_approver(doc, None)
    got = t.with_approver(doc, {"choice": "approve", "by": "merch-lead"})
    assert got.count("Criteria approved by") == 1 and "- Owner: owner\n- Criteria approved by: merch-lead\n" in got
    _, out, _ = _run(ARCH / "cases" / "refused-then-approved.json", tmp_path)
    built = Path(out["payload"]["built"])
    assumptions = json.loads((built / "assumptions.json").read_text())["assumptions"]
    approval = [a for a in assumptions if a["field"] == "input.criteria (approval)"]
    assert approval and approval[0]["value"] == "owner", approval


def test_a_branch_may_go_to_the_end_of_the_flow():
    doc = execjson.load(ARCH / "project.json")
    built = next(s for s in doc["flow"] if s["id"] == "built")
    assert built["args"]["to"] == "end" and not execjson.check(doc)
    built["args"]["to"] = "questions"
    assert any("not a later step" in p for p in execjson.check(doc))
