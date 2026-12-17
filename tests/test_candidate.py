"""What a task writes waits in a copy of the world until the task is accepted; what a parent
accepts it has checked in the world itself; a trial copy is built from what stands now, in the
child systems too; and a listing starts inside the world."""
import os
import threading

import pytest
from conftest import build, case, run_case, world_for

from hurm import candidate
from hurm.memory import mint
from hurm.tooluse import BadCall
from records import Assignment, Stop
from test_kinds import FILES, caller


def clerk(projects, tmp_path, replies=None, ledger=None):
    """The single clerk on a world of its own; its one write tool takes ledger/*.json."""
    world = tmp_path / "world"
    (world / "ledger").mkdir(parents=True)
    for name, text in (ledger or {}).items():
        (world / "ledger" / name).write_text(text)
    c = case(projects / "single-agent", "charge-once")
    system = build(projects / "single-agent", tmp_path / "s", replies=c["replies"] if replies is None else replies,
                   world=world)
    return system, c, world


def copies(system):
    return sorted(p.name for p in (system.hurm.runtime.dir.parent / "candidates").glob("*"))


# -- accepted: the world gets what changed, and the copy is gone

def test_an_accepted_task_puts_what_it_wrote_into_the_world_and_says_what(projects, tmp_path):
    system, c, world = clerk(projects, tmp_path, ledger={"B-02.json": "45"})
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "accepted" and (world / "ledger" / "A-17.json").read_text() == "30"
    put = system.hurm.runtime.logged("delivered")
    assert [(p["task_id"], list(p["files"]), p["deleted"]) for p in put] == [("T-1", ["ledger/A-17.json"], [])]
    assert put[0]["files"]["ledger/A-17.json"] == candidate.digest(world / "ledger" / "A-17.json")
    assert copies(system) == [] and (world / "ledger" / "B-02.json").read_text() == "45"


def test_the_write_tool_acts_on_the_copy_while_the_task_runs(projects, tmp_path):
    system, c, world = clerk(projects, tmp_path)
    seen = {}
    real = system.hurm.tooluse.get("ledger.charge").function

    def watched(ctx, **args):
        seen["world"], result = ctx.world, real(ctx, **args)
        seen["in_the_world"] = (world / "ledger" / "A-17.json").exists()
        return result
    system.hurm.tooluse.get("ledger.charge").function = watched
    assert system.run(c["payload"], task_id="T-1").status == "accepted"
    assert seen == {"world": tmp_path / "s" / "candidates" / "T-1" / "world", "in_the_world": False}


# -- not accepted: the world is as it was, and the copy stays

def test_a_task_that_is_not_accepted_leaves_the_world_as_it_was(projects, tmp_path):
    replies = case(projects / "single-agent", "charge-once")["replies"]
    replies["clerk"][-1] = {"blocker": "the card was declined after all"}
    system, c, world = clerk(projects, tmp_path, replies=replies)
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and list((world / "ledger").iterdir()) == []
    kept = tmp_path / "s" / "candidates" / "T-1" / "world" / "ledger" / "A-17.json"
    assert kept.read_text() == "30"                              # for whoever looks at what the run did
    held = system.hurm.runtime.logged("withheld")
    assert [(h["task_id"], h["status"], h["files"]) for h in held] == [("T-1", "blocked", ["ledger/A-17.json"])]
    assert system.hurm.runtime.logged("delivered") == []


def test_a_fix_that_is_not_accepted_leaves_the_file_it_was_fixing(projects, tmp_path):
    bad = {"files": {"src/stats.py": "def median(xs):\n    return -1\n"}}
    system, out = run_case(projects / "bug-fix", tmp_path / "s", "median-of-an-even-list", replies={"fixer": [bad, bad]})
    assert out.status == "not_accepted"
    before = case(projects / "bug-fix", "median-of-an-even-list")["world"]["src/stats.py"]
    assert (system.hurm.world / "src" / "stats.py").read_text() == before


