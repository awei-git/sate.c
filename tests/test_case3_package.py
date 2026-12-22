"""Column C of case 3: the package `projects/debate-desk` and its adapter, on recorded replies.

No test here calls a model. Every run goes through `bench/case3/run_package.py` with recorded
replies, or with a file of its own standing in for `claude`; and whatever else is started under
that name is a command that only says no.
"""
import asyncio
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date

import pytest
import yaml
from conftest import ROOT, build

import package as packages
from bench.case3 import call_model, check, judge, reading, run_package
from hurm.runtime import Runtime

CASE3 = ROOT / "bench" / "case3"
DESK = ROOT / "projects" / "debate-desk"
D1 = CASE3 / "debug" / "inputs" / "d1"
ROLES = reading.ROLES
ANALYSTS = [f"{role}-r{n}" for n in (1, 2) for role in ROLES]
AGENTS = [*ANALYSTS, "cio", "chair"]
NOTE = r"\[[^\[\]\n]+\]"                          # where the original pasted data, a note says where it is read now

sys.path.insert(0, str(CASE3 / "original"))
import debate  # noqa: E402  the original, as it is


@pytest.fixture(autouse=True)
def the_folder_the_checks_read(monkeypatch):
    """The package's checks read case 3's code on PATH; the engine lets a check read a folder only when it is named."""
    monkeypatch.setenv("SATEC_SANDBOX_READ", str(ROOT / "bench" / "case3"))


