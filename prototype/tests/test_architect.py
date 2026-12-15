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
from satec.engine.hurm.human import FileHuman, HumanFrozen, open_questions

HERE = Path(__file__).resolve().parents[1]
ARCH = HERE / "architect"
from satec.evals import case_variables  # noqa: E402
CASES = sorted((ARCH / "cases").glob("*.json"))


def _run(case, tmp_path):
    c = json.loads(case.read_text())
    doc = execjson.load(ARCH / "project.json")
    clients = {n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()}
    out = run(doc, clients=clients, repo=ARCH, state_dir=tmp_path / "state", answers=c["answers"],
              variables={**case_variables(c), "idea": c["idea"], "workdir": str(tmp_path / "work")})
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


# A case that expects a refusal is refused for its own reason, never for another one that came
# with a later rule: each round's failure text, and no answer left unlanded.
REFUSED_FOR = {
    "miscalibrated-refused": [("A3", "a retried request was charged again")] * 2,
    "broken-package-refused": [("A1", "the reply is not a package"),
                               ("A1", "index check: the index: missing key tooluse")],
}


@pytest.mark.parametrize("name", sorted(REFUSED_FOR))
def test_a_refused_case_is_refused_for_its_own_reason(name, tmp_path):
    _, out, _ = _run(ARCH / "cases" / f"{name}.json", tmp_path)
    rounds = out["lifecycle"]["rounds"]
    for r, (check, text) in zip(rounds, REFUSED_FOR[name]):
        assert r["checks"][check] == "fail" and text in json.dumps(r["why"], ensure_ascii=False), r["why"]
    assert len(rounds) >= len(REFUSED_FOR[name])
    assert "answer not landed" not in json.dumps(rounds, ensure_ascii=False)
    if name == "miscalibrated-refused":
        assert all(r["checks"]["A1"] == "pass" for r in rounds)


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
    """Found in the fixed-point trial: the checks imported a tool file, which the working
    directory does not hold, and the feedback said only that the known-good was refused."""
    sys.path.insert(0, str(ARCH))
    try:
        import architect_tools as t
    finally:
        sys.path.remove(str(ARCH))
    from satec.package import pack
    doc = pack(HERE / "examples" / "packages" / "dupcharge", hashes=False)
    doc = doc.replace("import unittest\n\nfrom charge import", "import unittest\n\nimport charge_tools  # noqa\nfrom charge import", 1)
    assert "import charge_tools" in doc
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
    _, out, clients = _run(ARCH / "cases" / "broken-package-refused.json", tmp_path)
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
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    index = {"human": {"authorities": [{"id": "owner"}], "criteria_approved_by": "none yet; to approve", "gates": []}}
    (pkg / "project.json").write_text(json.dumps(index))
    t.with_approver(pkg, None)
    assert json.loads((pkg / "project.json").read_text())["human"]["criteria_approved_by"] is None
    t.with_approver(pkg, {"choice": "approve", "by": "merch-lead"})
    assert json.loads((pkg / "project.json").read_text())["human"]["criteria_approved_by"] == "merch-lead"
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


def _tools():
    sys.path.insert(0, str(ARCH))
    try:
        import architect_tools as t
    finally:
        sys.path.remove(str(ARCH))
    return t


def test_a1_covers_the_index_check(tmp_path):
    """A package whose index has a key the form does not have, or lacks one, is refused before
    anything is built, and every problem is one line of A1's feedback."""
    from satec.package import pack
    t = _tools()
    text = pack(HERE / "examples" / "packages" / "dupcharge", hashes=False)
    bad = text.replace('"interactions": {},', '"interactions": {},\n  "files": [],', 1).replace('"kind": "package"', '"kind": "doc"', 1)
    got = t.build_system(str(tmp_path / "w"), bad)
    assert not got["ok"] and not (tmp_path / "w" / "built").exists()
    assert "index check: the index: unknown key files (it has exactly the keys " in got["failed"][0], got["failed"]
    assert any(f.startswith("index check: kind:") for f in got["failed"]), got["failed"]
    assert t.built_ok({"build": got})["passed"] is False
    missing = text.replace("File: trust/checks.py\n", "File: trust/other.py\n", 1)
    got = t.build_system(str(tmp_path / "w2"), missing)
    assert got["failed"] == ["index check: trust/checks.py is referenced but not in the package"], got["failed"]
    escape = text.replace('"file": "trust/checks.py"', '"file": "../checks.py"', 1)
    got = t.build_system(str(tmp_path / "w3"), escape)
    assert not got["ok"] and any("outside the package" in f for f in got["failed"]), got["failed"]


