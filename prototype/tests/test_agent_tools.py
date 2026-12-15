"""Tools an agent calls by its own choice (docs/builder.md §2.1): toolUse inside a prompt step.

The storefront sale with "tools": ["margin_report"] on the pricer and a budget line "tool calls in
one agent step" of 2.
A reply {"call": ..., "args": ...} goes through the pricer's own interface; the result is in its
next prompt. Every model reply is recorded under the step's key and the tool results are computed
again on replay, so runs with calls replay offline, a refused one is kept as a candidate, and the
Evolver's trial (replayed and live) runs it."""
import json
import sys
from pathlib import Path

import pytest

from satec import execjson
from satec.build import _front, _modules, _put_back, _set_aside, build

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "evolver"))
import evolver_tools  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pkgtext import budget as set_budget, edit, put, text as package_text  # noqa: E402

STEP = "tool calls in one agent step"


def doc_text(tools=("margin_report",), calls=2, model_calls=None):
    """The storefront-sale package as text, the pricer with TOOLS and a budget line of CALLS per step."""
    def change(root, index):
        next(a for a in index["agents"] if a["id"] == "pricer")["tools"] = list(tools)
        set_budget(index, STEP, calls)
        if model_calls:
            set_budget(index, "model calls in one run", model_calls)
    return edit(package_text("storefront-sale"), change)


def built(tmp_path, text=None):
    put(text or doc_text(), tmp_path / "sale")
    r = build(tmp_path / "sale", tmp_path / "built")
    return r, tmp_path / "built"


def run(out, replies, workdir, clients=None):
    """A run of the built system on recorded replies (or on CLIENTS)."""
    names = _modules(execjson.load(out / "project.json"))
    aside, saved = _set_aside(names), list(sys.path)
    try:
        _front(out)
        return execjson.run(execjson.load(out / "project.json"), repo=out, variables={"workdir": str(workdir)},
                            clients=clients or {n: execjson.ReplayClient(n, t) for n, t in replies.items()})
    finally:
        _put_back(names, aside)
        sys.path[:] = saved


def known_good(out):
    return execjson.load_replay(out / "regression" / "replay" / "known-good-accepted.json")


def test_an_agent_with_tools_builds_and_its_call_case_passes(tmp_path):
    r, out = built(tmp_path)
    assert r["built"] and all(ok for _, ok, _ in r["regression"]), r["regression"]
    assert "pricer-calls-margin_report" in {cid for cid, _, _ in r["regression"]}
    doc = execjson.load(out / "project.json")
    pricer = next(a for a in doc["agents"] if a["id"] == "pricer")
    assert pricer["tools"] == ["storefront-sale.margin_report"]
    entry = next(t for t in doc["hurm"]["tooluse"]["whitelist"] if t["tool"] == "storefront-sale.margin_report")
    assert entry["callers"] == ["runtime", "pricer"] and entry["mode"] == "observe"
    assert {"dimension": "attempts", "scope": "tool calls in one agent step", "warning": None, "hard_cap": 2,
            "unit": "calls"} in doc["input"]["budget"]["lines"]
    text = doc["prompts"]["texts"]["pricer.work"]["text"]
    assert "margin_report:" in text and '{{"call": "margin_report", "args": {{' in text and '"TOOL"' not in text


@pytest.mark.parametrize("tools,calls,asks", [
    (["publish_sale"], 2, "is an act tool"),
    (["price_lookup"], 2, "not an observe tool or a called system of the package"),
    (["margin_report"], None, "tool calls in one agent step"),
])
def test_tools_the_builder_cannot_wire_are_a_blocking_question(tmp_path, tools, calls, asks):
    r, _ = built(tmp_path, doc_text(tools, calls))
    assert not r["built"]
    assert any(asks in n["what"] and n["blocking"] for n in r["needs_human"]), r["needs_human"]


