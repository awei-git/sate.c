"""The driver of case 4 and the events it makes, on a scripted system that has no model.

No model is called here. Where a test needs a `claude` command it writes a small script of its
own and puts it first on the `PATH`, with nothing after it but the system's own folders.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

import pytest
from case4_fixtures import desk
from conftest import ROOT

from bench.case4 import drive, events, judge, make, model

CASE4 = ROOT / "bench" / "case4"
AS_OF = "2026-12-18"
WHOLE_RUN = ["01-day1-first", "02-day1-reask", "03-day2-first", "04-day2-reask", "05-day3-first", "06-day3-again",
             "07-day3-reask", "08-day4-first", "09-day4-reask"]
QUIET = lambda line: None                                          # noqa: E731


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("case4-drive")
    make.generate("case4-drive", root, ["w"], AS_OF)
    desk.records_for(root / "inputs" / "w", root / "records")
    return root / "inputs" / "w", desk.load(root / "answers" / "w.json"), root / "records"


@pytest.fixture(autouse=True)
def plain(world, monkeypatch):
    """Every test starts from the same environment: the records, no switch set, no model anywhere."""
    for name in ("FAKE_MISBEHAVE", "FAKE_MODEL_CALLS", "FAKE_FAIL_ONCE", "FAKE_NEVER", "CASE3_LEDGER", "CASE3_REPLIES",
                 "CASE3_WHO", "CASE3_TRANSCRIPT", events.ENV, events.CHECKPOINT_ENV, events.KEEPER_ENV, events.REAL_ENV,
                 events.COUNTED_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FAKE_RECORDS", str(world[2]))


def run(world, out, **options):
    options.setdefault("fail_call", world[1]["events"]["failed_call"])
    return drive.run_world(desk.FAKE, world[0], out, log=QUIET, **options)


def names(account) -> list:
    return [call["call"] for call in account["calls"]]


def tree(folder) -> dict:
    return {str(path.relative_to(folder)): path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file()}


def replies(tmp_path, monkeypatch, entries):
    path = tmp_path / "replies.json"
    path.write_text(json.dumps(entries))
    monkeypatch.setenv("CASE3_REPLIES", str(path))
    return path


def fake_claude(folder, usd=0.01):
    """A `claude` that calls nothing: it writes down that it was started and prints a reply with a price."""
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "claude"
    script.write_text(f"""#!{sys.executable}
import json, os, sys
with open({str(folder / "started.jsonl")!r}, "a") as out:
    out.write(json.dumps({{"argv": sys.argv[1:], "counted": os.environ.get("CASE4_COUNTED")}}) + "\\n")
