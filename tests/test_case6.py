"""bench/case6: what is counted as a miss, which one is told, and what is said of it. No model is called."""
import json
import os
import shutil
import sqlite3
import sys
import tarfile

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT))
from bench.case6 import desk, exam, single, sql  # noqa: E402

SEALED, PACKED = ROOT / "bench" / "case4" / "sealed", ROOT / "tests" / "fixtures" / "case6" / "desk-runs.tar.xz"


@pytest.fixture(scope="session")
def ran(tmp_path_factory):
    """Three worlds of case 4 the desk ran live, each twice: <world>-1 and <world>-2, as the driver left them."""
    folder = tmp_path_factory.mktemp("desk-runs")
    with tarfile.open(PACKED) as packed:
        packed.extractall(folder, filter="data")
    return folder


@pytest.fixture(params=["1", "2"])
def kept(request, tmp_path, ran):
    """The three sealed world-runs of the desk in case 4, first or second time, as `desk.py run` leaves a batch."""
    for world in ("s1", "s2", "s3"):
        os.symlink(ran / f"{world}-{request.param}", tmp_path / world)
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
    (tmp_path / "shop").mkdir()
    with sqlite3.connect(tmp_path / "shop" / "shop.sqlite") as db:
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
    with pytest.raises(sqlite3.DatabaseError):
        sql.rows(dbs, "shop", "DELETE FROM sale")


def test_the_parts_are_fixed_by_the_id_and_a_reference_that_does_not_run_is_left_out(dbs, tmp_path, capsys):
    bird = tmp_path / "bird.jsonl"
    ask = lambda n, q, db="shop": {"question_id": n, "db_id": db, "question": "?", "evidence": "", "SQL": q}       # noqa: E731
    bird.write_text("\n".join(json.dumps(ask(n, "SELECT n FROM sale")) for n in range(40)) + "\n" + json.dumps(ask(40, "SELECT x FROM sale")) +
                    "\n" + json.dumps(ask(41, "SELECT 1", "elsewhere")))
    sql.split(bird, dbs, tmp_path / "out", "practice")
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["practice.json"]             # the exam is not written with it
    sql.split(bird, dbs, tmp_path / "out", "exam")
    parts = {name: {i["id"] for i in json.loads((tmp_path / "out" / f"{name}.json").read_text())} for name in ("practice", "exam")}
    given = sql.part_of([ask(n, "") for n in range(41)])
    assert [list(given.values()).count(part) for part in ("practice", "exam", "closed")] == [12, 21, 8]
    assert not parts["practice"] & parts["exam"]
    assert len(parts["practice"]) + len(parts["exam"]) == 33 - (given[40] != "closed")
    said = capsys.readouterr().out
    assert ("no such column" in said) is (given[40] != "closed") and "its database is not here" in said


def test_the_largest_kind_of_mistake_and_in_it_the_steadiest_item_is_told(tmp_path, monkeypatch):
    """Eight items go wrong: three in one way, of which c does so every time it is asked again; four give no answer,
    which is the largest kind and cannot be told."""
    GROUP = dict(zip("abcdefgh", ["large"] * 3 + ["small"] + ["no answer"] * 4))
    items = [{"id": i, "input": {}} for i in "abcdefgh"]
    for i in items:
        (tmp_path / f"{i['id']}.json").write_text(json.dumps({"artifact": {"v": "bad"}, "usd": 0, "model_calls": 1}))
    judge = lambda item, artifact: None if artifact and artifact["v"] == "good" else {"group": GROUP[item["id"]], "said": item["id"], "expect": None if item["id"] > "d" else {}}   # noqa: E731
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


def test_a_judge_runs_the_query_itself_and_does_not_take_the_copied_mark(dbs):
    right = sql.TOOL.mark(sql.rows(dbs, "shop", "SELECT DISTINCT item FROM sale"))
    item = {"id": "q1", "mark": right, "rows": 3, "columns": 1, "input": {"db": "shop", "question": "Which?"}}
    assert sql.judge_on(dbs)(item, {"sql": "SELECT DISTINCT n FROM sale", "result_mark": right})["group"].startswith("the right shape")
    assert sql.judge_on(dbs)(item, {"sql": "SELECT gone FROM sale", "result_mark": right})["expect"] is None