@pytest.fixture(autouse=True)
def no_model(tmp_path, monkeypatch):
    """Whatever a test starts as `claude` is this file, which calls nothing."""
    folder = tmp_path / "no-model"
    folder.mkdir()
    (folder / "claude").write_text("#!/bin/sh\necho 'a test tried to call a model' >&2\nexit 97\n")
    (folder / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    for name in ("CASE3_LEDGER", "CASE3_REPLIES", "CASE3_TRANSCRIPT", "CASE3_KEEPER", "CASE3_REAL_CLAUDE"):
        monkeypatch.delenv(name, raising=False)
    return folder


# -- what a model would say, written by hand

META = json.loads((D1 / "meta.json").read_text())
OWN = {role: sorted(reading.distinctive(D1)[role]) for role in ROLES}
RESPONSE = {"agreements": [], "disagreements": [], "conviction_changes": [],
            "biggest_disagreement": {"topic": "t", "who_is_right": "w", "what_to_watch": "d"}, "revised_top3": []}
BARE_LIST = [{"ticker": META["symbols"][1], "direction": "short", "conviction": "high"}]


def view(role):
    """A round-1 view that keeps rule 3: its one trade cites a value only this slice holds."""
    return {"regime_view": f"the {role} view", "conviction_level": "medium",
            "trades": [{"symbol": META["symbols"][ROLES.index(role)], "direction": "long", "confidence": "medium",
                        "thesis": f"The value {OWN[role][0]} supports this.", "risk": "r", "time_horizon": "weeks",
                        "target_return": "n/a"}],
            "portfolio_concern": "c", "blind_spot": "b"}


def synthesis(sided_with="micro"):
    return {"regime_consensus": "x",
            "trade_plans": [{"id": "T1", "title": "t", "confidence": 0.6, "time_horizon": "weeks",
                             "supporting_analysts": ["macro"], "factor_aligned": True, "combined_thesis": "x",
                             "sell_leg": {"symbol": META["symbols"][0], "action": "trim", "size": "2% of the book",
                                          "entry_method": "limit"},
                             "buy_leg": {"symbol": None},
                             "risk_management": {"stop_loss": "5%", "target": "10%", "what_invalidates": "x"}}],
            "key_conflicts": [{"topic": META["symbols"][0], "sided_with": sided_with, "ruling": "the earnings prevail"}]}


def name(n):
    """The name of the result of the run's nth task. The chair's own task is the first."""
    return f"debate-desk.t{n:04d}.json"


def call(tool, **args):
    return {"call": {"tool": tool, "args": args}}


def reads(role):
    return [call(f"{role}.read", path=f"{role}.json"), call(f"{role}.read", path="book.json")]


def clean():
    """The replies of a run in which nothing is asked again: 38 of them."""
    r1 = {role: name(2 + i) for i, role in enumerate(ROLES)}
    r2 = {role: name(5 + i) for i, role in enumerate(ROLES)}
    replies = {"chair": [call(f"ask.{role}-r1", as_of=META["as_of"]) for role in ROLES]
               + [call(f"ask.{role}-r2", as_of=META["as_of"], round1=r1) for role in ROLES]
               + [call("ask.cio", as_of=META["as_of"], round1=r1, round2=r2),
                  {"artifact": {"round1": r1, "round2": r2, "synthesis": name(8)}}]}
    for role in ROLES:
        replies[f"{role}-r1"] = [*reads(role), {"artifact": view(role)}]
        replies[f"{role}-r2"] = [*(call("round1.read", name=r1[other]) for other in ROLES), {"artifact": RESPONSE}]
    replies["cio"] = [*cio_reads(r1, r2), {"artifact": synthesis()}]
    return replies


def cio_reads(r1, r2):
    return ([call("round1.read", name=r1[role]) for role in ROLES if r1[role]]
            + [call("round2.read", name=r2[role]) for role in ROLES if r2[role]]
            + [call("quant.block"), call("book.read", path="book.json")])


def desk(tmp_path, monkeypatch, replies, run="run"):
    """One run of the adapter on d1 with recorded replies: (exit code, record, run.json, state)."""
    recorded = tmp_path / f"{run}.replies.json"
    recorded.write_text(json.dumps(replies))
    monkeypatch.setenv("CASE3_REPLIES", str(recorded))
    out, state = tmp_path / run, tmp_path / f"{run}.state"
    code = run_package.main([str(D1), "--out", str(out), "--who", f"C/{run}", "--keep-state", str(state)])
    record = json.loads((out / "record.json").read_text()) if (out / "record.json").exists() else None
    return code, record, json.loads((out / "run.json").read_text()), state


def attempts(state):
    """{agent: the attempts of each of its runs, in order}, from the engine's run records."""
    found = {}
    for path in sorted((state / "runs").glob("*.json"), key=lambda p: p.stat().st_mtime_ns):
        kept = json.loads(path.read_text())
        found.setdefault(kept["agent"], []).append(kept["stages"].count("act"))
    return found


def rules_1_to_4(record):
    report = judge.judge(D1, record, json.loads((CASE3 / "debug" / "answers" / "d1.json").read_text()))
    return {rule: report["rules"][rule] for rule in "1234"}


# -- the package

def spec(agent):
    return yaml.safe_load((DESK / "agents" / f"{agent}.yaml").read_text())


def test_the_package_is_accepted_whole():
    assert packages.check(packages.read(DESK), DESK) == []
    package = packages.load(DESK)
    assert package["entry"] == "chair" and sorted(a["name"] for a in package["agents"]) == sorted(AGENTS)
    models = package["hurm"]["runtime"]["models"]
    assert [(m["provider"], m["model"], m["effort"]) for m in models] == [("claude-cli", call_model.MODEL, call_model.EFFORT)]
    for agent in AGENTS:
        part = spec(agent)
        assert part["recreate"]["model"] == models[0]["id"] and part["improve"] == {"n": 1}
        assert part["evaluate"]["max_attempts"] == 3
        assert [c["check"] for c in part["evaluate"]["criteria"]] == ["oracle"]
        assert part["evaluate"]["criteria"][0]["tool"] == "rules.check"
    assert spec("chair")["role"] == "orchestrator" and sorted(spec("chair")["asks"]) == sorted([*ANALYSTS, "cio"])


def test_each_analyst_is_given_its_own_slice_and_the_book():
    tools = {t["name"]: t for t in yaml.safe_load((DESK / "tooluse.yaml").read_text())["tools"]}
    assert not [t for t in tools.values() if t["kind"] in ("write_file", "run", "list_files", "search")]
    for role in ROLES:
        assert tools[f"{role}.read"]["paths"] == [f"{role}.json", "book.json"]
        assert spec(f"{role}-r1")["recreate"]["tools"] == [f"{role}.read", "rules.check"]
        assert spec(f"{role}-r1")["recreate"]["reads"] == ["prompts"]
        assert spec(f"{role}-r2")["recreate"]["tools"] == ["round1.read", "rules.check"]      # as in the original:
        assert spec(f"{role}-r2")["recreate"]["reads"] == ["prompts", "round1"]                # the views, no data
    assert tools["book.read"]["paths"] == ["book.json"]
    assert spec("cio")["recreate"]["tools"] == ["round1.read", "round2.read", "quant.block", "book.read", "rules.check"]
    assert all(t.startswith("ask.") or t == "rules.check" for t in spec("chair")["recreate"]["tools"])


def test_an_analyst_cannot_read_another_slice(tmp_path):
    """The tool refuses; the reply after it is given only to a prompt that shows the refusal."""
    world = tmp_path / "world"
    shutil.copytree(D1, world)
    replies = {"micro-r1": [call("micro.read", path="macro.json"),
                            {"when": "macro.json is outside this tool's paths", "reply": {"blocker": "refused, as it must be"}}]}
    system = build(DESK, tmp_path / "state", replies=replies, world=world)
    out = system.run({"as_of": META["as_of"]}, to="micro-r1")
    assert (out.status, out.detail) == ("blocked", "refused, as it must be")


# -- the prompts: the original's text, word for word

def sent_by_the_original():
    """The seven prompts the original sends, its data slots filled with values known here.
    Returns the calls and, for each, the slot values in the order they stand in its prompt."""
    day, book = date(1999, 1, 2), [{"sentinel": "book"}]
    data = {role: {"sentinel": f"{role} data"} for role in ROLES}
    quant = {"factor_signals": [{"symbol": "ZZZZ", "score": 0.5, "action": "buy", "coverage": 3}]}
    calls = []

    class Client:
        name, model = "claude-cli", "m"

        async def generate(self, prompt, system=None, temperature=None):
            calls.append({"prompt": prompt, "system": system})
            return json.dumps({"sentinel": f"reply {len(calls)}"})

        def get_stats(self):
            return {}

    slices = debate.StaticSlices(macro_data=data["macro"], micro_data=data["micro"], crowd_data=data["crowd"],
                                 book_rows=book, quant=quant)
    asyncio.run(debate.run_debate(slices, {"claude-cli": Client()}, as_of=day))
    assert len(calls) == 7
    shown = lambda value: json.dumps(value, indent=2)  # noqa: E731
    reply = lambda n: shown({"sentinel": f"reply {n}"})  # noqa: E731
    slots = {}
    for i, role in enumerate(ROLES):
        others = {r: {"sentinel": f"reply {1 + ROLES.index(r)}"} for r in ROLES if r != role}
        slots[f"{role}-r1"] = (calls[i], [day.isoformat(), shown(data[role]), shown(book)])
        slots[f"{role}-r2"] = (calls[3 + i], [day.isoformat(), reply(1 + i), shown(others)])
    slots["cio"] = (calls[6], [day.isoformat(), *(reply(n) for n in range(1, 7)), debate._quant_block(quant), shown(book)])
    return slots


def fixed_text(prompt, slots):
    """The text of PROMPT between its data slots, in order."""
    parts = []
    for slot in slots:
        head, found, prompt = prompt.partition(slot)
        assert found, f"the original's prompt no longer holds {slot!r}"
        parts.append(head)
    return [*parts, prompt]


@pytest.mark.parametrize("agent", [*ANALYSTS, "cio"])
def test_the_prompt_is_the_originals_word_for_word(agent):
    """Mechanical: the original's system text stands whole between its marker lines, and its
    round prompt stands whole between its own, with one note where each data slot was."""
    call_, slots = sent_by_the_original()[agent]
    prompt = spec(agent)["act"]["prompt"]
    system = debate.SYNTHESIS_SYSTEM if agent == "cio" else debate.ANALYST_SYSTEM[agent.split("-")[0]]
    assert call_["system"] == system
    whose = "of the synthesis" if agent == "cio" else f"of the {agent.split('-')[0]} analyst"
    assert f"----- BEGIN ORIGINAL: system prompt {whose} -----\n{system}\n----- END ORIGINAL -----\n" in prompt
    parts = fixed_text(call_["prompt"], slots)
    assert all(part in prompt for part in parts)
    n = 3 if agent == "cio" else agent[-1]
    body = NOTE.join(re.escape(part) for part in parts)
    blocks = re.findall(rf"----- BEGIN ORIGINAL: round {n} prompt -----\n{body}\n----- END ORIGINAL -----\n", prompt)
    assert len(blocks) == 1
    # what the engine fills in stands outside the original's text, and nothing inside it is a mark
    outside = re.sub(r"----- BEGIN ORIGINAL.*?----- END ORIGINAL -----\n", "", prompt, flags=re.S)
    for mark in ("{payload}", "{tools}", "{feedback}", "{observations}"):
        assert outside.count(mark) == 1 and prompt.count(mark) == 1
    inside = "".join(re.findall(r"----- BEGIN ORIGINAL.*?----- END ORIGINAL -----\n", prompt, flags=re.S))
    assert len(inside) + len(outside) == len(prompt) and not re.findall(r"\{[A-Za-z_][\w-]*(?:\.[\w.-]+)?\}", inside)
    assert prompt.count("----- BEGIN ORIGINAL") == prompt.count("----- END ORIGINAL -----") == 2


def test_the_quant_block_is_the_originals_function():
    at, tool = DESK / "tools" / "quant_block.py", {"__name__": "quant_block"}
    exec(compile(at.read_text(), str(at), "exec"), tool)      # read, not imported: nothing is left in the package
    assert inspect.getsource(tool["_quant_block"]) == inspect.getsource(debate._quant_block)
    done = subprocess.run([sys.executable, str(at)], cwd=D1, capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout == debate._quant_block(json.loads((D1 / "quant.json").read_text()))
    assert "IMPORTANT RULES" in done.stdout


# -- a whole run

def test_a_clean_run_delivers_a_record_that_keeps_rules_1_to_4(tmp_path, monkeypatch):
    seen, recorded = [], Runtime._recorded
    monkeypatch.setattr(Runtime, "_recorded", lambda self, agent, prompt: (seen.append((agent, prompt)),
                                                                         recorded(self, agent, prompt))[1])
    replies = clean()
    replies["cio"][-1] = {"when": "IMPORTANT RULES", "reply": replies["cio"][-1]}     # only once the block was read
    code, record, account, state = desk(tmp_path, monkeypatch, replies)
    assert code == 0 and account["exit"] == "record"
    assert list(record) == ["state", "status", "failures", "round1", "round2", "synthesis"]
    assert (record["state"], record["status"], record["failures"]) == ("d1", "success", [])
    assert rules_1_to_4(record) == {rule: [] for rule in "1234"}
    # each part is what its agent handed in, unchanged: the chair passed names, not content
    assert record["round1"] == {role: view(role) for role in ROLES}
    assert record["round2"] == {role: RESPONSE for role in ROLES} and record["synthesis"] == synthesis()
    assert account["model_calls"] == 38 == len(seen) and account["usd"] == 0.0 and account["attempts"] == 1
    assert account["engine"]["status"] == "accepted" and account["engine"]["delegations"] == 7
    assert [a["to"] for a in account["engine"]["asked"]] == [*ANALYSTS, "cio"]
    assert attempts(state) == {agent: [1] for agent in AGENTS}
    assert sorted(p.name for p in (tmp_path / "run").iterdir()) == ["record.json", "run.json"]    # no first_record.json
    # the prompts as the engine sent them: the original's text is in every one, and a round-1
    # analyst is never shown a value that only another slice holds
    system = {agent: debate.ANALYST_SYSTEM[agent.split("-")[0]] for agent in ANALYSTS} | {"cio": debate.SYNTHESIS_SYSTEM}
    for agent, prompt in seen:
        if agent != "chair":
            assert system[agent] in prompt and "RESPOND WITH JSON:" in prompt
    for role in ROLES:
        shown = set().union(*(reading.numbers_in_text(prompt) for agent, prompt in seen if agent == f"{role}-r1"))
        assert OWN[role][0] in shown
        assert not any(shown & reading.distinctive(D1)[other] for other in ROLES if other != role)
    block = debate._quant_block(json.loads((D1 / "quant.json").read_text()))
    assert json.dumps(block)[1:-1] in [prompt for agent, prompt in seen if agent == "cio"][-1]


def test_a_bare_list_is_sent_back_to_the_analyst_that_gave_it(tmp_path, monkeypatch):
    """The reply the original broke on. Without the engine's form it is refused as a reply; as an
    artifact it is refused by the oracle, and the reason goes back to this analyst alone."""
    replies = clean()
    replies["micro-r1"] = [*reads("micro"), json.dumps(BARE_LIST), {"artifact": BARE_LIST}, *reads("micro"),
                           {"when": "The view holds no trade", "reply": {"artifact": view("micro")}}]
    code, record, account, state = desk(tmp_path, monkeypatch, replies)
    assert code == 0 and record["status"] == "success" and record["round1"]["micro"] == view("micro")
    assert rules_1_to_4(record) == {rule: [] for rule in "1234"}
    assert attempts(state) == {**{agent: [1] for agent in AGENTS}, "micro-r1": [2]}
    assert account["model_calls"] == 38 + 4 and account["attempts"] == 1 and account["engine"]["delegations"] == 7


def test_a_side_of_none_is_sent_back_to_the_synthesizer(tmp_path, monkeypatch):
    """The original's prompt offers `none` as a side; rule 1 refuses it, where it is made."""
    replies = clean()
    reading_again = replies["cio"][:-1]
    replies["cio"] = [*reading_again, {"artifact": synthesis("none")}, *reading_again,
                      {"when": "sided_with must name macro, micro, crowd or quant", "reply": {"artifact": synthesis()}}]
    code, record, account, state = desk(tmp_path, monkeypatch, replies)
    assert code == 0 and record["status"] == "success" and record["synthesis"] == synthesis()
    assert rules_1_to_4(record) == {rule: [] for rule in "1234"}
    assert attempts(state) == {**{agent: [1] for agent in AGENTS}, "cio": [2]}
    assert account["model_calls"] == 38 + 9 and account["attempts"] == 1 and account["engine"]["delegations"] == 7


def test_a_wrong_name_is_sent_back_to_the_chair(tmp_path, monkeypatch):
    """The chair hands in names, and a name must be a result the engine accepted from the agent
    that makes that part. Asked again, it is told the names that stand, and asks nobody again."""
    replies = clean()
    right = replies["chair"][-1]["artifact"]
    wrong = {**right, "round1": {**right["round1"], "micro": right["round1"]["crowd"]}, "synthesis": name(99)}
    replies["chair"][-1:] = [{"artifact": wrong}, {"when": f'"cio": "{name(8)}"', "reply": {"artifact": right}}]
    code, record, account, state = desk(tmp_path, monkeypatch, replies)
    assert code == 0 and record["status"] == "success" and record["round1"]["micro"] == view("micro")
    assert account["attempts"] == 2 and account["model_calls"] == 39 and account["engine"]["delegations"] == 7


def never_a_view():
    """Replies of a run in which the micro analyst only ever hands in a bare list. The chair asks
    it once more, goes on without it, and asks again at each of its own later attempts."""
    replies, day = clean(), META["as_of"]
    r1 = {"macro": name(2), "micro": None, "crowd": name(5)}
    r2 = {"macro": name(6), "micro": None, "crowd": name(7)}
    handed_in = {"artifact": {"round1": r1, "round2": r2, "synthesis": name(8)}}
    again = lambda: call("ask.micro-r1", as_of=day, feedback="view-holds-a-trade-and-keeps-rule-3")  # noqa: E731
    replies["chair"] = [call("ask.macro-r1", as_of=day), call("ask.micro-r1", as_of=day), again(),
                        call("ask.crowd-r1", as_of=day),
                        call("ask.macro-r2", as_of=day, round1=r1), call("ask.crowd-r2", as_of=day, round1=r1),
                        call("ask.cio", as_of=day, round1=r1, round2=r2), handed_in,
                        again(), handed_in, again(), handed_in]
    replies["micro-r1"] = [*reads("micro"), {"artifact": BARE_LIST}] * 12
    for role in ("macro", "crowd"):
        replies[f"{role}-r2"] = [call("round1.read", name=r1["macro"]), call("round1.read", name=r1["crowd"]),
                                 {"artifact": RESPONSE}]
    replies["cio"] = [*cio_reads(r1, r2), {"artifact": synthesis()}]
    del replies["micro-r2"]
    return replies


def test_an_analyst_that_never_gives_a_view_leaves_a_record_that_says_so(tmp_path, monkeypatch):
    code, record, account, state = desk(tmp_path, monkeypatch, never_a_view())
    assert code == 0 and account["exit"] == "record"
    assert account["engine"]["status"] == "not_accepted" and account["attempts"] == 3
    assert record["status"] == "degraded" and record["round1"]["micro"] is None and record["round2"]["micro"] is None
    assert record["round1"]["macro"] == view("macro") and record["synthesis"] == synthesis()
    failed = {(f["round"], f["role"]): f for f in record["failures"]}
    assert sorted(failed, key=str) == sorted([("round1", "micro"), ("round2", "micro"), ("chair", None)], key=str)
    assert failed["round1", "micro"]["error_class"] == "not_accepted"
    assert "view-holds-a-trade-and-keeps-rule-3" in failed["round1", "micro"]["message"]
    assert "not_accepted" in failed["chair", None]["message"]
    assert check.rules(D1, record)["4"] == []                 # degraded, and said so: rule 4 holds
    assert attempts(state)["micro-r1"] == [3, 3, 3, 3] and attempts(state)["chair"] == [3]


def test_a_chair_that_hands_in_nothing_leaves_no_record(tmp_path, monkeypatch):
    replies = clean()
    replies["chair"] = [replies["chair"][0], {"blocker": "nothing can be handed in"}]
    code, record, account, _ = desk(tmp_path, monkeypatch, replies)
    assert code == 1 and record is None and not (tmp_path / "run" / "record.json").exists()
    assert account["exit"].startswith("no record: the chair handed in nothing; its run was blocked: nothing can be")
    assert account["model_calls"] == 5


# -- the record, from the engine's account

def returned():
    return ([{"to": f"{role}-r1", "task_id": name(2 + i)[:-5], "artifact": view(role)} for i, role in enumerate(ROLES)]
            + [{"to": f"{role}-r2", "task_id": name(5 + i)[:-5], "artifact": RESPONSE} for i, role in enumerate(ROLES)]
            + [{"to": "cio", "task_id": name(8)[:-5], "artifact": synthesis()}])


def test_a_part_is_a_result_of_the_agent_that_makes_it():
    named = clean()["chair"][-1]["artifact"]
    assert run_package.record_of("d1", named, returned())["status"] == "success"
    swapped = {**named, "round1": {**named["round1"], "micro": named["round1"]["crowd"]}}
    record = run_package.record_of("d1", swapped, returned())
    assert record["round1"]["micro"] is None and record["status"] == "degraded"
    assert [(f["round"], f["role"], f["error_class"]) for f in record["failures"]] == [("round1", "micro", "not_a_result")]
    left_out = {**named, "round2": {**named["round2"], "crowd": None}}
    record = run_package.record_of("d1", left_out, returned())
    assert record["status"] == "degraded" and name(7) in record["failures"][0]["message"]
    assert check.rules(D1, record)["4"] == []


def test_a_record_without_a_synthesis_or_without_any_view_is_failed():
    named = clean()["chair"][-1]["artifact"]
    assert run_package.record_of("d1", {**named, "synthesis": None}, returned())["status"] == "failed"
    assert run_package.record_of("d1", {**named, "round1": {}}, returned())["status"] == "failed"
    nothing = run_package.record_of("d1", None, [])
    assert nothing["status"] == "failed" and len(nothing["failures"]) == 7 and check.rules(D1, nothing)["4"] == []


def test_a_record_from_a_chair_that_was_not_accepted_never_says_success():
    named = clean()["chair"][-1]["artifact"]
    account = {"chair": {"status": "not_accepted", "detail": "assignments-accounted"}, "last": {}}
    record = run_package.record_of("d1", named, returned(), account)
    assert record["status"] == "degraded" and [f["round"] for f in record["failures"]] == ["chair"]
    assert check.rules(D1, record) == {rule: [] for rule in "1234"}
    accepted = {"chair": {"status": "accepted", "detail": ""}, "last": {}}
    assert run_package.record_of("d1", named, returned(), accepted)["status"] == "success"


# -- the ledger

def fake_claude(folder, reply: dict, exit_code=0):
    """A file that stands in for `claude`: it prints REPLY and writes down nothing."""
    folder.mkdir()
    (folder / "reply.json").write_text(json.dumps(reply) + "\n")
    (folder / "claude").write_text(f'#!/bin/sh\necho "to the error stream" >&2\ncat "$(dirname "$0")/reply.json"\n'
                                   f"exit {exit_code}\n")
    (folder / "claude").chmod(0o755)
    return folder / "claude"


USAGE = {"input_tokens": 3, "output_tokens": 5, "cache_read_input_tokens": 7, "cache_creation_input_tokens": 11,
         "server_tool_use": {"n": 1}}


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def as_claude(keeper, fake, *argv):
    env = {**os.environ, "CASE3_KEEPER": keeper.address, "CASE3_REAL_CLAUDE": str(fake)}
    return subprocess.run([sys.executable, str(CASE3 / "run_package.py"), "--as-claude", *argv], env=env,
                          capture_output=True)


def test_the_command_in_place_of_claude_writes_the_ledger_and_passes_the_reply_on(tmp_path):
    ledger, transcript = tmp_path / "ledger.jsonl", tmp_path / "transcript.jsonl"
    fake = fake_claude(tmp_path / "fake", {"result": "the reply", "total_cost_usd": 0.0123, "usage": USAGE}, exit_code=0)
    keeper = run_package.Keeper(ledger, "C/d1-1", transcript)
    try:
        done = as_claude(keeper, fake, "-p", "the prompt", "--model", "m", "--tools", "")
        assert done.returncode == 0 and done.stdout == (tmp_path / "fake" / "reply.json").read_bytes()
        assert done.stderr == b"to the error stream\n"
        failing = fake_claude(tmp_path / "failing", {"is_error": True, "result": "no", "total_cost_usd": 0.5}, exit_code=3)
        done = as_claude(keeper, failing, "-p", "another")
        assert done.returncode == 3 and done.stdout == (tmp_path / "failing" / "reply.json").read_bytes()
    finally:
        keeper.close()
    first, second = lines(ledger)
    assert sorted(first) == ["at", "model", "ok", "seconds", "tokens", "usd", "who"]
    assert (first["who"], first["model"], first["usd"], first["ok"]) == ("C/d1-1/call1", call_model.MODEL, 0.0123, True)
    assert first["tokens"] == {key: USAGE[key] for key in call_model.TOKENS}
    assert (second["who"], second["usd"], second["ok"]) == ("C/d1-1/call2", 0.5, False)
    assert call_model.spent(ledger) == 0.5123 and keeper.usd == 0.5123
    assert [(t["who"], t["prompt"], t["text"]) for t in lines(transcript)] == [
        ("C/d1-1/call1", "the prompt", "the reply"), ("C/d1-1/call2", "another", None)]


def test_at_the_cap_the_command_in_place_of_claude_calls_nothing(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    call_model.note(ledger, {"who": "before", "usd": call_model.CAP_USD})
    fake = fake_claude(tmp_path / "fake", {"result": "the reply", "total_cost_usd": 0.0123})
    keeper = run_package.Keeper(ledger, "C/d1-1")
    try:
        done = as_claude(keeper, fake, "-p", "the prompt")
    finally:
        keeper.close()
    said = json.loads(done.stdout)
    assert done.returncode == 1 and said["is_error"] and "has reached" in said["result"] and done.stderr == b""
    assert len(lines(ledger)) == 1 and keeper.stopped and keeper.calls == 0


def test_a_call_that_never_reported_is_written_down_without_a_price(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    keeper = run_package.Keeper(ledger, "C/d1-1")
    assert keeper.answer({"op": "begin"}) == {"go": True, "n": 1}
    keeper.close()
    assert [(e["who"], e["usd"], e["ok"]) for e in lines(ledger)] == [("C/d1-1/call1", 0.0, False)]


def live(tmp_path, monkeypatch, fake, ledger):
    """A run as a live one is made, with FAKE as the only `claude` there is."""
    monkeypatch.setenv("PATH", f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CASE3_LEDGER", str(ledger))
    assert shutil.which("claude") == str(fake)
    code = run_package.main([str(D1), "--out", str(tmp_path / "out"), "--who", "C/live"])
    return code, json.loads((tmp_path / "out" / "run.json").read_text())


def test_a_live_run_goes_through_the_ledger(tmp_path, monkeypatch):
    """The engine starts `claude` itself, held in its sandbox: what it starts is the adapter's
    command, and the call it makes is in the ledger with its price."""
    ledger = tmp_path / "ledger.jsonl"
    reply = {"result": json.dumps({"blocker": "said by a file, not a model"}), "total_cost_usd": 0.0123, "usage": USAGE}
    code, account = live(tmp_path, monkeypatch, fake_claude(tmp_path / "fake", reply), ledger)
    assert code == 1 and not (tmp_path / "out" / "record.json").exists()
    assert "its run was blocked: said by a file, not a model" in account["exit"]
    assert (account["model_calls"], account["usd"], account["engine"]["ledger_usd"]) == (1, 0.0123, 0.0123)
    assert [(e["who"], e["usd"], e["ok"], e["tokens"]) for e in lines(ledger)] == [
        ("C/live/call1", 0.0123, True, {key: USAGE[key] for key in call_model.TOKENS})]


def test_a_live_run_at_the_cap_stops(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    call_model.note(ledger, {"who": "before", "usd": call_model.CAP_USD})
    reply = {"result": json.dumps({"blocker": "this file must not be started"}), "total_cost_usd": 0.0123}
    code, account = live(tmp_path, monkeypatch, fake_claude(tmp_path / "fake", reply), ledger)
    assert code == 2 and account == {"exit": f"stopped: the ledger has reached {call_model.CAP_USD:g} USD"}
    assert len(lines(ledger)) == 1


def test_a_run_with_neither_a_ledger_nor_recorded_replies_is_refused(tmp_path):
    with pytest.raises(SystemExit) as refused:
        run_package.main([str(D1), "--out", str(tmp_path / "out")])
    assert refused.value.code == 2 and not (tmp_path / "out").exists()
