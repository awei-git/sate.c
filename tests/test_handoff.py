"""One agent hands its task to another: the edges, the hop cap, loops, who is evaluated, and the
owner of a conversation that the next task starts at.

The package is made here from the answer desk of tests/fixtures/packages/multi-agents: a triage
worker at the door, and two workers it may hand a task to. Recorded replies, no model.
"""
import copy
import json

import pytest

import build_multi_agents
from build_agent import describe
from conftest import agent_spec, build, edit
from hurm import memory
from records import PackageError, ReadbackMismatch

QUESTION = {"question": "Can I return a jacket I received 12 days ago?"}
ANSWER = {"artifact": {"reply": "Yes. Refunds are accepted within 30 days of delivery (R1).", "section": "R1"}}
BAD = {"artifact": {"reply": "Yes."}}


def hand(to, **said):
    return {"call": {"tool": f"to.{to}", "args": said}}


def three(package):
    """triage, refunds and shipping: workers in one ring of handoffs, triage at the door."""
    worker = agent_spec(package, "writer")
    worker["evaluate"]["max_attempts"] = 1
    package["agents"], tools = [], [t for t in package["hurm"]["tooluse"]["tools"] if t["kind"] != "delegate"]
    for name, to in (("triage", ("refunds", "shipping")), ("refunds", ("triage",)), ("shipping", ("refunds",))):
        agent = {**copy.deepcopy(worker), "name": name}
        agent["recreate"]["tools"] = ["policy.read", *(f"to.{t}" for t in to)]
        package["agents"].append(agent)
        tools.append({"name": f"to.{name}", "kind": "handoff", "agent": name})
    package["hurm"]["tooluse"]["tools"] = tools
    package["entry"], package["handoffs"] = "triage", {"loops": "counted"}
    package["hurm"]["runtime"]["budget"].append({"dimension": "handoffs", "warning": 4, "hard_cap": 4})
    package["cases"] = [{"id": "refund", "payload": QUESTION, "expect": {"status": "accepted", "agent": "refunds"}}]


@pytest.fixture
def desk(projects):
    edit(projects / "multi-agents", three)
    return projects / "multi-agents"


def changed(package_dir, change):
    edit(package_dir, change)
    return package_dir


def refused(package_dir, change) -> str:
    edit(package_dir, change)
    with pytest.raises(PackageError) as problem:
        build(package_dir, package_dir.parent / "never", replies={})
    return str(problem.value)


def owner_file(state, name):
    return state / "memory" / "owners" / f"{name}.json"


# -- one hop

def test_the_agent_that_hands_over_is_not_evaluated_and_the_one_that_finishes_is(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [hand("refunds", why="a refund")], "refunds": [ANSWER]})
    out = system.run(QUESTION)
    assert (out.agent, out.status, out.artifact) == ("refunds", "accepted", ANSWER["artifact"])
    assert out.stages == ["create", "act", "eval", "output", "deliver"] and out.probe.eval_result["route"] == "accept"
    first, last = (next(r for r in system.hurm.runtime.fleet() if r["agent"] == a) for a in ("triage", "refunds"))
    assert first["status"] == "handed_off" and first["handoff"] == {"to": "refunds", "said": {"why": "a refund"}}
    assert first["stages"] == ["create", "act", "output", "deliver"]
    assert first["probe"]["eval_result"] is None and first["probe"]["no_output"] and first["probe"]["error_class"] is None
    assert first["task_id"] == last["task_id"] == out.task_id and last["handoff"] is None
    assert system.hurm.runtime.logged("errors") == []


def test_the_receiver_gets_the_task_as_it_was_given_and_who_handed_it_over(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [hand("refunds", question="something else")], "refunds": [ANSWER]})
    seen, run = [], system.agents["refunds"].run
    system.agents["refunds"].run = lambda assignment: seen.append(assignment) or run(assignment)
    system.run(QUESTION)
    assert seen[0].payload == {**QUESTION, "handoff": {"from": "triage", "said": {"question": "something else"}}}
    assert seen[0].sender == "triage" and seen[0].had == ["triage"]


def test_a_receiver_that_fails_is_the_one_the_error_is_written_down_for(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [hand("refunds")], "refunds": [BAD]})
    out = system.run(QUESTION)
    assert (out.agent, out.status) == ("refunds", "not_accepted")
    assert [(e["agent"], e["status"]) for e in system.hurm.runtime.logged("errors")] == [("refunds", "not_accepted")]