# -- the exam

@pytest.fixture
def two(tmp_path):
    for name in ("was", "is"):
        shutil.copytree(ROOT / "projects" / "sql-agent", tmp_path / name)
    return tmp_path / "was", tmp_path / "is"


def change(package, old, new, file="agents/analyst.yaml"):
    text = (package / file).read_text()
    assert old in text
    (package / file).write_text(text.replace(old, new, 1))


LINE = "    3. Where"


def test_lines_added_to_a_prompt_and_a_case_added_at_the_end_are_allowed(two):
    was, now = two
    first = exam.same(was, now)
    assert (first["added"], first["not_allowed"]) == ({}, []) and first["digest"]["was"] == first["digest"]["is"]
    change(now, LINE, "    4. One line more.\n" + LINE)
    (now / "cases.yaml").write_text((now / "cases.yaml").read_text() + "- {id: more, payload: {}, expect: {}}\n")
    then = exam.same(was, now)
    assert (then["added"], then["not_allowed"]) == ({"agents/analyst.yaml": 1, "cases.yaml": 1}, [])
    assert then["digest"]["was"] == first["digest"]["was"] != then["digest"]["is"]


@pytest.mark.parametrize("file, old, new", [
    ("agents/analyst.yaml", "    3. Where", "    3. There where"),                        # a line of the prompt put otherwise
    ("agents/analyst.yaml", "max_steps: 12", "max_steps: 20"),                              # more room to work
    ("agents/analyst.yaml", "model: small", "model: careful"),                              # a larger model
    ("cases.yaml", "beans-in-all", "beans"),
    ("tools/sql.py", "SHOWN, SECONDS = 40, 20", "SHOWN, SECONDS = 80, 20"),
    ("agents/analyst.yaml", "    You have access to tools", "    You are good at this.\n    You have access to tools"),    # a line put into the old program's text
])
def test_anything_else_that_differs_is_named(two, file, old, new):
    change(two[1], old, new, file)
    assert len(exam.same(*two)["not_allowed"]) == 1


def test_a_file_in_one_of_the_two_only_is_named(two):
    (two[1] / "tools" / "more.py").write_text("")
    assert exam.same(*two)["not_allowed"] == ["tools/more.py is in one of the two only"]


def test_a_gain_is_one_only_when_the_pieces_agree_on_it():
    rows = lambda gains: [{"id": n, "in": n, "of": 8, "was": 4, "is": 4 + g} for n, g in enumerate(gains)]        # noqa: E731
    sure, luck = exam.pairs(rows([2, 3, 2, 1, 2, 3])), exam.pairs(rows([4, -3, 0, 1, -2, 3]))
    assert sure["a_gain"] and sure["gain_in_points"] == round(100 * 13 / 48, 1) and sure["better_on"] == 6
    assert not luck["a_gain"] and luck["gain_in_points"] > 0 and luck["worse_on"] == 2
    assert not exam.pairs(rows([0] * 6))["a_gain"]
    assert not exam.pairs(rows([2, 2, 2, 2]))["a_gain"] and exam.pairs(rows([2, 2, 2, 2, 2]))["a_gain"]              # four pieces are too few to say


def test_a_gain_is_judged_before_it_is_rounded():
    said = exam.pairs([{"id": n, "in": n, "of": 10_000, "was": 0, "is": 4} for n in range(6)])
    assert said["middle_95_of_the_gain"] == [0.0, 0.0] and said["a_gain"]


def test_items_of_one_piece_are_drawn_together():
    """Sixty questions on six databases, better on all of one and on none of the others: not a gain to rely on."""
    rows = [{"id": n, "in": n % 6, "was": 0, "is": int(n % 6 == 0)} for n in range(60)]
    assert exam.pairs([{**r, "in": r["id"]} for r in rows])["a_gain"] and not exam.pairs(rows)["a_gain"]


