"""The fixed kinds of tool and of check that a package names. Nothing in a package is code: each
kind is written once, in src, and these tests hold it to what its docstring says."""
import os

import pytest
from conftest import build, kettle

from hurm.tooluse import BadCall
from records import Assignment


def caller(projects, tmp_path, name, agent, files=None, world=None):
    """A system built on a world, and a way to call AGENT's tools as its Act stage would."""
    world = world or tmp_path / "world"
    for rel, text in (files or {}).items():
        (world / rel).parent.mkdir(parents=True, exist_ok=True)
        (world / rel).write_text(text)
    system = build(projects / name, tmp_path / "s", replies={}, world=world)
    iface = system.agents[agent].interface
    run = iface.open(Assignment("t1", agent, "human", {}))
    return system, lambda tool, **args: iface.call(run, tool, **args)


FILES = {"README.md": "# kettle\n\nBoils water.\n", "kettle/settings.py": "BOIL_TIMEOUT_S = 240\nPOLL_S = 2\n",
         "kettle/deep/more.py": "x = 1\n", ".git/config": "[core]\n", "notes/secret.txt": "kettle secret\n"}


# -- the read kinds

def test_read_file_numbers_its_lines_and_stops_at_max_lines(projects, tmp_path):
    (tmp_path / "world").mkdir()
    (tmp_path / "world" / "long.txt").write_text("".join(f"line {n}\n" for n in range(1, 301)))
    _, call = caller(projects, tmp_path, "repo-qa", "answerer", FILES)
    got = call("repo.read", path="kettle/settings.py")
    assert got["text"] == "1| BOIL_TIMEOUT_S = 240\n2| POLL_S = 2" and got["total_lines"] == 2
    got = call("repo.read", path="long.txt", start=50)
    assert (got["from"], got["to"]) == (50, 249)                        # max_lines: 200


@pytest.mark.parametrize("path", [".git/config", "/etc/hosts", "../outside", "kettle/../../outside", "nothing.txt"])
def test_read_file_refuses_what_is_outside_its_paths_and_says_so(projects, tmp_path, path):
    system, call = caller(projects, tmp_path, "repo-qa", "answerer", FILES)
    with pytest.raises(BadCall):
        call("repo.read", path=path)
    assert system.hurm.runtime.logged("tool-calls")[-1]["outcome"] == "refused"


def test_a_link_that_leads_out_of_the_world_is_not_followed(projects, tmp_path):
    (tmp_path / "outside.txt").write_text("not yours\n")
    (tmp_path / "world").mkdir()
    os.symlink(tmp_path / "outside.txt", tmp_path / "world" / "link.txt")
    _, call = caller(projects, tmp_path, "repo-qa", "answerer", FILES)
    with pytest.raises(BadCall, match="outside the world"):
        call("repo.read", path="link.txt")
    assert "link.txt" not in call("repo.list")["files"]


def test_list_files_leaves_out_what_is_excluded(projects, tmp_path):
    _, call = caller(projects, tmp_path, "repo-qa", "answerer", FILES)
    assert call("repo.list")["files"] == ["README.md", "kettle/deep/more.py", "kettle/settings.py", "notes/secret.txt"]
    assert call("repo.list", under="kettle")["files"] == ["kettle/deep/more.py", "kettle/settings.py"]
    with pytest.raises(BadCall):
        call("repo.list", under="../")


def test_one_star_stays_in_its_folder_and_two_cross_folders(projects, tmp_path):
    from hurm.tooluse import Scope
    one, two = Scope({"paths": ["kettle/*.py"]}), Scope({"paths": ["kettle/**/*.py"]})
    assert one.allows("kettle/settings.py") and not one.allows("kettle/deep/more.py")
    assert two.allows("kettle/settings.py") and two.allows("kettle/deep/more.py")
    assert not two.allows("other/kettle/x.py")


def test_search_is_bounded_and_says_when_there_is_more(projects, tmp_path):
    many = {f"f{n:02}.txt": "kettle\n" * 3 for n in range(20)}
    _, call = caller(projects, tmp_path, "repo-qa", "answerer", {**FILES, **many})
    got = call("repo.search", text="KETTLE")
    assert len(got["hits"]) == 40 and got["more"] is True
    assert all(h["path"] != ".git/config" for h in got["hits"])
    with pytest.raises(BadCall):
        call("repo.search", text="  ")


def test_memory_read_reads_inside_the_agents_scope_only(projects, tmp_path):
    _, call = caller(projects, tmp_path, "release-notes", "tuner")
    assert "release notes" in call("prompt.read", name="writer")["text"].lower()


# -- run: a fixed command

@pytest.fixture
def git_writer(projects, tmp_path):
    repo = kettle.make(tmp_path / "world")
    return caller(projects, tmp_path, "release-notes", "writer", world=repo)


def test_run_fills_its_command_from_arguments_that_fit_their_pattern(git_writer):
    _, call = git_writer
    got = call("git.log", range="HEAD~2..HEAD")
    assert got["exit"] == 0 and got["stdout"].splitlines() == [
        "0375b41 Document the boil timeout in the README", "0fcfae0 Poll the temperature every 2 s"]


@pytest.mark.parametrize("value", ["--all", "-p", "HEAD; rm -rf /", "HEAD", "$(id)..HEAD", "HEAD~2..HEAD --output=x"])
def test_run_refuses_an_argument_that_does_not_fit_and_runs_nothing(git_writer, value):
    system, call = git_writer
    with pytest.raises(BadCall, match="does not match"):
        call("git.log", range=value)
    assert system.hurm.runtime.logged("tool-calls")[-1]["outcome"] == "refused"


