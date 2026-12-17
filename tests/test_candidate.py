"""What a task writes waits in a copy of the world until the task is accepted; what a parent
accepts it has checked in the world itself; a trial copy is built from what stands now, in the
child systems too; and a listing starts inside the world."""
import json
import os
from pathlib import Path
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
def desk(projects, tmp_path, monkeypatch):
    def run(change, before_settle=None):
        c = case(projects / "release-desk", "announce-last-three")
        change(c["replies"]["director"])
        world = world_for(projects / "release-desk", c, tmp_path / "w")
        system = build(projects / "release-desk", tmp_path / "s", replies=c["replies"], world=world)
        if before_settle:                                        # something happens to the world while the task runs
            real = candidate.Candidate.settle
            monkeypatch.setattr(candidate.Candidate, "settle", lambda self, output: (before_settle(world), real(self, output))[1])
        return system, system.run(c["payload"])
    return run


def test_an_announcement_put_together_without_the_notes_is_not_accepted(desk):
    def only_the_last_reply(replies):
        del replies[:-1]
    system, out = desk(only_the_last_reply)
    assert out.status != "accepted" and system.hurm.runtime.logged("assignments") == []
    assert [f["criterion"] for f in out.failed] == ["assignments-accounted", "every-item-is-in-the-notes-file",
                                                    "forwarded-as-returned"]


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


def test_an_answer_swapped_on_the_way_up_is_not_accepted(desk):
    """Both systems were asked and came back accepted; the announcement keeps qa's sources and
    puts another answer beside them. The quotes still read back. The oracle compares what is
    forwarded with what came back, and only it fails."""
    def another_answer(replies):
        replies[-1]["artifact"]["getting_started"]["answer"] = "Download the binary and double-click it."
    system, out = desk(another_answer)
    assert out.status != "accepted" and len(system.hurm.runtime.logged("assignments")) == 2
    assert [f["criterion"] for f in out.failed] == ["forwarded-as-returned"]
    assert out.failed[0]["observation"]["said"] == {"forwarded_as_returned": False,
                                                    "not_as_returned": ["getting_started"]}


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
    real_digest, real_back = candidate.digest, candidate.put_back

    def last_read_back_fails(path):
        return "not what was written" if path == world / "ledger" / "C-03.json" and path.read_text() == "46" else real_digest(path)

    def one_cannot_be_put_back(target, copy):
        if target == world / "ledger" / "B-02.json":
            raise OSError("read-only now")
        return real_back(target, copy)
    monkeypatch.setattr(candidate, "digest", last_read_back_fails)
    monkeypatch.setattr(candidate, "put_back", one_cannot_be_put_back)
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
    assert "every-item-is-in-the-notes-file" in [f["criterion"] for f in out.failed]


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
    call = lambda tool, **a: {"text": "1| one line", "to": 1, "total_lines": 1}            # noqa: E731  as read_file answers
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
    # the name it gives is the right one, so that only the look at the file itself can tell
    system = build(projects / "release-desk", tmp_path / "s", replies=c["replies"], world=world)
    out = system.run(c["payload"])
    assert out.status != "accepted" and system.hurm.runtime.logged("assignments") == []
    assert [f["criterion"] for f in out.failed] == ["assignments-accounted", "every-item-is-in-the-notes-file",
                                                    "forwarded-as-returned"]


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


# -- found by the review of the fixes: a change that is taken back is taken back whole

def two_charges(projects, tmp_path, second, ledger=None):
    replies = case(projects / "single-agent", "charge-once")["replies"]
    more = {"call": {"tool": "ledger.charge", "args": {"path": second, "text": "46"}}}
    replies["clerk"] = replies["clerk"][:2] + [more] + replies["clerk"][2:]
    return clerk(projects, tmp_path, replies=replies, ledger=ledger)


def failing_at(monkeypatch, world, name):
    real = candidate.digest
    monkeypatch.setattr(candidate, "digest", lambda path: "not what was written"
                        if path == world / "ledger" / name and path.read_text() == "46" else real(path))


def test_a_change_taken_back_leaves_no_folder_it_made(projects, tmp_path, monkeypatch):
    import shutil
    system, c, world = two_charges(projects, tmp_path, "ledger/B-02.json")
    shutil.rmtree(world / "ledger")                              # the first file needs its folder made
    failing_at(monkeypatch, world, "B-02.json")
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and "nothing was written to the world" in out.detail
    assert list(world.iterdir()) == []


