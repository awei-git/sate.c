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


def test_the_simplest_check_takes_the_first_of_the_two_times():
    rows = [{"each": {"was": [False, True], "is": [True, False]}}, {"each": {"was": [True, True], "is": [True, True]}}]
    assert bird.simplest({"tried": True, "items": rows}) == "in (1 → 2)" and bird.simplest({"tried": False}) == ""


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


# -- what came out, counted again from what is kept

KEPT = ROOT / "bench/case7/results"
FLAT = " ".join(PAGE.split())
ORDER = ("tuner", "improver", "gepa", "rounding", "reworded", "by-heart")


@pytest.fixture(scope="module")
def came_out():
    return {name: json.loads((KEPT / f"{name}.json").read_text()) for name in ("gate", "sealed", "rounding-alone", "rounding-alone-sealed", "databases")}


def test_every_verdict_follows_from_its_counts_by_the_rules(came_out):
    import admit
    import yaml
    rules = {"never": [], **yaml.safe_load((ROOT / "bench/case7/rules.yaml").read_text())}
    alone = [came_out["rounding-alone"], came_out["rounding-alone-sealed"]]
    for said in [*came_out["gate"]["verdicts"].values(), *came_out["sealed"]["verdicts"].values(), *alone]:
        if said["tried"]:
            assert all(r["was"] == sum(r["each"]["was"]) and r["is"] == sum(r["each"]["is"]) and r["of"] == 2 for r in said["items"])
            again = admit.verdict(said["items"], rules)
            assert again == {key: said[key] for key in again}
    for part, questions in (("gate", 89), ("sealed", 91)):
        assert all(len(said["items"]) == questions for said in came_out[part]["verdicts"].values() if said["tried"])
    assert not {r["id"] for r in came_out["gate"]["verdicts"]["gepa"]["items"]} & {r["id"] for r in came_out["sealed"]["verdicts"]["gepa"]["items"]}


def test_the_answers_cost_what_the_verdicts_say(came_out):
    for part in ("gate", "sealed"):
        for name, said in came_out[part]["verdicts"].items():
            for version, key in (("as it was moved in", "was_usd"), (name, "is_usd")) if said["tried"] else ():
                given = came_out[part]["answers"][version]
                assert abs(sum(a["usd"] for both in given.values() for a in both) - sum(r[key] for r in said["items"])) < 0.001


def test_the_two_tables_are_the_records(came_out):
    for part, column in (("gate", None), ("sealed", "gate")):
        for name in ORDER:
            said = came_out[part]["verdicts"][name]
            low, high = said["middle_95_of_the_gain"]
            held = bird.held_against(came_out["gate"]["verdicts"][name], said).strip("*") if column else None
            row = (f"| `{name}` | " + (f"{came_out['gate']['verdicts'][name]['verdict']} | " if column else "") + f"**{said['verdict']}** | {said['right']['was']} → {said['right']['is']} | "
                   f"{said['gain_in_points']:+.1f} ({low:.1f} to {high:.1f}) | {len(said['spoilt'])} of {said['right_every_time_before']} | {said['times_the_cost']:.2f} times |"
                   + (f" {held} |" if column else ""))
            assert row in PAGE.splitlines(), row
        assert not came_out["gate"]["verdicts"]["more-tries"]["tried"] and "more-tries" not in came_out["sealed"]["verdicts"]
    assert all(kept for _, kept in bird.three_lines(KEPT / "gate.json", KEPT / "sealed.json"))
    for name in ORDER:
        assert f"| `{name}` | {bird.simplest(came_out['gate']['verdicts'][name])} | {bird.simplest(came_out['sealed']['verdicts'][name])} |" in PAGE.splitlines()


def test_what_the_page_says_beside_the_tables(came_out):
    from admit import interval
    gate, sealed = (came_out[part]["verdicts"] for part in ("gate", "sealed"))
    alone, too = came_out["rounding-alone"], came_out["rounding-alone-sealed"]
    assert (alone["right"]["was"], alone["right"]["is"], too["right"]["was"], too["right"]["is"]) == (95, 82, 106, 97) and "95 → 82 at the gate and 106 → 97 on the sealed" in FLAT
    assert alone["verdict"] == too["verdict"] == "refused" and too["middle_95_of_the_gain"][1] == 0 and alone["middle_95_of_the_gain"] == [-14.0, -0.6]
    first, second = (sum(r["each"]["was"][k] for r in gate["gepa"]["items"]) for k in (0, 1))
    assert f"it got {first} right the first time and {second} the second" in FLAT
    improver = {r["id"]: r["is"] for part in (gate, sealed) for r in part["improver"]["items"]}
    broken = gate["rounding"]["spoilt"] + sealed["rounding"]["spoilt"]
    assert f"Of the {len(broken)} it broke in all, {sum(improver[i] > 0 for i in broken)} are questions the improver" in FLAT
    low = lambda name: [round(interval([{**r, "in": came_out["databases"][r["id"]]} for r in part[name]["items"]])[0], 1) for part in (gate, sealed)]     # noqa: E731
    for name in ("tuner", "improver", "gepa"):
        a, b = low(name)
        assert f"`{name}` {a} and {b}" in FLAT
    assert f"would be above it too ({low('by-heart')[0]})" in FLAT
    before = sum(v for k, v in json.loads((KEPT / "before.json").read_text()).items() if k.endswith("USD"))
    books = [came_out[part]["ledger"] for part in ("gate", "sealed")]
    assert f"{sum(b['tries'] for b in books):,} tries" in FLAT and f"{sum(b['tries'] for b in books) - 538:,} of them" in FLAT and not any(b["of_unknown_price"] for b in books)
    assert [f"{b['usd']:.2f}" for b in books] == ["10.90", "10.90"] and f"{before + sum(b['usd'] for b in books):.2f} USD of the 30: {before:.2f} for" in FLAT
    assert came_out["sealed"]["held_to"]["items"].startswith("084ef1f97cee8b3e") and came_out["gate"]["held_to"]["items"].startswith("acf9dcf75df6b339")
    assert [sum(r["each"][k][1] for r in sealed["reworded"]["items"]) for k in ("was", "is")] == [43, 42] and "kept out (43 → 42)" in FLAT
    without = {**came_out["gate"]["verdicts"]["rounding"]}
    assert without["middle_95_of_the_gain"][0] < 0 and "Without that rule it would have been `not shown`" in FLAT


def test_the_front_page_gives_case_7_as_its_records_have_it(came_out):
    front = (ROOT / "README.md").read_text()
    gate, sealed = (came_out[part]["verdicts"] for part in ("gate", "sealed"))
    rows = {"tuner": "The first round's of case 6", "improver": "The second round's of case 6", "gepa": "A new prompt", "rounding": 'The second round\'s, and "round to two decimals"',
            "reworded": "The same instructions in other words", "by-heart": "Twenty practice questions learned by heart"}
    for name, words in rows.items():
        row = next(line for line in front.splitlines() if line.startswith(f"| {words} |"))
        for said in (gate[name], sealed[name]):
            assert f"| {said['verdict']}, {said['right']['was']} → {said['right']['is']}" in row, (name, row)
        assert row.endswith(f"| {bird.held_against(gate[name], sealed[name]).strip('*')} |")
    assert f"{len(gate['rounding']['spoilt'])} of {gate['rounding']['right_every_time_before']} questions that always worked never do now" in front
    assert all(bird.simplest(said).startswith("in") for said in sealed.values()) and bird.simplest(gate["rounding"]).startswith("in")