def test_the_desk_is_put_side_by_side_world_by_world(tmp_path, ran):
    for which in "12":
        (tmp_path / which).mkdir()
        for world in ("s1", "s2", "s3"):
            os.symlink(ran / f"{world}-{which}", tmp_path / which / world)
    said = exam.desk(SEALED, tmp_path / "1", tmp_path / "2")
    assert (said["items"], said["pieces"], said["was"], said["is"]) == (48 // 2, 3, 15, 19)
    assert said["worlds_where_every_fault_happened"] == {"was": 3, "is": 3}
    on = said["calls_on_the_side_of_the_data"]["was"]["crowd"]
    assert on == {"right": 22, "wrong": 3, "no call": 11}
    assert said["disagreements_nobody_planted"] == {"was": 1, "is": 0} and said["calls_made"]["was"] > 0 < said["fills_made"]["is"]


def test_the_questions_with_long_results_are_counted_apart(dbs, tmp_path):
    items = [{"id": f"q{n}", "mark": sql.TOOL.mark([(n,)]), "rows": 1 if n else 11, "columns": 1, "input": {"db": "shop", "question": "?"}} for n in range(3)]
    for name, right in (("was", 1), ("is", 2)):
        (tmp_path / name).mkdir()
        for i in items:
            n = int(i["id"][1:])
            (tmp_path / name / f"{i['id']}.json").write_text(json.dumps({"usd": .5, "artifact": {"sql": f"SELECT {n if 0 < n <= right else 99}", "result_mark": ""} if n else None}))
    said = sql.side_by_side(items, tmp_path / "was", tmp_path / "is", dbs)
    assert (said["by_question"]["was"], said["by_question"]["is"]) == (1, 2) and said["longer"]["items"] == 1
    assert said["right_result_of_at_most_ten_rows"]["is"] == 2
    assert said["wrong_by_kind"] == {"no answer": {"was": 1, "is": 1}, "the right shape and other values": {"was": 1, "is": 0}}
    assert said["right_by_database"] == {"shop": {"of": 3, "was": 1, "is": 2}} and said["usd"] == {"was": 1.5, "is": 1.5}


@pytest.mark.parametrize("query", ["VACUUM INTO '{dbs}/copy.db'", "ATTACH '{dbs}/other.db' AS o", "PRAGMA journal_mode=wal", "DELETE FROM sale",
                                   "WITH old AS (SELECT 1) DELETE FROM sale", "/* only reads */ INSERT INTO sale VALUES ('tea', 1)"])
def test_the_judge_runs_nothing_but_a_query_that_reads(dbs, query):
    before = {p: p.read_bytes() for p in dbs.rglob("*") if p.is_file()}
    with pytest.raises(sqlite3.DatabaseError, match="not authorized|authorization denied"):
        sql.rows(dbs, "shop", query.format(dbs=dbs))
    assert {p: p.read_bytes() for p in dbs.rglob("*") if p.is_file()} == before
    item = {"id": "q1", "mark": "", "rows": 1, "columns": 1, "input": {"db": "shop", "question": "?"}}
    assert sql.judge_on(dbs)(item, {"sql": query.format(dbs=dbs), "result_mark": ""})["group"] == "does not run for the judge"


def test_a_query_that_only_reads_runs_whatever_it_is_made_of(dbs):
    walk = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 3) SELECT upper(item), sum(n) OVER () FROM sale, n WHERE i = 1"
    assert len(sql.rows(dbs, "shop", walk)) == 4 and sql.rows(dbs, "shop", "/* the lot */ SELECT count(*) FROM sale") == [(4,)]


@pytest.mark.parametrize("query, held", [("WHERE a <> ''", True), ("WHERE a > 0 AND b", True), ("WHERE NULLIF(a, '') = 1", True),
                                         ("WHERE a > 0.3", False), ("WHERE a > 05", False), ("COALESCE(a, 0)", False), ("WHERE a > 10", False)])
def test_the_words_that_keep_out_empty_or_zero(query, held):
    assert bool(sql.KEEPS_OUT.search(query)) is held