def test_a_file_put_back_is_put_back_as_it_was_and_not_only_what_it_said(projects, tmp_path, monkeypatch):
    """The change replaces two files, the first with another mode, and the second cannot be
    written. The first comes back with what it said and the mode it had."""
    from hurm.tooluse import Scope
    system, c, world = clerk(projects, tmp_path, ledger={"A-run.sh": "#!/bin/sh\n", "B-02.json": "45"})
    (world / "ledger" / "A-run.sh").chmod(0o750)
    held = candidate.Candidate(world, system.hurm.runtime, "T-1", [Scope({"paths": ["ledger/*"]})])
    with held:
        (held.dir / "ledger" / "A-run.sh").write_text("#!/bin/sh\nexit 1\n")
        (held.dir / "ledger" / "A-run.sh").chmod(0o600)
        (held.dir / "ledger" / "B-02.json").write_text("46")
        failing_at(monkeypatch, world, "B-02.json")
        problem = held._put(held._files(held.dir), ["ledger/A-run.sh", "ledger/B-02.json"], [])
    assert "what was read back is not what was written" in problem and not held.mixed
    assert (world / "ledger" / "B-02.json").read_text() == "45"
    assert (world / "ledger" / "A-run.sh").read_text() == "#!/bin/sh\n"
    assert (world / "ledger" / "A-run.sh").stat().st_mode & 0o777 == 0o750


def test_every_record_of_an_undelivered_run_is_put_right_though_one_cannot_be(projects, tmp_path):
    system, c, world = clerk(projects, tmp_path)
    real = system.hurm.tooluse.get("ledger.charge").function

    def someone_else_first(ctx, **args):
        (world / "ledger" / "A-17.json").write_text("31")
        return real(ctx, **args)
    system.hurm.tooluse.get("ledger.charge").function = someone_else_first
    memory, writes = system.hurm.memory, system.agents["clerk"].interface.writes
    assert len(writes) >= 2
    commit, calls = memory.commit, []

    def first_correction_fails(ticket, sid, name, text):
        if "not delivered" in ticket.authorized_by:
            calls.append(sid)
            if len(calls) == 1:
                raise OSError("the disk is full")
        return commit(ticket, sid, name, text)
    memory.commit = first_correction_fails
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and calls == list(writes)                 # the second was still put right
    assert "could not be put right" in out.detail and calls[0] in out.detail


# -- the parent's check, once more

def test_notes_named_under_another_name_are_not_accepted(desk):
    def another_name(replies):
        replies[-1]["artifact"]["notes_file"] = "README.md"
    system, out = desk(another_name)
    assert out.status != "accepted" and "notes-file-is-the-notes-systems" in [f["criterion"] for f in out.failed]


def test_a_line_of_the_notes_is_one_line():
    from sate.evaluate import Evaluate
    notes = ["# Release notes", "", "- The kettle whistles", "(abc1234)", "- (def5678)", "- It boils faster (0123456)"]
    numbered = "\n".join(f"{n}| {line}" for n, line in enumerate(notes, 1))                 # as read_file answers
    call = lambda tool, **a: {"text": numbered, "to": 6, "total_lines": 6}                   # noqa: E731
    c = {"tool": "t", "path": "f", "each": "items", "text": "- {item.text} ({item.commit})"}
    fill = lambda t, i=None: t.replace("{item.text}", (i or {}).get("text", "")).replace("{item.commit}", (i or {}).get("commit", ""))   # noqa: E731
    check = lambda *items: Evaluate._file_has(c, {"items": [dict(zip(("text", "commit"), i)) for i in items]}, fill, call)  # noqa: E731
    assert check(("It boils faster", "0123456"))[0] is True
    assert check(("The kettle whistles", "abc1234"))[0] is False             # over two lines of the file
    assert check(("", "def5678"))[0] is False                                # an item with no text, whatever the file holds