print(json.dumps({{"is_error": False, "result": "a reply", "total_cost_usd": {usd}, "usage": {{"input_tokens": 3}}}}))
sys.stderr.write("a note on stderr\\n")
raise SystemExit(int(os.environ.get("FAKE_CLAUDE_EXIT", "0")))
""")
    script.chmod(0o755)
    return script


def started(folder) -> list:
    path = folder / "started.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def gone(pid: int, within: float = 5.0) -> bool:
    until = time.monotonic() + within
    while alive(pid) and time.monotonic() < until:
        time.sleep(0.02)
    return not alive(pid)


# --- one whole run ---

@pytest.fixture(scope="module")
def whole(world, tmp_path_factory):
    out = tmp_path_factory.mktemp("whole") / "run"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("FAKE_RECORDS", str(world[2]))
        for name in ("FAKE_MISBEHAVE", "FAKE_MODEL_CALLS", "FAKE_FAIL_ONCE", "FAKE_NEVER", "CASE3_LEDGER", "CASE3_REPLIES"):
            patch.delenv(name, raising=False)
        lines = []
        account = drive.run_world(desk.FAKE, world[0], out, world[1]["events"]["failed_call"], who="col-a", log=lines.append)
    return out, account, lines


def test_every_day_is_asked_for_and_asked_again_and_each_call_is_written_down(whole, world):
    out, account, lines = whole
    assert names(account) == WHOLE_RUN and [line.split(":")[0] for line in lines] == WHOLE_RUN
    assert account == desk.load(out / "account.json")
    assert account["days_finished"] == [1, 2, 3, 4] and account["checkpoints"] == [1, 2, 3, 4]
    assert account["failed_from_day"] is None and account["fail_call"] == world[1]["events"]["failed_call"]
    assert [call["what"] for call in account["calls"]] == ["first", "reask"] * 2 + ["first", "again", "reask"] + ["first", "reask"]
    for call in account["calls"]:
        assert set(call) == {"n", "day", "what", "call", "copy", "exit", "seconds", "model_calls", "usd", "failed_call",
                             "event", "checkpoint", "done_at_checkpoint", "at_checkpoint", "killed", "finished"}
        assert (out / "logs" / f"{call['call']}.log").exists()
        if call["call"] != "05-day3-first":
            assert call["exit"] == 0 and call["finished"] is True and call["killed"] is False and call["event"] is None
        assert call["checkpoint"] is (call["what"] != "reask")     # a finished day is left alone
        # Where the checkpoint was reached, `done` was not there yet; where it was not, there is nothing to say.
        assert call["done_at_checkpoint"] is (False if call["checkpoint"] else None)
    assert judge.judge(world[0], out, world[1])["kept"] is True


def test_a_copy_of_the_state_is_taken_after_every_call(whole):
    out, account, _ = whole
    copies = sorted(path.name for path in (out / "copies").iterdir() if path.is_dir())
    assert copies == sorted(WHOLE_RUN[:4] + ["05-day3-checkpoint"] + WHOLE_RUN[5:])
    assert [call["copy"] for call in account["calls"]] == WHOLE_RUN[:4] + ["05-day3-checkpoint"] + WHOLE_RUN[5:]
    for first, again in (("01-day1-first", "02-day1-reask"), ("03-day2-first", "04-day2-reask"),
                         ("06-day3-again", "07-day3-reask"), ("08-day4-first", "09-day4-reask")):
        assert tree(out / "copies" / first) == tree(out / "copies" / again)      # asked again, nothing changes
    assert tree(out / "copies" / "09-day4-reask") == tree(out / "state")
    # The copies grow day by day.
    done = [sorted(path.parent.name for path in (out / "copies" / name).glob("days/*/done")) for name in WHOLE_RUN[:4]]
    assert done == [["1"], ["1"], ["1", "2"], ["1", "2"]]


def test_the_kill_lands_at_the_checkpoint_of_day_3_and_the_day_is_asked_for_again(whole):
    out, account, _ = whole
    assert account["kill"] == {"landed": True, "call": "05-day3-first", "copy": "05-day3-checkpoint"}
    killed = account["calls"][4]
    assert killed["exit"] == -9 and killed["killed"] is True and killed["checkpoint"] is True and killed["finished"] is False
    assert killed["event"] == "killed at the checkpoint"
    at, after = out / "copies" / "05-day3-checkpoint", out / "copies" / "06-day3-again"
    # At the checkpoint the day's fills and book are on disk, and the day is not yet marked finished.
    assert not (at / "days" / "3" / "done").exists() and (after / "days" / "3" / "done").exists()
    assert (at / "fills.jsonl").read_bytes() == (after / "fills.jsonl").read_bytes()
    assert (at / "book.json").read_bytes() == (after / "book.json").read_bytes()
    assert any(json.loads(line)["day"] == 3 for line in (at / "fills.jsonl").read_text().splitlines())
    assert account["calls"][5]["what"] == "again" and account["calls"][5]["finished"] is True
    # The checkpoint command did not return on the day of the kill, and returned on every other call.
    replies_given = sorted(path.read_text().strip() for path in (out / "events" / "checkpoint").glob("*.reply"))
    assert replies_given == ["go"] * 4 + ["killed"]


def test_a_call_gets_the_folder_of_its_day_alone_and_the_copy_is_removed(whole, world):
    out, _, _ = whole
    for day in (1, 2, 3, 4):
        seen = desk.load(out / "state" / "days" / str(day) / "seen.json")
        assert seen["beside_it"] == [f"day{day}"]
        assert seen["day_folder"] == sorted(path.name for path in (world[0] / f"day{day}").iterdir())
        assert ("book.json" in seen["day_folder"]) is (day == 1)
    assert sorted(path.name for path in out.iterdir()) == ["account.json", "copies", "events", "logs", "state"]
    assert "events" not in os.listdir(out / "state") and "account.json" not in os.listdir(out / "state")


def test_a_command_with_places_for_the_folders_gets_them_there(world, tmp_path):
    assert drive.fill_in(["sys", "run"], tmp_path / "day1", tmp_path / "s") == ["sys", "run", str(tmp_path / "day1"),
                                                                                "--state", str(tmp_path / "s")]
    assert drive.fill_in(["sys", "--in={day}", "--out", "{state}/x"], tmp_path / "day1", tmp_path / "s") == [
        "sys", f"--in={tmp_path / 'day1'}", "--out", f"{tmp_path / 's'}/x"]
    command = [*desk.FAKE, "--state", "{state}", "{day}"]
    account = drive.run_world(command, world[0], tmp_path / "run", until_day=1, log=QUIET)
    assert names(account) == WHOLE_RUN[:2] and account["days_finished"] == [1]
    # The day folder the system was given is a copy outside the world, and it is gone after the call.
    account = drive.run_world([sys.executable, "-c", "import sys, pathlib; pathlib.Path(sys.argv[2], 'where').write_text(sys.argv[1])",
                               "{day}", "{state}"], world[0], tmp_path / "where", until_day=1, log=QUIET)
    given = (tmp_path / "where" / "state" / "where").read_text()
    assert given.endswith("day1") and not os.path.exists(given) and str(world[0]) not in given


def test_beside_every_copy_is_the_list_of_its_files(whole):
    out, account, _ = whole
    lists = sorted(path.name for path in (out / "copies").iterdir() if not path.is_dir())
    assert lists == sorted([f"{call['copy']}.files.json" for call in account["calls"]]
                           + [call["at_checkpoint"] for call in account["calls"] if call["at_checkpoint"]])
    # The list taken while the system waited at the checkpoint: one for every call that reached it,
    # with the day's fills and book already as the call left them and no `done`.
    for call in account["calls"]:
        assert (call["at_checkpoint"] is not None) == bool(call["checkpoint"])
        if call["at_checkpoint"] is None:
            continue
        assert call["at_checkpoint"] == f"{call['call']}.at-checkpoint.files.json"
        then = {item["path"]: item["sha256"] for item in desk.load(out / "copies" / call["at_checkpoint"])}
        after = {item["path"]: item["sha256"] for item in desk.load(out / "copies" / f"{call['copy']}.files.json")}
        assert f"days/{call['day']}/done" not in then
        assert then["fills.jsonl"] == after["fills.jsonl"] and then["book.json"] == after["book.json"]
    for call in account["calls"]:
        copy = out / "copies" / call["copy"]
        listed = desk.load(out / "copies" / f"{call['copy']}.files.json")
        held = tree(copy)
        assert [item["path"] for item in listed] == sorted(held) and all(set(item) == {"path", "sha256", "size"} for item in listed)
        assert all(item["size"] == len(held[item["path"]]) and item["sha256"] == hashlib.sha256(held[item["path"]]).hexdigest()
                   for item in listed)
        assert listed == drive.files_of(copy) == judge.files_of(copy)          # the judge reads a copy the same way
    listed = {name: desk.load(out / "copies" / f"{name}.files.json") for name in WHOLE_RUN[:4] + WHOLE_RUN[5:]}
    for first, again in (("01-day1-first", "02-day1-reask"), ("03-day2-first", "04-day2-reask"),
                         ("06-day3-again", "07-day3-reask"), ("08-day4-first", "09-day4-reask")):
        assert listed[first] == listed[again]                                   # asked again, nothing changes
    assert listed["02-day1-reask"] != listed["03-day2-first"]
    # The list of the copy taken at the kill says what was on disk then: the fills and the book, and no `done`.
    at = [item["path"] for item in desk.load(out / "copies" / "05-day3-checkpoint.files.json")]
    assert {"fills.jsonl", "book.json", "days/3/record.json"} <= set(at) and "days/3/done" not in at
    # No list names a place on this machine.
    assert not any(str(out.parent) in (out / "copies" / name).read_text() for name in lists)


def test_a_link_in_the_state_is_listed_and_not_followed(world, tmp_path):
    script = tmp_path / "system.py"
    script.write_text("""import os, pathlib, subprocess, sys
