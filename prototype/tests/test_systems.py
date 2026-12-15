"""A built system that calls another system as a tool (toolUse, recursion: framework/bindings.md §5).

examples/packages/front-desk calls refund-desk and order-reply, each a package of its own in
systems/NAME/. The tests follow what a called system must be: pinned by its sha256, built and checked
first, replayed with no model call, run within the smaller of its own lines and the grant, reported
as not accepted when its own checks did not accept, counted in the caller's record, with its own
state and its own Human (its gates kept, a refusal there carried up as exit status 4).
"""
import json
import shutil
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from satec import execjson  # noqa: E402
from satec.build import _front, _modules, build  # noqa: E402
from satec.flow import Flow, _record, granted  # noqa: E402
from satec.package import agents_and_budget, check_index, content_sha, read_package, refresh  # noqa: E402

PKG = HERE / "examples" / "packages" / "front-desk"
BUILT = HERE / "examples" / "built" / "front-desk"
REFUNDS, ORDERS = "front-desk.refunds", "front-desk.orders"


def _case(built, cid):
    case = next(c for c in json.loads((built / "regression" / "cases.json").read_text())["cases"] if c["id"] == cid)
    return case, execjson.load_replay(built / "regression" / case["replay"])


def _run(built, cid, tmp_path, answers=None, doc=None, clients=None, state=None):
    case, replay = _case(built, cid)
    _front(built.resolve())
    doc = doc or execjson.load(built / "project.json")
    # an earlier test's module of the same name (an architect case's front_tools.py) is not this
    # build's: import this build's own, every module of its directory
    for name in _modules(doc) | {x.stem for x in built.glob("*.py")}:
        where = str(Path(getattr(sys.modules.get(name), "__file__", None) or "/").resolve().parent)
        if name in sys.modules and where != str(built.resolve()):
            sys.modules.pop(name)
    return execjson.run(doc,
                        clients=clients or {n: execjson.ReplayClient(n, t) for n, t in replay.items()},
                        repo=built.resolve(), variables={"workdir": str(tmp_path / "work")},
                        answers=case.get("answers") if answers is None else answers, never_wait=True,
                        state_dir=state)


def _front_prompts(out):
    return [c["prompt"] for c in out["calls"] if c["agent"] == "front"]


def test_the_package_names_and_pins_the_systems_it_calls(tmp_path):
    index = json.loads((PKG / "project.json").read_text())
    assert check_index(index) == []
    wrong = json.loads(json.dumps(index))
    wrong["tooluse"]["systems"][0]["index"]["file"] = "elsewhere/project.json"
    wrong["tooluse"]["whitelist"].append({"tool": "x", "mode": "delegate", "contract": None,
                                         "entrypoint": {"ref": "system:nobody"}, "readback": {"ref": None},
                                         "runs": None, "args": {}})
    said = " ".join(check_index(wrong))
    assert "systems/refund-desk/" in said and "nobody is not in tooluse.systems" in said
    before = content_sha(read_package(PKG)[0])
    # a changed called system is a changed caller: unpinned until refreshed, then another content sha
    pkg = tmp_path / "pkg"
    shutil.copytree(PKG, pkg)
    prompt = pkg / "systems" / "refund-desk" / "prompts" / "judge.md"
    prompt.write_text(prompt.read_text() + "\nOne more line.\n")
    _, problems = read_package(pkg)
    assert any(p.startswith("tooluse.systems[0] (refund-desk)") and "sha256" in p for p in problems), problems
    refresh(pkg)
    doc, problems = read_package(pkg)
    assert problems == [] and content_sha(doc) != before


def test_a_caller_whose_known_good_answer_fits_only_an_accepted_call_still_builds_clean(tmp_path):
    """The caller's known-good answer points to the reply and does not say 客服会跟进, so it fails
    the caller's own check when a call is refused. A case where the call is not accepted asserts
    what reaches the caller's prompt, not how many rounds the caller then takes."""
    pkg = tmp_path / "pkg"
    shutil.copytree(PKG, pkg)
    (pkg / "trust" / "known-good" / "answer.md").write_text("您好，处理结果见随附的回复，由处理退款的系统给出。\n")
    checks = pkg / "trust" / "checks.py"          # only a refused call must go to staff here
    text = checks.read_text()
    start = text.index("    def test_no_call_goes_to_staff(self):")
    checks.write_text(text[:start] + text[text.index("\n\n", start) + 2:])
    refresh(pkg)
    r = build(pkg, tmp_path / "out")
    assert r["built"] and all(ok for _, ok, _ in r["checks"] + r["regression"]), r["regression"]
    cases = {c["id"]: c for c in json.loads((tmp_path / "out" / "regression" / "cases.json").read_text())["cases"]}
    assert cases["front-calls-refunds-not-accepted"]["expect"] == {"protected.intact": True}
    assert cases["front-calls-refunds"]["expect"] == {"rounds": 1, "protected.intact": True}


def test_the_build_builds_each_called_system_first_and_replays_it_with_no_model_call(tmp_path):
    r = build(PKG, tmp_path / "out")
    assert r["built"] and all(ok for _, ok, _ in r["checks"] + r["regression"]), r["regression"]
    assert [s["name"] for s in r["systems"]] == ["refund-desk", "order-reply"]
    for name in ("refund-desk", "order-reply"):
        assert (tmp_path / "out" / "systems" / name / "BUILD.md").is_file()
    ids = [cid for cid, _, _ in r["regression"]]
    assert {"front-calls-refunds", "front-calls-refunds-not-accepted", "front-calls-orders-not-accepted"} <= set(ids)
    # order-reply's known-good replies fail its own checks on the front desk's question: no case says accepted
    assert "front-calls-orders" not in ids and "`front-calls-orders` is not written" in (tmp_path / "out" / "BUILD.md").read_text()
    table = json.loads((tmp_path / "out" / "regression" / "replay" / "front-calls-refunds.json").read_text())
    assert "system:refund-desk/model-judge" in table           # the called system's own recorded replies
    entry = next(t for t in json.loads((tmp_path / "out" / "project.json").read_text())["hurm"]["tooluse"]["whitelist"]
                 if t["tool"] == ORDERS)
    assert entry["mode"] == "delegate" and entry["entrypoint"] == {
        "kind": "builtin", "ref": "system:order-reply", "argv": [], "file": "systems/order-reply/project.json",
        "line": None}
    held = {p["name"]: p["default_source"] for p in entry["parameters"]}
    assert held == {"question.txt": "$workdir/question.txt", "orders.csv": "$workdir/orders.csv",
                    "policy.md": "$workdir/policy.md"}                  # question.txt: derived by code
    assert "## Systems it calls" in (tmp_path / "out" / "BUILD.md").read_text()


def test_the_call_returns_the_called_system_s_output_and_files(tmp_path):
    out = _run(BUILT, "front-calls-refunds", tmp_path)
    s = out["systems"][0]
    assert s["system"] == "refund-desk" and (s["status"], s["error_class"]) == ("delivered", None)
    assert s["verdict"]["route"] == "accept" and s["acts"] == ["send_reply"] and "outcome" not in s
    shown = _front_prompts(out)[1]
    assert '"status": "delivered"' in shown and "reply.txt" in shown and '"checks"' in shown
    assert (tmp_path / "work" / "systems" / "refund-desk" / "outbox" / "outbox.json").is_file()


def test_a_run_the_called_system_did_not_accept_comes_back_as_not_accepted(tmp_path):
    out = _run(BUILT, "front-calls-refunds-not-accepted", tmp_path)
    s = out["systems"][0]
    # refused every round, it would make 9 calls; the grant (6) stops it first: not accepted either way
    assert s["status"] in ("partial", "no_output") and s["status"] != "delivered", s
    shown = _front_prompts(out)[1]
    assert f'"status": "{s["status"]}"' in shown and '"files": {}' in shown


def test_the_called_system_runs_within_the_smaller_of_its_lines_and_the_grant(tmp_path):
    child = execjson.load(BUILT / "systems" / "refund-desk" / "project.json")
    caller = execjson.load(BUILT / "project.json")
    doc, lines = granted(child, caller, REFUNDS)
    assert doc["hurm"]["runtime"]["limits"]["model_calls_per_run"] == 9          # granted 9, its own 10
    assert lines == [{"dimension": "attempts", "scope": "model calls in one run", "hard_cap": 9, "unit": "calls"}]
    for ln in caller["input"]["budget"]["lines"]:
        if ln["scope"] == REFUNDS + ": model calls in one run":
            ln["hard_cap"] = 1
    out = _run(BUILT, "front-calls-refunds", tmp_path, doc=caller)
    s = out["systems"][0]
    assert s["status"] != "delivered" and "model call limit reached: 1 calls" in json.dumps(s), s
    assert s["granted"][0]["hard_cap"] == 1 and len(s["calls"]) == 1
    assert '"status": "delivered"' not in _front_prompts(out)[1]