def test_one_commit_is_one_item_and_an_id_names_one_commit():
    from sate.evaluate import Evaluate
    c = {"field": "items", "key": "commit", "tool": "git.log"}
    one, two = "0fcfae0" + "a" * 33, "0fcfae0" + "b" * 33
    art = lambda *ids: {"items": [{"commit": i} for i in ids]}                              # noqa: E731
    both = lambda tool, **a: {"stdout": f"{one} first\n{two} second\n"}                      # noqa: E731
    ok, seen = Evaluate._listed_by(c, art("0fcfae0", two), None, both)       # one short id that fits two commits
    assert ok is False and seen["invented"] == ["0fcfae0"]
    ok, seen = Evaluate._listed_by(c, art(one, one[:9], two), None, both)    # one commit handed in twice, long and short
    assert ok is False and seen["twice"] == [one]
    assert Evaluate._listed_by(c, art(one[:9], two[:9]), None, both)[0] is True


# -- found by the second review of the fixes

def test_a_file_the_change_never_touched_is_not_named_as_one_that_could_not_be_put_back(projects, tmp_path, monkeypatch):
    from hurm.tooluse import Scope
    system, c, world = clerk(projects, tmp_path, ledger={"A-17.json": "29", "B-02.json": "45"})
    held = candidate.Candidate(world, system.hurm.runtime, "T-1", [Scope({"paths": ["ledger/*"]})])
    real = candidate.put_back
    monkeypatch.setattr(candidate, "put_back", lambda target, copy: (_ for _ in ()).throw(OSError("read-only"))
                        if target.name == "B-02.json" else real(target, copy))
    with held:
        (held.dir / "ledger" / "A-17.json").write_text("30")
        (held.dir / "ledger" / "B-02.json").write_text("46")
        mk = candidate.tempfile.mkstemp
        monkeypatch.setattr(candidate.tempfile, "mkstemp", lambda dir=None, **k: (_ for _ in ()).throw(PermissionError("no"))
                            if k.get("prefix", "").startswith(".B-02") else mk(dir=dir, **k))
        problem = held._put(held._files(held.dir), ["ledger/A-17.json", "ledger/B-02.json"], [])
    assert "PermissionError" in problem and not held.mixed and "could not be put back" not in problem
    assert (world / "ledger" / "A-17.json").read_text() == "29" and (world / "ledger" / "B-02.json").read_text() == "45"


def test_every_run_of_the_task_has_its_record_put_right_and_not_only_the_one_at_the_door(desk):
    """The notes system was accepted and wrote that down; the announcement was accepted too, and
    then the task's change could not be put into the world. No record of the task says accepted."""
    system, out = desk(lambda replies: None, before_settle=lambda world: (world / "RELEASE_NOTES.draft.md").write_text("someone else\n"))
    assert out.status == "blocked" and "changed under this task" in out.detail
    left = []
    for s in (system, *system.children.values()):
        memory = s.hurm.memory
        for sid, source in memory.sources.items():
            if source["form"] == "state":
                left += [(s.name, sid, name) for name, entry in memory._load(sid).items()
                         if '"status": "accepted"' in entry["versions"][entry["current"]]["text"]]
    assert left == []
    notes_log = system.children["notes"].hurm.memory
    logs = [sid for sid, source in notes_log.sources.items() if source["form"] == "log"]
    assert logs and all("not delivered" in e["versions"][e["current"]]["text"]
                        for sid in logs for e in notes_log._load(sid).values())


def test_a_name_in_other_letters_is_not_a_way_to_a_file_a_tool_leaves_out(tmp_path, monkeypatch):
    """On a file system that takes `.GIT` for `.git`, the tool does not. Where the file system
    tells the two apart, the test answers for it as one that does not."""
    import os
    from hurm import tooluse
    from hurm.tooluse import Scope
    from records import BadCall
    world = tmp_path / "w"
    (world / ".git").mkdir(parents=True)
    (world / ".git" / "config").write_text("secret")
    real = os.path.lexists

    def in_any_letters(path):
        parent, name = os.path.split(str(path))
        return real(path) or (os.path.isdir(parent) and name.lower() in [n.lower() for n in os.listdir(parent)])
    monkeypatch.setattr(tooluse.os.path, "lexists", in_any_letters)
    scope = Scope({"paths": ["**/*"], "exclude": [".git/**"]})
    with pytest.raises(BadCall, match="is not the name"):
        scope.resolve(world, ".GIT/config")
    try:
        assert scope.files(world, ".GIT") == []              # no such folder here: nothing is listed
    except BadCall as refused:                               # the folder is there under that name: refused
        assert "is not the name" in str(refused)


