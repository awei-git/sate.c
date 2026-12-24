"""bench/case6/many.py and projects/package-improver: a change found from all wrong answers and tried on many items.
No model is called: the improver's change set is recorded, and the answers of the agent are made up here."""
import json
import shutil
import sqlite3
import subprocess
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
    (tmp_path / "ledger.jsonl").write_text('{"who": "carried/before", "usd": 40.0}\n')
    monkeypatch.setattr(single, "CAP_USD", 100.0)
    (tmp_path / "words").write_text("item\nsale\ncolour\nshop\n")
    monkeypatch.setattr(many, "WORDS", tmp_path / "words")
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


def changed(causes=None, tool=LOOK, entry=ENTRY, path="tools/look.py", prompt=("    3. Where", "    3. Look first.\n    4. Where"), listed=True, agent=None, gone=None):
    """A change set of the improver, as a recorded reply."""
    text = agent or (PACKAGE / "agents/analyst.yaml").read_text()
    text = text.replace(*prompt, 1)
    if listed:
        text = text.replace("ask.tuner]", "ask.tuner, look]")
    kept = "".join(line for line in (PACKAGE / "tooluse.yaml").read_text().splitlines(True) if not gone or f"name: {gone}," not in line)
    said = causes if causes is not None else [{"name": "does not look", "why": "it guesses", "items": IDS[4:], "change": "a tool that looks"}]
    return {"improver": [{"files": {"causes.json": json.dumps({"causes": said}), f"tree/target/{path}": tool,
                                    TOOLS: kept + entry, AGENT: text}}]}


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
    assert said["by_cause"]["does not look"] == {"items": 8, "right_before": [0, 16], "right_after": [11, 16]}
    assert said["by_cause"]["(right every time before)"] == {"items": 4, "right_before": [8, 8], "right_after": [8, 8], "spoilt": []}
    package = tmp_path / "package"
    shutil.copytree(PACKAGE, package)
    (tmp_path / "r1" / "round.json").write_text(json.dumps(said, default=str))
    assert set(many.write(package, [tmp_path / "r1"])) == {"agents/analyst.yaml", "tools/look.py", "tooluse.yaml"}
    assert exam.digest(package) == said["digest"] != exam.digest(PACKAGE)
    with pytest.raises(many.PackageError):                                    # it is not the package the change was made from any more
        many.write(package, [tmp_path / "r1"])


def test_the_changes_of_two_rounds_go_into_the_package_one_after_the_other(shop, items, a_round, tmp_path):
    first, _ = a_round(changed(), IDS[:8], IDS[:8])
    more = (tmp_path / "r1/at/sealed/tree/target/agents/analyst.yaml").read_text().replace("Look first.", "Look twice.")
    second = {"improver": [{"files": {"causes.json": json.dumps({"causes": [{"name": "c", "why": "w", "items": IDS[8:], "change": "x"}]}), AGENT: more}}]}
    shutil.rmtree(tmp_path / "r2", ignore_errors=True)
    for n in (1, 2):                                                          # its answers are there already: nothing is asked
        answers(tmp_path / "r2/runs" / f"pass{n}", IDS)
    then = many.one_round(many.Path(first["candidate"]), items, {i: RIGHT for i in IDS}, shop, tmp_path / "r1/runs", tmp_path / "r2", [first], replies=second)
    for name, said in (("r1", first), ("r2", then)):
        (tmp_path / name / "round.json").write_text(json.dumps(said, default=str))
    assert (then["trial"]["was"], then["trial"]["is"], then["taken"]) == (16, 24, True)
    package = tmp_path / "package"
    shutil.copytree(PACKAGE, package)
    with pytest.raises(many.PackageError):                                    # the second alone, on a package without the first
        many.write(package, [tmp_path / "r2"])
    many.write(package, [tmp_path / "r1", tmp_path / "r2"])
    assert exam.digest(package) == then["digest"] and "Look twice." in (package / "agents/analyst.yaml").read_text()


def test_a_change_that_was_not_taken_is_not_written(tmp_path):
    (tmp_path / "round.json").write_text('{"taken": false}')
    with pytest.raises(SystemExit, match="only a change that was taken"):
        many.write(tmp_path, [tmp_path])


