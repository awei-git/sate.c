"""src/admit.py: whether a change to a package gets in, whoever wrote it. No model is called: what the model
says is made up here, or read from the kept answers of bench/case6."""
import json
import shutil
import subprocess
import sys

import pytest
import yaml
from conftest import ROOT

sys.path.insert(0, str(ROOT / "src"))
import admit  # noqa: E402
from hurm.runtime import Runtime  # noqa: E402
from records import NoService, PackageError, Stop, Timeout  # noqa: E402
from sate import tree  # noqa: E402

IDS = [f"q{n}" for n in range(10)]
JUDGE = 'import json, sys\nprint(json.dumps([None if a["artifact"] and a["artifact"]["answer"] == a["item"]["right"] else "another answer" for a in json.load(sys.stdin)]))\n'
RULES = {"agent": "agent", "times": 2, "budget": {"money_usd": 0.05}, "money_usd": 5, "gain": 0, "spoilt": 25, "never": [], "cost": 2.5}


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """A package, a way to change it, and a model that is right on the items it is told to be right on: by the words of the prompt."""
    class Bench:
        package, asked = shutil.copytree(ROOT / "projects/template", tmp_path / "agent"), []
        right = {"": IDS[:3], "Count twice.": IDS[:9]}
        usd = {"": 0.01, "Count twice.": 0.012}

        def changed(self, words="Count twice.", name="changed", **files):
            folder = shutil.copytree(self.package, tmp_path / name, dirs_exist_ok=True)
            agent = next((folder / "agents").glob("*.yaml"))
            agent.write_text(agent.read_text().replace("Do the task below.", f"Do the task below. {words}"))
            for path, text in files.items():
                (folder / path.replace("__", ".")).write_text(text)
            return folder

        def trial(self, out="out", judge=JUDGE, items=IDS, most=None, package=None, **rules):
            (tmp_path / "items.json").write_text(json.dumps([{"id": i, "input": {"task": f"How many, {i}?"}, "right": f"it is {i}"} for i in items]))
            (tmp_path / "judge.py").write_text(judge)
            (tmp_path / "rules.yaml").write_text(yaml.safe_dump({**RULES, **rules}))
            return admit.Trial(package or self.package, tmp_path / "items.json", tmp_path / "judge.py", tmp_path / "rules.yaml", tmp_path / out, jobs=3, most=most)

        def answer(self, choice="approve", out="out"):
            question, = (tmp_path / out / "state/human").glob("*.question.json")
            question.with_name(question.name.replace("question", "answer")).write_text(json.dumps({"choice": choice}))
            return admit.settle(self.package, tmp_path / out)

    bench = Bench()
    bench.engine = Runtime._claude_cli

    def model(self, model, prompt, system):
        words = max((w for w in bench.right if w in prompt), key=len)
        item = next((i for i in IDS if f"How many, {i}?" in prompt), None)
        bench.asked.append((words, item))
        good = item is None or item in bench.right[words]
        return json.dumps({"artifact": {"answer": f"it is {item}" if good else "I do not know"}}), bench.usd[words]
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    return bench


# -- a change that is better, from the trial to the package and back

def test_a_better_change_is_put_to_the_owner_and_nothing_is_written_before_the_answer(bench, tmp_path):
    before = tree.files(bench.package)
    said = bench.trial().admit(bench.changed(), by="somebody else's tool")
    assert (said["verdict"], said["right"], said["gain_in_points"], said["times_the_cost"]) == ("passed", {"of": 20, "was": 6, "is": 18}, 60.0, 1.2)
    assert said["held_to"] == json.loads((tmp_path / "out/held_to.json").read_text()) and len(said["held_to"]["items"]) == 64
    assert said["items"][3]["each"] == {"was": [False, False], "is": [True, True]}
    ledger = [json.loads(line) for line in (tmp_path / "out/ledger.jsonl").read_text().splitlines()]
    assert len(ledger) == 82 and round(admit.spent(tmp_path / "out"), 4) == 0.452 and ledger[-1]["who"] == "cases/answers-the-task"
    assert said["mended"] == IDS[3:9] and said["spoilt"] == [] and said["asked"] == "not_yet" and said["by"] == "somebody else's tool"
    assert len([a for a in bench.asked if a[1]]) == 40 and tree.files(bench.package) == before