def test_a_parent_that_fails_leaves_nothing_a_child_wrote(projects, tmp_path):
    c = case(projects / "release-desk", "announce-last-three")
    c["replies"]["director"][-1] = {"blocker": "the announcement cannot go out"}
    world = world_for(projects / "release-desk", c, tmp_path / "w")
    system = build(projects / "release-desk", tmp_path / "s", replies=c["replies"], world=world)
    out = system.run(c["payload"])
    returned = {r["to"]: r["status"] for r in system.hurm.runtime.logged("returns")}
    assert out.status == "blocked" and returned["notes"] == "accepted"       # the child was accepted, by itself
    assert not (world / "RELEASE_NOTES.draft.md").exists()
    assert copies(system.children["notes"]) == []                # the child shared its caller's copy: it kept none


# -- the world moved, or would not take the change: nothing is written, and that is not accepted work

def test_a_world_that_changed_under_the_task_gets_nothing_and_the_task_is_blocked(projects, tmp_path):
    system, c, world = clerk(projects, tmp_path)
    real = system.hurm.tooluse.get("ledger.charge").function

    def someone_else_first(ctx, **args):
        (world / "ledger" / "A-17.json").write_text("31")        # written to the world while the task ran
        return real(ctx, **args)
    system.hurm.tooluse.get("ledger.charge").function = someone_else_first
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and "the world changed under this task (ledger/A-17.json)" in out.detail
    assert (world / "ledger" / "A-17.json").read_text() == "31"
    assert system.hurm.runtime.fleet()[-1]["status"] == "blocked"            # the record says the same
    assert system.hurm.runtime.logged("errors")[-1]["failed"][-1]["criterion"] == "delivered"
    assert copies(system) == ["T-1"]


def test_a_change_that_cannot_all_be_written_is_all_taken_back(projects, tmp_path, monkeypatch):
    replies = case(projects / "single-agent", "charge-once")["replies"]
    second = {"call": {"tool": "ledger.charge", "args": {"path": "ledger/B-02.json", "text": "46"}}}
    replies["clerk"] = replies["clerk"][:2] + [second] + replies["clerk"][2:]
    system, c, world = clerk(projects, tmp_path, replies=replies, ledger={"B-02.json": "45"})
    real = candidate.digest

    def second_read_back_fails(path):
        return "not what was written" if path == world / "ledger" / "B-02.json" and path.read_text() == "46" else real(path)
    monkeypatch.setattr(candidate, "digest", second_read_back_fails)
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and "nothing was written to the world" in out.detail
    assert not (world / "ledger" / "A-17.json").exists()         # the first file was in, and is out again
    assert (world / "ledger" / "B-02.json").read_text() == "45"


def test_only_files_inside_a_write_scope_leave_the_copy(projects, tmp_path):
    system, c, world = clerk(projects, tmp_path)
    real = system.hurm.tooluse.get("ledger.charge").function

    def and_one_more(ctx, **args):
        (ctx.world / "notes.txt").write_text("left by something that is no write tool")
        return real(ctx, **args)
    system.hurm.tooluse.get("ledger.charge").function = and_one_more
    assert system.run(c["payload"], task_id="T-1").status == "accepted"
    assert sorted(p.name for p in world.rglob("*") if p.is_file()) == ["A-17.json"]


def test_work_that_goes_on_after_its_task_ended_reads_and_writes_nothing(projects, tmp_path):
    system, c, world = clerk(projects, tmp_path)
    iface, late = system.agents["clerk"].interface, {}

    def after_the_task(run):
        try:
            iface.call(run, "ledger.charge", path="ledger/Z-99.json", text="99")
        except Stop as stop:
            late["stop"] = str(stop)
    with candidate.for_task(system, "T-2"):
        import contextvars
        run = iface.open(Assignment("T-2", "clerk", "human", {}))
        thread = threading.Thread(target=contextvars.copy_context().run, args=(after_the_task, run))
    thread.start()                                               # the task is over; its thread is not
    thread.join(5)
    assert "the task this work belonged to is over" in late["stop"]
    assert not (world / "ledger" / "Z-99.json").exists()


def test_a_system_that_cannot_write_works_on_the_world_itself(projects, tmp_path):
    system, call = caller(projects, tmp_path, "repo-qa", "answerer", FILES)
    assert candidate.for_task(system, "T-1") is None


# -- a parent checks the world, not what it was told

