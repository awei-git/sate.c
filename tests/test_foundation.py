"""What the rest stands on: a run that leaves its scope ends there, a case id is one plain word and
is never taken twice, and the cases a change is for are run again before a human is asked."""
import json

import pytest
from conftest import build, case, edit
from test_package import refused
from test_run import editor, live, with_writer  # noqa: F401  (editor is a fixture)

from records import Assignment, Candidate, PackageError, Proposal
from sate import improve
from satec import evolver


# -- a change no write tool takes

def test_a_change_no_write_tool_takes_is_a_try_outside_the_scope(editor, tmp_path, monkeypatch):  # noqa: F811
    with_writer(editor, ["notes.md"], files=["n*.md"])       # the agent's files take new.md; its write tool does not
    system = live(editor, tmp_path / "s", monkeypatch, "new")
    out = system.run({"sign": "-- ed"})
    assert system.hurm.runtime.logged("blocked")[0]["outside_write_scope"] == ["new.md"]
    assert out.status == "not_accepted" and out.failed[0]["criterion"] == "within-scope"
    assert out.failed[0]["observation"]["outside_write_scope"] == ["new.md"]
    assert not (system.hurm.world / "new.md").exists()


def test_the_files_an_agent_run_hands_in_are_the_ones_written(editor, tmp_path, monkeypatch):  # noqa: F811
    with_writer(editor, ["notes.md"], files=["n*.md"])
    out = live(editor, tmp_path / "s", monkeypatch, "new").run({"sign": "-- ed"})
    assert out.artifact == {"files": {"notes.md": "first line\n-- ed\n"}, "not_taken": ["new.md"], "written": ["notes.md"]}


# -- the id of a case

@pytest.mark.parametrize("bad", ["../escape", "a b", "", ".hidden", "x/y"])
def test_a_case_id_is_one_plain_word_in_the_package(projects, bad):
    refused(projects, "multi-agents", lambda p: p["cases"][0].update(id=bad))


def test_a_case_id_that_is_not_a_plain_word_is_refused_by_the_set(projects, tmp_path):
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    with pytest.raises(PackageError, match="not a plain word"):
        runtime.add_case({"id": "../../escape", "payload": {}, "expect": {"status": "accepted"}})
    assert not list(runtime.dir.parent.rglob("escape*"))


def test_a_case_id_is_never_taken_twice_selected_for_a_run_or_not(projects, tmp_path):
    """With `select: 1` only one of the package's cases runs. The other is still a case of the
    set: a new case cannot take its id."""
    edit(projects / "multi-agents", lambda p: p["hurm"]["runtime"]["regression"].update(select=1))
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    left_out = next(c for c in runtime.package_cases if c["id"] not in {s["id"] for s in runtime.cases()})
    with pytest.raises(PackageError, match="already in the regression set"):
        runtime.add_case({**left_out, "expect": {"status": "error"}})
    runtime.add_case({"id": "one-more", "payload": {}, "expect": {"status": "accepted"}})
    with pytest.raises(PackageError, match="already in the regression set"):
        runtime.add_case({"id": "one-more", "payload": {}, "expect": {"status": "error"}})


def test_a_proposal_with_a_bad_case_id_is_refused_before_anything_runs(projects, tmp_path, monkeypatch):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    tuner = system.agents["tuner"]
    run = tuner.interface.open(Assignment("t1", "tuner", "lead", {"target": "writer"}))
    monkeypatch.setattr(system.hurm.runtime, "run_cases", lambda *a, **k: pytest.fail("the comparison ran"))
    proposal = {"source": "prompts", "name": "writer", "text": "new", "reason": "why",
                "case": {"id": "../escape", "payload": {"question": "q"}, "expect": {"status": "accepted"}}}
    check = evolver.gain(tuner, run, Candidate(artifact=proposal))
    assert check.passed is False and "not a plain word" in check.observation["problem"]


# -- the cases a change is for, in the final check

def final_check(runtime, monkeypatch, failing, passed_with, must_fix):
    ran = []

    def run_cases(cases, overrides=None, live=False):
        ran.extend(c["id"] for c in cases)
        return [{"id": c["id"], "passed": c["id"] not in failing, "status": "not_accepted" if c["id"] in failing else "accepted",
                 "detail": "", "failed": [], "problems": ["status"] if c["id"] in failing else [], "artifact": None}
                for c in cases]
    monkeypatch.setattr(runtime, "run_cases", run_cases)
    proposal = Proposal("tuner-0001", "tuner", "prompts", "writer", "new", "why", {"passed_with": passed_with})
    return runtime.final_check(proposal, must_fix), ran


