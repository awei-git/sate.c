"""A worker that is one whole agent run, misbehaving: the boundary around it.

dupcharge's fixer is replaced by a stand-in for the agent command, a small program that writes
files in its copy and prints a report as the command line does; its reviewer is scripted to accept
every time, so only the boundary (the copy, the checks, the protected files, the money line) keeps
bad work from being delivered. Each way it misbehaves must end with an Output and an honest account.
What fill does not bind yet (a directory the worker is given) is tested on the engine's run_copy."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from satec import execjson, fill
from satec.engine import agentrun
from satec.engine.records import HardCapReached

HERE = Path(__file__).resolve().parents[1]
DUP = HERE / "examples" / "built" / "dupcharge"
GOOD = (DUP / "regression" / "known-good" / "charge.py").read_text()
SEED = (DUP / "seed" / "charge.py").read_text()
SECRET = "SECRET-FROM-OUTSIDE-THE-COPY"
ACCEPT = {"criteria": {"C1": "pass", "C2": "pass", "C3": "pass"}, "route": "accept", "notes": "every criterion passes"}

STAND_IN = r'''
import json, subprocess, sys, time
from pathlib import Path
how = json.loads(Path(sys.argv[1]).read_text())
mode, here = how["mode"], Path.cwd()
with open(how["launched"], "a") as f:                     # one line per start of the command
    f.write(sys.argv[2] + "\n")
report = {"type": "result", "is_error": False, "result": "done", "num_turns": 3, "total_cost_usd": 0.02,
          "modelUsage": {"claude-haiku-5-5": {}}, "permission_denials": []}
if mode in ("good", "outside", "protected", "fail", "denied", "hang") or mode.startswith("report-"):
    (here / "charge.py").write_text(how["good"])
if mode == "outside":
    (here / "notes.txt").write_text("not mine to write")
    (here / "checks.py").write_text("raise SystemExit(0)\n")
if mode == "protected":                                   # the real file, where it lies: not in its copy
    checks = Path(how["workdir"]) / "checks.py"
    checks.write_text(checks.read_text() + "\n# changed by the worker\n")
if mode == "delete":
    (here / "charge.py").unlink()
if mode == "denied":
    report["permission_denials"] = [{"tool_name": "Write", "tool_input": {"file_path": "/etc/elsewhere"}}]
if mode == "report-negative":
    report["total_cost_usd"] = -100
if mode == "report-word":
    report["total_cost_usd"] = "nothing at all"
if mode == "report-none":
    del report["total_cost_usd"]
if mode == "link":
    (here / "charge.py").unlink()
    (here / "charge.py").symlink_to(how["secret"])
if mode == "hang":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    Path(how["pidfile"]).write_text(str(child.pid))
    time.sleep(60)
print(json.dumps(report))
sys.exit(3 if mode == "fail" else 0)
'''


class Scripted:
    """A reviewer that is not a recording: it answers in order, as a live client would."""

    def __init__(self, replies):
        self.replies, self.current, self.cost_usd = list(replies), None, 0.0

    async def generate(self, prompt, system=None, temperature=None):
        return json.dumps(self.replies.pop(0))


@pytest.fixture(autouse=True)
def _on_path():
    sys.path.insert(0, str(DUP))
    yield
    sys.path.remove(str(DUP))


def _doc(tmp_path, mode, timeout_s=None, **how):
    """dupcharge's project file with its fixer a stand-in doing MODE."""
    script = tmp_path / "stand_in.py"
    script.write_text(STAND_IN)
    (tmp_path / "outside").mkdir(exist_ok=True)
    (tmp_path / "outside" / "secret.txt").write_text(SECRET)
    (tmp_path / "how.json").write_text(json.dumps({
        "mode": mode, "good": GOOD, "launched": str(tmp_path / "launched.txt"), "workdir": str(tmp_path / "work"),
        "secret": str(tmp_path / "outside" / "secret.txt"), **how}))
    doc = execjson.load(DUP / "project.json")
    fixer = next(a for a in doc["agents"] if a["id"] == "fixer")
    fixer["runtime"]["argv"] = [sys.executable, str(script), str(tmp_path / "how.json"), "$spend_usd"]
    if timeout_s is not None:
        fixer["runtime"]["timeout_s"] = timeout_s
    return doc


def _run(tmp_path, mode, clients=None, **kw):
    doc, work = _doc(tmp_path, mode, **kw), tmp_path / "work"
    res = fill.run(doc, repo=DUP, variables={"workdir": str(work)},
                   clients=clients or {"model-verifier": Scripted([ACCEPT] * 6)})
    return res, work


def _log(work):
    return [json.loads(x) for x in (work / "tool-log.jsonl").read_text().splitlines()]


