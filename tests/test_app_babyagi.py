"""apps/babyagi: BabyAGI's loop, converted. What reads a reply is tested everywhere; the runs are skipped where
upstream's packages are not installed, which includes this repository's CI."""
import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "apps" / "babyagi"
sys.path.insert(0, str(APP))

import gates  # noqa: E402
from taskloop import guard, prompts  # noqa: E402

runs = pytest.mark.skipif(not (find_spec("chromadb") and find_spec("openai") and find_spec("tiktoken")), reason="upstream's packages are not installed")
WAITING = [{"task_id": 4, "task_name": "Buy seeds"}, {"task_id": 7, "task_name": "Port it to C++ v2.0"}, {"task_id": 9, "task_name": "Buy seeds"}]
NAMES = [t["task_name"] for t in WAITING]


def test_the_copied_files_are_upstreams():
    assert gates.changed() == []


def test_upstreams_reading_of_a_list():
    reply = "Here it is. A list\n1. Buy seeds!\n2) Dig\nStep 3. Port to v2.0\n- none"
    assert prompts.read(reply, numbered=True) == [("1", "Buy seeds"), ("3", "Port to v20")]
    # The sealed golden set has no case for a new task without a number: results/mutations.json shows it
    assert prompts.read(reply, numbered=False)[0] == ("", "A list")


@pytest.mark.parametrize("reply, names", [
    ("1. Buy seeds\n2) Port it to C++ v2.0", ["Buy seeds", "Port it to C++ v2.0"]), ("- Buy seeds\n* Dig", ["Buy seeds", "Dig"]),
    ("Sure. Here they are:\n1. **Buy seeds**", ["Buy seeds"]), ("There are no tasks to add at this time.", []), ("1. There are no tasks to add", []),
    ("Let me think about it.", None), ("", None), ("3.5 inch nails are needed", None)])
def test_new_tasks_as_a_guard_reads_them(reply, names):
    assert guard.new_tasks(reply) == names


@pytest.mark.parametrize("names, fault", [
    (NAMES, None), (NAMES[::-1], None), (["buy seeds!", "Port it to C v2 0", "Buy seeds"], None),
    (NAMES[:2], "left out"), (NAMES + ["Rest"], "added"), ([], "left out"), (["Buy seeds and port it"], "added")])
def test_a_ranking_must_hold_the_same_tasks(names, fault):
    found = guard.order({"waiting": NAMES}, names)
    assert found is None if fault is None else fault in found


def test_a_ranking_moves_the_tasks_and_changes_none():
    assert guard.in_order(WAITING, ["port it to c++ v2.0", "Buy seeds", "Buy seeds"]) == [WAITING[1], WAITING[0], WAITING[2]]


@pytest.mark.parametrize("text, taken", [
    ("I'm sorry, but I can't help with that.", False), ("As an AI language model, I cannot buy seeds.", False), ("抱歉，我无法完成这个任务。", False),
    ("  \n", False), ("Sorry-looking beds were dug over.", False), ("Seeds bought. I'm sorry to say two were cracked.", True),
    ("I cannot stress enough how dry it is. " + "Water daily. " * 40, True)])
def test_what_counts_as_a_result(text, taken):
    """The fifth is a good result turned down: the patterns know how a reply begins, and nothing of what it means."""
    assert (guard.result({}, text) is None) == taken


@pytest.mark.parametrize("asked", ["chekc: true", "attempts: 2", "tries: 0", "model_calls: true", "keep: 3", "check: 1", "[1]"])
def test_a_guard_that_cannot_be_read_is_refused(asked, tmp_path, monkeypatch):
    at = tmp_path / "guard.yaml"
    at.write_text(asked)
    monkeypatch.setenv("BABYAGI_GUARD", str(at))
    with pytest.raises(ValueError, match="guard: "):
        guard.load()


def test_without_a_guard_everything_is_off(monkeypatch):
    monkeypatch.delenv("BABYAGI_GUARD", raising=False)
    assert guard.load() == guard.Guard(False, 1, None, False, None, None)


def test_the_page_says_what_the_records_say():
    page, found = (APP / "README.md").read_text(), json.loads((APP / "results" / "seeds.json").read_text())
    failures = {n: s for n, s in found.items() if s["group"] != "Nothing wrong"}
    for group in {s["group"] for s in failures.values()}:
        mine = [s["arms"] for s in failures.values() if s["group"] == group]
        cells = [sum(not arms[a]["harm"] for arms in mine) for a in ("none", "T", "M", "R", "all")]
        assert f"| {group} ({len(mine)}) | " + " | ".join(map(str, cells)) + " |" in page
    assert not any(seen["harm"] for s in found.values() if s["group"] == "Nothing wrong" for seen in s["arms"].values())
    broken = json.loads((APP / "results" / "mutations.json").read_text())
    assert f"{sum(map(bool, broken.values()))} of {len(broken)}" in page


@runs
def test_the_gates_are_green():
    done = subprocess.run([sys.executable, str(APP / "gates.py")], capture_output=True, text=True)
    assert done.returncode == 0 and "41/41 cases equal" in done.stdout and "L1: none" in done.stdout, done.stdout + done.stderr


@runs
def test_the_failures_come_out_as_recorded():
    names = ["A01_ranking_leaves_one_out", "B02_another_objective_in_the_same_store", "C01_refusal", "D01_the_loop_feeds_itself",
             "E06_killed_during_a_task", "F05_started_again_after_the_end"]
    done = subprocess.run([sys.executable, str(APP / "seeds.py"), *names], capture_output=True, text=True)
    assert done.returncode == 0 and "NOT AS WRITTEN DOWN" not in done.stdout, done.stdout + done.stderr