def test_a_change_that_is_no_better_the_first_time_is_not_asked_again_and_what_is_said_is_of_that_time(a_round):
    said, asked = a_round(changed(), IDS[1:5], IDS)
    assert not said["taken"] and said["passes"] == 1 and len(asked) == 1
    assert said["trial"] == {"was_in_100": 33.3, "is_in_100": 33.3, "a_gain": False}
    assert said["by_cause"]["does not look"]["right_after"] == [1, 8]
    assert said["by_cause"]["(right every time before)"] == {"items": 4, "right_before": [8, 8], "right_after": [3, 4], "spoilt": [IDS[0]]}
    assert "right 0 of 16 answers before, 1 of 8 after" in many.told_after([said])


def test_a_gain_that_may_be_chance_is_not_taken_and_what_it_spoilt_is_named(a_round):
    said, _ = a_round(changed(), IDS[1:6], IDS[1:6])                            # two won, one lost
    assert not said["taken"] and said["passes"] == 2 and said["trial"]["gain_in_points"] > 0
    assert said["by_cause"]["(right every time before)"]["spoilt"] == [IDS[0]]
    told = many.told_after([said])
    assert "not taken" in told and f"not right every time any more: {IDS[0]}" in told and "Look first." in told
    assert "Look first." not in many.told_after([{**said, "taken": True}])


def test_an_item_that_was_right_every_time_is_spoilt_when_it_is_not_right_every_time(a_round):
    said, _ = a_round(changed(), IDS, IDS[1:])
    assert said["taken"] and said["by_cause"]["(right every time before)"]["spoilt"] == [IDS[0]]


def test_a_change_that_loses_a_kept_case_is_not_taken(a_round):
    said, _ = a_round(changed(), IDS, IDS, kept=("beans-in-all",))
    assert not said["taken"] and said["kept_cases_lost"] == ["beans-in-all"]


@pytest.mark.parametrize("what, why", [
    ({"causes": [{"name": "a", "why": "b", "items": IDS[4:7], "change": "c"}]}, "stand under no cause"),
    ({"causes": [{"name": "a", "why": "b", "items": IDS[4:] + IDS[4:5], "change": "c"}]}, "more than one cause"),
    ({"causes": [{"name": "a", "why": "b", "items": IDS, "change": "c"}]}, "no item of wrong.md"),
    ({"causes": [{"name": "a", "items": IDS[4:]}]}, "does not read as"),
    ({"causes": [{"name": "a", "why": "b", "items": some, "change": "c"} for some in (IDS[4:6], IDS[6:])]}, "two causes have one name"),
    ({"entry": ENTRY.replace("tools/look.py", "tools/sql.py")}, "give it a file of its own"),
    ({"entry": ENTRY.replace("tools/look.py", "tools/gone.py")}, "there is no such file"),
    ({"gone": "sql_db_list_tables"}, "the tool sql_db_list_tables is gone"),
    ({"entry": "  - {name: [\n"}, "does not read as a list of tools"),
    ({"tool": "def ("}, "does not compile"),
    ({"tool": "print('unit_price')\n"}, "names that belong to the practice items: unit_price"),
    ({"prompt": ("    3. Where", "    3. Green Oil is not sold.\n    4. Where")}, "names that belong to the practice items: Green Oil"),
    ({"prompt": ("{observations}", "")}, "the mark {observations} stands there 0 times"),
])
def test_a_change_that_is_not_handed_in_whole_is_refused_by_the_improvers_own_check(a_round, what, why, monkeypatch):
    monkeypatch.setitem(globals(), "RIGHT", "SELECT DISTINCT item FROM sale WHERE item <> 'Green Oil' OR 1")
    said, asked = a_round(changed(**what), IDS, IDS)
    assert not said["taken"] and why in said["refused"] and not asked


def test_a_change_that_changes_nothing_is_refused(a_round):
    same = {"improver": [{"files": {"causes.json": changed()["improver"][0]["files"]["causes.json"]}}]}
    said, asked = a_round({"improver": same["improver"] * 2}, IDS, IDS)
    assert "nothing in the package was changed" in said["refused"] and said["refused"].startswith("the improver's run ended") and not asked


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


def test_names_of_the_practice_items_are_those_no_other_text_would_hold(shop, items):
    right = {i: "SELECT 1 WHERE item = 'Green Oil' OR item = '' OR item LIKE '%Tea%' OR item = 'items' OR item = 'dkny'" for i in IDS}
    assert many.names_of(items, right, shop, "the package says shop") == ["Green Oil", "dkny", "unit_price"]