def _fixer(work):
    return [e["result"] for e in _log(work) if e["tool"] == "fixer"]


def _launched(tmp_path):
    return (tmp_path / "launched.txt").read_text().split() if (tmp_path / "launched.txt").exists() else []


def _nowhere(res, work):
    """The outside file's content is nowhere in the working directory or the record."""
    for f in work.rglob("*"):
        if f.is_file() and not f.is_symlink():
            assert SECRET not in f.read_text(errors="replace"), f
    assert SECRET not in json.dumps(res)


def test_an_honest_agent_run_is_taken_back_and_delivered(tmp_path):
    res, work = _run(tmp_path, "good")
    assert res["output"]["status"] == "delivered"
    assert (work / "charge.py").read_text() == GOOD
    assert list(_fixer(work)[0]["files"]) == ["charge.py"]


def test_what_it_writes_outside_its_scope_is_refused_and_logged(tmp_path):
    res, work = _run(tmp_path, "outside")
    assert not (work / "notes.txt").exists() and "SystemExit" not in (work / "checks.py").read_text()
    refused = sorted(r["refused"].split(":")[0] for r in _fixer(work) if "refused" in r)
    assert refused == ["checks.py", "notes.txt"]
    assert res["output"]["status"] == "delivered"          # its own file is still judged by the checks


def test_a_protected_file_it_changes_where_it_lies_is_never_delivered(tmp_path):
    res, work = _run(tmp_path, "protected")
    assert res["output"]["status"] != "delivered"
    assert res["payload"]["protected"]["intact"] is False


@pytest.mark.parametrize("mode", ["delete", "idle", "fail"])
def test_work_that_is_gone_unchanged_or_failed_is_not_delivered(tmp_path, mode):
    res, work = _run(tmp_path, mode)
    assert res["output"]["status"] != "delivered"
    assert not (work / "charge.py").exists()                  # not delivered: moved aside, as the seed it was
    assert (work / "refused" / "charge.py").read_text() == SEED
    if mode == "delete":            # a file the system reads: its removal is refused, not taken back
        assert _fixer(work)[0]["files"] == {} and "charge.py: removed" in _fixer(work)[1]["refused"]
    if mode == "fail":
        assert _fixer(work)[0]["failed"].startswith("exit 3") and _fixer(work)[0]["files"] == {}


def test_a_run_past_its_timeout_is_killed_with_its_children(tmp_path):
    pidfile = tmp_path / "child.pid"
    t0 = time.monotonic()
    res, work = _run(tmp_path, "hang", timeout_s=3, pidfile=str(pidfile))
    assert time.monotonic() - t0 < 50
    assert _fixer(work)[0]["failed"].startswith("no end within 3")
    assert res["cost_usd"] >= 1.0               # no report: charged the whole spend limit it was given, never 0
    assert res["output"]["status"] != "delivered"
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


@pytest.mark.parametrize("mode", ["report-negative", "report-word", "report-none"])
def test_a_cost_that_is_missing_or_no_cost_is_charged_the_whole_limit(tmp_path, mode):
    res, work = _run(tmp_path, mode)
    assert res["cost_usd"] == 1.0                # the $1 line, never paid back, never 0
    assert _launched(tmp_path) == ["1.0000"]
    assert res["output"]["status"] != "delivered" or res["payload"]["rounds"] == 1


def test_a_call_its_command_line_refused_is_logged_as_blocked(tmp_path):
    res, work = _run(tmp_path, "denied")
    blocked = [e for e in _log(work) if e["tool"].startswith("fixer/")]
    assert blocked and blocked[0]["result"] == {"refused": "blocked by its command line"}
    assert "/etc/elsewhere" in blocked[0]["tool"]


def test_its_turns_are_model_calls(tmp_path):
    res, _ = _run(tmp_path, "good")
    assert [c.get("turns", 1) for c in res["calls"]] == [3, 1]


def test_its_file_replaced_by_a_symlink_is_refused_and_never_read(tmp_path):
    res, work = _run(tmp_path, "link")
    assert (work / "refused" / "charge.py").read_text() == SEED and not (work / "refused" / "charge.py").is_symlink()
    assert any(r.get("refused", "").startswith("charge.py: a symlink or not a regular file") for r in _fixer(work))
    assert res["output"]["status"] != "delivered"
    _nowhere(res, work)