def test_a_hand_over_with_no_edge_is_blocked_and_held_for_a_human(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [hand("shipping")], "shipping": [hand("triage")], "refunds": []})
    out = system.run(QUESTION)
    assert (out.agent, out.status) == ("shipping", "blocked") and "not on its whitelist" in out.detail
    assert [h["to"] for h in system.hurm.runtime.logged("handoffs")] == ["shipping"]


def test_a_regression_case_runs_the_whole_chain(desk, tmp_path):
    system = build(desk, tmp_path / "s", recorded_replies={"refund": {"triage": [hand("refunds")], "refunds": [ANSWER]}})
    assert [r["passed"] for r in system.regress()] == [True]


# -- the hop cap and loops

def test_every_hop_is_counted_and_the_hard_cap_stops_the_task(desk, tmp_path):
    replies = {"triage": [hand("refunds")] * 9, "refunds": [hand("triage")] * 9}
    system = build(desk, tmp_path / "s", replies=replies)
    out = system.run(QUESTION)
    hops = system.hurm.runtime.logged("handoffs")
    assert out.status == "stopped" and out.probe.error_class == "hard_cap" and "handoffs" in out.detail
    assert [(h["hop"], h["from"], h["to"]) for h in hops] == [
        (1, "triage", "refunds"), (2, "refunds", "triage"), (3, "triage", "refunds"), (4, "refunds", "triage")]
    assert system.hurm.runtime.budget.spent["handoffs"] == 5         # the call that crosses the line is written down


def test_a_counted_loop_may_end_where_it_began(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [hand("refunds"), ANSWER], "refunds": [hand("triage")]})
    out = system.run(QUESTION)
    assert (out.agent, out.status) == ("triage", "accepted") and system.hurm.runtime.budget.spent["handoffs"] == 2


def test_a_refused_loop_spends_nothing_and_the_agent_goes_on(desk, tmp_path):
    changed(desk, lambda p: p["handoffs"].update(loops="refused"))
    system = build(desk, tmp_path / "s", replies={"triage": [hand("refunds")], "refunds": [hand("triage"), ANSWER]})
    out = system.run(QUESTION)
    assert (out.agent, out.status) == ("refunds", "accepted")
    assert [c["outcome"] for c in out.probe.tool_calls] == ["refused"]
    assert system.hurm.runtime.budget.spent["handoffs"] == 1 and len(system.hurm.runtime.logged("handoffs")) == 1


def test_the_chain_is_one_task_on_one_budget(desk, tmp_path):
    changed(desk, lambda p: next(b for b in p["hurm"]["runtime"]["budget"] if b["dimension"] == "attempts").update(
        warning=2, hard_cap=2))
    system = build(desk, tmp_path / "s", replies={"triage": [hand("shipping")], "shipping": [hand("refunds")], "refunds": [ANSWER]})
    out = system.run(QUESTION)
    assert (out.agent, out.status) == ("refunds", "stopped") and "attempts" in out.detail


# -- writes on the way

def writes(package):
    """triage may write note.txt."""
    package["hurm"]["tooluse"]["tools"].append({"name": "note", "kind": "write_file", "paths": ["note.txt"], "timeout_s": 5})
    agent_spec(package, "triage")["recreate"]["tools"].append("note")


@pytest.mark.parametrize("last, there", [(ANSWER, True), (BAD, False)])
def test_what_was_written_before_a_handoff_is_delivered_with_the_task_or_not_at_all(desk, tmp_path, last, there):
    changed(desk, writes)
    world = tmp_path / "world"
    world.mkdir()
    replies = {"triage": [{"call": {"tool": "note", "args": {"path": "note.txt", "text": "12 days"}}}, hand("refunds")],
               "refunds": [last]}
    out = build(desk, tmp_path / "s", replies=replies, world=world).run(QUESTION)
    assert (out.status == "accepted") is there and (world / "note.txt").exists() is there


# -- an answer said wrong

def test_an_answer_said_wrong_is_asked_again_from_the_agent_the_task_began_at(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [hand("refunds")], "refunds": [ANSWER]})
    out = system.run(QUESTION)
    error = system.wrong(out.run_id, "the window is 14 days", {"artifact": {"section": "R2"}})
    assert error["agent"] == "refunds" and error["case"]["to"] == "triage" and error["case"]["payload"] == QUESTION


# -- the owner of a conversation

