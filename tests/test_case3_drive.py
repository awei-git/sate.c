"""The driver of case 3, the adapter for column E, and the folder E's session is given.

No test here calls a model: a system under test is a few lines written for the test, and its
model calls are recorded replies.
"""
import json
import re
import sys
import textwrap

import pytest
from conftest import ROOT

from bench.case3 import drive, run_scratch, scratch_session

CASE3 = ROOT / "bench" / "case3"
D1 = CASE3 / "debug" / "inputs" / "d1"


def system(tmp_path, body: str):
    """A folder with a run.py whose main part is BODY (it has `state`, `out`, `call_model`)."""
    folder = tmp_path / "system"
    folder.mkdir()
    (folder / "run.py").write_text(textwrap.dedent("""\
        import json, sys
        from pathlib import Path
        import call_model
        state, out = Path(sys.argv[1]), Path(sys.argv[3])
        """) + textwrap.dedent(body))
    return folder


def replies(tmp_path, monkeypatch, entries):
    path = tmp_path / "replies.json"
    path.write_text(json.dumps(entries))
    monkeypatch.setenv("CASE3_REPLIES", str(path))
    monkeypatch.delenv("CASE3_LEDGER", raising=False)
    return path


# --- the order of runs ---

def test_each_state_starts_one_column_later():
    turns = drive.order(["s1", "s2", "s3"], 2)
    firsts = [next(c for s, r, c in turns if s == state and r == 1) for state in ("s1", "s2", "s3")]
    assert firsts == ["A", "B", "C"]
    assert [t for t in turns if t[0] == "s2" and t[1] == 1] == [("s2", 1, c) for c in "BCDEA"]


def test_every_column_runs_every_state_the_same_number_of_times():
    turns = drive.order(["s1", "s2", "s3", "s4", "s5"], 2)
    assert len(turns) == 50 and len(set(turns)) == 50
    assert {c: sum(1 for t in turns if t[2] == c) for c in drive.COLUMNS} == dict.fromkeys(drive.COLUMNS, 10)
    assert {c: sum(1 for i in range(0, 50, 5) if turns[i + 4][2] == c) for c in drive.COLUMNS} == dict.fromkeys(drive.COLUMNS, 2)


# --- the lock ---

def test_the_lock_names_a_file_that_changed(tmp_path, monkeypatch):
    monkeypatch.setattr(drive, "LOCK", tmp_path / "LOCK.json")
    assert drive.differences() == ["there is no LOCK.json"]
    held = drive.locked()
    drive.LOCK.write_text(json.dumps(held))
    assert drive.differences() == []
    held["case"]["bench/case3/judge.py"] = "0" * 64
    held["columns"]["C"]["projects/debate-desk/agents/cio.yaml"] = "0" * 64
    held["limits"]["cap_usd"] = 1
    drive.LOCK.write_text(json.dumps(held))
    assert drive.differences() == ["columns.C: projects/debate-desk/agents/cio.yaml", "case.bench/case3/judge.py",
                                   "limits.cap_usd"]


def test_the_lock_holds_every_file_of_the_package_and_the_cases_own_code():
    held = drive.locked()
    package = {str(p.relative_to(ROOT)) for p in (ROOT / "projects" / "debate-desk").rglob("*")
               if p.is_file() and "__pycache__" not in p.parts}
    assert set(held["columns"]["C"]) == package and len(package) > 10
    assert set(held["case"]) == {f"bench/case3/{name}" for name in drive.COMMON}
    assert {"drive.py", "judge.py", "check.py", "reading.py", "make.py", "README.md", "call_model.py"} <= set(drive.COMMON)
    assert held["models"]["small"]["model"] == drive.call_model.MODEL


# --- the sealed batch ---

def test_the_same_seed_gives_the_same_bytes_and_another_seed_does_not(tmp_path):
    used = drive.generate("abc:word:123", "2026-12-20", tmp_path / "one")
    assert used.startswith("abc:word:123")
    drive.generate(used, "2026-12-20", tmp_path / "two")
    drive.generate("abc:word:124", "2026-12-20", tmp_path / "three")
    assert drive.same_bytes(tmp_path / "one", tmp_path / "two")
    assert not drive.same_bytes(tmp_path / "one", tmp_path / "three")
    assert sorted(p.name for p in (tmp_path / "one" / "inputs").iterdir()) == list(drive.SEALED_STATES)