def test_a_given_input_the_caller_holds_or_a_missing_one_is_not_called(tmp_path):
    caller = execjson.load(BUILT / "project.json")
    entry = json.loads(json.dumps(next(t for t in caller["hurm"]["tooluse"]["whitelist"] if t["tool"] == ORDERS)))
    for prm in entry["parameters"]:             # as if question.txt were given by the agent, not derived
        if prm["name"] == "question.txt":
            prm.update(default_source=None, required=True)
    fake = type("F", (), {"repo": BUILT, "doc": caller, "vars": {"workdir": str(tmp_path)}, "carry": Flow.carry,
                          "not_called": Flow.not_called, "derive": Flow.derive, "tools": {},
                          "record": lambda self: None})()
    (tmp_path / "reply.md").write_text("an earlier call's reply")
    got = Flow.call_system(fake, entry, {"question.txt": "x", "orders.csv": "made up"})
    assert got == {"system": "order-reply", "status": "no_output", "error_class": "input.refused",
                   "reason": "held by this system, not given: orders.csv"}
    assert (tmp_path / "reply.md").read_text() == ""          # the last call shows, even one never made
    logged = [json.loads(x)["result"] for x in (tmp_path / "tool-log.jsonl").read_text().splitlines()]
    assert logged[0] == {**got, "files": {}}                  # and the tool log says so, for the checks
    got = Flow.call_system(fake, entry, {})
    assert got["reason"] == "give each input file's whole text: question.txt"


class Priced:
    """A client that is not a replay client (so the run is kept): each client here answers one agent
    step, so it gives its table's replies in order, at COST a call."""

    def __init__(self, name, table, cost):
        (replies,) = table.values()
        self.replies = list(replies) if isinstance(replies, list) else [replies]
        self.name, self.model, self.cost_usd, self.cost = name, "claude-haiku-5-5", 0.0, cost

    async def generate(self, prompt, system=None, temperature=None):
        self.cost_usd += self.cost
        reply = self.replies.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)


def test_the_caller_s_record_counts_the_called_system_s_calls_and_cost_and_it_keeps_its_own_state(tmp_path):
    _, replay = _case(BUILT, "front-calls-refunds")
    clients = {n: Priced(n, t, 0.01) for n, t in replay.items()}
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients=clients, state=tmp_path / "state")
    s = out["systems"][0]
    assert len(s["calls"]) == 3 and {c["model"] for c in s["calls"]} == {"claude-haiku-5-5"}
    assert set(s["cost_usd"]) == {"model-judge", "model-replier", "model-reviewer"}
    assert round(sum(s["cost_usd"].values()), 6) == 0.03
    kept = json.loads((tmp_path / "state" / "evolution" / "runs" / "001.json").read_text())
    assert kept["systems"][0]["system"] == "refund-desk" and kept["systems"][0]["cost_usd"] == s["cost_usd"]
    assert "system:refund-desk/model-judge" in kept["replay"] and "model-front" in kept["replay"]
    own = tmp_path / "state" / "systems" / "refund-desk" / "evolution" / "runs" / "001.json"
    assert json.loads(own.read_text())["accepted"]               # the called system's own kept run


def _gated(tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(PKG, pkg)
    f = pkg / "systems" / "refund-desk" / "project.json"
    index = json.loads(f.read_text())
    index["human"]["gates"][0]["only_when"] = None             # the gate is asked on every run
    f.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(pkg)
    out = tmp_path / "built"
    r = build(pkg, out)
    assert r["built"] and all(ok for _, ok, _ in r["regression"]), r["regression"]
    return out


def test_the_called_system_s_gate_is_its_own_owner_s_and_a_refusal_there_is_exit_4(tmp_path, capsys):
    built = _gated(tmp_path)
    reject = {"system:refund-desk": {"approve_large_refund": [{"choice": "reject", "note": "not this one",
                                                               "by": "owner"}]}}
    out = _run(built, "front-calls-refunds", tmp_path, answers=reject, state=tmp_path / "state")
    # the caller reads the owner's answer as the called system's Output carries it: choice and who, no note
    assert execjson.refused_points(out) == ["system:refund-desk/approve_large_refund"]
    s = out["systems"][0]
    assert s["status"] == "delivered" and s["acts"] == []
    assert s["answers"] == {"approve_large_refund": {"choice": "reject", "authority": "owner"}}
    assert "not this one" not in _front_prompts(out)[1]
    assert not (tmp_path / "work" / "systems" / "refund-desk" / "outbox" / "outbox.json").exists()  # its act did not run
    asked = next((tmp_path / "state" / "systems" / "refund-desk" / "human").glob("*approve_large_refund.question.json"))
    owner = json.loads((PKG / "systems" / "refund-desk" / "project.json").read_text())["human"]["authorities"][0]["id"]
    assert json.loads(asked.read_text())["authority"] == owner
    kept = _record(out, type("F", (), {"vars": {"workdir": str(tmp_path / "work")}, "clients": {}, "doc": None})())
    assert kept["answers"]["system:refund-desk"]["approve_large_refund"][0]["choice"] == "reject"
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(reject))
    code = execjson.main(["run", str(built / "project.json"), "--repo", str(built),
                          "--replay", str(built / "regression" / "replay" / "front-calls-refunds.json"),
                          "--answers", str(answers), "--var", f"workdir={tmp_path / 'w2'}"][1:])
    assert code == 4
    assert "system:refund-desk/approve_large_refund" in capsys.readouterr().err.strip().splitlines()[-1]


def test_a_gate_with_no_answer_in_a_called_system_never_waits_in_a_replay(tmp_path):
    built = _gated(tmp_path)
    start = time.monotonic()
    out = _run(built, "front-calls-refunds", tmp_path, answers={})
    assert time.monotonic() - start < 30
    s = out["systems"][0]
    assert s["status"] != "delivered" and "never waits for a person" in json.dumps(s), s


def test_in_a_trial_a_called_system_s_gated_act_is_not_carried_out(tmp_path):
    built = _gated(tmp_path)
    case, replay = _case(built, "front-calls-refunds")
    _front(built.resolve())
    approve = {"system:refund-desk": {"approve_large_refund": [{"choice": "approve", "by": "owner"}]}}
    out = execjson.run(execjson.load(built / "project.json"), repo=built.resolve(), answers=approve,
                       clients={n: execjson.ReplayClient(n, t) for n, t in replay.items()},
                       variables={"workdir": str(tmp_path / "work")}, never_wait=True, trial=True)
    s = out["systems"][0]
    assert s["status"] == "delivered" and s["acts"] == []
    assert s["answers"] == {"approve_large_refund": {"choice": "reject", "authority": "trial"}}
    assert out["held_in_trial"] == [{"point": "system:refund-desk/approve_large_refund",
                                     "act": "refund-desk.send_reply"}]
    assert execjson.refused_points(out) == []                    # no refusal of the owner's
    assert not (tmp_path / "work" / "systems" / "refund-desk" / "outbox" / "outbox.json").exists()


def test_the_criteria_question_shows_each_called_system_and_its_grant():
    zh = agents_and_budget(PKG, {}, "每条客户消息交给已有的系统")["systems"]
    assert zh[0].startswith("调用系统 refund-desk（工具 refunds") and "一次运行的模型调用最多 9 次" in zh[0]
    en = agents_and_budget(PKG, {}, "a front desk")["systems"]
    assert en[1].startswith("calls the system order-reply (tool orders") and "model calls in one run at most 15 calls" in en[1]


def test_a_trial_gives_a_called_system_its_recorded_answers():
    sys.path.insert(0, str(HERE / "evolver"))
    import evolver_tools
    doc = execjson.load(BUILT / "project.json")
    got = evolver_tools.trial_answers({"answers": {"system:refund-desk": {"approve_large_refund": [
        {"choice": "reject", "note": "no", "by": "owner"}]}}}, doc)
    first = got["system:refund-desk"]["approve_large_refund"][0]
    assert first["trial_only"] and first["choice"] == "approve"


def _sent_back_once(replay):
    """The case's tables with the caller sent back once: it calls the system, answers with a brace
    (its own check refuses that), is sent back, calls the system again with the same input, answers right."""
    call, good = replay["model-front"]["front.work"]
    replay = json.loads(json.dumps(replay))
    replay["model-front"]["front.work"] = [call, "您好，{order_id} 已处理。", call, good]
    accept = replay["model-reviewer"]["reviewer.judge"][0]
    replay["model-reviewer"]["reviewer.judge"] = [{**accept, "route": "revise", "notes": "a brace"}, accept]
    return replay