def test_the_question_shows_the_change_and_what_it_did(bench, tmp_path):
    said = bench.trial(spoilt=20).admit(bench.changed())
    asked = json.loads((tmp_path / f"out/state/human/{said['question']}.question.json").read_text())
    assert "+  " in asked["change"]["text"] and "Count twice." in asked["change"]["text"] and asked["candidate_digest"] == said["candidate_digest"]
    assert asked["evidence"]["right"] == said["right"] and asked["evidence"]["spoilt"] == []


def test_a_yes_writes_the_change_and_it_can_be_taken_back(bench, tmp_path):
    before, changed = tree.files(bench.package), bench.changed()
    said = bench.trial().admit(changed)
    done, = bench.answer()
    assert done["adopted"] and done["by"] == "owner" and tree.files(bench.package) == tree.files(changed) != before
    assert admit.settle(bench.package, tmp_path / "out") == []                    # once
    assert admit.undo(bench.package, tmp_path / "out", said["change"]) and tree.files(bench.package) == before
    with pytest.raises(PackageError, match="no change that was adopted"):
        admit.undo(bench.package, tmp_path / "out", said["change"])


def test_what_changed_since_the_adoption_is_not_written_over_by_taking_it_back(bench, tmp_path):
    said = bench.trial().admit(bench.changed())
    bench.answer()
    (bench.package / "cases.yaml").write_text((bench.package / "cases.yaml").read_text() + "# a later hand\n")
    with pytest.raises(tree.Moved):
        admit.undo(bench.package, tmp_path / "out", said["change"])
    assert "a later hand" in (bench.package / "cases.yaml").read_text()


def test_a_no_writes_nothing(bench):
    before = tree.files(bench.package)
    bench.trial().admit(bench.changed())
    done, = bench.answer("reject")
    assert not done["adopted"] and tree.files(bench.package) == before


def test_a_yes_is_for_the_change_that_was_tried_and_no_other(bench, tmp_path):
    before = tree.files(bench.package)
    said = bench.trial().admit(bench.changed())
    agent = next((tmp_path / "out/changes" / said["change"] / "sealed/tree/target/agents").glob("*.yaml"))
    agent.write_text(agent.read_text().replace("Count twice.", "Count thrice."))
    done, = bench.answer()
    assert not done["adopted"] and done["frozen"] and tree.files(bench.package) == before


def test_a_yes_for_a_package_that_moved_since_writes_nothing(bench):
    bench.trial().admit(bench.changed())
    (bench.package / "cases.yaml").write_text((bench.package / "cases.yaml").read_text() + "# a later hand\n")
    before = tree.files(bench.package)
    done, = bench.answer()
    assert not done["adopted"] and done["stale"] and tree.files(bench.package) == before


# -- what is refused, and what is not known

def test_what_only_a_human_changes_is_refused_before_anything_is_asked(bench, tmp_path):
    for n, (path, text) in enumerate({"cases__yaml": "[]\n", "human__yaml": (bench.package / "human.yaml").read_text() + "# x\n", "memory__yaml": "sources: []\n"}.items()):
        said = bench.trial().admit(bench.changed(name=f"c{n}", **{path: text}))
        assert said["verdict"] == "refused" and not said["tried"] and path.replace("__", ".") in said["why"][0]
    assert bench.asked == [] and not list((tmp_path / "out/state/human").glob("*.question.json"))


def test_a_folder_that_changes_nothing_is_refused(bench):
    assert bench.trial().admit(bench.package)["why"] == ["nothing is changed"] and bench.asked == []


def test_a_change_that_breaks_what_worked_is_refused_though_it_is_better_on_the_whole(bench):
    bench.right["Count twice."] = IDS[1:]
    said = bench.trial(spoilt=33).admit(bench.changed())
    assert said["gain_in_points"] == 60 and said["middle_95_of_the_gain"][0] > 0 and said["spoilt"] == IDS[:1]
    assert said["verdict"] == "refused" and "1 of the 3 items that were right every time are wrong every time" in said["why"][0] and "question" not in said
    assert bench.trial("loose", spoilt=34).admit(bench.changed())["verdict"] == "passed"


def test_an_item_that_may_not_go_wrong_is_enough_to_refuse(bench):
    bench.right["Count twice."] = IDS[1:]
    assert bench.trial("a", spoilt=50).admit(bench.changed())["verdict"] == "passed"
    said = bench.trial("b", spoilt=50, never=["q0"]).admit(bench.changed())
    assert said["verdict"] == "refused" and said["why"] == ["wrong on q0, which may not go wrong"]
    with pytest.raises(PackageError, match="not there: q77"):
        bench.trial("c", never=["q77"])