def test_run_sees_none_of_the_callers_settings(git_writer, monkeypatch):
    system, call = git_writer
    monkeypatch.setenv("GIT_DIR", "/nowhere")                  # would send git elsewhere if it got through
    assert call("git.show", commit="0375b41")["exit"] == 0


def test_run_output_is_cut_at_max_chars(git_writer):
    _, call = git_writer
    got = call("git.show", commit="6c8d0fe")
    assert len(got["stdout"]) <= 6000


# -- write_file

def test_write_file_writes_inside_its_paths_and_reads_the_file_back(projects, tmp_path):
    system, call = caller(projects, tmp_path, "release-notes", "writer")
    call("notes.write", path="RELEASE_NOTES.draft.md", text="- one\n")
    assert (system.hurm.world / "RELEASE_NOTES.draft.md").read_text() == "- one\n"
    record = system.hurm.runtime.logged("tool-calls")[-1]
    assert (record["mode"], record["outcome"], record["readback"]) == ("act", "ok", True)
    with pytest.raises(BadCall):
        call("notes.write", path="README.md", text="gone\n")
    assert not (system.hurm.world / "README.md").exists()


# -- the checks

def run_answerer(projects, tmp_path, sources):
    answer = {"artifact": {"answer": "BOIL_TIMEOUT_S is 240.", "sources": sources}}
    system = build(projects / "repo-qa", tmp_path / "s", replies={"answerer": [answer, answer]}, world=tmp_path / "world")
    for rel, text in FILES.items():
        (system.hurm.world / rel).parent.mkdir(parents=True, exist_ok=True)
        (system.hurm.world / rel).write_text(text)
    return system.run({"question": "What is the boil timeout?"})


def test_cites_passes_a_quote_on_its_line_or_near_it(projects, tmp_path):
    out = run_answerer(projects, tmp_path, [{"path": "kettle/settings.py", "line": 2, "quote": "BOIL_TIMEOUT_S  =  240"}])
    assert out.status == "accepted"


@pytest.mark.parametrize("cite", [{"path": "kettle/settings.py", "line": 1, "quote": "BOIL_TIMEOUT_S = 999"},
                                  {"path": "kettle/other.py", "line": 1, "quote": "BOIL_TIMEOUT_S = 240"},
                                  {"path": ".git/config", "line": 1, "quote": "[core]"},
                                  {"path": "kettle/settings.py", "quote": "BOIL_TIMEOUT_S = 240"}])
def test_cites_fails_a_quote_that_is_not_there(projects, tmp_path, cite):
    out = run_answerer(projects, tmp_path, [cite])
    assert out.status == "not_accepted" and out.detail == "quotes-are-on-their-lines"
    assert out.failed[0]["observation"]["citations"][0]["ok"] is False


def notes(projects, tmp_path, items, text):
    repo = kettle.make(tmp_path / "world")
    reply = [{"call": {"tool": "notes.write", "args": {"path": "RELEASE_NOTES.draft.md", "text": text}}},
             {"artifact": {"file": "RELEASE_NOTES.draft.md", "items": items}}]
    system = build(projects / "release-notes", tmp_path / "s", replies={"writer": reply * 2}, world=repo)
    return system.run({"range": "HEAD~2..HEAD"}, to="writer")


ITEMS = [{"commit": "0375b41", "text": "- The README explains the boil timeout."},
         {"commit": "0fcfae0", "text": "- The kettle checks the temperature every 2 seconds."}]


def test_listed_by_and_file_has_pass_notes_that_match_the_log_and_the_file(projects, tmp_path):
    out = notes(projects, tmp_path, ITEMS, "\n".join(i["text"] for i in ITEMS) + "\n")
    assert out.status == "accepted", out.failed


@pytest.mark.parametrize("items, word", [(ITEMS[:1], "left_out"),
                                         (ITEMS + [{"commit": "deadbee", "text": "- x"}], "invented"),
                                         (ITEMS + ITEMS[:1], "twice"),
                                         ([{"commit": "0", "text": "- a"}, {"commit": "0f", "text": "- b"}], "invented")])
def test_listed_by_names_what_is_invented_left_out_or_listed_twice(projects, tmp_path, items, word):
    out = notes(projects, tmp_path, items, "\n".join(i["text"] for i in items) + "\n")
    failed = {f["criterion"]: f["observation"] for f in out.failed}
    assert out.status == "not_accepted" and failed["one-item-per-commit"][word]


def test_file_has_fails_an_item_the_file_does_not_hold(projects, tmp_path):
    out = notes(projects, tmp_path, ITEMS, ITEMS[0]["text"] + "\n")
    failed = {f["criterion"]: f["observation"] for f in out.failed}
    assert out.status == "not_accepted" and failed["items-are-in-the-file"]["absent"] == [ITEMS[1]["text"]]


def test_a_pattern_matches_what_the_run_brings_as_written(projects, tmp_path):
    """A payload is data: `.` in it is a dot, not any character."""
    from conftest import edit
    def change(p):
        p["agents"][0]["evaluate"]["criteria"].append(
            {"id": "says-the-task", "object": "outcome", "check": "matches", "field": "answer", "pattern": "{payload.task}"})
    edit(projects / "template", change)
    says = lambda answer: build(projects / "template", tmp_path / answer[:3], replies={"agent": [{"artifact": {"answer": answer}}] * 2})  # noqa: E731
    assert says("abc").run({"task": "a.c"}).status == "not_accepted"
    assert says("a.c").run({"task": "a.c"}).status == "accepted"