MINE = {"id": "mine", "payload": {"question": "q"}, "expect": {"status": "accepted"}}


def test_the_final_check_runs_the_cases_the_change_is_for(projects, tmp_path, monkeypatch):
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    report, ran = final_check(runtime, monkeypatch, set(), ["mine"], [MINE])
    assert "mine" in ran and report["must_fix"] == {"mine": True} and report["passed"] is True
    assert "mine" not in runtime.case_ids()                  # it joins the set only once the change is adopted


def test_a_case_the_change_must_fix_is_never_let_through_as_unstable(projects, tmp_path, monkeypatch):
    """It passed with the change in the comparison and fails with it now. For any other case that
    is an unstable case, written down and let through. For the case the change is for, it is a
    change that does not do what it is for."""
    runtime = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime
    report, _ = final_check(runtime, monkeypatch, {"mine"}, ["mine"], [MINE])
    assert report["passed"] is False and report["unstable"] == [] and report["must_fix"] == {"mine": False}


def test_adopt_hands_the_final_check_the_proposals_case_and_the_errors_case(projects, tmp_path, monkeypatch):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    hurm, seen = system.hurm, {}

    def final_check(proposal, must_fix=None):
        seen["must_fix"] = [c["id"] for c in must_fix or []]
        return {"passed": False}
    monkeypatch.setattr(hurm.runtime, "final_check", final_check)
    theirs = {"id": "theirs", "payload": {}, "expect": {"status": "accepted"}}
    proposal = Proposal("tuner-0001", "tuner", "prompts", "writer", "new", "why", {})
    said = improve.adopt(hurm, proposal, ["prompts"], case=MINE, error={"id": "e0001", "case": theirs})
    assert seen["must_fix"] == ["mine", "theirs"] and said["outcome"] == "refused"


# -- an assignment's budget: taken out before it is sent, written down once, held while it is out

def test_an_assignment_is_not_sent_when_what_is_left_does_not_cover_it(projects, tmp_path):
    from records import Blocked
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget   # money: cap 3.0
    budget.charge("money_usd", 2.5, "earlier work")
    with pytest.raises(Blocked, match="0.5 is left; not sent"):
        budget.allot({"money_usd": 1.0}, "lead -> writer")
    assert budget.out == []
    frame = budget.allot({"money_usd": 0.5}, "lead -> writer")
    assert budget.left("money_usd") == 0.0                   # all of it is held by the assignment that is out
    budget.close(frame)
    assert budget.left("money_usd") == 0.5


def test_a_delegate_tool_that_gives_more_than_is_left_hands_nothing_over(projects, tmp_path):
    def too_much(p):
        next(t for t in p["hurm"]["tooluse"]["tools"] if t["name"] == "ask.writer")["budget"] = {"money_usd": 5.0}
    edit(projects / "multi-agents", too_much)                # the system's own cap is 3.0
    c = case(projects / "multi-agents", "refund-window")
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    out = system.run(c["payload"])
    assert out.status == "blocked" and "not sent" in out.detail
    assert "writer" not in [a["to"] for a in system.hurm.runtime.logged("assignments")]
    assert "writer" not in [r["owner"] for r in system.hurm.runtime.logged("receipts")]


def test_an_agent_cannot_spend_past_what_its_assignment_gave_it(projects, tmp_path):
    """The writer shares its sender's ledger. What bounds it is the assignment: one model call."""
    def one_call(p):
        next(t for t in p["hurm"]["tooluse"]["tools"] if t["name"] == "ask.writer")["budget"] = {"model_calls": 1}
    edit(projects / "multi-agents", one_call)
    c = case(projects / "multi-agents", "refund-window")
    system = build(projects / "multi-agents", tmp_path / "s", replies=c["replies"])
    system.run(c["payload"])
    writer = next(r for r in system.hurm.runtime.fleet() if r["agent"] == "writer")
    assert (writer["status"], writer["probe"]["error_class"]) == ("stopped", "hard_cap")
    assert "given to lead -> writer is spent" in writer["detail"]
    assert writer["probe"]["cost"]["model_calls"] == 2       # the call that crossed the line is written down
    assert system.hurm.runtime.logged("returns")[0]["status"] == "stopped"
    assert system.hurm.runtime.budget.out == []


