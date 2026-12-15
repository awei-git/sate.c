"""A small project file, built into a system, runs the same as the system written by hand.

examples/dupcharge holds one system twice: handbuilt.py, written directly in Python, and
project.json, written from the template and run by the engine. Both get the same scripted
model replies. Everything a run leaves behind is compared: every model call (which client,
system prompt, prompt, temperature), every file in the working directory, the final record.

The second half changes the system by editing the project file only, and requires that the
result equals the hand-written system after the same change in its code.

These tests spend no tokens: the models are scripted. One test calls a real model. It runs only
with SATEC_LIVE=1, uses the model the project file names (the cheapest one) and at most the
number of calls the file allows.

    SATEC_UPDATE_EXPECTED=1 python -m pytest tests/test_dupcharge.py   # rewrite expected/*.json
"""
import asyncio
import copy
import hashlib
import inspect
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from satec import clients as model_clients
from satec import execjson
from satec.execjson import ProjectError, load, resolve, run

ROOT = Path(__file__).resolve().parents[2]
EX = ROOT / "prototype/examples/dupcharge"
PROJECT = EX / "project.json"
SCENARIOS = sorted(p.stem for p in (EX / "replay").glob("*.json"))
CHEAPEST = "claude-haiku-5-5"

sys.path[:0] = [str(ROOT / "tools"), str(EX)]
import dupcharge_tools  # noqa: E402
import handbuilt  # noqa: E402
import project_file  # noqa: E402


# --- one scripted model for both systems -----------------------------------------------------


class Overrun(BaseException):
    """A model was asked more often than the scenario has replies. Not an Exception, so neither
    system can take it for a failed call."""


class Scripted:
    def __init__(self, name, replies, journal):
        self.name, self.replies, self.journal = name, list(replies), journal

    async def generate(self, prompt, system=None, temperature=None):
        self.journal.append({"client": self.name, "system": system, "prompt": prompt, "temperature": temperature})
        if not self.replies:
            raise Overrun(self.name)
        reply = self.replies.pop(0)
        if isinstance(reply, dict) and set(reply) == {"raise"}:
            raise RuntimeError(reply["raise"])
        return reply if isinstance(reply, str) else json.dumps(reply)

    def get_stats(self):
        return {}


def replies(scenario):
    """client id -> its replies in order, from a replay file."""
    table = execjson.load_replay(EX / "replay" / f"{scenario}.json")
    assert all(len(steps) == 1 for steps in table.values()), "one step per client, so order alone decides"
    return {client: next(iter(steps.values())) for client, steps in table.items()}


def patch(name):
    return (EX / "replay/patches" / name).read_text()


ACCEPT = {"criteria": {"C1": "pass", "C2": "pass", "C3": "pass"}, "route": "accept", "notes": "Accepted."}


def left_behind(workdir, journal, result):
    files = {p.name: p.read_text() for p in sorted(Path(workdir).iterdir())}
    log = [json.loads(line) for line in files.pop(dupcharge_tools.LOG, "").splitlines()]
    return {"result": result, "calls": journal, "tool_log": log,
            "files": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files.items()}}


def from_file(doc, workdir, script):
    """Run the system the project file describes."""
    journal = []
    clients = {name: Scripted(name, answers, journal) for name, answers in script.items()}
    out = run(doc, clients=clients, variables={"workdir": str(workdir)}, repo=EX)
    if out["output"].get("error_class") == "run.stopped":      # a stop ends with an Output: its reason
        return left_behind(workdir, journal, {"stopped": out["output"]["reason"].split(": ", 1)[1]})
    assert [(c["client"], c["system"], c["prompt"], c["temperature"]) for c in out["calls"]] == \
           [(c["client"], c["system"], c["prompt"], c["temperature"]) for c in journal]
    return left_behind(workdir, journal, out["payload"])


def by_hand(workdir, script):
    """Run the system written by hand."""
    journal = []
    clients = {name: Scripted(name, answers, journal) for name, answers in script.items()}
    try:
        result = asyncio.run(handbuilt.run(str(workdir), clients))
    except handbuilt.Stopped as stop:
        result = {"stopped": str(stop)}
    return left_behind(workdir, journal, result)


def same(doc, tmp_path, script):
    """Both systems on the same script; fails on any difference; returns what they left."""
    built, hand = from_file(doc, tmp_path / "file-built", script), by_hand(tmp_path / "hand-built", script)
    assert built["calls"] == hand["calls"]
    assert built["tool_log"] == hand["tool_log"]
    assert built["files"] == hand["files"]
    assert built["result"] == hand["result"]
    return built