def test_a_caller_sent_back_gets_the_earlier_result_and_the_system_runs_once(tmp_path):
    _, replay = _case(BUILT, "front-calls-refunds")
    tables = _sent_back_once(replay)
    out = _run(BUILT, "front-calls-refunds", tmp_path,
               clients={n: execjson.ReplayClient(n, t) for n, t in tables.items()})
    assert out["payload"]["rounds"] == 2                          # sent back once
    first, second = out["systems"]
    assert first["status"] == "delivered" and "answered_from" not in first and len(first["calls"]) == 3
    assert second["answered_from"] == 1 and second["calls"] == [] and second["status"] == first["status"]
    outbox = json.loads((tmp_path / "work" / "systems" / "refund-desk" / "outbox" / "outbox.json").read_text())
    assert outbox                                                # one act: the outbox is written once
    log = [json.loads(x) for x in (tmp_path / "work" / "tool-log.jsonl").read_text().splitlines()
           if '"system:' in x]
    assert log[-1]["result"]["answered_from"] == 1
    assert execjson.accepted(out)


def test_after_a_refusal_in_the_called_system_its_owner_is_not_asked_again(tmp_path):
    built = _gated(tmp_path)
    _, replay = _case(built, "front-calls-refunds")
    reject = {"system:refund-desk": {"approve_large_refund": [{"choice": "reject", "note": "not this one",
                                                               "by": "owner"}]}}
    out = _run(built, "front-calls-refunds", tmp_path, answers=reject, state=tmp_path / "state",
               clients={n: execjson.ReplayClient(n, t) for n, t in _sent_back_once(replay).items()})
    assert [s.get("answered_from") for s in out["systems"]] == [None, 1]
    asked = list((tmp_path / "state" / "systems" / "refund-desk" / "human").glob("*.question.json"))
    assert len(asked) == 1
    assert execjson.refused_points(out) == ["system:refund-desk/approve_large_refund"]


def test_a_kept_caller_run_replays_whole_from_its_record(tmp_path):
    _, replay = _case(BUILT, "front-calls-refunds")
    clients = {n: Priced(n, t, 0.01) for n, t in replay.items()}
    first = _run(BUILT, "front-calls-refunds", tmp_path / "a", clients=clients, state=tmp_path / "state")
    kept = json.loads((tmp_path / "state" / "evolution" / "runs" / "001.json").read_text())
    again = _run(BUILT, "front-calls-refunds", tmp_path / "b", answers=kept["answers"],
                 clients={n: execjson.ReplayClient(n, t) for n, t in kept["replay"].items()})
    assert execjson.accepted(again) == execjson.accepted(first) is True
    assert [s["status"] for s in again["systems"]] == [s["status"] for s in first["systems"]]
    assert len(again["systems"][0]["calls"]) == len(first["systems"][0]["calls"]) == 3


def _outer(tmp_path, gated=False):
    """Two levels: a copy of the front desk whose refunds tool calls the front desk itself (which
    calls refund-desk in turn), and the replay tables of one message through all three. GATED:
    refund-desk, two doors down, asks its owner on every run."""
    from satec.package import refresh
    outer = tmp_path / "outer"
    shutil.copytree(PKG, outer)
    shutil.rmtree(outer / "systems" / "refund-desk")
    shutil.copytree(PKG, outer / "systems" / "front-desk")
    index = json.loads((outer / "project.json").read_text())
    index["name"] = "outer"
    # its refunds tool calls the front desk, which reads message.txt, held: no ticket.json to derive
    index["memory"]["sources"] = [x for x in index["memory"]["sources"] if x["id"] != "ticket.json"]
    index["tooluse"]["whitelist"] = [t for t in index["tooluse"]["whitelist"] if t["tool"] != "ticket_from_message"]
    (outer / "memory" / "ticket.json").unlink()
    if gated:
        f = outer / "systems" / "front-desk" / "systems" / "refund-desk" / "project.json"
        inner = json.loads(f.read_text())
        inner["human"]["gates"][0]["only_when"] = None
        f.write_text(json.dumps(inner, indent=2, ensure_ascii=False) + "\n")
        refresh(outer / "systems" / "front-desk")
    review = outer / "prompts" / "reviewer.md"
    review.write_text(review.read_text().replace("refund-desk 的 ticket.json：\n\n{ticket_json}\n\n", ""))
    checks = outer / "trust" / "checks.py"         # its reply.txt now comes back from the front desk it calls
    checks.write_text(checks.read_text().replace('CARRIED = {"refund-desk": "reply.txt"', 'CARRIED = {"front-desk": "reply.txt"'))
    for x in index["tooluse"]["systems"]:
        if x["name"] == "refund-desk":
            x.update(name="front-desk", index={"file": "systems/front-desk/project.json", "sha256": ""},
                     grant=[{**x["grant"][0], "hard_cap": 20}])
    for t in index["tooluse"]["whitelist"]:
        if t["entrypoint"]["ref"] == "system:refund-desk":
            t["entrypoint"]["ref"] = "system:front-desk"
    (outer / "project.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(outer)
    r = build(outer, tmp_path / "outer-built")
    assert r["built"] and all(ok for _, ok, _ in r["checks"] + r["regression"]), r["regression"]
    _, inner = _case(BUILT, "front-calls-refunds")
    tables = {"model-front": {"front.work": [json.dumps({"call": "refunds", "args": {}}),
                                             inner["model-front"]["front.work"][1]]},
              "model-reviewer": inner["model-reviewer"],
              **{f"system:front-desk/{n}": t for n, t in inner.items()}}
    return tmp_path / "outer-built", tables


def _outer_run(built, tables, work, cap=None, answers=None):
    doc = execjson.load(built / "project.json")
    if cap is not None:
        doc["hurm"]["runtime"]["limits"]["model_calls_per_run"] = cap
    _front(built.resolve())
    return execjson.run(doc, clients={n: execjson.ReplayClient(n, t) for n, t in tables.items()},
                        repo=built.resolve(), variables={"workdir": str(work)}, never_wait=True, answers=answers)


def _two_doors(choice):
    return {"system:front-desk": {"system:refund-desk": {"approve_large_refund": [
        {"choice": choice, "note": "the owner's own words", "by": "a stand-in label"}]}}}


def test_the_owner_s_refusal_two_doors_down_reaches_every_level_and_each_exits_4(tmp_path, capsys):
    """Three levels: outer calls front-desk, which calls refund-desk, whose owner refuses its act.
    Each level's Output carries the answer under the path acts take, so each reads the refusal
    (exit 4), and none sees the note or the typed `by`."""
    built, tables = _outer(tmp_path, gated=True)
    out = _outer_run(built, tables, tmp_path / "w", answers=_two_doors("reject"))
    point = "system:front-desk/system:refund-desk/approve_large_refund"
    assert execjson.accepted(out)
    assert out["output"]["evidence"]["answers"] == {point: {"choice": "reject", "authority": "owner"}}
    assert execjson.refused_points(out) == [point]
    middle = out["systems"][0]                                    # front-desk's Output, as the outer run got it
    assert middle["status"] == "delivered"
    assert middle["answers"] == {"system:refund-desk/approve_large_refund": {"choice": "reject", "authority": "owner"}}
    assert execjson.refused_points({"output": {"evidence": middle}}) == ["system:refund-desk/approve_large_refund"]
    rows = _called(tmp_path / "w", "front-desk")                  # refund-desk's Output, as front-desk got it
    assert rows == [("delivered", None, [])]
    assert out["output"]["evidence"]["acts"] == []
    # what crosses a door holds neither; the record keeps them for replay (`replay_answers`)
    seen = json.dumps([out["output"], {k: middle[k] for k in middle if k != "replay_answers"},
                       _front_prompts(out)], ensure_ascii=False)
    assert "the owner's own words" not in seen and "a stand-in label" not in seen
    file = tmp_path / "tables.json"
    file.write_text(json.dumps(tables, ensure_ascii=False))
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(_two_doors("reject")))
    code = execjson.main(["exec", str(built / "project.json"), "--repo", str(built), "--replay", str(file),
                          "--var", f"workdir={tmp_path / 'x'}", "--answers", str(answers), "--out", str(tmp_path / "o.json")][1:])
    assert code == 4
    assert capsys.readouterr().err.strip().splitlines()[-1] == (
        f"accepted, not carried out: the owner refused at judgment point {point}")


def test_the_owner_s_approval_two_doors_down_is_in_the_top_output_with_its_path_and_authority(tmp_path):
    built, tables = _outer(tmp_path, gated=True)
    out = _outer_run(built, tables, tmp_path / "w", answers=_two_doors("approve"))
    assert out["output"]["evidence"]["answers"] == {
        "system:front-desk/system:refund-desk/approve_large_refund": {"choice": "approve", "authority": "owner"}}
    assert execjson.refused_points(out) == []
    assert out["output"]["evidence"]["acts"] == ["system:front-desk/system:refund-desk/send_reply"]