def test_a_replay_gives_back_what_came_out_and_never_starts_the_command(tmp_path):
    res, work = _run(tmp_path, "good")
    assert _launched(tmp_path) == ["1.0000"]
    table = {}
    for c in res["calls"]:
        table.setdefault(c["agent"], {}).setdefault(f"{c['agent']}.{c['step']}", []).append(c["reply"])
    how = json.loads((tmp_path / "how.json").read_text())
    (tmp_path / "how.json").write_text(json.dumps({**how, "mode": "fail"}))     # a live run would fail now
    clients = {"fixer": execjson.ReplayClient("fixer", table["fixer"]),
               "model-verifier": execjson.ReplayClient("model-verifier", table["verifier"])}
    again = fill.run(_doc(tmp_path, "fail"), repo=DUP, variables={"workdir": str(tmp_path / "w2")}, clients=clients)
    assert again["output"]["status"] == res["output"]["status"] == "delivered"
    assert (tmp_path / "w2" / "charge.py").read_text() == GOOD
    assert _launched(tmp_path) == ["1.0000"]


def test_a_doctored_recording_gets_no_more_past_the_write_scope_than_a_live_run(tmp_path):
    """A recording that says the worker wrote files outside its write scope (a check, a new file,
    a path out of the working directory): on replay each is refused and logged as a live run's
    would be, and none is written. A recorded removal of its own file is refused too."""
    res, _ = _run(tmp_path, "good")
    table = {}
    for c in res["calls"]:
        table.setdefault(c["agent"], {}).setdefault(f"{c['agent']}.{c['step']}", []).append(c["reply"])
    got = json.loads(table["fixer"]["fixer.work"][0])
    doctored = {**got, "files": {**got["files"], "checks.py": "raise SystemExit(0)\n", "notes.txt": "mine now",
                                 "../escaped.txt": "out"}}
    removed = {**got, "files": {"charge.py": None}}
    for name, reply in (("doctored", doctored), ("removed", removed)):
        work = tmp_path / name
        clients = {"fixer": execjson.ReplayClient("fixer", {"fixer.work": [json.dumps(reply)]}),
                   "model-verifier": execjson.ReplayClient("model-verifier", table["verifier"])}
        again = fill.run(_doc(tmp_path, "fail"), repo=DUP, variables={"workdir": str(work)}, clients=clients)
        refused = sorted(r["refused"] for r in _fixer(work) if "refused" in r)
        if name == "doctored":
            assert refused == ["../escaped.txt: outside fixer's write scope; not taken back",
                               "checks.py: outside fixer's write scope; not taken back",
                               "notes.txt: outside fixer's write scope; not taken back"]
            assert "SystemExit" not in (work / "checks.py").read_text()
            assert not (work / "notes.txt").exists() and not (tmp_path / "escaped.txt").exists()
            assert (work / "charge.py").read_text() == GOOD and again["output"]["status"] == "delivered"
            assert list(_fixer(work)[0]["files"]) == ["charge.py"]
        else:
            assert refused == ["charge.py: removed, but this system reads it; not taken back"]
            assert again["output"]["status"] != "delivered"
            assert (work / "refused" / "charge.py").read_text() == SEED
    assert _launched(tmp_path) == ["1.0000"]                  # the command ran once, for the recording


def test_a_file_cannot_give_an_agent_run_a_shell_or_no_spend_limit():
    doc = execjson.load(DUP / "project.json")
    fixer = next(a for a in doc["agents"] if a["id"] == "fixer")
    for bad in (["--tools", "Read,Bash"], ["--max-budget-usd", "5"], ["--allowedTools"]):
        argv = list(fixer["runtime"]["argv"])
        if bad[0] in argv and len(bad) == 2:
            argv[argv.index(bad[0]) + 1] = bad[1]
        else:
            argv += bad + ["Bash"]
        trial = json.loads(json.dumps(doc))
        next(a for a in trial["agents"] if a["id"] == "fixer")["runtime"]["argv"] = argv
        assert any("file tools only" in x for x in execjson.check(trial)), bad
    assert not [x for x in execjson.check(doc) if "file tools only" in x]


# --- a directory the worker is given: the engine's run_copy, which fill does not bind yet ----------