def test_the_exam_holds_the_last_one_against_the_first_and_shows_what_this_round_added(shop, items, tmp_path):
    was, one, last = base(tmp_path / "was", IDS[:4], IDS[:4]), base(tmp_path / "one", IDS[:8], IDS[:8]), base(tmp_path / "last", IDS[:9], IDS)
    said = many.side_by_side(items, was, one, last, shop)
    first, second = said["the last one against"]["moved in"], said["the last one against"]["after round one"]
    assert (first["by_question"]["was"], first["by_question"]["is"], first["by_question"]["items"], first["by_question"]["pieces"]) == (8, 21, 24, 12)
    assert (second["by_question"]["was"], second["by_question"]["is"]) == (16, 21) and said["passed"] and said["questions"] == 12
    assert first["by_database"]["pieces"] == 1 and not first["by_database"]["a_gain"]                # one database shows nothing over databases
    assert said["versions"]["last"]["right_in_each_pass"] == [9, 12] and said["versions"]["moved in"]["no_answer"] == 2
    assert said["versions"]["last"]["usd"] == 0.24 and said["right"][9] == {"id": "q009", "in": "shop", "moved in": 0, "after round one": 0, "last": 1}
    with pytest.raises(SystemExit, match="a folder of its own"):
        many.side_by_side(items, was, was, last, shop)


def test_the_exam_is_not_passed_by_a_sure_gain_that_is_small_or_a_large_one_that_is_not_sure(shop, items, tmp_path, monkeypatch):
    was, one = base(tmp_path / "was", IDS[:4], IDS[:4]), base(tmp_path / "one", IDS[:4], IDS[:4])
    unsure = many.side_by_side(items, was, one, base(tmp_path / "unsure", IDS[1:7], IDS[1:7]), shop)
    assert unsure["the last one against"]["moved in"]["by_question"]["gain_in_points"] > many.POINTS and not unsure["passed"]
    sure = base(tmp_path / "sure", IDS[:9], IDS[:9])
    assert many.side_by_side(items, was, one, sure, shop)["passed"]
    assert many.side_by_side(items, was, base(tmp_path / "as-good", IDS[:9], IDS[:9]), sure, shop)["passed"]      # the line is against the first
    monkeypatch.setattr(many, "POINTS", 42)
    assert not many.side_by_side(items, was, one, sure, shop)["passed"]                          # 41.7


def test_only_the_closed_questions_all_of_them_are_an_exam(shop, tmp_path):
    bird = tmp_path / "bird.jsonl"
    bird.write_text("".join(json.dumps({"question_id": n, "db_id": "shop", "question": f"q{n}", "evidence": "", "SQL": RIGHT}) + "\n" for n in range(20)))
    sql.split(bird, shop, tmp_path, "closed")
    closed = json.loads((tmp_path / "closed.json").read_text())
    assert len(closed) == 4
    many.the_exam_itself(closed, bird, shop)
    for other in (closed[:3], closed + closed[:1], [{**closed[0], "mark": "x"}, *closed[1:]]):
        with pytest.raises(SystemExit, match="not the closed questions"):
            many.the_exam_itself(other, bird, shop)


def test_a_round_may_not_be_called_an_exam(shop, items, monkeypatch, tmp_path):
    (tmp_path / "items.json").write_text(json.dumps(items))
    monkeypatch.setattr(sys, "argv", ["many.py", "round", str(tmp_path / "items.json"), "--exam", "--dbs", str(shop), "--package", str(PACKAGE), "--runs", "x", "--work", "y"])
    with pytest.raises(SystemExit) as stopped:
        many.main()
    assert stopped.value.code == 2


def test_what_is_kept_for_the_exam_is_not_spent_before_it(shop):
    many.held_to_the_cap(many.started_at(), exam_too=False)
    assert single.CAP_USD == 53.0
    single.CAP_USD = 100.0
    many.held_to_the_cap(many.started_at(), exam_too=True)
    assert single.CAP_USD == 60.0


def test_several_runs_at_once_do_not_pass_the_cap_together(shop, monkeypatch):
    monkeypatch.setattr(single, "CAP_USD", 40.6)
    with single.room_for(0.25), single.room_for(0.25):                        # neither has been charged yet
        with pytest.raises(SystemExit, match="could pass the cap"), single.room_for(0.25):
            pass
    with single.room_for(0.25):                                               # they gave their room back
        single.charge("x", 0.4)
    with pytest.raises(SystemExit), single.room_for(0.25):
        pass
    assert not single.ON_THEIR_WAY