def test_a_change_that_makes_answers_too_dear_is_refused(bench):
    bench.usd["Count twice."] = 0.026
    said = bench.trial().admit(bench.changed())
    assert said["verdict"] == "refused" and said["times_the_cost"] == 2.6 and "cost 0.5200 USD where they cost 0.2000; 2.5 times that is the most" in said["why"][0]


def test_answers_that_cost_nothing_before_may_cost_nothing_now():
    rows = [{"id": i, "in": i, "of": 2, "was": 0, "is": 2, "was_usd": 0, "is_usd": 0.01} for i in IDS]
    assert admit.verdict(rows, RULES)["verdict"] == "refused" and admit.verdict([{**r, "is_usd": 0} for r in rows], RULES)["verdict"] == "passed"


def test_a_gain_that_could_be_luck_is_not_shown_and_not_asked_about(bench, tmp_path):
    bench.right["Count twice."] = IDS[:4]
    said = bench.trial().admit(bench.changed())
    assert said["verdict"] == "not shown" and said["gain_in_points"] == 10 and "could be luck" in said["why"][0]
    assert not list((tmp_path / "out/state/human").glob("*.question.json"))


def test_a_change_that_is_worse_is_said_to_be(bench):
    bench.right["Count twice."] = []
    said = bench.trial(spoilt=100).admit(bench.changed())
    assert said["verdict"] == "refused" and "it is not better" in said["why"][0]


def test_too_few_items_show_nothing(bench):
    bench.right = {"": [], "Count twice.": IDS}
    said = bench.trial("four", items=IDS[:4]).admit(bench.changed())
    assert said["verdict"] == "not shown" and said["why"] == ["too few items to say anything"]
    assert bench.trial("five", items=IDS[:5]).admit(bench.changed())["verdict"] == "passed"


def test_items_that_hang_together_count_as_one_piece(bench):
    rows = [{"id": i, "in": i, "of": 2, "was": 0, "is": 2 * (n < 6), "was_usd": 0, "is_usd": 0} for n, i in enumerate(IDS)]
    assert admit.verdict(rows, RULES)["verdict"] == "passed"
    assert admit.verdict([{**r, "in": "one" if n < 6 else r["id"]} for n, r in enumerate(rows)], RULES)["verdict"] == "not shown"


def test_a_lost_case_of_the_packages_own_is_enough_to_refuse(bench, monkeypatch):
    said, was = [], Runtime._claude_cli

    def model(self, model, prompt, system):
        if "hard cap" in prompt:                                                  # the package's own case
            said.append("Count twice." in prompt)
            return json.dumps({"blocker": "no"} if said[-1] else {"artifact": {"answer": "It stops."}}), 0.01
        return was(self, model, prompt, system)
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    said_of_it = bench.trial().admit(bench.changed())
    assert said_of_it["verdict"] == "refused" and said_of_it["why"] == ["the package's own case answers-the-task is lost"] and said == [True, True, False]


# -- the same change gets one trial, and the author no say in it

def test_a_change_is_tried_once_and_its_answers_serve_the_next_one(bench):
    first = bench.trial().admit(bench.changed())
    asked = len(bench.asked)
    assert bench.trial().admit(bench.changed()) == first and len(bench.asked) == asked
    bench.right["Count well."], bench.usd["Count well."] = IDS[:9], 0.01
    second = bench.trial().admit(bench.changed("Count well.", name="other"))
    assert second["tried_here"] == 1 and not any(words == "" and item for words, item in bench.asked[asked:])       # the package without a change is not asked again


def test_the_same_change_on_another_package_is_another_trial(bench, tmp_path):
    first, bench.right["Count well."], bench.usd["Count well."] = bench.trial().admit(bench.changed()), IDS, 0.012
    other = bench.changed("Count well.", name="other")
    said = bench.trial(package=other).admit(bench.changed())
    assert said["change"] != first["change"] and said["right"] == {"of": 20, "was": 20, "is": 18} and said["verdict"] == "refused"


def test_a_change_that_is_edited_while_it_is_tried_gets_no_verdict(bench, tmp_path, monkeypatch):
    was = Runtime._claude_cli

    def model(self, model, prompt, system):
        if "hard cap" in prompt:                                                  # the last that is asked
            agent = next(tmp_path.glob("out/changes/*/sealed/tree/target/agents/*.yaml"))
            agent.write_text(agent.read_text().replace("Count twice.", "Count thrice."))
        return was(self, model, prompt, system)
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    with pytest.raises(PackageError, match="not what it was when it was asked"):
        bench.trial().admit(bench.changed())
    assert not list((tmp_path / "out/state/human").glob("*.question.json"))