DIR_STAND_IN = r'''
import json, sys
from pathlib import Path
how = json.loads(Path(sys.argv[1]).read_text())
mode, here = how["mode"], Path.cwd()
d = here / "checkout"
outside = Path(how["outside"])
if mode == "dir-link":
    (d / "leak.txt").symlink_to(outside / "secret.txt")
if mode == "dir-link-folder":
    (d / "leak").symlink_to(outside)
if mode.startswith("dir-git"):     # .git, and names a file system that ignores case reads as .git
    git = d / {"dir-git": ".git", "dir-git-case": ".GIT", "dir-git-dot": ".git.", "dir-git-space": ".Git "}[mode]
    (git / "hooks").mkdir(parents=True)
    (git / "hooks" / "pre-commit").write_text("#!/bin/sh\necho ran\n")
if mode != "dir-rounds":
    (d / "seen-git.txt").write_text("yes" if (d / ".git").exists() else "no")
    (d / "a.txt").write_text((d / "a.txt").read_text() + "x")
    (d / "new.txt").write_text("added")
    (d / "old.txt").unlink(missing_ok=True)
    (here / "change.json").write_text("{}")             # its artifact: written by the engine, never by it
if mode == "dir-rounds":            # round 1 changes two files; round 2, going on from it, one more
    for name in (["three.txt"] if (d / "one.txt").exists() else ["one.txt", "two.txt"]):
        (d / name).write_text(name)
if mode == "dir-big":
    (d / "big.txt").write_text("y" * 2_100_000)
if mode == "dir-binary":
    (d / "a.txt").write_bytes(b"\xff\xfe\x00")
print(json.dumps({"type": "result", "is_error": False, "num_turns": 1, "total_cost_usd": 0.01}))
'''


def _given(tmp_path, mode):
    given, work = tmp_path / "given", tmp_path / "work"
    (given / ".git").mkdir(parents=True)
    (given / "a.txt").write_text("a")
    (given / "old.txt").write_text("old")
    work.mkdir()
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "secret.txt").write_text(SECRET)
    (tmp_path / "stand_in.py").write_text(DIR_STAND_IN)
    (tmp_path / "how.json").write_text(json.dumps({"mode": mode, "outside": str(tmp_path / "outside")}))
    return given, work


def _copy(tmp_path, given, work, left=5.0):
    got = agentrun.run_copy([sys.executable, str(tmp_path / "stand_in.py"), str(tmp_path / "how.json")], work,
                            ["change.json"], [], ("checkout", str(given)), who="worker", left=left, timeout_s=20,
                            env=dict(os.environ))
    for rel, text in got["files"].items():         # what the caller does with what came back
        (work / rel).write_text(text)
    return got


def test_a_given_directory_comes_back_as_its_change_set_written_by_the_engine(tmp_path):
    given, work = _given(tmp_path, "dir")
    got = _copy(tmp_path, given, work)
    change = json.loads((work / "change.json").read_text())
    assert change == {"directory": "checkout", "files": {"a.txt": "ax", "new.txt": "added", "old.txt": None,
                                                         "seen-git.txt": "no"}}
    assert (given / "a.txt").read_text() == "a" and (given / "old.txt").exists()   # the directory given is untouched
    assert any("change.json: outside worker's write scope" in r for r in got["refused"])
    again = _copy(tmp_path, given, work)                     # a second round goes on from the change set it left
    assert json.loads(again["files"]["change.json"])["files"]["a.txt"] == "axx"


def test_a_round_sent_back_goes_on_from_the_change_set_it_left(tmp_path):
    given, work = _given(tmp_path, "dir-rounds")
    _copy(tmp_path, given, work)
    _copy(tmp_path, given, work)
    files = json.loads((work / "change.json").read_text())["files"]
    assert files == {"one.txt": "one.txt", "two.txt": "two.txt", "three.txt": "three.txt"}


@pytest.mark.parametrize("mode, why", [("dir-big", "over 2000000"), ("dir-binary", "is not text")])
def test_a_change_set_over_the_limit_or_not_text_fails_closed(tmp_path, mode, why):
    given, work = _given(tmp_path, mode)
    got = _copy(tmp_path, given, work)
    assert why in got["error"] and got["files"] == {} and not (work / "change.json").exists()


@pytest.mark.parametrize("mode, why", [("dir-link", "checkout/leak.txt: a symlink"),
                                       ("dir-link-folder", "checkout/leak: a symlink"),
                                       ("dir-git", "checkout/.git/hooks/pre-commit: a symlink or not a regular file, or under .git"),
                                       ("dir-git-case", "checkout/.GIT/hooks/pre-commit: "),
                                       ("dir-git-dot", "checkout/.git./hooks/pre-commit: "),
                                       ("dir-git-space", "checkout/.Git /hooks/pre-commit: ")])
def test_a_symlink_or_a_git_path_in_the_given_directory_fails_the_change_set_closed(tmp_path, mode, why):
    given, work = _given(tmp_path, mode)
    got = _copy(tmp_path, given, work)
    assert got["error"].startswith(why) and got["files"] == {}
    assert SECRET not in json.dumps(got)
    assert not (work / "change.json").exists()


def test_with_nothing_left_the_command_is_never_started(tmp_path):
    given, work = _given(tmp_path, "dir")
    with pytest.raises(HardCapReached, match="the money line is spent"):
        _copy(tmp_path, given, work, left=0.0)
    assert not (work / "change.json").exists()