def test_the_sealed_batch_is_not_run_when_a_file_differs_from_the_lock(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(drive, "LOCK", tmp_path / "LOCK.json")
    held = drive.locked()
    held["case"]["bench/case3/judge.py"] = "0" * 64
    drive.LOCK.write_text(json.dumps(held))
    monkeypatch.setenv("CASE3_REPLIES", str(tmp_path / "none.json"))
    with pytest.raises(SystemExit):
        drive.main(["run", "--results", str(tmp_path / "results")])
    assert "differs from LOCK.json" in capsys.readouterr().err
    assert not (tmp_path / "results").exists()


def sealed(tmp_path, monkeypatch, seed="abc:word:123"):
    """A lock and a sealed batch that agree, in a folder of the test's own."""
    held = drive.locked()
    monkeypatch.setattr(drive, "HERE", tmp_path)
    monkeypatch.setattr(drive, "LOCK", tmp_path / "LOCK.json")
    monkeypatch.setattr(drive, "SEED", tmp_path / "sealed" / "SEED.json")
    monkeypatch.setattr(drive, "lock_commit", lambda: "abc")
    monkeypatch.setattr(drive, "locked", lambda: held)
    drive.LOCK.write_text(json.dumps(drive.locked()))
    used = drive.generate(seed, "2026-12-20", tmp_path / "sealed")
    drive.SEED.write_text(json.dumps({"lock_commit": "abc", "string": "word", "comment_id": "123",
                                      "as_of": "2026-12-20", "seed": used}))
    (tmp_path / "ledger.jsonl").write_text("")
    monkeypatch.setenv("CASE3_LEDGER", str(tmp_path / "ledger.jsonl"))
    monkeypatch.delenv("CASE3_REPLIES", raising=False)
    monkeypatch.delenv("SATEC_SRC", raising=False)
    monkeypatch.setattr(drive, "estimate", lambda *a: 0.0)
    ran = []
    monkeypatch.setattr(drive, "run_batch", lambda *a, **k: ran.append((a, k)) or 0)
    return ran


def refused(capsys, *argv):
    with pytest.raises(SystemExit):
        drive.main(["run", *argv])
    return capsys.readouterr().err


def test_the_sealed_batch_runs_when_everything_agrees(tmp_path, monkeypatch):
    ran = sealed(tmp_path, monkeypatch)
    assert drive.main(["run", "--results", str(tmp_path / "results")]) == 0
    (batch, results, runs, columns), named = ran[0]
    assert (runs, columns, named["states"]) == (2, drive.COLUMNS, list(drive.SEALED_STATES))
    assert not (tmp_path / "results" / "sealed" / ".running").exists()
    assert json.loads((tmp_path / "results" / "sealed" / "STARTED.json").read_text())["lock_commit"] == "abc"
    assert drive.main(["run", "--results", str(tmp_path / "results")]) == 0 and len(ran) == 2      # a restart


def test_the_sealed_batch_is_run_live_and_never_on_recorded_replies(tmp_path, monkeypatch, capsys):
    ran = sealed(tmp_path, monkeypatch)
    monkeypatch.setenv("CASE3_REPLIES", str(tmp_path / "none.json"))
    assert "run live" in refused(capsys, "--results", str(tmp_path / "results")) and not ran
    monkeypatch.delenv("CASE3_REPLIES")
    monkeypatch.delenv("CASE3_LEDGER")
    with pytest.raises(SystemExit):
        drive.main(["run", "--results", str(tmp_path / "results")])
    assert not ran


def test_sealed_results_the_driver_did_not_start_are_refused(tmp_path, monkeypatch, capsys):
    ran = sealed(tmp_path, monkeypatch)
    planted = tmp_path / "results" / "sealed" / "C" / "s1-1"
    planted.mkdir(parents=True)
    (planted / "run.json").write_text('{"exit": "record"}')
    assert "did not start" in refused(capsys, "--results", str(tmp_path / "results")) and not ran
    (tmp_path / "results" / "sealed" / "STARTED.json").write_text('{"lock_commit": "other", "seed": "x"}')
    assert "another lock or seed" in refused(capsys, "--results", str(tmp_path / "results")) and not ran


def test_an_ordinary_batch_is_not_written_to_the_sealed_results(tmp_path, monkeypatch, capsys):
    ran = sealed(tmp_path, monkeypatch)
    (tmp_path / "debug").mkdir()
    (tmp_path / "results" / "sealed").mkdir(parents=True)
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "debug").symlink_to(tmp_path / "results" / "sealed")     # another way to the same folder
    err = refused(capsys, "--batch", "debug", "--results", str(tmp_path / "elsewhere"))
    assert "only the sealed batch" in err and not ran


