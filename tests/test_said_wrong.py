"""An answer the system accepted, and someone outside says is wrong.

Nothing inside the system saw a failure: its own checks passed. The word comes from outside, from
a person or from a judge the system does not carry, and it comes with what the answer should have
held. That is an error like any other: it is written down, handed to the one that fixes errors,
and a change is held to what the outside expects."""
import json

import pytest
import yaml
from conftest import build, recorded

import build_agent
import build_agentic_system
from hurm.runtime import mismatches
from records import PackageError

QUESTION = {"question": "How long does standard shipping take?"}
RIGHT = {"reply": "Standard shipping takes 3 to 5 business days (S1).", "section": "S1"}
LOOSE = {"reply": "Standard shipping takes about a week (S1).", "section": "S1"}
ASK = {"call": {"tool": "ask.writer", "args": dict(QUESTION)}}
READ = {"call": {"tool": "policy.read", "args": {"name": "policy"}}}
ACCEPT = {"artifact": {"verdict": "accept", "evidence": ["S1 covers standard shipping. The reply rests on it."]}}
WHY = "the policy says 3 to 5 business days; a week is not what it says"
EXPECT = {"artifact": {"reply": RIGHT["reply"]}}
RULE = "- Give a number of days exactly as the policy gives it."
VAGUE = "- Take care with numbers."
CASE = "wrong-lead-0001"
# The task again, as a case: the right reply is recorded only for a writer whose prompt holds the
# rule, and for a lead that was handed that reply. A change that does not bring the rule fixes nothing.
AGAIN = {CASE: {"lead": [ASK, {"when": "3 to 5 business days (S1)", "reply": {"artifact": RIGHT}}, {"artifact": LOOSE}],
                "writer": [READ, {"when": "exactly as the policy gives it", "reply": {"artifact": RIGHT}}, {"artifact": LOOSE}],
                "checker": [ACCEPT]}}


def test_expect_requires_each_list_part():
    actual = {"rows": [{"issue": 1, "advice": "ready"}, {"issue": 2}]}
    assert mismatches({"rows": {"has": [{"issue": 2}, {"issue": 1}]}}, actual) == []
    assert mismatches({"rows": {"has": [{"issue": 1}, {"issue": 3}]}}, actual) == [
        f"rows: expected an item holding {{'issue': 3}}, got {actual['rows']!r}"
    ]


def test_expect_forbids_any_list_part():
    actual = [{"issue": 1, "advice": "ready"}]
    assert mismatches({"has_no": [{"issue": 2}, {"advice": "blocked"}]}, actual) == []
    assert mismatches({"has": [{"issue": 1}], "has_no": [{"issue": 2}]}, actual) == []
    assert mismatches({"has": [{"issue": 1}], "has_no": [{"issue": 2}, {"issue": 1}]}, actual) == [
        f"output: expected no item holding {{'issue': 1}}, got {actual[0]!r}"
    ]


def test_expect_keeps_existing_object_list_and_scalar_comparisons():
    assert mismatches({"has": [1]}, {"has": [1], "extra": True}) == []
    assert mismatches({}, []) and mismatches({"has": [], "other": True}, [])
    assert mismatches({"has_no": "bad"}, [])
    assert mismatches({"has_no": []}, "not a list")
    assert mismatches({"has": [], "has_no": []}, []) == []
    assert mismatches([{"issue": 1}], [{"issue": 1, "advice": "ready"}])
    assert mismatches([1, 2], [1, 2]) == [] and mismatches([1, 2], [2, 1])
    assert mismatches("ready", "ready") == [] and mismatches("ready", "blocked")


def plain(entries):
    return [{k: v for k, v in e.items() if k != "at"} for e in entries]


def proposal(package, rule, **more):
    """What the tuner is recorded as proposing: the writer's prompt with one rule more."""
    prompt = yaml.safe_load((package / "agents" / "writer.yaml").read_text())["act"]["prompt"]
    keep = "- Keep the reply under 60 words.\n"
    assert prompt.count(keep) == 1
    return [{"call": {"tool": "prompt.read", "args": {"name": "writer"}}},
            {"artifact": {"source": "prompts", "name": "writer", "text": prompt.replace(keep, keep + rule + "\n"),
                          "reason": "The reply gave the time loosely; the prompt did not say to keep the policy's figure.", **more}}]


