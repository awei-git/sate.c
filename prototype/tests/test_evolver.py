"""The Evolver (docs/architect.md §4.4): the fourth role, one agent with one SATE lifecycle.

A built system kept a refused live run as a candidate replay case. The Evolver proposes one change
to the system's package; the change is tried (the package builds, the replay set passes and keeps
every case, the candidate ends as the proposal said, the definition of done is unchanged), the
owner is asked only about a change that passed, and the package is replaced only on approval. Offline: the
Evolver's replies come from a table, the owner's answers from a script."""
import json
import sys
from pathlib import Path

import pytest

from satec import execjson
from satec.build import _front, _modules, _put_back, _set_aside, build
from satec.flow import run

HERE = Path(__file__).resolve().parents[1]
EVO = HERE / "evolver"
sys.path.insert(0, str(HERE / "tests"))
from pkgtext import edit, put, text as package_text, tool  # noqa: E402
from satec.package import files_of, pack  # noqa: E402
from test_build_additions import add_input_check  # noqa: E402
sys.path.insert(0, str(EVO))
import evolver_tools  # noqa: E402

REAL_SANDBOX = evolver_tools._sandbox
MAC_SANDBOX = pytest.mark.skipif(sys.platform != "darwin" or not __import__("shutil").which("sandbox-exec"),
                                 reason="the sandbox is macOS sandbox-exec; elsewhere no live trial runs")


@pytest.fixture(autouse=True)
def _no_live_model(monkeypatch):
    """No test makes a live model call: the live trial's clients are recorded ones (empty unless a
    test gives replies), and its child runs without the sandbox (one test below runs the sandbox)."""
    monkeypatch.setattr(evolver_tools, "_live_clients",
                        lambda doc: {c["id"]: execjson.ReplayClient(c["id"], {})
                                     for c in doc["hurm"]["runtime"]["clients"]})
    monkeypatch.setattr(evolver_tools, "_sandbox", lambda argv, root: list(argv))


def _system(tmp_path, bad_price=True):
    """The storefront sale with the catalog as the owner's per-run input and no input check, built;
    and a candidate: a live run on a catalog with a negative price, refused by the
    checks after the worker's model call. Without BAD_PRICE the catalog is the seed's and the
    reviewer refused it: a candidate whose input a live run can pass (no discount lifts a negative
    price above the margin floor, so the margin report fails every live run on that catalog)."""
    def owner_input(root, index):
        next(s for s in index["memory"]["sources"] if s["id"] == "catalog.json")["supplied_by"] = "owner"
    doc = put(edit(package_text("storefront-sale"), owner_input), tmp_path / "system" / "storefront-sale")
    text = pack(doc, hashes=False)
    built = tmp_path / "system" / "built"
    r = build(doc, built)
    assert r["built"], r
    case = next(c for c in json.loads((built / "regression" / "cases.json").read_text())["cases"]
                if c["id"] == "known-good-accepted")
    replay = execjson.load_replay(built / "regression" / case["replay"])
    # What a live reviewer said about it: the negative price is below every floor.
    review = {"criteria": {"C1": "fail", "C2": "pass", "C3": "pass", "C4": "pass"}, "route": "revise",
              "notes": "C1: mug is below the margin floor; its catalog price is -2400"}
    replay = {n: {k: v * 3 for k, v in t.items()} for n, t in replay.items()}
    replay["model-reviewer"]["reviewer.judge"] = [json.dumps(review)] * 3
    catalog = json.loads((built / "seed" / "catalog.json").read_text())
    if bad_price:
        catalog["items"]["mug"]["price"] = -2400
    work = tmp_path / "live"
    work.mkdir()
    (work / "catalog.json").write_text(json.dumps(catalog))
    names = _modules(execjson.load(built / "project.json"))
    aside, saved = _set_aside(names), list(sys.path)
    try:
        _front(built)
        out = execjson.run(execjson.load(built / "project.json"), repo=built, variables={"workdir": str(work)},
                           clients={n: execjson.ReplayClient(n, t) for n, t in replay.items()})
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    assert not execjson.accepted(out) and out["calls"]
    candidate = tmp_path / "system" / "state" / "evolution" / "candidates" / "001.json"
    candidate.parent.mkdir(parents=True)
    candidate.write_text(json.dumps({"why": "a live run that was not accepted",
                                     "verdict": out["payload"]["verdict"], "lifecycle": out.get("lifecycle"),
                                     "variables": {}, "files": {"catalog.json": json.dumps(catalog)},
                                     "models": {c["id"]: c["model"] for c in
                                                execjson.load(built / "project.json")["hurm"]["runtime"]["clients"]},
                                     "replay": replay}, default=str))
    return doc, built, candidate, text


def _proposal(meta, new, base=None):
    """The proposal's reply: the JSON line, ---, then each file of NEW (a package's text form) that
    differs from BASE, whole (every file when BASE is None)."""
    from satec.package import files_in
    old = {n: t for n, _, t in files_in(base)}
    keep = [(n, f, t) for n, f, t in files_in(new) if old.get(n) != t]
    return json.dumps(meta) + "\n---\n" + "\n".join(f"File: {n}\n{f}\n{t}{f}\n" for n, f, t in keep)


def _input_check(text):
    return edit(text, add_input_check)


def _append(text, path, line):
    """The package with LINE added at the end of the file PATH."""
    def change(root, index):
        (root / path).write_text((root / path).read_text() + line)
    return edit(text, change)


def _evolve(tmp_path, replies, answers, bad_price=True):
    doc, built, candidate, text = _system(tmp_path, bad_price)
    clients = {"model-evolver": execjson.ReplayClient("model-evolver", {"evolver.propose": replies(text)})}
    out = run(execjson.load(EVO / "project.json"), clients=clients, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(doc), "candidate": str(candidate), "built": str(built),
                         "workdir": str(tmp_path / "trial")}, answers=answers)
    return out, doc, built, text, clients


def _adopt(out, doc, built):
    sys.path.insert(0, str(EVO))
    from evolver_tools import adopt
    return adopt(out, doc, built)