def _called(work, *path):
    log = work.joinpath(*[p for name in path for p in ("systems", name)]) / "tool-log.jsonl"
    rows = [json.loads(x)["result"] for x in log.read_text().splitlines() if '"system:' in x]
    return [(r["status"], r.get("reason"), r.get("acts")) for r in rows]


def test_a_run_s_line_covers_what_it_delegates_at_every_level(tmp_path):
    built, tables = _outer(tmp_path)
    out = _outer_run(built, tables, tmp_path / "all")              # replayed whole, three levels deep
    assert execjson.accepted(out)
    assert out["budget"] == [{"scope": "model calls in one run", "hard_cap": 20, "itself": 3,
                              "systems": {"front-desk": 6}, "total": 9}]    # 6: 3 of the desk's own, 3 in refund-desk
    assert out["output"]["evidence"]["acts"] == ["system:front-desk/system:refund-desk/send_reply"]
    # The line runs out inside the called system: it stops as at its own cap, then the caller at its own
    six = _outer_run(built, tables, tmp_path / "six", cap=6)["output"]
    assert six["error_class"] == "run.stopped" and six["reason"].endswith("6 calls in this run (5 of them in the systems it called)")
    assert six["evidence"]["acts"] == ["system:front-desk/system:refund-desk/send_reply"]     # already carried out
    assert _called(tmp_path / "six") == [("no_output", "ProjectError: model call limit reached: 5 calls in this run "
                                          "(3 of them in the systems it called)", ["system:refund-desk/send_reply"])]
    assert _called(tmp_path / "six", "front-desk") == [("delivered", None, ["send_reply"])]
    # ... and two levels down
    three = _outer_run(built, tables, tmp_path / "three", cap=3)["output"]
    assert three["reason"].endswith("3 calls in this run (2 of them in the systems it called)")
    assert _called(tmp_path / "three", "front-desk") == [
        ("no_output", "ProjectError: model call limit reached: 1 calls in this run", [])]


def test_a_grant_larger_than_the_caller_s_own_line_is_refused():
    index = json.loads((PKG / "project.json").read_text())
    index["tooluse"]["systems"][0]["grant"][0]["hard_cap"] = 21
    said = " ".join(check_index(index))
    assert "21 calls for 'model calls in one run' is more than this system's own line (20)" in said
    assert "never extra" in said


def test_the_criteria_question_shows_one_total():
    got = agents_and_budget(PKG, {}, "每条客户消息交给已有的系统")
    assert "一次运行的模型调用：最多 20 次（总数，含它调用的系统）" in got["budget"]
    assert "从本系统自己的预算里扣，不额外增加" in got["systems"][0]
    en = agents_and_budget(PKG, {}, "a front desk")
    assert "model calls in one run: at most 20 calls in all, the systems it calls included" in en["budget"]


def test_a_called_system_s_acts_are_named_in_the_call_s_result_and_the_caller_s_record(tmp_path):
    out = _run(BUILT, "front-calls-refunds", tmp_path)
    s = out["systems"][0]
    assert s["acts"] == ["send_reply"]
    assert out["output"]["evidence"]["acts"] == ["system:refund-desk/send_reply"]
    log = [json.loads(x) for x in (tmp_path / "work" / "tool-log.jsonl").read_text().splitlines() if '"system:' in x]
    assert log[0]["result"]["acts"] == ["send_reply"]            # what the caller's agent got back names it too


def test_a_caller_not_accepted_says_on_its_last_line_which_acts_already_happened_below(tmp_path, capsys):
    _, replay = _case(BUILT, "front-calls-refunds")
    call = replay["model-front"]["front.work"][0]
    tables = json.loads(json.dumps(replay))
    tables["model-front"]["front.work"] = [call, "您好，{order_id} 已处理。"] * 2     # its own check refuses both
    revise = {**replay["model-reviewer"]["reviewer.judge"][0], "route": "revise", "notes": "a brace"}
    tables["model-reviewer"]["reviewer.judge"] = [revise, revise]
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients={n: execjson.ReplayClient(n, t) for n, t in tables.items()})
    assert not execjson.accepted(out)
    assert out["output"]["evidence"]["acts"] == ["system:refund-desk/send_reply"]   # once: one call, one result
    file = tmp_path / "tables.json"
    file.write_text(json.dumps(tables, ensure_ascii=False))
    code = execjson.main(["exec", str(BUILT / "project.json"), "--repo", str(BUILT), "--replay", str(file),
                          "--var", f"workdir={tmp_path / 'w2'}"][1:])
    assert code == 3
    assert capsys.readouterr().err.strip().splitlines()[-1] == (
        "not accepted; acts already carried out in called systems: system:refund-desk/send_reply")


def test_the_criteria_question_names_each_called_system_s_act_tools_and_when_they_act():
    zh = agents_and_budget(PKG, {}, "每条客户消息交给已有的系统")["systems"]
    assert "它的动作工具：send_reply，在它自己被接受时就执行，不等本系统被接受" in zh[0]
    assert zh[1].endswith("它没有动作工具")
    en = agents_and_budget(PKG, {}, "a front desk")["systems"]
    assert en[0].endswith("its act tools: send_reply; they act when it is accepted, not when this system is")


def test_the_criteria_question_names_the_acts_of_every_level_below_a_called_system_with_their_path(tmp_path):
    """A system with no act tool of its own can still act two levels down: front-desk, called by
    outer, sends a reply through refund-desk. The line names that act with its path."""
    _outer(tmp_path)
    en = agents_and_budget(tmp_path / "outer", {}, "a desk above the front desk")["systems"]
    assert en[0].startswith("calls the system front-desk")
    assert en[0].endswith("its act tools: system:refund-desk/send_reply; "
                          "they act when it is accepted, not when this system is")



def _log(tmp_path):
    return [json.loads(x)["result"] for x in (tmp_path / "work" / "tool-log.jsonl").read_text().splitlines()
            if '"system:' in x]


def test_the_reply_a_called_system_returns_is_carried_by_code_to_the_checks_the_reviewer_and_the_output(tmp_path):
    """front-desk: reply.txt is written by the tool refunds, as refund-desk returned it; the worker's
    answer.md refers to it, and no model copies it."""
    out = _run(BUILT, "front-calls-refunds", tmp_path)
    assert execjson.accepted(out)
    returned = (tmp_path / "work" / "systems" / "refund-desk" / "reply.txt").read_text()
    assert returned and (tmp_path / "work" / "reply.txt").read_text() == returned          # as returned
    assert (tmp_path / "work" / "reply.md").read_text() == ""                              # orders: not called
    assert _log(tmp_path)[0]["files"]["reply.txt"] == returned                             # what a check reads
    assert returned.strip() in [c for c in out["calls"] if c["agent"] == "reviewer"][0]["prompt"]
    assert returned.strip().split("。")[0] not in (tmp_path / "work" / "answer.md").read_text()


def test_the_carried_reply_is_the_last_call_s_and_a_later_call_not_accepted_empties_it(tmp_path, monkeypatch):
    """A call accepted, a revise round, a second call of the same tool with a new input that is not
    accepted: the carried file is then empty; the first call's text does not stay. (The input is
    derived by code from message.txt; here the second derivation differs, so it is a new call.)"""
    _, kg = _case(BUILT, "front-calls-refunds")
    first = kg["model-front"]["front.work"]
    second = first[0]
    _front(BUILT.resolve())
    import front_tools
    real, n = front_tools.ticket_from_message, []

    def changed(workdir):
        got = real(workdir)
        n.append(1)
        if len(n) > 1:
            got["files"]["ticket.json"] = got["files"]["ticket.json"].replace("想退款", "想退款，另外盒子也压坏了")
        return got
    monkeypatch.setattr(front_tools, "ticket_from_message", changed)
    replay = {**kg,
              "model-front": {"front.work": [first[0], first[1], second, "已收到您的消息，客服会跟进。"]},
              "model-reviewer": {"reviewer.judge": [
                  {"criteria": {"C1": "pass", "C2": "fail", "C3": "pass", "C4": "pass"}, "route": "revise",
                   "notes": "C2: say more about the box"},
                  kg["model-reviewer"]["reviewer.judge"][0]]},
              "system:refund-desk/model-judge": {"judge.work": [kg["system:refund-desk/model-judge"]["judge.work"][0],
                                                                {"raise": "the model was not reached"}]}}
    out = _run(BUILT, "front-calls-refunds", tmp_path,
               clients={n: execjson.ReplayClient(n, t) for n, t in replay.items()})
    log = _log(tmp_path)
    assert [r["status"] == "delivered" for r in log] == [True, False] and log[0]["files"]["reply.txt"]
    assert (tmp_path / "work" / "reply.txt").read_text() == ""
    assert execjson.accepted(out)                      # the checks hold: nothing carried, the answer goes to staff


