"""bench/case6/many.py and projects/package-improver: a change found from all wrong answers and tried on many items.
No model is called: the improver's change set is recorded, and the answers of the agent are made up here."""
import json
import shutil
import sqlite3
import sys

import pytest
import yaml
from conftest import ROOT, run_case

sys.path.insert(0, str(ROOT))
from bench.case6 import exam, many, single, sql  # noqa: E402

PACKAGE = ROOT / "projects" / "sql-agent"
AGENT, TOOLS = "tree/target/agents/analyst.yaml", "tree/target/tooluse.yaml"
LOOK = "import sys\nprint(sys.argv[1])\n"
ENTRY = '  - {name: look, kind: script, script: tools/look.py, sha256: "0", argv: [python3, "{script}", "{db}"], args: {db: "^[a-z]+$"}, max_chars: 900, timeout_s: 20}\n'
RIGHT, WRONG = "SELECT DISTINCT item FROM sale", "SELECT count(*) FROM sale"
IDS = [f"q{n:03d}" for n in range(12)]


@pytest.fixture
def shop(tmp_path, monkeypatch):
    dbs = tmp_path / "dbs"
    (dbs / "shop" / "shop_description").mkdir(parents=True)
    with sqlite3.connect(dbs / "shop" / "shop.sqlite") as db:
        db.executescript("CREATE TABLE sale (item TEXT, unit_price REAL); INSERT INTO sale VALUES ('tea', 1), ('Green Oil', 0);")
    db.close()
    (dbs / "shop" / "shop_description" / "sale.csv").write_text("item,what was sold\n")
    monkeypatch.setenv("CASE3_LEDGER", str(tmp_path / "ledger.jsonl"))
    (tmp_path / "ledger.jsonl").write_text('{"who": "carried", "usd": 40.0}\n')
    monkeypatch.setattr(single, "CAP_USD", 100.0)
    return dbs


@pytest.fixture
def items(shop):
    mark = sql.TOOL.mark(sql.rows(shop, "shop", RIGHT))
    return [{"id": i, "mark": mark, "rows": 2, "columns": 1, "input": {"db": "shop", "question": f"What is sold, {i}?", "evidence": ""}} for i in IDS]


def answers(out, rights, calls=5):
    """As `single.run` leaves a pass: RIGHTS are the ids answered right; the last id is not answered at all."""
    out.mkdir(parents=True, exist_ok=True)
    for i in IDS:
        artifact = None if i == IDS[-1] and i not in rights else {"sql": RIGHT if i in rights else WRONG, "result_mark": ""}
        (out / f"{i}.json").write_text(json.dumps({"id": i, "artifact": artifact, "usd": 0.01, "model_calls": calls}))


def base(out, *passes):
    for n, rights in enumerate(passes, 1):
        answers(out / f"pass{n}", rights)
    return out


def changed(causes=None, tool=LOOK, entry=ENTRY, prompt=("    3. Where", "    3. Look first.\n    4. Where"), listed=True, agent=None):
    """A change set of the improver, as a recorded reply."""
    text = agent or (PACKAGE / "agents/analyst.yaml").read_text()
    text = text.replace(*prompt, 1)
    if listed:
        text = text.replace("ask.tuner]", "ask.tuner, look]")
    said = causes if causes is not None else [{"name": "does not look", "why": "it guesses", "items": IDS[4:], "change": "a tool that looks"}]
    return {"improver": [{"files": {"causes.json": json.dumps({"causes": said}), "tree/target/tools/look.py": tool,
                                    TOOLS: (PACKAGE / "tooluse.yaml").read_text() + entry, AGENT: text}}]}


@pytest.fixture
def a_round(shop, items, tmp_path, monkeypatch):
    """One round on made-up answers: before, the first four are right each time; after, RIGHTS says what each pass gets."""
    def go(replies, *rights, kept=()):
        asked = []

        def run(package, some, out, agent, budget, jobs, who, world=None):
            if not out.exists():
                asked.append((package, who))
                answers(out, rights[int(out.name[-1]) - 1])
        monkeypatch.setattr(single, "run", run)
        monkeypatch.setattr(many, "kept_cases", lambda *_: list(kept))
        said = many.one_round(PACKAGE, items, {i: RIGHT for i in IDS}, shop, base(tmp_path / "base", IDS[:4], IDS[:4]), tmp_path / "r1", [], replies=replies)
        return said, asked
    return go