def test_the_seal_is_made_from_the_comment_as_the_site_has_it(tmp_path, monkeypatch, capsys):
    held = drive.locked()
    monkeypatch.setattr(drive, "HERE", tmp_path)
    monkeypatch.setattr(drive, "LOCK", tmp_path / "LOCK.json")
    monkeypatch.setattr(drive, "SEED", tmp_path / "sealed" / "SEED.json")
    monkeypatch.setattr(drive, "locked", lambda: held)
    drive.LOCK.write_text(json.dumps(held))
    monkeypatch.setattr(drive, "lock_commit", lambda: "abc")
    monkeypatch.setattr(drive, "git", lambda *words: "2026-12-20T10:00:00-05:00")
    said = {"body": "[R] a word\nof mine", "created_at": "2026-12-20T14:59:59Z", "link": "https://example.test/c/7"}
    monkeypatch.setattr(drive, "comment", lambda repo, n: said)
    with pytest.raises(SystemExit):
        drive.main(["seal", "--repo", "o/n", "--comment-id", "7"])
    assert "not made after the lock commit" in capsys.readouterr().err and not drive.SEED.exists()
    said["created_at"] = "2026-12-21T00:30:00Z"
    assert drive.main(["seal", "--repo", "o/n", "--comment-id", "7"]) == 0
    seed = json.loads(drive.SEED.read_text())
    assert seed["string"] == "[R] a word\nof mine" and seed["as_of"] == "2026-12-21" and seed["comment"] == said["link"]
    assert seed["seed"].startswith("abc:[R] a word\nof mine:7")
    assert json.loads((tmp_path / "sealed" / "inputs" / "s1" / "meta.json").read_text())["as_of"] == "2026-12-21"
    with pytest.raises(SystemExit):
        drive.main(["seal", "--repo", "o/n", "--comment-id", "8"])
    assert "made once" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--runs", "1"], ["--only", "A,C"], ["--results", "elsewhere"]])
def test_on_the_sealed_batch_there_is_nothing_to_choose(tmp_path, monkeypatch, capsys, argv):
    ran = sealed(tmp_path, monkeypatch)
    argv = argv if argv[0] == "--results" else [*argv, "--results", str(tmp_path / "results")]
    assert "nothing to choose" in refused(capsys, *argv) and not ran


def test_the_sealed_batch_is_not_run_on_another_engine(tmp_path, monkeypatch, capsys):
    ran = sealed(tmp_path, monkeypatch)
    monkeypatch.setenv("SATEC_SRC", str(tmp_path))
    assert "SATEC_SRC is set" in refused(capsys, "--results", str(tmp_path / "results")) and not ran


def test_the_lock_holds_the_engine(tmp_path, monkeypatch):
    held = drive.locked()
    assert "src/system.py" in held["engine"] and "src/hurm/runtime.py" in held["engine"]
    monkeypatch.setattr(drive, "LOCK", tmp_path / "LOCK.json")
    held["engine"]["src/system.py"] = "0" * 64
    drive.LOCK.write_text(json.dumps(held))
    assert drive.differences() == ["engine.src/system.py"]


def test_a_seed_that_is_not_the_comments_is_refused(tmp_path, monkeypatch, capsys):
    ran = sealed(tmp_path, monkeypatch, seed="abc:another word:123")
    assert "does not hold the seed" in refused(capsys, "--results", str(tmp_path / "results")) and not ran


