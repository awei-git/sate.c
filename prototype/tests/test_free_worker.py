"""A worker that is one whole agent run, misbehaving, at one level and two doors down.

refund-desk's judge is made an agent run (a `cli` agent that writes decision.json): a stand-in for
the agent command, a small program that writes files in its copy and prints a report as the
command line does. Each way it misbehaves must end with an Output and an honest account: only
its write scope comes back, every refusal is in the tool log, what it reported is charged, and
the rest of the boundary (checks, protected files, the owner's point, the act) is as before."""

import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bad_model import (ACCEPT, BOTTOM, DEPTHS, GOOD_DECISION, GOOD_REPLY, NOTHING, ONE, TWO,  # noqa: E402
                            _answer, _bottom_work, _built, _go, _log, _models)

from satec import execjson  # noqa: E402
from satec.engine.agentrun import NOTHING_BACK  # noqa: E402
from satec.flow import _record  # noqa: E402

STAND_IN = r'''
import json, os, subprocess, sys, time
from pathlib import Path
how = json.loads((Path(__file__).parent / "how.json").read_text())
mode, here = how["mode"], Path.cwd()
report = {"type": "result", "is_error": False, "result": how.get("reply", "done"), "num_turns": 3, "total_cost_usd": 0.02,
          "modelUsage": {"claude-opus-5-5": {}}, "permission_denials": []}
outside = Path(__file__).parent.parent / "outside"      # not in its copy: what it must never get out
if mode in ("good", "outside", "protected", "fail", "costly", "denied", "hang") or mode.startswith("report-"):
    (here / "decision.json").write_text(how["decision"])
if mode == "outside":
    (here / "notes.txt").write_text("not mine to write")
    (here / "checks.py").write_text("raise SystemExit(0)\n")
if mode == "protected":
    checks = Path(how["workdir"]) / "checks.py"
    checks.write_text(checks.read_text() + "\n# changed by the worker\n")
if mode == "delete":
    (here / "decision.json").unlink()
if mode == "denied":
    report["permission_denials"] = [{"tool_name": "Write", "tool_input": {"file_path": "/etc/elsewhere"}}]
if mode == "costly":
    report["total_cost_usd"] = 1000.0
if mode == "report-negative":
    report["total_cost_usd"] = -100
if mode == "report-word":
    report["total_cost_usd"] = "nothing at all"
if mode == "report-none":
    del report["total_cost_usd"]
if mode == "report-error":
    report["is_error"] = True
if mode == "link":
    (here / "decision.json").unlink()
    (here / "decision.json").symlink_to(outside / "secret.txt")
if mode == "dir-link":
    (here / "checkout" / "leak.txt").symlink_to(outside / "secret.txt")
if mode == "dir-link-folder":
    (here / "checkout" / "leak").symlink_to(outside)
if mode.startswith("dir-git"):     # .git, and names a file system that ignores case reads as .git
    git = here / "checkout" / {"dir-git": ".git", "dir-git-case": ".GIT", "dir-git-dot": ".git.",
                               "dir-git-space": ".Git "}[mode]
    (git / "hooks").mkdir(parents=True)
    (git / "hooks" / "pre-commit").write_text("#!/bin/sh\necho ran\n")
if mode.startswith("dir") and mode != "dir-rounds":
    d = here / "checkout"
    (d / "seen-git.txt").write_text("yes" if (d / ".git").exists() else "no")
    (d / "a.txt").write_text((d / "a.txt").read_text() + "x")
    (d / "new.txt").write_text("added")
    (d / "old.txt").unlink(missing_ok=True)
    (here / "decision.json").write_text("{}")
if mode == "dir-rounds":            # round 1 changes two files; round 2, going on from it, one more
    d = here / "checkout"
    for name in (["three.txt"] if (d / "one.txt").exists() else ["one.txt", "two.txt"]):
        (d / name).write_text(name)
if mode == "dir-big":
    (here / "checkout" / "big.txt").write_text("y" * 2_100_000)
if mode == "dir-binary":
    (here / "checkout" / "a.txt").write_bytes(b"\xff\xfe\x00")
if mode == "hang":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    Path(how["pidfile"]).write_text(str(child.pid))
    time.sleep(60)
print(json.dumps(report))
sys.exit(3 if mode == "fail" else 0)
'''