def desk(projects, tmp_path, tuner=None, human=None, times=1):
    """The answer desk gives a loose reply; its own checks and its checker accept it."""
    package = projects / "multi-agents"
    replies = {"lead": [ASK, {"artifact": LOOSE}] * times, "writer": [READ, {"artifact": LOOSE}] * times,
               "checker": [ACCEPT] * times, "tuner": tuner(package) if tuner else []}
    system = build(package, tmp_path / "s", replies=replies, answers=human or {},
                   recorded_replies={**recorded(package), **AGAIN})
    return package, system, system.run(dict(QUESTION))


def tuners(system) -> dict:
    """The record of the Evolver's one run."""
    path, = system.hurm.runtime.runs.glob("tuner-*.json")
    return json.loads(path.read_text())


def with_rule(package):
    return proposal(package, RULE)


def test_an_accepted_answer_said_wrong_from_outside_is_an_error(projects, tmp_path):
    """The run was accepted and delivered, and nothing was written down as wrong. Someone outside
    says what was wrong and what the answer should have held. That is an error: at the agent that
    answered, for the task it was given, with the task again as a case that asks for what the
    outside expects. The record of the run says what it said then."""
    package, system, out = desk(projects, tmp_path)
    runtime = system.hurm.runtime
    assert out.status == "accepted" and out.artifact == LOOSE and runtime.open_errors() == []
    error = system.wrong(out.run_id, WHY, expect=EXPECT)
    assert plain(runtime.open_errors()) == [error] == plain(runtime.logged("errors"))
    assert (error["agent"], error["run"], error["task"], error["status"]) == ("lead", out.run_id, out.task_id, "accepted")
    assert error["payload"] == QUESTION and error["artifact"] == LOOSE and error["detail"] == WHY
    assert error["tool_calls"] == ["ask.writer: ok", "ask.checker: ok"]   # what the run did, as for an error it saw itself
    said, = error["failed"]
    assert said["criterion"] == "outside" and said["observation"]["by"] == "human" and said["observation"]["why"] == WHY
    assert said["observation"]["does_not_hold"] == ["artifact.reply"]
    assert RIGHT["reply"] not in json.dumps({k: v for k, v in error.items() if k != "case"})   # where, and not what: what an
                                                                           # error says failed goes to whoever fixes it
    assert error["case"] == {"id": CASE, "payload": QUESTION, "to": "lead", "world": {}, "input": "saved",
                             "expect": {"status": "accepted", "artifact": {"reply": RIGHT["reply"]}}}   # the run's input, here empty
    assert json.loads((runtime.runs / f"{out.run_id}.json").read_text())["status"] == "accepted"
    assert CASE not in runtime.case_ids()            # a case joins the set with the change that passes it, not before


def test_it_is_handed_over_and_the_change_is_held_to_what_the_outside_expects(projects, tmp_path):
    """The error goes to the Evolver as any error does. The Evolver brings no case of its own: the
    task as the outside gave it is the one the change must fix. It fails as things stand and passes
    with the change, the candidate is promoted, and the human is asked."""
    package, system, out = desk(projects, tmp_path, tuner=with_rule)
    error = system.wrong(out.run_id, WHY, expect=EXPECT)
    tried = system.fix()
    assert [(t["error"], t["adopted"]) for t in tried] == [(error["id"], False)] and tried[0]["candidate"]
    question = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert question["evidence"]["must_fix"] == [CASE] and question["evidence"]["fixed"] == [CASE]
    assert question["evidence"]["regressions"] == [] and question["report"]["must_fix"] == {CASE: True}
    assert system.hurm.memory.versions("prompts")["writer"] == "v1"      # nothing in force changed: a human decides