def test_a_call_goes_through_the_interface_and_its_result_reaches_the_next_prompt(tmp_path):
    _, out = built(tmp_path)
    replies = known_good(out)
    good = replies["model-pricer"]["pricer.work"]
    replies["model-pricer"]["pricer.work"] = [json.dumps({"call": "margin_report", "args": {}}),
                                              json.dumps({"call": "publish_sale"}),
                                              json.dumps({"call": "margin_report", "args": {}}),
                                              json.dumps({"call": "margin_report", "args": {}}),
                                              good if isinstance(good, str) else good[0]]
    res = run(out, replies, tmp_path / "w")
    calls = [c for c in res["calls"] if c["agent"] == "pricer"]
    results = [c["tool_call"]["result"] for c in calls if "tool_call" in c]
    assert results[0]["summary"].startswith("below the margin floor")       # the tool ran on the seed
    assert "not a tool you may call" in results[1]["error"]                  # an act tool is not his
    assert results[1]["form"] == [{"call": "margin_report", "args": {"floor_pct": "<the value of floor_pct>"}}]
    # refused before a tool, it is not one of the step's calls: the next call still runs, and then
    # the per-step limit (2) is spent: the fourth reply is the answer, not a call
    assert results[2]["summary"].startswith("below the margin floor")
    assert len(results) == 3 and "tool_call" not in calls[3]
    assert "No tool calls are left" in calls[3]["prompt"]
    # the fourth reply, taken as the answer, fails the margin report, a criterion's own instrument:
    # the round is sent back whatever the reviewer says, and the fifth reply is the next round's answer
    assert len(calls) == 5 and "tool_call" not in calls[4]


def test_the_run_variable_is_the_run_s_not_the_model_s(tmp_path):
    _, out = built(tmp_path)
    replies = known_good(out)
    good = replies["model-pricer"]["pricer.work"]
    replies["model-pricer"]["pricer.work"] = [json.dumps({"call": "margin_report", "args": {"workdir": "/"}}),
                                              good if isinstance(good, str) else good[0]]
    res = run(out, replies, tmp_path / "w")
    first = next(c for c in res["calls"] if c["agent"] == "pricer")
    assert first["tool_call"]["result"] == {"error": "set by the run, not by you: workdir", "form": [
        {"call": "margin_report", "args": {"floor_pct": "<the value of floor_pct>"}}]}
    assert first["tool_call"]["retry"] is True
    assert execjson.accepted(res)


class Live:
    """Stands for a live client: replies in order, not a ReplayClient, so a refused run is kept."""

    def __init__(self, name, replies, model="live-stand-in"):
        self.name, self.model, self.replies = name, model, list(replies)

    async def generate(self, prompt, system=None, temperature=None):
        return self.replies.pop(0)

    def get_stats(self):
        return {"model": self.model}


def test_a_refused_run_with_tool_calls_is_kept_and_replays_the_same(tmp_path):
    from satec.flow import run as flow_run
    _, out = built(tmp_path, doc_text(model_calls=12))
    kg = known_good(out)
    good = {n: {k: (v if isinstance(v, str) else v[0]) for k, v in t.items()} for n, t in kg.items()}
    revise = json.dumps({"criteria": {"C1": "fail"}, "route": "revise", "notes": "C1: raise the floor"})
    call = json.dumps({"call": "margin_report", "args": {}})
    clients = {"model-pricer": Live("model-pricer", [call, good["model-pricer"]["pricer.work"]] * 3),
               "model-copywriter": Live("model-copywriter", [good["model-copywriter"]["copywriter.work"]] * 3),
               "model-reviewer": Live("model-reviewer", [revise] * 3)}
    names = _modules(execjson.load(out / "project.json"))
    aside, saved = _set_aside(names), list(sys.path)
    try:
        _front(out)
        res = flow_run(execjson.load(out / "project.json"), clients=clients, repo=out,
                       variables={"workdir": str(tmp_path / "w")}, state_dir=tmp_path / "state")
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    assert not execjson.accepted(res)
    cand = json.loads(next((tmp_path / "state" / "evolution" / "candidates").glob("*.json")).read_text())
    assert cand["replay"]["model-pricer"]["pricer.work"][0] == call
    accepted, calls, verdict, _ = evolver_tools._run_candidate(out, cand, tmp_path / "again")
    assert (accepted, calls, verdict["route"]) == (False, len(res["calls"]), "revise")