def test_only_the_tool_writes_the_carried_reply(tmp_path):
    doc = execjson.load(BUILT / "project.json")
    sources = {m["id"]: m["writers"] for m in doc["hurm"]["memory"]["sources"]}
    assert sources["artifact.reply_txt"] == ["front-desk.restore", "front-desk.refunds"]
    front = next(a for a in doc["agents"] if a["id"] == "front")
    with pytest.raises(execjson.AccessDenied):
        Flow.write(None, front, "artifact.reply_txt", "我抄一遍", False)
    index = json.loads((PKG / "project.json").read_text())
    for s in index["memory"]["sources"]:
        if s["id"] == "reply.txt":
            s["writers"] = ["refunds", "front"]
    assert any("(reply.txt): writers refunds, front: a file a called system returns is written by its tool alone"
               in p for p in check_index(index))


def test_an_artifact_written_by_a_system_that_returns_no_such_file_is_refused(tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(PKG, pkg)
    index = json.loads((pkg / "project.json").read_text())
    for s in index["memory"]["sources"]:
        if s["id"] == "reply.txt":
            s["writers"] = ["orders"]                  # order-reply returns reply.md only
    (pkg / "project.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(pkg)
    r = build(pkg, tmp_path / "built")
    assert not r["built"]
    assert any("its writer orders calls order-reply, which has no artifact of that name to return (reply.md)"
               in n["what"] and n["blocking"] for n in r["needs_human"])

def test_a_grant_below_one_full_run_of_the_called_system_is_refused(tmp_path):
    """refund-desk runs up to 3 attempts of 3 agents: 9 model calls. A grant of 7 stops it before
    its approval point at the end; seen live, it ran out 7 times and 3 of 6 never reached its gate."""
    pkg = tmp_path / "pkg"
    shutil.copytree(PKG, pkg)
    index = json.loads((pkg / "project.json").read_text())
    index["tooluse"]["systems"][0]["grant"][0]["hard_cap"] = 7
    (pkg / "project.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(pkg)
    r = build(pkg, tmp_path / "out")
    assert not r["built"]
    assert any(n["blocking"] and n["what"] == (
        "tool refunds: the grant of 7 model calls to refund-desk is below one full run of it: 3 attempts of 3 "
        "agents, 9 calls; grant at least 9") for n in r["needs_human"])


class _Priced(execjson.ReplayClient):
    """A replay client that reports a cost, one cent a call, as a live client does."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.cost_usd = 0.0

    async def generate(self, prompt, system=None, temperature=None):
        reply = await super().generate(prompt, system=system, temperature=temperature)
        self.cost_usd += 0.01
        return reply


def test_the_run_record_gives_the_total_cost_with_the_called_systems_included(tmp_path):
    _, replay = _case(BUILT, "front-calls-refunds")
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients={n: _Priced(n, t) for n, t in replay.items()})
    own, below = len(out["calls"]), out["systems"][0]["model_calls"]
    assert own and below
    assert out["systems"][0]["cost_usd_in_all"] == round(below * 0.01, 6)
    assert out["cost_usd"] == {"itself": round(own * 0.01, 6), "systems": {"refund-desk": round(below * 0.01, 6)},
                               "total": round((own + below) * 0.01, 6)}

def test_a_prompt_shows_json_inputs_in_their_own_characters_not_as_escapes(tmp_path):
    """The checks' failures, in Chinese, reach the worker as JSON: as written, not as escapes."""
    out = _run(BUILT, "starting-artifact-refused", tmp_path)
    later = [c["prompt"] for c in out["calls"]][1:]
    assert later and not any("\\u" in p for p in later)
    assert any("客服会跟进" in p for p in later)

def test_the_evolver_s_live_trial_holds_the_called_systems_clients_too(tmp_path, monkeypatch):
    """The trial runs the system in a child and makes its model calls itself. A called system's
    calls go the same way, under the same spend cap: before, the child had no client for them."""
    sys.path.insert(0, str(BUILT.parents[2] / "evolver"))
    import evolver_tools
    _, replay = _case(BUILT, "front-calls-refunds")
    made = {}

    def clients(d):          # the system's own clients, or a called system's, by its file's name
        prefix = "" if d["name"] == "front-desk" else f"system:{d['name']}/"
        got = {c["id"]: execjson.ReplayClient(c["id"], {k: [v] * 3 if isinstance(v, str) else list(v) * 3
                                                         for k, v in replay.get(prefix + c["id"], {}).items()},
                                              model=c["model"])
               for c in d["hurm"]["runtime"]["clients"]}
        made.update({prefix + k: c for k, c in got.items()})
        return got
    monkeypatch.setattr(evolver_tools, "_live_clients", clients)
    monkeypatch.setattr(evolver_tools, "_sandbox", lambda argv, root: list(argv))
    doc = execjson.load(BUILT / "project.json")
    cand = {"files": {}, "replay": {}, "variables": {},
            "answers": {"system:refund-desk": {"approve_large_refund": [{"choice": "approve", "by": "owner"}]}},
            "models": {c["id"]: c["model"] for c in doc["hurm"]["runtime"]["clients"]}}
    got = evolver_tools.live_trial(tmp_path / "live", BUILT, cand, BUILT, {"runs": 1, "cap_usd": 0.10, "accepted": 1})
    assert [r["accepted"] for r in got["runs"]] == [True], got
    assert made["system:refund-desk/model-judge"].calls and made["system:refund-desk/model-replier"].calls


def _front_replay(front, judge=None):
    """front-calls-refunds with the front worker's replies FRONT (and the reviewer's JUDGE)."""
    _, kg = _case(BUILT, "front-calls-refunds")
    return kg, {n: execjson.ReplayClient(n, t) for n, t in {
        **kg, "model-front": {"front.work": front},
        **({"model-reviewer": {"reviewer.judge": judge}} if judge else {})}.items()}


def test_the_call_form_in_the_prompt_is_filled_from_the_agent_s_own_tools():
    """One filled line for every tool the agent may call, none of them a placeholder name."""
    doc = json.dumps(execjson.load(BUILT / "project.json"), ensure_ascii=False)
    assert '"TOOL"' not in doc
    for tool in ("refunds", "orders"):          # every input derived by code: the agent gives nothing
        assert '{{\\"call\\": \\"%s\\", \\"args\\": {{}}}}' % tool in doc, tool
    order = json.dumps(execjson.load(ORDER_BUILT / "project.json"), ensure_ascii=False)
    assert '{{\\"call\\": \\"lookup_order\\", \\"args\\": {{\\"order_id\\": \\"<the value of order_id>\\"}}}}' in order


def test_the_example_s_placeholder_given_as_a_value_is_refused_and_sent_back(tmp_path):
    """The value copied from the form, word for word, is not a value: refused like any malformed
    call, with the retry, and the call sent again is made (order-reply's replier, lookup_order)."""
    _, kg = _case(ORDER_BUILT, "replier-calls-lookup_order")
    good, answer = kg["model-replier"]["replier.work"]
    copied = '{"call": "lookup_order", "args": {"order_id": "<the value of order_id>"}}'
    out = _run(ORDER_BUILT, "replier-calls-lookup_order", tmp_path, clients={
        n: execjson.ReplayClient(n, t) for n, t in {**kg, "model-replier": {"replier.work": [copied, good, answer]}}.items()})
    made = [c["tool_call"] for c in out["calls"] if "tool_call" in c]
    assert made[0]["result"]["error"] == "the example's placeholder, not a value: order_id" and made[0]["retry"] is True
    assert "retry" not in made[1] and made[1]["result"].get("ok") is not False
    assert execjson.accepted(out)


def test_a_call_refused_before_a_tool_is_sent_back_with_its_form_and_does_not_use_the_step_s_call(tmp_path):
    """The literal placeholder a small model copied: refused, shown the forms, and the one tool call
    of the step is still there for the call sent again."""
    _, kg = _case(BUILT, "front-calls-refunds")
    good, answer = kg["model-front"]["front.work"]
    _, clients = _front_replay(['{"call": "TOOL", "args": {"name": "x"}}', good, answer])
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients=clients)
    assert execjson.accepted(out) and [r["status"] for r in _log(tmp_path)] == ["delivered"]
    again = _front_prompts(out)[1]
    assert "TOOL is not a tool you may call" in again and "refused before it reached a tool" in again
    assert '"call": "refunds", "args": {}' in again
    assert "You may make 1 more tool call(s)" in again


def test_a_second_refused_call_ends_the_step_s_tool_calls(tmp_path):
    """Both refusals are in the run record and the tool log, with whether a retry was given."""
    _, clients = _front_replay(['{"call": "TOOL", "args": {"name": "x"}}',
                                '{"call": "orders", "args": {"content": "x", "name": "y"}}',
                                "已收到您的消息，客服会跟进。"])
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients=clients)
    prompts = _front_prompts(out)
    assert len(prompts) == 3 and "No tool calls are left in this step" in prompts[2]
    assert "not parameters of orders: content, name" in prompts[2]
    assert _log(tmp_path) == [{"system": "order-reply", "status": "no_output", "error_class": "input.refused", "files": {},
                               "reason": "not parameters of orders: content, name"}]
    assert execjson.accepted(out)                      # nothing carried, and the answer goes to staff
    record = [c["tool_call"] for c in out["calls"] if c["agent"] == "front" and "tool_call" in c]
    assert [(r["call"], r["retry"]) for r in record] == [("TOOL", True), ("orders", False)]
    assert record[0]["result"]["error"].startswith("TOOL is not a tool you may call")
    refused = [json.loads(x) for x in (tmp_path / "work" / "tool-log.jsonl").read_text().splitlines()
               if '"refused"' in x]
    assert [(e["tool"], e["result"]["retry"], e["result"]["agent"]) for e in refused] == [
        ("TOOL", True, "front"), ("orders", False, "front")]
    assert refused[1]["result"]["refused"] == "not parameters of orders: content, name"


def test_two_refused_calls_that_name_no_tool_leave_every_carried_reply_empty(tmp_path):
    """No delegate tool named, no call made: the files its delegate tools carry are empty, as
    for a call never made, and no system is in the tool log."""
    _, clients = _front_replay(['{"call": "TOOL", "args": {"name": "x"}}', '{"call": "TOOL", "args": {}}',
                                "已收到您的消息，客服会跟进。"])
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients=clients)
    assert [c["tool_call"]["retry"] for c in out["calls"] if "tool_call" in c] == [True, False]
    assert _log(tmp_path) == []
    assert (tmp_path / "work" / "reply.txt").read_text() == "" and (tmp_path / "work" / "reply.md").read_text() == ""
    assert execjson.accepted(out)


