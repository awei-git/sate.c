"""A default the person accepted, checked by code at build (docs/architect.md §4): each question
whose default names a Budget number, a model or an effort says so in `sets`; the person takes a
default by answering `default` (or leaving it, or by the point's rule); at build, a package value
that differs from an accepted default, with no name for it in notes.md's "Departures", sends the
round back to the architect. `sets` is checked when the questions are written."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ARCH = HERE / "architect"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ARCH))

import architect_tools as A  # noqa: E402
from satec import execjson  # noqa: E402
from satec.evals import case_variables  # noqa: E402
from satec.flow import run  # noqa: E402

CASE = json.loads((ARCH / "cases" / "calls-two-systems.json").read_text())
# the recorded reply, its Answers line quoting this file's own question rather than the case's
REPLY = CASE["replay"]["model-architect"]["architect.write"].replace('("refund-desk 6 次，order-reply 8 次")',
                                                                    '("16 model calls")')
CALLS = {"budget": {"model calls in one run": 16}}           # the package has 20


def _q(sets, qid="q1"):
    return {"questions": [{"id": qid, "ask": "?", "why": "budget", "default": "16 model calls", "sets": sets}]}


def _said(answer):
    return {"choice": "answered", "answers": {"q1": answer}}


def _build(tmp_path, questions, details, reply=REPLY):
    return A.build_system(tmp_path / "w", reply, {"choice": "approve", "by": "owner"}, CASE["idea"],
                          case_variables(CASE)["systems"], questions=questions, details=details)


def _named(reply, text):
    """The reply with notes.md ending in a Departures section holding TEXT."""
    head = "File: notes.md\n"
    i = reply.index(head)
    fence = reply[i + len(head):].split("\n", 1)[0].rstrip("abcdefghijklmnopqrstuvwxyz")
    end = reply.index("\n" + fence + "\n", i + len(head) + len(fence))
    return reply[:end] + f"\n\n## Departures\n\n- {text}\n" + reply[end:]


def test_taking_a_default_is_a_stated_answer_compared_after_trimming():
    for answer in ("default", " Default. ", "`default`", "按你的默认。", "接受默认", "默认", "use the default", ""):
        assert A.accepted_sets(_q(CALLS), _said(answer)) == [("q1", CALLS)], answer
    for answer in ("default, but 20 calls", "20", "按你的默认，但是 20 次"):
        assert A.accepted_sets(_q(CALLS), _said(answer)) == [], answer          # the person's own words
    assert A.accepted_sets(_q(CALLS), {"choice": "rule", "timed_out": True}) == [("q1", CALLS)]
    assert A.accepted_sets(_q(CALLS), {"choice": "answered", "answers": {}}) == [("q1", CALLS)]   # left unanswered
    doc = execjson.load(ARCH / "project.json")
    ask = next(s for s in doc["flow"] if s["id"] == "ask-details")
    assert "answer `default` to take the default" in ask["args"]["answer"]   # in the question file the person reads


def test_sets_naming_what_the_form_does_not_know_is_refused_when_the_questions_are_written():
    assert A.check_questions(_q(CALLS)) == {"ok": True, "failed": []}
    assert A.check_questions({"questions": [{"id": "q1", "default": "no sets"}]})["ok"]
    got = A.check_questions(_q({"budget": {"model calls per run": 8},
                                "models": {"*": {"model": "claude-sonnet-4", "effort": "loud"}}}))
    assert not got["ok"]
    said = " ".join(got["failed"])
    assert "'model calls per run' is not a Budget scope" in said
    assert "model 'claude-sonnet-4' is not one of" in said and "effort 'loud' is not one of" in said


def test_an_accepted_budget_number_the_package_departs_from_sends_the_round_back_unless_named(tmp_path):
    got = _build(tmp_path, _q(CALLS), _said("按你的默认。"))
    assert not got["ok"]
    assert got["failed"] == ["departure not named: q1: the person accepted model calls in one run = 16; the "
                             "package has 20. " + got["failed"][0].split(". ", 1)[1]]
    assert 'name it in notes.md under "Departures"' in got["failed"][0]
    own = REPLY.replace('("16 model calls")', '("20 calls")')                    # its line quotes these words
    assert _build(tmp_path, _q(CALLS), _said("default, but 20 calls"), own)["ok"]  # not checked: own words
    assert _build(tmp_path, _q(CALLS), _said("default"),
                  _named(REPLY, "model calls in one run: 20, not 16; a revise round calls two systems"))["ok"]
    assert _build(tmp_path, _q({"budget": {"model calls in one run": 20}}), _said("default"))["ok"]


def test_an_accepted_model_is_compared_for_the_package_default_or_a_named_agent(tmp_path):
    sonnet = {"model": "claude-sonnet-5-5", "effort": "medium"}
    got = _build(tmp_path, _q({"models": {"*": sonnet}}), _said("default"))
    assert [x.split(". ")[0] for x in got["failed"]] == [
        "departure not named: q1: the person accepted model claude-sonnet-5-5 for every agent (the default); "
        "the package has claude-haiku-5-5",
        "departure not named: q1: the person accepted effort medium for every agent (the default); the package has low"]
    got = _build(tmp_path, _q({"models": {"worker": sonnet}}), _said("default"))   # an id the package does not have
    assert "agent 'worker', which the package does not have (agents: front, reviewer)" in got["failed"][0]
    got = _build(tmp_path, _q({"models": {"front": {"model": "claude-haiku-5-5"}}}), _said("default"))
    assert got["ok"]
    assert _build(tmp_path, _q({"models": {"reviewer": sonnet}}), _said("default"),
                  _named(REPLY, "reviewer: Haiku at low, not Sonnet; the review is two yes/no checks"))["ok"]


def _run(tmp_path, questions, writes):
    tables = json.loads(json.dumps(CASE["replay"]))
    tables["model-architect"]["architect.questions"] = questions
    tables["model-architect"]["architect.write"] = writes
    clients = {n: execjson.ReplayClient(n, r) for n, r in tables.items()}
    answers = {**CASE["answers"], "details": [_said("按你的默认。")] * 2}
    out = run(execjson.load(ARCH / "project.json"), clients=clients, repo=ARCH, state_dir=tmp_path / "state",
              answers=answers, never_wait=True,
              variables={**case_variables(CASE), "idea": CASE["idea"], "workdir": str(tmp_path / "work")})
    return out, clients["model-architect"]


def test_questions_that_name_an_unknown_scope_are_asked_again_before_the_person_sees_them(tmp_path):
    bad = _q({"budget": {"model calls per run": 20}})
    out, client = _run(tmp_path, [bad, _q({"budget": {"model calls in one run": 20}})], REPLY)
    assert execjson.accepted(out)
    keys = [x["key"] for x in client.calls]
    assert keys[:3] == ["architect.questions", "architect.questions", "architect.write"]
    assert "'model calls per run' is not a Budget scope" in client.calls[1]["prompt"]   # its feedback, the second time
    asked = sorted(p.name for p in (tmp_path / "state" / "human").glob("*details.question.json"))
    assert len(asked) == 1                                       # the person saw only the good questions


def test_a_departure_not_named_sends_the_write_round_back_and_a_named_one_passes(tmp_path):
    named = _named(REPLY, "model calls in one run: 20, not 16; a revise round calls two systems")
    out, client = _run(tmp_path, [_q(CALLS)], [REPLY, named])
    assert execjson.accepted(out)
    writes = [x for x in client.calls if x["key"] == "architect.write"]
    assert len(writes) == 2
    assert "departure not named: q1: the person accepted model calls in one run = 16" in writes[1]["prompt"]
