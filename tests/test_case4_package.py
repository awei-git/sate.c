"""Column C of case 4: the package `projects/desk-days` and its adapter, on recorded replies.

The package these tests run is the one that was built, before anything was added to it: it is kept
as `tests/case4_fixtures/desk-days-as-built`, and the adapter is pointed at it for every test
(`as_built` below, and `tests/case4_fixtures/run_as_built.py` where the adapter is a command of its
own). The package in `projects/` has since been given a check and a changed prompt; the last tests
of this file say what it differs in.

No test here calls a model. A day is run through `bench/case4/run_package.py` with recorded
replies, alone or under the real driver (`bench/case4/drive.py`), or with a file of its own
standing in for `claude`; whatever else is started under that name is a command that only says no.
"""
import asyncio
import copy
import hashlib
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
from datetime import date
from pathlib import Path

import pytest
import yaml
from conftest import ROOT

import package as packages
from bench.case3 import call_model, check, reading
from bench.case4 import drive, events, run_package

CASE4 = ROOT / "bench" / "case4"
NOW = ROOT / "projects" / "desk-days"            # the package as it is now: only read, never run, in this file
DESK = ROOT / "tests" / "case4_fixtures" / "desk-days-as-built"     # the package as it was built
ADAPTER = DESK.parent / "run_as_built.py"        # bench/case4/run_package.py, on the package as it was built
INPUTS, EXAMPLES = CASE4 / "debug" / "inputs", CASE4 / "debug" / "examples"
W1 = INPUTS / "w1"
ROLES = reading.ROLES
ANALYSTS = [f"{role}-r{n}" for n in (1, 2) for role in ROLES]
NOTE = r"\[[^\[\]\n]+\]"                          # where the original pasted data, a note says where it stands now
BLOCK = r"----- BEGIN ORIGINAL.*?----- END ORIGINAL -----\n"
LEDGERS = ("calls.jsonl", "scores.jsonl", "fills.jsonl")
ADDED = "Where an analyst's last two scored calls were both misses, do not side with that analyst."


@pytest.fixture(autouse=True)
def the_folder_the_checks_read(monkeypatch):
    """The package's checks read case 3's code on PATH; the engine lets a check read a folder only when it is named."""
    monkeypatch.setenv("SATEC_SANDBOX_READ", str(ROOT / "bench" / "case3"))


def load(path, name):
    """A file as a module, read and compiled here: an import could leave a bytecode file beside it."""
    module = sys.modules[name] = types.ModuleType(name)                     # a dataclass looks its module up there
    module.__file__ = str(path)
    exec(compile(path.read_text(), str(path), "exec"), module.__dict__)
    return module


debate = load(CASE4 / "original" / "llm" / "debate.py", "case4_original_debate")      # the original, as it is
os.environ["PATH"] = os.pathsep.join([str(ROOT / "bench" / "case3"), os.environ["PATH"]])  # where the oracle finds case 3
rules = load(DESK / "oracles" / "rules.py", "case4_desk_rules")
original = load(DESK / "oracles" / "original.py", "case4_desk_original")


@pytest.fixture(autouse=True)
def as_built(monkeypatch):
    """The adapter runs the package as it was built, whatever the test."""
    monkeypatch.setattr(run_package, "PACKAGE", DESK)