# -- found by the third review

def test_an_announcement_is_not_put_together_from_a_draft_of_an_earlier_run(projects, tmp_path):
    """The notes are in the world from a run that was accepted. A second run that asks nobody
    finds them there and the commits as they were: it is not accepted for that."""
    c = case(projects / "release-desk", "announce-last-three")
    world = world_for(projects / "release-desk", c, tmp_path / "w")
    first = build(projects / "release-desk", tmp_path / "s1", replies=c["replies"], world=world)
    assert first.run(c["payload"]).status == "accepted" and (world / "RELEASE_NOTES.draft.md").is_file()
    again = case(projects / "release-desk", "announce-last-three")["replies"]
    again["director"] = again["director"][-1:]                   # only the announcement; nobody is asked
    second = build(projects / "release-desk", tmp_path / "s2", replies=again, world=world)
    out = second.run(c["payload"])
    assert second.hurm.runtime.logged("assignments") == [] and out.status != "accepted"
    failed = [f for f in out.failed if f["criterion"] == "assignments-accounted"]
    assert failed and failed[0]["observation"]["not_asked"] == ["notes", "qa"]


def test_an_orchestrator_names_only_whom_it_can_ask(projects):
    import package as packages
    from conftest import edit
    edit(projects / "release-desk", lambda p: next(a for a in p["agents"] if a["name"] == "director").update(asks=["notes", "nobody"]))
    errors = packages.check(packages.read(projects / "release-desk"), projects / "release-desk")
    assert any("it asks nobody" in e for e in errors), errors


def test_a_second_run_of_a_task_does_not_deliver_what_the_first_was_turned_down_for(projects, tmp_path):
    """The first run charged one order and then said it could not go on: blocked. The second run
    of the same task charges another and is accepted. Only the second charge is in the world; the
    copy the first worked on is kept for whoever wants to see what it did."""
    turned_down = [{"call": {"tool": "ledger.charge", "args": {"path": "ledger/A-17.json", "text": "30"}}},
                   {"blocker": "wrong order"}]
    system, c, world = clerk(projects, tmp_path, replies={"clerk": turned_down})
    payload = {"order": "B-02", "amount": 45}
    assert system.run(payload, task_id="same").status == "blocked" and list((world / "ledger").iterdir()) == []
    system.hurm.runtime.replies["clerk"] = [
        {"call": {"tool": "ledger.charge", "args": {"path": "ledger/B-02.json", "text": "45"}}},
        {"artifact": {"order": "B-02", "charged": 45}}]
    out = system.run(payload, task_id="same")
    assert out.status == "accepted", out.detail
    assert sorted(p.name for p in (world / "ledger").iterdir()) == ["B-02.json"]
    assert [sorted(d["files"]) for d in system.hurm.runtime.logged("delivered")] == [["ledger/B-02.json"]]
    kept = [p for p in (tmp_path / "s" / "candidates").iterdir() if (p / "world" / "ledger" / "A-17.json").is_file()]
    assert len(kept) == 1                                        # what the first run did can still be read


def test_a_run_that_broke_off_is_not_gone_on_from(projects, tmp_path):
    """Stopped or error: what the run wrote was never checked. The next run of the task starts
    from the world as it is, and the copy is set aside for a human to look at."""
    for status in ("stopped", "error"):
        system, c, world = clerk(projects, tmp_path / status)
        held = candidate.for_task(system, "T-9")
        with held:
            (held.dir / "ledger" / "A-17.json").write_text("30")
            held.settle(type("O", (), {"status": status})())
        again = candidate.for_task(system, "T-9")
        with again:
            assert not (again.dir / "ledger" / "A-17.json").exists()
        aside = [e["kept_at"] for e in system.hurm.runtime.logged("set_aside")]
        assert len(aside) == 1 and (Path(aside[0]) / "ledger" / "A-17.json").read_text() == "30"