def test_the_evolver_s_live_trial_runs_a_system_with_tool_calls(tmp_path, monkeypatch):
    _, out = built(tmp_path)
    kg = known_good(out)
    tables = {n: {k: ([v] if isinstance(v, str) else list(v)) * 3 for k, v in t.items()} for n, t in kg.items()}
    call = json.dumps({"call": "margin_report", "args": {}})
    tables["model-pricer"]["pricer.work"] = [call, tables["model-pricer"]["pricer.work"][0]] * 3
    monkeypatch.setattr(evolver_tools, "_live_clients",
                        lambda doc: {c["id"]: execjson.ReplayClient(c["id"], tables[c["id"]], model=c["model"])
                                     for c in doc["hurm"]["runtime"]["clients"]})
    monkeypatch.setattr(evolver_tools, "_sandbox", lambda argv, root: list(argv))
    cand = {"files": {}, "replay": {}, "variables": {},
            "models": {c["id"]: c["model"] for c in execjson.load(out / "project.json")["hurm"]["runtime"]["clients"]}}
    got = evolver_tools.live_trial(tmp_path / "live", out, cand, out, {"runs": 3, "cap_usd": 0.10, "accepted": 3})
    assert got["gain"], got
    assert all(r["calls"] == 4 for r in got["runs"])          # pricer: a call and an answer; two more agents


def test_the_owner_sees_what_each_agent_may_call(tmp_path):
    sys.path.insert(0, str(HERE / "architect"))
    from architect_tools import _agent_tools
    _, out = built(tmp_path)
    got = _agent_tools(out)
    assert list(got) == ["pricer"] and got["pricer"]["at_most_per_step"] == 2
    assert got["pricer"]["may_call"][0]["tool"] == "margin_report"
    assert "floor_pct" in got["pricer"]["may_call"][0]["what"]


def test_a_recording_made_before_the_retry_that_the_retry_runs_past_needs_a_live_trial(tmp_path):
    """Recorded when a refused call used one of the step's two calls: the literal placeholder, a
    call, and a third reply taken as the answer because no calls were left. Now the refused call
    does not count, the third reply is a call, and the step asks for a fourth reply the recording
    does not have. The replay stops as not covered; the trial reads it as no gain shown on the
    recorded replies, which needs a live trial: no crash, and not a failed candidate."""
    _, out = built(tmp_path)
    kg = known_good(out)
    good = {n: {k: (v if isinstance(v, str) else v[0]) for k, v in t.items()} for n, t in kg.items()}
    call = json.dumps({"call": "margin_report", "args": {}})
    replay = {**{n: {k: [v] for k, v in t.items()} for n, t in good.items()},
              "model-pricer": {"pricer.work": ['{"call": "TOOL", "args": {"name": "value"}}', call, call]}}
    cand = {"files": {}, "variables": {}, "replay": replay,
            "models": {c["id"]: c["model"] for c in execjson.load(out / "project.json")["hurm"]["runtime"]["clients"]}}
    with pytest.raises(execjson.NotRecorded, match="has no reply left for pricer.work"):
        evolver_tools._run_candidate(out, cand, tmp_path / "again")
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(cand))
    brief = (tmp_path / "sale" / "prompts" / "pricer.md").read_text()
    meta = {"change": "say it in the brief", "why": "the cause is the brief", "expect": {"accepted": True},
            "live_trial": True}
    proposal = json.dumps(meta) + f"\n---\nFile: prompts/pricer.md\n```\n{brief}Prices are whole cents.\n```\n"
    got = evolver_tools._replay_part(tmp_path / "trial", tmp_path / "sale", proposal, path, out)
    assert got["failed"] == ["no gain on the candidate shown: the recording does not cover this path: client "
                             "model-pricer has no reply left for pricer.work; that needs a live trial"], got["failed"]
    assert got["needs_live_trial"] is True
