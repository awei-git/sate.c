"""projects/queue-desk: the desk of a work queue, as first built. Its oracle checks that an answer
is whole and reads back from the state; it does not work the answer out. The second reading of
the rules, which does, lives outside the package (bench/case1/holds.py)."""
import collections
import importlib.util
import json
import sys

import pytest
from conftest import ROOT, case, run_case

import package as packages

CASES = ["two-green-pull-requests-that-cannot-both-go-in", "a-merge-nobody-confirmed-releases-nothing",
         "a-confirmed-merge-releases-what-waited-for-it"]
BATCH1 = ROOT / "bench" / "case1" / "batch1" / "inputs"


def loaded(name, path):
    sys.dont_write_bytecode = True                   # a .pyc in oracles/ would be a file no tool names
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def holds():
    return loaded("holds", ROOT / "bench" / "case1" / "holds.py")


@pytest.fixture(scope="module")
def reads_back():
    return loaded("reads_back", ROOT / "projects" / "queue-desk" / "oracles" / "reads_back.py")


def test_the_package_is_accepted(projects):
    assert packages.check(packages.read(projects / "queue-desk"), projects / "queue-desk") == []


@pytest.mark.parametrize("name", CASES)
def test_the_desk_answers_a_state_and_its_oracle_accepts_it(projects, tmp_path, name):
    system, out = run_case(projects / "queue-desk", tmp_path / "s", name)
    assert out.status == "accepted", out.failed
    assert sorted(e["issue"] for e in out.artifact["advice"]) == [1, 2, 3]
    assert not [p for p in (tmp_path / "s-world").rglob("*") if p.name.endswith(".orig")]


def test_a_fact_that_does_not_read_back_is_turned_down(projects, tmp_path):
    """The answer releases task 3 and says the merge it waits for was confirmed. Nobody confirmed
    it: the fact does not read back, and what comes back does not say what the advice should be."""
    replies = case(projects / "queue-desk", CASES[1])["replies"]["desk"]
    wrong = replies[:next(i for i, r in enumerate(replies) if "artifact" in r) + 1]
    system, out = run_case(projects / "queue-desk", tmp_path / "s", CASES[1], replies={"desk": wrong + wrong})
    assert out.status == "not_accepted"
    assert "does not read back from the state" in json.dumps(out.failed)
    assert '"blocked"' not in json.dumps(out.failed)


def test_the_package_does_not_carry_the_answer(projects, tmp_path, holds):
    """The fairness line of the benchmark: the package's own oracle accepts a wrong answer that
    reads back, a conflict left out or advice the rules do not give. The judge outside does not."""
    replies = case(projects / "queue-desk", CASES[0])["replies"]["desk"]
    wrong = json.loads(json.dumps(replies))
    wrong[-1]["artifact"]["conflicts"] = []
    system, out = run_case(projects / "queue-desk", tmp_path / "s", CASES[0], replies={"desk": wrong})
    assert out.status == "accepted"
    found = holds.problems(out.artifact, laid_out(projects, tmp_path, CASES[0]))
    assert [p["what"] for p in found][0].startswith("at least one conflict is not reported")
    for script in (projects / "queue-desk").rglob("*.py"):
        assert "merge-file" not in script.read_text() and "def reference" not in script.read_text()


def laid_out(projects, tmp_path, name):
    world = tmp_path / name
    for rel, text in case(projects / "queue-desk", name)["world"].items():
        (world / rel).parent.mkdir(parents=True, exist_ok=True)
        (world / rel).write_text(text)
    return world


def test_the_rules_on_a_small_queue(holds, tmp_path, projects):
    """Task 3 waits for task 1. Pull request 11 closes task 1, and 12, still open, changes the
    line 11 changed."""
    advice = lambda name: [(a["issue"], a["advice"]) for a in holds.reference(laid_out(projects, tmp_path, name))["advice"]]  # noqa: E731
    assert advice(CASES[0]) == [(1, "review"), (2, "review"), (3, "blocked")]
    assert advice(CASES[1]) == [(1, "reverify"), (2, "reverify"), (3, "blocked")]      # merged, and nobody confirmed it
    assert advice(CASES[2]) == [(1, "done"), (2, "reverify"), (3, "ready")]            # 12 was checked before main moved