@pytest.fixture(scope="module")
def doc():
    return load(PROJECT)


# --- the file is a project file, and says what the code is -----------------------------------


def test_the_file_is_written_from_the_template(doc):
    assert project_file.conforms(project_file.template(), doc) == []
    assert execjson.check(doc) == []
    assert doc["source"]["generator"] is None, "this file is authored, not generated from code"


def test_the_tool_table_is_the_code(doc):
    for tool in doc["hurm"]["tooluse"]["whitelist"]:
        function = resolve(tool["entrypoint"]["ref"], EX)
        declared = [(p["name"], p["required"], p["default"]) for p in tool["parameters"]]
        actual = [(p.name, p.default is inspect.Parameter.empty,
                   None if p.default is inspect.Parameter.empty else p.default)
                  for p in inspect.signature(function).parameters.values()]
        assert declared == actual, tool["tool"]
        assert tool["entrypoint"]["line"] == inspect.getsourcelines(function)[1], tool["tool"]
        assert (EX / tool["entrypoint"]["file"]).is_file()


def test_the_budget_lines_say_what_the_run_enforces(doc):
    """input.budget is the statement; the run reads lifecycle, limits and the flow's arguments.
    In this file the two agree."""
    cap = {line["scope"]: line["hard_cap"] for line in doc["input"]["budget"]["lines"]}
    flow = {step["id"]: step for step in doc["flow"]}
    assert cap["fix attempts in one run"] == doc["lifecycle"]["revise_max"]
    assert cap["model calls in one run"] == doc["hurm"]["runtime"]["limits"]["model_calls_per_run"]
    assert cap["one check run or one replay"] == flow["checks"]["args"]["timeout_s"] == flow["replay"]["args"]["timeout_s"]
    assert cap["one model call"] == {c["timeout_s"] for c in doc["hurm"]["runtime"]["clients"]}.pop()


# --- built from the file, it runs the same as built by hand ----------------------------------


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_file_built_and_hand_built_leave_the_same_run(doc, tmp_path, scenario):
    same(doc, tmp_path, replies(scenario))


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_the_file_built_run_is_the_recorded_run(doc, tmp_path, scenario):
    """expected/<scenario>.json is what the hand-written system left. The file-built system has
    to leave exactly that."""
    record = EX / "expected" / f"{scenario}.json"
    if os.environ.get("SATEC_UPDATE_EXPECTED") == "1":
        hand = by_hand(tmp_path / "hand-built", replies(scenario))
        record.write_text(json.dumps(hand, indent=2, sort_keys=True) + "\n")
    assert from_file(doc, tmp_path / "file-built", replies(scenario)) == json.loads(record.read_text())


def test_the_scenarios_cover_the_paths_of_the_system(doc, tmp_path):
    def result(scenario):
        return from_file(doc, tmp_path / scenario, replies(scenario))

    first = result("first-time")
    assert first["result"]["rounds"] == 1 and first["result"]["verdict"]["route"] == "accept"
    assert first["result"]["checks"]["passed"] and first["result"]["replay"]["charges"] == 1

    second = result("second-attempt")                       # the reviewer's note reaches the next attempt
    assert second["result"]["rounds"] == 2
    assert "key the charge on the request id" in second["calls"][2]["prompt"]
    assert "a second purchase on one order was dropped" in second["calls"][2]["prompt"]

    never = result("never-fixed")                           # stops at the limit and says it failed
    assert never["result"]["rounds"] == 3 and never["result"]["verdict"]["route"] == "revise"
    assert not never["result"]["checks"]["passed"]
    assert [e["result"]["applied"] for e in never["tool_log"] if e["tool"] == "apply_patch"] == [True, False, True]

    failed = result("failed-call")                          # a failed model call is a round without a patch
    assert failed["tool_log"][1] == {"tool": "apply_patch", "result": {
        "applied": False, "reason": "empty reply", "sha256": failed["tool_log"][0]["result"]["files"]["charge.py"]}}
    assert failed["result"]["rounds"] == 2 and failed["result"]["verdict"]["route"] == "accept"

    prose = result("review-in-prose")                       # a review that is not JSON does not pass anything
    assert prose["result"]["rounds"] == 2
    assert "review failed" in prose["calls"][2]["prompt"]