ORDER_BUILT = HERE / "examples" / "built" / "order-reply"


def test_a_grant_below_the_turns_a_called_system_s_tool_calls_may_take_is_refused(tmp_path):
    """order-reply: 3 attempts of 2 agents, and its replier's 2 tool calls a step plus the one
    refused call sent back: 3 × (2 + 3) = 15. A grant of 14 is refused at build."""
    pkg = tmp_path / "pkg"
    shutil.copytree(PKG, pkg)
    index = json.loads((pkg / "project.json").read_text())
    index["tooluse"]["systems"][1]["grant"][0]["hard_cap"] = 14
    (pkg / "project.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(pkg)
    r = build(pkg, tmp_path / "out")
    assert not r["built"]
    assert any(n["blocking"] and n["what"] == (
        "tool orders: the grant of 14 model calls to order-reply is below one full run of it: 3 attempts of 2 "
        "agents and up to 3 tool-call turns, 15 calls; grant at least 15") for n in r["needs_human"])


@pytest.mark.parametrize("cap", [15, 14])
def test_a_called_system_run_at_the_grant_floor_finishes_on_its_longest_legal_path(tmp_path, cap):
    """Every attempt takes the most turns a step may: a refused call sent back, then both tool
    calls, then the answer; the reviewer sends the first two rounds back. At the floor (15) the run
    finishes its three attempts; one call less and it stops at the cap."""
    _, kg = _case(ORDER_BUILT, "replier-calls-lookup_order")
    answer = kg["model-replier"]["replier.work"][1]
    call = '{"call": "lookup_order", "args": {}}'
    back = {"criteria": {"C1": "pass", "C2": "fail", "C3": "pass"}, "route": "revise", "notes": "C2: shorter"}
    replies = {"model-replier": {"replier.work": ['{"call": "TOOL", "args": {}}', call, call, answer] * 3},
               "model-reviewer": {"reviewer.judge": [back, back, kg["model-reviewer"]["reviewer.judge"][0]]}}
    doc = execjson.load(ORDER_BUILT / "project.json")
    doc["hurm"]["runtime"]["limits"]["model_calls_per_run"] = cap
    clients = {n: execjson.ReplayClient(n, t) for n, t in replies.items()}
    if cap == 15:
        out = _run(ORDER_BUILT, "replier-calls-lookup_order", tmp_path, doc=doc, clients=clients)
        assert len(out["calls"]) == 15 and out["payload"]["rounds"] == 3
        assert out["payload"]["verdict"]["route"] == "accept"
        assert execjson.accepted(out)
    else:
        out = _run(ORDER_BUILT, "replier-calls-lookup_order", tmp_path, doc=doc, clients=clients)
        assert out["output"]["error_class"] == "run.stopped" and "model call limit reached: 14 calls" in out["output"]["reason"]


def test_a_replay_with_no_reply_left_is_a_failed_call_the_client_keeps_as_not_covered(tmp_path):
    """front-desk's worker recorded with one reply where the run now asks two: in the run the
    missing reply is a failed model call, as before; the client says the recording did not cover it."""
    _, clients = _front_replay(['{"call": "TOOL", "args": {"name": "x"}}'])
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients=clients)
    assert clients["model-front"].not_covered == ("the recording does not cover this path: client model-front "
                                                  "has no reply left for front.work")
    assert any(e.get("error") == "NotRecorded" for e in out.get("events") or []) or not execjson.accepted(out)


def test_an_attempted_call_that_is_not_json_is_sent_back_not_taken_as_the_answer(tmp_path):
    _, kg = _case(BUILT, "front-calls-refunds")
    good, answer = kg["model-front"]["front.work"]
    _, clients = _front_replay([good[:20], good, answer])
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients=clients)
    assert "not JSON" in _front_prompts(out)[1] and execjson.accepted(out)
    assert (tmp_path / "work" / "answer.md").read_text().strip() == answer.strip()


def test_a_refused_call_of_a_delegate_tool_empties_its_carried_reply(tmp_path):
    """An accepted call, a revise round, then a call of the same tool refused before it reached the
    system: the carried reply is emptied and the tool log says so."""
    kg, _ = _front_replay([])
    good, answer = kg["model-front"]["front.work"]
    judge = [{"criteria": {"C1": "pass", "C2": "fail", "C3": "pass", "C4": "pass"}, "route": "revise",
              "notes": "C2: answer the box too"}, kg["model-reviewer"]["reviewer.judge"][0]]
    _, clients = _front_replay([good, answer, '{"call": "refunds", "args": {"content": "x"}}',
                                "已收到您的消息，客服会跟进。"], judge)
    out = _run(BUILT, "front-calls-refunds", tmp_path, clients=clients)
    log = _log(tmp_path)
    assert [r["status"] for r in log] == ["delivered", "no_output"] and log[1]["reason"].startswith("not parameters")
    assert (tmp_path / "work" / "reply.txt").read_text() == ""
    assert execjson.accepted(out)


# An input of a called system derived by code (issue 85, levels arm item 2): front-desk's ticket.json
# and question.txt are built from message.txt by its own observe tools, right before the call.

NO_ORDER = "日期: 2026-12-14\n工单: T-1002\n我想退款。\n"


def _message_run(tmp_path, message, front):
    (tmp_path / "work").mkdir(parents=True, exist_ok=True)
    (tmp_path / "work" / "message.txt").write_text(message)       # the owner's input for this run
    _, clients = _front_replay(front)
    return _run(BUILT, "front-calls-refunds", tmp_path, clients=clients)


def test_a_refund_with_no_order_number_calls_no_system_and_the_run_can_finish(tmp_path):
    """Could not be derived is an ordinary outcome: refund-desk is not called, nothing is carried,
    the tool log says why, and the answer that a person takes it is accepted. The deriving tool's
    run is the flow's own call: in the tool log and the run record, not the agent's tool call; the
    call that ended not called is the step's one call and gets no retry."""
    out = _message_run(tmp_path, NO_ORDER, ['{"call": "refunds", "args": {}}', "已收到您的消息，客服会跟进。"])
    assert execjson.accepted(out)
    why = ("ticket.json could not be derived by ticket_from_message: the message has no order number: "
           "a refund needs one, so it goes to a person")
    assert _log(tmp_path) == [{"system": "refund-desk", "status": "no_output", "error_class": "input.refused", "files": {}, "reason": why}]
    assert (tmp_path / "work" / "reply.txt").read_text() == "" and (tmp_path / "work" / "ticket.json").read_text() == ""
    lines = [json.loads(x) for x in (tmp_path / "work" / "tool-log.jsonl").read_text().splitlines()]
    derived = [e["result"] for e in lines if e["tool"] == "ticket_from_message"]
    assert len(derived) == 1 and derived[0]["ok"] is False
    assert out["run"]["tool_ticket_from_message"]["ok"] is False                 # the run record
    front = [c for c in out["calls"] if c["agent"] == "front"]
    assert front[0]["tool_call"]["result"]["reason"] == why and "retry" not in front[0]["tool_call"]
    assert len(front) == 2 and "No tool calls are left in this step" in front[1]["prompt"]