def test_once_approved_the_task_stays_in_the_regression_set(projects, tmp_path):
    """Approved: the prompt is in force, the error is closed, and the task as the outside gave it
    is a regression case from now on."""
    package, system, out = desk(projects, tmp_path, tuner=with_rule)
    error = system.wrong(out.run_id, WHY, expect=EXPECT)
    system.fix()
    system.hurm.human.answers["adopt_or_rollback"] = [{"choice": "approve"}]
    settled = [t for t in system.fix() if t.get("settles")]
    assert [t["adopted"] for t in settled] == [True] and system.hurm.runtime.open_errors() == []
    assert RULE in system.hurm.memory.read("prompts", "writer")
    assert system.hurm.runtime.known_case(CASE) == error["case"] and CASE in system.hurm.runtime.case_ids()


def test_a_change_that_does_not_give_what_the_outside_expects_goes_nowhere(projects, tmp_path):
    """The Evolver proposes something else. The task still gets the loose reply: nothing is
    promoted, nobody is asked, and the error stays open."""
    package, system, out = desk(projects, tmp_path, tuner=lambda p: proposal(p, VAGUE))
    error = system.wrong(out.run_id, WHY, expect=EXPECT)
    tried = system.fix()
    assert [t["adopted"] for t in tried] == [False] and not tried[0].get("candidate")
    assert system.hurm.runtime.logged("promoted") == [] and list(system.hurm.human.dir.glob("*.question.json")) == []
    assert [e["id"] for e in system.hurm.runtime.open_errors()] == [error["id"]]


def test_a_case_the_evolver_brings_does_not_stand_in_for_what_the_outside_expects(projects, tmp_path):
    """The Evolver brings a case of its own, one its change passes, for a change that does not give
    what the outside expects. One task comes with a change, and here it is the outside's: the
    proposal is refused before anything is compared."""
    easy = {"id": "an-easier-question", "payload": dict(QUESTION), "expect": {"status": "accepted", "artifact": {"section": "S1"}},
            "replies": {"lead": [ASK, {"when": "Take care", "reply": {"artifact": LOOSE}}, {"blocker": "no reply came"}],
                        "writer": [READ, {"when": "Take care", "reply": {"artifact": LOOSE}}, {"blocker": "not covered"}],
                        "checker": [ACCEPT]}}
    package, system, out = desk(projects, tmp_path, tuner=lambda p: proposal(p, VAGUE, case=easy))
    system.wrong(out.run_id, WHY, expect=EXPECT)
    tried = system.fix()
    assert [t["adopted"] for t in tried] == [False] and system.hurm.runtime.logged("promoted") == []
    gate = next(c for c in tuners(system)["failed"] if c["criterion"] == "gain-over-baseline")
    assert "brings no case of its own" in gate["observation"]["problem"]


def test_what_the_outside_expects_must_not_hold_on_what_was_said(projects, tmp_path):
    """Said wrong, and what is expected is what the answer already holds: that says nothing a
    change could be held to. It is refused and nothing is written down."""
    package, system, out = desk(projects, tmp_path)
    with pytest.raises(PackageError, match="already holds"):
        system.wrong(out.run_id, WHY, expect={"artifact": {"section": "S1"}})
    assert system.hurm.runtime.logged("errors") == []


def test_what_was_said_wrong_is_said_once(projects, tmp_path):
    """The same run said wrong again is the error already written down, and no second one."""
    package, system, out = desk(projects, tmp_path)
    first = system.wrong(out.run_id, WHY, expect=EXPECT)
    assert system.wrong(out.run_id, "said again, in other words", expect=EXPECT) == first
    assert system.wrong(out.run_id, "and again, with only the reason") == first
    with pytest.raises(PackageError, match="said wrong already"):        # not taken silently, and not changed
        system.wrong(out.run_id, WHY, expect={"artifact": {"reply": "Standard shipping takes 4 days (S1)."}})
    assert plain(system.hurm.runtime.logged("errors")) == [first]


def test_what_is_expected_may_be_another_status(projects, tmp_path):
    """The outside may say the question should not have been answered at all."""
    package, system, out = desk(projects, tmp_path)
    error = system.wrong(out.run_id, "no section covers this", expect={"status": "blocked"})
    assert error["case"]["expect"] == {"status": "blocked"} and error["failed"][0]["observation"]["does_not_hold"] == ["status"]