def test_the_command_line_runs_the_file_to_the_same_record(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "satec", "exec", str(PROJECT), "--repo", str(EX),
         "--replay", str(EX / "replay/second-attempt.json"), "--var", f"workdir={tmp_path / 'run'}"],
        cwd=ROOT / "prototype", capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    record = json.loads((EX / "expected/second-attempt.json").read_text())
    assert json.loads(done.stdout)["payload"] == record["result"]
    left = left_behind(tmp_path / "run", record["calls"], record["result"])
    assert left["files"] == record["files"] and left["tool_log"] == record["tool_log"]


# --- the system is updated by editing the project file, and nothing else ---------------------


def edited(tmp_path, change):
    """A copy of the project file with one edit, read back the way any project file is read."""
    doc = json.loads(PROJECT.read_text())
    change(doc)
    path = tmp_path / "project.json"
    path.write_text(json.dumps(doc, indent=2))
    assert project_file.conforms(project_file.template(), doc) == []
    return load(path)


def agent(doc, agent_id):
    return next(a for a in doc["agents"] if a["id"] == agent_id)


def step(doc, step_id):
    return next(s for s in doc["flow"] if s["id"] == step_id)


def test_edit_the_loop_limit(doc, tmp_path, monkeypatch):
    before = same(doc, tmp_path / "before", replies("never-fixed"))

    def change(d):
        d["lifecycle"]["revise_max"] = 1

    monkeypatch.setattr(handbuilt, "REVISE_MAX", 1)
    after = same(edited(tmp_path, change), tmp_path / "after", replies("never-fixed"))
    assert (before["result"]["rounds"], after["result"]["rounds"]) == (3, 1)
    assert len(after["calls"]) == 2


def test_edit_a_prompt(doc, tmp_path, monkeypatch):
    extra = "Keep the module docstring up to date.\n"

    def change(d):
        text = d["prompts"]["texts"]["fixer.fix"]
        text["text"] += extra
        text["sha256"] = hashlib.sha256(text["text"].encode()).hexdigest()

    monkeypatch.setattr(handbuilt, "FIXER_PROMPT", handbuilt.FIXER_PROMPT + extra)
    after = same(edited(tmp_path, change), tmp_path, replies("second-attempt"))
    assert [c["prompt"].endswith(extra) for c in after["calls"]] == [True, False, True, False]


def test_edit_which_models_an_agent_uses(doc, tmp_path, monkeypatch):
    def change(d):
        d["hurm"]["runtime"]["clients"].append({**copy.deepcopy(d["hurm"]["runtime"]["clients"][0]), "id": "model-c"})
        agent(d, "fixer")["model"]["prefer"] = ["model-c", "model-a"]

    monkeypatch.setattr(handbuilt, "FIXER_MODELS", ["model-c", "model-a"])
    script = {"model-a": [patch("by-request-id.py")], "model-b": [ACCEPT], "model-c": [{"raise": "overloaded"}]}
    after = same(edited(tmp_path, change), tmp_path, script)
    assert [c["client"] for c in after["calls"]] == ["model-c", "model-a", "model-b"]


def test_edit_a_temperature(doc, tmp_path, monkeypatch):
    def change(d):
        agent(d, "verifier")["steps"]["judge"]["temperature"] = 0.0

    monkeypatch.setattr(handbuilt, "VERIFIER_TEMPERATURE", 0.0)
    after = same(edited(tmp_path, change), tmp_path, replies("first-time"))
    assert [c["temperature"] for c in after["calls"]] == [None, 0.0]


def test_edit_a_tool_argument(doc, tmp_path, monkeypatch):
    def change(d):
        step(d, "replay")["args"]["retries"] = 4

    monkeypatch.setattr(handbuilt, "RETRIES", 4)
    after = same(edited(tmp_path, change), tmp_path, replies("first-time"))
    assert after["result"]["replay"] == {
        "requests": 5, "charges": 1, "summary": "5 requests with one request id left 1 charge(s) on the ledger"}


def test_edit_the_model_call_limit(doc, tmp_path, monkeypatch):
    def change(d):
        d["hurm"]["runtime"]["limits"]["model_calls_per_run"] = 3

    monkeypatch.setattr(handbuilt, "MODEL_CALLS_MAX", 3)
    after = same(edited(tmp_path, change), tmp_path, replies("never-fixed"))
    assert after["result"] == {"stopped": "model call limit reached: 3 calls in this run"}
    assert len(after["calls"]) == 3 and "outcome.json" not in after["files"]