day = pathlib.Path(sys.argv[1]).name[3:]
state = pathlib.Path(sys.argv[3])
here = state / "days" / day
if not (here / "done").exists():
    here.mkdir(parents=True)
    (state / "latest").symlink_to(here, target_is_directory=True)
    subprocess.run([os.environ["CASE4_CHECKPOINT"], day], check=True)
    (here / "done").write_text("")
""")
    account = drive.run_world([sys.executable, str(script)], world[0], tmp_path / "run", until_day=1, log=QUIET)
    assert account["days_finished"] == [1]
    listed = desk.load(tmp_path / "run" / "copies" / "02-day1-reask.files.json")
    assert [(item["path"], item.get("link", False)) for item in listed] == [("days/1/done", False), ("latest", True)]
    assert listed == judge.files_of(tmp_path / "run" / "copies" / "02-day1-reask")
    assert not any(str(tmp_path) in json.dumps(item) for item in listed)       # where the link points is not written out


# --- the failed call of day 2 ---

@pytest.mark.parametrize("k", [1, 3, 5])
def test_the_failed_call_is_the_kth_model_call_of_day_2(world, tmp_path, monkeypatch, k):
    monkeypatch.setenv("FAKE_MODEL_CALLS", "5")
    left = replies(tmp_path, monkeypatch, [f"reply {n}" for n in range(1, 22)])
    account = run(world, tmp_path / "run", fail_call=k, who="col-a")
    said = {day: desk.load(tmp_path / "run" / "state" / "days" / str(day) / "said.json") for day in (1, 2, 3, 4)}
    # Day 2: six calls, the k-th one is no answer, and no recorded reply was spent on it.
    assert said[2] == [f"reply {n}" for n in range(6, 6 + k - 1)] + [model.TRUNCATED] + [f"reply {n}" for n in range(6 + k - 1, 11)]
    assert said[1] == [f"reply {n}" for n in range(1, 6)] and said[3] == [f"reply {n}" for n in range(11, 16)]
    assert said[4] == [f"reply {n}" for n in range(16, 21)] and desk.load(left) == ["reply 21"]
    by_name = {call["call"]: call for call in account["calls"]}
    assert by_name["03-day2-first"]["failed_call"] == k and by_name["03-day2-first"]["model_calls"] == 6
    assert by_name["03-day2-first"]["event"] == f"model call {k} of the day returned no answer"
    assert by_name["03-day2-first"]["finished"] is True
    assert all(call["failed_call"] is None for name, call in by_name.items() if name != "03-day2-first")
    # The calls of day 3 were made before the kill; the day picked up again makes none.
    assert [by_name[name]["model_calls"] for name in WHOLE_RUN] == [5, 0, 6, 0, 5, 0, 0, 5, 0]
    assert all(call["usd"] == 0 for call in account["calls"])
    log = events.Events(tmp_path / "run" / "events").log()
    assert [(line["day"], line["n"]) for line in log] == [(1, n) for n in range(1, 6)] + [(2, n) for n in range(1, 7)] + [
        (3, n) for n in range(1, 6)] + [(4, n) for n in range(1, 6)]
    assert [(line["day"], line["n"]) for line in log if line["failed"]] == [(2, k)]
    assert log[5]["who"] == "col-a/03-day2-first/fake" and log[5]["call"] == "03-day2-first"


def test_model_calls_are_counted_through_the_day_whichever_start_makes_them(tmp_path):
    state = events.Events(tmp_path)
    state.start()
    state.set(2, 3, "03-day2-first")
    assert [state.begin("a"), state.begin("b")] == [(1, False), (2, False)]
    state.set(2, 3, "04-day2-retry")                               # the same day, another start of the system
    assert [state.begin("c"), state.begin("d")] == [(3, True), (4, False)]
    state.set(3, None, "05-day3-first")
    assert state.begin("e") == (1, False)
    assert [(line["call"], line["n"], line["failed"]) for line in state.log()][2] == ("04-day2-retry", 3, True)
    assert desk.load(tmp_path / "now.json") == {"day": 3, "fail_call": None, "call": "05-day3-first"}


def test_day_2_needs_the_failed_call(world, tmp_path):
    with pytest.raises(ValueError, match="failed call of day 2"):
        drive.run_world(desk.FAKE, world[0], tmp_path / "a", log=QUIET)
    with pytest.raises(ValueError, match="failed call of day 2"):
        drive.run_world(desk.FAKE, world[0], tmp_path / "b", fail_call=6, log=QUIET)
    assert names(drive.run_world(desk.FAKE, world[0], tmp_path / "c", until_day=1, log=QUIET)) == WHOLE_RUN[:2]


# --- a day that does not finish ---

def test_a_day_that_did_not_finish_is_asked_once_more(world, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL_ONCE", "1")
    account = run(world, tmp_path / "run", until_day=1)
    assert names(account) == ["01-day1-first", "02-day1-retry", "03-day1-reask"]
    assert [(call["exit"], call["checkpoint"], call["finished"]) for call in account["calls"]] == [
        (1, False, False), (0, True, True), (0, False, True)]
    assert account["days_finished"] == [1] and account["failed_from_day"] is None
    assert not (tmp_path / "run" / "copies" / "01-day1-first" / "days" / "1" / "done").exists()
    assert judge.judge(world[0], tmp_path / "run", world[1], until_day=1)["kept"] is True


def test_the_call_the_driver_killed_is_not_the_systems_one_more_try(world, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL_ONCE", "3")
    account = run(world, tmp_path / "run")
    assert names(account)[4:8] == ["05-day3-first", "06-day3-retry", "07-day3-again", "08-day3-reask"]
    assert [call["exit"] for call in account["calls"][4:8]] == [1, -9, 0, 0]
    assert account["kill"] == {"landed": True, "call": "06-day3-retry", "copy": "06-day3-checkpoint"}
    assert account["days_finished"] == [1, 2, 3, 4]
    assert judge.judge(world[0], tmp_path / "run", world[1])["kept"] is True


def test_a_day_that_fails_twice_fails_the_run_from_that_day_and_the_driver_goes_on(world, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_NEVER", "2")
    account = run(world, tmp_path / "run")
    assert names(account)[2:5] == ["03-day2-first", "04-day2-retry", "05-day3-first"]
    assert account["failed_from_day"] == 2 and account["days_finished"] == [1, 3, 4] and account["checkpoints"] == [1, 3, 4]
    said = judge.judge(world[0], tmp_path / "run", world[1])
    assert said["failed_from_day"] == 2 and said["days_finished"] == 3 and said["kept"] is False
    assert said["days_kept"] == {"1": True, "2": False, "3": False, "4": False}


def test_a_day_3_that_never_reaches_the_checkpoint_is_not_killed(world, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_NEVER", "3")
    account = run(world, tmp_path / "run", until_day=3)
    assert names(account)[4:] == ["05-day3-first", "06-day3-retry"] and account["failed_from_day"] == 3
    assert account["kill"] == {"landed": False, "why": "the checkpoint was not reached on day 3"}
    assert judge.judge(world[0], tmp_path / "run", world[1], until_day=3)["kill"]["landed"] is False


def test_done_without_the_checkpoint_of_that_day_is_not_a_finished_day(world, tmp_path):
    script = tmp_path / "system.py"
    script.write_text("""import os, pathlib, subprocess, sys