def test_an_answer_of_a_package_that_changed_while_it_was_asked_is_not_kept(bench, tmp_path, monkeypatch):
    was, changed, once = Runtime._claude_cli, bench.changed(), []

    def model(self, model, prompt, system):
        if "Count twice." in prompt and not once:
            once.append(1)
            agent = next(tmp_path.glob("out/changes/*/sealed/tree/target/agents/*.yaml"))
            agent.write_text(agent.read_text().replace("Count twice.", "Count thrice."))
        return was(self, model, prompt, system)
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    with pytest.raises(PackageError, match="was changed while it was asked"):
        bench.trial().admit(changed)
    assert len(list(tmp_path.glob("out/answers/*/*/*.json"))) == 20                 # those of the package without the change
    assert bench.trial().admit(changed)["right"] == {"of": 20, "was": 6, "is": 18}


def test_what_the_items_are_worked_on_does_not_move_either(tmp_path):
    package = shutil.copytree(ROOT / "projects/template", tmp_path / "agent")
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop/a.txt").write_text("1")
    for name, text in {"items.json": json.dumps([{"id": "a", "world": "shop", "input": {"task": "?"}}]), "judge.py": JUDGE, "rules.yaml": yaml.safe_dump(RULES)}.items():
        (tmp_path / name).write_text(text)
    go = lambda: admit.Trial(package, *(tmp_path / n for n in ("items.json", "judge.py", "rules.yaml", "out")))       # noqa: E731
    go(), go()
    (tmp_path / "shop/a.txt").write_text("2")
    with pytest.raises(PackageError, match="a new trial takes a new folder"):
        go()


def test_nothing_is_tried_where_nothing_holds_a_packages_commands(tmp_path, monkeypatch):
    package = shutil.copytree(ROOT / "projects/sql-agent", tmp_path / "agent")
    changed = shutil.copytree(package, tmp_path / "changed")
    (changed / "agents/analyst.yaml").write_text((changed / "agents/analyst.yaml").read_text().replace("3. Where", "3. Look first. Where"))
    for name, text in {"items.json": json.dumps([{"id": "a", "input": {"db": "x", "question": "?", "evidence": ""}}]), "judge.py": JUDGE,
                       "rules.yaml": yaml.safe_dump({**RULES, "agent": "analyst"})}.items():
        (tmp_path / name).write_text(text)
    monkeypatch.setattr(admit.sandbox, "backend", lambda: "none")
    monkeypatch.setattr(Runtime, "_claude_cli", None)
    with pytest.raises(Stop, match="nothing holds the commands"):
        admit.Trial(package, *(tmp_path / n for n in ("items.json", "judge.py", "rules.yaml", "out"))).admit(changed)


def test_a_verdict_from_before_its_digests_were_kept_apart_is_still_shown(bench, tmp_path):
    said = bench.trial().admit(bench.changed())
    path = tmp_path / "out/changes" / said["change"] / "verdict.json"
    path.write_text(json.dumps({**{k: v for k, v in said.items() if k != "held_to"}, "judge": "x", "rules": "y", "recorded": None}))
    assert admit.shown(bench.trial().admit(bench.changed())) == admit.shown(said)


@pytest.mark.parametrize("moved", ({"spoilt": 50}, {"judge": JUDGE + "# softer\n"}, {"items": IDS[:9]}))
def test_the_rules_the_judge_and_the_items_do_not_move_once_a_folder_is_theirs(bench, moved):
    bench.trial()
    with pytest.raises(PackageError, match="a new trial takes a new folder"):
        bench.trial(**moved)


@pytest.mark.parametrize("rules", ({"times": 0}, {"gain": "much"}, {"limit": 3}, {"agent": None}))
def test_rules_that_are_not_rules_are_not_taken(bench, rules):
    with pytest.raises(PackageError, match="not as they should be"):
        bench.trial(**rules)


def test_the_judge_is_not_told_which_version_answered(bench, tmp_path):
    seen = JUDGE.replace("import json, sys\n", f"import json, sys, io\ntext = sys.stdin.read()\nopen({str(tmp_path / 'seen')!r}, 'a').write(text + chr(10))\nsys.stdin = io.StringIO(text)\n")
    bench.trial(judge=seen).admit(bench.changed())
    told = [json.loads(line) for line in (tmp_path / "seen").read_text().splitlines()]
    assert len(told) == 2 and {frozenset(a) for answers in told for a in answers} == {frozenset(("item", "artifact"))}