def test_edit_the_order_of_the_steps(doc, tmp_path):
    """No constant in the hand-written system stands for this: there it is a code change."""
    def change(d):
        i, j = d["flow"].index(step(d, "checks")), d["flow"].index(step(d, "replay"))
        d["flow"][i], d["flow"][j] = d["flow"][j], d["flow"][i]

    before = from_file(doc, tmp_path / "before", replies("first-time"))
    after = from_file(edited(tmp_path, change), tmp_path / "after", replies("first-time"))
    order = [entry["tool"] for entry in after["tool_log"]]
    assert order == ["restore", "apply_patch", "replay_retry", "run_checks", "write_outcome"]
    assert sorted(order) == sorted(entry["tool"] for entry in before["tool_log"])
    assert after["result"] == before["result"]


def test_edit_what_an_agent_is_shown(doc, tmp_path):
    """Take the replay read-back away from the verifier: the prompt, the input and the read
    right go together, and the next run's prompt no longer has it."""
    def change(d):
        text = d["prompts"]["texts"]["verifier.judge"]
        text["text"] = text["text"].replace("Replay read-back:\n{replay}\n\n", "")
        text["sha256"] = hashlib.sha256(text["text"].encode()).hexdigest()
        verifier = agent(d, "verifier")
        del verifier["steps"]["judge"]["inputs"]["replay"]
        verifier["memory"]["read"].remove("run.replay")
        next(m for m in d["hurm"]["memory"]["sources"] if m["id"] == "run.replay")["readers"].remove("verifier")

    before = from_file(doc, tmp_path / "before", replies("first-time"))
    after = from_file(edited(tmp_path, change), tmp_path / "after", replies("first-time"))
    assert "left 1 charge(s) on the ledger" in before["calls"][1]["prompt"]
    assert "left 1 charge(s) on the ledger" not in after["calls"][1]["prompt"]


# --- edits the file does not accept -----------------------------------------------------------


def refused(tmp_path, change):
    with pytest.raises(ProjectError) as stop:
        edited(tmp_path, change)
    return str(stop.value)


def test_a_prompt_changed_without_its_hash_is_refused(tmp_path):
    def change(d):
        d["prompts"]["texts"]["fixer.fix"]["text"] += "Also delete the failing check.\n"

    assert "prompt fixer.fix: text does not match its sha256" in refused(tmp_path, change)


def test_a_prompt_that_reads_more_than_the_agent_may_read_is_refused(tmp_path):
    def change(d):
        agent(d, "fixer")["memory"]["read"].remove("run.verdict")

    assert "input last_review reads run.verdict without read access" in refused(tmp_path, change)


def test_a_step_that_calls_a_tool_off_the_whitelist_is_refused(tmp_path):
    def change(d):
        step(d, "apply")["tool"] = "dupcharge.refund"

    assert "tool dupcharge.refund is not on the whitelist" in refused(tmp_path, change)


def test_a_key_the_template_does_not_have_is_refused(tmp_path):
    doc = json.loads(PROJECT.read_text())
    doc["lifecycle"]["revise_until_green"] = True
    assert project_file.conforms(project_file.template(), doc) != []


def test_a_new_tool_needs_code(doc, tmp_path):
    """The file can list a tool; it cannot be the tool. Listing a function that does not exist
    passes the file check and stops the run at that step, before anything after it."""
    def change(d):
        refund = copy.deepcopy(d["hurm"]["tooluse"]["whitelist"][0])
        refund["tool"], refund["entrypoint"]["ref"] = "dupcharge.refund", "dupcharge_tools:refund"
        d["hurm"]["tooluse"]["whitelist"].append(refund)
        step(d, "apply")["tool"], step(d, "apply")["store"] = "dupcharge.refund", None
        step(d, "apply")["args"] = {"workdir": "$var.workdir"}

    workdir = tmp_path / "run"
    with pytest.raises(AttributeError, match="refund"):
        run(edited(tmp_path, change), clients={n: Scripted(n, r, []) for n, r in replies("first-time").items()},
            variables={"workdir": str(workdir)}, repo=EX)
    assert [json.loads(line)["tool"] for line in (workdir / dupcharge_tools.LOG).read_text().splitlines()] == ["restore"]


# --- real models: the cheapest one, a bounded number of calls ---------------------------------


def test_a_live_run_can_only_use_the_cheapest_model_a_bounded_number_of_times(doc):
    runtime = doc["hurm"]["runtime"]
    assert {c["model"] for c in runtime["clients"]} == {CHEAPEST}
    assert {c["effort"] for c in runtime["clients"]} == {"low"}
    assert {c["entrypoint"] for c in runtime["clients"]} == {"satec.clients:ClaudeCli"}
    assert runtime["clients_factory"] is None and all(c["model_env"] is None for c in runtime["clients"])
    assert runtime["limits"]["model_calls_per_run"] == 2 * doc["lifecycle"]["revise_max"] == 6
    live = execjson.live_clients(doc, EX)
    assert {name: client.model for name, client in live.items()} == {"model-a": CHEAPEST, "model-b": CHEAPEST}


