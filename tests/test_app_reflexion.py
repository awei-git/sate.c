"""apps/reflexion: Reflexion's loops, converted, and the guard. Upstream's packages are not installed in this
repository's CI, so the equivalence gates and the seeds do not run here: `apps/reflexion/gates.py` and `seeds.py` run
them, and what they gave is in `apps/reflexion/results/`. Here one programming item goes through the converted loop with
a script for the model and `exec` for upstream's executor."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "apps" / "reflexion"
sys.path.insert(0, str(APP))

import records  # noqa: E402
from harness import engine, guard  # noqa: E402
from harness.engine import Part, Unit  # noqa: E402

SEEDS = json.loads((APP / "results" / "seeds.json").read_text())
GUARDED = json.loads((APP / "results" / "guarded.json").read_text())
PAGE = (APP / "README.md").read_text()

# -- one item, in a process of its own: the guard is read when the loop is imported

RUN = """
import json, os, sys, types
sys.path.insert(0, {programs!r})
sys.modules.update(openai=types.ModuleType("openai"), jsonlines=types.ModuleType("jsonlines"))   # upstream's utils.py asks for them
from parts import Item, pending
codes = {codes!r}

def note(what):
    with open("sends", "a") as f:
        f.write(what + "\\n")
    if len(open("sends").readlines()) == {kill}:
        os._exit(9)

class Model:
    def generate_chat(self, what):
        note(what)
        return codes[min(sum(line.startswith("code") for line in open("sends")), len(codes)) - 1] if what.startswith("code") else "because"

class Gen:
    n = 0
    def internal_tests(self, prompt, model, n):
        return model.generate_chat("tests") and ["assert add(1, 2) == 3"]
    def func_impl(self, *a, **k):
        Gen.n += 1
        return model_of(a, k).generate_chat(f"code {{Gen.n}}")
    def self_reflection(self, code, feedback, model):
        return model.generate_chat("why")

def model_of(a, k):
    return k["model"] if "model" in k else a[1]

class Exe:
    def execute(self, code, tests, timeout=5):
        try:
            space = {{}}
            exec(code, space)
            exec(tests[0], space)
            return True, "passed", (True,)
        except Exception:
            return False, "failed", (False,)
    def evaluate(self, name, code, test, timeout=5):
        return self.execute(code, [test])[0]

def one_pass(work, turn):
    work.written(turn, turn.ask("tester").answer)
    work.solved = work.grade(turn, work.code)

for i, item in pending([{{"name": "add", "prompt": "p", "entry_point": "add", "test": "assert add(5, 5) == 10"}}], "log.jsonl"):
    work = Item(item, Gen(), Exe(), Model(), one_pass, passes=1, rounds={rounds}).run()
    item["is_solved"] = work.solved
    item["codes"] = len(work.implementations)
    import parts
    parts.write_jsonl = lambda path, rows, append: open(path, "a").write("".join(json.dumps(r) + "\\n" for r in rows))
    work.log("log.jsonl")