def test_a_run_takes_its_room_before_it_starts_and_is_charged_before_it_gives_it_back(shop, monkeypatch, tmp_path):
    seen = []
    run = lambda *_, **__: seen.append(list(single.ON_THEIR_WAY)) or type("Out", (), {"as_dict": lambda self: {"status": "blocked", "probe": {"cost": {"money_usd": 0.1}}}})()  # noqa: E731
    monkeypatch.setattr(single.build_multi_agents, "build", lambda *_, **__: type("System", (), {"run": run})())
    monkeypatch.setattr(single, "charge", lambda who, usd: seen.append((usd, list(single.ON_THEIR_WAY))))
    single.ask(PACKAGE, tmp_path / "state", {"id": "q", "input": {}}, "analyst", sql.BUDGET, "w")
    assert seen == [[pytest.approx(0.3)], (0.1, [pytest.approx(0.3)])] and not single.ON_THEIR_WAY


def test_a_ledger_that_does_not_say_what_was_spent_before_is_not_used(shop, tmp_path, monkeypatch):
    assert many.started_at() == 40.0
    (tmp_path / "ledger.jsonl").write_text('{"who": "sql/x", "usd": 0.1}\n')
    with pytest.raises(SystemExit, match="does not say what was spent before"):
        many.started_at()
    monkeypatch.setenv("CASE3_LEDGER", str(tmp_path / "none.jsonl"))
    with pytest.raises(SystemExit, match="does not say what was spent before"):
        many.started_at()


@pytest.mark.parametrize("spent, after, why", [(8.5, [], "USD are left"), (0, ["a", "b", "c"], "there were 3 rounds")])
def test_a_round_is_not_started_when_the_exam_could_not_be_paid_after_it_nor_a_fourth(shop, items, monkeypatch, tmp_path, capsys, spent, after, why):
    (tmp_path / "items.json").write_text(json.dumps(items))
    single.charge("sql2/x", spent)
    monkeypatch.setattr(sys, "argv", ["many.py", "round", str(tmp_path / "items.json"), "--dbs", str(shop), "--package", str(PACKAGE), "--runs", "x", "--work", "y",
                                      *(["--after", *after] if after else [])])
    assert many.main() == 3 and why in capsys.readouterr().out


def test_the_judge_reads_no_file_the_improver_may_change():
    assert sql.TOOL.__file__.endswith("projects/sql-agent/oracles/ran.py")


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


def test_the_package_that_passed_can_be_made_from_what_is_kept_here(tmp_path):
    """The two changes, one after the other, on the agent as it was moved in, give the digests written down before the exam."""
    kept, package, said = ROOT / "bench/case6/results/sql", shutil.copytree(PACKAGE, tmp_path / "agent"), (ROOT / "bench/case6/round-two.md").read_text()
    digests = [exam.digest(package)]
    for change, strip in ((kept / "adopted.diff", 3), (kept / "round2/proposal.diff", 1)):
        subprocess.run(["git", "apply", f"-p{strip}", str(change)], cwd=package, check=True, capture_output=True)
        digests.append(exam.digest(package))
    assert digests == ["e8902644273a3ef4", "30e757735fa07f38", "e12460130a1ff347"] and all(f"| `{d}` |" in said for d in digests)


KEPT = ROOT / "bench/case6/results/sql/round2"