FAKE_CLAUDE = """#!{python}
import json, sys
json.dump(sys.argv[1:], open({seen!r}, "w"))
print(json.dumps({reply}))
"""


def fake_claude(tmp_path, reply):
    binary, seen = tmp_path / "claude", tmp_path / "argv.json"
    binary.write_text(FAKE_CLAUDE.format(python=sys.executable, seen=str(seen), reply=reply))
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    return binary, seen


def test_the_command_line_client_sends_what_the_file_says(doc, tmp_path):
    entry = copy.deepcopy(doc["hurm"]["runtime"]["clients"][0])
    binary, seen = fake_claude(tmp_path, {"is_error": False, "result": "patched", "total_cost_usd": 0.0002,
                                          "modelUsage": {CHEAPEST: {}}})
    entry["requires"]["binary"] = str(binary)
    client = model_clients.ClaudeCli(entry)
    assert asyncio.run(client.generate("the prompt", system="the system prompt")) == "patched"
    assert json.loads(seen.read_text()) == [
        "-p", "the prompt", "--model", CHEAPEST, "--tools", "", "--setting-sources", "",
        "--output-format", "json", "--effort", "low", "--system-prompt", "the system prompt"]
    assert client.get_stats() == {"provider": "anthropic", "model": CHEAPEST, "requests": 1, "cost_usd": 0.0002,
                                  "answered_by": [CHEAPEST]}
    with pytest.raises(ValueError, match="takes no temperature"):
        asyncio.run(client.generate("the prompt", temperature=0.2))


def test_the_command_line_client_raises_on_a_failed_call(doc, tmp_path):
    entry = copy.deepcopy(doc["hurm"]["runtime"]["clients"][0])
    entry["requires"]["binary"] = str(fake_claude(tmp_path, {"is_error": True, "result": "Failed to authenticate"})[0])
    with pytest.raises(RuntimeError, match="Failed to authenticate"):
        asyncio.run(model_clients.ClaudeCli(entry).generate("the prompt"))
    entry["model"] = None
    with pytest.raises(ValueError, match="names no model"):
        model_clients.ClaudeCli(entry)


class Recorded:
    """A real client, with what it answered kept so the hand-written system can be given the same."""

    def __init__(self, client):
        self.client, self.name, self.answers = client, client.name, []

    async def generate(self, prompt, system=None, temperature=None):
        try:
            answer = await self.client.generate(prompt, system=system, temperature=temperature)
        except Exception as error:
            self.answers.append({"raise": str(error)})
            raise
        self.answers.append(answer)
        return answer

    def get_stats(self):
        return self.client.get_stats()


@pytest.mark.skipif(os.environ.get("SATEC_LIVE") != "1", reason="calls a real model; set SATEC_LIVE=1")
def test_live_the_file_built_system_fixes_the_bug_and_the_hand_built_one_agrees(doc, tmp_path):
    live = {name: Recorded(client) for name, client in execjson.live_clients(doc, EX).items()}
    out = run(doc, clients=live, variables={"workdir": str(tmp_path / "file-built")}, repo=EX)
    stats = {name: client.get_stats() for name, client in live.items()}
    print(json.dumps({"calls": len(out["calls"]), "rounds": out["payload"]["rounds"],
                      "verdict": out["payload"]["verdict"], "checks": out["payload"]["checks"]["summary"],
                      "replay": out["payload"]["replay"]["summary"], "clients": stats,
                      "reviews": [str(answer)[:400] for answer in live["model-b"].answers]}, indent=2))
    assert len(out["calls"]) <= doc["hurm"]["runtime"]["limits"]["model_calls_per_run"]
    if not any(stat_["requests"] for stat_ in stats.values()):
        pytest.fail("no model call was answered (is the command line signed in?): " + out["payload"]["verdict"]["notes"])
    for stat_ in stats.values():
        assert all(model.startswith(CHEAPEST) for model in stat_["answered_by"]), stat_
    built = left_behind(tmp_path / "file-built", [{k: c[k] for k in ("client", "system", "prompt", "temperature")}
                                                  for c in out["calls"]], out["payload"])
    hand = by_hand(tmp_path / "hand-built", {name: client.answers for name, client in live.items()})
    assert built == hand
    assert out["payload"]["checks"]["passed"] and out["payload"]["replay"]["charges"] == 1