def test_the_next_task_of_a_conversation_starts_at_its_owner_in_a_new_process(desk, tmp_path):
    state = tmp_path / "s"
    build(desk, state, replies={"triage": [hand("refunds")], "refunds": [ANSWER]}).run(QUESTION, conversation="c1")
    assert json.loads(owner_file(state, "c1").read_text()) == {"agent": "refunds"}
    again = build(desk, state, replies={"triage": [], "refunds": [ANSWER]})
    out = again.run({"question": "And a coat?"}, conversation="c1")
    assert (out.agent, out.status) == ("refunds", "accepted")
    assert again.hurm.runtime.logged("tasks")[-1]["to"] == "refunds"


def test_without_a_conversation_nothing_is_kept_and_each_conversation_has_its_own(desk, tmp_path):
    state = tmp_path / "s"
    system = build(desk, state, replies={"triage": [hand("refunds"), hand("refunds"), ANSWER, ANSWER], "refunds": [ANSWER] * 2})
    system.run(QUESTION)
    assert not (state / "memory" / "owners").exists()
    assert [system.run(QUESTION, conversation="c1").agent, system.run(QUESTION, conversation="c2").agent,
            system.run(QUESTION).agent] == ["refunds", "triage", "triage"]


def test_the_owner_stays_when_its_task_is_not_accepted(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [hand("refunds")], "refunds": [BAD, ANSWER]})
    assert system.run(QUESTION, conversation="c1").status == "not_accepted"
    assert system.run(QUESTION, conversation="c1").agent == "refunds"


def test_a_task_cut_off_after_a_handoff_goes_on_from_it(desk, tmp_path):
    state = tmp_path / "s"
    system = build(desk, state, replies={"triage": [hand("refunds", why="a refund")], "refunds": []})

    def killed(assignment):
        raise KeyboardInterrupt
    system.agents["refunds"].run = killed
    with pytest.raises(KeyboardInterrupt):
        system.run(QUESTION, task_id="t-1", conversation="c1")
    changed(desk, lambda p: p["handoffs"].update(loops="refused"))
    again = build(desk, state, replies={"triage": [], "refunds": [hand("triage"), ANSWER]})
    seen, run = [], again.agents["refunds"].run
    again.agents["refunds"].run = lambda assignment: seen.append(assignment) or run(assignment)
    out = again.run(QUESTION, task_id="t-1", conversation="c1")
    assert (out.agent, out.status) == ("refunds", "accepted")
    assert seen[0].payload["handoff"] == {"from": "triage", "said": {"why": "a refund"}}
    assert out.probe.tool_calls[0]["outcome"] == "refused"           # who had the task is still known


def cut_off(system, monkeypatch, when):
    """Run t-1 of c1 on SYSTEM and kill it at WHEN: in triage's delivery, before the owner is written, or
    in the receiver, after it."""
    def killed(*_):
        raise KeyboardInterrupt
    if when == "before the owner is written":
        monkeypatch.setattr(system.hurm.memory, "set_restore_point", lambda agent, task_id, value, keep=system.hurm.memory.
                            set_restore_point: killed() if value is None else keep(agent, task_id, value))
    else:
        system.agents["refunds"].run = killed
    with pytest.raises(KeyboardInterrupt):
        system.run(QUESTION, task_id="t-1", conversation="c1")
    kept = json.loads(owner_file(system.hurm.memory.dir.parent, "c1").read_text())
    assert kept["agent"] == ("triage" if when == "before the owner is written" else "refunds")


CUT = pytest.mark.parametrize("when", ["before the owner is written", "after the owner is written"])


@CUT
def test_a_handoff_that_was_made_is_not_made_again(desk, tmp_path, monkeypatch, when):
    state = tmp_path / "s"
    cut_off(build(desk, state, replies={"triage": [hand("refunds", why="a refund")], "refunds": []}), monkeypatch, when)
    again = build(desk, state, replies={"triage": [], "refunds": [ANSWER]})
    seen, run = [], again.agents["refunds"].run
    again.agents["refunds"].run = lambda assignment: seen.append(assignment) or run(assignment)
    out = again.run(QUESTION, task_id="t-1", conversation="c1")
    assert (out.agent, out.status) == ("refunds", "accepted")
    assert seen[0].sender == "triage" and seen[0].had == ["triage"]
    assert seen[0].payload == {**QUESTION, "handoff": {"from": "triage", "said": {"why": "a refund"}}}
    assert len(again.hurm.runtime.logged("handoffs")) == 1
    assert again.hurm.memory.restore_point("triage", "t-1") is None
    assert again.hurm.memory.owner("c1") == {"agent": "refunds"}


