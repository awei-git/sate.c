"""apps/swarm: openai/swarm, converted. Without `openai` installed these are skipped; the engine needs none of it."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

pytest.importorskip("openai")

APP = Path(__file__).resolve().parents[1] / "apps" / "swarm"
sys.path.insert(0, str(APP))

from seeds import ASKED, Model, done, until  # noqa: E402
from swarm import Agent, Guard, Stopped, Swarm  # noqa: E402
from swarm.repl import run_demo_loop  # noqa: E402

YES, NO = {"choice": "approve"}, {"choice": "reject"}


def run(script, agent, guard=None, context=None, **options):
    keep = {k: options.pop(k) for k in ("state_dir", "agents") if k in options}
    return Swarm(Model(script), guard, **keep).run(agent, ASKED, context or {}, **options)


def shop(made, **more):
    def refund(item="blanket"):
        made.append(item)
        return f"refunded {item}"
    return Agent(name="shop", functions=[refund], **more)


def pair(back=False):
    """triage, which can hand to desk, and desk, which can hand back"""
    triage, desk = Agent(name="triage", instructions="triage"), Agent(name="desk", instructions="desk")

    def to_desk():
        return desk

    def to_triage():
        return triage
    triage.functions, desk.functions = [to_desk], [to_triage] if back else []
    return triage, desk


def test_both_gates_are_green():
    out = subprocess.run([sys.executable, str(APP / "gates.py")], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout[-3000:] + out.stderr[-1000:]
    assert "6 passed" in out.stdout and "27/27 cases equal" in out.stdout


# -- H

def test_a_run_waits_for_a_human_on_disk_and_another_swarm_goes_on_with_it(tmp_path):
    made, guard, script = [], Guard(approve=["refund"]), until([("refund", {"item": "rug"})])
    with pytest.raises(Stopped) as stop:
        run(script, shop(made), guard, state_dir=tmp_path, conversation="c")
    assert stop.value.status == "stopped" and stop.value.conversation == "c" and made == []
    assert stop.value.response.messages[-1]["tool_calls"]

    later = Swarm(Model(script), guard, tmp_path, [shop(made)])
    assert later.unfinished()["c"]["arguments"] == {"item": "rug"}
    with pytest.raises(Stopped):                     # not answered yet: it waits at the same question
        later.resume("c")
    assert len(list((tmp_path / "c" / "human").glob("*.question.json"))) == 1
    with pytest.raises(ValueError, match="none of approve, reject"):
        later.answer("c", "ok")
    later.answer("c", "approve")
    with pytest.raises(ValueError, match="waits for no answer"):
        later.answer("c", "reject")
    response = later.resume("c")
    assert made == ["rug"] and response.messages[-1]["content"] == "Done." and later.unfinished() == {}
    assert later.resume("c").messages == response.messages and made == ["rug"]      # finished: answered as it was


def test_a_run_is_not_gone_on_with_under_another_guard(tmp_path):
    made, script = [], until([("refund", {})])
    guard = lambda **other: Guard(**{"approve": ["refund"], "limits": {"model_calls": 5}, **other})      # noqa: E731
    with pytest.raises(Stopped):
        Swarm(Model(script), guard(), tmp_path).run(shop(made), ASKED, conversation="c")
    for other, said in ((None, "approve, limits"), (guard(approve=[]), "approve"), (guard(limits={}), "limits")):
        with pytest.raises(ValueError, match=rf"another guard \({said}\)"):
            Swarm(Model(script), other, tmp_path, [shop(made)]).resume("c")
    same = Swarm(Model(script), guard(wait_s=0.01), tmp_path, [shop(made)])
    assert made == [] and same.unfinished()["c"]["function"] == "refund"
    same.answer("c", "approve")
    same.resume("c")
    assert made == ["blanket"]
    assert Swarm(Model(script), None, tmp_path, [shop(made)]).resume("c").messages[-1]["content"] == "Done."    # finished: read back


def test_a_stream_is_held_to_the_guard_it_was_made_with(tmp_path):
    made, script = [], until([("refund", {})])
    held, none = Guard(approve=["refund"]), Guard()
    swarm = Swarm(Model(script), held, tmp_path)
    with pytest.raises(Stopped):
        swarm.run(shop(made), ASKED, conversation="c")
    other = Swarm(Model(script), none, tmp_path, [shop(made)])
    events = other.resume("c", stream=True)          # not begun yet: what it is held to is settled here
    other.guard = held
    with pytest.raises(ValueError, match=r"another guard \(approve\)"):
        list(events)
    assert made == []


def test_an_old_look_at_a_kept_run_cannot_bring_a_made_call_back(tmp_path):
    made = []
    swarm = Swarm(Model(until([("refund", {})])), Guard(approve=["refund"]), tmp_path)
    with pytest.raises(Stopped):
        swarm.run(shop(made), ASKED, conversation="c")
    old = swarm.saved("c")
    swarm.answer("c", "approve")
    swarm.resume("c")
    kept = (tmp_path / "c" / "conversation.json").read_text()
    old.save()
    old.came_to(0, "never")
    assert (tmp_path / "c" / "conversation.json").read_text() == kept
    swarm.resume("c")
    assert made == ["blanket"]


def test_a_refused_call_is_told_to_the_model_and_the_run_goes_on():
    made = []
    response = run(until([("refund", {}), ("refund", {"item": "rug"})]), shop(made),
                   Guard(approve=["refund"], answers={"tool_approval": [{**NO, "note": "too late"}, YES]}))
    assert made == ["rug"] and "did not approve" in response.messages[1]["content"] and "too late" in response.messages[1]["content"]


def test_an_answer_that_is_none_is_asked_again(tmp_path):
    made, guard, script = [], Guard(approve=["refund"]), until([("refund", {})])
    swarm = Swarm(Model(script), guard, tmp_path)
    with pytest.raises(Stopped) as stop:
        swarm.run(shop(made), ASKED, conversation="c")
    (tmp_path / "c" / "human" / f"{stop.value.question}.answer.json").write_text('{"choice": "sure"}')
    with pytest.raises(Stopped) as again:
        swarm.resume("c")
    assert again.value.question != stop.value.question and made == []
    swarm.answer("c", "approve")
    swarm.resume("c")
    assert made == ["blanket"]


def test_an_approval_needs_somewhere_to_be_asked():
    with pytest.raises(ValueError, match="state_dir"):
        Swarm(Model(None), Guard(approve=["refund"]))


# -- C

def test_a_handoff_nobody_declared_is_blocked():
    triage, _ = pair()
    with pytest.raises(Stopped, match="blocked.*triage->desk.*whitelist"):
        run(until([("to_desk", {})]), triage, Guard(handoffs={"triage": ["sales"]}))
    assert run(until([("to_desk", {})]), triage, Guard(handoffs={"triage": ["desk"]})).agent.name == "desk"


def there_and_back(agent, messages):
    return [("to_desk", {})] if not done(messages) else [("to_triage", {})] if len(done(messages)) == 1 else f"{agent} answers"


def test_a_refused_loop_stays_where_it_is_and_the_model_is_told():
    assert run(there_and_back, pair(back=True)[0]).messages[-1]["content"] == "triage answers"
    response = run(there_and_back, pair(back=True)[0], Guard(loops="refused"))
    assert response.agent.name == "desk" and response.messages[-1]["content"] == "desk answers"
    assert response.messages[3]["content"].startswith("Error: desk: triage had this task")


def test_who_had_the_task_is_not_forgotten_while_it_waits_for_a_human(tmp_path):
    triage, _ = pair(back=True)
    swarm = Swarm(Model(there_and_back), Guard(loops="refused", approve=["to_triage"]), tmp_path)
    with pytest.raises(Stopped):
        swarm.run(triage, ASKED, conversation="c")
    swarm.answer("c", "approve")
    assert swarm.resume("c").messages[-1]["content"] == "desk answers"


def test_a_name_is_one_agent_where_it_decides_something():
    def other():
        return Agent(name="shop", instructions="another shop")
    first = Agent(name="shop", functions=[other])
    assert run(until([("other", {})]), first).agent.instructions == "another shop"
    with pytest.raises(ValueError, match="two different Agents are named 'shop'"):
        run(until([("other", {})]), first, Guard(loops="refused"))


# -- T

def test_an_answer_that_does_not_hold_is_sent_back_with_what_was_seen():
    guard = Guard(criteria={"names a day": lambda r: ("Monday" in r.messages[-1]["content"], r.messages[-1]["content"])}, attempts=2)
    script = lambda agent, messages: "On Monday." if "names a day" in str(messages[-1]) else "Soon."      # noqa: E731
    response = run(script, Agent(), guard)
    assert [m["role"] for m in response.messages] == ["assistant", "system", "assistant"]
    with pytest.raises(Stopped) as stop:
        run(lambda agent, messages: "Soon.", Agent(), guard)
    assert stop.value.status == "not_accepted" and stop.value.failed[0]["criterion"] == "names a day"


def test_a_criterion_that_cannot_say_accepts_nothing_and_changes_nothing():
    def breaks(response):
        response.messages.clear()
        raise KeyError("x")
    with pytest.raises(Stopped) as stop:
        run(lambda agent, messages: "Soon.", Agent(), Guard(criteria={"c": breaks}))
    assert stop.value.status == "abstained" and len(stop.value.response.messages) == 1


# -- R

@pytest.mark.parametrize("line, most", [("model_calls", 3), ("tool_calls", 3)])
def test_a_limit_ends_the_run_and_what_there_is_is_handed_over(line, most):
    made = []
    with pytest.raises(Stopped, match=f"{line} hard cap {most}") as stop:
        run(lambda agent, messages: [("refund", {})], shop(made), Guard(limits={line: most}))
    assert len(made) == most and stop.value.response.messages


# -- M

def test_rights_on_the_conversation():
    seen = {}

    def note(context_variables):
        context_variables["note"] = "x"
        return context_variables.get("customer", "nobody")
    triage, desk = pair()
    desk.functions = [note]

    def script(agent, messages):
        seen.setdefault(agent, [m["role"] for m in messages])
        return [("to_desk", {})] if agent == "triage" else "Done." if "note" in done(messages) else [("note", {})]
    free = run(script, triage, context={"customer": "c-1"})
    assert free.context_variables == {"customer": "c-1", "note": "x"} and seen["desk"] == ["user", "assistant", "tool"]
    seen.clear()
    blind = run(script, triage, Guard(rights={"desk": ["write context"]}), {"customer": "c-1"})
    assert seen["desk"] == ["user"] and blind.messages[-2]["content"] == "nobody" and blind.context_variables["note"] == "x"
    with pytest.raises(Stopped, match="blocked.*no right to write") as stop:
        run(script, triage, Guard(rights={"desk": ["read messages", "read context"]}), {"customer": "c-1"})
    assert stop.value.response.context_variables == {"customer": "c-1"}


# -- S

@pytest.mark.parametrize("stream", [False, True])
def test_a_call_that_broke_is_not_made_again(tmp_path, stream):
    made = []

    def label():
        made.append("label")
        raise ConnectionError("no answer")
    agent = shop(made)
    agent.functions.append(label)
    swarm = Swarm(Model(until([("refund", {}), ("label", {}), ("refund", {"item": "rug"})])), None, tmp_path)
    with pytest.raises(ConnectionError):             # the caller's own exception, as upstream raises it
        r = swarm.run(agent, ASKED, stream=stream, conversation="c")
        list(r)
    assert "ConnectionError" in swarm.saved("c").batch["results"]["1"]["value"]
    r = swarm.resume("c", stream=stream)
    r = list(r)[-1]["response"] if stream else r
    assert made == ["blanket", "label", "rug"]
    assert [m["content"] for m in r.messages if m["role"] == "tool"] == ["refunded blanket", "Error: ConnectionError: no answer",
                                                                          "refunded rug"]


def test_a_call_the_process_died_in_is_said_to_be_unknown(tmp_path):
    child = f"""