@pytest.mark.parametrize("judge", ("print('[]')", "print('no list')", "raise SystemExit(2)", "import sys\nopen(sys.argv[0], 'a').write('#')\n" + JUDGE))
def test_a_judge_that_does_not_judge_gives_no_verdict(bench, tmp_path, judge):
    with pytest.raises(PackageError, match="the judge did not say"):
        bench.trial(judge=judge).admit(bench.changed())
    assert not list((tmp_path / "out/changes").glob("*/verdict.json"))


def test_no_command_of_a_package_that_is_tried_may_read_the_items_the_judge_or_the_answers(bench, tmp_path, monkeypatch):
    hidden, was = [], Runtime._claude_cli
    monkeypatch.setattr(Runtime, "_claude_cli", lambda self, *a: (hidden.append(set(self.sealed())), was(self, *a))[1])
    bench.trial().admit(bench.changed())
    assert all({tmp_path.resolve() / name for name in ("items.json", "judge.py", "rules.yaml", "out")} <= seen for seen in hidden[:40])


# -- what the model's service or the money stops is no wrong answer

def test_an_answer_the_service_did_not_give_is_asked_for_again_and_never_counted(bench, tmp_path, monkeypatch):
    was, down = Runtime._claude_cli, []

    def model(self, model, prompt, system):
        if "q4?" in prompt and "Count twice." in prompt and len(down) < 4:
            down.append(1)
            failed = NoService("the service is down")
            failed.cost = 0.002
            raise failed
        return was(self, model, prompt, system)
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    with pytest.raises(Stop, match="the model's service gave no reply"):
        bench.trial().admit(bench.changed())
    asked = len(bench.asked)
    said = bench.trial().admit(bench.changed())
    assert said["right"] == {"of": 20, "was": 6, "is": 18} and len(bench.asked) - asked < 21
    row = next(r for r in said["items"] if r["id"] == "q4")
    assert row["is_usd"] == 0.024                                                  # what the tries that failed cost is no part of what an answer costs
    ledger = [json.loads(line) for line in (tmp_path / "out/ledger.jsonl").read_text().splitlines()]
    assert sorted(row["usd"] for row in ledger if row["who"].endswith("/q4") and "usd" in row) == [0.002] * 4 + [0.01] * 2 + [0.012] * 2      # and is written down all the same


def test_a_reply_the_package_cannot_read_is_a_wrong_answer_and_asked_for_once(bench, monkeypatch):
    was, asked = Runtime._claude_cli, []

    def model(self, model, prompt, system):
        if "Count twice." in prompt and "How many" in prompt:
            asked.append(1)
            return "no JSON at all", 0.012
        return was(self, model, prompt, system)
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    said = bench.trial().admit(bench.changed())
    assert said["verdict"] == "refused" and said["right"]["is"] == 0 and len(asked) == 40          # twice in a run, as the engine asks


def test_a_case_the_service_did_not_answer_loses_nothing(bench, monkeypatch, tmp_path):
    was, down = Runtime._claude_cli, [1]

    def model(self, model, prompt, system):
        if "hard cap" in prompt and down:
            raise NoService("the service is down")
        return was(self, model, prompt, system)
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    with pytest.raises(Stop, match="a case of the package's own"):
        bench.trial().admit(bench.changed())
    assert not list((tmp_path / "out/changes").glob("*/verdict.json"))
    down.clear()
    assert bench.trial().admit(bench.changed())["verdict"] == "passed"


@pytest.mark.parametrize("how", (OSError, KeyboardInterrupt))
def test_what_a_run_that_broke_might_have_spent_is_written_down(bench, tmp_path, monkeypatch, how):
    was = admit.build_agentic_system.System.run

    def run(self, payload, *args, **more):
        out = was(self, payload, *args, **more)
        if "q4" in str(payload):
            raise how("the disk is full, or somebody had enough")
        return out
    monkeypatch.setattr(admit.build_agentic_system.System, "run", run)
    with pytest.raises(how):
        bench.trial().admit(bench.changed())
    ledger = [json.loads(line) for line in (tmp_path / "out/ledger.jsonl").read_text().splitlines()]
    broke = [row for row in ledger if row["who"].endswith("/q4") and "usd" in row]
    assert broke and all(row["usd"] == 0.05 and row["unpriced"] for row in broke)         # 0.01 is known; a call may have been under way