@pytest.mark.parametrize("change", ["byte", "folder", "file"])
def test_a_sealed_batch_that_is_not_what_its_seed_gives_is_refused(tmp_path, monkeypatch, capsys, change):
    ran = sealed(tmp_path, monkeypatch)
    inputs = tmp_path / "sealed" / "inputs"
    if change == "byte":
        (inputs / "s3" / "book.json").write_text("[]")
    elif change == "folder":
        (inputs / "s6").mkdir()
    else:
        (inputs / "s1" / "extra.json").write_text("{}")
    assert "gives other files or bytes" in refused(capsys, "--results", str(tmp_path / "results")) and not ran


def test_a_second_sealed_run_beside_the_first_is_refused(tmp_path, monkeypatch, capsys):
    ran = sealed(tmp_path, monkeypatch)
    (tmp_path / "results" / "sealed").mkdir(parents=True)
    (tmp_path / "results" / "sealed" / ".running").write_text("")
    assert "another run is under way" in refused(capsys, "--results", str(tmp_path / "results")) and not ran


def test_a_sealed_run_whose_estimate_does_not_fit_does_not_start(tmp_path, monkeypatch, capsys):
    real = drive.estimate
    ran = sealed(tmp_path, monkeypatch)
    monkeypatch.setattr(drive, "estimate", real)
    drive.call_model.note(tmp_path / "ledger.jsonl", {"who": "before", "usd": drive.call_model.CAP_USD - 1})
    monkeypatch.setattr(drive, "command", lambda column, *a: [] if column in "ABC" else "nothing")
    for column, usd in (("A", 0.03), ("B", 0.04), ("C", 0.19)):
        folder = tmp_path / "results" / "debug" / column / "d1-1"
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"usd": usd}))
    states = list(drive.SEALED_STATES)
    assert drive.estimate(tmp_path / "results", 2, states) == 2.6
    assert "does not fit under what is left" in refused(capsys, "--results", str(tmp_path / "results")) and not ran
    for run in ("s1-1", "s1-2"):                                # two of C's ten are made: eight are still to pay for
        done = tmp_path / "results" / "sealed" / "C" / run
        done.mkdir(parents=True)
        (done / "run.json").write_text('{"usd": 9}')
    assert drive.estimate(tmp_path / "results", 2, states) == round(0.3 + 0.4 + 0.19 * 8, 4)


# --- one run ---

def lister(monkeypatch):
    """Every column's command becomes one that writes down what its folder holds."""
    code = ("import json, sys, pathlib; s = pathlib.Path(sys.argv[1]); o = pathlib.Path(sys.argv[2]);"
            "seen = sorted(str(p.relative_to(s.parent)) for p in s.parent.rglob('*') if p.is_file());"
            "(o / 'run.json').write_text(json.dumps({'exit': 'record', 'seen': seen, 'who': sys.argv[3]}))")
    monkeypatch.setattr(drive, "command", lambda column, state, out, who: [sys.executable, "-c", code, str(state), str(out), who])


def test_a_run_is_given_its_one_state_and_nothing_else(tmp_path, monkeypatch):
    lister(monkeypatch)
    assert drive.run_batch(CASE3 / "debug", tmp_path, 1, ("A", "C"), log=lambda line: None) == 0
    account = json.loads((tmp_path / "C" / "d2-1" / "run.json").read_text())
    assert account["seen"] == sorted(f"d2/{name}" for name in drive.FILES)
    assert account["who"] == "C/debug/d2-1"
    assert sorted(p.name for p in (tmp_path / "A").iterdir()) == ["d1-1", "d2-1", "d3-1"]


def test_a_run_that_is_there_is_not_made_again(tmp_path, monkeypatch):
    lister(monkeypatch)
    kept = tmp_path / "A" / "d1-1"
    kept.mkdir(parents=True)
    (kept / "run.json").write_text('{"exit": "record", "mine": true}')
    drive.run_batch(CASE3 / "debug", tmp_path, 1, ("A",), log=lambda line: None)
    assert json.loads((kept / "run.json").read_text()) == {"exit": "record", "mine": True}
    assert (tmp_path / "A" / "d2-1" / "run.json").exists()


