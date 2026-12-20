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
                 "sealed_run.py", "README.md", "model.py", "checkpoint.py", "run_written.py"):
        assert f"bench/case4/{name}" in held["case"], name
    assert held["engine"] and held["original"] and held["debug"]
    assert not any(path.endswith("BUILD.json") for column in held["columns"].values() for path in column)


def test_the_table_reads_the_debug_tries_of_a_written_column():
    results = ROOT / "bench" / "case4" / "results" / "debug"
    said = scoreboard.table(ROOT / "bench" / "case4" / "debug", results)
    row = said["E"]["row"]
    assert row["world_runs"] == 2 and row["days_1_to_3_all_kept"] == 2 and row["kill_landed"] == 2
    assert row["day_4"]["tested"] == 2
    days123 = scoreboard.table(ROOT / "bench" / "case4" / "debug", results, until_day=3)["E"]
    assert "day_4" not in days123["row"] and json.dumps(days123)