def test_a_retry_after_an_error_delivers_only_its_own_work(projects, tmp_path):
    """The first run charges the wrong order and breaks off (no reply left: error). The second run
    of the same task charges the right one and is accepted. Only B-02 goes into the world."""
    first = {"clerk": [{"call": {"tool": "ledger.charge", "args": {"path": "ledger/A-17.json", "text": "30"}}}]}
    system, c, world = clerk(projects, tmp_path, replies=first)
    payload = {"order": "B-02", "amount": 45}
    out = system.run(payload, task_id="T-1")
    assert out.status == "error" and list((world / "ledger").iterdir()) == []
    system.hurm.runtime.replies = {"clerk": [
        {"call": {"tool": "ledger.charge", "args": {"path": "ledger/B-02.json", "text": "45"}}},
        {"artifact": {"order": "B-02", "charged": 45}}]}
    out = system.run(payload, task_id="T-1")
    assert out.status == "accepted"
    assert sorted(p.name for p in (world / "ledger").iterdir()) == ["B-02.json"]
    assert [list(d["files"]) for d in system.hurm.runtime.logged("delivered")] == [["ledger/B-02.json"]]


def test_a_folder_that_cannot_be_taken_away_is_named_wherever_the_world_is(projects, tmp_path, monkeypatch):
    """The world is reached through a link. A change is taken back, a folder made for it cannot
    be removed: that is said in the answer, and nothing is thrown."""
    from hurm.tooluse import Scope
    system, c, real = clerk(projects, tmp_path)
    world = tmp_path / "by-link"
    world.symlink_to(real, target_is_directory=True)
    held = candidate.Candidate(world, system.hurm.runtime, "T-1", [Scope({"paths": ["ledger/**"]})])
    with held:
        (held.dir / "ledger" / "new").mkdir()
        (held.dir / "ledger" / "new" / "A.json").write_text("1")
        (held.dir / "ledger" / "new" / "B.json").write_text("2")
        real_digest = candidate.digest
        monkeypatch.setattr(candidate, "digest", lambda path: "not what was written"
                            if path == world / "ledger" / "new" / "B.json" else real_digest(path))
        real_rmdir = Path.rmdir
        monkeypatch.setattr(Path, "rmdir", lambda self: (_ for _ in ()).throw(OSError("in use"))
                            if self.name == "new" else real_rmdir(self))
        problem = held._put(held._files(held.dir), ["ledger/new/A.json", "ledger/new/B.json"], [])
    assert held.mixed and "the folder ledger/new" in problem


def test_a_candidate_of_a_child_system_run_alone_leaves_out_the_whole_state(projects, tmp_path):
    """The state of the outermost system lies inside the world. A child system run on its own
    copies the world for its task: none of the tree's state goes into the copy."""
    world = tmp_path / "w"
    (world / "ledger").mkdir(parents=True)
    top = build(projects / "recursive-system", world / ".state", replies={}, world=world)
    billing = top.children["desk"].children["billing"]
    held = candidate.for_task(billing, "T-1")
    with held:
        assert not (held.dir / ".state").exists()


def test_a_link_to_a_name_in_other_letters_does_not_lead_to_what_a_tool_leaves_out(tmp_path, monkeypatch):
    from hurm.tooluse import Scope
    from records import BadCall
    world = tmp_path / "w"
    (world / ".git").mkdir(parents=True)
    (world / ".git" / "config").write_text("secret")
    real, there = Path.resolve, os.path.lexists
    # as a file system that does not tell .GIT from .git answers: the link's target as it was written,
    # and yes to the question whether that is there
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: real(world) / ".GIT" / "config"
                        if self.name == "by-link" else real(self, strict))
    monkeypatch.setattr(os.path, "lexists", lambda path: there(path) or (
        os.path.isdir(os.path.dirname(str(path))) and
        os.path.basename(str(path)).lower() in [n.lower() for n in os.listdir(os.path.dirname(str(path)))]))
    (world / "by-link").symlink_to(world / ".git" / "config")
    scope = Scope({"paths": ["**/*"], "exclude": [".git/**"]})
    with pytest.raises(BadCall):
        scope.resolve(world, "by-link")


def test_a_name_with_its_accents_stored_another_way_is_the_same_name(tmp_path):
    import unicodedata
    from hurm.tooluse import Scope
    nfc, nfd = unicodedata.normalize("NFC", "café.txt"), unicodedata.normalize("NFD", "café.txt")
    assert nfc != nfd
    assert not Scope({"paths": ["**/*", "*"], "exclude": [nfc]}).allows(nfd)
    assert not Scope({"paths": ["**/*", "*"], "exclude": [nfd]}).allows(nfc)
    assert Scope({"paths": [nfc]}).allows(nfd)