def test_a_case_somebody_broke_off_counts_as_all_it_might_have_cost(bench, tmp_path, monkeypatch):
    was = Runtime._claude_cli

    def model(self, model, prompt, system):
        if "hard cap" in prompt:
            self.priced(None)
            raise KeyboardInterrupt
        return was(self, model, prompt, system)
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    trial = bench.trial()
    with pytest.raises(KeyboardInterrupt):
        trial.admit(bench.changed())
    last = json.loads((tmp_path / "out/ledger.jsonl").read_text().splitlines()[-1])
    assert last["who"] == "cases/answers-the-task" and last["usd"] == 0.1 and last["unpriced"] and trial.system.hurm.runtime.unpriced == 1


def test_what_a_killed_process_was_spending_counts_as_all_it_might_have(bench, tmp_path):
    """The process dies in the middle of an answer: no line of it can be written any more."""
    script = f"""
import os, sys
sys.path[:0] = [{str(ROOT / "src")!r}, {str(ROOT / "tests")!r}]
import admit
from hurm.runtime import Runtime
def model(self, model, prompt, system):
    if "q4?" in prompt:
        os.kill(os.getpid(), 9)
    return '{{"artifact": {{"answer": "it is"}}}}', 0.01
Runtime._claude_cli = model
at = {str(tmp_path)!r}
admit.Trial(at + "/agent", at + "/items.json", at + "/judge.py", at + "/rules.yaml", at + "/killed", jobs=1).admit({str(bench.changed())!r})
"""
    bench.trial("unused")
    assert subprocess.run([sys.executable, "-c", script], capture_output=True, timeout=120).returncode == -9
    lines = [json.loads(line) for line in (tmp_path / "killed/ledger.jsonl").read_text().splitlines()]
    assert lines[-1]["who"].endswith("/q4") and lines[-1]["may"] == 0.05 and "usd" not in lines[-1]
    assert round(admit.spent(tmp_path / "killed"), 4) == 0.09                       # four answers, and all that the fifth might have cost


@pytest.mark.parametrize("ends", ("late", "no JSON", "no price"))
@pytest.mark.parametrize("where", ("How many, q4?", "hard cap"))
def test_a_call_that_never_told_its_price_counts_as_all_it_might_have_cost(bench, tmp_path, monkeypatch, ends, where):
    """In an answer, and in a case of the package's own. The client is started for this one call, so that the engine's own reading of it is tried."""
    was, real, launch = Runtime._claude_cli, bench.engine, Runtime.launch

    def started(argv, *args, **more):
        if argv[0] != "claude":
            return launch(argv, *args, **more)
        if ends == "late":
            raise Timeout("claude: no end within 120 s")
        if ends == "no price":
            return json.dumps({"result": "the service is down", "is_error": True}), None
        return "Service Unavailable", None
    monkeypatch.setattr(Runtime, "launch", staticmethod(started))
    monkeypatch.setattr(Runtime, "_claude_cli", lambda self, model, prompt, system: (real if where in prompt else was)(self, model, prompt, system))
    with pytest.raises(Stop, match="gave no reply"):
        bench.trial().admit(bench.changed())
    ledger = [json.loads(line) for line in (tmp_path / "out/ledger.jsonl").read_text().splitlines()]
    broke = [row["usd"] for row in ledger if row["who"].endswith("/q4" if "q4" in where else "/answers-the-task") and "usd" in row]
    assert broke and set(broke) == ({0.05} if "q4" in where else {0.1}) and [row["usd"] for row in ledger if row.get("unpriced")] == broke


@pytest.mark.parametrize("price", (None, "", "0.1", True, -1, float("nan"), float("inf"), [], {}))
def test_what_is_no_price_is_an_unknown_one_and_nothing_is_a_price(bench, tmp_path, price):
    runtime = bench.trial().system.hurm.runtime
    assert runtime.priced(price) == 0 and runtime.unpriced == 1
    assert (runtime.priced(0), runtime.priced(0.0), runtime.priced(0.25), runtime.priced(2)) == (0, 0, 0.25, 2) and runtime.unpriced == 1


def test_a_call_of_unknown_price_in_a_system_under_this_one_is_not_lost(tmp_path):
    system = admit.build_agentic_system.build(ROOT / "projects/release-desk", tmp_path / "state")
    child = next(iter(system.children.values()))
    assert admit.unpriced(system) == 0 and admit._spent_by([system]) == (0, True)
    child.hurm.runtime.priced(None)
    assert admit.unpriced(system) == 1 and admit._spent_by([system]) == (0, False)