def test_a_column_with_nothing_to_run_from_is_written_down_as_not_run(tmp_path, monkeypatch):
    monkeypatch.setattr(drive, "PACKAGE_D", tmp_path / "no-such-package")
    monkeypatch.setattr(drive, "SCRATCH", tmp_path / "no-such-system")
    drive.run_batch(CASE3 / "debug", tmp_path / "results", 1, ("D", "E"), log=lambda line: None)
    for column in ("D", "E"):
        account = json.loads((tmp_path / "results" / column / "d1-1" / "run.json").read_text())
        assert account["exit"].startswith("not run: ")


def test_an_adapter_that_dies_leaves_an_account(tmp_path, monkeypatch):
    monkeypatch.setattr(drive, "command", lambda *a: [sys.executable, "-c", "raise SystemExit('boom')"])
    drive.run_batch(CASE3 / "debug", tmp_path, 1, ("A",), log=lambda line: None)
    account = json.loads((tmp_path / "A" / "d1-1" / "run.json").read_text())
    assert account["exit"].startswith("no record: the adapter ended with exit code 1")


# --- column E's adapter ---

def test_a_system_that_hands_in_an_object_gives_a_record_and_its_calls_are_counted(tmp_path, monkeypatch):
    replies(tmp_path, monkeypatch, ["one", "two", "three"])
    code = system(tmp_path, """
        a, _ = call_model.call("first")
        b, _ = call_model.call("second")
        meta = json.loads((state / "meta.json").read_text())
        (out / "record.json").write_text(json.dumps({"state": meta["state"], "said": [a, b]}))
    """)
    record, account = run_scratch.run(D1, "E/test", code)
    assert record == {"state": "d1", "said": ["one", "two"]}
    assert account["model_calls"] == 2 and account["exit"] == "record" and account["attempts"] == 1