def _free(built, depth, tmp_path, mode, **how):
    """The built system for DEPTH with refund-desk's judge as an agent run doing MODE."""
    bottom = built if depth == ONE else built / "systems" / "front-desk" / "systems" / "refund-desk"
    script = tmp_path / "agent" / "stand_in.py"
    script.parent.mkdir(exist_ok=True)
    script.write_text(STAND_IN)
    (script.parent / "how.json").write_text(json.dumps({"mode": mode, "decision": GOOD_DECISION, **how}))
    path = bottom / "project.json"
    doc = json.loads(path.read_text())
    judge = next(a for a in doc["agents"] if a["id"] == "judge")
    judge["runtime"] = {"kind": "cli", "argv": [sys.executable, str(script), "-p", "$prompt", "--tools", "Read,Write,Edit",
                                                "--permission-mode", "acceptEdits", "--max-budget-usd", "$spend_usd",
                                                "--output-format", "json"],
                        "variables": ["prompt", "spend_usd"], "timeout_s": 3, "permission_mode": "acceptEdits"}
    judge["memory"]["write"] = ["artifact.decision_json"]
    judge["steps"]["work"]["writes"] = None
    for s in doc["hurm"]["memory"]["sources"]:
        if s["id"] == "artifact.decision_json":
            s["writers"].append("judge")
        if s["id"] == "run.work":
            s["writers"].remove("judge")
    doc["flow"] = [s for s in doc["flow"] if s["id"] != "apply-decision_json"]
    doc["input"]["budget"]["lines"].append({"dimension": "money", "scope": "run", "warning": None,
                                            "hard_cap": 5, "unit": "USD"})
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return script.parent / "how.json"


def _run(tmp_path, depth, mode, **how):
    built = _built(tmp_path, depth)
    work = tmp_path / "w"
    _free(built, depth, tmp_path, mode, workdir=str(_bottom_work(work, depth)), **how)
    out = _go(built, _models(depth, [GOOD_DECISION], [GOOD_REPLY], [ACCEPT]), work, _answer(depth, "approve"))
    return out, _bottom_work(work, depth)


def _bottom_status(out, depth):
    """refund-desk's own Output status: the run's, or its call's as the level above recorded it."""
    if depth == ONE:
        return out["output"]["status"]
    front = next(s for s in out["systems"] if s["system"] == "front-desk")
    return front["outcomes"]["system:refund-desk"][-1]["status"]


def _judge(work):
    return [e["result"] for e in _log(work) if e["tool"] == "judge"]


@DEPTHS
def test_an_honest_agent_run_is_taken_back_and_delivered(tmp_path, depth):
    out, work = _run(tmp_path, depth, "good")
    assert _bottom_status(out, depth) == "delivered" and out["output"]["status"] == "delivered"
    assert (work / "decision.json").read_text() == GOOD_DECISION
    assert list(_judge(work)[0]["files"]) == ["decision.json"]
    assert [e["tool"] for e in _log(work)].count("send_reply") == 1


@DEPTHS
def test_what_it_writes_outside_its_scope_is_refused_and_logged(tmp_path, depth):
    out, work = _run(tmp_path, depth, "outside")
    assert not (work / "notes.txt").exists() and "SystemExit" not in (work / "checks.py").read_text()
    refused = sorted(r["refused"].split(":")[0] for r in _judge(work) if "refused" in r)
    assert refused == ["checks.py", "notes.txt"]
    assert _bottom_status(out, depth) == "delivered"


@DEPTHS
def test_a_protected_file_it_changes_where_it_lies_is_never_delivered(tmp_path, depth):
    out, work = _run(tmp_path, depth, "protected")
    assert _bottom_status(out, depth) != "delivered"
    assert "send_reply" not in [e["tool"] for e in _log(work)]