@pytest.fixture
def desk(projects, tmp_path):
    def run(change):
        c = case(projects / "release-desk", "announce-last-three")
        change(c["replies"]["director"])
        world = world_for(projects / "release-desk", c, tmp_path / "w")
        system = build(projects / "release-desk", tmp_path / "s", replies=c["replies"], world=world)
        return system, system.run(c["payload"])
    return run


def test_an_announcement_put_together_without_the_notes_is_not_accepted(desk):
    def only_the_last_reply(replies):
        del replies[:-1]
    system, out = desk(only_the_last_reply)
    assert out.status != "accepted" and system.hurm.runtime.logged("assignments") == []
    assert out.failed[0]["criterion"] == "every-item-is-in-the-notes-file"


def test_an_item_changed_on_the_way_up_is_not_accepted(desk):
    def another_commit(replies):
        replies[-1]["artifact"]["items"][0]["commit"] = "abcdef0"
    system, out = desk(another_commit)
    assert out.status != "accepted" and len(system.hurm.runtime.logged("assignments")) == 2
    assert out.failed[0]["criterion"] == "items-are-the-commits-in-the-range"
    assert out.failed[0]["observation"]["invented"] == ["abcdef0"]


def test_an_items_text_changed_on_the_way_up_is_not_accepted(desk):
    def another_text(replies):
        replies[-1]["artifact"]["items"][0]["text"] = "The kettle now makes coffee."
    system, out = desk(another_text)
    assert out.status != "accepted" and out.failed[0]["criterion"] == "every-item-is-in-the-notes-file"


# -- a trial copy is built from what stands now, in the systems under it too

def test_a_trial_copy_has_a_child_systems_definitions_as_they_stand_now(projects, tmp_path):
    system = build(projects / "recursive-system", tmp_path / "s", replies={})
    billing = system.children["desk"].children["billing"]        # two levels down
    billing.hurm.memory.commit(mint("reusable-change", "test", "owner"), "prompts", "clerk", "adopted in the child")
    copy = system.hurm.runtime.rebuild(tmp_path / "trial", replies={}, answers={})
    theirs = copy.children["desk"].children["billing"].hurm.memory
    assert theirs.read("prompts", "clerk") == "adopted in the child"
    assert copy.children["desk"].children["answers"].hurm.memory.read("prompts", "writer") == \
        system.children["desk"].children["answers"].hurm.memory.read("prompts", "writer")


def test_a_trial_copy_can_be_given_a_proposal_for_a_child_system(projects, tmp_path):
    system = build(projects / "recursive-system", tmp_path / "s", replies={})
    proposed = {"systems": {"desk": {"systems": {"billing": {"prompts": {"clerk": "proposed for the child"}}}}}}
    copy = system.hurm.runtime.rebuild(tmp_path / "trial", overrides=proposed, replies={}, answers={})
    assert copy.children["desk"].children["billing"].hurm.memory.read("prompts", "clerk") == "proposed for the child"
    assert system.children["desk"].children["billing"].hurm.memory.read("prompts", "clerk") != "proposed for the child"


# -- a listing starts inside the world

def test_a_listing_that_starts_through_a_folder_link_out_of_the_world_is_refused(projects, tmp_path):
    outside = tmp_path / "outside" / "deep"
    outside.mkdir(parents=True)
    (outside / "secret.txt").write_text("not yours\n")
    (tmp_path / "world" / "kettle").mkdir(parents=True)
    os.symlink(tmp_path / "outside", tmp_path / "world" / "kettle" / "out")
    system, call = caller(projects, tmp_path, "repo-qa", "answerer", FILES)
    for under in ("kettle/out", "kettle/out/deep"):              # the link itself, and a folder beyond it
        with pytest.raises(BadCall, match="outside the world"):
            call("repo.list", under=under)
    assert system.hurm.runtime.logged("tool-calls")[-1]["outcome"] == "refused"
    assert "kettle/out/deep/secret.txt" not in call("repo.list")["files"]
    assert call("repo.list", under="kettle")["files"] == ["kettle/deep/more.py", "kettle/settings.py"]


# -- found by review: a change that fails half way leaves nothing behind