def test_with_nothing_expected_it_is_an_error_with_no_case(projects, tmp_path):
    """Said wrong with only the reason. It is written down and handed over; there is no task to
    hold a change to, so a fix has to bring a case that shows it, as for any error from a run."""
    package, system, out = desk(projects, tmp_path, tuner=with_rule)
    error = system.wrong(out.run_id, WHY)
    assert "case" not in error and error["failed"] == [{"criterion": "outside", "observation": {"by": "human", "why": WHY}}]
    tried = system.fix()
    assert [t["adopted"] for t in tried] == [False] and "a fix brings a case that shows it" in json.dumps(tuners(system)["failed"])


def test_with_nothing_expected_a_case_the_evolver_brings_can_show_it(projects, tmp_path):
    """The other way to a fix when only the reason was given: the Evolver brings the case itself."""
    own = {"id": "shipping-in-days", "payload": dict(QUESTION), "expect": {"status": "accepted", **EXPECT}, "replies": AGAIN[CASE]}
    package, system, out = desk(projects, tmp_path, tuner=lambda p: proposal(p, RULE, case=own))
    error = system.wrong(out.run_id, WHY)
    tried = system.fix()
    assert [(t["error"], t["adopted"]) for t in tried] == [(error["id"], False)] and tried[0]["candidate"]
    question = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert question["evidence"]["must_fix"] == ["shipping-in-days"] == question["evidence"]["fixed"]


@pytest.mark.parametrize("which, says", [("no-such-run", "no run"), ("not-accepted", "only an accepted answer"),
                                         ("the-evolvers", "an Evolver"), ("no-task", "not on record"),
                                         ("an-agent-asked-by-another", "not on record"),
                                         ("no-reason", "what was wrong"), ("not-an-object", "an object")])
def test_what_cannot_be_said_wrong(projects, tmp_path, which, says):
    """Only an accepted answer to a task this system was given, with a reason. A run that failed is
    an error already; an Evolver's run is a try at a fix, and what came of it is written down as
    that; a task the state has no record of cannot be asked again, and the task one agent gave
    another inside the system is not on record: what is said wrong is what the system handed back."""
    package, system, out = desk(projects, tmp_path, tuner=lambda p: [{"blocker": "nothing in a prompt fixes this"}])
    runtime = system.hurm.runtime
    run_id, why, expect = out.run_id, WHY, EXPECT
    if which == "no-such-run":
        run_id = "lead-0099"
    elif which == "not-accepted":
        blocked = system.run({"question": "Do you match a competitor's price?"})
        assert blocked.status != "accepted"
        run_id = blocked.run_id
    elif which == "the-evolvers":
        system.wrong(out.run_id, WHY, expect=EXPECT)
        system.fix()
        run_id = tuners(system)["run_id"]             # had it been accepted, it would still not be an answer to a task
        assert tuners(system)["status"] == "blocked"
        (runtime.runs / f"{run_id}.json").write_text(json.dumps({**tuners(system), "status": "accepted"}))
    elif which == "no-task":
        (runtime.dir / "tasks.jsonl").unlink()
    elif which == "an-agent-asked-by-another":
        inner, = runtime.runs.glob("writer-*.json")
        run_id = json.loads(inner.read_text())["run_id"]
        assert json.loads(inner.read_text())["status"] == "accepted"
    elif which == "no-reason":
        why = "  "
    elif which == "not-an-object":
        expect = ["accepted"]
    before = runtime.logged("errors")
    with pytest.raises(PackageError, match=says):
        system.wrong(run_id, why, expect=expect)
    assert runtime.logged("errors") == before