def test_what_is_known_to_be_spent_is_not_cut_down_to_what_might_have_been(bench, tmp_path):
    trial = bench.trial()
    with trial._paid("a", 0.05, lambda: (0.07, False)), trial._paid("b", 0.05, lambda: (0.0, True)), trial._paid("c", 0.05, lambda: (0.02, False)):
        assert round(trial.spent, 4) == 0.15
    assert round(trial.spent, 4) == round(admit.spent(tmp_path / "out"), 4) == 0.12       # a price of nothing that was told is nothing


def test_a_ledger_without_what_was_to_be_spent_is_read_as_it_is(tmp_path):
    assert admit.spent(tmp_path) == 0
    (tmp_path / "ledger.jsonl").write_text('{"who": "a", "usd": 0.5}\n{"who": "a", "usd": 0.25}\n{"try": "x", "who": "b", "may": 1}\n')
    assert admit.spent(tmp_path) == 1.75


def test_no_answer_is_started_that_could_pass_the_cap(bench):
    with pytest.raises(Stop, match="past 0.1;"):
        bench.trial(money_usd=0.1).admit(bench.changed())
    assert 0.01 * len(bench.asked) <= 0.1 and 0 < len(bench.asked) < 20
    with pytest.raises(Stop, match="past 0.04;"):
        bench.trial("less", most=0.04).admit(bench.changed())


def test_the_packages_own_cases_are_not_started_without_room_for_them(bench):
    bench.usd, small = {"": 0.001, "Count twice.": 0.0012}, {"money_usd": 0.11, "budget": {"money_usd": 0.01}}
    with pytest.raises(Stop, match="cases/answers-the-task may spend 0.1 USD"):
        bench.trial(**small).admit(bench.changed())
    assert bench.trial(**small).admit(bench.changed())["verdict"] == "passed"          # the answers are there: this call spends on the cases alone


def test_what_one_answer_writes_the_next_does_not_find(tmp_path, monkeypatch):
    package = shutil.copytree(ROOT / "tests/fixtures/packages/single-agent", tmp_path / "clerk")
    changed = shutil.copytree(package, tmp_path / "changed")
    (changed / "agents/clerk.yaml").write_text((changed / "agents/clerk.yaml").read_text().replace("You are a billing clerk.", "You are a careful billing clerk."))
    (tmp_path / "shop/ledger").mkdir(parents=True)
    (tmp_path / "shop/ledger/B-1.json").write_text("5")
    (tmp_path / "items.json").write_text(json.dumps([{"id": f"a{n}", "world": "shop", "input": {"order": "A-1", "amount": 3}} for n in range(5)]))
    (tmp_path / "judge.py").write_text("import json, sys\nprint(json.dumps([None if a['artifact'] else 'no' for a in json.load(sys.stdin)]))\n")
    (tmp_path / "rules.yaml").write_text(yaml.safe_dump({**RULES, "agent": "clerk", "times": 1}))
    found = []

    def model(self, model, prompt, system):
        found.append(sorted(p.name for p in (self.world / "ledger").iterdir()))
        done = '"ledger.charge"' in prompt.split("What you have seen")[1] or "ledger/A-1.json" in prompt.split("What you have seen")[1]
        return json.dumps({"artifact": {"order": "A-1", "charged": 3}} if done else
                          {"call": {"tool": "ledger.charge", "args": {"path": "ledger/A-1.json", "text": "3"}}}), 0.001
    monkeypatch.setattr(Runtime, "_claude_cli", model)
    admit.Trial(package, tmp_path / "items.json", tmp_path / "judge.py", tmp_path / "rules.yaml", tmp_path / "out").admit(changed)
    assert len(found) >= 20 and all(names == ["B-1.json"] for names in found) and [p.name for p in (tmp_path / "shop/ledger").iterdir()] == ["B-1.json"]


# -- the command