class SlowChild:
    """Stands where the billing system was. It takes the task on its own ledger, spends, waits until
    the test lets it go on, and spends again; `ended` says how the second spending went."""

    def __init__(self, child, waits):
        import threading
        self.hurm, self.ended = child.hurm, None
        self.spent_once, self.go_on, self.over = threading.Event(), threading.Event(), threading.Event()
        if not waits:
            self.go_on.set()

    def received(self, task_id):
        return True

    def run(self, args, task_id=None, budget=None, sender="human"):
        from types import SimpleNamespace
        ledger = self.hurm.runtime.budget
        try:
            with ledger.reset(budget):
                ledger.charge("money_usd", 0.2, "first call")
                self.spent_once.set()
                self.go_on.wait(30)
                ledger.charge("money_usd", 0.3, "second call")
            self.ended = "to the end"
            return SimpleNamespace(status="accepted", artifact={}, detail="", failed=[], run_id="clerk-0001")
        except Exception as stop:
            self.ended = str(stop)
            raise
        finally:
            self.over.set()


def slow_billing(projects, tmp_path, waits, timeout_s):
    """The desk, about to hand a payment to a billing system that, if it WAITS, does not come back
    until the test says so."""
    desk = build(projects / "desk", tmp_path / "s", replies={})
    tool = desk.hurm.tooluse.get("ask.billing")              # gives 0.5; the desk's own cap is 4.0
    tool.timeout_s, tool.unit = timeout_s, SlowChild(desk.children["billing"], waits)
    front = desk.agents["front"].interface
    return desk, tool, front, front.open(Assignment("t1", "front", "human", {}))


def test_what_a_child_system_spends_is_written_to_its_caller_once(projects, tmp_path):
    desk, tool, front, run = slow_billing(projects, tmp_path, waits=False, timeout_s=30)
    back = desk.contact.assign(front, run, tool, {"order": "A-1", "amount": 5})
    ledger = desk.hurm.runtime.budget
    assert back["status"] == "accepted" and tool.unit.ended == "to the end"
    assert ledger.spent["money_usd"] == pytest.approx(0.5) == pytest.approx(tool.unit.hurm.runtime.budget.spent["money_usd"])
    assert ledger.out == [] and ledger.left("money_usd") == pytest.approx(3.5)
    assert desk.hurm.runtime.logged("late") == []


def test_an_assignment_that_timed_out_keeps_its_budget_held(projects, tmp_path):
    from records import Blocked, Timeout
    desk, tool, front, run = slow_billing(projects, tmp_path, waits=True, timeout_s=0.2)
    with pytest.raises(Timeout):
        desk.contact.assign(front, run, tool, {"order": "A-1", "amount": 5})
    assert tool.unit.spent_once.wait(30)
    ledger = desk.hurm.runtime.budget
    assert ledger.spent["money_usd"] == pytest.approx(0.2)   # what it had spent is here already
    assert ledger.left("money_usd") == pytest.approx(3.5)    # and the rest of its 0.5 is not free: it is still out
    with pytest.raises(Blocked, match="not sent"):
        ledger.allot({"money_usd": 3.6}, "front -> answers")
    tool.unit.go_on.set()
    tool.unit.over.wait(30)


def test_work_that_ends_after_its_sender_stopped_waiting_is_written_down_once_and_stopped(projects, tmp_path):
    from records import Timeout
    desk, tool, front, run = slow_billing(projects, tmp_path, waits=True, timeout_s=0.2)
    with pytest.raises(Timeout):
        desk.contact.assign(front, run, tool, {"order": "A-1", "amount": 5})
    tool.unit.go_on.set()                                    # only now does it spend again
    assert tool.unit.over.wait(30)
    ledger, runtime = desk.hurm.runtime.budget, desk.hurm.runtime
    for _ in range(500):                                     # right after the child's run ends: the assignment is
        if any("task_id" in e for e in runtime.logged("late")):      # closed, and then that is written down
            break
        __import__("time").sleep(0.01)
    assert "the sender stopped waiting" in tool.unit.ended   # its next spending stopped it
    assert ledger.spent["money_usd"] == pytest.approx(0.5)   # and that spending is written down, once
    assert tool.unit.hurm.runtime.budget.spent["money_usd"] == pytest.approx(0.5)
    assert ledger.out == [] and ledger.left("money_usd") == pytest.approx(3.5)
    late = runtime.logged("late")
    assert [e["amount"] for e in late if "amount" in e] == [0.3]
    assert [e["spent"]["money_usd"] for e in late if "task_id" in e] == [pytest.approx(0.5)]
    assert ledger.spent["money_usd"] <= ledger.lines["money_usd"]["hard_cap"]