def test_a_handoff_the_sender_never_ended_on_is_not_taken_for_made(desk, tmp_path, monkeypatch):
    state = tmp_path / "s"
    system = build(desk, state, replies={"triage": [hand("refunds")], "refunds": []})

    def killed(output):
        raise KeyboardInterrupt
    monkeypatch.setattr(system.hurm.runtime, "persist", killed)
    with pytest.raises(KeyboardInterrupt):
        system.run(QUESTION, task_id="t-1", conversation="c1")
    assert len(system.hurm.runtime.logged("handoffs")) == 1
    out = build(desk, state, replies={"triage": [ANSWER], "refunds": []}).run(QUESTION, task_id="t-1", conversation="c1")
    assert (out.agent, out.status) == ("triage", "accepted")


@CUT
def test_the_hops_made_before_a_task_was_cut_off_count_against_its_cap(desk, tmp_path, monkeypatch, when):
    changed(desk, lambda p: next(b for b in p["hurm"]["runtime"]["budget"] if b["dimension"] == "handoffs").update(
        warning=1, hard_cap=1))
    state = tmp_path / "s"
    cut_off(build(desk, state, replies={"triage": [hand("refunds")], "refunds": []}), monkeypatch, when)
    again = build(desk, state, replies={"triage": [ANSWER], "refunds": [hand("triage"), hand("triage")]})
    out = again.run(QUESTION, task_id="t-1", conversation="c1")
    assert (out.agent, out.status) == ("refunds", "stopped") and "handoffs" in out.detail
    out = again.run(QUESTION, task_id="t-1", conversation="c1")      # that ended the task: its hops begin at none
    assert (out.agent, out.status) == ("triage", "accepted")


@CUT
@pytest.mark.parametrize("since", [None, "a run that was cut off"])
def test_what_the_sender_wrote_is_delivered_after_a_task_was_cut_off(desk, tmp_path, monkeypatch, when, since):
    changed(desk, writes)
    state, world = tmp_path / "s", tmp_path / "world"
    world.mkdir()
    first = build(desk, state, world=world, replies={"refunds": [], "triage": [
        {"call": {"tool": "note", "args": {"path": "note.txt", "text": "12 days"}}}, hand("refunds")]})
    cut_off(first, monkeypatch, when)
    copy_of = next((state / "candidates").glob("t-1/world")) / "note.txt"
    assert copy_of.read_text() == "12 days" and not (world / "note.txt").exists()
    if since:                                        # the receiver wrote it, and was cut off: nobody checked that
        copy_of.write_text(since)
    again = build(desk, state, world=world, replies={"triage": [], "refunds": [ANSWER]})
    assert again.run(QUESTION, task_id="t-1", conversation="c1").status == "accepted"
    assert (world / "note.txt").exists() is (since is None)
    assert [w["files"] for w in again.hurm.runtime.logged("withheld")] == ([["note.txt"]] if since else [])


def test_what_the_first_sender_wrote_is_delivered_after_a_second_handoff_was_cut_off(desk, tmp_path, monkeypatch):
    changed(desk, writes)
    state, world = tmp_path / "s", tmp_path / "world"
    world.mkdir()
    first = build(desk, state, world=world, replies={"refunds": [hand("triage")], "triage": [
        {"call": {"tool": "note", "args": {"path": "note.txt", "text": "12 days"}}}, hand("refunds")]})

    def killed(output, keep=first.hurm.runtime.persist):
        if output.agent == "refunds":                # it has called its handoff tool, and its Output is not written
            raise KeyboardInterrupt
        keep(output)
    monkeypatch.setattr(first.hurm.runtime, "persist", killed)
    with pytest.raises(KeyboardInterrupt):
        first.run(QUESTION, task_id="t-1", conversation="c1")
    assert len(first.hurm.runtime.logged("handoffs")) == 2
    out = build(desk, state, world=world, replies={"triage": [], "refunds": [ANSWER]}).run(
        QUESTION, task_id="t-1", conversation="c1")
    assert (out.agent, out.status) == ("refunds", "accepted") and (world / "note.txt").read_text() == "12 days"


