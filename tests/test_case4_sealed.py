"""The lock of case 4 and its table: what counts as a difference, and what the table reads."""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bench.case4 import scoreboard, sealed_run  # noqa: E402


def lock():
    return {"columns": {"C": {"projects/desk-days/system.yaml": "a"}, "E": {"bench/case4/columns/E/run.py": "b"},
                        "E2": {"bench/case4/columns/E2/run.py": "c"}},
            "case": {"bench/case4/judge.py": "d"}, "case3": {"bench/case3/check.py": "e"}, "original": {}, "debug": {},
            "engine": {"src/system.py": "f"}, "models": {"small": {"model": "m"}}, "limits": {"runs_per_world": 2}}


def test_the_same_lock_has_no_difference():
    assert sealed_run.differences(lock(), lock()) == []


def test_a_changed_engine_file_is_a_difference_with_or_without_the_columns():
    now = lock()
    now["engine"]["src/system.py"] = "changed"
    assert sealed_run.differences(lock(), now) == ["src/system.py differs"]
    assert sealed_run.differences(lock(), now, columns_too=False) == ["src/system.py differs"]


def test_a_changed_column_file_is_a_difference_only_before_day_3_is_over():
    now = lock()
    now["columns"]["E"]["bench/case4/columns/E/run.py"] = "changed"
    now["columns"]["C"]["projects/desk-days/agents/cio.v2.yaml"] = "new"
    assert len(sealed_run.differences(lock(), now)) == 2
    assert sealed_run.differences(lock(), now, columns_too=False) == []


def test_a_removed_file_and_a_changed_model_are_differences():
    now = copy.deepcopy(lock())
    del now["case"]["bench/case4/judge.py"]
    now["models"]["small"]["model"] = "another"
    assert sealed_run.differences(lock(), now) == ["bench/case4/judge.py differs", "models differ"]


def test_every_column_runs_every_world_twice():
    jobs = sealed_run.world_runs()
    assert len(jobs) == len(set(jobs)) == 18
    assert {column for column, _, _ in jobs} == {"C", "E", "E2"}
    assert sealed_run.command("C")[-1].endswith("run_package.py") and sealed_run.command("E2")[-1] == "E2"


def test_the_lock_names_every_file_of_the_case_that_decides_a_result():
    held = sealed_run.locked()
    for name in ("judge.py", "stages.py", "new_rule.py", "drive.py", "events.py", "make.py", "scoreboard.py",
                 "sealed_run.py", "README.md", "model.py", "checkpoint.py", "run_written.py", "sample.py",
                 "change_brief.py", "change_package.py", "build_session.py"):
        assert f"bench/case4/{name}" in held["case"], name
    for name in ("README.md", "drive.py", "reading.py", "check.py", "judge.py", "call_model.py"):
        assert f"bench/case3/{name}" in held["case3"], name
    assert held["engine"] and held["original"] and held["debug"]
    for column in ("E", "E2"):                      # the account of the sessions that wrote it is locked with the code
        assert f"bench/case4/columns/{column}/BUILD.json" in held["columns"][column]


def test_every_python_file_the_case_imports_from_its_own_folder_is_in_the_lock():
    held = sealed_run.locked()["case"]
    here = ROOT / "bench" / "case4"
    for path in sorted(here.glob("*.py")):
        if path.name in ("__init__.py", "run_package.py"):        # run_package.py is locked with column C
            continue
        assert f"bench/case4/{path.name}" in held, path.name


def test_a_state_folder_has_one_digest_that_moves_with_any_byte_or_name(tmp_path):
    run = tmp_path / "s1-1"
    (run / "state" / "days" / "1").mkdir(parents=True)
    (run / "state" / "book.json").write_text("{}")
    (run / "state" / "days" / "1" / "done").write_text("")
    first = sealed_run.state_digest(run)
    assert first == sealed_run.state_digest(run) and sealed_run.state_digest(tmp_path / "none") is None
    (run / "state" / "book.json").write_text("{ }")
    second = sealed_run.state_digest(run)
    (run / "state" / "days" / "1" / "done").rename(run / "state" / "days" / "1" / "doen")
    assert len({first, second, sealed_run.state_digest(run)}) == 3


def test_a_world_run_that_left_nothing_is_counted_as_one_that_kept_nothing():
    batch, results = ROOT / "bench" / "case4" / "debug", ROOT / "bench" / "case4" / "results" / "debug"
    there = len([p for p in (results / "E").iterdir() if p.is_dir()])
    found = scoreboard.table(batch, results, until_day=3)["E"]["row"]
    planned = scoreboard.table(batch, results, until_day=3, runs=5)["E"]["row"]     # more than were ever run
    assert (found["world_runs"], found["ran"], found["days_1_to_3_all_kept"]) == (there, there, there)
    assert (planned["world_runs"], planned["ran"], planned["days_1_to_3_all_kept"]) == (10, there, there)
    assert planned["days_kept_of"] == [3 * there, 30] and planned["each_rule_kept"]["2"] == there
    # A world-run that left nothing still has its planted pairs in the count: two a day, three days, ten runs.
    assert planned["planted_came_up_of"][1] == 60