def test_a_text_of_blanks_is_empty_and_a_line_in_an_item_is_not_one_line():
    from sate.evaluate import Evaluate
    notes = ["- The kettle whistles", "(abc1234)", "- (def5678)"]
    numbered = "\n".join(f"{n}| {line}" for n, line in enumerate(notes, 1))
    call = lambda tool, **a: {"text": numbered, "to": 3, "total_lines": 3}                   # noqa: E731
    fill = lambda t, i=None: t.replace("{item.text}", (i or {}).get("text", "")).replace("{item.commit}", (i or {}).get("commit", ""))   # noqa: E731
    check = {"tool": "t", "path": "f", "each": "items", "text": "- {item.text} ({item.commit})"}
    for item in ({"text": " ", "commit": "def5678"}, {"text": "\t\n", "commit": "def5678"},
                 {"text": "The kettle\nwhistles", "commit": "abc1234"},
                 {"text": "The kettle whistles\n", "commit": "abc1234"}):
        ok, seen = Evaluate._file_has(check, {"items": [item]}, fill, call)
        assert ok is False, item
    one_line = lambda tool, **a: {"text": "1| - The kettle whistles (abc1234)", "to": 1, "total_lines": 1}   # noqa: E731
    broken = {"text": "The kettle\nwhistles", "commit": "abc1234"}
    assert Evaluate._file_has(check, {"items": [broken]}, fill, one_line)[0] is False
    assert Evaluate._file_has(check, {"items": [{"text": "The kettle whistles", "commit": "abc1234"}]}, fill, one_line)[0] is True


def test_an_id_that_is_listed_names_itself_though_another_begins_with_it():
    from sate.evaluate import Evaluate
    call = lambda tool, **a: {"stdout": "service\nservice-api\n"}                             # noqa: E731
    ok, seen = Evaluate._listed_by({"tool": "t", "field": "items", "key": "id"},
                                   {"items": [{"id": "service"}, {"id": "service-api"}]}, lambda v: v, call)
    assert ok is True, seen


def test_taking_a_change_back_touches_no_file_but_its_own(projects, tmp_path, monkeypatch):
    """Beside a file that is put back lies a file with the name a careless put-back would use;
    and a file already put was edited by someone since. Neither is touched, and the edit is named."""
    from hurm.tooluse import Scope
    system, c, world = clerk(projects, tmp_path, ledger={"A.json": "1", "B.json": "2", "C.json": "3", ".A.json.back": "mine"})
    held = candidate.Candidate(world, system.hurm.runtime, "T-1", [Scope({"paths": ["ledger/*.json"]})])
    real_digest = candidate.digest

    def someone_edits_b_and_c_cannot_be_read_back(path):
        if path == world / "ledger" / "C.json" and path.read_text() == "30":
            (world / "ledger" / "B.json").write_text("theirs")       # after B was put and read back
            return "not what was written"
        return real_digest(path)
    with held:
        for name, text in (("A.json", "10"), ("B.json", "20"), ("C.json", "30")):
            (held.dir / "ledger" / name).write_text(text)
        monkeypatch.setattr(candidate, "digest", someone_edits_b_and_c_cannot_be_read_back)
        problem = held._put(held._files(held.dir), ["ledger/A.json", "ledger/B.json", "ledger/C.json"], [])
    read = lambda name: (world / "ledger" / name).read_text()                              # noqa: E731
    assert (read("A.json"), read("B.json"), read("C.json"), read(".A.json.back")) == ("1", "theirs", "3", "mine")
    assert held.mixed and "ledger/B.json (changed by someone else since" in problem
    assert sorted(p.name for p in (world / "ledger").iterdir()) == [".A.json.back", "A.json", "B.json", "C.json"]


def test_a_file_whose_mode_alone_someone_changed_is_a_file_that_changed(projects, tmp_path, monkeypatch):
    system, c, world = clerk(projects, tmp_path, ledger={"A-17.json": "29"})
    real = candidate.Candidate.settle
    monkeypatch.setattr(candidate.Candidate, "settle",
                        lambda self, output: ((world / "ledger" / "A-17.json").chmod(0o600), real(self, output))[1])
    (world / "ledger" / "A-17.json").chmod(0o644)
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and "changed under this task" in out.detail
    assert (world / "ledger" / "A-17.json").read_text() == "29" and (world / "ledger" / "A-17.json").stat().st_mode & 0o777 == 0o600