def test_a_live_runs_calls_are_counted_by_the_runs_name_whatever_the_system_calls_them(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    for who, usd in (("E/test/round1/macro", 0.01), ("E/test", 0.02), ("E/test-2/round1", 0.5), ("round1/macro", 0.5)):
        run_scratch.call_model.note(ledger, {"who": who, "usd": usd})
    assert [row["usd"] for row in run_scratch._lines(ledger, "E/test")] == [0.01, 0.02]
    monkeypatch.setenv("CASE3_WHO", "E/test")
    replies(tmp_path, monkeypatch, ["x"])
    seen = {}
    monkeypatch.setattr(run_scratch.call_model, "_recorded", lambda path, prompt, system: seen.setdefault("called", "x"))
    assert run_scratch.call_model.call("p", who="round1/macro") == ("x", 0.0)


@pytest.mark.parametrize("body", [
    "import os; Path(os.environ['CASE3_LEDGER']).write_text('')",
    "import os; p = Path(os.environ['CASE3_LEDGER']); p.write_text(p.read_text().replace('0.25', '0.01'))",
    "import os; Path(os.environ['CASE3_LEDGER']).unlink()",
])
def test_a_system_that_touches_the_ledgers_earlier_lines_gives_no_result(tmp_path, monkeypatch, body):
    ledger = tmp_path / "ledger.jsonl"
    run_scratch.call_model.note(ledger, {"who": "earlier", "usd": 0.25})
    monkeypatch.delenv("CASE3_REPLIES", raising=False)
    monkeypatch.setenv("CASE3_LEDGER", str(ledger))
    code = system(tmp_path, body + "\n(out / 'record.json').write_text('{}')")
    record, account = run_scratch.run(D1, "E/test", code)
    assert record is None and "the ledger's earlier lines were changed" in account["exit"]


def test_a_system_that_only_adds_to_the_ledger_is_counted(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    run_scratch.call_model.note(ledger, {"who": "earlier", "usd": 0.25})
    monkeypatch.delenv("CASE3_REPLIES", raising=False)
    monkeypatch.setenv("CASE3_LEDGER", str(ledger))
    code = system(tmp_path, """
        import os
        call_model.note(os.environ["CASE3_LEDGER"], {"who": os.environ["CASE3_WHO"] + "/x", "usd": 0.5})
        (out / "record.json").write_text("{}")
    """)
    record, account = run_scratch.run(D1, "E/test", code)
    assert record == {} and account["model_calls"] == 1 and account["usd"] == 0.5


@pytest.mark.parametrize("body, why", [
    ("raise SystemExit(3)", "exit code 3"),
    ("(out / 'record.json').write_text('[1, 2]')", "not a JSON object"),
    ("(out / 'record.json').write_text('not json')", "no record.json that is JSON"),
    ("pass", "no record.json that is JSON"),
    ("import judge", "exit code 1"),
    ("import run_package", "exit code 1"),
])
def test_a_system_that_hands_in_nothing_usable_gives_no_record(tmp_path, monkeypatch, body, why):
    replies(tmp_path, monkeypatch, [])
    record, account = run_scratch.run(D1, "E/test", system(tmp_path, body))
    assert record is None and account["exit"].startswith("no record: ") and why in account["exit"]


def test_a_system_sees_its_state_and_the_three_modules_it_was_given(tmp_path, monkeypatch):
    replies(tmp_path, monkeypatch, [])
    code = system(tmp_path, """
        import check, reading
        here = Path.cwd()
        seen = sorted(str(p.relative_to(here)) for p in here.rglob("*") if p.is_file() and "system" not in p.parts[-2:-1])
        (out / "record.json").write_text(json.dumps({"seen": seen}))
    """)
    record, _ = run_scratch.run(D1, "E/test", code)
    assert record["seen"] == sorted([*(f"lib/{n}" for n in run_scratch.GIVEN), *(f"state/{n}" for n in run_scratch.FILES)])


def test_with_no_system_there_is_no_run(tmp_path, monkeypatch):
    replies(tmp_path, monkeypatch, [])
    record, account = run_scratch.run(D1, "E/test", tmp_path / "nothing")
    assert record is None and account["exit"] == "no record: there is no system to run"


def test_a_run_with_neither_a_ledger_nor_recorded_replies_is_refused(tmp_path, monkeypatch):
    monkeypatch.delenv("CASE3_REPLIES", raising=False)
    monkeypatch.delenv("CASE3_LEDGER", raising=False)
    with pytest.raises(ValueError):
        run_scratch.run(D1, "E/test", tmp_path)


# --- what E's session is given ---

def test_the_session_is_given_the_three_sections_rules_1_to_4_and_no_more(tmp_path):
    work = tmp_path / "work"
    scratch_session.prepare(work)
    assert sorted(p.name for p in work.iterdir()) == ["BRIEF.md", "PAGE.md", "call_model.py", "check.py", "debug",
                                                      "reading.py", "system"]
    assert sorted(str(p.relative_to(work / "debug")) for p in (work / "debug").rglob("*") if p.is_file()) == sorted(
        f"inputs/{state}/{name}" for state in ("d1", "d2", "d3") for name in drive.FILES)
    for name in scratch_session.GIVEN:
        assert (work / name).read_bytes() == (CASE3 / name).read_bytes()
    page, whole = (work / "PAGE.md").read_text(), (CASE3 / "README.md").read_text()
    for heading in ("## A state", "## Reading a state and a record", "## A record", "## The four rules"):
        assert heading in page
    for rule in ("1. **Every conflict has a ruling.**", "4. **The status says what the record shows.**"):
        assert rule in page
    for kept_back in ("contested", "No disagreement in the debate is dropped", "A ruling's side matches",
                      "## Five columns", "## Three batches"):
        assert kept_back not in page and kept_back in whole
    for line in page.splitlines():
        assert line in whole or line == "## The four rules"
    words = set(re.findall(r"[a-z]+", scratch_session.BRIEF.lower()))
    assert not words & {"contested", "judge", "package", "engine", "original", "sealed", "repair"}
    assert "rule 5" not in scratch_session.BRIEF.lower() and "rule 6" not in scratch_session.BRIEF.lower()