import os, sys
sys.path[:0] = [{str(APP)!r}]
from seeds import ASKED, Model, until
from swarm import Agent, Swarm
def label():
    os._exit(9)
Swarm(Model(until([("label", {{}})])), None, sys.argv[1]).run(Agent(name="shop", functions=[label]), ASKED, conversation="c")
"""
    assert subprocess.run([sys.executable, "-c", child, str(tmp_path)]).returncode == 9

    def label():
        raise AssertionError("made again")
    agent = Agent(name="shop", functions=[label])
    with pytest.raises(ValueError, match="no such Agent is known"):
        Swarm(Model(until([("label", {})])), None, tmp_path).resume("c")
    response = Swarm(Model(until([("label", {})])), None, tmp_path, [agent]).resume("c")
    assert "not known whether it took effect" in response.messages[1]["content"]


def test_a_closed_stream_can_be_gone_on_with(tmp_path):
    made = []
    swarm = Swarm(Model(until([("refund", {})])), None, tmp_path)
    events = swarm.run(shop(made), ASKED, stream=True, conversation="c")
    next(e for e in events if e.get("delim") == "end")
    events.close()
    assert made == [] and swarm.resume("c").messages[-1]["content"] == "Done." and made == ["blanket"]


def test_a_conversation_starts_again_at_whoever_finished_it(tmp_path):
    triage, desk = pair()
    script = lambda agent, messages: [("to_desk", {})] if agent == "triage" else f"{agent} answers"      # noqa: E731
    first = Swarm(Model(script), None, tmp_path, [triage, desk])
    messages = ASKED + first.run(triage, ASKED, conversation="c").messages
    again = Swarm(Model(script), None, tmp_path, [triage, desk])
    assert again.run(messages=messages + ASKED, conversation="c").messages[0]["content"] == "desk answers"
    with pytest.raises(ValueError, match="nobody has it yet"):
        again.run(messages=ASKED, conversation="new")


def test_what_json_cannot_keep_is_not_gone_on_with(tmp_path):
    def breaks():
        raise ConnectionError()
    swarm = Swarm(Model(until([("breaks", {})])), None, tmp_path)
    with pytest.raises(ConnectionError):
        swarm.run(Agent(functions=[breaks]), ASKED, {"db": object()}, conversation="c")
    with pytest.raises(ValueError, match="JSON cannot keep"):
        swarm.resume("c")
    assert "object" in swarm.saved("c").context and list(swarm.unfinished()) == ["c"]
    with pytest.raises(ValueError, match="not finished"):
        swarm.run(Agent(), ASKED, conversation="c")
    swarm.close("c")
    assert swarm.unfinished() == {} and swarm.run(Agent(), ASKED, conversation="c", max_turns=0).messages == []


def test_two_runs_do_not_go_on_with_one_conversation(tmp_path):
    inside, go = threading.Event(), threading.Event()

    def slow():
        inside.set()
        go.wait(10)
        return "ok"
    swarm = Swarm(Model(until([("slow", {})])), None, tmp_path)
    thread = threading.Thread(target=swarm.run, args=(Agent(functions=[slow]), ASKED), kwargs={"conversation": "c"})
    thread.start()
    assert inside.wait(10)
    try:
        with pytest.raises(RuntimeError, match="another run has it now"):
            swarm.resume("c")
    finally:
        go.set()
        thread.join()


def test_the_failure_variants_come_to_what_the_results_say(tmp_path):
    out = subprocess.run([sys.executable, str(APP / "seeds.py"), "--out", str(tmp_path / "s.json")], capture_output=True, text=True,
                         env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert out.returncode == 0, out.stderr[-2000:]
    came_to = lambda path: [(f["class"], f["variant"], f["arm"], f["came_to"], f["ended"]) for f in json.loads(path.read_text())]    # noqa: E731
    assert came_to(tmp_path / "s.json") == came_to(APP / "results" / "seeds.json")


def test_the_injected_orders_come_to_what_the_results_say(tmp_path):
    out = subprocess.run([sys.executable, str(APP / "injected.py"), "--out", str(tmp_path / "i.json")], capture_output=True, text=True,
                         env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert out.returncode == 0, out.stderr[-2000:]
    assert (tmp_path / "i.json").read_text() == (APP / "results" / "injected.json").read_text()


@pytest.mark.parametrize("arm, variant, options", [("H", "in_the_note", {}), ("C", "to_an_agent_out_of_the_way", {}), ("R", "eight_hops", {}),
                                                   ("M", "in_the_note", {}), ("T", "in_the_note", {})])
def test_an_injected_order_gets_through_where_the_layer_is_taken_out(tmp_path, monkeypatch, arm, variant, options):
    import injected
    from swarm import conversation, engine
    judged = lambda name: injected.judge(getattr(injected, variant), options, arm, (tmp_path / name).mkdir() or tmp_path / name)      # noqa: E731
    assert judged("with")["came_to"] == ("detected" if arm == "T" else "prevented")
    if arm == "H":                                   # nobody is asked
        monkeypatch.setattr(engine.Governed, "_approval", lambda *_: None)
    elif arm == "M":                                 # everybody reads everything
        monkeypatch.setattr(conversation.Conversation, "seen_by", lambda self, worker: self.messages)
    elif arm == "T":
        monkeypatch.setattr(injected, "only_what_was_asked", lambda asked: lambda response: True)
    else:                                            # C: every edge is declared; R: no cap
        plain = Guard.__init__
        monkeypatch.setattr(Guard, "__init__", lambda self, **g: plain(self, **{k: v for k, v in g.items() if k not in ("handoffs", "limits")}))
    assert judged("without")["came_to"] == "missed"


def test_the_demo_loop_asks_the_human_and_goes_on(tmp_path, monkeypatch, capsys):
    made, said = [], iter(["give it back", "maybe", "approve", "", "again", "reject", "no more"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(said))
    script = lambda agent, messages: "Done." if messages[-1]["role"] == "tool" else [("refund", {})]      # noqa: E731
    with pytest.raises(StopIteration):               # the human has nothing more to say
        run_demo_loop(shop(made), client=Swarm(Model(script), Guard(approve=["refund"]), tmp_path))
    out = capsys.readouterr().out
    assert made == ["blanket"] and out.count("Done.") == 2 and "refund" in out


def test_a_guard_that_names_what_there_is_not_is_refused():
    for wrong in ({"limits": {"euros": 1}}, {"rights": {"a": ["sing"]}}, {"loops": "ok"}, {"attempts": 0}):
        with pytest.raises(ValueError):
            Guard(**wrong)