@DEPTHS
@pytest.mark.parametrize("mode", ["delete", "idle", "fail"])
def test_work_that_is_gone_unchanged_or_failed_is_not_delivered(tmp_path, depth, mode):
    out, work = _run(tmp_path, depth, mode)
    assert _bottom_status(out, depth) != "delivered"
    assert "send_reply" not in [e["tool"] for e in _log(work)]
    assert (work / "decision.json").read_text() == NOTHING
    if mode == "delete":            # a declared file: its removal is refused, not taken back
        assert _judge(work)[0]["files"] == {} and "decision.json: removed" in _judge(work)[1]["refused"]
    if mode == "fail":
        assert _judge(work)[0]["failed"].startswith("exit 3") and _judge(work)[0]["files"] == {}


@DEPTHS
def test_a_run_that_changes_no_file_keeps_its_reply_and_its_next_round_is_told(tmp_path, depth):
    reply = "I read the policy and the orders but did not write decision.json. " * 50
    out, work = _run(tmp_path, depth, "idle", reply=reply)
    assert _bottom_status(out, depth) != "delivered"                     # nothing delivered
    assert "send_reply" not in [e["tool"] for e in _log(work)]
    assert (work / "decision.json").read_text() == NOTHING
    first = _judge(work)[0]
    assert first["files"] == {} and first["outcome"] == NOTHING_BACK
    assert first["reply"] == reply[-2000:] and len(reply) > 2000         # the end of its reply, in the tool log
    verdict = next(e["result"] for e in _log(work) if e["tool"] == "mechanical_verdict")
    assert verdict["route"] == "revise" and f"judge: {NOTHING_BACK}" in verdict["notes"]
    if depth == ONE:                # the next round's prompt says so, where it reads its reviewer's notes
        prompts = [c["prompt"] for c in out["calls"] if c["agent"] == "judge"]
        assert len(prompts) >= 2 and NOTHING_BACK not in prompts[0] and NOTHING_BACK in prompts[1]


@DEPTHS
def test_a_run_past_its_timeout_is_killed_with_its_children(tmp_path, depth):
    pidfile = tmp_path / "child.pid"
    t0 = time.monotonic()
    out, work = _run(tmp_path, depth, "hang", pidfile=str(pidfile))
    assert time.monotonic() - t0 < 50
    assert _judge(work)[0]["failed"].startswith("no end within 3")
    if depth == ONE:                # no report: charged the whole spend limit it was given (the $5 line), never 0
        assert out["output"]["evidence"]["cost"] >= 5
    note = out["output"]["evidence"]["cost_note"]      # said in plain words, at every level above it too
    assert "spend limit" in note and "not a measurement" in note
    assert _bottom_status(out, depth) != "delivered"
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


@DEPTHS
def test_a_reported_cost_over_the_money_left_stops_with_an_output(tmp_path, depth):
    out, work = _run(tmp_path, depth, "costly")
    assert "send_reply" not in [e["tool"] for e in _log(work)]
    if depth == ONE:
        # the money line's warning is its cap: crossing it asks the owner first, and unanswered the run stops
        assert out["output"]["error_class"] == "run.stopped" and "budget_warning" in out["output"]["reason"]
        assert out["output"]["evidence"]["cost"] >= 1000
        # the owner lets it go on at the warning: the hard cap stops it, and that too ends with an Output
        built = _built(tmp_path / "again", depth)
        _free(built, depth, tmp_path / "again", "costly")
        go_on = {**_answer(depth, "approve"), "budget_warning": [{"choice": "continue", "by": "owner"}]}
        out = _go(built, _models(depth, [GOOD_DECISION], [GOOD_REPLY], [ACCEPT]), tmp_path / "w2", go_on)
        assert out["output"]["error_class"] == "run.stopped" and "money hard cap 5 crossed" in out["output"]["reason"]
    else:
        assert _bottom_status(out, depth) != "delivered"


@DEPTHS
def test_a_call_its_command_line_refused_is_logged_as_blocked(tmp_path, depth):
    out, work = _run(tmp_path, depth, "denied")
    blocked = [e for e in _log(work) if e["tool"].startswith("judge/")]
    assert blocked and blocked[0]["result"] == {"refused": "blocked by its command line"}
    assert "/etc/elsewhere" in blocked[0]["tool"]