def test_work_of_a_task_that_is_over_no_longer_spends_on_the_ledger(projects, tmp_path):
    import contextvars
    import threading
    from records import Stop
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget
    go, started, said = threading.Event(), threading.Event(), {}

    def earlier_task():
        with budget.reset() as mine:
            started.set()
            go.wait(30)
            try:
                budget.charge("money_usd", 0.7, "a call that came back late")
            except Stop as stop:
                said["stop"], said["mine"] = str(stop), dict(mine.spent)
    thread = threading.Thread(target=contextvars.copy_context().run, args=(earlier_task,))
    thread.start()
    assert started.wait(30)
    with budget.reset():                                     # the next task has the ledger now
        go.set()
        thread.join(30)
        assert "the task this work belonged to is over" in said["stop"] and said["mine"] == {"money_usd": 0.7}
        assert budget.spent["money_usd"] == 0.0


def test_charges_from_several_threads_are_all_counted(projects, tmp_path):
    import threading
    import time
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget

    class Slow(dict):                                        # a read that gives another thread time to write
        def __getitem__(self, key):
            value = super().__getitem__(key)
            time.sleep(0.001)
            return value
    budget.spent = Slow(budget.spent)
    threads = [threading.Thread(target=lambda: [budget.charge("model_calls", 1, "a call") for _ in range(10)])
               for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert dict.__getitem__(budget.spent, "model_calls") == 80


# -- a command is timed where it runs

def test_a_command_tool_is_timed_by_the_process_layer_alone(projects, tmp_path):
    def quick(p):
        p["hurm"]["tooluse"]["tools"].append({"name": "quick", "kind": "run", "argv": ["true"], "timeout_s": 5})
        p["agents"][0]["recreate"]["tools"].append("quick")
    edit(projects / "single-agent", quick)
    system = build(projects / "single-agent", tmp_path / "s", replies={})
    iface = system.agents["clerk"].interface
    run = iface.open(Assignment("t1", "clerk", "human", {}))
    system.hurm.runtime.call = lambda *a, **k: pytest.fail("a second clock was started around the command")
    assert iface.call(run, "quick")["exit"] == 0


def test_a_command_that_ended_on_its_own_at_the_timeout_is_still_a_timeout(monkeypatch):
    import os
    from hurm.runtime import Runtime
    from records import Timeout

    def gone(pid, sig):
        raise ProcessLookupError
    monkeypatch.setattr(os, "killpg", gone)
    with pytest.raises(Timeout, match="no end within"):
        Runtime.launch(["sleep", "0.5"], None, 0.1, {})


# -- found by review: what is held stays held while anything below it is still out

def test_a_budget_stays_held_while_work_below_it_is_still_out(projects, tmp_path):
    """The ledger's cap is 3. A middle assignment is given all of it and hands 1 on; the one below
    stops answering and the middle one comes back. Nothing is free until the one below ends: no
    new assignment, and no spending by anyone else past what is not held."""
    from records import Blocked, HardCap
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget
    with budget.reset():
        middle = budget.allot({"money_usd": 3.0}, "lead -> writer")
        with middle:
            below = budget.allot({"money_usd": 1.0}, "writer -> checker")
            with below:
                budget.charge("money_usd", 0.25, "checker, first call")
            budget.abandon(below)                            # the writer stopped waiting for it
        assert budget.close(middle) is False                 # the writer came back in time
        assert budget.left("money_usd") == pytest.approx(0.0)        # and still nothing is free
        with pytest.raises(Blocked, match="not sent"):
            budget.allot({"money_usd": 0.5}, "lead -> tuner")
        with pytest.raises(HardCap, match="held by assignments that have not ended"):
            budget.charge("money_usd", 0.5, "lead, its own call")
        assert budget.close(below) is True                   # the one below ended, late
        assert budget.out == [] and budget.left("money_usd") == pytest.approx(3.0 - 0.75)


def test_a_child_systems_budget_stays_held_while_work_below_the_child_is_out(projects, tmp_path):
    """The same across ledgers: the desk gives billing 0.5, and billing has handed 0.3 on to work
    that is still out when billing comes back."""
    from records import Stop
    desk = build(projects / "desk", tmp_path / "s", replies={})
    mine, theirs = desk.hurm.runtime.budget, desk.children["billing"].hurm.runtime.budget
    with mine.reset():
        to_billing = mine.allot({"money_usd": 0.5}, "front -> billing")
        with to_billing, theirs.reset({"money_usd": 0.5}):
            below = theirs.allot({"money_usd": 0.3}, "clerk -> a helper")
            theirs.abandon(below)
        mine.close(to_billing)                               # billing came back; its helper has not
        assert mine.left("money_usd") == pytest.approx(3.5)  # 4.0, less the 0.5 still held
        with below, pytest.raises(Stop, match="stopped waiting"):
            theirs.charge("money_usd", 0.3, "the helper, late")
        assert mine.spent["money_usd"] == pytest.approx(0.3)     # inside the 0.5 that was held for it
        theirs.close(below)
        assert mine.out == [] and theirs.out == [] and mine.left("money_usd") == pytest.approx(3.7)


def test_an_assignment_that_could_not_be_sent_holds_nothing(projects, tmp_path):
    desk = build(projects / "desk", tmp_path / "s", replies={})
    tool, front = desk.hurm.tooluse.get("ask.billing"), desk.agents["front"].interface
    run = front.open(Assignment("t1", "front", "human", {}))

    def no_id():
        raise OSError("the counter file cannot be written")
    desk.hurm.runtime.new_task_id = no_id
    with pytest.raises(OSError):
        desk.contact.assign(front, run, tool, {"order": "A-1", "amount": 5})
    assert desk.hurm.runtime.budget.out == [] and desk.hurm.runtime.budget.left("money_usd") == pytest.approx(4.0)


def test_a_new_task_starts_with_nothing_held(projects, tmp_path):
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget
    with budget.reset():
        budget.abandon(budget.allot({"money_usd": 2.0}, "lead -> writer"))
    with budget.reset():
        assert budget.out == [] and budget.left("money_usd") == pytest.approx(3.0)


def test_a_model_call_that_failed_is_charged_what_it_cost(projects, tmp_path, monkeypatch):
    import json
    from hurm.runtime import Runtime
    from records import ModelFailed
    system = build(projects / "template", tmp_path / "s", replies={})
    runtime = system.hurm.runtime
    runtime.replies = None
    reply = json.dumps({"is_error": True, "result": "overloaded", "total_cost_usd": 0.02})
    monkeypatch.setattr(Runtime, "launch", staticmethod(lambda argv, cwd, timeout_s, env, limits=None: (reply, None)))
    binding = type("Binding", (), {"agent": "agent", "model": {"id": next(iter(runtime.models))}})()
    with pytest.raises(ModelFailed, match="overloaded"):
        runtime.infer(binding, "anything")
    assert runtime.budget.spent["money_usd"] == pytest.approx(0.02) and runtime.budget.spent["model_calls"] == 1


def test_a_run_that_ends_after_its_task_is_over_reports_what_it_spent_itself(projects, tmp_path):
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    budget, iface = system.hurm.runtime.budget, system.agents["writer"].interface
    with budget.reset():
        frame = budget.allot({"money_usd": 1.0}, "lead -> writer")
        with frame:
            run = iface.open(Assignment("t1", "writer", "lead", {}))
            budget.charge("money_usd", 0.4, "writer, a call")
            with budget.reset():                             # the next task has the ledger now
                budget.charge("money_usd", 2.0, "the next task's own spending")
            out = iface.stamp(run, "stopped", None, None, None)
    assert out.probe.cost["money_usd"] == pytest.approx(0.4) and out.probe.cost["model_calls"] == 0


def test_a_run_that_left_its_scope_is_not_run_again_after_an_improvement(editor, tmp_path, monkeypatch):
    system = live(editor, tmp_path / "s", monkeypatch, "outside")
    worker = system.agents[system.entry]
    worker.improve.n = 2
    worker.improve.run = lambda *a: pytest.fail("a run that left its scope was handed on to be run again")
    out = system.run({"sign": "-- ed"})
    assert out.status == "not_accepted" and [f["criterion"] for f in out.failed] == ["within-scope"]
    assert out.probe.cost["attempts"] == 1


def test_a_case_id_that_is_not_text_is_refused_and_nothing_crashes(projects):
    refused(projects, "single-agent", lambda p: p["cases"][0].update(id=["charge", "once"]), "is not a plain word")


# -- found by the second review

def test_a_run_that_changed_only_what_it_may_not_is_not_run_again_after_an_improvement(editor, tmp_path, monkeypatch):
    system = live(editor, tmp_path / "s", monkeypatch, "outside-only")
    worker = system.agents[system.entry]
    worker.improve.n = 2
    worker.improve.run = lambda *a: pytest.fail("a run that left its scope was handed on to be run again")
    out = system.run({"sign": "-- ed"})
    assert out.status == "blocked" and "within-scope" in [f.get("criterion") for f in out.failed]
    assert out.probe.cost["attempts"] == 1


def test_work_that_ends_after_its_caller_left_is_written_down(projects, tmp_path):
    import threading
    from records import Timeout
    runtime = build(projects / "template", tmp_path / "s", replies={}).hurm.runtime
    go_on, written = threading.Event(), threading.Event()
    log = runtime.log

    def logged(name, entry):
        log(name, entry)
        if name == "late":
            written.set()
    runtime.log = logged
    with pytest.raises(Timeout):
        runtime.call(lambda: go_on.wait(10), timeout_s=0.05, what="slow work")
    assert runtime.logged("late") == []                # still out: nothing to write yet
    go_on.set()
    assert written.wait(10)
    assert [(e["what"], e["ended"]) for e in runtime.logged("late")] == [("slow work", "ok")]


# -- found by the review of the fixes

def test_work_that_is_out_keeps_its_budget_though_writing_that_down_failed(projects, tmp_path):
    """The sender stops waiting, and the line that says so cannot be written. The work is still
    out: what it was given stays held, and the sender is told it timed out."""
    from records import Timeout
    desk, tool, front, run = slow_billing(projects, tmp_path, waits=True, timeout_s=0.3)
    runtime, log = desk.hurm.runtime, desk.hurm.runtime.log

    def no_room(name, entry):
        if name == "unfinished":
            raise OSError("the disk is full")
        log(name, entry)
    runtime.log = no_room
    with pytest.raises(Timeout):
        desk.contact.assign(front, run, tool, {"order": "A-1", "amount": 5})
    assert tool.unit.spent_once.is_set() and not tool.unit.over.is_set()         # it is still out
    assert [f.state for f in runtime.budget.out] == ["abandoned"]
    assert runtime.budget.left("money_usd") == pytest.approx(4.0 - 0.5)
    tool.unit.go_on.set()
    assert tool.unit.over.wait(10)


def test_a_run_reports_what_it_spent_and_not_what_another_spent_meanwhile(projects, tmp_path):
    """Two assignments of one task overlap (the first timed out and is still out). Each run's
    Output says what was spent under its own assignment."""
    system = build(projects / "multi-agents", tmp_path / "s", replies={})
    budget, writer, tuner = system.hurm.runtime.budget, system.agents["writer"].interface, system.agents["tuner"].interface
    with budget.reset():
        first, second = budget.allot({"money_usd": 1.0}, "lead -> writer"), budget.allot({"money_usd": 1.0}, "lead -> tuner")
        with first:
            one = writer.open(Assignment("t1", "writer", "lead", {}))
            budget.charge("money_usd", 0.10, "writer, a call")
        with second:
            two = tuner.open(Assignment("t2", "tuner", "lead", {}))
            budget.charge("money_usd", 0.20, "tuner, a call")
        with first:
            out = writer.stamp(one, "stopped", None, None, None)
        with second:
            other = tuner.stamp(two, "stopped", None, None, None)
    assert out.probe.cost["money_usd"] == pytest.approx(0.10) and other.probe.cost["money_usd"] == pytest.approx(0.20)


def test_an_assignment_of_nothing_can_be_sent_and_a_sum_is_not_refused_for_a_rounding(projects, tmp_path):
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget
    with budget.reset({"money_usd": 0.30}):
        budget.charge("money_usd", 0.10, "lead, a call")
        frame = budget.allot({"money_usd": 0.20}, "lead -> writer")          # 0.30 - 0.10 is a hair under 0.20
        with frame:
            budget.charge("money_usd", 0.20, "writer, a call")
        budget.close(frame)
        assert budget.left("money_usd") == pytest.approx(0.0)
        budget.close(budget.allot({"money_usd": 0}, "lead -> tuner, on recorded replies"))


def test_a_child_is_not_sent_work_it_would_have_to_pay_for_from_nothing(projects, tmp_path):
    """The tool names no number of model calls for the child, and the sender has none left: not
    sent. With no money left the child is given none and is sent: work that costs nothing can be
    done, and a call that costs is not made (the test of that is further down)."""
    from records import Blocked
    desk = build(projects / "desk", tmp_path / "s", replies={})
    budget, tool = desk.hurm.runtime.budget, desk.hurm.tooluse.get("ask.billing")
    with budget.reset():
        budget.spent["money_usd"] = budget.lines["money_usd"]["hard_cap"]
        given = desk.contact._given(tool, desk.children["billing"], False)
        assert given["money_usd"] == 0 or "money_usd" in tool.budget
        budget.close(budget.allot({"money_usd": 0}, "desk -> billing", counted=("model_calls",)))
        with pytest.raises(Blocked, match="given 0 model_calls"):
            budget.allot({"model_calls": 0}, "desk -> billing", counted=("model_calls",))
        budget.spent["model_calls"] = budget.lines["model_calls"]["hard_cap"]
        with pytest.raises(Blocked, match="no model_calls left"):
            budget.allot(desk.contact._given(tool, desk.children["billing"], False), "desk -> billing",
                         counted=("model_calls",))
        assert budget.out == []


def test_a_model_client_that_exits_with_an_error_has_failed_whatever_it_printed(projects, tmp_path, monkeypatch):
    import json
    from hurm.runtime import Runtime
    from records import ModelFailed
    runtime = build(projects / "template", tmp_path / "s", replies={}).hurm.runtime
    runtime.replies = None
    reply = json.dumps({"result": "looks fine", "total_cost_usd": 0.02})
    monkeypatch.setattr(Runtime, "launch", staticmethod(lambda argv, cwd, timeout_s, env, limits=None: (reply, "exit 1: broken pipe")))
    binding = type("Binding", (), {"agent": "agent", "model": {"id": next(iter(runtime.models))}})()
    with pytest.raises(ModelFailed, match="exit 1"):
        runtime.infer(binding, "anything")
    assert runtime.budget.spent["money_usd"] == pytest.approx(0.02)


# -- found by the second review of the fixes

def test_a_look_at_the_ledger_counts_what_is_held(projects, tmp_path):
    from records import HardCap
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget
    with budget.reset({"money_usd": 0.6}):
        budget.abandon(budget.allot({"money_usd": 0.48}, "lead -> writer"))
        budget.spent["money_usd"] = 0.18                     # written while the work was somewhere else
        with pytest.raises(HardCap, match="held by assignments"):
            budget.check("case c1")


def test_work_is_not_sent_when_there_is_not_one_attempt_left_for_it(projects, tmp_path):
    """The tool names no budget at all. Any work takes an attempt and a model call; with none
    left here, it is not sent to find that out."""
    from records import Blocked
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget
    for dimension in ("attempts", "model_calls"):
        with budget.reset():
            budget.spent[dimension] = budget.lines[dimension]["hard_cap"]
            with pytest.raises(Blocked, match=f"no {dimension} left"):
                budget.allot({}, "lead -> writer")
            assert budget.out == []


# -- found by the third review

def test_a_model_is_not_called_with_no_money_left_to_pay_it(projects, tmp_path):
    from records import HardCap
    system = build(projects / "template", tmp_path / "s", replies={})
    runtime, calls = system.hurm.runtime, []
    runtime.replies = None
    runtime._claude_cli = lambda model, prompt, system_prompt: (calls.append(prompt), ("{}", 0.01))[1]
    binding = type("B", (), {"agent": "worker", "model": {"id": next(iter(runtime.models))}})()
    with runtime.budget.reset({"money_usd": 0}):
        assert runtime.budget.left("money_usd") == 0
        with pytest.raises(HardCap, match="not made"):
            runtime.infer(binding, "offline test")
        assert calls == [] and runtime.budget.spent["money_usd"] == 0
    with runtime.budget.reset():
        assert runtime.infer(binding, "offline test") == "{}" and len(calls) == 1


def test_an_agent_run_is_not_started_with_no_money_left_to_pay_it(projects, tmp_path):
    """The whole agent run is one call that costs. With nothing left on the task's ledger, or on
    the ledger above it, its command is never started and nothing is charged."""
    from conftest import world_for
    from records import HardCap
    c = case(projects / "bug-fix", "median-of-an-even-list")
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    system = build(projects / "bug-fix", tmp_path / "s", replies=None, world=world)
    runtime, started = system.hurm.runtime, []
    runtime.launch = lambda *a, **k: (started.append(a), ('{"total_cost_usd": 0.01}', None))[1]
    out = system.run(c["payload"], budget={"money_usd": 0})
    assert out.status == "stopped" and "not made" in out.detail
    assert started == [] and out.probe.cost.get("money_usd", 0) == 0 and runtime.budget.spent["money_usd"] == 0
    asked = [json.loads(q.read_text()) for q in system.hurm.human.dir.glob("*.question.json")]
    assert [(q["point"], q["stopped"]) for q in asked] == [("budget_widen", True)]     # frozen, and a human is asked
    with runtime.budget.reset({"money_usd": 0.5}):
        with runtime.budget.allot({"money_usd": 0}, "a caller that gave it nothing"):
            with pytest.raises(HardCap, match="not made"):
                runtime.budget.covered("money_usd", "fixer.agent_run")


def test_an_agent_run_is_told_what_the_whole_tree_has_left_to_spend(projects, tmp_path):
    """The command's spending cap is the room on every ledger it is written to, the same figure
    the look before it was started used, and not what this ledger alone has left."""
    from conftest import world_for
    c = case(projects / "bug-fix", "median-of-an-even-list")
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    system = build(projects / "bug-fix", tmp_path / "s", replies=None, world=world)
    runtime, argvs = system.hurm.runtime, []
    runtime.budget.room = lambda dimension: 0.0123 if dimension == "money_usd" else float("inf")
    runtime.launch = lambda argv, *a, **k: (argvs.append(argv), (None, "stopped here"))[1]
    system.run(c["payload"])
    assert argvs and argvs[0][argvs[0].index("--max-budget-usd") + 1] == "0.0123"


def test_a_look_at_the_ledger_counts_what_an_assignment_was_given(projects, tmp_path):
    """Live cases are run for an assignment that was given two cents. The first case spends
    more: the look at the ledger after it stops the rest."""
    from records import HardCap
    budget = build(projects / "multi-agents", tmp_path / "s", replies={}).hurm.runtime.budget
    with budget.reset():
        with budget.allot({"money_usd": 0.02}, "lead -> evolver") as given:
            given.spent["money_usd"] = 0.025                 # written while the work was in a copy
            with pytest.raises(HardCap, match="given to lead -> evolver"):
                budget.check("case c1")


def test_a_child_system_is_sent_work_though_its_caller_has_no_attempt_left(projects, tmp_path):
    """A child system counts its own attempts. The caller's last attempt is the one it is in."""
    from conftest import edit, run_case
    edit(projects / "release-desk", lambda p: next(b for b in p["hurm"]["runtime"]["budget"]
                                                   if b["dimension"] == "attempts").update(warning=1, hard_cap=1))
    system, out = run_case(projects / "release-desk", tmp_path / "s", "announce-last-three")
    assert out.status == "accepted", out.detail


def test_a_call_is_not_made_after_one_that_went_a_hair_past_the_line(projects, tmp_path):
    """What a call costs is known when it is over. The next one is known before it starts."""
    from records import HardCap
    system = build(projects / "template", tmp_path / "s", replies={})
    runtime, calls = system.hurm.runtime, []
    runtime.replies = None
    runtime._claude_cli = lambda model, prompt, system_prompt: (calls.append(prompt), ("{}", 1.0000000005))[1]
    binding = type("B", (), {"agent": "worker", "model": {"id": next(iter(runtime.models))}})()
    runtime.budget.lines["money_usd"].update(warning=1, hard_cap=1)
    with runtime.budget.reset():
        runtime.budget.base["money_usd"].update(warning=1, hard_cap=1)
        runtime.budget.lines["money_usd"].update(warning=1, hard_cap=1)
        try:
            runtime.infer(binding, "one")
        except HardCap:
            pass
        with pytest.raises(HardCap, match="not made"):
            runtime.infer(binding, "two")
        assert len(calls) == 1 and runtime.budget.spent["money_usd"] == pytest.approx(1.0000000005)


def test_work_no_thread_could_be_started_for_holds_nothing(projects, tmp_path, monkeypatch):
    import threading
    desk = build(projects / "desk", tmp_path / "s", replies={})
    tool, front = desk.hurm.tooluse.get("ask.billing"), desk.agents["front"].interface
    run = front.open(Assignment("t1", "front", "human", {}))
    monkeypatch.setattr(threading.Thread, "start", lambda self: (_ for _ in ()).throw(RuntimeError("can't start new thread")))
    with pytest.raises(Exception, match="start new thread"):
        desk.contact.assign(front, run, tool, {"order": "A-1", "amount": 5})
    assert desk.hurm.runtime.budget.out == [] and desk.hurm.runtime.budget.left("money_usd") == pytest.approx(4.0)