def test_an_agent_turned_down_by_its_own_criteria_may_still_hand_over(desk, tmp_path):
    changed(desk, lambda p: agent_spec(p, "triage")["evaluate"].update(max_attempts=2))
    system = build(desk, tmp_path / "s", replies={"triage": [BAD, hand("refunds")], "refunds": [ANSWER]})
    out = system.run(QUESTION)
    first = next(r for r in system.hurm.runtime.fleet() if r["agent"] == "triage")
    assert (out.agent, out.status, first["status"]) == ("refunds", "accepted", "handed_off")
    assert first["stages"] == ["create", "act", "eval", "act", "output", "deliver"] and first["failed"]


def test_another_task_of_a_conversation_does_not_get_the_handoff_of_the_one_cut_off(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [], "refunds": [ANSWER]})
    system.hurm.memory.set_owner("c1", {"agent": "refunds", "task_id": "t-1", "handoff": {"from": "triage", "said": {}},
                                        "had": ["triage"]})
    seen, run = [], system.agents["refunds"].run
    system.agents["refunds"].run = lambda assignment: seen.append(assignment) or run(assignment)
    system.run(QUESTION, conversation="c1")
    assert seen[0].payload == QUESTION and seen[0].had == []


def test_an_owner_that_is_no_agent_any_more_is_refused_until_one_is_named(desk, tmp_path):
    system = build(desk, tmp_path / "s", replies={"triage": [ANSWER]})
    system.hurm.memory.set_owner("c1", {"agent": "gone"})
    with pytest.raises(PackageError, match="'gone' has it"):
        system.run(QUESTION, conversation="c1")
    assert system.run(QUESTION, conversation="c1", to="triage").agent == "triage"
    assert system.hurm.memory.owner("c1") == {"agent": "triage"}


@pytest.mark.parametrize("name", ["../c1", "", "a b", 7])
def test_a_conversation_is_a_plain_word(desk, tmp_path, name):
    system = build(desk, tmp_path / "s", replies={})
    for to in (None, "triage"):
        with pytest.raises(PackageError, match="plain word"):
            system.run(QUESTION, conversation=name, to=to)


def test_an_owner_that_does_not_read_back_stops_the_task(desk, tmp_path, monkeypatch):
    system = build(desk, tmp_path / "s", replies={"triage": [ANSWER]})
    monkeypatch.setattr(memory, "write_atomic", lambda path, text: None)
    with pytest.raises(ReadbackMismatch):
        system.run(QUESTION, conversation="c1")


# -- the package

def test_the_description_says_the_hop_cap_and_the_loops(desk, tmp_path):
    lines = describe(build_multi_agents.build(desk, tmp_path / "s", replies={}))
    assert any("handoffs: at most 4 a task, loops counted" in line for line in lines)


def budget(package):
    package["hurm"]["runtime"]["budget"] = [b for b in package["hurm"]["runtime"]["budget"] if b["dimension"] != "handoffs"]


def tool(name, **changes):
    return lambda p: next(t for t in p["hurm"]["tooluse"]["tools"] if t["name"] == name).update(changes)


def assigned(package):
    package["hurm"]["tooluse"]["tools"].append({"name": "ask.refunds", "kind": "delegate", "agent": "refunds", "timeout_s": 5})


def judge(package):
    spec = agent_spec(package, "refunds")
    spec["role"], spec["calibration"] = "evaluator", None


@pytest.mark.parametrize("change, says", [
    (budget, "the budget has a line `handoffs`"),
    (lambda p: p.pop("handoffs"), "`handoffs: {loops: ...}` says whether"),
    (lambda p: p["handoffs"].update(loops="often"), "counted or refused"),
    (lambda p: p["handoffs"].update(cap=3), "`handoffs: {loops: ...}` says whether"),
    (tool("to.refunds", agent="nobody"), "there is no agent 'nobody'"),
    (tool("to.refunds", timeout_s=5), "a handoff has no `timeout_s`"),
    (tool("to.refunds", system="desk"), "a handoff tool has no system"),
    (tool("to.refunds", agent="triage"), "hands the task to the agent that has it"),
    (assigned, "an assignment must come back from the agent it was sent to"),
    (judge, "only a worker hands its task over"),
    (judge, "the role of refunds is evaluator; a task is handed to an agent that does the work"),
])
def test_a_package_that_hands_over_wrongly_is_refused(desk, change, says):
    assert says in refused(desk, change)


def test_a_package_with_no_handoff_tool_says_nothing_of_handoffs(projects):
    assert "no handoff tool" in refused(projects / "multi-agents", lambda p: p.update(handoffs={"loops": "counted"}))