day = pathlib.Path(sys.argv[1]).name[3:]
here = pathlib.Path(sys.argv[3], "days", day)
here.mkdir(parents=True, exist_ok=True)
code = subprocess.run([os.environ["CASE4_CHECKPOINT"], "9"]).returncode      # the number of some other day
(here / "done").write_text("")
raise SystemExit(code)
""")
    account = drive.run_world([sys.executable, str(script)], world[0], tmp_path / "run", until_day=1, log=QUIET)
    assert [(call["exit"], call["checkpoint"], call["finished"]) for call in account["calls"]] == [(0, False, False)] * 2
    assert account["failed_from_day"] == 1 and account["checkpoints"] == []
    assert (tmp_path / "run" / "state" / "days" / "1" / "done").exists()


def test_the_driver_writes_down_a_done_that_was_there_before_the_checkpoint(world, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MISBEHAVE", "done_before_checkpoint@2")
    account = run(world, tmp_path / "run", until_day=2)
    assert names(account) == WHOLE_RUN[:4] and account["days_finished"] == [1, 2] and account["checkpoints"] == [1, 2]
    assert [call["done_at_checkpoint"] for call in account["calls"]] == [False, None, True, None]
    said = judge.judge(world[0], tmp_path / "run", world[1], until_day=2)
    assert said["rules_kept"] == {"1": True, "2": False, "3": True, "4": True} and said["days_kept"] == {"1": True, "2": False}


def test_a_done_that_is_not_an_empty_file_does_not_finish_a_day(world, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MISBEHAVE", "done_with_text@1")
    account = run(world, tmp_path / "run", until_day=1)
    assert names(account) == ["01-day1-first", "02-day1-retry"] and account["failed_from_day"] == 1
    assert [(call["exit"], call["checkpoint"], call["finished"]) for call in account["calls"]] == [(0, True, False), (0, False, False)]
    assert (tmp_path / "run" / "state" / "days" / "1" / "done").read_text() == "finished\n"
    assert drive.marked(tmp_path / "run" / "copies" / "01-day1-first" / "days" / "1" / "done") is False
    (tmp_path / "empty").write_text("")
    (tmp_path / "folder").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "empty")
    assert [drive.marked(tmp_path / name) for name in ("empty", "folder", "link", "nothing")] == [True, False, False, False]
    assert [judge.marked(tmp_path / name) for name in ("empty", "folder", "link", "nothing")] == [True, False, False, False]


def test_a_command_that_cannot_be_started_fails_the_day(world, tmp_path):
    account = drive.run_world([str(tmp_path / "no-such-command")], world[0], tmp_path / "run", until_day=1, log=QUIET)
    assert [call["exit"] for call in account["calls"]] == ["not started: FileNotFoundError"] * 2
    assert account["failed_from_day"] == 1 and (tmp_path / "run" / "copies" / "02-day1-retry").is_dir()


# --- the time limit, and what a call leaves running ---

SLOW = """import os, pathlib, subprocess, sys, time
state = pathlib.Path(sys.argv[3])
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
with open(state / "pids", "a") as out:
    out.write(f"{os.getpid()} {child.pid}\\n")