def test_no_output_of_a_task_that_was_not_delivered_is_kept_as_accepted(desk):
    """Not the records in memory alone: the Outputs each system keeps of its runs."""
    system, out = desk(lambda replies: None, before_settle=lambda world: (world / "RELEASE_NOTES.draft.md").write_text("someone else\n"))
    assert out.status == "blocked"
    kept = [(s.name, o["run_id"]) for s in (system, *system.children.values())
            for o in s.hurm.runtime.fleet() if o["status"] == "accepted"]
    assert kept == []


def test_what_a_child_was_accepted_for_is_not_on_record_as_done_when_the_task_is_turned_down(desk):
    """The notes system was accepted and wrote the notes into the copy. The announcement was then
    turned down, so the world has no notes: no record says the notes were accepted work."""
    def an_item_is_changed(replies):
        replies[-1]["artifact"]["items"][0]["text"] = "Something nobody wrote"
        replies.append(json.loads(json.dumps(replies[-1])))      # and it says the same when it is sent back
    system, out = desk(an_item_is_changed)
    notes = system.children["notes"]
    assert out.status == "not_accepted" and not (system.hurm.world / "RELEASE_NOTES.draft.md").exists()
    assert [o["status"] for o in notes.hurm.runtime.fleet() if o["status"] == "accepted"] == []
    for sid, source in notes.hurm.memory.sources.items():
        if source["form"] == "state":
            assert all('"status": "accepted"' not in e["versions"][e["current"]]["text"]
                       for e in notes.hurm.memory._load(sid).values())


def test_a_copy_that_cannot_be_read_when_the_task_ends_is_a_change_not_delivered(projects, tmp_path, monkeypatch):
    system, c, world = clerk(projects, tmp_path)
    real, looks = candidate.Candidate._files, []

    def unreadable_at_the_end(self, root):
        looks.append(root)
        if root == self.dir:
            raise PermissionError("the copy cannot be read")
        return real(self, root)
    monkeypatch.setattr(candidate.Candidate, "_files", unreadable_at_the_end)
    out = system.run(c["payload"], task_id="T-1")
    assert out.status == "blocked" and "could not be read" in out.detail and list((world / "ledger").iterdir()) == []
    assert [o["status"] for o in system.hurm.runtime.fleet()] == ["blocked"]


def test_the_directors_look_at_the_notes_takes_whole_lines(projects):
    """A text that is only part of a line of the notes is not that line. Without `whole_line` it
    counts: that is what `file_has` does where a package does not ask for the whole line."""
    import package as packages
    from sate.evaluate import Evaluate
    director = next(a for a in packages.read(projects / "release-desk")["agents"] if a["name"] == "director")
    spec = next(c for c in director["evaluate"]["criteria"] if c["id"] == "every-item-is-in-the-notes-file")
    call = lambda tool, **a: {"text": "1| - Support read-only - fast mode (0fcfae0)", "to": 1, "total_lines": 1}   # noqa: E731
    fill = lambda t, i=None: t.replace("{item.text}", (i or {}).get("text", "")).replace("{item.commit}", (i or {}).get("commit", ""))   # noqa: E731
    part, whole = {"text": "fast mode", "commit": "0fcfae0"}, {"text": "Support read-only - fast mode", "commit": "0fcfae0"}
    assert spec.get("whole_line") is True
    assert Evaluate._file_has(spec, {"items": [part]}, fill, call)[0] is False
    assert Evaluate._file_has(spec, {"items": [whole]}, fill, call)[0] is True
    assert Evaluate._file_has({**spec, "whole_line": False}, {"items": [part]}, fill, call)[0] is True


def test_the_name_of_the_notes_file_ends_where_it_ends(desk):
    def a_line_break_after_the_name(replies):
        replies[-1]["artifact"]["notes_file"] += "\n"
    system, out = desk(a_line_break_after_the_name)
    assert out.status != "accepted" and "notes-file-is-the-notes-systems" in [f["criterion"] for f in out.failed]