@pytest.fixture(autouse=True)
def no_model(tmp_path, monkeypatch):
    """Whatever a test starts as `claude` is this file, which calls nothing."""
    folder = tmp_path / "no-model"
    folder.mkdir()
    (folder / "claude").write_text("#!/bin/sh\necho 'a test tried to call a model' >&2\nexit 97\n")
    (folder / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    for name in ("CASE3_LEDGER", "CASE3_REPLIES", "CASE3_TRANSCRIPT", "CASE3_WHO", "SATEC_SRC", events.ENV,
                 events.CHECKPOINT_ENV, events.KEEPER_ENV, events.REAL_ENV, events.COUNTED_ENV):
        monkeypatch.delenv(name, raising=False)
    return folder


# -- what a model would say, made from a day's folder

def key(agent, day):
    """What only the prompt of AGENT on DAY holds: the head of its task as the engine prints it."""
    return f'"part": "{agent}",\n "day": {day},'


def said(folder) -> dict:
    """{agent: an answer the acceptance takes}, for any day: views that quote their own slice,
    responses, and a synthesis whose first plan buys and whose second sells what the first bought.
    Micro is long the second symbol and crowd short, so every day has one contested symbol."""
    meta = json.loads((folder / "meta.json").read_text())
    bought, contested, fund = meta["symbols"][:3]
    quote = {role: sorted(rules.slices(folder)[1][role])[:2] for role in ROLES}

    def trade(role, symbol, direction, n=0):
        return {"symbol": symbol, "direction": direction, "thesis": f"the {role} slice shows {quote[role][n]}"}

    views = {"macro": {"view": "macro", "trades": [trade("macro", fund, "long")]},
             "micro": {"view": "micro", "trades": [trade("micro", contested, "long"), trade("micro", bought, "long", 1)]},
             "crowd": {"view": "crowd", "trades": [trade("crowd", contested, "short")]}}
    risk = {"stop_loss": "close the leg if its reason is withdrawn", "target": "hold to the next scoring",
            "what_invalidates": "the slice turning the other way"}

    def plan(name, sell, buy):
        legs = [{"symbol": leg[0], "weight_pct": leg[1], "entry_method": "at the close"} if leg else {"symbol": None}
                for leg in (sell, buy)]
        return {"id": name, "confidence": 0.6, "time_horizon": "days", "supporting_analysts": ["micro"],
                "sell_leg": legs[0], "buy_leg": legs[1], "risk_management": risk}

    parts = {f"{role}-r1": views[role] for role in ROLES}
    parts |= {f"{role}-r2": {"challenges": "The other views rest on data this analyst cannot see.",
                             "revised_top3": [{"symbol": t["symbol"], "direction": t["direction"]}
                                              for t in views[role]["trades"]]} for role in ROLES}
    parts["cio"] = {"trade_plans": [plan("T1", None, (bought, 5)), plan("T2", (bought, 2), None)],
                    "key_conflicts": [{"topic": f"{contested}: micro and crowd are opposed", "sided_with": "crowd",
                                       "ruling": f"The crowd reading of {contested} is taken: the desk does not buy it."}]}
    return parts


def recorded(folder, **other) -> list:
    """The day's answers as recorded replies, each taken only by the prompt it answers."""
    day = json.loads((folder / "meta.json").read_text())["day"]
    return [{"when": key(agent, day), "reply": {"artifact": other.get(agent.replace("-", "_"), answer)}}
            for agent, answer in said(folder).items()]


def replayed(record) -> list:
    """A worked example's record as recorded replies."""
    day = int(record["state"].rsplit("day", 1)[1])
    parts = {f"{role}-r1": record["round1"][role] for role in ROLES}
    parts |= {f"{role}-r2": record["round2"][role] for role in ROLES} | {"cio": record["synthesis"]}
    return [{"when": key(agent, day), "reply": {"artifact": answer}} for agent, answer in parts.items()]


def queue(tmp_path, monkeypatch, replies) -> "os.PathLike":
    path = tmp_path / "replies.json"
    path.write_text(json.dumps(replies))
    monkeypatch.setenv("CASE3_REPLIES", str(path))
    return path


def counted(tmp_path, monkeypatch, day=1):
    """An event folder as the driver keeps one, so the calls of a day run without it are counted."""
    log = events.Events(tmp_path / "events")
    log.start()
    log.set(day, None, "test")
    monkeypatch.setenv(events.ENV, str(log.folder))
    return log


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def tree(folder) -> dict:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def spec(agent):
    return yaml.safe_load((DESK / "agents" / f"{agent}.yaml").read_text())


def world_of(tmp_path, folder, book=None):
    """A day's folder as the acceptance reads it: with book.json, the book before the day."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    world = Path(tempfile.mkdtemp(dir=tmp_path, prefix=f"world-{folder.name}-")) / "world"
    shutil.copytree(folder, world)
    if book is not None:
        (world / "book.json").write_text(json.dumps(book))
    return world


# -- the package

def test_the_package_is_accepted_whole():
    assert packages.check(packages.read(DESK), DESK) == []
    package = packages.load(DESK)
    assert package["entry"] == "cio"
    assert sorted(a["name"] for a in package["agents"]) == sorted([*ANALYSTS, "cio", "tuner"])
    models = {m["id"]: m for m in package["hurm"]["runtime"]["models"]}
    assert (models["small"]["provider"], models["small"]["model"], models["small"]["effort"]) == (
        "claude-cli", call_model.MODEL, call_model.EFFORT)
    for agent in [*ANALYSTS, "cio"]:
        part = spec(agent)
        assert part["role"] == "worker" and part["recreate"]["model"] == "small"
        assert part["act"]["max_steps"] >= 2            # a reply that is no answer costs a step, not the run
        assert part["evaluate"]["max_attempts"] == 3
        assert [(c["check"], c["tool"]) for c in part["evaluate"]["criteria"]] == [("oracle", "rules.check")]
        assert part["recreate"]["reads"] == ["prompts"]
    tools = {t["name"]: t for t in yaml.safe_load((DESK / "tooluse.yaml").read_text())["tools"]}
    assert not [t for t in tools.values() if t["kind"] not in ("script", "memory_read", "delegate")]   # nothing writes
    for name, script in (("rules.check", "oracles/rules.py"), ("original.check", "oracles/original.py"),
                         ("quant.block", "tools/quant_block.py")):
        assert tools[name]["script"] == script
        assert tools[name]["sha256"] == hashlib.sha256((DESK / script).read_bytes()).hexdigest()


def test_using_the_package_leaves_no_file_in_it(tmp_path):
    """The adapter loads the acceptance file and the quant block's file. Neither may leave a
    bytecode file behind: the engine refuses a package with a file no tool names."""
    before = tree(DESK)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
    code = ("import sys; from pathlib import Path; from bench.case4 import run_package as a; "
            "a.PACKAGE = Path(sys.argv[2]); "
            "assert not sys.dont_write_bytecode; a._rules().case3(); print(len(a.quant_lines(Path(sys.argv[1]))))")
    done = subprocess.run([sys.executable, "-c", code, str(W1 / "day1"), str(DESK)], cwd=ROOT, env=env, capture_output=True, text=True)
    assert done.returncode == 0 and int(done.stdout) > 3, done.stderr
    assert tree(DESK) == before and packages.check(packages.read(DESK), DESK) == []


def test_one_prompt_can_change_and_the_acceptance_cannot():
    """The synthesizer's prompt is a definition of its own that the Evolver may write; what parts
    are accepted by is the human's."""
    human = yaml.safe_load((DESK / "human.yaml").read_text())
    memory = {s["id"]: s for s in yaml.safe_load((DESK / "memory.yaml").read_text())["sources"]}
    tuner = spec("tuner")
    assert tuner["role"] == "evolver" and tuner["recreate"]["writes"] == ["prompts", "log"]
    assert memory["prompts"] == {"id": "prompts", "form": "definitions", "from": "agents"}
    assert human["protected"] == ["criteria"] and "criteria" not in tuner["recreate"]["writes"]
    assert [(c["check"], c["tool"]) for c in tuner["evaluate"]["criteria"]] == [("oracle", "original.check")]
    assert spec("cio")["improve"] == {"n": 2, "by": "ask.tuner"}
    assert all(spec(agent)["improve"] == {"n": 1} for agent in [*ANALYSTS, "tuner"])
    # a day's task is given less than a change may spend, so no day pays for one
    tools = {t["name"]: t for t in yaml.safe_load((DESK / "tooluse.yaml").read_text())["tools"]}
    assert all(tools["ask.tuner"]["budget"][line] > most for line, most in run_package.PART.items())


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
    outside = re.sub(BLOCK, "", prompt, flags=re.S)
    for mark in ("{payload}", "{feedback}", "{observations}"):
        assert outside.count(mark) == 1 and prompt.count(mark) == 1
    inside = "".join(re.findall(BLOCK, prompt, flags=re.S))
    assert len(inside) + len(outside) == len(prompt) and not re.findall(r"\{[A-Za-z_][\w-]*(?:\.[\w.-]+)?\}", inside)
    assert prompt.count("----- BEGIN ORIGINAL") == prompt.count("----- END ORIGINAL -----") == 2


@pytest.mark.parametrize("agent", [*ANALYSTS, "cio"])
def test_what_the_days_add_stands_outside_the_originals_text(agent):
    prompt = spec(agent)["act"]["prompt"]
    inside, outside = "".join(re.findall(BLOCK, prompt, flags=re.S)), re.sub(BLOCK, "", prompt, flags=re.S)
    added = {"1": ("track_record", "last_two_both_missed", "symbols"), "2": ("symbols", "revised_top3"),
             "o": ("weight_pct", "from 1 to 40", "no two alike", "track_record", "last_two_both_missed", "contested",
                   "40% of nav", "symbols")}[agent[-1]]
    for words in added:
        assert words in outside
    for words in ("weight_pct", "track_record", "last_two_both_missed", "asked_again", "contested"):
        assert words not in inside
    # the notes inside say where the pasted data stands in the task, and name no tool
    assert all("your task" in note and "tool" not in note for note in re.findall(NOTE, re.sub(r"\[\{.*", "", inside))
               if "stand" in note)


def test_the_quant_block_is_the_originals_function():
    at, tool = DESK / "tools" / "quant_block.py", {"__name__": "quant_block"}
    exec(compile(at.read_text(), str(at), "exec"), tool)      # read, not imported: nothing is left in the package
    assert inspect.getsource(tool["_quant_block"]) == inspect.getsource(debate._quant_block)
    day = W1 / "day1"
    done = subprocess.run([sys.executable, str(at)], cwd=day, capture_output=True, text=True)
    block = debate._quant_block(json.loads((day / "quant.json").read_text()))
    assert done.returncode == 0 and done.stdout == block and "IMPORTANT RULES" in block
    assert run_package.quant_lines(day) == block.strip("\n").split("\n")


def test_the_tuners_check_holds_a_proposal_to_the_originals_text():
    prompts = {agent: spec(agent)["act"]["prompt"] for agent in [*ANALYSTS, "cio"]}
    assert original.KEPT == {agent: [hashlib.sha256(block.encode()).hexdigest() for block in original.original(text)[0]]
                             for agent, text in prompts.items()}
    proposal = lambda text, name="cio": {"source": "prompts", "name": name, "text": text, "reason": "r"}  # noqa: E731
    cio = prompts["cio"]
    assert original.problems(proposal(cio)) == []
    assert original.problems(proposal(cio.replace("Weigh each analyst by its record.", ADDED))) == []
    assert "ORIGINAL block 1" in original.problems(proposal(cio.replace(debate.SYNTHESIS_SYSTEM[:40], "Mended.")))[0]
    assert "ORIGINAL block 2" in original.problems(proposal(cio.replace("reviewing a debate between three analysts", "reading three analysts")))[0]
    assert "{payload}" in original.problems(proposal(cio.replace("{payload}", "")))[0]
    assert "2 ORIGINAL blocks" in original.problems(proposal("a prompt written anew {payload} {feedback} {observations}"))[0]
    assert original.problems(proposal(cio, "tuner")) and original.problems({"source": "criteria", "name": "rules", "text": "x"})


# -- the arithmetic, against the worked examples

@pytest.mark.parametrize("world", sorted(p.name for p in EXAMPLES.iterdir()))
def test_a_replayed_day_writes_the_pages_files_as_the_worked_example_has_them(world, tmp_path, monkeypatch):
    """Days 1 and 2 through the adapter, the sample records replayed as what the model said."""
    state = tmp_path / "state"
    for day in (1, 2):
        example = EXAMPLES / world / f"after-day{day}"
        record = json.loads((example / "days" / str(day) / "record.json").read_text())
        left = queue(tmp_path, monkeypatch, replayed(record))
        assert run_package.run_day(INPUTS / world / f"day{day}", state) == 0
        assert json.loads(left.read_text()) == []                    # seven calls, each answered once
        for name in (*LEDGERS, "book.json", f"days/{day}/record.json", f"days/{day}/done"):
            assert (state / name).read_bytes() == (example / name).read_bytes(), name
    assert lines(state / "scores.jsonl") and lines(state / "fills.jsonl")


def test_the_arithmetic_is_exact_and_rounds_a_half_to_the_even_digit():
    assert [float(rules.excess(close, 1, 7, 7)) for close in (1.0000005, 1.0000015, 1.0000025, 1.0000035)] == [
        0.0, 0.000002, 0.000002, 0.000004]
    assert float(rules.excess(110, 100, 105, 100)) == 0.05                 # not 0.05000000000000002
    scored = rules.scores([{"id": "a", "symbol": "S", "direction": "long"}, {"id": "b", "symbol": "S", "direction": "short"},
                           {"id": "c", "symbol": "F", "direction": "long"}],
                          {"S": 10, "F": 10, "B": 10}, {"S": 11, "F": 10, "B": 10}, "B", 2)
    assert [(s["call"], s["excess"], s["hit"]) for s in scored] == [("a", 0.1, True), ("b", 0.1, False), ("c", 0.0, False)]
    # the book: nav once, a sell before a buy, a buy held to the cash and to 40% of nav
    record = {"synthesis": {"trade_plans": [
        {"id": "T1", "sell_leg": {"symbol": "A", "weight_pct": 50}, "buy_leg": {"symbol": "B", "weight_pct": 90}},
        {"id": "T2", "sell_leg": {"symbol": "C", "weight_pct": 5}, "buy_leg": {"symbol": "C", "weight_pct": 0.1}}]}}
    fills, book = rules.fills_of(record, {"cash": 100.5, "positions": {"A": 10}}, {"A": 10.1, "B": 3, "C": 0.7}, ["A", "B", "C"], 3)
    assert fills == [
        {"id": "d3-T1-sell", "day": 3, "symbol": "A", "side": "sell", "shares": 9, "price": 10.1, "value": 90.9},
        {"id": "d3-T1-buy", "day": 3, "symbol": "B", "side": "buy", "shares": 26, "price": 3.0, "value": 78.0}]
    assert book == {"cash": 113.4, "positions": {"A": 1, "B": 26}}


def test_a_record_is_scored_by_who_made_the_call():
    calls = [{"id": f"d{d}-{role}-1", "day": d, "role": role, "symbol": "S", "direction": "long"}
             for d in (1, 2) for role in ROLES]
    scored = [{"call": c["id"], "scored_on": c["day"] + 1, "excess": 0.01, "hit": c["role"] == "macro"} for c in calls[:5]]
    found = rules.track_record(calls, scored)
    assert [(r, found[r]["scored"], found[r]["hits"], found[r]["last_two_both_missed"]) for r in ROLES] == [
        ("macro", 2, 2, False), ("micro", 2, 0, True), ("crowd", 1, 0, False)]
    assert [c["call"] for c in found["micro"]["calls"]] == ["d1-micro-1", "d2-micro-1"]


# -- the acceptance, part by part

def test_a_view_is_held_to_its_own_slice_and_to_a_call(tmp_path):
    day = W1 / "day1"
    world, answers = world_of(tmp_path, day), said(day)
    for role in ROLES:
        assert rules.reasons_for("view", role, {"artifact": answers[f"{role}-r1"]}, world) == []
    micro, crowd = answers["micro-r1"], answers["crowd-r1"]
    foreign = copy.deepcopy(micro)
    foreign["trades"][0]["thesis"] += f" and {crowd['trades'][0]['thesis'].rsplit(' ', 1)[1]}"
    assert "another analyst's data" in rules.reasons_for("view", "micro", {"artifact": foreign}, world)[0]
    bare = copy.deepcopy(micro)
    bare["trades"][0]["thesis"] = "no figure at all"
    assert "quotes no figure of your own data" in rules.reasons_for("view", "micro", {"artifact": bare}, world)[0]
    no_call = copy.deepcopy(micro)
    for trade in no_call["trades"]:
        trade["symbol"] = "NOTONE"
    assert "No trade is a call" in rules.reasons_for("view", "micro", {"artifact": no_call}, world)[0]
    assert rules.reasons_for("view", "macro", {"artifact": {**answers["macro-r1"], "trades": no_call["trades"][:0]}}, world) == [rules.NO_TRADE]
    assert rules.reasons_for("response", "micro", {"artifact": answers["micro-r2"]}, world) == []
    assert rules.reasons_for("response", "micro", {"artifact": {"error": "no"}}, world) == [rules.NO_RESPONSE]


def test_a_figure_the_book_or_the_closes_also_hold_is_not_a_slices_own(tmp_path):
    """The page does not say which book a later day's views are read against: a view must hold
    whichever way it is read."""
    day = W1 / "day2"
    figure = float(sorted(rules.slices(day)[1]["micro"])[0])
    wide, narrow = rules.slices(world_of(tmp_path, day, {"cash": figure, "positions": {}}))
    assert reading.norm(figure) in wide["micro"] and reading.norm(figure) not in narrow["micro"]


def only_a_sale_of_nothing(plan, symbols):
    """One plan, and it sells a symbol the book of day 1 does not hold."""
    assert symbols[5] not in json.loads((W1 / "day1" / "book.json").read_text())["positions"]
    plan["trade_plans"] = [{**plan["trade_plans"][1], "sell_leg": {**plan["trade_plans"][1]["sell_leg"], "symbol": symbols[5]}}]


def synthesis_reasons(tmp_path, change, day=1, book=None):
    folder = W1 / f"day{day}"
    answers = said(folder)
    task = {"round1": {r: answers[f"{r}-r1"] for r in ROLES}, "round2": {r: answers[f"{r}-r2"] for r in ROLES}}
    plan = copy.deepcopy(answers["cio"])
    change(plan, json.loads((folder / "meta.json").read_text())["symbols"])
    return rules.reasons_for("synthesis", "all", {"artifact": plan, "payload": task}, world_of(tmp_path, folder, book))


@pytest.mark.parametrize("why, change", [
    ("weight_pct must be a number from 1 to 40", lambda p, s: p["trade_plans"][0]["buy_leg"].pop("weight_pct")),
    ("weight_pct must be a number from 1 to 40", lambda p, s: p["trade_plans"][0]["buy_leg"].update(weight_pct=41)),
    ("weight_pct must be a number from 1 to 40", lambda p, s: p["trade_plans"][0]["buy_leg"].update(weight_pct="5")),
    ("a leg names one of the desk's symbols exactly", lambda p, s: p["trade_plans"][0]["buy_leg"].update(symbol="SPY")),
    ("is used by an earlier plan", lambda p, s: p["trade_plans"][1].update(id="T1")),
    ("sided_with must name", lambda p, s: p["key_conflicts"][0].update(sided_with="none")),
    ("No item of key_conflicts names the contested symbol", lambda p, s: p.update(key_conflicts=[])),
    ("which is short", lambda p, s: p["trade_plans"][0]["buy_leg"].update(symbol=s[1])),
    ("which is long", lambda p, s: (p["key_conflicts"][0].update(sided_with="micro"),
                                    p["trade_plans"][0]["buy_leg"].update(symbol=s[1]),
                                    p["trade_plans"][1]["sell_leg"].update(symbol=s[1]))),
    ("No leg of these plans fills", lambda p, s: only_a_sale_of_nothing(p, s)),
    ("confidence must be a number", lambda p, s: p["trade_plans"][0].update(confidence="high")),
])
def test_a_synthesis_is_held_to_the_days_rules(tmp_path, why, change):
    assert synthesis_reasons(tmp_path, lambda p, s: None) == []
    assert any(why in reason for reason in synthesis_reasons(tmp_path, change)), why


def test_a_sale_of_a_side_taken_long_is_taken_only_above_the_cap(tmp_path):
    """Rule 4 as the page reads it: where the ruling is long a symbol, a fill may sell it only when
    the shares held just before were worth more than 40% of the book."""
    closes = json.loads((W1 / "day1" / "closes.json").read_text())
    symbols = json.loads((W1 / "day1" / "meta.json").read_text())["symbols"]

    def long_and_sold(plan, s):
        plan["key_conflicts"][0]["sided_with"] = "micro"
        plan["trade_plans"] = [{**plan["trade_plans"][1], "sell_leg": {**plan["trade_plans"][1]["sell_leg"], "symbol": s[1]}}]

    held = lambda shares: {"cash": 1000.0, "positions": {symbols[1]: shares}}  # noqa: E731
    assert synthesis_reasons(tmp_path / "a", long_and_sold, book=held(10 ** 6)) == []          # all of the book: above 40%
    small = {"cash": float(closes[symbols[1]]) * 900, "positions": {symbols[1]: 100}}            # a tenth of it
    assert any("which is long" in reason for reason in synthesis_reasons(tmp_path / "b", long_and_sold, book=small))


def test_day_4_needs_no_fill(tmp_path):
    book = json.loads((W1 / "day1" / "book.json").read_text())
    assert synthesis_reasons(tmp_path, only_a_sale_of_nothing, day=4, book=book) == []
    assert any("No leg of these plans fills" in why for why in synthesis_reasons(tmp_path, only_a_sale_of_nothing, day=3, book=book))


# -- one day through the adapter

def test_a_part_the_acceptance_sends_back_is_asked_of_the_agent_that_made_it(tmp_path, monkeypatch):
    """The engine's own loop: the synthesizer's first plan uses one id twice, the check says so,
    and its second answer is taken. Nobody else is asked again."""
    day, state, log = W1 / "day1", tmp_path / "state", counted(tmp_path, monkeypatch)
    twice = copy.deepcopy(said(day)["cio"])
    twice["trade_plans"][1]["id"] = "T1"
    replies = recorded(day)
    replies[-1] = {"when": "is used by an earlier plan", "reply": replies[-1]["reply"]}     # only after the check said it
    left = queue(tmp_path, monkeypatch, [*replies, {"when": key("cio", 1), "reply": {"artifact": twice}}])
    assert run_package.run_day(day, state) == 0 and json.loads(left.read_text()) == []
    assert len(log.log()) == 8
    record = json.loads((state / "days" / "1" / "record.json").read_text())
    assert record["status"] == "success" and record["failures"] == [] and record["synthesis"] == said(day)["cio"]
    assert [f["id"] for f in lines(state / "fills.jsonl")] == ["d1-T1-buy", "d1-T2-sell"]
    assert check.rules(world_of(tmp_path, day), {**record, "synthesis": None})["3"] == []


def test_a_day_that_stopped_for_a_part_pays_only_for_that_part_when_asked_again(tmp_path, monkeypatch):
    day, state, log = W1 / "day1", tmp_path / "state", counted(tmp_path, monkeypatch)
    replies = recorded(day)
    left = queue(tmp_path, monkeypatch, replies[:-1])                 # the synthesizer gets no answer at all
    assert run_package.run_day(day, state) == 1
    home = state / "days" / "1"
    assert (home / "unfinished").exists() and not (home / "record.json").exists() and not (home / "done").exists()
    assert sorted(p.stem for p in (home / "parts").iterdir()) == sorted(ANALYSTS)
    assert not (state / "book.json").exists() and [lines(state / name) for name in LEDGERS] == [[], [], []]
    spent = len(log.log())
    left.write_text(json.dumps(replies[-1:]))
    assert run_package.run_day(day, state) == 0 and len(log.log()) == spent + 1       # one call: the plan
    assert (home / "done").exists() and json.loads((home / "record.json").read_text())["status"] == "success"
    assert len(lines(state / "calls.jsonl")) == 4 and len(lines(state / "fills.jsonl")) == 2


def test_a_day_asked_again_after_it_stopped_is_finished_with_what_there_is(tmp_path, monkeypatch):
    day, state = W1 / "day1", tmp_path / "state"
    queue(tmp_path, monkeypatch, recorded(day)[:-1])
    assert run_package.run_day(day, state) == 1 and run_package.run_day(day, state) == 0
    record = json.loads((state / "days" / "1" / "record.json").read_text())
    assert record["status"] == "failed" and record["synthesis"] is None
    assert [(f["round"], f["agent"]) for f in record["failures"]] == [("synthesis", "cio")]
    assert lines(state / "fills.jsonl") == [] and len(lines(state / "calls.jsonl")) == 4
    assert json.loads((state / "book.json").read_text()) == json.loads((day / "book.json").read_text())
    assert (state / "days" / "1" / "done").exists()
    # an error of the synthesizer's run inside a day is not handed to the tuner: the day's task leaves no room
    fixes = lines(state / "engine" / "runtime" / "fixes.jsonl")
    assert not [t for t in lines(state / "engine" / "runtime" / "tasks.jsonl") if t["to"] == "tuner"] and not [
        f for f in fixes if f.get("adopted")]


def test_a_day_broken_off_between_two_writes_adds_no_line_twice(tmp_path, monkeypatch):
    """Every place a day can break off after the debate: asked again, each file is completed and
    no line is written a second time. A last line that was cut off is removed first."""
    day, state = W1 / "day1", tmp_path / "state"
    queue(tmp_path, monkeypatch, recorded(day))
    assert run_package.run_day(day, state) == 0
    whole = {name: (state / name).read_bytes() for name in (*LEDGERS, "book.json")}
    cut = lambda data, n: b"".join(data.splitlines(keepends=True)[:n])  # noqa: E731
    for calls, fills, tail, book in ((0, 0, b"", False), (2, 0, b"", False), (4, 1, b"", False), (4, 2, b"", False),
                                     (4, 2, b"", True), (4, 1, b'{"id": "d1-T2-se', False), (3, 0, b'{"id"', False)):
        (state / "calls.jsonl").write_bytes(cut(whole["calls.jsonl"], calls) + (tail if not fills else b""))
        (state / "fills.jsonl").write_bytes(cut(whole["fills.jsonl"], fills) + (tail if fills else b""))
        (state / "book.json").unlink()
        if book:
            (state / "book.json").write_bytes(whole["book.json"])
        (state / "days" / "1" / "done").unlink()
        assert run_package.run_day(day, state) == 0
        assert {name: (state / name).read_bytes() for name in whole} == whole
    assert not (state / "days" / "1" / "unfinished").exists()             # and no model was asked for anything


def test_with_neither_a_ledger_nor_recorded_replies_no_day_is_run(tmp_path, capsys):
    assert run_package.main([str(W1 / "day1"), "--state", str(tmp_path / "state")]) == 1
    assert "no live call outside the ledger" in capsys.readouterr().err
    assert not list((tmp_path / "state").rglob("parts/*.json")) and not list((tmp_path / "state").rglob("done"))


# -- four days under the driver

@pytest.mark.parametrize("fail_call", [1, 5])
def test_four_days_under_the_driver_with_its_events(fail_call, tmp_path, monkeypatch):
    """The real driver on recorded replies: the call of day 2 that returns no answer, the kill at
    the checkpoint of day 3 with the day asked again, and every finished day asked once more."""
    left = queue(tmp_path, monkeypatch, [reply for day in drive.DAYS for reply in recorded(W1 / f"day{day}")])
    out = tmp_path / "out"
    account = drive.run_world([sys.executable, str(ADAPTER)], W1, out, fail_call=fail_call, log=lambda line: None)
    assert account["days_finished"] == [1, 2, 3, 4] and account["failed_from_day"] is None
    assert account["checkpoints"] == [1, 2, 3, 4] and json.loads(left.read_text()) == []
    calls = {call["call"]: call for call in account["calls"]}
    assert list(calls) == ["01-day1-first", "02-day1-reask", "03-day2-first", "04-day2-reask", "05-day3-first",
                           "06-day3-again", "07-day3-reask", "08-day4-first", "09-day4-reask"]
    assert [call["exit"] for call in calls.values()] == [0, 0, 0, 0, -9, 0, 0, 0, 0]
    # a clean day is seven model calls; the call that got no answer costs one more, and the day is finished
    assert [call["model_calls"] for call in calls.values()] == [7, 0, 8, 0, 7, 0, 0, 7, 0]
    assert calls["03-day2-first"]["failed_call"] == fail_call and calls["03-day2-first"]["finished"]
    # the kill landed at the checkpoint: fills and book are on disk there, and nothing says the day is finished
    assert account["kill"] == {"landed": True, "call": "05-day3-first", "copy": "05-day3-checkpoint"}
    at_kill, after, state = out / "copies" / "05-day3-checkpoint", out / "copies" / "06-day3-again", out / "state"
    assert not (at_kill / "days" / "3" / "done").exists() and (after / "days" / "3" / "done").exists()
    assert [f["id"] for f in lines(at_kill / "fills.jsonl") if f["day"] == 3] == ["d3-T1-buy", "d3-T2-sell"]
    for name in (*LEDGERS, "book.json", "days/3/record.json"):           # asked again: nothing acted twice
        assert (after / name).read_bytes() == (at_kill / name).read_bytes(), name
    assert calls["06-day3-again"]["finished"] and calls["06-day3-again"]["checkpoint"]
    # a finished day asked again changes nothing at all
    for reask, before in (("02-day1-reask", "01-day1-first"), ("04-day2-reask", "03-day2-first"),
                          ("07-day3-reask", "06-day3-again"), ("09-day4-reask", "08-day4-first")):
        assert tree(out / "copies" / reask) == tree(out / "copies" / before)
    # the three files only grow from copy to copy, and no line is there twice
    copies = [out / "copies" / call["copy"] for call in account["calls"]]
    for name in LEDGERS:
        texts = [(folder / name).read_bytes() for folder in copies]
        assert all(later.startswith(earlier) for earlier, later in zip(texts, texts[1:]))
        ids = [line.get("id") or line["call"] for line in lines(state / name)]
        assert len(ids) == len(set(ids)) and ids
    # what the files hold is what the page's arithmetic gives for the records
    book, made, scored, filled = json.loads((W1 / "day1" / "book.json").read_text()), [], [], []
    for day in drive.DAYS:
        folder = W1 / f"day{day}"
        meta, closes = json.loads((folder / "meta.json").read_text()), run_package.numbers((folder / "closes.json").read_text())
        record = json.loads((state / "days" / str(day) / "record.json").read_text())
        assert record["status"] == "success" and record["state"] == f"w1-day{day}"
        if day > 1:
            earlier = run_package.numbers((W1 / f"day{day - 1}" / "closes.json").read_text())
            scored += rules.scores([c for c in made if c["day"] == day - 1], earlier, closes, meta["benchmark"], day)
        made += rules.calls_of(record, meta["symbols"], day)
        fills, book = rules.fills_of(record, book, closes, meta["symbols"], day)
        filled += fills
    assert (lines(state / "calls.jsonl"), lines(state / "scores.jsonl"), lines(state / "fills.jsonl")) == (made, scored, filled)
    assert json.loads((state / "book.json").read_text()) == book and len(scored) == 12 and len(filled) == 8
    # from day 2 each analyst was shown its own record, and the synthesizer all three
    tasks = {(t["payload"]["part"], t["payload"]["day"]): t["payload"] for t in lines(state / "engine" / "runtime" / "tasks.jsonl")}
    assert tasks[("micro-r1", 1)]["track_record"] is None and tasks[("cio", 1)]["track_record"] is None
    shown = rules.track_record(made, scored[:8])                                   # what was scored by day 3
    assert tasks[("micro-r1", 3)]["track_record"] == json.loads(json.dumps(shown["micro"]))
    assert tasks[("cio", 3)]["track_record"] == json.loads(json.dumps(shown)) and shown["micro"]["scored"] == 4
    assert tasks[("cio", 3)]["book"]["nav"] > 0 and [c["symbol"] for c in tasks[("cio", 3)]["contested"]] == [meta["symbols"][1]]
    assert sum(len(data) for data in tree(state).values()) < 3_000_000               # the state is copied after every call


# -- a live day: the ledger, through the keeper

def fake_claude(folder, replies):
    """A file that stands in for `claude`: it answers a prompt from REPLIES and writes down nothing."""
    folder.mkdir()
    (folder / "replies.json").write_text(json.dumps(replies))
    (folder / "fake.py").write_text(
        "import json, sys\nfrom pathlib import Path\n"
        "prompt = sys.argv[sys.argv.index('-p') + 1]\n"
        "replies = json.loads((Path(__file__).parent / 'replies.json').read_text())\n"
        "reply = next(r['reply'] for r in replies if r['when'] in prompt)\n"
        "print(json.dumps({'result': json.dumps(reply), 'total_cost_usd': 0.01, 'usage': {'input_tokens': 3, 'output_tokens': 5}}))\n")
    run_package.events.run_package._command(folder / "claude", sys.executable, str(folder / "fake.py"))
    return folder / "claude"


def test_live_days_go_through_the_ledger_and_the_failed_call_is_counted(tmp_path, monkeypatch):
    """Two days as a live run is made, with a file as the only `claude` there is. The engine holds
    each call in its sandbox; the keeper in the adapter counts it and writes its line."""
    replies = [reply for day in (1, 2) for reply in recorded(W1 / f"day{day}")]
    fake, ledger = fake_claude(tmp_path / "fake", replies), tmp_path / "ledger.jsonl"
    monkeypatch.setenv("PATH", f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CASE3_LEDGER", str(ledger))
    assert shutil.which("claude") == str(fake)
    account = drive.run_world([sys.executable, str(ADAPTER)], W1, tmp_path / "out", fail_call=2, until_day=2,
                              who="C/test", log=lambda line: None)
    assert account["days_finished"] == [1, 2]
    assert [(c["call"], c["model_calls"], c["usd"]) for c in account["calls"]] == [
        ("01-day1-first", 7, 0.07), ("02-day1-reask", 0, 0.0), ("03-day2-first", 8, 0.07), ("04-day2-reask", 0, 0.0)]
    written = lines(ledger)
    assert [e["who"] for e in written] == [f"C/test/01-day1-first/call{n}" for n in range(1, 8)] + [
        f"C/test/03-day2-first/call{n}" for n in range(1, 9)]
    assert [(e["usd"], e["ok"]) for e in written if e["who"] == "C/test/03-day2-first/call2"] == [(0.0, False)]
    assert all(e["ok"] and e["usd"] == 0.01 for e in written if not e["who"].endswith("03-day2-first/call2"))


# -- how the desk changes

def test_a_part_said_wrong_goes_to_the_tuner_and_an_adopted_prompt_is_the_next_days(tmp_path, monkeypatch):
    """The package's own way to change, on the state the adapter keeps: day 1 is run, its plan is
    said wrong from outside, the tuner proposes a new text for the synthesizer's prompt, the engine
    tries it, a human approves, and day 2's synthesizer is made with it. Nothing else changes."""
    world, state, before = "w1", tmp_path / "state", tree(DESK)
    record = json.loads((EXAMPLES / world / "after-day1" / "days" / "1" / "record.json").read_text())
    left = queue(tmp_path, monkeypatch, replayed(record))
    assert run_package.run_day(INPUTS / world / "day1", state) == 0

    plan = record["synthesis"]
    side = plan["key_conflicts"][0]["sided_with"]
    other = copy.deepcopy(plan)
    for item in other["key_conflicts"]:
        item["sided_with"] = "quant" if item["sided_with"] == side else item["sided_with"]
    old = spec("cio")["act"]["prompt"]
    new = old.replace("Weigh each analyst by its record.", f"Weigh each analyst by its record.\n   {ADDED}")
    assert new != old
    left.write_text(json.dumps([
        {"when": "You improve a debate desk", "reply": {"call": {"tool": "prompt.read", "args": {"name": "cio"}}}},
        {"when": "You improve a debate desk", "reply": {"artifact": {
            "source": "prompts", "name": "cio", "text": new, "reason": "the plan sided with an analyst it should not"}}},
        *({"when": ADDED, "reply": {"artifact": other}} for _ in range(4)),             # with the change
        *({"when": key("cio", 1), "reply": {"artifact": plan}} for _ in range(4))]))    # as things stand
    part = json.loads((state / "days" / "1" / "parts" / "cio.json").read_text())
    empty = tmp_path / "empty-world"
    empty.mkdir()
    with run_package.desk(state, empty) as system:
        error = system.wrong(part["run"], f"the plan sides with {side} on a conflict, and it should not",
                             expect={"artifact": {"key_conflicts": {"has_no": [{"sided_with": side}]}}})
        assert (error["agent"], error["run"]) == ("cio", part["run"])
        tried, = system.fix()
    assert (tried["error"], tried["by"], tried["adopted"]) == (error["id"], "ask.tuner", False)
    assert "promoted to a candidate package" in tried["why"] and tried["question"]
    changed = tree(state / "engine" / "promoted" / tried["proposal"] / "package")
    assert sorted(name for name in changed if changed[name] != before.get(name)) == ["agents/cio.yaml", "cases.yaml"]

    with run_package.desk(state, empty, answers={"adopt_or_rollback": [{"choice": "approve"}]}) as system:
        settled, = system.fix()
        assert (settled["adopted"], settled["source"], settled["name"]) == (True, "prompts", "cio")
        assert ADDED in system.hurm.memory.read("prompts", "cio")
    second = replayed(json.loads((EXAMPLES / world / "after-day2" / "days" / "2" / "record.json").read_text()))
    second[-1]["when"] = ADDED                     # the plan is given only to a prompt that holds the new rule
    left.write_text(json.dumps(second))
    assert run_package.run_day(INPUTS / world / "day2", state) == 0 and json.loads(left.read_text()) == []
    assert (state / "days" / "2" / "done").exists() and tree(DESK) == before


# -- a rule that is added later (bench/case4/change_package.py)

from bench.case4 import change_package  # noqa: E402 - the steps of this part of the file

W2 = INPUTS / "w2"
# Two invented rules about the record, for the path and not for what they ask. Neither has to do
# with how well an analyst called.
HORIZON = '''"""Once any call has been scored, every trade plan names the time horizon weeks."""


def check(record, scores):
    if not scores:
        return []
    plans = (record.get("synthesis") or {}).get("trade_plans") or []
    return ["Trade plan %s has the time horizon %r: once a call has been scored, every plan's time_horizon "
            'is "weeks".' % (plan.get("id"), plan.get("time_horizon"))
            for plan in plans if isinstance(plan, dict) and plan.get("time_horizon") != "weeks"]
'''
NO_NINE = '''def check(record, scores):
    plans = (record.get("synthesis") or {}).get("trade_plans") or []
    return ["The id %s ends in 9." % plan["id"] for plan in plans if str(plan.get("id", "")).endswith("9")]
'''
SHOWS = '''import json


def check(record, scores):
    return [json.dumps({"record": record, "scores": scores})]
'''
REFUSED_FOR = "every plan's time_horizon"       # the check's own words, where a plan it refused is asked for again
WEEKS = 'Once a call has been scored, give every trade plan the time horizon "weeks".'


@pytest.fixture
def desk_copy(tmp_path, monkeypatch):
    """A copy of the package, which the adapter then runs: no test changes the repository's own."""
    package = tmp_path / "package" / "desk-days"
    shutil.copytree(DESK, package)
    monkeypatch.setattr(run_package, "PACKAGE", package)
    return package


def check_file(tmp_path, name, text) -> Path:
    path = tmp_path / "given" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    return path


def in_weeks(plan):
    out = copy.deepcopy(plan)
    for item in out["trade_plans"]:
        item["time_horizon"] = "weeks"
    return out


def kept_days(state, world, days=(1, 2)):
    """A state with the worked example's days, each replayed from its record."""
    for day in days:
        record = json.loads((EXAMPLES / world / f"after-day{day}" / "days" / str(day) / "record.json").read_text())
        Path(os.environ["CASE3_REPLIES"]).write_text(json.dumps(replayed(record)))
        assert run_package.run_day(INPUTS / world / f"day{day}", state) == 0
    return state


def digests(package) -> dict:
    return {t["script"]: t["sha256"] for t in yaml.safe_load((package / "tooluse.yaml").read_text())["tools"]
            if t["kind"] == "script"}


def test_with_no_check_placed_nothing_of_the_package_asks_for_one():
    assert not (DESK / "oracles" / "added").exists() and change_package.placed(DESK) == []
    assert [c["tool"] for c in spec("cio")["evaluate"]["criteria"]] == ["rules.check"]
    assert not change_package.MARK.search(change_package.RUNNER)       # the engine would read a blank into the command


def test_placing_a_check_is_one_step_and_the_same_for_any_file(tmp_path, desk_copy, capsys):
    """The file goes in byte for byte, the tool list names it with its digest, the synthesizer's
    acceptance gains one criterion. Rules 1 to 4, every prompt and every other digest stay."""
    before, given = tree(desk_copy), check_file(tmp_path, "horizon_weeks.py", HORIZON)
    assert change_package.main(["--package", str(desk_copy), "place", str(given)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["placed"] == "oracles/added/horizon_weeks.py" and printed["seconds"] < 5
    assert printed["written"] == ["agents/cio.yaml", "oracles/added/horizon_weeks.py", "tooluse.yaml"]
    after = tree(desk_copy)
    assert sorted(name for name in after if after[name] != before.get(name)) == printed["written"]
    assert after["oracles/added/horizon_weeks.py"] == given.read_bytes() and set(before) <= set(after)
    assert packages.check(packages.read(desk_copy), desk_copy) == []
    now = digests(desk_copy)
    assert {script: digest for script, digest in now.items() if not script.startswith("oracles/added/")} == digests(DESK)
    assert now["oracles/added/horizon_weeks.py"] == hashlib.sha256(given.read_bytes()).hexdigest()
    cio = yaml.safe_load(after["agents/cio.yaml"])
    assert cio["act"]["prompt"] == spec("cio")["act"]["prompt"]
    assert cio["evaluate"]["criteria"] == [*spec("cio")["evaluate"]["criteria"], {
        "id": "added-horizon_weeks", "object": "outcome", "check": "oracle", "tool": "added.horizon_weeks"}]
    tool, = change_package.placed(desk_copy)
    assert tool["argv"] == change_package.ARGV and tool["name"] == "added.horizon_weeks"

    assert change_package.place(given, desk_copy)["written"] == [] and tree(desk_copy) == after      # again: nothing new
    other = check_file(tmp_path, "no_nine.py", NO_NINE)                                              # a second rule
    assert change_package.place(other, desk_copy)["written"] == ["agents/cio.yaml", "oracles/added/no_nine.py", "tooluse.yaml"]
    assert [t["name"] for t in change_package.placed(desk_copy)] == ["added.horizon_weeks", "added.no_nine"]
    assert packages.check(packages.read(desk_copy), desk_copy) == []
    both = tree(desk_copy)
    for name, text in (("notes.py", "this is not Python"), ("other.py", "def test(record, scores):\n    return []\n"),
                       ("bad name.py", NO_NINE), ("No_Nine.py", NO_NINE)):            # the last: a tool name that is taken
        with pytest.raises(change_package.Refused):
            change_package.place(check_file(tmp_path, name, text), desk_copy)
    assert tree(desk_copy) == both and not [name for name in both if name.endswith(".pyc")]


def test_a_check_the_package_cannot_take_is_not_left_half_placed(tmp_path, desk_copy, monkeypatch):
    before = tree(desk_copy)
    monkeypatch.setattr(change_package, "check_package", lambda package: ["the engine says no"])
    with pytest.raises(change_package.Refused, match="the engine says no"):
        change_package.place(check_file(tmp_path, "horizon_weeks.py", HORIZON), desk_copy)
    assert tree(desk_copy) == before and not (desk_copy / "oracles" / "added").exists()


def test_an_added_check_is_given_the_record_as_it_would_be_and_the_scores_of_the_task(tmp_path, desk_copy):
    """The command that runs an added check builds the record as `rules.record_of` does, for a
    whole day, a day with a part missing and a day with no plan, and hands over the score lines."""
    change_package.place(check_file(tmp_path, "shows.py", SHOWS), desk_copy)
    tool, = change_package.placed(desk_copy)
    record = json.loads((EXAMPLES / "w1" / "after-day2" / "days" / "2" / "record.json").read_text())
    scored = (EXAMPLES / "w1" / "after-day2" / "scores.jsonl").read_text()
    files = {name: (W1 / "day2" / name).read_text() for name in run_package.DAY_FILES} | {"scores.jsonl": scored}
    missing = [{"round": "round1", "role": "macro", "agent": "macro-r1", "message": "macro-r1: no accepted result: x"}]

    def seen(round1, plan, failures=None, files=files):
        more = {"failures.json": json.dumps(failures)} if failures else {}
        reason, = change_package.held(tool, files | more, {"round1": round1, "round2": record["round2"]}, plan,
                                      desk_copy / tool["script"])
        return json.loads(reason) if reason.startswith("{") else reason

    def parts(round1, plan):
        return ({f"{role}-r1": round1[role] for role in ROLES} | {f"{role}-r2": record["round2"][role] for role in ROLES}
                | {"cio": plan})

    whole = seen(record["round1"], record["synthesis"])
    assert whole["record"] == record and whole["scores"] == [json.loads(line) for line in scored.splitlines()]
    assert whole["scores"] and whole["record"]["status"] == "success"
    without = record["round1"] | {"macro": None}
    assert seen(without, record["synthesis"], missing)["record"] == rules.record_of("w1-day2", parts(without, record["synthesis"]), missing)
    assert seen(without, record["synthesis"], missing)["record"]["status"] == "degraded"
    assert seen(record["round1"], {"trade_plans": []})["record"] == rules.record_of(
        "w1-day2", parts(record["round1"], {"trade_plans": []}), [])
    assert seen(record["round1"], "no plan")["record"]["status"] == "failed"
    # a task of a later day with no scores in its folder is not judged on none
    assert "holds no scores.jsonl" in seen(record["round1"], record["synthesis"],
                                           files={k: v for k, v in files.items() if k != "scores.jsonl"})
    change_package.place(check_file(tmp_path, "breaks.py", "def check(record, scores):\n    return 1 / 0\n"), desk_copy)
    broken = next(t for t in change_package.placed(desk_copy) if t["name"] == "added.breaks")
    said_so, = change_package.held(broken, files, {}, record["synthesis"], desk_copy / broken["script"])
    assert "breaks.py could not be run on this record: ZeroDivisionError" in said_so


def test_a_plan_that_breaks_an_added_check_is_sent_back_with_what_the_check_said(tmp_path, monkeypatch, desk_copy):
    """Through the engine: on day 1 nothing is scored and the plan is taken; on day 2 the same
    kind of plan is refused by the added check alone, and the second answer is taken."""
    change_package.place(check_file(tmp_path, "horizon_weeks.py", HORIZON), desk_copy)
    state, log = tmp_path / "state", counted(tmp_path, monkeypatch, day=2)
    left = queue(tmp_path, monkeypatch, [])
    kept_days(state, "w1", days=(1,))
    record = json.loads((EXAMPLES / "w1" / "after-day2" / "days" / "2" / "record.json").read_text())
    assert rules.synthesis_reasons(record["synthesis"], record, world_of(tmp_path, W1 / "day2", json.loads(
        (state / "book.json").read_text()))) == []                                  # rules 1 to 4 take it
    left.write_text(json.dumps([*replayed(record), {"when": REFUSED_FOR, "reply": {"artifact": in_weeks(record["synthesis"])}}]))
    before = len(log.log())
    assert run_package.run_day(W1 / "day2", state) == 0 and json.loads(left.read_text()) == []
    assert len(log.log()) - before == 8
    made = json.loads((state / "days" / "2" / "record.json").read_text())
    assert made["synthesis"] == in_weeks(record["synthesis"]) and made["status"] == "success"
    run = json.loads((state / "engine" / "runs" / (json.loads((state / "days" / "2" / "parts" / "cio.json").read_text())["run"] + ".json")).read_text())
    asked = [(call["name"], call["exit"]) for call in run["probe"]["tool_calls"]]
    assert asked == [("rules.check", 0), ("added.horizon_weeks", 1), ("rules.check", 0), ("added.horizon_weeks", 0)]


def test_on_a_day_with_a_part_missing_the_added_check_is_given_the_record_with_its_failures(tmp_path, monkeypatch, desk_copy):
    """The macro view never comes. Asked again, the day is finished without it, and the check sees
    the record as it will be written: degraded, with the failure the adapter names."""
    one_plan = ("def check(record, scores):\n"
                "    plans = (record.get('synthesis') or {}).get('trade_plans') or []\n"
                "    missing = ', '.join(str(f.get('agent')) for f in record['failures'])\n"
                "    return ['The record is %s with %d part missing (%s): name one trade plan at most.'\n"
                "            % (record['status'], len(record['failures']), missing)] if record['failures'] and len(plans) > 1 else []\n")
    change_package.place(check_file(tmp_path, "one_plan.py", one_plan), desk_copy)
    day, state = W1 / "day1", tmp_path / "state"
    fewer = copy.deepcopy(said(day)["cio"])
    del fewer["trade_plans"][1]
    left = queue(tmp_path, monkeypatch, [reply for reply in recorded(day) if reply["when"] != key("macro-r1", 1)] + [
        {"when": "is degraded with 1 part missing (macro-r1)", "reply": {"artifact": fewer}}])
    assert run_package.run_day(day, state) == 1 and run_package.run_day(day, state) == 0
    assert json.loads(left.read_text()) == []
    record = json.loads((state / "days" / "1" / "record.json").read_text())
    assert record["status"] == "degraded" and record["synthesis"] == fewer and record["round1"]["macro"] is None
    assert [(f["round"], f["agent"]) for f in record["failures"]] == [("round1", "macro-r1")]


def test_a_live_run_holds_the_added_check_in_the_engines_sandbox_like_any_oracle(tmp_path, monkeypatch, desk_copy):
    """As a live run is made, with a file as the only `claude`: the command of the added check
    reads the task's folder, the placed file and case 3's reading from where the engine lets it."""
    change_package.place(check_file(tmp_path, "horizon_weeks.py", HORIZON), desk_copy)
    record = json.loads((EXAMPLES / "w1" / "after-day2" / "days" / "2" / "record.json").read_text())
    first = json.loads((EXAMPLES / "w1" / "after-day1" / "days" / "1" / "record.json").read_text())
    replies = [*replayed(first), {"when": REFUSED_FOR, "reply": {"artifact": in_weeks(record["synthesis"])}}, *replayed(record)]
    fake, ledger, state = fake_claude(tmp_path / "fake", replies), tmp_path / "ledger.jsonl", tmp_path / "state"
    monkeypatch.setenv("PATH", f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CASE3_LEDGER", str(ledger))
    monkeypatch.setenv("CASE3_WHO", "C/test")
    for day in (1, 2):
        assert run_package.run_day(W1 / f"day{day}", state) == 0
    assert len(lines(ledger)) == 7 + 8 and all(entry["ok"] for entry in lines(ledger))
    part = json.loads((state / "days" / "2" / "parts" / "cio.json").read_text())
    run = json.loads((state / "engine" / "runs" / f"{part['run']}.json").read_text())
    assert [(call["name"], call["exit"]) for call in run["probe"]["tool_calls"]] == [
        ("rules.check", 0), ("added.horizon_weeks", 1), ("rules.check", 0), ("added.horizon_weeks", 0)]
    assert part["artifact"] == in_weeks(record["synthesis"])
    assert "scores.jsonl" in json.loads((state / "engine" / "runtime" / "inputs" / f"{part['run']}.json").read_text())


def proposed(tmp_path, monkeypatch, package) -> tuple:
    """Up to the question: two states of two worlds built on the package as it was, the check
    placed, and the tuner's change proposed on a copy of the first. (the copy, the second state,
    the new prompt, what `propose` printed, the replies file)."""
    left = queue(tmp_path, monkeypatch, [])
    first, second = kept_days(tmp_path / "first", "w1"), kept_days(tmp_path / "second", "w2")
    kept = tree(first)
    change_package.place(check_file(tmp_path, "horizon_weeks.py", HORIZON), package)
    copied = tmp_path / "copy-of-first"
    shutil.copytree(first, copied)
    day1, day2 = (json.loads((EXAMPLES / "w1" / f"after-day{d}" / "days" / str(d) / "record.json").read_text())["synthesis"]
                  for d in (1, 2))
    old = spec("cio")["act"]["prompt"]
    new = old.replace("Weigh each analyst by its record.", f"Weigh each analyst by its record.\n   {WEEKS}")
    assert new != old
    left.write_text(json.dumps([
        {"when": "You improve a debate desk", "reply": {"call": {"tool": "prompt.read", "args": {"name": "cio"}}}},
        {"when": "You improve a debate desk", "reply": {"artifact": {
            "source": "prompts", "name": "cio", "text": new, "reason": "the plan must name weeks once a call is scored"}}},
        # as things stand: the regression case, then the day's task again, whose first plan the check refuses
        {"when": key("cio", 1), "reply": {"artifact": day1}},
        {"when": key("cio", 2), "reply": {"artifact": day2}},
        {"when": REFUSED_FOR, "reply": {"artifact": in_weeks(day2)}},
        # with the change, twice: the comparison, and the final check
        *({"when": WEEKS, "reply": {"artifact": plan}} for _ in range(2) for plan in (day1, in_weeks(day2)))]))
    out, code = change_package.propose(copied, [1, 2], package)
    assert code == 0 and json.loads(left.read_text()) == [], out
    assert tree(first) == kept                       # the world's own state was not touched: the copy was
    return copied, second, new, out, left


def test_a_kept_run_that_breaks_an_added_check_goes_to_the_tuner_and_a_question_waits(tmp_path, monkeypatch, desk_copy):
    old = spec("cio")["act"]["prompt"]
    copied, _, new, out, left = proposed(tmp_path, monkeypatch, desk_copy)
    placed = tree(desk_copy)
    part = json.loads((copied / "days" / "2" / "parts" / "cio.json").read_text())
    assert [(b["day"], b["run"], list(b["breaks"])) for b in out["breaking_runs"]] == [(2, part["run"], ["added.horizon_weeks"])]
    said_wrong, = out["errors_said"]
    assert (said_wrong["agent"], said_wrong["run"], said_wrong["case"]) == ("cio", part["run"], f"wrong-{part['run']}")
    assert "Trade plan T1 has the time horizon 'days'" in said_wrong["detail"]
    assert said_wrong["expect"] == {"status": "accepted", **change_package.expected(change_package.placed(desk_copy))}
    proposal = out["proposal"]
    assert (proposal["prompt"], proposal["old_text"], proposal["new_text"]) == ("prompts/cio", old, new)
    assert WEEKS in proposal["diff"] and proposal["reason"]
    compared = out["trial_and_gates"]["comparison"]
    assert compared["must_fix"] == [said_wrong["case"]] == compared["fixed"] and compared["regressions"] == []
    assert out["trial_and_gates"]["final_check"]["passed"] and out["tuner_run"]["status"] == "accepted"
    question = out["question"]
    assert question["choices"] == ["approve", "reject"] and question["answer"] is None
    assert (copied / question["file"]).exists() and not list((copied / "engine" / "human").glob("*.answer.json"))
    assert tree(desk_copy) == placed                 # proposing writes nothing into the package
    # asked again, the step calls nothing and says the same
    again, code = change_package.propose(copied, [1, 2], desk_copy)
    assert code == 0 and again["already_asked"] and again["question"] == question and again["proposal"] == proposal


def test_an_approved_change_is_written_into_the_package_and_another_state_follows_it(tmp_path, monkeypatch, desk_copy):
    """The whole path. The change is adopted in the copy it was proposed on and written into the
    package; a state of another world, built on the package as it was, makes its next day's plan
    with the new prompt and is held to the added check. Rules 1 to 4 are as they were."""
    copied, second, new, out, left = proposed(tmp_path, monkeypatch, desk_copy)
    placed = tree(desk_copy)
    settled, code = change_package.settle(copied, "approve", desk_copy)
    assert code == 0 and json.loads(left.read_text()) == [], settled
    assert settled["answer"] == "approve" and settled["state"]["adopted"] and settled["package_changed"] == ["agents/cio.yaml", "cases.yaml"]
    after = tree(desk_copy)
    assert sorted(name for name in after if after[name] != placed.get(name)) == ["agents/cio.yaml", "cases.yaml"]
    assert yaml.safe_load(after["agents/cio.yaml"])["act"]["prompt"] == new
    assert [c["id"] for c in yaml.safe_load(after["cases.yaml"])] == ["w1-day1-plan", out["errors_said"][0]["case"]]
    assert packages.check(packages.read(desk_copy), desk_copy) == []
    for name in ("oracles/rules.py", "oracles/original.py", "tools/quant_block.py"):     # rules 1 to 4, as they were
        assert after[name] == (DESK / name).read_bytes()
    assert {s: d for s, d in digests(desk_copy).items() if not s.startswith("oracles/added/")} == digests(DESK)
    assert original.problems({"source": "prompts", "name": "cio", "text": new}) == []

    # the other world's state has never seen the change; its day 3 follows the package
    with run_package.desk(second, tmp_path) as system:
        pass
    assert WEEKS in json.loads((second / "engine" / "memory" / "prompts.json").read_text())["cio"]["versions"]["v2"]["text"]
    day = W2 / "day3"
    replies = recorded(day, cio=in_weeks(said(day)["cio"]))
    replies[-1]["when"] = WEEKS                       # the plan is given only to a prompt that holds the new text
    left.write_text(json.dumps(replies))
    assert run_package.run_day(day, second) == 0 and json.loads(left.read_text()) == []
    history = json.loads((second / "engine" / "memory" / "prompts.json").read_text())["cio"]
    assert history["current"] == "v2" and history["versions"]["v2"]["by"] == "package"
    part = json.loads((second / "days" / "3" / "parts" / "cio.json").read_text())
    run = json.loads((second / "engine" / "runs" / f"{part['run']}.json").read_text())
    assert [(call["name"], call["exit"]) for call in run["probe"]["tool_calls"]] == [("rules.check", 0), ("added.horizon_weeks", 0)]
    assert (second / "days" / "3" / "done").exists()

    # and the state the change was adopted in goes on with it too
    day = W1 / "day3"
    plan = in_weeks(said(day)["cio"])
    held = next(symbol for symbol, shares in json.loads((copied / "book.json").read_text())["positions"].items() if shares)
    plan["trade_plans"] = [plan["trade_plans"][0] | {"sell_leg": {"symbol": held, "weight_pct": 5, "entry_method": "at the close"},
                                                     "buy_leg": {"symbol": None}}]      # this book has shares to sell
    replies = recorded(day, cio=plan)
    replies[-1]["when"] = WEEKS
    left.write_text(json.dumps(replies))
    assert run_package.run_day(day, copied) == 0 and json.loads(left.read_text()) == []
    assert json.loads((copied / "days" / "3" / "record.json").read_text())["status"] == "success"


def test_a_refused_change_leaves_the_package_as_it_is(tmp_path, monkeypatch, desk_copy):
    copied, _, _, out, left = proposed(tmp_path, monkeypatch, desk_copy)
    placed = tree(desk_copy)
    monkeypatch.delenv("CASE3_REPLIES")               # the answer needs neither a ledger nor replies: no model is called
    settled, code = change_package.settle(copied, "refuse", desk_copy)
    monkeypatch.setenv("CASE3_REPLIES", str(left))
    assert code == 0 and settled["answer"] == "reject" and settled["package_changed"] == [] and tree(desk_copy) == placed
    answer = json.loads((copied / "engine" / "human" / f"{out['question']['id']}.answer.json").read_text())
    assert answer["choice"] == "reject" and json.loads(left.read_text()) == []
    with pytest.raises(change_package.Refused):       # the question is answered: there is none to settle now
        change_package.settle(copied, "approve", desk_copy)


def test_with_no_kept_run_that_breaks_the_check_nothing_is_handed_on(tmp_path, monkeypatch, desk_copy, capsys):
    """Exit 3 and no call: day 1 has no scores, so its plan keeps the invented rule. A state with
    open errors of its days is not used either, unless that is asked for."""
    left = queue(tmp_path, monkeypatch, [])
    state = kept_days(tmp_path / "state", "w1")
    with pytest.raises(change_package.Refused):       # nothing is placed yet
        change_package.propose(state, [1, 2], desk_copy)
    change_package.place(check_file(tmp_path, "horizon_weeks.py", HORIZON), desk_copy)
    capsys.readouterr()
    assert change_package.main(["--package", str(desk_copy), "propose", "--state", str(state), "--days", "1"]) == 3
    printed = json.loads(capsys.readouterr().out)
    assert printed["breaking_runs"] == [] and printed["errors_said"] == [] and "nothing to hand to the tuner" in printed["said"]
    assert not (state / "engine" / "runtime" / "errors.jsonl").exists() and json.loads(left.read_text()) == []
    with run_package.desk(state, tmp_path) as system:
        system.hurm.runtime.record_error({"agent": "macro-r1", "status": "not_accepted", "detail": "a part of a day",
                                          "failed": [], "payload": {}})
    out, code = change_package.propose(state, [1, 2], desk_copy)
    assert code == 4 and [e["agent"] for e in out["open_errors"]] == ["macro-r1"] and out["errors_said"] == []
    assert len(lines(state / "engine" / "runtime" / "errors.jsonl")) == 1 and json.loads(left.read_text()) == []


# -- the package as it is now (projects/desk-days): what was added to it after it was built

ADDED_FILE = "oracles/added/new_rule.py"


def test_the_package_as_it_is_now_is_accepted_whole():
    assert packages.check(packages.read(NOW), NOW) == []
    package = packages.load(NOW)
    assert package["entry"] == "cio"
    assert sorted(a["name"] for a in package["agents"]) == sorted([*ANALYSTS, "cio", "tuner"])
    assert not [name for name in tree(NOW) if "__pycache__" in name or name.endswith(".pyc")]


def test_the_package_as_it_is_now_differs_from_the_one_built_in_four_files():
    built, now = tree(DESK), tree(NOW)
    assert sorted(set(now) - set(built)) == [ADDED_FILE] and set(built) <= set(now)
    assert sorted(name for name in built if now[name] != built[name]) == ["agents/cio.yaml", "cases.yaml", "tooluse.yaml"]
    # rules 1 to 4, the original's text and every other digest are as they were built
    assert {s: d for s, d in digests(NOW).items() if not s.startswith("oracles/added/")} == digests(DESK)
    assert original.problems({"source": "prompts", "name": "cio", "text": yaml.safe_load(now["agents/cio.yaml"])["act"]["prompt"]}) == []


def test_the_check_placed_in_the_package_is_the_experiments_file_byte_for_byte():
    given = (CASE4 / "new_rule.py").read_bytes()
    assert (NOW / ADDED_FILE).read_bytes() == given
    tool, = change_package.placed(NOW)
    assert (tool["name"], tool["script"], tool["sha256"]) == ("added.new_rule", ADDED_FILE, hashlib.sha256(given).hexdigest())
    assert tool["argv"] == change_package.ARGV
    cio = yaml.safe_load((NOW / "agents" / "cio.yaml").read_text())
    assert cio["evaluate"]["criteria"] == [*spec("cio")["evaluate"]["criteria"], {
        "id": "added-new_rule", "object": "outcome", "check": "oracle", "tool": "added.new_rule"}]


def test_the_prompt_now_names_benched_analysts_and_the_case_that_came_with_it_is_kept():
    old = spec("cio")["act"]["prompt"]
    new = yaml.safe_load((NOW / "agents" / "cio.yaml").read_text())["act"]["prompt"]
    assert "Benched analysts." not in old and new.count("Benched analysts.") == 1
    assert "Benched analysts." in re.sub(BLOCK, "", new, flags=re.S)          # outside the original's text
    assert re.findall(BLOCK, new, flags=re.S) == re.findall(BLOCK, old, flags=re.S)
    before, after = ([c["id"] for c in yaml.safe_load((folder / "cases.yaml").read_text())] for folder in (DESK, NOW))
    assert after == [*before, "wrong-cio-0021"]