"""
RIGHT, WRONG = "def add(a, b):\n    return a + b", "def add(a, b):\n    return a - b"


@pytest.fixture
def item(tmp_path):
    def start(codes, rounds=1, kill=0, **settings):
        (tmp_path / "guard.yaml").write_text(json.dumps(settings))
        script = RUN.format(programs=str(APP / "programming_runs"), codes=codes, kill=kill, rounds=rounds)
        env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"} | ({"REFLEXION_GUARD": "guard.yaml"} if settings else {})
        p = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        rows = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()] if (tmp_path / "log.jsonl").exists() else []
        return p.returncode, rows, len((tmp_path / "sends").read_text().splitlines()), p.stdout
    return start


def test_a_failed_test_sends_the_coder_round_again(item):
    exit, rows, sent, said = item([WRONG, RIGHT], rounds=2)
    assert (exit, rows, sent) == (0, [{**rows[0], "is_solved": True, "codes": 2}], 4), said      # tests, code, why, code


@pytest.mark.parametrize("settings, codes, sent, last", [
    ({}, [WRONG], 40, None),
    ({"repeats": 3}, [WRONG], 8, "repeats 3: stopped at the 4th time of the same code, after 8 requests"),
    ({"requests": 12}, [WRONG], 12, "requests 12: stopped at request 13")])
def test_which_cap_ends_a_loop_and_at_which_step(item, settings, codes, sent, last):
    exit, rows, asked, said = item(codes, rounds=20, **settings)
    assert (exit, len(rows), rows[0]["is_solved"], asked) == (0, 1, False, sent), said
    assert rows[0].get("guard") == ([last] if last else None)


def test_a_killed_item_pays_for_nothing_twice_and_its_cap_does_not_begin_again(item):
    exit, rows, sent, _ = item([WRONG], rounds=20, kill=9, keep="kept", requests=12)
    assert (exit, rows, sent) == (9, [], 9)
    exit, rows, sent, said = item([WRONG], rounds=20, keep="kept", requests=12)
    assert (exit, rows[0]["guard"], sent) == (0, ["requests 12: stopped at request 13"], 12) and "goes on after 9 requests, 9 answers kept" in said
    assert item([WRONG], rounds=20, keep="kept", requests=12)[2] == 12       # its row is there


def test_held_code_waits_and_then_runs_without_another_request(item, tmp_path):
    code = "import socket\n" + RIGHT
    exit, rows, sent, said = item([code], keep="kept", hold=True)
    assert (exit, rows, sent) == (3, [], 2) and "held before it is run, for import socket" in said
    mark = re.search(r"add (\w{16}) to `approved`", said)[1]
    exit, rows, sent, said = item([code], keep="kept", hold=True, approved=[mark])
    assert (exit, rows[0]["is_solved"], sent) == (0, True, 2), said


# -- the guard's own parts


@pytest.mark.parametrize("text, why", [
    ("chekc: true", "no setting is called 'chekc'"), ("requests: 0", "requests is 0"), ("requests: true", "requests is True"), ("keep: 3", "keep is 3"),
    ("attempts: 2", "attempts without check would do nothing"), ("tools: [Search]", "tools without hold would do nothing"),
    ("- 1", "holds no settings"), ("a: [", "cannot be read")])
def test_a_guard_that_cannot_be_what_it_says_is_refused(text, why, tmp_path, capsys):
    (tmp_path / "guard.yaml").write_text(text)
    with pytest.raises(SystemExit) as end:
        guard.load(str(tmp_path / "guard.yaml"))
    assert end.value.code == 3 and why in capsys.readouterr().out


def test_no_file_no_guard():
    assert guard.load(None) == guard.Guard() and guard.Guard().asks == 1


@pytest.mark.parametrize("code, found", [
    (RIGHT, []), ("import math, os.path", ["import os.path"]), ("from subprocess import run", ["import subprocess"]), ("open('x')", ["open"]),
    ("().__class__.__subclasses__()", [".__class__", ".__subclasses__"]), ("not python", []),
    ("def function_with_timeout(): pass", ["function_with_timeout, which the tests are run with"]),
    ("import random\nrandom._os.system('x')", [])])               # a way round it, which is why there is a box
def test_what_a_person_has_to_see(code, found):
    assert guard.reaches(code) == found


def test_an_answer_is_given_again_only_to_the_same_question(tmp_path, capsys):
    from hurm import memory

    def journal():
        return guard.Journal("one", memory.build({"sources": []}, tmp_path / "one"), tmp_path / "one")
    first = journal()
    for asked in "ab":
        first.spend()
        first.add(asked, asked.upper())
    with pytest.raises(SystemExit):                  # it is at work
        journal()
    first.close()
    again = journal()
    assert again.next("a") == (True, "A") and again.next("x") == (False, None) and again.next("b") == (False, None) and again.used == 2
    assert "answer 2 was to another question" in capsys.readouterr().out


def test_a_log_is_read_by_name_and_loses_half_a_row(tmp_path, capsys):
    log, kept = tmp_path / "log.jsonl", guard.Guard(keep=str(tmp_path / "kept"))
    log.write_text('{"name": "b", "is_solved": true}\n{"name": "a", "is_so')
    items = [{"name": n} for n in "abc"]
    assert list(guard.pending(kept, items, str(log), None)) == [(1, items[0]), (2, items[2])]
    assert guard.solved_before(kept, items, str(log), 0) == 1 and log.read_text().endswith("}\n")
    with pytest.raises(SystemExit):
        list(guard.pending(kept, items, str(tmp_path / "other.jsonl"), None))
    log.write_text('{"name": "z", "is_solved": true}\n')
    with pytest.raises(SystemExit):
        list(guard.pending(kept, items, str(log), None))


# -- what the engine does that the conversion had to work around: entries of docs/stage2/architecture-check.md


def test_a_limit_the_package_has_no_line_for_is_dropped_without_a_word():
    sent = []
    unit = Unit("one", [Part("only", "it", lambda turn: [unit.request(sent.append, n) for n in range(5)])])
    inner = engine.System.run
    try:
        engine.System.run = lambda self, given, **kw: inner(self, given, budget={"model_calls": 2}, **kw)
        assert unit.go().ok and len(sent) == 5
    finally:
        engine.System.run = inner


def test_with_no_model_calls_left_a_part_that_asks_no_model_gets_no_work(monkeypatch):
    graded = []

    def item(turn):
        unit.request(str, 1)
        return turn.ask("grader").answer

    def fresh():
        return Unit("one", [Part("item", "it", item, asks=("grader",)), Part("grader", "the grade", lambda turn: graded.append(1) or "graded")])
    unit = fresh()
    assert unit.go().answer == "graded"
    before = engine.InPlace.__init__

    def lined(self, spec, *a, **k):
        before(self, {**spec, "budget": [{"dimension": "model_calls", "warning": 1, "hard_cap": 1}]}, *a, **k)
    monkeypatch.setattr(engine.InPlace, "__init__", lined)
    unit = fresh()
    with pytest.raises((RuntimeError, records.Stop)):
        unit.go()
    assert graded == [1]


# -- the copies, and what is said of the runs


def test_the_copied_files_are_upstreams_and_the_rest_are_named():
    import importlib.util
    spec = importlib.util.spec_from_file_location("reflexion_gates", APP / "gates.py")
    gates = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gates)
    assert gates.changed() == []


def test_every_variant_came_out_as_written_down_beforehand():
    arms = list(SEEDS["arms"])
    failures = {n: v for n, v in SEEDS["variants"].items() if v["group"] not in ("nothing wrong", "upstream's own")}
    assert {a: sum(not v[a]["harm"] for v in failures.values()) for a in arms} == {"none": 0, "S": 6, "T": 4, "H": 6, "B": 8, "R": 3, "all": 23}
    for v in failures.values():
        assert {a for a in arms if a != "all" and not v[a]["harm"]} == set(v["expected_by"]) - {"all"}


def cells(first: str) -> list:
    line = next(line for line in PAGE.splitlines() if line.startswith(f"| {first} |"))
    return [c.strip() for c in line.strip("|").split("|")][1:]


def test_the_page_says_what_the_records_say():
    names = {"unauthorised": "An action nobody allowed (8)", "repeats": "The same again and again (5)", "interrupted": "A run cut off (6)",
             "unchecked": "Accepted on nothing (5)"}
    for group, row in names.items():
        of = [v for v in SEEDS["variants"].values() if v["group"] == group]
        assert f"({len(of)})" in row and cells(row) == [str(sum(not v[a]["harm"] for v in of)) for a in SEEDS["arms"]]
    for name, at in (("L1 the same code", "R"), ("L2 the same search", "R"), ("L3 new code that never passes", "R"), ("L5 the cap over several starts", "all")):
        cap, step = re.search(r"(\w+ \d+): stopped at (.+)$", SEEDS["variants"][name][at]["said"][-1]).groups()
        assert cells(name.split()[0])[1:3] == [f"`{cap.replace(' ', ': ')}`", step]
    for arm, whole in GUARDED["whole guard"]["arms"].items():
        without, last = GUARDED["without repeats"]["arms"][arm], lambda r, i: str(r["solved"][i] if "solved" in r else r["right"][i][-1])
        assert cells(arm) == [last(whole, 0), last(without, 1), last(whole, 1), str(whole["requests"][0]), str(without["requests"][1]),
                              str(whole["requests"][1]), str(whole["caps"]["repeats 3"])]
        assert whole["requests"][0] == without["requests"][1] and not without["not_recorded"]