def test_a_change_that_is_better_each_time_is_taken_and_goes_in_only_where_it_was_made(a_round, tmp_path):
    said, asked = a_round(changed(), IDS[:9], IDS[:10])
    assert said["taken"] and said["passes"] == 2 and said["tools_brought"] == ["look"] and len(asked) == 2
    assert (said["trial"]["was"], said["trial"]["is"], said["trial"]["items"]) == (8, 19, 24)
    assert said["by_cause"]["does not look"] == {"answers": 16, "right_before": 0, "right_after": 11, "spoilt": []}
    assert said["by_cause"]["(right every time before)"]["right_after"] == 8
    package = tmp_path / "package"
    shutil.copytree(PACKAGE, package)
    assert set(many.write(package, tmp_path / "r1")) == {"agents/analyst.yaml", "tools/look.py", "tooluse.yaml"}
    assert exam.digest(package) == said["digest"] != exam.digest(PACKAGE)
    with pytest.raises(many.PackageError):                                    # it is not the package the change was made from any more
        many.write(package, tmp_path / "r1")


def test_a_change_that_is_no_better_the_first_time_is_not_asked_again(a_round):
    said, asked = a_round(changed(), IDS[:4], IDS)
    assert not said["taken"] and said["passes"] == 1 and len(asked) == 1


def test_a_gain_that_may_be_chance_is_not_taken_and_what_it_spoilt_is_named(a_round):
    said, _ = a_round(changed(), IDS[1:6], IDS[1:6])                            # two won, one lost
    assert not said["taken"] and said["passes"] == 2 and said["trial"]["gain_in_points"] > 0
    assert said["by_cause"]["(right every time before)"]["spoilt"] == [IDS[0]]
    told = many.told_after([said])
    assert "not taken" in told and f"worse on {IDS[0]}" in told and "Look first." in told
    assert "Look first." not in many.told_after([{**said, "taken": True}])


def test_a_change_that_loses_a_kept_case_is_not_taken(a_round):
    said, _ = a_round(changed(), IDS, IDS, kept=("beans-in-all",))
    assert not said["taken"] and said["kept_cases_lost"] == ["beans-in-all"]


@pytest.mark.parametrize("what, why", [
    ({"causes": [{"name": "a", "why": "b", "items": IDS[4:7], "change": "c"}]}, "stand under no cause"),
    ({"causes": [{"name": "a", "why": "b", "items": IDS[4:] + IDS[4:5], "change": "c"}]}, "more than one cause"),
    ({"causes": [{"name": "a", "why": "b", "items": IDS, "change": "c"}]}, "no item of wrong.md"),
    ({"causes": [{"name": "a", "items": IDS[4:]}]}, "does not read as"),
    ({"tool": "def ("}, "does not compile"),
    ({"tool": "print('unit_price')\n"}, "names that belong to the practice items: unit_price"),
    ({"prompt": ("    3. Where", "    3. Green Oil is not sold.\n    4. Where")}, "names that belong to the practice items: Green Oil"),
    ({"prompt": ("{observations}", "")}, "the mark {observations} stands there 0 times"),
])
def test_a_change_that_is_not_handed_in_whole_is_refused_by_the_improvers_own_check(a_round, what, why, monkeypatch):
    monkeypatch.setitem(globals(), "RIGHT", "SELECT DISTINCT item FROM sale WHERE item <> 'Green Oil' OR 1")
    said, asked = a_round(changed(**what), IDS, IDS)
    assert not said["taken"] and why in said["refused"] and not asked


@pytest.mark.parametrize("agent, why", [
    (("max_steps: 12", "max_steps: 30"), "how an agent acts, beyond its prompt"),
    (("model: small", "model: careful"), "what an agent reads, writes and runs on"),
    (("check: oracle", "check: fields"), "role, criteria and improvement loop"),
])
def test_what_is_the_owners_to_change_ends_the_try(a_round, agent, why):
    text = (PACKAGE / "agents/analyst.yaml").read_text()
    assert agent[0] in text
    said, asked = a_round(changed(agent=text.replace(*agent, 1)), IDS, IDS)
    assert not said["taken"] and why in said["refused"] and not asked


def test_the_improver_sees_every_wrong_answer_beside_the_right_one_and_nothing_that_judges(shop, items, tmp_path):
    runs = many.tally(items, base(tmp_path / "base", IDS[:4], IDS[1:5]), 2, sql.judge_on(shop))
    assert [runs[i]["right"] for i in IDS[:6]] == [1, 2, 2, 2, 1, 0]
    world = many.lay_out(PACKAGE, items, runs, {i: RIGHT for i in IDS}, shop, 2, tmp_path / "at", "## What was tried before\n\nnothing")
    text = (world / "wrong.md").read_text()
    assert text.count("\n## q") == 9 and "## q000, right 1 of 2 times" in text and "## q001" not in text
    assert WRONG in text and "gives 1 rows: (2,)" in text and RIGHT in text and "gives 2 rows: ('tea',) ('Green Oil',)" in text
    assert "no query" in text and "What was tried before" in text and max(map(len, text.splitlines())) < 2000
    names = json.loads((world / "names.json").read_text())
    assert names["items"] == [i for i in IDS if runs[i]["right"] < 2] and "unit_price" in names["names"] and "item" not in names["names"]
    assert (world / "seen/shop/shop_description/sale.csv").exists() and not list(world.rglob("*.sqlite"))
    assert "shop: shop.sqlite" in (world / "seen/FOLDERS.txt").read_text()
    assert not list(world.rglob("oracles")) and not list(world.rglob("cases.yaml"))


