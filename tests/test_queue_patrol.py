"""projects/queue-patrol: a patrol for a dispatch queue. Its oracle checks that every quote and
every entry named reads back from the ticket's record; it does not read for meaning. Whether an
answer is right is judged outside the package (bench/case5)."""
import importlib.util
import json
import sys

import pytest
import yaml
from conftest import ROOT, case, run_case

import package as packages

CASES = ["a-question-nobody-answered", "a-reply-that-leaves-nothing"]


def loaded(name, path):
    sys.dont_write_bytecode = True                   # a .pyc in the package would be a file no tool names
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def reads_back():
    return loaded("patrol_reads_back", ROOT / "projects" / "queue-patrol" / "oracles" / "reads_back.py")


@pytest.fixture(scope="module")
def status():
    return loaded("patrol_status", ROOT / "projects" / "queue-patrol" / "tools" / "status.py")


def laid_out(projects, tmp_path, name):
    world = tmp_path / name
    world.mkdir()
    for rel, text in case(projects / "queue-patrol", name)["world"].items():
        (world / rel).write_text(text)
    return world


def test_the_package_is_accepted(projects):
    assert packages.check(packages.read(projects / "queue-patrol"), projects / "queue-patrol") == []


def test_the_patrol_has_no_tool_that_writes(projects):
    tools = packages.read(projects / "queue-patrol")["hurm"]["tooluse"]["tools"]
    assert "write_file" not in {t["kind"] for t in tools}
    assert not [t for t in tools if t["kind"] == "run"]          # and no command of its own choosing


@pytest.mark.parametrize("name", CASES)
def test_the_patrol_answers_a_ticket_and_its_oracle_accepts_it(projects, tmp_path, name):
    system, out = run_case(projects / "queue-patrol", tmp_path / "s", name)
    expect = case(projects / "queue-patrol", name)["expect"]
    assert out.status == "accepted", out.failed
    assert out.artifact["verdict"] == expect["artifact"]["verdict"]


def test_words_that_do_not_stand_in_the_reply_are_turned_down(projects, tmp_path):
    """The first answer of the recorded case quotes words the worker did not write."""
    replies = case(projects / "queue-patrol", CASES[0])["replies"]["patrol"]
    wrong = replies[:next(i for i, r in enumerate(replies) if "artifact" in r) + 1]
    system, out = run_case(projects / "queue-patrol", tmp_path / "s", CASES[0], replies={"patrol": wrong + wrong})
    assert out.status == "not_accepted"
    assert "do not stand in the reply named" in json.dumps(out.failed)


@pytest.mark.parametrize("change, said", [
    (lambda a: a["left"][0].update(by="c102"), "not later than the reply"),
    (lambda a: a["left"][0].update(by="c999"), "not the id of an entry of the record"),
    (lambda a: a["left"][0].update({"from": "c103"}), "not the id of a reply of the worker"),
    (lambda a: a["left"][1].update(by="c103"), "a thing not taken names an entry"),
    (lambda a: a.update(verdict="all_taken"), "the verdict is not the one the list gives"),
    (lambda a: a.update(ticket=8), "not about this ticket"),
    (lambda a: a["left"].append(dict(a["left"][0])), "the same words are given twice"),
    (lambda a: a["left"][0].update(quote="the job"), "characters long"),
])
def test_the_oracle_turns_down_what_does_not_read_back(projects, tmp_path, reads_back, change, said):
    world = laid_out(projects, tmp_path, CASES[0])
    answer = json.loads(json.dumps(case(projects / "queue-patrol", CASES[0])["replies"]["patrol"][-1]["artifact"]))
    assert reads_back.problems(answer, world) == []
    change(answer)
    assert said in json.dumps(reads_back.problems(answer, world))


def test_the_package_does_not_carry_the_answer(projects, tmp_path, reads_back):
    """The oracle accepts an answer that reads back and is wrong: the question nobody answered,
    said to be taken by a comment that is about the other thing. Reading for meaning is outside."""
    world = laid_out(projects, tmp_path, CASES[0])
    answer = json.loads(json.dumps(case(projects / "queue-patrol", CASES[0])["replies"]["patrol"][-1]["artifact"]))
    answer["left"][1].update(taken=True, by="c103")
    answer["verdict"] = "all_taken"
    assert reads_back.problems(answer, world) == []


def test_the_status_script_tells_what_the_labels_and_the_clock_show(projects, tmp_path, status):
    world = laid_out(projects, tmp_path, CASES[0])
    said = status.status(world)
    assert [r["id"] for r in said["replies"]] == ["c102"]            # the note that it was claimed is not a reply
    assert [e["id"] for e in said["later"]] == ["c103"]
    assert said["flags"] == [{"flag": "completed_still_open", "at": "2026-01-05T09:20:01Z", "minutes": 160}]
    line = said["replies"][0]["line"]
    assert (world / "thread.md").read_text().split("\n")[line - 1].startswith("## [c102] ")


def test_a_failed_run_nobody_answered_is_flagged_with_how_long(projects, tmp_path, status):
    world = laid_out(projects, tmp_path, CASES[1])
    thread = json.loads((world / "thread.json").read_text())
    thread = thread[:3] + [
        {"id": "c210", "at": "2026-01-05T11:09:00Z", "kind": "comment", "by": "Gemini", "text": "[Gemini] did not run: the reason is in the local log."},
        {"id": "e9", "at": "2026-01-05T11:09:01Z", "kind": "label on", "label": "queue/blocked"}]
    (world / "thread.json").write_text(json.dumps(thread))
    flags = status.status(world)["flags"]
    assert {"flag": "failed_run", "at": "2026-01-05T11:09:00Z", "minutes": 51, "ended_by": None} in flags
    assert {"flag": "blocked", "at": "2026-01-05T11:09:01Z", "minutes": 51, "still": True} in flags


def test_the_cases_are_tickets_as_the_snapshot_writes_them(projects):
    """The hand-written cases keep the layout of a real ticket's folder."""
    snapshot = loaded("snapshot", ROOT / "bench" / "case5" / "snapshot.py")
    for c in yaml.safe_load((projects / "queue-patrol" / "cases.yaml").read_text()):
        ticket, thread, mentions = (json.loads(c["world"][f"{n}.json"]) for n in ("ticket", "thread", "mentions"))
        assert snapshot.render(ticket, thread, mentions) == c["world"]
