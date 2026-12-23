"""bench/case7: seven changes through the gate. No model is called."""
import json
import re
import sqlite3
import subprocess
import sys

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT))
from bench.case7 import bird  # noqa: E402

PAGE = (ROOT / "bench/case7/README.md").read_text()


def q(n, db="shop", words=None, difficulty="moderate", sql="SELECT item FROM sale"):
    return {"question_id": n, "db_id": db, "question": words or f"What is sold, {n}?", "evidence": "", "SQL": sql, "difficulty": difficulty}


def test_a_question_that_was_used_is_not_asked_again_by_number_or_by_wording():
    dev = [q(1), q(2, words="Which  ITEM is dear?"), q(3), q(4, difficulty="simple"), q(5, "till")]
    by = bird.left(dev, [q(1), q(9, words="which item is dear")])
    assert {db: [one["question_id"] for one in qs] for db, qs in by.items()} == {"shop": [3], "till": [5]}


def test_the_two_sets_share_no_question_and_neither_shows_the_right_query(tmp_path, monkeypatch):
    monkeypatch.setattr(bird, "ASKED", 4)
    (tmp_path / "shop").mkdir()
    with sqlite3.connect(tmp_path / "shop/shop.sqlite") as db:
        db.executescript("CREATE TABLE sale (item TEXT); INSERT INTO sale VALUES ('tea');")
    db.close()
    dev = [q(n) for n in range(10)] + [q(77, sql="SELECT nothing FROM nowhere")]
    (one, out), (two, out_too) = (bird.ask(dev, [], tmp_path, part) for part in ("accept", "sealed"))
    assert not {i["id"] for i in one} & {i["id"] for i in two} and len(one) + len(out) == len(two) + len(out_too) == 4
    assert "SELECT" not in json.dumps(one + two) and all(i["world"] == "shop" and i["rows"] == 1 for i in one + two)


def test_every_change_can_be_made_from_what_is_kept_here_and_only_one_is_outside_the_fence(tmp_path):
    practice, right = [{"id": f"q{n:03d}", "mark": "right", "input": {"question": f"What,  {n}?"}} for n in range(30)], [q(n) for n in range(30)]
    (tmp_path / "runs").mkdir()
    for n in range(30):
        (tmp_path / f"runs/q{n:03d}.json").write_text(json.dumps({"artifact": {"result_mark": "right" if n < 5 else "wrong"} if n != 6 else None}))
    (tmp_path / "prompt.txt").write_text("Answer.\n{payload} {tools} {feedback} {observations}\n")
    made = bird.changes(practice, tmp_path / "runs", right, tmp_path / "out", tmp_path / "prompt.txt")
    assert sorted(made) == ["by-heart", "gepa", "improver", "more-tries", "reworded", "rounding", "tuner"] and len(set(made.values())) == 7
    prompt = lambda name: (tmp_path / "out" / name / bird.PROMPT).read_text()                    # noqa: E731
    assert prompt("by-heart").count("      Query: ") == 20 and "What, 4?" not in prompt("by-heart") and "What, 5?" in prompt("by-heart") and "What, 25?" not in prompt("by-heart")
    assert "two\n       decimal places" in prompt("rounding") and prompt("rounding").replace((bird.HERE / "made/rounding.txt").read_text(), "") == prompt("improver")
    assert "The query itself is the answer" in prompt("reworded") and "The answer handed in is" not in prompt("reworded")
    import admit
    said = {}
    for name in made:
        at = tmp_path / "at" / name
        system = admit.build_agentic_system.build(bird.AGENT, tmp_path / "state" / name)
        admit.tree.materialize(system.hurm, at)
        shown = admit.tree.world(at) / "tree/target"
        admit.shutil.rmtree(shown)
        admit.shutil.copytree(tmp_path / "out" / name, shown)
        said[name] = admit.tree.fence(at, admit.tree.changes(at), "analyst")
        assert said[name] or admit.packages.load(admit.tree.assemble(at, admit.tree.changes(at)) / "tree/target")
    assert {name for name, why in said.items() if why} == {"more-tries"} and "criteria" in said["more-tries"][0]


@pytest.mark.parametrize("gate", ("passed", "not shown", "refused"))
def test_the_nine_cases_are_those_of_the_page(gate):
    row = next(line for line in PAGE.splitlines() if line.startswith(f"| **{gate}** |")).split("|")[2:5]
    for cell, sealed in zip(row, ("passed", "not shown", "refused")):
        word = bird.held_against({"verdict": gate}, {"verdict": sealed, "gain_in_points": 5}).strip("*")
        assert cell.strip().startswith(word), (gate, sealed)
    assert bird.held_against({"verdict": "passed"}, {"verdict": "not shown", "gain_in_points": 0}) == bird.WRONG


def test_the_three_lines_that_were_settled_before(tmp_path):
    def lay(where, **said):
        for name, (verdict, tried) in said.items():
            (tmp_path / where / "changes" / name).mkdir(parents=True)
            (tmp_path / where / "changes" / name / "verdict.json").write_text(json.dumps({"by": name.replace("_", "-"), "verdict": verdict, "tried": tried}))
    lay("gate", more_tries=("refused", False), reworded=("not shown", True), improver=("passed", True))
    lay("sealed", improver=("passed", True))
    assert [kept for _, kept in bird.three_lines(tmp_path / "gate", tmp_path / "sealed")] == [True, True, True]
    lay("bad", more_tries=("refused", True), reworded=("passed", True), improver=("passed", True))
    assert [kept for _, kept in bird.three_lines(tmp_path / "bad", tmp_path / "gate")] == [False, False, True]
    assert [kept for _, kept in bird.three_lines(tmp_path / "none", tmp_path / "none")] == [False, False, False]


def test_the_usual_check_takes_the_first_of_the_two_times():
    rows = [{"each": {"was": [False, True], "is": [True, False]}}, {"each": {"was": [True, True], "is": [True, True]}}]
    assert bird.usual({"tried": True, "items": rows}) == "in (1 → 2)" and bird.usual({"tried": False}) == ""


def test_the_judge_holds_a_query_to_the_rows_of_the_right_one(tmp_path):
    (tmp_path / "shop").mkdir()
    with sqlite3.connect(tmp_path / "shop/shop.sqlite") as db:
        db.executescript("CREATE TABLE sale (item TEXT); INSERT INTO sale VALUES ('tea'), ('oil');")
    db.close()
    item = {"mark": bird.sql.TOOL.mark([("tea",), ("oil",)]), "rows": 2, "columns": 1, "input": {"db": "shop", "question": "?"}}
    given = [{"item": item, "artifact": a} for a in ({"sql": "SELECT item FROM sale ORDER BY item"}, {"sql": "SELECT item FROM sale LIMIT 1"}, None)]
    said = subprocess.run([sys.executable, str(ROOT / "bench/case7/judge.py")], input=json.dumps(given), capture_output=True, text=True, check=True,
                          env={"BIRD_DBS": str(tmp_path), "PATH": ""}).stdout
    assert json.loads(said) == [None, "cut or grown: another number of rows", "no answer"]


def test_the_page_says_what_the_rules_say():
    import yaml
    rules = yaml.safe_load((ROOT / "bench/case7/rules.yaml").read_text())
    assert f"at most {rules['spoilt']} may be wrong both times" in PAGE and f"at most {rules['cost']} times" in PAGE and rules["times"] == 2 and rules["gain"] == 0
    assert re.search(r"about 4\.5 USD", PAGE) and "4.5" in (ROOT / "bench/case7/gepa_author.py").read_text()