def test_a_file_that_could_not_be_put_leaves_no_part_of_itself(projects, tmp_path, monkeypatch):
    import shutil
    system, c, world = clerk(projects, tmp_path, ledger={"B-02.json": "45"})
    real = shutil.copy2

    def written_and_then_fails(src, dst, **how):
        real(src, dst, **how)
        if str(src).startswith(str(tmp_path / "s" / "candidates")):
            raise OSError("the disk is full")
    monkeypatch.setattr(candidate.shutil, "copy2", written_and_then_fails)
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and "nothing was written to the world" in out.detail
    assert sorted(p.name for p in (world / "ledger").iterdir()) == ["B-02.json"]


def test_a_file_that_cannot_be_put_back_is_named_and_the_rest_are_put_back(projects, tmp_path, monkeypatch):
    from pathlib import Path
    replies = case(projects / "single-agent", "charge-once")["replies"]
    more = [{"call": {"tool": "ledger.charge", "args": {"path": f"ledger/{n}.json", "text": "46"}}} for n in ("B-02", "C-03")]
    replies["clerk"] = replies["clerk"][:2] + more + replies["clerk"][2:]
    system, c, world = clerk(projects, tmp_path, replies=replies, ledger={"B-02.json": "45", "C-03.json": "45"})
    real_digest, real_write = candidate.digest, Path.write_bytes

    def last_read_back_fails(path):
        return "not what was written" if path == world / "ledger" / "C-03.json" and path.read_text() == "46" else real_digest(path)

    def one_cannot_be_put_back(self, data):
        if self == world / "ledger" / "B-02.json":
            raise OSError("read-only now")
        return real_write(self, data)
    monkeypatch.setattr(candidate, "digest", last_read_back_fails)
    monkeypatch.setattr(Path, "write_bytes", one_cannot_be_put_back)
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and "ledger/B-02.json" in out.detail and "could not be put back" in out.detail
    assert "nothing was written to the world" not in out.detail
    assert not (world / "ledger" / "A-17.json").exists()          # put back
    assert (world / "ledger" / "C-03.json").read_text() == "45"   # put back, though the one before it could not be
    assert (world / "ledger" / "B-02.json").read_text() == "46"   # and this is the one the Output names


# -- found by the second review: the announcement cannot pick the file it is checked against

def test_an_announcement_that_names_another_file_as_its_notes_is_not_accepted(desk):
    """No delegation at all: the items are the real commits, their texts are words of the README,
    and the README is named as the notes file."""
    def made_up(replies):
        last = replies[-1]["artifact"]
        del replies[:-1]
        last["notes_file"] = "README.md"
        for item, text in zip(last["items"], ("", "kettle", "boil")):
            item["text"] = text
    system, out = desk(made_up)
    assert out.status != "accepted" and system.hurm.runtime.logged("assignments") == []
    assert out.failed[0]["criterion"] == "every-item-is-in-the-notes-file"


def test_items_whose_texts_changed_places_on_the_way_up_are_not_accepted(desk):
    def swapped(replies):
        items = replies[-1]["artifact"]["items"]
        items[0]["text"], items[1]["text"] = items[1]["text"], items[0]["text"]
    system, out = desk(swapped)
    assert out.status != "accepted" and len(system.hurm.runtime.logged("assignments")) == 2
    assert out.failed[0]["criterion"] == "every-item-is-in-the-notes-file" and len(out.failed[0]["observation"]["absent"]) == 2


def test_an_item_with_no_text_is_not_accepted(desk):
    def emptied(replies):
        replies[-1]["artifact"]["items"][2]["text"] = ""
    system, out = desk(emptied)
    assert out.status != "accepted" and out.failed[0]["criterion"] == "every-item-is-in-the-notes-file"


def test_a_commit_id_with_more_on_it_is_not_one_of_the_listed(desk):
    def longer(replies):
        replies[-1]["artifact"]["items"][0]["commit"] += "FAKE"
    system, out = desk(longer)
    assert out.status != "accepted" and out.failed[0]["criterion"] == "items-are-the-commits-in-the-range"


def test_a_text_that_is_empty_is_in_no_file():
    from sate.evaluate import Evaluate
    call = lambda tool, **a: {"text": "one line\n", "to": 1, "total_lines": 1}             # noqa: E731
    ok, seen = Evaluate._file_has({"tool": "t", "path": "f", "text": "{x}"}, {}, lambda t, i=None: "  ", call)
    assert ok is False and seen["looked_for"] == 1