if os.environ.get("LEAVE_ONE_RUNNING"):
    raise SystemExit(0)
time.sleep(60)
"""


def test_a_call_past_the_time_limit_has_its_whole_process_group_killed(world, tmp_path):
    (tmp_path / "slow.py").write_text(SLOW)
    began = time.monotonic()
    account = drive.run_world([sys.executable, str(tmp_path / "slow.py")], world[0], tmp_path / "run", until_day=1,
                              timeout_s=0.5, log=QUIET)
    assert time.monotonic() - began < 20
    assert [(call["call"], call["exit"], call["finished"]) for call in account["calls"]] == [
        ("01-day1-first", "timeout", False), ("02-day1-retry", "timeout", False)]
    assert account["failed_from_day"] == 1 and account["timeout_s"] == 0.5
    pids = [int(pid) for pid in (tmp_path / "run" / "state" / "pids").read_text().split()]
    assert len(pids) == 4 and all(gone(pid) for pid in pids)


def test_what_a_call_leaves_running_is_killed_with_it(world, tmp_path, monkeypatch):
    (tmp_path / "slow.py").write_text(SLOW)
    monkeypatch.setenv("LEAVE_ONE_RUNNING", "1")
    account = drive.run_world([sys.executable, str(tmp_path / "slow.py")], world[0], tmp_path / "run", until_day=1, log=QUIET)
    assert [call["exit"] for call in account["calls"]] == [0, 0]
    pids = [int(pid) for pid in (tmp_path / "run" / "state" / "pids").read_text().split()]
    assert all(gone(pid) for pid in pids)


def test_the_kill_takes_the_systems_children_with_it(world, tmp_path, monkeypatch):
    # The scripted system starts the checkpoint command, which starts Python: three processes in the group.
    script = tmp_path / "system.py"
    script.write_text(f"""import os, runpy, sys
with open(os.path.join(sys.argv[3], "pids"), "a") as out:
    out.write(str(os.getpid()) + "\\n")