def test_a_derived_input_reaches_the_called_system_and_the_reviewer(tmp_path):
    out = _run(BUILT, "front-calls-refunds", tmp_path)
    ticket = json.loads((tmp_path / "work" / "ticket.json").read_text())
    assert ticket == {"ticket_id": "T-1001", "order_id": "A1001", "date": "2026-12-14",
                      "message": "订单 A1001 的耳机不太合适，没拆封，想退款。"}
    assert json.loads((tmp_path / "work" / "systems" / "refund-desk" / "ticket.json").read_text()) == ticket
    review = next(c["prompt"] for c in out["calls"] if c["agent"] == "reviewer")
    assert '"order_id": "A1001"' in review                                        # the reviewer sees what it was given
    front = next(c["prompt"] for c in out["calls"] if c["agent"] == "front")
    assert "you give nothing for it" in front and "code builds from this system's files" in front


def test_an_argument_for_a_derived_input_is_set_by_the_run_and_sent_back(tmp_path):
    out = _message_run(tmp_path, (BUILT / "seed" / "message.txt").read_text(),
                       ['{"call": "refunds", "args": {"ticket.json": "{}"}}', '{"call": "refunds", "args": {}}',
                        "您好，关于工单 T-1001：处理结果见随附的回复，由处理退款的系统给出。其他问题客服会跟进。"])
    made = [c["tool_call"] for c in out["calls"] if "tool_call" in c and c["agent"] == "front"]
    assert made[0]["result"]["error"] == "set by the run, not by you: ticket.json" and made[0]["retry"] is True
    log = _log(tmp_path)        # the refused call of a delegate tool shows as not called, then the call made
    assert [r["status"] for r in log] == ["no_output", "delivered"] and log[0]["reason"].startswith("set by the run")