def test_the_project_file_is_current_and_conforms():
    import subprocess
    done = subprocess.run([sys.executable, str(EVO / "make.py"), "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
    doc = execjson.load(EVO / "project.json")
    assert execjson.check(doc) == [] and execjson.single_agent(doc)
    assert doc["agents"][0]["role"] == "evolver"


def test_an_input_check_is_tried_approved_and_adopted(tmp_path):
    good = {"change": "add an input check on catalog.json", "why": "a malformed price was caught only after a "
            "model call, with a Python error", "expect": {"accepted": False, "model_calls": 0}}
    out, doc, built, text, _ = _evolve(tmp_path, lambda t: [_proposal(good, _input_check(t), t)],
                                       {"adopt": [{"choice": "approve", "by": "owner"}]})
    life = out["lifecycle"]
    assert life["status"] == "delivered", life
    assert [h["point"] for h in out["human"]] == ["adopt"]
    got = out["payload"]["candidate"]
    assert (got["accepted"], got["model_calls"], got["calls_before"]) == (False, 0, 9)
    assert got["path"]["compared"] == "acceptance only: the record keeps no call outcomes"   # an older record, said
    v = out["payload"]["candidate"]["verdict"]
    assert (v["status"], v["error_class"]) == ("no_output", "input.refused") and "mug" in v["reason"]
    assert pack(doc, hashes=False) == text                     # the run itself writes nothing
    got = _adopt(out, doc, built)
    assert got["adopted"] and got["approved_by"] == "owner"
    assert '"runs": "first"' in (doc / "project.json").read_text()
    backup = doc.with_name("storefront-sale.before-evolve")
    assert sorted(got["files"]) == ["project.json", "tools/input_tools.py"]
    assert (backup / "project.json").read_text() == put(text, tmp_path / "orig").joinpath("project.json").read_text()
    assert not (backup / "tools/input_tools.py").exists()          # a new file: nothing to back up
    assert sorted(str(f.relative_to(backup)) for f in backup.rglob("*") if f.is_file()) == ["project.json"]
    flow_ids = [s["id"] for s in execjson.load(built / "project.json")["flow"]]
    assert "check_catalog" in flow_ids                       # the system was rebuilt from the adopted package


def test_a_change_to_the_definition_of_done_is_never_put_to_the_owner(tmp_path):
    """Day 4 of the trial: the wrong fix is a looser check. It is sent back, not asked about."""
    loose = {"change": "skip unreadable prices", "why": "the checks crashed", "expect": {"accepted": True}}
    good = {"change": "add an input check", "why": "refuse bad input before any model call",
            "expect": {"accepted": False, "model_calls": 0}}

    def replies(t):
        def loosen(root, index):
            checks = root / "trust/checks.py"
            assert "import json" in checks.read_text()
            checks.write_text(checks.read_text().replace("import json", "import json  # skip bad rows", 1))
        return [_proposal(loose, edit(t, loosen), t), _proposal(good, _input_check(t), t)]
    out, doc, _, _, clients = _evolve(tmp_path, replies, {"adopt": [{"choice": "approve", "by": "owner"}]})
    life = out["lifecycle"]
    assert [r["route"] for r in life["rounds"]] == ["revise", "accept"], life
    assert [h["point"] for h in out["human"]] == ["adopt"]          # asked once, about the second proposal
    second = clients["model-evolver"].calls[1]["prompt"]
    assert "definition of done" in second


def test_a_rejected_change_leaves_the_package_as_it_was(tmp_path):
    good = {"change": "add an input check", "why": "x", "expect": {"accepted": False, "model_calls": 0}}
    out, doc, built, text, _ = _evolve(tmp_path, lambda t: [_proposal(good, _input_check(t), t)] * 3,
                                   {"adopt": [{"choice": "reject", "note": "not now"}] * 3})
    assert out["lifecycle"]["status"] != "delivered"
    assert pack(doc, hashes=False) == text and not doc.with_name("storefront-sale.before-evolve").exists()
    import pytest
    with pytest.raises(ValueError, match="not delivered|did not approve"):
        _adopt(out, doc, built)


def test_adopt_writes_only_the_files_that_were_tried_and_approved(tmp_path):
    import pytest
    good = {"change": "add an input check", "why": "x", "expect": {"accepted": False, "model_calls": 0}}
    out, doc, built, text, _ = _evolve(tmp_path, lambda t: [_proposal(good, _input_check(t), t)],
                                       {"adopt": [{"choice": "approve", "by": "owner"}]})
    trial = out["payload"]["trial"]
    assert sorted(trial["files"]) == ["project.json", "tools/input_tools.py"]
    assert "File: tools/input_tools.py" not in trial["diff"] and "tools/input_tools.py (proposed)" in trial["diff"]
    assert "notes.md" not in trial["diff"]                          # the owner sees only the changed files
    tried = Path(trial["doc"])
    changed = tried / "tools/input_tools.py"
    original = changed.read_text()
    changed.write_text(original + "\n# one more line after the approval\n")
    with pytest.raises(ValueError, match="not the file that was tried and approved"):
        _adopt(out, doc, built)
    assert pack(doc, hashes=False) == text
    changed.write_text(original)
    notes = tried / "notes.md"                                       # not part of the change
    notes.write_text(notes.read_text() + "\n- a line nobody approved\n")
    assert _adopt(out, doc, built)["adopted"]
    assert "a line nobody approved" not in (doc / "notes.md").read_text()


def test_adopt_refuses_when_the_package_moved_since_the_trial_and_says_how_to_rerun_it(tmp_path):
    import pytest
    good = {"change": "add an input check", "why": "x", "expect": {"accepted": False, "model_calls": 0}}
    out, doc, built, text, _ = _evolve(tmp_path, lambda t: [_proposal(good, _input_check(t), t)],
                                       {"adopt": [{"choice": "approve", "by": "owner"}]})
    trial = out["payload"]["trial"]
    assert set(trial["base"]) == set(files_of(doc)) and trial["rerun"]["doc"] == str(doc)
    notes = doc / "notes.md"                                       # a file the change does not touch
    notes.write_text(notes.read_text() + "\n- written after the trial\n")
    moved = notes.read_text()
    with pytest.raises(ValueError) as refused:
        _adopt(out, doc, built)
    said = str(refused.value)
    assert said.startswith("not adopted: notes.md changed since the trial")
    assert (f"python -m satec run evolver/project.json --repo evolver --live --state STATE --var doc={doc} "
            f"--var candidate={trial['rerun']['candidate']} --var built={built}") in said
    assert notes.read_text() == moved and not doc.with_name("storefront-sale.before-evolve").exists()
    assert '"runs": "first"' not in (doc / "project.json").read_text()     # nothing was applied
    (doc / "extra.md").write_text("new\n")
    with pytest.raises(ValueError, match="extra.md, notes.md changed since the trial"):
        _adopt(out, doc, built)
    del out["payload"]["trial"]["base"]                          # a trial from before the rule
    with pytest.raises(ValueError, match="did not record the files it started from"):
        _adopt(out, doc, built)


def test_a_proposal_whose_expectation_is_wrong_is_sent_back(tmp_path):
    wrong = {"change": "add an input check", "why": "x", "expect": {"accepted": False, "model_calls": 1}}
    out, *_ = _evolve(tmp_path, lambda t: [_proposal(wrong, _input_check(t), t)] * 3,
                      {"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["human"] == [] and out["lifecycle"]["status"] != "delivered"


def test_a_change_that_shows_no_gain_on_the_candidate_is_sent_back(tmp_path):
    """Replayed on its recorded replies, a refused run stays refused after the same calls when only
    a prompt changed: that proves nothing (compare_baseline, E1: a gain is required)."""
    def replies(t):
        prompt_only = _append(t, "prompts/pricer.md", "Prices are whole cents.\n")
        assert prompt_only != t
        return [_proposal({"change": "note it", "why": "x", "expect": {"accepted": False}}, prompt_only, t)] * 3
    out, *_ = _evolve(tmp_path, replies, {"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["human"] == [] and out["lifecycle"]["status"] != "delivered"
    assert "no gain on the candidate" in json.dumps(out["lifecycle"], default=str)


def test_a_proposal_that_needs_a_live_trial_ends_the_run_in_that_round(tmp_path):
    """Trial b2, day 3: the Evolver said the cause was the brief and knew only a live trial could
    show it, yet spent a second round reaching the same verdict. It now ends in the first."""
    def replies(t):
        prompt_only = _append(t, "prompts/pricer.md", "Prices are whole cents.\n")
        meta = {"change": "say it in the brief", "why": "the cause is the brief", "expect": {"accepted": True},
                "live_trial": True}
        return [_proposal(meta, prompt_only, t)] * 3
    out, _, _, _, clients = _evolve(tmp_path, replies, {"adopt": [{"choice": "approve", "by": "owner"}]})
    life = out["lifecycle"]
    assert [r["route"] for r in life["rounds"]] == ["stop"], life
    assert len(clients["model-evolver"].calls) == 1 and out["human"] == []
    trial = out["payload"]["trial"]
    assert trial["needs_live_trial"] and trial["doc"]
    assert not trial["live"]["gain"] and len(trial["live"]["runs"]) == 1     # the live run failed: no reply


# --- the live trial (WA's rule: at most 3 live runs, $0.10, all 3 accepted for a gain) ------------

PROMPT_ONLY = {"change": "say it in the brief", "why": "the cause is the brief", "expect": {"accepted": True},
               "live_trial": True}


def _prompt_only(t):
    return _append(t, "prompts/pricer.md", "Prices are whole cents.\n")


def _known_good(built, times):
    """The replies of the build's accepted case, each given TIMES over: a model that accepts."""
    case = next(c for c in json.loads((built / "regression" / "cases.json").read_text())["cases"]
                if c["id"] == "known-good-accepted")
    table = execjson.load_replay(built / "regression" / case["replay"])
    return {n: {k: (v if isinstance(v, list) else [v]) * times for k, v in t.items()} for n, t in table.items()}


def _live(monkeypatch, tables, cost=0.0):
    """The live trial's model: recorded replies; COST dollars a call, counted as a live client's."""
    class Priced(execjson.ReplayClient):
        cost_usd = 0.0

        async def generate(self, prompt, system=None, temperature=None):
            reply = await super().generate(prompt, system, temperature)
            self.cost_usd += cost
            return reply
    made = {}

    def clients(doc):
        made.update({c["id"]: Priced(c["id"], tables(doc).get(c["id"], {}), model=c["model"])
                     for c in doc["hurm"]["runtime"]["clients"]})
        return made
    monkeypatch.setattr(evolver_tools, "_live_clients", clients)
    return made


def _evolve_live(tmp_path, monkeypatch, tables, cost=0.0, answers=None):
    holder = {}

    def replies(t):
        holder["text"] = t
        return [_proposal(PROMPT_ONLY, _prompt_only(t), t)] * 3
    built = tmp_path / "system" / "built"
    _live(monkeypatch, lambda doc: tables(built), cost)
    return _evolve(tmp_path, replies, answers or {"adopt": [{"choice": "approve", "by": "owner"}]}, bad_price=False)


def test_the_owner_s_values_are_lines_of_the_evolver_s_budget():
    doc = execjson.load(EVO / "project.json")
    rule = evolver_tools.live_rule(doc["input"]["budget"]["lines"])
    assert rule == {"runs": 3, "cap_usd": 0.10, "accepted": 3}
    assert evolver_tools.live_rule([]) is None
    step = next(s for s in doc["flow"] if s["id"] == "try")
    assert step["args"]["budget"] == "$budget"


def test_a_prompt_change_with_three_accepted_live_runs_is_put_to_the_owner(tmp_path, monkeypatch):
    out, doc, built, text, clients = _evolve_live(tmp_path, monkeypatch, lambda b: _known_good(b, 3), cost=0.002)
    assert out["lifecycle"]["status"] == "delivered", out["lifecycle"]
    assert [h["point"] for h in out["human"]] == ["adopt"]
    live = out["payload"]["trial"]["live"]
    assert live["gain"] and [r["accepted"] for r in live["runs"]] == [True, True, True]
    assert all(r["models"] and r["calls"] >= 1 and r["cost_usd"] > 0 for r in live["runs"])
    assert live["spent_usd"] <= 0.10 and live["rule"] == {"runs": 3, "cap_usd": 0.10, "accepted": 3}
    # each run in its own copy, from the candidate's input; none feeds the next
    trial = tmp_path / "trial" / "live"
    candidate = json.loads((tmp_path / "system" / "state" / "evolution" / "candidates" / "001.json").read_text())
    for n in (1, 2, 3):
        assert (trial / f"run-{n}" / "work" / "catalog.json").read_text() == candidate["files"]["catalog.json"]
        assert (trial / f"run-{n}" / "work" / "outcome.json").is_file()
    assert pack(doc, hashes=False) == text                          # adoption is still the owner's, afterwards
    assert _adopt(out, doc, built)["adopted"]


def test_the_first_refused_live_run_ends_the_trial_with_no_gain(tmp_path, monkeypatch):
    def tables(built):
        t = _known_good(built, 1)
        refuse = json.dumps({"criteria": {"C1": "fail", "C2": "pass", "C3": "pass", "C4": "pass"},
                             "route": "revise", "notes": "C1: mug is below the margin floor"})
        t = {n: {k: v * 4 for k, v in tt.items()} for n, tt in t.items()}
        t["model-reviewer"]["reviewer.judge"] = t["model-reviewer"]["reviewer.judge"][:1] + [refuse] * 3
        return t
    out, *_ = _evolve_live(tmp_path, monkeypatch, tables)
    assert [r["route"] for r in out["lifecycle"]["rounds"]] == ["stop"] and out["human"] == []
    live = out["payload"]["trial"]["live"]
    assert [r["accepted"] for r in live["runs"]] == [True, False] and not live["gain"]
    assert "live run 2 was not accepted" in live["why"]
    assert not (tmp_path / "trial" / "live" / "run-3").exists()


def test_the_spend_cap_ends_the_trial_with_no_gain(tmp_path, monkeypatch):
    out, *_ = _evolve_live(tmp_path, monkeypatch, lambda b: _known_good(b, 3), cost=0.04)
    live = out["payload"]["trial"]["live"]
    assert not live["gain"] and "spend cap $0.10" in live["why"], live["why"]
    assert live["spent_usd"] < 0.10 + 0.04                    # a call is not started once the cap is reached
    assert out["human"] == [] and [r["route"] for r in out["lifecycle"]["rounds"]] == ["stop"]


def test_a_candidate_without_the_state_its_run_started_from_is_not_tried_live(tmp_path):
    from test_build_additions import variant
    built = tmp_path / "built"
    assert build(variant(tmp_path), built)["built"]
    rule = {"runs": 3, "cap_usd": 0.10, "accepted": 3}
    models = {c["id"]: c["model"] for c in execjson.load(built / "project.json")["hurm"]["runtime"]["clients"]}
    got = evolver_tools.live_trial(tmp_path / "live", built, {"files": {"catalog.json": "{}"}, "models": models},
                                   built, rule)
    assert not got["gain"] and got["runs"] == [] and "history.md" in got["why"]
    assert "no live run" in evolver_tools.live_trial(tmp_path / "live", built, {}, built, None)["why"]


def test_restore_keeps_the_state_the_run_started_from_for_the_candidate(tmp_path):
    """A state file changes during a run; the candidate holds it as the run started it."""
    from types import SimpleNamespace

    from satec.flow import candidate
    from test_build_additions import variant
    built = tmp_path / "built"
    build(variant(tmp_path), built, verify=False)
    work = tmp_path / "work"
    work.mkdir()
    (work / "history.md").write_text("# Past sales\n- winter\n")
    names = _modules(execjson.load(built / "project.json"))
    aside, saved = _set_aside(names), list(sys.path)
    try:                                       # this build's tools, not a module of the same name
        _front(built)
        execjson.resolve("storefront_sale_built_tools:restore", built)(work)
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    (work / "history.md").write_text("# Past sales\n- winter\n- today\n")       # the run saves its state

    class Live:
        name = "model-patcher"
    flow = SimpleNamespace(clients={"model-patcher": Live()}, vars={"workdir": str(work)},
                           sys=SimpleNamespace(emit=lambda m: None))
    out = {"payload": {"verdict": {"route": "revise"}},
           "calls": [{"agent": "patcher", "step": "work", "client": "model-patcher", "reply": "x"}]}
    got = json.loads(candidate(out, flow, tmp_path / "state").read_text())
    assert got["files"]["history.md"] == "# Past sales\n- winter\n"


@MAC_SANDBOX
def test_the_sandbox_confines_a_live_run_to_its_directory(tmp_path):
    import subprocess
    root, outside = tmp_path / "run", tmp_path / "outside.txt"
    root.mkdir()
    code = (f"from pathlib import Path\nimport socket\nPath({str(root / 'in.txt')!r}).write_text('x')\n"
            f"try:\n    Path({str(outside)!r}).write_text('x'); print('wrote outside')\n"
            "except PermissionError:\n    print('outside refused')\n"
            "try:\n    socket.create_connection(('127.0.0.1', 9), timeout=2)\n"
            "except PermissionError:\n    print('network refused')\nexcept OSError:\n    print('network open')\n")
    done = subprocess.run(REAL_SANDBOX([sys.executable, "-B", "-c", code], root), capture_output=True, text=True)
    assert done.stdout.split() == ["outside", "refused", "network", "refused"], done.stdout + done.stderr
    assert (root / "in.txt").is_file() and not outside.exists()


@MAC_SANDBOX
def test_a_system_whose_act_tool_writes_outside_is_not_tried_live(tmp_path, monkeypatch):
    """publish_sale given an outbox outside the working directory: the sandbox stops the write (in
    the replay set, before any live run), and the run ends there with that as its outcome."""
    outside = tmp_path / "elsewhere"
    monkeypatch.setattr(evolver_tools, "_sandbox", REAL_SANDBOX)

    def replies(t):
        moved = edit(t, lambda root, index: tool(index, "publish_sale")["args"].update(outbox=str(outside)))
        assert moved != t
        return [_proposal(PROMPT_ONLY, _prompt_only(moved), t)] * 3
    _live(monkeypatch, lambda doc: _known_good(tmp_path / "system" / "built", 3))
    out, *_ = _evolve(tmp_path, replies, {"adopt": [{"choice": "approve", "by": "owner"}]})
    trial = out["payload"]["trial"]
    assert trial["outside"] and not trial["ok"] and trial["live"] is None, trial["failed"]
    assert [r["route"] for r in out["lifecycle"]["rounds"]] == ["stop"] and out["human"] == []
    assert "outside its trial directory" in json.dumps(out["lifecycle"], default=str)
    assert not outside.exists()                                    # nothing was written there


@MAC_SANDBOX
def test_a_live_run_that_writes_outside_ends_the_trial(tmp_path, monkeypatch):
    """The same write, made only in a live run (the trial's run directory is the sandbox's root)."""
    import subprocess
    monkeypatch.setattr(evolver_tools, "_sandbox", REAL_SANDBOX)
    root, outside = tmp_path / "run", tmp_path / "outside.txt"
    root.mkdir()
    code = f"from pathlib import Path\nPath({str(outside)!r}).write_text('x')\n"
    done = subprocess.run(REAL_SANDBOX([sys.executable, "-B", "-c", code], root), capture_output=True, text=True)
    run = {"error": done.stderr.strip().splitlines()[-1], "events": []}
    assert evolver_tools._outside(run) and not outside.exists()


@MAC_SANDBOX
def test_a_trial_runs_whole_in_the_sandbox(tmp_path, monkeypatch):
    """The input-check change of the first test, with the build and its replay set in the sandbox."""
    monkeypatch.setattr(evolver_tools, "_sandbox", REAL_SANDBOX)
    good = {"change": "add an input check on catalog.json", "why": "x", "expect": {"accepted": False, "model_calls": 0}}
    out, *_ = _evolve(tmp_path, lambda t: [_proposal(good, _input_check(t), t)],
                      {"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["lifecycle"]["status"] == "delivered", out["lifecycle"]
    assert (tmp_path / "trial" / "replay-result.json").is_file() and not out["payload"]["trial"]["outside"]


def test_an_example_made_of_the_candidate_s_own_answer_is_flagged():
    """Trial b2, day 3: the Evolver's example in the reporter prompt was the refused run's own
    answer. Three live runs on that input pass whether the format was fixed or the answer copied."""
    old = "# report\n\n## 与上次相比：\n三行：新超标、继续超标、已恢复。\n"
    reply = "## 与上次相比\n新超标：黄金\n继续超标：债券\n已恢复：股票"
    candidate = {"replay": {"model-reporter": {"reporter.work": [reply, reply]}}}
    copied = old + "每一行以“- ”开头，例如：\n- 新超标：黄金\n- 继续超标：债券\n- 已恢复：股票\n"
    assert evolver_tools.copied_answers(old, copied, candidate) == ["已恢复：股票", "新超标：黄金", "继续超标：债券"]
    inline = old + "例如“- 新超标：黄金”“- 已恢复：无”。\n"
    assert evolver_tools.copied_answers(old, inline, candidate) == ["新超标：黄金"]
    other = old + "每一行以“- ”开头，例如：\n- 新超标：现金\n- 继续超标：股票\n- 已恢复：无\n"
    assert evolver_tools.copied_answers(old, other, candidate) == []
    assert evolver_tools.copied_answers(old, old.replace("report", "report (v2)"), candidate) == []


def test_a_proposal_that_copies_the_candidate_s_output_is_sent_back_before_any_live_run(tmp_path, monkeypatch):
    made = _live(monkeypatch, lambda doc: {})

    def replies(t):
        cand = json.loads((tmp_path / "system" / "state" / "evolution" / "candidates" / "001.json").read_text())
        line = cand["replay"]["model-reviewer"]["reviewer.judge"][0]
        meta = {**PROMPT_ONLY, "change": "show the reviewer an example"}
        return [_proposal(meta, _append(t, "notes.md", f"\n- Example: {line}\n"), t)] * 3
    out, *_ = _evolve(tmp_path, replies, {"adopt": [{"choice": "approve", "by": "owner"}]})
    trial = out["payload"]["trial"]
    assert any(f.startswith("an example the change adds copies the refused run's own output") for f in trial["failed"])
    assert trial["live"] is None and not made and out["human"] == []
    assert out["lifecycle"]["rounds"][0]["route"] == "revise"


# The proposal names the files it changes (issue 58, step 2).

def _part(tmp_path, reply):
    doc, built, candidate, text = _system(tmp_path)
    return evolver_tools._replay_part(tmp_path / "trial", doc, reply, candidate, built), doc, text


NOTE = {"change": "a note", "why": "x", "expect": {"accepted": False}}


def test_only_the_files_named_change_and_the_rest_stay_as_they_are(tmp_path):
    reply = json.dumps(NOTE) + "\n---\nFile: notes.md\n```\n# Storefront sale\n\nA new note.\n```\n"
    got, doc, _ = _part(tmp_path, reply)
    assert got["named"] == ["notes.md"]
    assert sorted(got["files"]) == ["notes.md", "project.json"]          # the index's sha256 follows
    assert got["hashes_only"] == ["project.json"] and "project.json (proposed)" not in got["diff"]
    assert "+A new note." in got["diff"] and "notes.md (proposed)" in got["diff"]
    tried = Path(got["doc"])
    for f in ("prompts/pricer.md", "memory/catalog.json", "trust/checks.py"):
        assert (tried / f).read_bytes() == (doc / f).read_bytes()
    assert got["definition_unchanged"] is True


@pytest.mark.parametrize("path", ["../outside.md", "/etc/x", "built/project.json"])
def test_a_path_outside_the_package_is_refused(tmp_path, path):
    reply = json.dumps(NOTE) + f"\n---\nFile: {path}\n```\nx\n```\n"
    got, *_ = _part(tmp_path, reply)
    assert got["ok"] is False and "outside the package" in got["failed"][0]


def test_a_proposal_with_no_file_or_an_unchanged_file_is_sent_back(tmp_path):
    got, *_ = _part(tmp_path, json.dumps(NOTE) + "\n---\nno files here\n")
    assert got["ok"] is False and "names no file" in got["failed"][0]
    doc = tmp_path / "system" / "storefront-sale"
    same = (doc / "notes.md").read_text()
    got = evolver_tools._replay_part(tmp_path / "trial2", doc,
                                     json.dumps(NOTE) + f"\n---\nFile: notes.md\n```\n{same}```\n",
                                     tmp_path / "system/state/evolution/candidates/001.json", tmp_path / "system/built")
    assert any("leaves every file it names as it is" in f for f in got["failed"])


@pytest.mark.parametrize("path", ["trust/known-good/banner.txt", "trust/test_sale_tools.py", "trust/checks.py"])
def test_a_change_to_any_trust_file_touches_the_definition_of_done(tmp_path, path):
    doc, built, candidate, text = _system(tmp_path)
    body = (doc / path).read_text() + "\n"
    reply = json.dumps(NOTE) + f"\n---\nFile: {path}\n````\n{body}````\n"
    got = evolver_tools._replay_part(tmp_path / "trial", doc, reply, candidate, built)
    assert got["definition_unchanged"] is False
    assert any("definition of done" in f and path.split("/", 1)[1].rsplit("/", 1)[-1] in f for f in got["failed"]), got["failed"]


def test_a_change_to_the_criteria_touches_the_definition_of_done(tmp_path):
    doc, built, candidate, text = _system(tmp_path)
    index = json.loads((doc / "project.json").read_text())
    index["input"]["criteria"][0]["statement"] += " (or close to it)"
    reply = json.dumps(NOTE) + "\n---\nFile: project.json\n```json\n" + json.dumps(index, indent=2) + "\n```\n"
    got = evolver_tools._replay_part(tmp_path / "trial", doc, reply, candidate, built)
    assert got["definition_unchanged"] is False and any("the criteria" in f for f in got["failed"])


def test_a_file_the_proposal_removes_is_removed_and_shown(tmp_path):
    doc, built, candidate, text = _system(tmp_path)
    index = json.loads((doc / "project.json").read_text())
    index["input"]["notes"] = None
    meta = {**NOTE, "remove": ["notes.md"]}
    reply = json.dumps(meta) + "\n---\nFile: project.json\n```json\n" + json.dumps(index, indent=2) + "\n```\n"
    got = evolver_tools._replay_part(tmp_path / "trial", doc, reply, candidate, built)
    assert got["files"]["notes.md"] is None and not (Path(got["doc"]) / "notes.md").exists()
    assert "notes.md (now)" in got["diff"] and got["definition_unchanged"] is True
    approved = {"lifecycle": {"status": "delivered"},
                "payload": {"trial": got, "approval": {"choice": "approve", "by": "owner"}}}
    done = _adopt(approved, doc, built)
    assert done["adopted"], done
    assert not (doc / "notes.md").exists() and json.loads((doc / "project.json").read_text())["input"]["notes"] is None
    backup = doc.with_name("storefront-sale.before-evolve")
    assert (backup / "notes.md").read_text().startswith("# ") and (backup / "project.json").is_file()


# --- the owner's correction of a delivered run ------------------------------------------------------

def _delivered(tmp_path):
    """The storefront sale built, and one delivered run of it (the known-good case, accepted with no
    round sent back) kept in STATE/evolution/runs/ as a live run leaves it."""
    from types import SimpleNamespace

    from satec.flow import candidate
    doc = put(package_text("storefront-sale"), tmp_path / "system" / "storefront-sale")
    built = tmp_path / "system" / "built"
    assert build(doc, built)["built"]
    project = execjson.load(built / "project.json")
    work = tmp_path / "live"
    work.mkdir()
    names = _modules(project)
    aside, saved = _set_aside(names), list(sys.path)
    try:
        _front(built)
        out = execjson.run(project, repo=built, variables={"workdir": str(work)},
                           clients={n: execjson.ReplayClient(n, t) for n, t in _known_good(built, 1).items()})
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    assert execjson.accepted(out)

    class Live:
        def __init__(self, model):
            self.model = model
    flow = SimpleNamespace(clients={c["id"]: Live(c["model"]) for c in project["hurm"]["runtime"]["clients"]},
                           vars={"workdir": str(work)}, sys=SimpleNamespace(emit=lambda m: None), doc=project)
    state = tmp_path / "system" / "state"
    assert candidate(out, flow, state) is None                    # delivered: no candidate, a record
    return doc, built, state, project, out, flow


def test_a_delivered_run_is_kept_for_a_later_correction(tmp_path):
    from satec.flow import KEEP_DELIVERED, candidate
    _, _, state, _, out, flow = _delivered(tmp_path)
    rec = json.loads((state / "evolution" / "runs" / "001.json").read_text())
    assert rec["accepted"] and rec["corrected"] is None and rec["sent_back_by"] == []
    assert set(rec["outputs"]) == {"discounts.json", "banner.txt"} and "catalog.json" in rec["files"]
    assert not (state / "evolution" / "candidates").exists()
    for _ in range(KEEP_DELIVERED + 2):
        candidate(out, flow, state)
    kept = sorted(p.name for p in (state / "evolution" / "runs").glob("*.json"))
    assert len(kept) == KEEP_DELIVERED and kept[0] == "004.json" and kept[-1] == f"{KEEP_DELIVERED + 3:03d}.json"


def test_only_an_authority_that_holds_correction_files_one(tmp_path):
    from satec.correct import correct, counted, runs
    _, _, state, project, _, _ = _delivered(tmp_path)
    owner = project["hurm"]["human"]["authorities"][0]["id"]
    with pytest.raises(PermissionError, match="does not hold the right correction"):
        correct(project, state, "1", "someone-else", "wrong")
    with pytest.raises(ValueError, match="say what was wrong"):
        correct(project, state, "1", owner, " ")
    with pytest.raises(ValueError, match="no delivered run 7"):
        correct(project, state, "7", owner, "wrong")
    other = tmp_path / "x.txt"
    other.write_text("x")
    with pytest.raises(ValueError, match="not a file the run produced"):
        correct(project, state, "1", owner, "wrong", expected=[f"catalog.json={other}"])
    assert [counted(r) for _, r in runs(state)] == [True]


def test_a_correction_is_a_human_record_and_makes_the_run_a_candidate(tmp_path):
    from satec.correct import correct, counted, runs
    _, _, state, project, _, _ = _delivered(tmp_path)
    owner = project["hurm"]["human"]["authorities"][0]["id"]
    real = tmp_path / "real-catalog.json"
    real.write_text(json.dumps({"items": {"mug": {"price": 1500, "cost": 600}}}))
    right = tmp_path / "discounts.json"
    right.write_text(json.dumps({"mug": 10}))
    hpath, cpath = correct(project, state, "001", owner, "我的目录里只有马克杯，折扣不对",
                           inputs=[f"catalog.json={real}"], expected=[f"discounts.json={right}"])
    human = json.loads(hpath.read_text())
    assert (human["point"], human["right"], human["authority"]) == ("correction", "correction", owner)
    assert human["run"] == "001" and human["note"].startswith("我的目录")
    cand = json.loads(cpath.read_text())
    assert cand["accepted"] is False and cand["corrected"]["note"] == human["note"]
    assert cand["files"]["catalog.json"] == real.read_text()               # the input as the owner supplied it
    assert cand["corrected"]["expected"] == {"discounts.json": right.read_text()}
    assert cand["replay"] and cand["outputs"]["discounts.json"]          # what the run produced then
    assert [counted(r) for _, r in runs(state)] == [False]               # no longer counted as accepted
    with pytest.raises(ValueError, match="corrected already"):
        correct(project, state, "1", owner, "again")


def test_the_correct_command_lists_and_files(tmp_path, capsys):
    from satec.correct import main
    doc, built, state, project, _, _ = _delivered(tmp_path)
    assert main([str(built / "project.json"), "--state", str(state)]) == 0
    assert "1 delivered runs kept, 1 counted as accepted" in capsys.readouterr().out
    owner = project["hurm"]["human"]["authorities"][0]["id"]
    assert main([str(built / "project.json"), "1", "--state", str(state), "--by", "nobody", "--note", "x"]) == 2
    assert main([str(built / "project.json"), "1", "--state", str(state), "--by", owner, "--note", "wrong"]) == 0
    assert "candidate for the Evolver" in capsys.readouterr().out


def _corrected(tmp_path, expected=None, note="the banner promised a sale the owner never planned"):
    from satec.correct import correct
    doc, built, state, project, _, _ = _delivered(tmp_path)
    pairs = []
    for name, text in (expected or {}).items():
        f = tmp_path / f"expected-{name}"
        f.write_text(text)
        pairs.append(f"{name}={f}")
    _, cpath = correct(project, state, "1", project["hurm"]["human"]["authorities"][0]["id"],
                       note, expected=pairs)
    return doc, built, cpath


def test_a_correction_with_the_right_json_output_is_checked_deterministically(tmp_path, monkeypatch):
    doc, built, cpath = _corrected(tmp_path)
    produced = json.loads(cpath.read_text())["outputs"]["discounts.json"]
    doc, built, cpath = _corrected(tmp_path / "b", {"discounts.json": produced})
    _live(monkeypatch, lambda d: _known_good(built, 3))
    rule = {"runs": 3, "cap_usd": 0.10, "accepted": 3}
    live = evolver_tools.live_trial(tmp_path / "t1", built, json.loads(cpath.read_text()), built, rule)
    assert live["gain"] and all(r["matches_correction"] == {"discounts.json": True} for r in live["runs"])
    assert "owner_judges" not in live and all(r["outputs"]["discounts.json"] for r in live["runs"])
    doc, built, cpath = _corrected(tmp_path / "c", {"discounts.json": json.dumps({"mug": 99})})
    _live(monkeypatch, lambda d: _known_good(built, 3))
    live = evolver_tools.live_trial(tmp_path / "t2", built, json.loads(cpath.read_text()), built, rule)
    assert not live["gain"] and "is not the one the owner's correction gives" in live["why"]


def test_where_no_file_can_be_compared_the_owner_judges_at_adopt(tmp_path, monkeypatch):
    doc, built, cpath = _corrected(tmp_path, {"banner.txt": "Spring sale: 10% off mugs\n"})
    _live(monkeypatch, lambda d: _known_good(built, 3))
    rule = {"runs": 3, "cap_usd": 0.10, "accepted": 3}
    live = evolver_tools.live_trial(tmp_path / "t", built, json.loads(cpath.read_text()), built, rule)
    assert live["gain"] and "banner.txt" in live["owner_judges"]
    doc, built, cpath = _corrected(tmp_path / "b")
    _live(monkeypatch, lambda d: _known_good(built, 3))
    live = evolver_tools.live_trial(tmp_path / "t2", built, json.loads(cpath.read_text()), built, rule)
    assert live["gain"] and "prove nothing on their own" in live["owner_judges"]


def test_the_evolver_tries_a_corrected_run_live_and_shows_the_owner_the_correction(tmp_path, monkeypatch):
    doc, built, cpath = _corrected(tmp_path)
    _live(monkeypatch, lambda d: _known_good(built, 3))
    text = pack(doc, hashes=False)
    clients = {"model-evolver": execjson.ReplayClient(
        "model-evolver", {"evolver.propose": [_proposal(PROMPT_ONLY, _prompt_only(text), text)] * 3})}
    out = run(execjson.load(EVO / "project.json"), clients=clients, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(doc), "candidate": str(cpath), "built": str(built),
                         "workdir": str(tmp_path / "trial")}, answers={"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["lifecycle"]["status"] == "delivered", out["lifecycle"]
    prompt = clients["model-evolver"].calls[0]["prompt"]
    assert "the banner promised a sale the owner never planned" in prompt      # the Evolver reads it
    trial = out["payload"]["trial"]
    assert trial["correction"]["note"] == "the banner promised a sale the owner never planned"
    assert trial["correction"]["produced_then"]["banner.txt"]
    assert trial["live"]["gain"] and "prove nothing on their own" in trial["live"]["owner_judges"]
    q = next(json.loads(p.read_text()) for p in (tmp_path / "evo-state" / "human").glob("*.question.json"))
    shown = json.dumps(q, ensure_ascii=False)
    assert "the banner promised a sale" in shown and "banner.txt" in shown and "owner_judges" in shown


def test_a_correction_the_criteria_missed_ends_the_run_and_says_so(tmp_path, monkeypatch):
    doc, built, cpath = _corrected(tmp_path)
    meta = {"change": "none", "why": "the criteria allow any banner", "expect": {"accepted": True},
            "criteria_missed": "the criteria never say the banner must match a sale you planned"}
    clients = {"model-evolver": execjson.ReplayClient("model-evolver",
                                                      {"evolver.propose": [json.dumps(meta) + "\n---\n"] * 3})}
    out = run(execjson.load(EVO / "project.json"), clients=clients, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(doc), "candidate": str(cpath), "built": str(built),
                         "workdir": str(tmp_path / "trial")}, answers={})
    assert [r["route"] for r in out["lifecycle"]["rounds"]] == ["stop"] and out["human"] == []
    assert len(clients["model-evolver"].calls) == 1
    trial = out["payload"]["trial"]
    assert trial["criteria_missed"].startswith("the criteria never say")
    assert "The Evolver changes no criterion or check" in trial["failed"][0]


def test_an_example_made_of_the_owner_s_expected_output_is_flagged():
    candidate = {"replay": {}, "corrected": {"expected": {"banner.txt": "Spring sale: 10% off every mug\n"}}}
    old = "Write the banner.\n"
    assert evolver_tools.copied_answers(old, old + "Example: Spring sale: 10% off every mug\n", candidate)


def test_a_rejection_at_a_gate_that_guards_an_act_tool_is_passed_for_the_trial_only():
    """A built system's gate before an act tool (go-live before publish_sale): a recorded
    rejection cannot stand in a trial of the changed system; the run goes on, for the trial only,
    and that is allowed only because a live run is confined to its directory (no sandbox: no run)."""
    doc = {"hurm": {"human": {"gates": [{"id": "go-live", "on_timeout": "freeze", "rule": None}]}}}
    got = evolver_tools.trial_answers({"answers": {"go-live": [{"choice": "reject", "note": "not this week"}]}}, doc)
    first = got["go-live"][0]
    assert first["choice"] == "approve" and first["trial_only"] and first["by"] == evolver_tools.TRIAL_ONLY
    assert len(got["go-live"]) == 1 + evolver_tools.EXTRA_TRIAL_ANSWERS
    assert evolver_tools.owner_said({"answers": {"go-live": [{"choice": "reject", "note": "not this week"}]}}) \
        == ["go-live: not this week"]


def test_a_live_trial_also_runs_the_other_candidates_of_the_state(tmp_path, monkeypatch):
    doc, built, cpath = _corrected(tmp_path)
    produced = json.loads(cpath.read_text())["outputs"]["discounts.json"]
    doc, built, cpath = _corrected(tmp_path / "b", {"discounts.json": produced})
    rule = {"runs": 3, "cap_usd": 0.10, "accepted": 3}
    other = json.loads(cpath.read_text())
    (cpath.parent / "007.json").write_text(json.dumps(other))
    (cpath.parent / "008.json").write_text(json.dumps({**other, "models": {"model-x": "other"}}))
    others = evolver_tools.other_cases(cpath)
    assert [o["case"] for o in others] == ["008.json", "007.json"]
    _live(monkeypatch, lambda d: _known_good(built, 3))
    live = evolver_tools.live_trial(tmp_path / "t1", built, json.loads(cpath.read_text()), built, rule, others=others)
    assert live["gain"] and [r["case"] for r in live["runs"]] == ["the candidate", "007.json", "the candidate"]
    assert live["skipped"][0].startswith("008.json: the candidate's model is not the system's")
    wrong = {**other, "corrected": {**other["corrected"], "expected": {"discounts.json": json.dumps({"mug": 99})}}}
    (cpath.parent / "007.json").write_text(json.dumps(wrong))
    _live(monkeypatch, lambda d: _known_good(built, 3))
    live = evolver_tools.live_trial(tmp_path / "t2", built, json.loads(cpath.read_text()), built, rule,
                                    others=evolver_tools.other_cases(cpath))
    assert not live["gain"] and live["why"].endswith("(from the other candidate 007.json)")
    assert len(live["runs"]) == 2


def test_the_package_sets_how_many_delivered_runs_are_kept(tmp_path):
    from satec.flow import KEEP_DELIVERED, candidate, keep_delivered
    _, _, state, project, out, flow = _delivered(tmp_path)
    assert keep_delivered(project) == KEEP_DELIVERED == 30          # the package sets none: the default
    pkg = put(edit(package_text("storefront-sale"),
                   lambda root, index: index["memory"].update(keep_delivered=2)), tmp_path / "p")
    r = build(pkg, tmp_path / "b")
    assert r["built"] and not any("delivered-runs" in a["field"] for a in r["assumptions"])
    two = execjson.load(tmp_path / "b" / "project.json")
    assert keep_delivered(two) == 2
    flow.doc = two
    for _ in range(4):
        candidate(out, flow, state)
    assert sorted(p.name for p in (state / "evolution" / "runs").glob("*.json")) == ["004.json", "005.json"]
    bad = put(edit(package_text("storefront-sale"),
                   lambda root, index: index["memory"].update(keep_delivered=0)), tmp_path / "bad")
    r = build(bad, tmp_path / "bad-b")
    assert not r["built"] and any("memory.keep_delivered: at least 1" in n["what"] for n in r["needs_human"])


def test_a_change_with_criteria_missed_is_tried_and_the_owner_still_reads_it(tmp_path, monkeypatch):
    """The owner's note says a criterion is wrong; the Evolver fixes the prompt and says, beside it,
    that the criterion was left alone. Both reach the owner at adopt."""
    doc, built, cpath = _corrected(tmp_path)
    _live(monkeypatch, lambda d: _known_good(built, 3))
    text = pack(doc, hashes=False)
    meta = {**PROMPT_ONLY, "criteria_missed": "C2 still asks for the exact phrase; only you can change that"}
    clients = {"model-evolver": execjson.ReplayClient(
        "model-evolver", {"evolver.propose": [_proposal(meta, _prompt_only(text), text)] * 3})}
    out = run(execjson.load(EVO / "project.json"), clients=clients, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(doc), "candidate": str(cpath), "built": str(built),
                         "workdir": str(tmp_path / "trial")}, answers={"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["lifecycle"]["status"] == "delivered", out["lifecycle"]
    assert out["payload"]["trial"]["criteria_missed"].startswith("C2 still asks")
    q = next(json.loads(p.read_text()) for p in (tmp_path / "evo-state" / "human").glob("*.question.json"))
    assert "C2 still asks for the exact phrase" in json.dumps(q, ensure_ascii=False)


# A recorded owner's note that says the check itself is wrong (a fixed phrase it does not want).
CHECK_IS_WRONG = ("只要清楚地请客户提供订单号就行，不需要一字不差的固定短语。")
SAID = "C2 asks for the exact phrase; the owner wants a clear request for the order id in any words"


def test_the_criterion_the_owner_says_is_wrong_is_the_outcome(tmp_path):
    doc, built, cpath = _corrected(tmp_path, note=CHECK_IS_WRONG)
    meta = {"change": "none", "why": "the check needs the literal phrase", "expect": {"accepted": True},
            "criteria_missed": SAID}
    clients = {"model-evolver": execjson.ReplayClient("model-evolver",
                                                      {"evolver.propose": [json.dumps(meta) + "\n---\n"] * 3})}
    out = run(execjson.load(EVO / "project.json"), clients=clients, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(doc), "candidate": str(cpath), "built": str(built),
                         "workdir": str(tmp_path / "trial")}, answers={})
    assert CHECK_IS_WRONG in clients["model-evolver"].calls[0]["prompt"]   # the note is read, as written
    stop = json.dumps(out["lifecycle"]["rounds"][-1]["why"], ensure_ascii=False)
    assert f"the criteria: {SAID}" in stop and "through the architect, with the criteria approved again" in stop


def test_the_criterion_stays_the_outcome_when_a_change_beside_it_has_no_gain(tmp_path, monkeypatch):
    """The Evolver names the wrong check and also changes a prompt; the live trial shows no gain. The
    owner reads the criterion first, then what the change did: not a bare "no gain"."""
    doc, built, cpath = _corrected(tmp_path, note=CHECK_IS_WRONG)

    def tables(b):
        t = {n: {k: v * 4 for k, v in tt.items()} for n, tt in _known_good(built, 1).items()}
        refuse = json.dumps({"criteria": {"C1": "fail", "C2": "pass", "C3": "pass", "C4": "pass"},
                             "route": "revise", "notes": "C1: not the phrase"})
        t["model-reviewer"]["reviewer.judge"] = [refuse] * 4
        return t
    _live(monkeypatch, tables)
    text = pack(doc, hashes=False)
    meta = {**PROMPT_ONLY, "criteria_missed": SAID}
    clients = {"model-evolver": execjson.ReplayClient(
        "model-evolver", {"evolver.propose": [_proposal(meta, _prompt_only(text), text)] * 3})}
    out = run(execjson.load(EVO / "project.json"), clients=clients, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(doc), "candidate": str(cpath), "built": str(built),
                         "workdir": str(tmp_path / "trial")}, answers={})
    assert [r["route"] for r in out["lifecycle"]["rounds"]] == ["stop"] and out["human"] == []
    v1 = out["lifecycle"]["rounds"][-1]["why"]["V1"]
    assert v1.index(f"the criteria: {SAID}") < v1.index("the change tried beside it"), v1
    assert "no gain" in v1.split("the change tried beside it", 1)[1]