def test_the_exams_result_and_its_page_follow_from_the_kept_answers():
    """Counted again from each answer: the result file, and every table of the page that speaks of the exam."""
    answers, result, said = (json.loads((KEPT / name).read_text()) for name in ("answers.json", "exam.json", "round.json"))
    page, names = (ROOT / "bench/case6/round-two.md").read_text(), ("moved in", "after round one", "last")
    right = {n: {a["id"]: {"right": sum(one["wrong"] is None for one in a[n])} for a in answers} for n in names}
    items = [{"id": a["id"], "input": {"db": a["in"]}} for a in answers]
    assert len(items) == 99 and result["right"] == [{"id": i["id"], "in": i["input"]["db"], **{n: right[n][i["id"]]["right"] for n in names}} for i in items]
    for against, bold in (("moved in", "**"), ("after round one", "")):
        for by, key in (("by_question", "id"), ("by_database", "db")):
            assert many.beside(items, right[against], right["last"], 2, key) == result["the last one against"][against][by]
        over, dbs = (result["the last one against"][against][by] for by in ("by_question", "by_database"))
        row = f"{bold}{over['gain_in_points']}{bold} | {over['middle_95_of_the_gain'][0]} to {over['middle_95_of_the_gain'][1]} | "
        assert row + f"{dbs['middle_95_of_the_gain'][0]} to {dbs['middle_95_of_the_gain'][1]} | {over['better_on']}, {over['worse_on']} |" in page
    for n, start in zip(names, ("| as it was moved in | 121 | 61.1 |", "| after round one | 132 | 66.7 |", "| the last one | **161** | **81.3** |")):
        each, every = result["versions"][n], [one for a in answers for one in a[n]]
        assert each["right_in_each_pass"] == [sum(a[n][k]["wrong"] is None for a in answers) for k in (0, 1)]
        assert each["usd"] == round(sum(one["usd"] for one in every), 4) and each["calls_to_an_answer"] == round(sum(one["calls"] for one in every) / 198, 2)
        assert f"{start} {each['right_in_each_pass'][0]}, {each['right_in_each_pass'][1]} | {each['calls_to_an_answer']:.1f} | {100 * each['usd'] / 198:.2f} |" in page
    kinds = {n: [one["wrong"] for a in answers for one in a[n]] for n in names}
    for kind, words in (("cut or grown: another number of rows", "another number of rows"), ("another number of columns", "another number of columns"),
                        ("the right shape and other values", "the right shape and other values"), ("no answer", "no answer")):
        assert f"| {words} | " + " | ".join(str(kinds[n].count(kind)) for n in names) + " |" in page
    long = [sum(one["wrong"] is None for a in answers if a["right_rows"] > 10 for one in a[n]) for n in names]
    assert long == [11, 8, 17] and "11 were right as it was moved in, 8 after round one, 17 now" in page
    of = {db: [sum(right[n][a["id"]]["right"] for a in answers if a["in"] == db) for n in names] for db in {a["in"] for a in answers}}
    assert [sum(b > a for a, _, b in of.values()), sum(b == a for a, _, b in of.values()), sum(b < a for a, _, b in of.values())] == [7, 3, 1]
    assert max(b - a for a, _, b in of.values()) == 10 == of["superhero"][2] - of["superhero"][0] and said["taken"]


def test_what_the_change_won_and_spoilt_follows_from_what_is_kept():
    said, page = json.loads((KEPT / "round.json").read_text()), (ROOT / "bench/case6/round-two.md").read_text()
    practice = {row["id"]: row for row in json.loads((KEPT / "practice.json").read_text())}
    was, now = ({i: {"right": row[when]} for i, row in practice.items()} for when in ("before", "after"))
    assert many.by_cause(said["causes"], was, now, 2, 2) == said["by_cause"]
    assert all(f"| {c['items']} | {c['right_before'][0]} of {c['right_before'][1]} | {c['right_after'][0]} of {c['right_after'][1]} |" in page for c in said["by_cause"].values())
    assert sum(row["before"] == 2 and row["after"] == 0 for row in practice.values()) == 8
    # the author's list beside the improver's
    listed, under = json.loads((KEPT / "authors-list.json").read_text()), {i: c["name"] for c in said["causes"] for i in c["items"]}
    same = [sum(under.get(i) == name for i in listed[mine]) for mine, name in (("the agent does not know its data", "stored values never looked at"),
            ("the ten-row limit", "LIMIT 10 from the borrowed prompt"), ("the question is misread", "counts rows, not the thing asked"))]
    assert [len(ids) for ids in listed.values()] == [24, 4, 9, 13] and same == [23, 4, 7] and "34 of the 37 questions under the same cause (23, 4 and 7)" in page
    # what the exam lost: named on the page, and each edit is one of the query that was handed in
    answers, mended = {a["id"]: a for a in json.loads((KEPT / "answers.json").read_text())}, json.loads((KEPT / "mended.json").read_text())
    lost = {i for i, a in answers.items() if [one["wrong"] is None for one in a["moved in"] + a["last"]] == [True, True, False, False]}
    assert len(lost) == 8 and {m["id"] for m in mended} == lost and all(f"({i})" in page for i in lost) and len(mended) == 16
    assert all(m["right_then"] and all(old in " ".join(answers[m["id"]]["last"][m["time"] - 1]["sql"].split()) for old, _ in m["mended"]) for m in mended)


def test_what_round_two_cost_is_what_its_ledger_holds():
    rows, page = [json.loads(row) for row in (KEPT / "ledger.jsonl").read_text().splitlines()], (ROOT / "bench/case6/round-two.md").read_text()
    cost = lambda start: f"{sum(r['usd'] for r in rows if r['who'].startswith(start)):.2f}"  # noqa: E731
    parts = [cost(start) for start in ("sql2/", "sql2/base", "sql2/r1/", "sql2/r1/improver", "sql2/exam/")]
    assert parts == ["12.90", "1.19", "6.25", "2.47", "5.46"]
    assert f"{parts[0]} USD of the 20: {parts[1]} for" in page and f"{parts[2]} for the improver's round ({parts[3]} for its own run), {parts[4]}" in page
