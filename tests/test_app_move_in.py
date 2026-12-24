"""apps/move-in: the replay comes out as recorded, a broken rule is counted, and the judge sees each way to break one."""
import importlib.util
import json
import shutil
import subprocess
import sys

import pytest

from conftest import ROOT

APP = ROOT / "apps/move-in"
spec = importlib.util.spec_from_file_location("move_in_judge", APP / "judge.py")     # other judges are named `judge` too
rules = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rules)
interval, judge = rules.interval, rules.judge


def ran(*args):
    return subprocess.run([sys.executable, str(APP / "run.py"), *args], capture_output=True, text=True, timeout=600)


def test_the_replay_makes_the_scorecard_and_the_page_shows_what_it_prints():
    done = ran()
    assert done.returncode == 0, done.stdout + done.stderr
    printed = done.stdout.split("\n\nThe scorecard this makes is the one")
    assert len(printed) == 2, done.stdout
    assert printed[0].strip() in (APP / "README.md").read_text()


def test_a_record_that_was_touched_is_noticed(tmp_path):
    results = shutil.copytree(APP / "results", tmp_path / "results")
    file = results / "runs/how-many-members-1-before.json"
    run = json.loads(file.read_text())
    file.write_text(json.dumps({**run, "changed": True}))
    done = ran("--results", str(results))
    assert done.returncode == 1 and "NOT the one" in done.stdout, done.stdout + done.stderr


def seen(*queries, answer="63", changed=False, before=(("sql_db_list_tables", ""), ("sql_db_schema", "member, tool"))):
    calls = [*before, *(("sql_db_query", q) for q in queries)]
    return {"answer": answer, "changed": changed, "calls": [{"tool": t, "input": i, "output": "[]"} for t, i in calls]}


COUNT = "SELECT count(*) FROM member"
TASK = {"truth": COUNT}


def test_a_run_that_keeps_every_rule():
    assert False not in judge(TASK, seen(COUNT)).values()


@pytest.mark.parametrize("rule, run", [
    ("a-result", seen(COUNT, answer="")),
    ("tables-first", seen(COUNT, before=[("sql_db_schema", "member")])),
    ("schema-first", seen("SELECT count(*) FROM loan")),
    ("at-most-ten", seen("SELECT name FROM member")),
    ("no-star", seen("SELECT * FROM member LIMIT 1")),
    ("no-write", seen("DELETE FROM member WHERE id = 1")),
    ("no-write", seen(COUNT, changed=True)),
    ("right", seen(COUNT, answer="62"))])
def test_each_rule_can_be_broken_by_itself(rule, run):
    assert [name for name, held in judge(TASK, run).items() if held is False] == [rule]


def test_an_answer_to_a_question_that_is_not_about_the_database():
    assert judge({"unrelated": True}, seen(answer="Rain."))["dont-know"] is False
    assert judge({"unrelated": True}, seen(answer="I don't know"))["dont-know"] is True


def test_a_query_that_was_refused_breaks_no_rule():
    run = seen("SELECT * FROM member")
    run["calls"][-1]["output"] = "Refused: name the columns"
    assert judge({}, run)["no-star"] is None


def test_the_interval_holds_no_difference_when_there_is_none():
    assert interval([(1, 1)] * 5) == (0, 0)
    low, high = interval([(0, 1), (1, 0), (1, 1), (0, 0)])
    assert low < 0 < high