def test_two_answers_said_wrong_are_each_handed_over(projects, tmp_path):
    """Two tasks answered wrong, each said so from outside. Neither waits for the other as "the
    same error": each has a task of its own that a change is held to."""
    package, system, out = desk(projects, tmp_path, times=2,
                                tuner=lambda p: [{"blocker": "nothing in a prompt fixes this"}] * 2)
    second = system.run(dict(QUESTION))
    assert second.status == "accepted" and second.run_id != out.run_id
    one, two = system.wrong(out.run_id, WHY, expect=EXPECT), system.wrong(second.run_id, WHY, expect=EXPECT)
    assert one["case"]["id"] != two["case"]["id"]
    tried = system.fix()
    assert [t["error"] for t in tried] == [one["id"], two["id"]] and not any(t.get("same_as") for t in tried)
    assert not any(f.get("same_as") for f in system.hurm.runtime.logged("fixes"))


def test_two_answers_said_wrong_with_nothing_expected_are_each_handed_over(projects, tmp_path):
    """The same question answered twice, each answer said wrong and nothing expected of either.
    They have no case to tell them apart, the same task and the same input: each is still handed
    over, since each is an answer somebody outside said was wrong."""
    package, system, out = desk(projects, tmp_path, times=2,
                                tuner=lambda p: [{"blocker": "nothing in a prompt fixes this"}] * 2)
    second = system.run(dict(QUESTION))
    assert second.status == "accepted" and second.run_id != out.run_id
    one, two = system.wrong(out.run_id, WHY), system.wrong(second.run_id, WHY)
    assert "case" not in one and "case" not in two
    tried = system.fix()
    assert [t["error"] for t in tried] == [one["id"], two["id"]] and not any(t.get("same_as") for t in tried)
    assert not any(f.get("same_as") for f in system.hurm.runtime.logged("fixes"))


def test_the_case_takes_an_id_nobody_holds(projects, tmp_path):
    """Run ids start again in every new state, and a case adopted earlier may hold the id."""
    package = projects / "multi-agents"
    held = yaml.safe_load((package / "cases.yaml").read_text())
    (package / "cases.yaml").write_text(yaml.safe_dump(held + [{"id": CASE, "payload": {"question": "Another one?"},
                                                              "expect": {"status": "blocked"}}], sort_keys=False))
    package, system, out = desk(projects, tmp_path)
    assert system.wrong(out.run_id, WHY, expect=EXPECT)["case"]["id"] == CASE + "-2"


def test_from_the_command_line(projects, tmp_path, capsys):
    """`--wrong RUN --why TEXT --expect JSON` writes the error down; `--errors` lists it."""
    package, system, out = desk(projects, tmp_path)
    argv = [str(package), "--state", str(tmp_path / "s")]
    main = lambda args: build_agent.main(build_agentic_system.build, args)          # noqa: E731
    assert main(argv + ["--wrong", out.run_id, "--why", WHY, "--expect", json.dumps(EXPECT)]) == 0
    assert f"e0001: {out.run_id} said wrong" in capsys.readouterr().out
    assert main(argv + ["--errors"]) == 0
    listed = capsys.readouterr().out
    assert "e0001 lead accepted" in listed and CASE in listed and WHY[:40] in listed
    assert main(argv + ["--wrong", "lead-0099", "--why", WHY]) == 3
    assert main(argv + ["--wrong", out.run_id]) == 3              # no reason given
    for not_json in ("{not json", ""):
        assert main(argv + ["--wrong", out.run_id, "--why", WHY, "--expect", not_json]) == 3
        assert "--expect is not JSON" in capsys.readouterr().err


def test_said_wrong_and_handed_over_in_one_command(projects, tmp_path, capsys):
    """`--wrong ... --fix`: the error is written down and then handed over. Here nobody fixes
    errors (`improve: {n: 1}`), and the command says so and exits 1: an error is open."""
    from conftest import run_case
    package = projects / "single-agent"
    system, out = run_case(package, tmp_path / "s", "charge-once")
    assert out.status == "accepted"
    code = build_agent.main(build_agentic_system.build, [str(package), "--state", str(tmp_path / "s"), "--wrong", out.run_id,
                                                          "--why", "charged the wrong card", "--fix"])
    said = capsys.readouterr().out
    assert code == 1 and "e0001" in said and "no Evolver here" in said and "1 errors open" in said