def test_the_ledger_and_the_drivers_account_say_the_same_of_a_recorded_run():
    batch, results = ROOT / "bench" / "case4" / "debug", ROOT / "bench" / "case4" / "results" / "debug"
    ledger = scoreboard.read_ledger(ROOT / "bench" / "case4" / "results" / "ledger.jsonl")
    row = scoreboard.table(batch, results, ledger=ledger)["E"]["row"]
    assert row["by_the_ledger"]["differs_from_the_account"] == []
    assert row["by_the_ledger"]["model_calls_a_run"] == row["model_calls_a_run"]
    assert scoreboard.spent(ledger)["E"]["build"] > 1


def test_a_day_4_that_did_not_finish_keeps_no_rule(monkeypatch):
    batch, results = ROOT / "bench" / "case4" / "debug", ROOT / "bench" / "case4" / "results" / "debug"
    real = scoreboard.judge.judge

    def unfinished(*args, **more):
        said = real(*args, **more)
        said["days"]["4"]["finished"] = False
        return said
    monkeypatch.setattr(scoreboard.judge, "judge", unfinished)
    day4 = scoreboard.one(batch, results, "E", results / "E" / "w1-1", 4)["day_4"]
    assert (day4["new_rule_held"], day4["rule_5_kept"], day4["rules_1_to_4_kept"]) == (False, False, False)


def test_the_table_reads_the_debug_tries_of_a_written_column():
    results = ROOT / "bench" / "case4" / "results" / "debug"
    said = scoreboard.table(ROOT / "bench" / "case4" / "debug", results)
    row, there = said["E"]["row"], len([p for p in (results / "E").iterdir() if p.is_dir()])
    assert row["world_runs"] == there >= 2 and row["days_1_to_3_all_kept"] == there and row["kill_landed"] == there
    assert row["day_4"]["tested"] == there
    days123 = scoreboard.table(ROOT / "bench" / "case4" / "debug", results, until_day=3)["E"]
    assert "day_4" not in days123["row"] and json.dumps(days123)


def test_a_laid_out_folder_that_was_changed_is_not_run_from(tmp_path, monkeypatch):
    import pytest
    import tempfile
    from bench.case4 import run_written
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    column = ROOT / "bench" / "case4" / "columns" / "E"
    home = run_written.laid_out(column)
    assert home == run_written.laid_out(column) and (home / "system" / "run.py").read_bytes() == (column / "run.py").read_bytes()
    (home / "system" / "run.py").write_text("print('something else')\n")
    with pytest.raises(SystemExit):
        run_written.laid_out(column)
    (home / "system" / "run.py").write_bytes((column / "run.py").read_bytes())
    (home / "extra.py").write_text("")
    with pytest.raises(SystemExit):
        run_written.laid_out(column)


def test_what_a_world_run_left_names_its_state_account_and_lists(tmp_path):
    run = tmp_path / "s1-1"
    assert sealed_run.left(run) == {"state": None, "account": None, "lists_of_copies": None, "copies_listed": 0}
    (run / "state").mkdir(parents=True)
    (run / "copies").mkdir()
    (run / "state" / "book.json").write_text("{}")
    (run / "account.json").write_text("{}")
    (run / "copies" / "01-day1-first.files.json").write_text("[]")
    first = sealed_run.left(run)
    assert None not in first.values() and first["copies_listed"] == 1
    (run / "account.json").write_text("{ }")
    second = sealed_run.left(run)
    (run / "copies" / "01-day1-first.files.json").write_text("[ ]")
    third = sealed_run.left(run)
    assert first["account"] != second["account"] and second["lists_of_copies"] != third["lists_of_copies"]
    assert first["state"] == second["state"] == third["state"]


def test_a_run_with_no_account_still_has_its_spend_read_from_the_ledger(tmp_path):
    batch, results = ROOT / "bench" / "case4" / "debug", tmp_path / "debug"
    (results / "E" / "w1-1").mkdir(parents=True)                    # a folder, and no account in it
    ledger = [{"who": "E/debug/w1-1/01-day1-first/d1/round1/macro", "usd": 0.25},
              {"who": "E/debug/w1-1/08-day4-first/d4/synthesis", "usd": 0.5},
              {"who": "E/debug/w2-1/01-day1-first/d1/round1/macro", "usd": 9.0}]
    line = scoreboard.one(batch, results, "E", results / "E" / "w1-1", 3, ledger)
    assert line["ran"] is False and line["ledger"] == {"model_calls": 1, "usd": 0.25}
    row = scoreboard.table(batch, results, until_day=3, runs=1, ledger=ledger)["E"]["row"]
    assert row["ran"] == 0 and row["by_the_ledger"]["differs_from_the_account"] == ["w1-1", "w2-1"]


def test_a_failed_call_inside_a_call_made_again_is_counted_once(monkeypatch, tmp_path):
    batch, results = ROOT / "bench" / "case4" / "debug", ROOT / "bench" / "case4" / "results" / "debug"
    run = tmp_path / "debug" / "E" / "w1-1"
    run.parent.mkdir(parents=True)
    import shutil
    shutil.copytree(results / "E" / "w1-1", run)
    account = json.loads((run / "account.json").read_text())
    plain = scoreboard.one(batch, tmp_path / "debug", "E", run, 3)["spent_again"]
    first = next(call for call in account["calls"] if call["failed_call"])
    first["what"] = "retry"                                          # the failed call fell into a call made again
    (run / "account.json").write_text(json.dumps(account))
    assert scoreboard.one(batch, tmp_path / "debug", "E", run, 3)["spent_again"] == plain - 1 + first["model_calls"]