def test_the_improver_is_told_nothing_of_databases_in_its_prompt():
    prompt = yaml.safe_load((many.IMPROVER / "agents/improver.yaml").read_text())["act"]["prompt"].lower()
    for word in ("sql", "database", "column", "table", "null", "empty", "zero", "limit", "description"):
        assert word not in prompt


def test_names_of_the_practice_items_are_those_no_other_text_would_hold(shop, items, monkeypatch, tmp_path):
    words = tmp_path / "words"
    words.write_text("item\nsale\ncolour\n")
    monkeypatch.setattr(many, "WORDS", words)
    right = {i: "SELECT 1 WHERE item = 'Green Oil' OR item = '' OR item LIKE '%Tea%' OR item = 'items' OR item = 'dkny'" for i in IDS}
    assert many.names_of(items, right, shop, "the package says shop") == ["Green Oil", "dkny", "unit_price"]


def test_the_exam_counts_every_pass_and_gives_both_intervals(shop, items, tmp_path):
    was, now = base(tmp_path / "was", IDS[:4], IDS[:4], IDS[:3]), base(tmp_path / "is", IDS[:9], IDS[:8], IDS)
    said = many.side_by_side(items, was, now, shop)
    assert (said["by_question"]["was"], said["by_question"]["is"], said["by_question"]["items"]) == (11, 29, 36)
    assert said["by_question"]["a_gain"] and said["by_question"]["pieces"] == 12
    assert said["by_database"]["pieces"] == 1 and not said["by_database"]["a_gain"]              # one database shows nothing over databases
    assert said["no_answer_in_each_pass"] == {"was": [1, 1, 1], "is": [1, 1, 0]} and said["usd"] == {"was": 0.36, "is": 0.36}


def test_no_run_is_started_past_what_the_round_may_spend(shop, monkeypatch, tmp_path):
    many.held_to_the_cap(many.started_at())
    assert single.CAP_USD == 60.0
    single.charge("sql2/x", 20.0)
    with pytest.raises(SystemExit, match="cap"):
        single.ask(PACKAGE, tmp_path / "state", {"id": "q", "input": {}}, "analyst", sql.BUDGET, "w")


def test_a_round_is_not_started_when_the_exam_could_not_be_paid_for_after_it(shop, items, monkeypatch, tmp_path, capsys):
    (tmp_path / "items.json").write_text(json.dumps(items))
    single.charge("sql2/x", 8.5)
    monkeypatch.setattr(sys, "argv", ["many.py", "round", str(tmp_path / "items.json"), "--dbs", str(shop), "--package", str(PACKAGE), "--runs", "x", "--work", "y"])
    assert many.main() == 3 and "not started" in capsys.readouterr().out


def test_a_kept_case_is_asked_twice_before_it_counts_as_lost(shop, monkeypatch):
    marks = {c["id"]: c["expect"]["artifact"]["result_mark"] for c in yaml.safe_load((PACKAGE / "cases.yaml").read_text())}
    said = []

    def ask(package, state, item, agent, budget, who, world=None):
        said.append(item["id"])
        first = said.count(item["id"]) == 1
        return {"artifact": None if first else {"result_mark": marks[item["id"]] if item["id"] == "beans-in-all" else "other"}}
    monkeypatch.setattr(single, "ask", ask)
    assert many.kept_cases(PACKAGE, shop, "w") == ["beds-never-harvested"] and len(said) == 4


def test_the_owners_notes_are_laid_beside_each_database_as_text(shop, tmp_path):
    notes = tmp_path / "notes" / "shop" / "database_description"
    notes.mkdir(parents=True)
    (notes / "sale.csv").write_bytes("﻿item,what\n".encode())
    (notes / "old.csv").write_bytes("café\n".encode("cp1252"))
    many.describe(tmp_path / "notes", shop)
    assert (shop / "shop/shop_description/sale.csv").read_text() == "item,what\n" and (shop / "shop/shop_description/old.csv").read_text() == "café\n"


def test_the_improvers_own_case_runs_on_its_recorded_change(tmp_path):
    _, out = run_case(many.IMPROVER, tmp_path / "state", "a-till-that-counts-returns-twice")
    assert out.status == "accepted" and out.artifact["written"] == ["causes.json", "tree/target/agents/clerk.yaml"]