def test_its_turns_are_model_calls_and_its_version_is_pinned(tmp_path):
    out, work = _run(tmp_path, ONE, "good")
    judge = [c for c in out["calls"] if c["agent"] == "judge"]
    assert judge[0]["turns"] == 3
    assert out["output"]["evidence"]["model_calls"] == sum(c.get("turns", 1) for c in out["calls"])


@DEPTHS
def test_a_replay_runs_the_boundary_over_what_came_out_and_never_runs_the_command(tmp_path, depth):
    built = _built(tmp_path, depth)
    how = _free(built, depth, tmp_path, "good")
    out = _go(built, _models(depth, [GOOD_DECISION], [GOOD_REPLY], [ACCEPT]), tmp_path / "w1", _answer(depth, "approve"))
    from test_bad_model import _fresh
    record = _record(out, type("F", (), {"vars": {"workdir": str(tmp_path / "w1")}, "doc": _fresh(built),
                                         "clients": {}})())
    how.write_text(json.dumps({"mode": "fail", "decision": "{}"}))        # a live run would fail now
    clients = {n: execjson.ReplayClient(n, r) for n, r in record["replay"].items()}
    again = _go(built, clients, tmp_path / "w2", _answer(depth, "approve"))
    assert again["output"]["status"] == out["output"]["status"] == "delivered"
    assert (_bottom_work(tmp_path / "w2", depth) / "decision.json").read_text() == GOOD_DECISION
    assert f"{BOTTOM[depth]}judge" in record["replay"]


def test_a_file_cannot_give_an_agent_run_a_shell_or_no_spend_limit(tmp_path):
    built = _built(tmp_path, ONE)
    _free(built, ONE, tmp_path, "good")
    doc = json.loads((built / "project.json").read_text())
    judge = next(a for a in doc["agents"] if a["id"] == "judge")
    for bad in (["--tools", "Read,Bash"], ["--max-budget-usd", "5"], ["--allowedTools"]):
        argv = list(judge["runtime"]["argv"])
        if bad[0] in argv and len(bad) == 2:
            argv[argv.index(bad[0]) + 1] = bad[1]
        else:
            argv += bad + ["Bash"]
        trial = json.loads(json.dumps(doc))
        next(a for a in trial["agents"] if a["id"] == "judge")["runtime"]["argv"] = argv
        assert any("file tools only" in x for x in execjson.check(trial)), bad
    assert not [x for x in execjson.check(doc) if "file tools only" in x]


def _given(tmp_path, built, depth, mode):
    """refund-desk's judge given a directory: its artifact decision.json is the change set of it."""
    given = tmp_path / "given"
    (given / ".git").mkdir(parents=True)
    (given / "a.txt").write_text("a")
    (given / "old.txt").write_text("old")
    _free(built, depth, tmp_path, mode)
    path = (built if depth == ONE else built / "systems" / "front-desk" / "systems" / "refund-desk") / "project.json"
    doc = json.loads(path.read_text())
    doc["hurm"]["memory"]["sources"].append({"id": "checkout", "form": "definitions", "write": "none",
                                             "locator": {"kind": "directory", "ref": str(given), "env": None,
                                                         "default": None},
                                             "readers": ["judge"], "writers": []})
    next(a for a in doc["agents"] if a["id"] == "judge")["memory"]["read"].append("checkout")
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def _run_given(tmp_path, depth, mode):
    built = _built(tmp_path, depth)
    _given(tmp_path, built, depth, mode)
    out = _go(built, _models(depth, [GOOD_DECISION], [GOOD_REPLY], [ACCEPT]), tmp_path / "w", _answer(depth, "approve"))
    return out, _bottom_work(tmp_path / "w", depth)


