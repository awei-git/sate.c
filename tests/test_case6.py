"""bench/case6: what is counted as a miss, which one is told, and what is said of it. No model is called."""
import json
import os
import sqlite3
import sys

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT))
from bench.case6 import desk, single, sql  # noqa: E402

SEALED, RAN = ROOT / "bench" / "case4" / "sealed", ROOT / "bench" / "case4" / "results" / "sealed" / "C"


@pytest.fixture(params=["1", "2"])
def kept(request, tmp_path):
    """The three sealed world-runs of the desk in case 4, first or second time, as `desk.py run` leaves a batch."""
    for world in ("s1", "s2", "s3"):
        os.symlink(RAN / f"{world}-{request.param}", tmp_path / world)
    return request.param, tmp_path


def test_the_desks_misses_are_those_of_case_4_and_each_has_a_name(kept):
    which, out = kept
    came_up = desk.table(SEALED, out)["total"]["came_up"]
    misses = desk.missed(SEALED, out)
    assert came_up == {"1": 15, "2": 19}[which]                             # 34 of 48 in case 4's table
    assert {m["agent"] for m in misses} == {"crowd-r1"} and len(misses) == 24 - came_up


def test_the_task_with_the_most_misses_of_the_agent_with_the_most_comes_first():
    miss = lambda agent, world, day: {"agent": agent, "world": world, "day": day, "said": None}      # noqa: E731
    assert desk.order([miss("micro-r1", "a", 1), miss("crowd-r1", "b", 2), miss("crowd-r1", "a", 3), miss("crowd-r1", "b", 2)]) == \
        [("crowd-r1", "b", 2), ("crowd-r1", "a", 3)]
    assert desk.order([]) == []


def test_what_is_told_says_what_was_wrong_here_and_how_often():
    wrong = [{"symbol": "AAAA", "points_to": "long", "said": None}, {"symbol": "BBBB", "points_to": "short", "said": "long"}]
    misses = [{"agent": "crowd-r1", "said": None}, {"agent": "crowd-r1", "said": "long"}, {"agent": "micro-r1", "said": None}]
    text = desk.told("crowd-r1", wrong, misses, 16)
    assert "On AAAA the data of this task points long and the data of the micro analyst points short; the answer makes no call on it." in text
    assert "the answer says long." in text
    assert "16 tasks and lost 2 disagreements: 1 times it made no call on the symbol, 1 times" in text


def test_the_two_functions_the_sql_oracle_shares_with_the_tool_are_the_same():
    tool, oracle = ((ROOT / "projects" / "sql-agent" / f).read_text() for f in ("tools/sql.py", "oracles/ran.py"))
    shared = tool[tool.index("def rows_of"):tool.index("def quoted")].strip()
    assert shared in oracle


@pytest.fixture
def dbs(tmp_path):
    with sqlite3.connect(tmp_path / "shop.sqlite") as db:
        db.executescript("CREATE TABLE sale (item TEXT, n REAL); INSERT INTO sale VALUES ('tea', 1), ('jam', 2), ('jam', 2), ('oil', 5);")
    db.close()
    return tmp_path


@pytest.mark.parametrize("query, same", [
    ("SELECT DISTINCT item FROM sale ORDER BY item DESC", True),              # another order, the same rows
    ("SELECT item FROM sale", True),                                          # a row given twice is one row
    ("SELECT item FROM sale LIMIT 1", False),
    ("SELECT item, n FROM sale", False),
])
def test_an_answer_is_right_when_it_gives_the_same_set_of_rows(dbs, query, same):
    mark = lambda q: sql.TOOL.mark(sql.rows(dbs, "shop", q))                 # noqa: E731
    item = {"id": "q1", "mark": mark("SELECT DISTINCT item FROM sale"), "rows": 3, "columns": 1, "input": {"db": "shop", "question": "Which?"}}
    said = sql.judge_on(dbs)(item, {"sql": query, "result_mark": mark(query)})
    assert (said is None) is same
    assert same or said["expect"] == {"artifact": {"result_mark": item["mark"]}}


def test_a_whole_number_is_the_same_as_text_makes_of_it_and_a_database_cannot_be_written(dbs):
    assert sql.TOOL.mark([(1.0,)]) == sql.TOOL.mark([(1,)]) != sql.TOOL.mark([("1",)])
    with pytest.raises(sqlite3.OperationalError):
        sql.rows(dbs, "shop", "DELETE FROM sale")


def test_the_halves_are_fixed_by_the_id_and_a_reference_that_does_not_run_is_left_out(dbs, tmp_path, capsys):
    bird = tmp_path / "bird.jsonl"
    ask = lambda n, q, db="shop": {"question_id": n, "db_id": db, "question": "?", "evidence": "", "SQL": q}       # noqa: E731
    bird.write_text("\n".join(json.dumps(ask(n, "SELECT n FROM sale")) for n in range(40)) + "\n" + json.dumps(ask(40, "SELECT x FROM sale")) +
                    "\n" + json.dumps(ask(41, "SELECT 1", "elsewhere")))
    sql.split(bird, dbs, tmp_path / "out")
    halves = {name: {i["id"] for i in json.loads((tmp_path / "out" / f"{name}.json").read_text())} for name in ("practice", "exam")}
    assert len(halves["practice"] | halves["exam"]) == 40 and not halves["practice"] & halves["exam"]
    assert min(map(len, halves.values())) >= 10 and "no such column" in capsys.readouterr().out


def test_the_largest_kind_of_mistake_and_in_it_the_steadiest_item_is_told(tmp_path, monkeypatch):
    """Four items go wrong: three in one way, of which c does so every time it is asked again."""
    items = [{"id": i, "input": {}} for i in "abcd"]
    for i in items:
        (tmp_path / f"{i['id']}.json").write_text(json.dumps({"artifact": {"v": "bad"}, "usd": 0, "model_calls": 1}))
    judge = lambda item, artifact: None if artifact["v"] == "good" else {"group": "small" if item["id"] == "d" else "large", "said": item["id"], "expect": {}}   # noqa: E731
    asked = {}

    def ask(package, state, item, *_):
        state.mkdir(parents=True, exist_ok=True)
        n = asked[item["id"]] = asked.get(item["id"], 0) + 1
        return {"run": f"{item['id']}-{n}", "status": "accepted", "artifact": {"v": "bad" if n <= {"a": 3, "b": 1, "c": 5}[item["id"]] else "good"}}

    class Reached(Exception):
        pass

    def build(package, state, **_):
        raise Reached(sorted(p.name for p in (tmp_path / "work" / "states").iterdir()))
    monkeypatch.setattr(single, "ask", ask)
    monkeypatch.setattr(single.build_multi_agents, "build", build)
    chosen = []
    monkeypatch.setattr(single.shutil, "copytree", lambda a, b: chosen.append(a.name))
    with pytest.raises(Reached):
        single.say(tmp_path, items, tmp_path, tmp_path / "work", judge, "agent", {}, "who", "Said.")
    assert chosen == ["c"] and asked == {"a": 5, "b": 5, "c": 5}