def test_the_architect_writes_no_hash_and_the_build_checks_them(tmp_path):
    """The reply carries "sha256": ""; build_system fills each from the file as written, so the
    package it leaves is one `satec build` reads on its own, and the approver is the owner's answer."""
    from satec.package import pack, read_package
    t = _tools()
    text = pack(HERE / "examples" / "packages" / "dupcharge", hashes=False)
    assert '"sha256": ""' in text
    got = t.build_system(str(tmp_path / "w"), text, {"choice": "approve", "by": "ops-lead"})
    assert got["ok"], got["failed"]
    doc, problems = read_package(got["doc"])
    assert problems == [] and doc["approval"] == "ops-lead"
    assert "trust/checks.py" in got["files"] and "project.json" in got["files"]


def test_the_owner_sees_who_supplies_each_data_file_at_the_criteria_point(tmp_path):
    _, out, _ = _run(ARCH / "cases" / "accepted-first-round.json", tmp_path)
    q = next(json.loads(p.read_text()) for p in sorted((tmp_path / "state" / "human").glob("*.question.json"))
             if json.loads(p.read_text())["point"] == "criteria")
    shown = json.dumps(q, ensure_ascii=False)
    assert "charge.py: what the system produces. fixer rewrites it in each run" in shown


def test_data_files_say_who_supplies_each_file_and_who_may_change_it(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pkgtext import edit, put, text
    from satec.package import data_files

    def fixed_orders(root, index):           # trial-d, finding 1: the owner's table written as fixed
        src = next(s for s in index["memory"]["sources"] if s["id"] == "orders.csv")
        src["supplied_by"] = "package"
    pkg = put(edit(text("order-reply"), fixed_orders), tmp_path / "order-reply")
    zh = data_files(pkg, "我想要一个按我的订单表回复问题的系统")
    orders = next(line for line in zh if line.startswith("orders.csv"))
    assert "固定在系统里" in orders and "不是你手里的那份" in orders and "行）" in orders
    assert any(line.startswith("policy.md：每次运行由你提供") for line in zh)
    assert any(line.startswith("reply.md：系统的产出。每次运行由 replier 重写") for line in zh)
    en = data_files(pkg, "Answer questions from my order table")
    assert any(line.startswith("orders.csv: fixed in the system") and "not one of yours" in line for line in en)
    assert data_files(pkg, "x") == en                      # deterministic: the same package, the same words
    state = put(text("portfolio-drift"), tmp_path / "portfolio-drift")
    index = json.loads((state / "project.json").read_text())
    kept = [s["id"] for s in index["memory"]["sources"] if s["supplied_by"] == "system"]
    acts = [t["tool"] for t in index["tooluse"]["whitelist"] if t["mode"] == "act"]
    assert kept
    line = next(x for x in data_files(state) if x.startswith(kept[0] + ":"))
    assert "kept by the system from one run to the next" in line
    assert all(a in line for a in acts) if acts else "no tool of the system" in line


# Where each answer landed: notes.md's "Answers", checked by code on every build, and shown to the
# owner at the criteria point beside each answer, those not carried first.

QS = {"questions": [{"id": "q1", "ask": "?", "default": "no ticket number: call no system"},
                    {"id": "q2", "ask": "?", "default": "haiku, low"}]}


def _landed(tmp_path, answers_section, details=None, files=None):
    pkg = tmp_path / "pkg"
    (pkg / "prompts").mkdir(parents=True, exist_ok=True)
    (pkg / "systems" / "x").mkdir(parents=True, exist_ok=True)
    for name, text in {"prompts/front.md": "When the message has no ticket number,\ncall no system.\n",
                       "systems/x/notes.md": "call no system", **(files or {})}.items():
        (pkg / name).write_text(text)
    (pkg / "notes.md").write_text("# x\n\n## Notes\n\n- something\n\n## Answers\n\n" + answers_section + "\n\n## Acts\n\n- q9: none\n")
    return _tools().landings(pkg, QS, details if details is not None else {"choice": "rule"})


def test_each_answer_lands_in_a_file_that_holds_the_words_it_quotes(tmp_path):
    shown, failed = _landed(tmp_path, '- q1 ("no ticket number: call no system"): prompts/front.md: "has no ticket '
                                      'number, call\n  no system"\n'
                                      '- q2 ("haiku, low"): not carried: the form has no smaller model for this')
    assert failed == []
    assert shown == [{"answer": "q2 (default): haiku, low",
                      "landed": ['"haiku, low" → not carried: the form has no smaller model for this']},
                     {"answer": "q1 (default): no ticket number: call no system",
                      "landed": ['"no ticket number: call no system" → prompts/front.md: "has no ticket number, call no system"']}]


@pytest.mark.parametrize("section,why", [
    ('- q1 ("call no system"): prompts/front.md: "write an empty string"', "prompts/front.md does not hold the words it quotes"),
    ('- q1 ("call no system"): systems/x/notes.md: "call no system"', "systems/x/notes.md is not a file of this package"),
    ('- q1 ("call no system"): ../outside.md: "call no system"', "../outside.md is not a file of this package"),
    ('- q1 ("call no system"): prompts/front.md call no system', "its line is neither"),
    ("- q1 (\"call no system\"): not carried", '"not carried" gives no reason'),
    ("", 'notes.md has no line for it under "Answers"'),
])
def test_an_answer_that_landed_nowhere_sends_the_round_back(tmp_path, section, why):
    shown, failed = _landed(tmp_path, section + '\n- q2 ("haiku"): not carried: kept the default model')
    assert len(failed) == 1 and failed[0].startswith(f"answer not landed: q1: {why}")
    assert shown[0]["answer"].startswith("q1 (default): ") and shown[0]["landed"][0].startswith("not landed: ")


def test_an_answer_in_the_person_s_own_words_needs_a_landing_too_and_default_counts_as_taken(tmp_path):
    details = {"choice": "answered", "answers": {"q1": "call refund-desk anyway, with an empty order id", "q2": "默认"}}
    shown, failed = _landed(tmp_path, '- q2 ("haiku, low"): not carried: x', details)
    assert [f[:21] for f in failed] == ["answer not landed: q1"]
    assert shown[0]["answer"] == "q1 (answered): call refund-desk anyway, with an empty order id"
    assert shown[0]["landed"][0].startswith("not landed: notes.md has no line")
    assert shown[1] == {"answer": "q2 (default): haiku, low", "landed": ['"haiku, low" → not carried: x']}


def test_the_answer_is_shown_whole_and_only_the_landing_s_quotation_is_cut(tmp_path):
    details = {"choice": "answered", "answers": {"q1": "word " * 60, "q2": "default"}}
    long = "call no system " * 12
    shown, failed = _landed(tmp_path, f'- q1 ("word word"): prompts/long.md: "{long.strip()}"\n- q2 ("haiku, low"): '
                                      'not carried: x', details,
                            files={"prompts/long.md": long})
    entry = next(e for e in shown if e["answer"].startswith("q1"))
    assert failed == [] and entry["answer"] == "q1 (answered): " + ("word " * 60).strip()
    (landing,) = entry["landed"]
    assert landing.startswith('"word word" → prompts/long.md: "call no system') and landing.endswith('…"')
    assert len(landing) < 140


def test_an_answer_of_several_rules_is_shown_whole_beside_each_of_its_lines(tmp_path):
    """The case that asked for this: a default of four rules, the one about a message with no order
    number last, and one line that lands a different rule. The owner sees the whole default, so the
    rule with no line is in front of them; code checks only that each line holds."""
    rules = ("line 1 of message.txt is the date, from line 2 the customer's own words; a ticket id is T- and the "
             "date and a running number; amounts are in the order's currency; a message with no order number "
             "calls no system")
    qs = {"questions": [{"id": "q1", "ask": "?", "default": rules}]}
    pkg = tmp_path / "pkg"
    (pkg / "prompts").mkdir(parents=True)
    (pkg / "prompts" / "desk.md").write_text("Line 1 is the date. When there is no order id, write an empty string.\n")
    (pkg / "notes.md").write_text('# x\n\n## Answers\n\n- q1 ("line 1 of message.txt is the date"): prompts/desk.md: '
                                  '"Line 1 is the date."\n')
    shown, failed = _tools().landings(pkg, qs, {"choice": "rule"})
    assert failed == []
    date = '"line 1 of message.txt is the date" → prompts/desk.md: "Line 1 is the date."'
    assert shown == [{"answer": "q1 (default): " + rules, "landed": [date]}]
    assert shown[0]["answer"].endswith("a message with no order number calls no system")
    (pkg / "notes.md").write_text('# x\n\n## Answers\n\n- q1 ("line 1 of message.txt is the date"): prompts/desk.md: '
                                  '"Line 1 is the date."\n'
                                  '- q1 ("a message with no order number calls no system"): not carried: the prompt '
                                  'writes an empty string\n')
    shown, failed = _tools().landings(pkg, qs, {"choice": "rule"})
    assert failed == [] and shown[0]["landed"] == [
        date, '"a message with no order number calls no system" → not carried: the prompt writes an empty string"'[:-1]]


def test_the_owner_reads_each_answer_beside_its_landing_first_at_the_criteria_point(tmp_path):
    """calls-two-systems: the default the person took (grants of 6 and 8) is not what the package
    holds (9 and 15); notes.md says so, and the criteria question shows it before anything else."""
    _run(ARCH / "cases" / "calls-two-systems.json", tmp_path)
    q = next(json.loads(p.read_text()) for p in sorted((tmp_path / "state" / "human").glob("*.question.json"))
             if json.loads(p.read_text())["point"] == "criteria")["question"]
    assert next(iter(q)) == "answers"
    assert q["answers"] == [{"answer": "q1 (default): refund-desk 6 次，order-reply 8 次", "landed": [
        '"refund-desk 6 次，order-reply 8 次" → not carried: a grant below one full run of a called system stops it '
        "before it finishes, and the build refuses it; refund-desk gets 9 (3 × 3) and order-reply 15 (3 × (2 + 3)) in project.json"]}]


def test_every_write_round_is_checked_not_only_the_first(tmp_path):
    """refused-then-approved: the second write drops its "Answers" section; that round goes back
    with the failure (A1), though the first round's landings were fine."""
    def change(c):
        w = c["replay"]["model-architect"]["architect.write"]
        w[1] = w[1].replace("## Answers", "## Elsewhere")
    _, out, _ = _run(_case_file(tmp_path, change), tmp_path)
    rounds = out["lifecycle"]["rounds"]
    assert rounds[0]["by_human"] and rounds[1]["checks"]["A1"] == "fail"
    assert "answer not landed: q1" in rounds[1]["why"]["A1"]


def test_a_landing_line_quotes_the_answer_s_words_beside_the_file_s_so_a_line_under_the_wrong_question_shows(tmp_path):
    """Seen twice in live builds: a line under q1 cited q3's sentence and q3 cited q1's. The file
    held the words both times, so code passed. With the answer's own words beside the file's, the
    owner reads both quotes side by side, and so does the model as it writes them."""
    qs = {"questions": [{"id": "q1", "ask": "?", "default": "approval goes to the owner"},
                        {"id": "q3", "ask": "?", "default": "orders come from orders.csv"}]}
    pkg = tmp_path / "pkg"
    (pkg / "prompts").mkdir(parents=True)
    (pkg / "prompts" / "desk.md").write_text("Its one authority is owner. Read orders.csv for the order.\n")
    (pkg / "notes.md").write_text('# x\n\n## Answers\n\n'
                                  '- q1 ("approval goes to the owner"): prompts/desk.md: "Read orders.csv for the order."\n'
                                  '- q3 ("orders come from orders.csv"): prompts/desk.md: "Its one authority is owner."\n')
    shown, failed = _tools().landings(pkg, qs, {"choice": "rule"})
    assert failed == []                                  # no code check of the pairing, as agreed
    by = {e["answer"].split(" ", 1)[0]: e["landed"] for e in shown}
    assert by["q1"] == ['"approval goes to the owner" → prompts/desk.md: "Read orders.csv for the order."']
    assert by["q3"] == ['"orders come from orders.csv" → prompts/desk.md: "Its one authority is owner."']


def test_a_landing_s_first_quote_is_words_of_that_question_s_answer_or_of_its_default(tmp_path):
    """Seen in a live build: for questions taken as default the model quoted the word "default",
    which pairs nothing, and q1's line carried q3's rule. The first quote is checked against the
    question's own answer, or its default text when the default was taken."""
    qs = {"questions": [{"id": "q1", "ask": "which owner id?", "default": "the owner id is duty-lead"},
                        {"id": "q3", "ask": "handoff.md?", "default": "one line: 无需人工处理, nothing else"}]}
    pkg = tmp_path / "pkg"
    (pkg / "prompts").mkdir(parents=True)
    (pkg / "prompts" / "writer.md").write_text("只写一行「无需交接」，别的什么都不写。owner: duty-lead\n")

    def landed(section, details=None):
        (pkg / "notes.md").write_text("# x\n\n## Answers\n\n" + section + "\n")
        return _tools().landings(pkg, qs, details or {"choice": "rule"})
    _, failed = landed('- q1 ("default"): prompts/writer.md: "只写一行「无需交接」"\n'
                       '- q3 ("one line: 无需人工处理"): prompts/writer.md: "只写一行「无需交接」"')
    assert failed == [f"answer not landed: q1: its first quote is not words of q1's default: default. {failed[0].split('. ', 1)[1]}"]
    _, failed = landed('- q1 ("the owner id is duty-lead"): prompts/writer.md: "owner: duty-lead"\n'
                       '- q3 ("one line: … nothing else"): prompts/writer.md: "只写一行「无需交接」"')
    assert failed == []                                   # a quote cut with … : each piece is the answer's
    _, failed = landed('- q1 ("the owner id is duty-lead"): prompts/writer.md: "owner: duty-lead"\n'
                       '- q3 ("one line: 无需人工处理"): prompts/writer.md: "只写一行「无需交接」"',
                       {"choice": "answered", "answers": {"q1": "default", "q3": "two lines, the second empty"}})
    assert [f.split(". ", 1)[0] for f in failed] == [
        "answer not landed: q3: its first quote is not words of q3's answer: one line: 无需人工处理"]


def test_a_question_whose_lines_quote_no_words_of_its_answer_is_refused(tmp_path):
    """The bare form is still read, so an old notes.md parses; but a model whose paired line was
    refused cannot drop the first quote and pass: each question needs a line that carries it."""
    shown, failed = _landed(tmp_path, '- q1: prompts/front.md: "has no ticket number, call\n  no system"\n'
                                      '- q2 ("haiku, low"): not carried: x')
    assert [f.split(". ", 1)[0] for f in failed] == [
        'answer not landed: q1: its lines quote no words of the answer; each carries them first, ("…")']
    q1 = next(e for e in shown if e["answer"].startswith("q1"))
    assert q1["landed"][1] == 'prompts/front.md: "has no ticket number, call no system"'   # still shown, read as before


def test_a_default_taken_is_resolved_by_code_to_its_own_text():
    qs = {"questions": [{"id": "q1", "ask": "Charge again?", "default": "no: the first charge is returned"},
                        {"id": "q2", "ask": "Model?", "default": "claude-haiku-5-5, effort low"}]}
    got = _tools().resolve_answers(qs, {"choice": "answered", "answers": {"q1": "no, return it", "q2": " 默认。"}})
    assert got == [{"id": "q1", "ask": "Charge again?", "default": "no: the first charge is returned",
                    "taken": False, "answer": "no, return it"},
                   {"id": "q2", "ask": "Model?", "default": "claude-haiku-5-5, effort low",
                    "taken": True, "answer": "claude-haiku-5-5, effort low"}]
    rule = _tools().resolve_answers(qs, {"choice": "rule"})               # no answer in time: every default
    assert [(r["taken"], r["answer"]) for r in rule] == [(True, "no: the first charge is returned"),
                                                         (True, "claude-haiku-5-5, effort low")]


def test_every_write_round_and_the_criteria_step_see_each_question_and_the_default_s_own_text(tmp_path):
    """Seen in a live build: the write step was given the answers ("default") but not the questions,
    so the model could not quote a default it never saw, in the first round or the second. The
    table the steps read is the one the landing check compares with."""
    _, out, clients = _run(ARCH / "cases" / "refused-then-approved.json", tmp_path)
    calls = clients["model-architect"].calls
    writes = [x["prompt"] for x in calls if x["key"] == "architect.write"]
    criteria = [x["prompt"] for x in calls if x["key"] == "architect.criteria"]
    assert len(writes) == 2 and criteria
    for prompt in writes + criteria:
        assert '"ask":' in prompt and '"default": "claude-haiku-5-5, effort low"' in prompt
        assert '"taken": true' in prompt and '"answer": "claude-haiku-5-5, effort low"' in prompt
        assert '"answer": "no"' in prompt                                 # the person's own words, as given


def test_a_section_is_read_from_its_heading_not_from_prose_above_that_mentions_it(tmp_path):
    """Seen in a live build: a sentence above `## Answers` mentioned Answers, the section read was
    that one line, and every answer was refused as not landed. Departures is read the same way."""
    qs = {"questions": [{"id": "q1", "ask": "which owner id?", "default": "the owner id is duty-lead",
                         "sets": {"budget": {"calls_per_run": 20}}}]}
    pkg = tmp_path / "pkg"
    (pkg / "prompts").mkdir(parents=True)
    (pkg / "prompts" / "writer.md").write_text("owner: duty-lead\n")
    (pkg / "notes.md").write_text(
        "# x\n\n## Assumptions\n\nQuoted verbatim, so the Answers and Departures below can be found in the files.\n\n"
        "## Answers\n\n- q1 (\"the owner id is duty-lead\"): prompts/writer.md: \"owner: duty-lead\"\n\n"
        "## Departures\n\n- calls_per_run: 24, the owner's reply needs four more\n")
    t = _tools()
    shown, failed = t.landings(pkg, qs, {"choice": "rule"})
    assert failed == [] and shown
    assert t._departures_section((pkg / "notes.md").read_text()).splitlines() == [
        "## Departures", "", "- calls_per_run: 24, the owner's reply needs four more"]


def test_a_json_value_is_quoted_as_it_stands_and_an_escaped_quote_mark_is_read_as_one(tmp_path):
    """Seen in a live build: the model quoted a JSON value with its quote marks escaped (\\"), which
    the file does not hold, and every such landing was refused."""
    qs = {"questions": [{"id": "q4", "ask": "how many calls a run?", "default": "at most 30 model calls a run"}]}
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "project.json").write_text(json.dumps(
        {"input": {"budget": {"lines": [{"scope": "model_calls_per_run", "hard_cap": 30}]}}}, indent=2) + "\n")

    def landed(words):
        (pkg / "notes.md").write_text(f'# x\n\n## Answers\n\n- q4 ("at most 30 model calls"): project.json: "{words}"\n')
        return _tools().landings(pkg, qs, {"choice": "rule"})[1]
    assert landed('"scope": "model_calls_per_run", "hard_cap": 30') == []           # as it stands in the file
    assert landed('\\"scope\\": \\"model_calls_per_run\\", \\"hard_cap\\": 30') == []   # escaped: read as quote marks
    assert [f.split(". ", 1)[0] for f in landed('"scope": "model_calls_per_run", "hard_cap": 31')] == [
        'answer not landed: q4: project.json does not hold the words it quotes: "scope": "model_calls_per_run", '
        '"hard_cap": 31']