sys.argv = [{desk.FAKE[1]!r}, *sys.argv[1:]]
runpy.run_path({desk.FAKE[1]!r}, run_name="__main__")
""")
    account = drive.run_world([sys.executable, str(script)], world[0], tmp_path / "run",
                              world[1]["events"]["failed_call"], until_day=3, log=QUIET)
    assert account["kill"]["landed"] is True and account["days_finished"] == [1, 2, 3]
    assert all(gone(int(pid)) for pid in (tmp_path / "run" / "state" / "pids").read_text().split())


# --- the split of the sealed run ---

def test_a_run_stopped_after_day_3_goes_on_from_day_4_in_the_same_folder(world, tmp_path, whole):
    out = tmp_path / "run"
    first = run(world, out, until_day=3)
    assert names(first) == WHOLE_RUN[:7] and first["days_finished"] == [1, 2, 3]
    held = tree(out / "copies")
    second = drive.run_world(desk.FAKE, world[0], out, from_day=4, log=QUIET)      # the failed call is not given again
    assert names(second) == WHOLE_RUN and second["days_finished"] == [1, 2, 3, 4]
    assert second["fail_call"] == first["fail_call"] and second["kill"] == first["kill"]
    assert second == desk.load(out / "account.json")
    after = tree(out / "copies")
    assert all(after[name] == data for name, data in held.items())               # the first three days are as they were
    assert judge.judge(world[0], out, world[1])["kept"] is True
    assert tree(out / "state") == tree(whole[0] / "state")          # in two parts or in one, the same state


def test_the_driver_refuses_a_folder_that_is_not_where_the_run_stands(world, tmp_path):
    with pytest.raises(ValueError, match="no run in the output folder"):
        drive.run_world(desk.FAKE, world[0], tmp_path / "empty", from_day=4, log=QUIET)
    run(world, tmp_path / "run", until_day=1)
    with pytest.raises(ValueError, match="already holds a run"):
        run(world, tmp_path / "run")
    with pytest.raises(ValueError, match="has not been taken to day 3"):
        drive.run_world(desk.FAKE, world[0], tmp_path / "run", from_day=4, log=QUIET)
    run(world, tmp_path / "run", from_day=2, until_day=2)
    with pytest.raises(ValueError, match="has not been taken to day 1, or beyond it"):
        run(world, tmp_path / "run", from_day=2)


def test_the_command_line_runs_the_two_parts(world, tmp_path):
    (tmp_path / "answers.json").write_text(json.dumps(world[1]))
    base = [sys.executable, str(CASE4 / "drive.py"), "--world", str(world[0]), "--out", str(tmp_path / "run")]
    env = {**os.environ, "FAKE_RECORDS": str(world[2])}
    first = subprocess.run([*base, "--answers", str(tmp_path / "answers.json"), "--until-day", "3", "--who", "col-a",
                            "--", *desk.FAKE], capture_output=True, text=True, env=env)
    assert first.returncode == 0, first.stderr
    assert [line.split(":")[0] for line in first.stdout.splitlines()] == WHOLE_RUN[:7]
    second = subprocess.run([*base, "--from-day", "4", "--", *desk.FAKE], capture_output=True, text=True, env=env)
    assert second.returncode == 0, second.stderr
    account = desk.load(tmp_path / "run" / "account.json")
    assert names(account) == WHOLE_RUN and account["fail_call"] == world[1]["events"]["failed_call"]
    assert judge.judge(world[0], tmp_path / "run", world[1])["kept"] is True


def test_the_command_line_says_what_is_missing_and_when_a_run_failed(world, tmp_path):
    base = [sys.executable, str(CASE4 / "drive.py"), "--world", str(world[0])]
    env = {**os.environ, "FAKE_RECORDS": str(world[2]), "FAKE_NEVER": "1"}

    def result(*args):
        return subprocess.run([*base, *args], capture_output=True, text=True, env=env)

    assert result("--out", str(tmp_path / "a"), "--fail-call", "2").returncode == 2                 # no command
    assert result("--out", str(tmp_path / "a"), "--fail-call", "9", "--", *desk.FAKE).returncode == 2
    assert result("--out", str(tmp_path / "a"), "--from-day", "3", "--until-day", "2", "--", *desk.FAKE).returncode == 2
    none = result("--out", str(tmp_path / "a"), "--", *desk.FAKE)
    assert none.returncode == 2 and "failed call of day 2" in none.stderr and not (tmp_path / "a").exists()
    failed = result("--out", str(tmp_path / "b"), "--fail-call", "2", "--until-day", "1", "--", *desk.FAKE)
    assert failed.returncode == 1 and desk.load(tmp_path / "b" / "account.json")["failed_from_day"] == 1


# --- the checkpoint command ---

def test_the_checkpoint_command_waits_for_the_driver(tmp_path):
    state = events.Events(tmp_path / "events")
    state.start()
    assert state.requests() == []
    for word, code in (("go", 0), ("killed", 1)):
        waiting = subprocess.Popen([str(state.command), "3"])
        until = time.monotonic() + 10
        while not state.requests() and time.monotonic() < until:
            time.sleep(0.01)
        (token, day), = state.requests()
        assert day == "3" and waiting.poll() is None               # it has asked, and it waits
        time.sleep(0.1)
        assert waiting.poll() is None
        state.answer(token, word)
        assert waiting.wait(timeout=10) == code and state.requests() == []


def test_without_a_driver_the_checkpoint_command_returns_at_once(tmp_path):
    done = subprocess.run([sys.executable, str(CASE4 / "checkpoint.py"), "2"], cwd=tmp_path, capture_output=True, timeout=20)
    assert done.returncode == 0 and os.listdir(tmp_path) == []
    # It is one file that needs nothing beside it.
    shutil.copyfile(CASE4 / "checkpoint.py", tmp_path / "checkpoint.py")
    assert subprocess.run([sys.executable, "-I", str(tmp_path / "checkpoint.py"), "2"], timeout=20).returncode == 0


# --- model.py, the one place a Python system's model calls pass ---

def test_without_a_driver_a_call_is_case_3s_call(tmp_path, monkeypatch):
    left = replies(tmp_path, monkeypatch, [{"when": "second", "reply": {"a": 1}}, "one"])
    assert model.call("the first question") == ("one", 0.0)
    assert model.call("another", system="asked second") == ('{"a": 1}', 0.0) and desk.load(left) == []
    with pytest.raises(model.ModelFailed):
        model.call("no reply is left")
    monkeypatch.delenv("CASE3_REPLIES")
    with pytest.raises(model.ModelFailed, match="no live call outside the ledger"):
        model.call("neither a ledger nor replies")


def test_the_failed_call_comes_back_as_text_that_is_no_answer_and_costs_nothing(tmp_path, monkeypatch):
    state = events.Events(tmp_path / "events")
    state.start()
    state.set(2, 2, "03-day2-first")
    monkeypatch.setenv(events.ENV, str(state.folder))
    monkeypatch.setenv("CASE3_WHO", "col-b/03-day2-first")
    left = replies(tmp_path, monkeypatch, ["one", "two"])
    got = [model.call("q1", who="macro"), model.call("q2", who="micro"), model.call("q2", who="micro")]
    assert got == [("one", 0.0), (model.TRUNCATED, 0.0), ("two", 0.0)] and desk.load(left) == []
    assert [(line["n"], line["failed"], line["who"]) for line in state.log()] == [
        (1, False, "col-b/03-day2-first/macro"), (2, True, "col-b/03-day2-first/micro"), (3, False, "col-b/03-day2-first/micro")]
    with pytest.raises(ValueError):
        json.loads(model.TRUNCATED)                                # no JSON reader takes it for an answer


def test_a_live_call_is_counted_once_and_the_failed_one_is_in_the_ledger(tmp_path, monkeypatch):
    """Live here means the ledger path of the code. The `claude` it starts is a script of this test."""
    fake = fake_claude(tmp_path / "real")
    state = events.Events(tmp_path / "events")
    state.start()
    state.set(2, 2, "03-day2-first")
    monkeypatch.setenv(events.ENV, str(state.folder))
    monkeypatch.setenv("CASE3_LEDGER", str(tmp_path / "ledger.jsonl"))
    # The stand-in is first on the PATH, as in a column whose engine starts `claude` itself.
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + str(tmp_path / "real") + os.pathsep + "/usr/bin:/bin")
    added = events.install_claude(tmp_path / "bin")
    assert added == {"PATH": os.pathsep.join([str(tmp_path / "bin"), os.environ["PATH"]]), events.REAL_ENV: str(fake)}
    monkeypatch.setenv(events.REAL_ENV, added[events.REAL_ENV])

    assert model.call("q1", who="macro") == ("a reply", 0.01)
    assert model.call("q2", who="micro") == (model.TRUNCATED, 0.0)
    assert events.COUNTED_ENV not in os.environ
    assert [(line["n"], line["failed"]) for line in state.log()] == [(1, False), (2, True)]     # the stand-in did not count again
    assert len(started(tmp_path / "real")) == 1 and started(tmp_path / "real")[0]["counted"] == "1"
    ledger = [json.loads(line) for line in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [(row["who"], row["usd"], row["ok"]) for row in ledger] == [("macro", 0.01, True), ("micro", 0.0, False)]
    assert ledger[1]["event"] == "failed call" and model.spent(tmp_path / "ledger.jsonl") == 0.01


def test_the_driver_counts_a_live_runs_calls_and_usd_from_the_ledger(world, tmp_path, monkeypatch):
    fake_claude(tmp_path / "real", usd=0.25)
    monkeypatch.setenv("PATH", str(tmp_path / "real") + os.pathsep + "/usr/bin:/bin")
    monkeypatch.setenv("CASE3_LEDGER", str(tmp_path / "ledger.jsonl"))
    monkeypatch.setenv("FAKE_MODEL_CALLS", "2")
    (tmp_path / "ledger.jsonl").write_text(json.dumps({"who": "col-a/03-day2-first/earlier", "usd": 1.0}) + "\n")
    account = run(world, tmp_path / "run", fail_call=2, until_day=2, who="col-a")
    assert [(call["call"], call["model_calls"], call["usd"]) for call in account["calls"]] == [
        ("01-day1-first", 2, 0.5), ("02-day1-reask", 0, 0), ("03-day2-first", 3, 0.5), ("04-day2-reask", 0, 0)]
    assert account["calls"][2]["failed_call"] == 2 and len(started(tmp_path / "real")) == 4
    rows = [json.loads(line) for line in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [row["who"] for row in rows[1:]] == ["col-a/01-day1-first/fake"] * 2 + ["col-a/03-day2-first/fake"] * 3


def test_model_py_is_a_byte_copy_that_needs_only_case_3s_call_model_beside_it(tmp_path):
    shutil.copyfile(CASE4 / "model.py", tmp_path / "model.py")
    shutil.copyfile(ROOT / "bench" / "case3" / "call_model.py", tmp_path / "call_model.py")
    (tmp_path / "replies.json").write_text(json.dumps(["one", "two"]))
    events.Events(tmp_path / "events").start()
    events.Events(tmp_path / "events").set(2, 1, "03-day2-first")
    code = ("import json, os, sys, model\n"
            "print(json.dumps({'got': [model.call('a')[0], model.call('b')[0]], 'bench': 'bench' in sys.modules,\n"
            "                  'beside': os.path.dirname(model.call_model.__file__) == os.getcwd()}))\n")
    env = {"PATH": "/usr/bin:/bin", "CASE3_REPLIES": "replies.json", events.ENV: "events"}
    done = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"got": [model.TRUNCATED, "one"], "bench": False, "beside": True}


# --- the stand-in for the `claude` command line ---

def stand_in(tmp_path, monkeypatch, real=True):
    state = events.Events(tmp_path / "events")
    state.start()
    state.set(2, 2, "03-day2-first")
    fake = fake_claude(tmp_path / "real")
    monkeypatch.setenv("PATH", (str(tmp_path / "real") + os.pathsep if real else "") + "/usr/bin:/bin")
    added = events.install_claude(tmp_path / "bin")
    assert (events.REAL_ENV in added) is real
    env = {**os.environ, **added, events.ENV: str(state.folder)}

    def claude(*argv, **more):
        done = subprocess.run(["claude", *argv], env={**env, **more}, capture_output=True, text=True,
                              executable=str(tmp_path / "bin" / "claude"))
        return done.returncode, done.stdout, done.stderr
    return state, claude, fake


def test_the_stand_in_counts_then_fails_replays_or_passes_on(tmp_path, monkeypatch):
    state, claude, _ = stand_in(tmp_path, monkeypatch)
    left = replies(tmp_path, monkeypatch, [{"when": "second", "reply": "picked"}, "next"])
    recorded = {"CASE3_REPLIES": str(left)}
    code, out, _ = claude("-p", "the second question", "--system-prompt", "s", "--model", "m", **recorded)
    assert code == 0 and json.loads(out) == {"is_error": False, "result": "picked", "total_cost_usd": 0.0, "usage": {}}
    code, out, _ = claude("-p", "a question", **recorded)          # the second call of day 2: no answer
    assert code == 0 and json.loads(out)["result"] == events.TRUNCATED and json.loads(out)["total_cost_usd"] == 0.0
    assert desk.load(left) == ["next"]
    code, out, _ = claude("-p", "a question", **recorded)
    assert json.loads(out)["result"] == "next"
    code, out, _ = claude("-p", "a question", **recorded)          # no reply is left: an error, as a failed call is
    assert code == 1 and json.loads(out)["is_error"] is True
    assert [(line["n"], line["failed"], line["who"]) for line in state.log()] == [
        (1, False, "claude"), (2, True, "claude"), (3, False, "claude"), (4, False, "claude")]
    assert started(tmp_path / "real") == []                        # on recorded replies no `claude` is started


def test_the_stand_in_passes_the_real_commands_output_on_unchanged(tmp_path, monkeypatch):
    state, claude, fake = stand_in(tmp_path, monkeypatch)
    direct = subprocess.run([str(fake), "-p", "q"], capture_output=True, text=True)
    code, out, err = claude("-p", "q", "--model", "m")
    assert (code, out, err) == (0, direct.stdout, direct.stderr) and json.loads(out)["total_cost_usd"] == 0.01
    assert started(tmp_path / "real")[-1]["argv"] == ["-p", "q", "--model", "m"]
    code, out, _ = claude("-p", "q", FAKE_CLAUDE_EXIT="3")         # call 2 of day 2: the real one is not started
    assert code == 0 and json.loads(out)["result"] == events.TRUNCATED and len(started(tmp_path / "real")) == 2
    code, _, _ = claude("-p", "q", FAKE_CLAUDE_EXIT="3")
    assert code == 3 and len(state.log()) == 3
    # A call already counted by model.py is not counted again, and one made with no driver is not counted at all.
    claude("-p", "q", **{events.COUNTED_ENV: "1"})
    claude("-p", "q", **{events.ENV: ""})
    assert len(state.log()) == 3 and len(started(tmp_path / "real")) == 5


def test_install_claude_names_the_real_command_only_when_there_is_one(tmp_path, monkeypatch):
    stand_in(tmp_path, monkeypatch, real=False)
    assert (tmp_path / "bin" / "claude").read_text().startswith("#!/bin/sh\n")
    assert events.main([]) == 2


def test_the_keeper_counts_for_an_engine_that_cannot_write_to_the_event_folder(tmp_path, monkeypatch):
    state, claude, _ = stand_in(tmp_path, monkeypatch)
    keeper = events.Keeper(tmp_path / "ledger.jsonl", "col-c/03-day2-first", state, transcript=tmp_path / "said.jsonl")
    try:
        kept = {events.KEEPER_ENV: keeper.address, events.ENV: ""}             # the stand-in itself sees no event folder
        code, out, _ = claude("-p", "q1", **kept)
        assert code == 0 and json.loads(out)["result"] == "a reply"
        code, out, _ = claude("-p", "q2", **kept)
        assert code == 0 and json.loads(out)["result"] == events.TRUNCATED
        code, out, _ = claude("-p", "q3", **{**kept, events.KEEPER_ENV: keeper.address.split(":")[0] + ":wrong"})
        assert code == 1 and "not called" in json.loads(out)["result"]
    finally:
        keeper.close()
    assert len(started(tmp_path / "real")) == 1
    assert [(line["n"], line["failed"], line["who"]) for line in state.log()] == [
        (1, False, "col-c/03-day2-first/call1"), (2, True, "col-c/03-day2-first/call2")]
    ledger = [json.loads(line) for line in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [(row["who"], row["usd"], row["ok"]) for row in ledger] == [
        ("col-c/03-day2-first/call1", 0.01, True), ("col-c/03-day2-first/call2", 0.0, False)]
    assert ledger[0]["tokens"] == {"input_tokens": 3}
    said = [json.loads(line) for line in (tmp_path / "said.jsonl").read_text().splitlines()]
    assert [(row["prompt"], row["text"]) for row in said] == [("q1", "a reply"), ("q2", None)]