# -- a link inside the world is not a second name for a file the tool may not touch

def test_a_link_inside_the_world_does_not_lead_to_what_a_tool_leaves_out(tmp_path):
    from hurm.tooluse import Scope
    from records import BadCall
    world = tmp_path / "w"
    (world / ".git").mkdir(parents=True), (world / "src").mkdir()
    (world / ".git" / "config").write_text("secret"), (world / "src" / "a.py").write_text("a")
    (world / "ok").symlink_to(world / ".git", target_is_directory=True)
    (world / "src" / "b.py").symlink_to(world / ".git" / "config")
    scope = Scope({"paths": ["**/*"], "exclude": [".git/**"]})
    assert scope.files(world, "ok") == [] and scope.files(world) == ["src/a.py"]
    for name in ("ok/config", "src/b.py"):
        with pytest.raises(BadCall, match="outside this tool's paths"):
            scope.resolve(world, name)
    assert scope.resolve(world, "src/a.py") == world / "src" / "a.py"


# -- a change that was accepted and could not be delivered is not left on record as accepted

def test_the_record_of_a_run_that_was_not_delivered_says_so(projects, tmp_path):
    system, c, world = clerk(projects, tmp_path)
    real = system.hurm.tooluse.get("ledger.charge").function

    def someone_else_first(ctx, **args):
        (world / "ledger" / "A-17.json").write_text("31")
        return real(ctx, **args)
    system.hurm.tooluse.get("ledger.charge").function = someone_else_first
    out = system.run(c["payload"], task_id="T-1")
    memory, clerk_writes = system.hurm.memory, system.agents["clerk"].interface.writes
    states = [s for s in clerk_writes if memory.sources[s]["form"] == "state"]
    assert out.status == "blocked" and states
    for sid in states:
        record = memory.read_json(sid, "T-1.json")
        assert record["status"] == "blocked" and "the world changed under this task" in record["detail"]
    for sid in (s for s in clerk_writes if memory.sources[s]["form"] == "log"):
        assert "not delivered" in memory.read(sid, f"{out.run_id}.md")


def test_an_announcement_that_names_an_old_file_as_its_notes_is_not_accepted(projects, tmp_path):
    """No delegation, and a file already in the world that holds every line: the announcement
    names that file as its notes. The check reads the file the notes system writes, by its name."""
    c = case(projects / "release-desk", "announce-last-three")
    last = c["replies"]["director"][-1]["artifact"]
    del c["replies"]["director"][:-1]
    world = world_for(projects / "release-desk", c, tmp_path / "w")
    (world / "OLD.md").write_text("".join(f"- {i['text']} ({i['commit']})\n" for i in last["items"]))
    last["notes_file"] = "OLD.md"
    system = build(projects / "release-desk", tmp_path / "s", replies=c["replies"], world=world)
    out = system.run(c["payload"])
    assert out.status != "accepted" and system.hurm.runtime.logged("assignments") == []
    assert out.failed[0]["criterion"] == "every-item-is-in-the-notes-file"


def test_a_short_id_with_more_on_it_is_not_one_of_the_listed():
    from sate.evaluate import Evaluate
    c = {"field": "items", "key": "commit", "tool": "git.log"}
    listing = lambda tool, **a: {"stdout": "0fcfae0 one\n1234567 two\n"}                    # noqa: E731
    art = lambda *ids: {"items": [{"commit": i} for i in ids]}                              # noqa: E731
    assert Evaluate._listed_by(c, art("0fcfae0", "1234567"), None, listing)[0] is True
    ok, seen = Evaluate._listed_by(c, art("0fcfae0FAKE", "1234567"), None, listing)
    assert ok is False and seen["invented"] == ["0fcfae0FAKE"] and seen["left_out"] == ["0fcfae0"]
    full = lambda tool, **a: {"stdout": "0fcfae0aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa one\n"}      # noqa: E731
    assert Evaluate._listed_by(c, art("0fcfae0"), None, full)[0] is True          # a short id of a listed one