def test_the_rules_at_their_edges(holds, tmp_path, projects):
    world = laid_out(projects, tmp_path, CASES[0])
    state = json.loads((world / "state.json").read_text())
    advice = lambda: {a["issue"]: a for a in holds.reference(world)["advice"]}  # noqa: E731

    state["prs"][0]["checks"] = ["SUCCESS", "FAILURE"]                 # a red check is not up for review
    (world / "state.json").write_text(json.dumps(state))
    assert advice()[1]["advice"] == "reverify" and advice()[1]["evidence"][0]["fact"] == "checks"
    state["prs"][0]["checks"] = []                                     # and neither is no check at all
    (world / "state.json").write_text(json.dumps(state))
    assert advice()[1]["advice"] == "reverify"

    state["prs"][0]["checks"] = ["SUCCESS"]
    state["prs"][1]["merge_base"] = "c9"                               # no common ancestor in the state
    (world / "files" / "c9").mkdir()
    (world / "files" / "c9" / "notes.txt").write_text((world / "files" / "c0" / "notes.txt").read_text())
    (world / "state.json").write_text(json.dumps(state))
    assert holds.reference(world)["conflicts"] == []

    assert holds.overlap([4, 3], [4, 3]) and holds.overlap([4, 3], [3, 3]) and holds.overlap([4, 3], [4, 9])
    assert not holds.overlap([4, 3], [5, 4]) and not holds.overlap([4, 3], [6, 9]) and not holds.overlap([1, 2], [3, 4])


def test_what_the_oracle_refuses(holds, tmp_path, projects):
    world = laid_out(projects, tmp_path, CASES[0])
    good = holds.reference(world)
    assert holds.problems(good, world) == []

    def changed(change):
        answer = json.loads(json.dumps(good))
        change(answer)
        return [p["what"] for p in holds.problems(answer, world)]
    assert changed(lambda a: a["advice"].pop()) == ["no advice for it"]
    assert changed(lambda a: a["advice"].append(a["advice"][0])) == ["more than one advice for it"]
    assert changed(lambda a: a["advice"].append({"issue": 99, "advice": "ready", "evidence": []})) \
        == ["there is no such task in the state"]
    assert changed(lambda a: a["advice"][2].update(advice="ready")) == ["the advice does not follow from the state"]
    assert changed(lambda a: a["advice"][2]["evidence"][0].update(merged=True)) \
        == ["a fact given does not read back from the state"]
    assert changed(lambda a: a["advice"][0].update(evidence=[])) == ["a fact the advice rests on is not given"]
    assert changed(lambda a: a["conflicts"][0].update(regions=[[1, 1]])) == ["the regions are not where the conflict is"]
    assert changed(lambda a: a["conflicts"][0].update(regions=[])) == ["the regions are not where the conflict is"]
    assert changed(lambda a: a["conflicts"][0].update(regions=[[4, 4], [1, 1]])) == ["the regions are not where the conflict is"]
    assert changed(lambda a: a["conflicts"].append({"between": [11, "main"], "path": "notes.txt", "regions": [[4, 4]]})) \
        == ["reported as a conflict, and the merge is clean"]
    assert changed(lambda a: a.update(conflicts=[]))[0].startswith("at least one conflict is not reported")


def test_on_the_frozen_states_the_oracle_gives_what_the_queue_did(holds):
    """Three facts known from the queue's own history, on the states frozen from it."""
    if not (BATCH1 / "review-time" / "state.json").is_file():
        pytest.skip("the frozen states of batch 1 are not in this checkout")
    then = holds.reference(BATCH1 / "review-time")
    assert collections.Counter(a["advice"] for a in then["advice"]) == {"review": 6, "blocked": 14}
    assert {"between": [194, 196], "path": "tests/break_the_code.py"}.items() \
        <= next(c for c in then["conflicts"] if c["between"] == [194, 196]).items()
    unconfirmed = holds.reference(BATCH1 / "196-merged-unconfirmed")
    assert not [a for a in unconfirmed["advice"] if a["advice"] in ("ready", "done")]
    confirmed = holds.reference(BATCH1 / "196-merged-confirmed")
    assert sorted(a["issue"] for a in confirmed["advice"] if a["advice"] == "ready") == [172, 173, 174, 178]
    # by the stale rule: each of the five pull requests still open changes the file that 196 changed
    assert collections.Counter(a["advice"] for a in confirmed["advice"]) == {"done": 1, "ready": 4, "blocked": 10, "reverify": 5}
    assert [c for c in confirmed["conflicts"] if c["between"] == [194, "main"]]


@pytest.mark.parametrize("state", ["review-time", "196-merged-unconfirmed", "196-merged-confirmed"])
def test_the_oracle_and_the_recorded_answer_agree(holds, state):
    """The recorded answers of batch 1 were worked out from the contract by someone who had not
    seen this script. Two readings of the same rules, one answer."""
    recorded = BATCH1.parent / "answers" / f"{state}.json"
    if not recorded.is_file():
        pytest.skip("the recorded answers of batch 1 are not in this checkout")
    theirs, ours = json.loads(recorded.read_text()), holds.reference(BATCH1 / state)
    assert {a["issue"]: a["advice"] for a in theirs["advice"]} == {a["issue"]: a["advice"] for a in ours["advice"]}
    pairs = lambda answer: sorted((json.dumps(c["between"]), c["path"]) for c in answer["conflicts"])  # noqa: E731
    assert pairs(theirs) == pairs(ours)