def test_the_command_on_recorded_replies(bench, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Runtime, "_claude_cli", None)
    bench.trial("other")
    changed, agent = bench.changed(), "agent"
    replies = {i: {agent: [{"when": "Count twice.", "reply": {"artifact": {"answer": f"it is {i}"}}}, {"artifact": {"answer": "no"}}]} for i in IDS}
    replies["answers-the-task"] = {agent: [{"artifact": {"answer": "It stops."}}]}
    (tmp_path / "replies.yaml").write_text(yaml.safe_dump(replies))
    given = [str(bench.package), str(changed), "--out", str(tmp_path / "out"), "--by", "a colleague", "--replies", str(tmp_path / "replies.yaml"),
             *(x for name in ("items.json", "judge.py", "rules.yaml") for x in (f"--{name.split('.')[0]}", str(tmp_path / name)))]
    assert admit.main(given) == 0
    said = capsys.readouterr().out
    assert said.startswith("passed: change ") and "no model was asked" in said.splitlines()[0] and "cost       not known" in said and "0 of 20 answers before, 20 with it" in said and "mended     10 items" in said and "--settle" in said
    question, = (tmp_path / "out/state/human").glob("*.question.json")
    question.with_name(question.name.replace("question", "answer")).write_text('{"choice": "approve"}')
    assert admit.main([str(bench.package), "--out", str(tmp_path / "out"), "--settle"]) == 0
    assert tree.files(bench.package) == tree.files(changed)
    assert admit.main([str(bench.package), "--out", str(tmp_path / "out"), "--undo", "nothing"]) == 3


# -- round two of case 6, put through the gate on its kept answers

@pytest.fixture(scope="module")
def round_two(tmp_path_factory):
    """The three versions of the SQL agent, and what each answered on the 99 closed questions."""
    tmp, kept = tmp_path_factory.mktemp("round-two"), ROOT / "bench/case6/results/sql"
    versions = [shutil.copytree(ROOT / "projects/sql-agent", tmp / "moved in")]
    for name, change, strip in (("after round one", kept / "adopted.diff", 3), ("last", kept / "round2/proposal.diff", 1)):
        versions.append(shutil.copytree(versions[-1], tmp / name))
        subprocess.run(["git", "apply", f"-p{strip}", str(change)], cwd=versions[-1], check=True, capture_output=True)
    shutil.copyfile(versions[0] / "cases.yaml", versions[-1] / "cases.yaml")      # the case round one added is the owner's, not the change's
    answers = json.loads((kept / "round2/answers.json").read_text())
    (tmp / "items.json").write_text(json.dumps([{"id": a["id"], "input": {"db": a["in"], "question": "", "evidence": ""}} for a in answers]))
    (tmp / "judge.py").write_text('import json, sys\nprint(json.dumps([a["artifact"]["wrong"] for a in json.load(sys.stdin)]))\n')
    return tmp, {v.name: v for v in versions}, answers


@pytest.mark.skipif(admit.sandbox.backend() == "none", reason="nothing holds the package's own scripts here")
@pytest.mark.parametrize("spoilt, cost, says, why", ((25, 2.5, "passed", None), (15, 2.5, "refused", "8 of the 51 items"), (25, 1.5, "refused", "1.5 times that is the most")))
def test_the_change_that_passed_its_exam_under_three_sets_of_rules(round_two, spoilt, cost, says, why, monkeypatch):
    """The counts are those of the exam; whether the change gets in is then the owner's rule, said before."""
    monkeypatch.setattr(Runtime, "_claude_cli", None)                             # nothing is asked
    tmp, versions, answers = round_two
    out = tmp / f"out-{spoilt}-{cost}"
    (tmp / "rules.yaml").write_text(yaml.safe_dump({**RULES, "agent": "analyst", "spoilt": spoilt, "cost": cost}))
    trial = admit.Trial(versions["moved in"], tmp / "items.json", tmp / "judge.py", tmp / "rules.yaml", out, replies=ROOT / "tests/fixtures/replies/sql-agent.yaml")
    for name in ("moved in", "last"):
        laid = tmp / f"laid-{name}"
        if not laid.exists():
            shutil.copytree(versions[name], laid / tree.TARGET)
        for n in (0, 1):
            folder = out / "answers" / tree.of(tree.files(laid))[:16] / str(n + 1)
            folder.mkdir(parents=True)
            for a in answers:
                (folder / f"{a['id']}.json").write_text(json.dumps({"status": "accepted", "artifact": {"wrong": a[name][n]["wrong"]}, "usd": a[name][n]["usd"], "detail": ""}))
    said = trial.admit(versions["last"], by="projects/package-improver")
    exam = json.loads((ROOT / "bench/case6/results/sql/round2/exam.json").read_text())["the last one against"]["moved in"]["by_question"]
    assert said["right"] == {"of": 198, "was": 121, "is": 161} == {"of": exam["items"], "was": exam["was"], "is": exam["is"]}
    assert said["gain_in_points"] == exam["gain_in_points"] and all(abs(a - b) < 1 for a, b in zip(said["middle_95_of_the_gain"], exam["middle_95_of_the_gain"]))
    assert len(said["spoilt"]) == 8 and said["verdict"] == says and (why is None and said["asked"] == "not_yet" or why in said["why"][0])