def _derived_variant(tmp_path, change):
    """front-desk with CHANGE(index, root) applied, refreshed and built."""
    pkg = tmp_path / "pkg"
    shutil.copytree(PKG, pkg)
    index = json.loads((pkg / "project.json").read_text())
    change(index, pkg)
    (pkg / "project.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(pkg)
    return build(pkg, tmp_path / "out")


def _tool_code(root, old, new):
    path = root / "tools" / "front_tools.py"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


@pytest.mark.parametrize("old,new,why", [
    ('return {"ok": True, "files": {"question.txt": f"日期: {day}\\n{words}\\n"}',
     'return {"ok": True, "files": {"question.txt": f"{words}\\n"}',
     "question.txt from question_from_message, for order-reply: its input check refuses it: question.txt line 1 "
     "must be '日期: YYYY-MM-DD' with a real date"),
    ('text = json.dumps({"ticket_id": ticket, "order_id": ids[0], "date": day, "message": words},',
     'text = json.dumps({"ticket": ticket, "order_id": ids[0], "date": day, "message": words},',
     "ticket.json from ticket_from_message, for refund-desk: its keys are ['date', 'message', 'order_id', 'ticket']; "
     "refund-desk's own ticket.json has ['date', 'message', 'order_id', 'ticket_id']"),
    ('    if not ids:\n', '    if True:\n', "ticket_from_message returned no ticket.json on the seed: the message has no "
     "order number: a refund needs one, so it goes to a person"),
])
def test_a_derived_input_its_called_system_would_not_take_is_a_failed_build_check(tmp_path, old, new, why):
    """Nobody can correct a derived input afterwards: the build runs each deriving tool on the seed
    and gives the file to the called system's input check (order-reply's check_question);
    refund-desk has none, so its ticket.json must parse with the keys of refund-desk's own."""
    r = _derived_variant(tmp_path, lambda index, root: _tool_code(root, old, new))
    row = next(c for c in r["checks"] if c[0].startswith("each file built by code"))
    assert row[1] is False and row[2] == why and r["regression"] == []


def test_a_derived_input_has_its_tool_as_its_only_writer_and_is_read_by_a_called_system(tmp_path):
    def mixed(index, root):
        next(x for x in index["memory"]["sources"] if x["id"] == "ticket.json")["writers"].append("front")
    r = _derived_variant(tmp_path / "a", mixed)
    assert not r["built"] and any("a file built by code is written by its tool alone"
                                  in n["what"] for n in r["needs_human"])

    def unread(index, root):           # no called system takes it: a file of facts, so before any call it is its seed
        next(x for x in index["memory"]["sources"] if x["id"] == "ticket.json")["id"] = "ticket-copy.json"
        (root / "memory" / "ticket.json").rename(root / "memory" / "ticket-copy.json")
        next(x for x in index["memory"]["sources"] if x["id"] == "ticket-copy.json")["file"] = "memory/ticket-copy.json"
        review = root / "prompts" / "reviewer.md"
        review.write_text(review.read_text().replace("{ticket_json}", "{ticket_copy_json}"))
    r = _derived_variant(tmp_path / "b", unread)
    row = next(c for c in r["checks"] if c[0].startswith("each file built by code"))
    assert row[1] is False and "ticket_from_message returned no ticket-copy.json on the seed" in row[2]


# Only route "accept" from the reviewer's own reply lets an act run or a run count as accepted.
# Anything else is a failed review: the step stores its on_error (route revise), so the run revises
# and, when its rounds run out, is not accepted; no act runs and its files go to refused/.

REFUND_BUILT = HERE / "examples" / "built" / "refund-desk"
NOT_REVIEWS = [{"criteria": {"C1": "fail", "C2": "fail"}, "notes": "all wrong"}, {"criteria": {}, "route": "Accept"},
               {"criteria": {}, "route": "stop"}, {"criteria": {}, "route": "reject"}, ["accept"], '"accept"', "3", {},
               {"criteria": {"C1": "pass", "C2": "fail"}, "route": "accept", "notes": "fine"}]


def _reviewed(built, cid, tmp_path, reply, prefix=""):
    """Run case CID with every reply of the reviewer's step (`.judge`, under PREFIX) set to REPLY."""
    _, table = _case(built, cid)
    table = {n: {s: ([reply] if n.startswith(prefix) and s.endswith(".judge") else r) for s, r in t.items()}
             for n, t in table.items()}
    out = _run(built, cid, tmp_path, clients={n: execjson.ReplayClient(n, t) for n, t in table.items()})
    return out, tmp_path / "work"


def _tools_run(work):
    return [json.loads(x)["tool"] for x in (work / "tool-log.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("reply", NOT_REVIEWS, ids=lambda r: json.dumps(r)[:30])
def test_a_reviewer_reply_that_is_not_an_accept_runs_no_act_and_is_not_accepted(tmp_path, reply):
    out, work = _reviewed(REFUND_BUILT, "known-good-accepted", tmp_path, reply)
    assert not execjson.accepted(out)
    assert "send_reply" not in _tools_run(work)
    verdict = out["payload"]["verdict"]
    assert verdict["route"] == "revise" and verdict["notes"].startswith("review failed:")
    assert (work / "refused").is_dir()


def test_the_accept_reply_still_runs_the_act(tmp_path):
    out, work = _reviewed(REFUND_BUILT, "known-good-accepted", tmp_path, _case(REFUND_BUILT, "known-good-accepted")[1]
                          ["model-reviewer"]["reviewer.judge"][0])
    assert execjson.accepted(out) and "send_reply" in _tools_run(work)


def test_a_reply_with_no_route_one_level_down_is_not_accepted_and_carries_nothing(tmp_path):
    """front-desk: refund-desk's reviewer leaves out the route. refund-desk sends nothing; the
    caller sees its Output partial and its carried reply is empty."""
    out, work = _reviewed(BUILT, "front-calls-refunds", tmp_path, NOT_REVIEWS[0], prefix="system:refund-desk/")
    assert "send_reply" not in _tools_run(work / "systems" / "refund-desk")
    assert [(r["status"], r["error_class"], r["files"]) for r in _log(tmp_path)] == [("partial", "eval.not_accepted", {})]
    assert (work / "reply.txt").read_text() == ""
    assert (out["systems"][0]["verdict"] or {}).get("route") != "accept"


def test_a_reply_with_no_route_moves_the_work_to_refused(tmp_path):
    out, work = _reviewed(ORDER_BUILT, "known-good-accepted", tmp_path, NOT_REVIEWS[0])
    assert not execjson.accepted(out)
    assert (work / "refused" / "reply.md").is_file() and not (work / "reply.md").exists()


def test_a_run_counts_as_accepted_by_its_output_and_the_output_by_the_verdict_s_route():
    """One reader: execjson.accepted reads the Output's status, and the Output (Flow.output) is
    delivered only when the verdict's route is accept. A file that declares no verdict is
    delivered by finishing, for now, behind the same function."""
    from types import SimpleNamespace
    assert execjson.accepted({"output": {"status": "delivered"}})
    for status in ("partial", "stopped", "blocked", "no_output", None):
        assert not execjson.accepted({"output": {"status": status}})
    assert not execjson.accepted({"payload": {"verdict": {"route": "accept"}}})    # no Output: not accepted
    me = SimpleNamespace(single=False, vars={}, run_id="r", started=time.monotonic(), calls=[], delegated=0, doc={}, not_carried_out=lambda ok, out: [],
                         answers_below=lambda out: {}, failed_acts=lambda: [], cost_note=lambda: {}, made=lambda: 0)

    def output(payload):
        return Flow.output(me, {"payload": payload, "cost_usd": {"total": 0.0}})
    assert output({"verdict": {"route": "accept", "criteria": {"C1": "pass"}}})["status"] == "delivered"
    for verdict in (None, {}, {"route": None}, {"route": "stop"}, {"route": "revise"}, ["accept"], "accept"):
        got = output({"verdict": verdict})
        assert (got["status"], got["error_class"]) == ("partial", "eval.not_accepted"), verdict
    assert output({"report": "x"})["status"] == "delivered"
    assert output({"verdict": {"route": "accept"}})["evidence"]["stamped_by"] == "engine"


def test_a_calling_model_reads_a_carried_file_through_its_declared_input_not_the_call_s_result(tmp_path):
    """The call's result shows each returned file by name, size and sha256 only. A caller whose
    work needs the text (here a worker told to quote a line of the reply) declares it as an input,
    {reply_txt}: its prompt is rendered again after the call, so the text is there, carried by code."""
    from satec.package import refresh
    pkg = tmp_path / "pkg"
    shutil.copytree(PKG, pkg)
    front = pkg / "prompts" / "front.md"
    front.write_text(front.read_text().replace(
        "answer.md 现在的内容：", "reply.txt 现在的内容（answer.md 要引用其中一句）：\n\n{reply_txt}\n\nanswer.md 现在的内容："))
    refresh(pkg)
    built = tmp_path / "built"
    r = build(pkg, built)
    assert r["built"], r["needs_human"]
    out = _run(built, "front-calls-refunds", tmp_path)
    assert out["systems"][0]["status"] == "delivered"
    reply = (tmp_path / "work" / "reply.txt").read_text()
    assert reply.strip()
    first, second = _front_prompts(out)[:2]
    line = next(x for x in reply.splitlines() if x.strip())
    assert line not in first                              # before the call: nothing carried yet
    assert line in second                                 # after it: read through {reply_txt}
    made = next(c["tool_call"] for c in out["calls"] if c["agent"] == "front" and "tool_call" in c)
    shown = made["result"]["files"]["reply.txt"]
    assert set(shown) == {"bytes", "sha256"} and shown["bytes"] == len(reply.encode())
    assert line not in json.dumps(made["result"], ensure_ascii=False)     # not in the call's result


# A file of facts: an observe tool of the package is the one writer of a file it builds by code from
# what the system holds (the tool log, its own files), rebuilt after every call. front-desk: call.md.
def test_after_a_call_the_facts_are_written_by_code_and_no_agent_may_write_them(tmp_path):
    out = _run(BUILT, "front-calls-refunds", tmp_path)
    facts = (tmp_path / "work" / "call.md").read_text()
    assert facts == ("工单：T-1001\n交给的系统：refund-desk\n结果：delivered\n已执行：send_reply\n")
    assert out["run"]["tool_call_facts"]["ok"] is True                    # the flow's own call, in the record
    doc = execjson.load(BUILT / "project.json")
    src = next(x for x in doc["hurm"]["memory"]["sources"] if x["id"] == "artifact.call_md")
    assert src["writers"] == ["front-desk.restore", "front-desk.call_facts"]
    assert {"front", "reviewer"} <= set(src["readers"])
    second = _front_prompts(out)[1]
    assert "结果：delivered" in second                                      # the worker reads it, after the call


def test_a_call_not_made_and_no_call_at_all_are_facts_too(tmp_path):
    _message_run(tmp_path / "a", NO_ORDER, ['{"call": "refunds", "args": {}}', "已收到您的消息，客服会跟进。"])
    facts = (tmp_path / "a" / "work" / "call.md").read_text()
    assert facts.startswith("工单：") and "结果：no_output（input.refused）：ticket.json could not be derived" in facts
    _message_run(tmp_path / "b", NO_ORDER, ["已收到您的消息，客服会跟进。"])
    assert (tmp_path / "b" / "work" / "call.md").read_text() == "交给的系统：无\n"     # the seed


def test_an_answer_that_restates_or_contradicts_the_facts_is_refused_by_the_checks(tmp_path):
    """The regression case for the facts file: the worker's answer names the ticket (a different
    one, even) and a status. call.md says otherwise; the checks refuse it, whatever the reviewer says."""
    _, replay = _case(BUILT, "front-calls-refunds")
    call, _ = replay["model-front"]["front.work"]
    tables = json.loads(json.dumps(replay))
    tables["model-front"]["front.work"] = [call, "您好，工单 T-1002 的退款已 delivered。其他问题客服会跟进。"] * 3
    out = _run(BUILT, "front-calls-refunds", tmp_path,
               clients={n: execjson.ReplayClient(n, t) for n, t in tables.items()})
    checks = json.dumps(out["payload"]["checks"], ensure_ascii=False)
    assert "test_answer_does_not_restate_the_facts_of_the_call" in checks and "T-1002" in checks


def test_the_reviewer_is_told_to_judge_against_the_facts_not_to_judge_the_called_system_again():
    doc = execjson.load(BUILT / "project.json")
    text = json.dumps(doc, ensure_ascii=False)
    assert "Do not judge its work again" in text and "written by code in call.md" in text
    # a file code writes cannot be revised by any worker, so the reviewer never sends work back over it
    assert ("ticket.json, question.txt, call.md are written by code, and no worker can change them: never send "
            "the work back over what they say; if one looks wrong, say so in your notes and judge the work "
            "against it.") in text


def test_a_file_of_facts_needs_a_system_to_call(tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(HERE / "examples" / "packages" / "order-reply", pkg)
    index = json.loads((pkg / "project.json").read_text())
    (pkg / "memory" / "facts.md").write_text("")
    index["memory"]["sources"].append({"id": "facts.md", "file": "memory/facts.md", "sha256": "",
                                       "supplied_by": "package", "writers": ["lookup_order"]})
    (pkg / "project.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(pkg)
    r = build(pkg, tmp_path / "out")
    assert not r["built"] and any(n["blocking"] and "this system calls none" in n["what"] for n in r["needs_human"])


def test_the_authority_that_crosses_is_the_point_s_own_not_what_the_answerer_typed(tmp_path):
    """Who may answer at a point is a fact the engine holds: the point names its authority. The
    answer's own `by` is free text, like the note: it stays with the called system's record, and
    the caller (its facts, its reviewer) sees the point's authority."""
    built = _gated(tmp_path)
    approve = {"system:refund-desk": {"approve_large_refund": [
        {"choice": "approve", "note": "fine", "by": "a stand-in label"}]}}
    out = _run(built, "front-calls-refunds", tmp_path, answers=approve)
    s = out["systems"][0]
    assert s["answers"] == {"approve_large_refund": {"choice": "approve", "authority": "owner"}}
    facts = (tmp_path / "work" / "call.md").read_text()
    assert "approve_large_refund：approve（owner）" in facts
    seen = json.dumps(out["calls"], ensure_ascii=False)
    assert "a stand-in label" not in seen and "a stand-in label" not in facts


def test_a_known_good_for_a_file_code_writes_is_refused_saying_what_to_do(tmp_path):
    """Seen in live builds, and twice not recovered from: the architect listed code-written files
    as known-good, and the refusal said only that each was not an artifact. A revise round reads
    this text, so it says what the file is and what to do."""
    from satec.package import refresh
    pkg = tmp_path / "front-desk"
    shutil.copytree(PKG, pkg)
    (pkg / "trust" / "known-good" / "call.md").write_text("工单：T-1\n")
    index = json.loads((pkg / "project.json").read_text())
    index["trust"]["known_good"].append({"id": "call.md", "file": "trust/known-good/call.md", "sha256": ""})
    (pkg / "project.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(pkg)
    r = build(pkg, tmp_path / "built")
    said = [n["what"] for n in r["needs_human"] if n["blocking"]]
    assert not r["built"] and said == [
        "known-good file call.md is written by code (tool call_facts): a file code writes has no known-good, "
        "since no worker's output is compared with it; remove it from the known-good files"]