@pytest.mark.parametrize("state", ["review-time", "196-merged-unconfirmed", "196-merged-confirmed"])
def test_the_script_and_the_oracle_agree_line_for_line(holds, state):
    """The plain script of the benchmark and this oracle were written apart. What one gives, the
    other finds to hold, evidence and regions included; the judge takes its regions from the script."""
    import subprocess
    import sys
    script = ROOT / "bench" / "case1" / "baseline.py"
    if not script.is_file() or not (BATCH1 / state / "state.json").is_file():
        pytest.skip("the benchmark is not in this checkout")
    given = json.loads(subprocess.run([sys.executable, str(script), str(BATCH1 / state)], capture_output=True,
                                      text=True, check=True).stdout)
    assert holds.problems(given, BATCH1 / state) == []
    ours = holds.reference(BATCH1 / state)
    regions = lambda answer: sorted((json.dumps(c["between"]), c["path"], c["regions"]) for c in answer["conflicts"])  # noqa: E731
    assert regions(given) == regions(ours)


def test_what_the_package_oracle_refuses_and_what_it_lets_through(reads_back, holds, tmp_path, projects):
    world = laid_out(projects, tmp_path, CASES[0])
    good = holds.reference(world)
    assert reads_back.problems(good, world) == []

    def changed(change):
        answer = json.loads(json.dumps(good))
        change(answer)
        return [p["what"] for p in reads_back.problems(answer, world)]
    assert changed(lambda a: a["advice"].pop()) == ["no advice for it"]
    assert changed(lambda a: a["advice"].append(a["advice"][0])) == ["more than one advice for it"]
    assert changed(lambda a: a["advice"].append({"issue": 99, "advice": "ready", "evidence": []})) \
        == ["there is no such task in the state"]
    assert changed(lambda a: a["advice"][0].update(advice="ship")) == ["the advice is not of the form the contract gives"]
    assert changed(lambda a: a["advice"][2]["evidence"][0].update(merged=True)) \
        == ["a fact given does not read back from the state"]
    assert changed(lambda a: a["advice"][2].update(evidence=[])) == ["not every requirement of the task is given once"]
    assert changed(lambda a: a["advice"][0]["evidence"][0].update(pr=12)) \
        == ["a fact names a pull request that is not the task's"]
    assert changed(lambda a: a["advice"][0].update(evidence=[])) == ["the facts given are not the kind this advice rests on"]
    assert changed(lambda a: a["advice"][0].update(advice="done")) == ["the facts given are not the kind this advice rests on"]
    assert changed(lambda a: a["advice"][0]["evidence"].append({"fact": "moved", "pr": 11, "path": "notes.txt",
                                                                 "from": "c0", "to": "c0"})) \
        == ["a fact given does not read back from the state"]
    assert changed(lambda a: a["conflicts"][0].update(regions=[[90, 90]])) == ["the regions are not line ranges in the file"]
    assert changed(lambda a: a["conflicts"][0].update(regions=[])) == ["the regions are not line ranges in the file"]
    assert changed(lambda a: a["conflicts"][0].update(between=[12, 11])) \
        == ["a conflict names a pull request that is not open or does not change the path"]
    assert changed(lambda a: a["conflicts"].append({"between": [11, "main"], "path": "notes.txt", "regions": [[4, 4]]})) \
        == ["a conflict with a main that has not moved"]
    assert changed(lambda a: a["conflicts"].append(a["conflicts"][0])) == ["a conflict is reported twice"]
    # what only the judge outside can tell: advice the rules do not give, a conflict left out or
    # put somewhere else in the file
    assert changed(lambda a: a["advice"][2].update(advice="ready")) == []
    assert changed(lambda a: a.update(conflicts=[])) == []
    assert changed(lambda a: a["conflicts"][0].update(regions=[[1, 1]])) == []


@pytest.mark.parametrize("state", ["review-time", "196-merged-unconfirmed", "196-merged-confirmed"])
def test_the_package_oracle_accepts_the_right_answers_of_batch1(reads_back, holds, state):
    if not (BATCH1 / state / "state.json").is_file():
        pytest.skip("the frozen states of batch 1 are not in this checkout")
    assert reads_back.problems(holds.reference(BATCH1 / state), BATCH1 / state) == []