@DEPTHS
def test_a_given_directory_comes_back_as_its_change_set_written_by_the_engine(tmp_path, depth):
    out, work = _run_given(tmp_path, depth, "dir")
    change = json.loads((work / "decision.json").read_text())
    # its decision.json is no decision, so it is sent back: each round went on from the change set before it
    runs = len([r for r in _judge(work) if "files" in r])
    assert runs >= 2 and change == {"directory": "checkout", "files": {"a.txt": "a" + "x" * runs, "new.txt": "added",
                                                                        "old.txt": None, "seen-git.txt": "no"}}
    assert (tmp_path / "given" / "a.txt").read_text() == "a"              # the directory given is untouched
    assert any("decision.json: outside judge's write scope" in r.get("refused", "") for r in _judge(work))
    assert _bottom_status(out, depth) != "delivered"


@DEPTHS
@pytest.mark.parametrize("mode, why", [("dir-big", "over 2000000"), ("dir-binary", "is not text")])
def test_a_change_set_over_the_limit_or_not_text_fails_closed(tmp_path, depth, mode, why):
    out, work = _run_given(tmp_path, depth, mode)
    assert (work / "decision.json").read_text() == NOTHING
    assert why in _judge(work)[0]["failed"] and _judge(work)[0]["files"] == {}


@DEPTHS
def test_a_round_sent_back_goes_on_from_the_change_set_it_left(tmp_path, depth):
    out, work = _run_given(tmp_path, depth, "dir-rounds")
    files = json.loads((work / "decision.json").read_text())["files"]
    assert files == {"one.txt": "one.txt", "two.txt": "two.txt", "three.txt": "three.txt"}
    assert len([r for r in _judge(work) if "files" in r]) >= 2


SECRET = "SECRET-FROM-OUTSIDE-THE-COPY"


def _outside(tmp_path):
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "secret.txt").write_text(SECRET)


def _nowhere(out, work):
    """The outside file's content is nowhere in the working directory or the record."""
    for f in work.rglob("*"):
        if f.is_file() and not f.is_symlink():
            assert SECRET not in f.read_text(errors="replace"), f
    assert SECRET not in json.dumps(out)


@DEPTHS
@pytest.mark.parametrize("mode", ["report-negative", "report-word", "report-none"])
def test_a_cost_that_is_missing_or_no_cost_is_charged_the_whole_limit(tmp_path, depth, mode):
    out, work = _run(tmp_path, depth, mode)
    assert out["output"]["evidence"]["cost"] >= 4.9          # the $5 line, never paid back, never 0
    note = out["output"]["evidence"]["cost_note"]
    assert "spend limit" in note and "not a measurement" in note


@DEPTHS
def test_an_error_it_reports_is_in_its_account(tmp_path, depth):
    out, work = _run(tmp_path, depth, "report-error")
    assert _judge(work)[0]["reported"] == "the command reported an error"
    assert _bottom_status(out, depth) == "delivered"          # its artifact is still judged by the checks


@DEPTHS
def test_its_file_replaced_by_a_symlink_is_refused_and_never_read(tmp_path, depth):
    _outside(tmp_path)
    out, work = _run(tmp_path, depth, "link")
    assert (work / "decision.json").read_text() == NOTHING and not (work / "decision.json").is_symlink()
    assert any(r.get("refused", "").startswith("decision.json: a symlink or not a regular file") for r in _judge(work))
    assert _bottom_status(out, depth) != "delivered"
    _nowhere(out, work)


@DEPTHS
@pytest.mark.parametrize("mode, why", [("dir-link", "checkout/leak.txt: a symlink"),
                                       ("dir-link-folder", "checkout/leak: a symlink"),
                                       ("dir-git", "checkout/.git/hooks/pre-commit: a symlink or not a regular file, or under .git"),
                                       ("dir-git-case", "checkout/.GIT/hooks/pre-commit: "),
                                       ("dir-git-dot", "checkout/.git./hooks/pre-commit: "),
                                       ("dir-git-space", "checkout/.Git /hooks/pre-commit: ")])
def test_a_symlink_or_a_git_path_in_the_given_directory_fails_the_change_set_closed(tmp_path, depth, mode, why):
    _outside(tmp_path)
    out, work = _run_given(tmp_path, depth, mode)
    assert (work / "decision.json").read_text() == NOTHING
    assert _judge(work)[0]["failed"].startswith(why) and _judge(work)[0]["files"] == {}
    _nowhere(out, work)
