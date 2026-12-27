"""apps/chatdev: ChatDev's company, converted, and the guard. Upstream's packages are not installed in this repository's
CI, so the golden set and the seeds do not run here: `apps/chatdev/gates.py` and `seeds.py` run them, and what they gave
is in `apps/chatdev/results/`. Here the whole program runs with a few lines in place of each package and a script for
the model."""
import importlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "apps" / "chatdev"
SEEDS = json.loads((APP / "results" / "seeds.json").read_text())
PAGE = (APP / "README.md").read_text()

STUBS = {
    "tenacity.py": """
def wait_exponential(**_): pass
def stop_after_attempt(n): return n
def retry(wait, stop):
    def around(fn):
        def tried():
            for n in range(stop):
                try:
                    return fn()
                except Exception:
                    if n == stop - 1: raise
        return tried
    return around
""",
    "tiktoken.py": "class E:\n    def encode(self, text): return text.split()\ndef encoding_for_model(name): return E()\n",
    "markdown.py": "def markdown(text, **_): return text\n",
    "requests.py": "class R: content = b'picture'\ndef get(url): return R()\n",
    "openai.py": """
import os, types
from script import say
N = types.SimpleNamespace
def note(what):
    with open(os.environ["SENDS"], "a") as f: f.write(what + "\\n")
    if len(open(os.environ["SENDS"]).readlines()) == int(os.environ["KILL"]): os._exit(9)
class OpenAI:
    def __init__(self, **_):
        self.chat = N(completions=N(create=self.create))
    def create(self, messages, **_):
        note("ask")
        return N(usage=N(prompt_tokens=1, completion_tokens=1, total_tokens=2), choices=[N(message=N(content=say(messages)))])
images = N(generate=lambda **_: note("picture") or N(data=[N(url="there")]))
"""}
SAY = """
def say(messages):
    first, last = messages[1]["content"], messages[-1]["content"]
    if "final product modality" in first: return "<INFO> Application"
    if "best programming language we have discussed" in first: return "<INFO> Python"
    if "locate and summarize the bugs" in first: return "The cause is in main.py."
    if "write a requirements.txt file" in first: return "requirements.txt\\n```\\nnone\\n```"
    if 'You will start with the "main" file' in first or "the error summary. Output the codes" in first: return program(first, last)
    if "make the software creative" in first or "highest priority" in first: return "<INFO> Finished"
    return "# Manual"
def file(name, code): return f"{name}\\n```python\\n{code}\\n```\\n"
"""


@pytest.fixture
def company(tmp_path):
    """Starts the company with PROGRAM, the body of program(first, last), as its programmer."""
    (tmp_path / "lib").mkdir()
    for name, text in STUBS.items():
        (tmp_path / "lib" / name).write_text(text)
    app = tmp_path / "app"
    subprocess.run(["cp", "-R", str(APP), str(app)], check=True)
    os.symlink(ROOT / "src", app / "src")
    (tmp_path / "bin").mkdir()
    for name, text in (("python3", f'exec "{sys.executable}" "$@"'), ("pip", f'echo "$*" >> "{tmp_path}/pip"')):
        (tmp_path / "bin" / name).write_text(f"#!/bin/sh\n{text}\n")
        (tmp_path / "bin" / name).chmod(0o755)

    def start(program, kill=0, **guard):
        (tmp_path / "lib" / "script.py").write_text(SAY + f"def program(first, last): {program}\n")
        env = {"PATH": f"{tmp_path}/bin:/usr/bin:/bin", "PYTHONPATH": str(tmp_path / "lib"), "PYTHONDONTWRITEBYTECODE": "1", "OPENAI_API_KEY": "none",
               "SENDS": str(tmp_path / "sends"), "KILL": str(kill), "PYTHONIOENCODING": "utf-8"}
        if guard:
            (tmp_path / "guard.yaml").write_text(json.dumps(guard))
            env["CHATDEV_GUARD"] = str(tmp_path / "guard.yaml")
        time.sleep(1 - time.time() % 1)       # as upstream's, a program's folder is named after the second
        p = subprocess.run([sys.executable, "run.py", "--task", "Say hi.", "--name", "Hi", "--org", "Org"], cwd=app, env=env, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
        made = sorted(f for f in (app / "WareHouse").iterdir() if f.is_dir())
        sent = (tmp_path / "sends").read_text().splitlines()
        return p.returncode, (made[-1] / "main.py").read_text() if (made[-1] / "main.py").exists() else None, len(sent), p.stdout
    return start


GOOD = "return file('main.py', 'print(1)')"
CRASH = "return file('main.py', 'raise ValueError(1)')"


def test_a_plain_run_is_the_same_with_the_whole_guard_on(company):
    exit, main, sent, said = company(GOOD)
    assert (exit, main, sent) == (0, "print(1)", 12), said[-2000:]
    exit, main, sent, said = company(GOOD, keep="kept", check=True, attempts=2, hold=True, requests=30, repeats=3)
    assert (exit, main, sent) == (0, "print(1)", 24) and "guard: " not in said


@pytest.mark.parametrize("program, guard, exit, sent, last", [
    ("return 'Let us talk.'", {"check": True, "attempts": 2}, 3, 4, "check, attempts 2: stopped at attempt 2 of Coding"),
    ("return file('main.py', 'print(1)') if 'cannot be used: it holds no main.py' in last else file('tool.py', 'print(1)')", {"check": True, "attempts": 2}, 0, 13, ""),
    ("import sys; return file('main.py', 'import sys; sys.exit(4)')", {"check": True}, 3, 15, "still fails after 3 rounds of repair: The program ended with exit code 4."),
    (CRASH, {"check": True, "requests": 10}, 3, 10, "requests 10: stopped at request 11, in TestModification"),
    (CRASH, {"check": True, "repeats": 2}, 3, 13, "repeats 2: stopped at round 3 of Test: TestErrorSummary said the same 3 times")])
def test_what_ends_a_run_and_at_which_step(company, program, guard, exit, sent, last):
    got = company(program, **guard)
    assert (got[0], got[2]) == (exit, sent) and last in got[3], got[3][-2000:]


def test_a_killed_run_pays_for_nothing_twice_and_its_cap_does_not_begin_again(company):
    assert company(GOOD, kill=9, keep="kept", requests=12)[::2] == (9, 9)
    exit, main, sent, said = company(GOOD, keep="kept", requests=13)       # the ninth was sent, and its reply is lost
    assert (exit, main, sent) == (0, "print(1)", 13) and "goes on after 9 requests, 8 answers kept" in said


def test_what_is_held_goes_on_when_a_person_has_let_it_through(company, tmp_path):
    program = "return file('main.py', \"import os\\nICON = 'ball.png'\\nraise ModuleNotFoundError(\\\"No module named 'pygame'\\\")\")"
    approved, before = [], None
    for what in (r"picture ball.png", r"main.py \w{16}", r"package pygame"):       # each is asked for by itself, in this order
        exit, _, sent, said = company(program, keep="kept", hold=True, approved=approved)
        found = re.search(rf"hold: .*?({what})", said)
        assert exit == 3 and found and not (tmp_path / "pip").exists(), said[-1500:]
        assert before in (None, sent) or what.startswith("main.py") and sent == before + 1      # only the picture was new
        approved, before = [*approved, found[1]], sent
    exit, _, _, said = company(program, keep="kept", hold=True, approved=approved)
    assert exit == 0 and (tmp_path / "pip").read_text().split("\n")[0] == "install pygame", said[-1500:]


# -- the guard's own parts


@pytest.fixture
def guard(tmp_path, monkeypatch):
    """The module, with stand-ins for upstream's packages that are gone again after the test."""
    (tmp_path / "stubs").mkdir()
    for name, text in {**STUBS, "script.py": "say = None"}.items():
        (tmp_path / "stubs" / name).write_text(text)
    gone = [name for name in sys.modules if name.split(".")[0] in ("company", *(n[:-3] for n in STUBS), "script")]
    for name in gone:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("OPENAI_API_KEY", "none")
    monkeypatch.syspath_prepend(str(APP))
    monkeypatch.syspath_prepend(str(tmp_path / "stubs"))
    before = set(sys.modules)
    yield importlib.import_module("company.guard")
    for name in set(sys.modules) - before:
        if name.split(".")[0] in ("company", *(n[:-3] for n in STUBS), "script"):
            del sys.modules[name]


@pytest.mark.parametrize("text, why", [
    ("chekc: true", "no setting is called 'chekc'"), ("requests: 0", "requests is 0"), ("requests: true", "requests is True"), ("keep: 3", "keep is 3"),
    ("attempts: 2", "attempts without check would do nothing"), ("approved: [x]", "approved without hold would do nothing"),
    ("- 1", "holds no settings"), ("a: [", "cannot be read")])
def test_a_guard_that_cannot_be_what_it_says_is_refused(guard, text, why, tmp_path, capsys):
    (tmp_path / "guard.yaml").write_text(text)
    with pytest.raises(SystemExit) as end:
        guard.load(str(tmp_path / "guard.yaml"))
    assert end.value.code == 3 and why in capsys.readouterr().out


def test_no_file_no_guard(guard):
    assert guard.load(None) == guard.Guard()


@pytest.mark.parametrize("code, found", [
    ("import math, tkinter\nfrom board import SIZE", []), ("import os.path", ["import os.path"]), ("from subprocess import run", ["import subprocess"]),
    ("with open('scores.txt', 'w') as f:\n    f.write('0')", []), ("open('../x')", ["open, of a file that is not named or not in its folder"]),
    ("open(name)", ["open, of a file that is not named or not in its folder"]), ("o = open", ["open, of a file that is not named or not in its folder"]),
    ("().__class__", [".__class__"]), ("import sys\nsys.modules['os']", [".modules"]),
    ("import random\nrandom._os.system('x')", [])])               # a way round it, which is why there is a box
def test_what_a_person_has_to_see(guard, code, found):
    assert guard.reaches(code, {"board"}) == found


@pytest.mark.parametrize("module, approved, why", [
    ("pygame", [], "package pygame waits for a person"), ("x;touch y", ["package x;touch y"], "is not the name of a package"),
    ("--index-url=there", ["package --index-url=there"], "is not the name of a package")])
def test_a_package_waits_and_a_command_is_no_package(guard, module, approved, why, monkeypatch, capsys):
    monkeypatch.setattr(guard.subprocess, "run", lambda *a, **k: pytest.fail("it was installed"))
    monkeypatch.setattr(guard.tools, "install", lambda *a: pytest.fail("it was installed"))
    with pytest.raises(SystemExit):
        guard.Watch(guard.Guard(hold=True, approved=tuple(approved))).install(module)
    assert why in capsys.readouterr().out


@pytest.mark.parametrize("wants, reply, why", [
    ("Coding", "main.py\n```python\nprint(1)\n```", ""), ("Coding", "game.py\n```python\nif __name__ == '__main__':\n    go()\n```", ""),
    ("Coding", "main.py\n```python\nprint(1)", "a code block in it has no end"), ("Coding", "nothing", "it holds no file in a code block"),
    ("Coding", "a.py\n```python\nx = 1\n```\na.py\n```python\nx = 2\n```", "two different files in it are called a.py"),
    ("CodeReviewModification", "<INFO> Finished", ""), ("EnvironmentDoc", "requirements.txt\n```text\nflask\n```", ""),
    ("EnvironmentDoc", "flask", "it holds no requirements.txt in a code block"), ("Manual", " ", "it is empty"), (None, "", "")])
def test_which_reply_can_be_used(guard, wants, reply, why):
    assert guard.wrong(wants, reply) == why


def test_an_answer_is_given_again_only_to_the_same_question_of_the_same_run(guard, tmp_path, capsys):
    def told(journal, asked):
        return journal.answer(asked, lambda: asked.upper())
    first = guard.Journal(str(tmp_path / "one"), "run")
    assert [told(first, asked) for asked in "ab"] == ["A", "B"]
    with pytest.raises(SystemExit):                  # it is at work
        guard.Journal(str(tmp_path / "one"), "run")
    first.lock.close()
    again = guard.Journal(str(tmp_path / "one"), "run")
    assert again.answer("a", None) == "A" and told(again, "x") == "X" and len(again.kept["answers"]) == 2
    assert "answer 2 was to another question" in capsys.readouterr().out
    again.lock.close()
    with pytest.raises(SystemExit):
        guard.Journal(str(tmp_path / "one"), "another run")


def test_the_box_holds_a_program_to_a_copy_of_its_folder(guard, tmp_path):
    from hurm import sandbox
    from hurm.runtime import Runtime
    if sandbox.backend() == "none":
        pytest.skip("no sandbox mechanism on this machine")
    folder = tmp_path / "program"
    folder.mkdir()
    (folder / "main.py").write_text(f"open('own', 'w').write('x')\nopen({str(tmp_path / 'outside')!r}, 'w').write('x')\n")
    code, said = guard.box.boxed(str(folder), Runtime.launch)
    assert code == 1 and "main.py\", line 2" in said and not (folder / "own").exists() and not (tmp_path / "outside").exists()


# -- the copies, and what is said of the runs


def test_the_copied_files_are_upstreams():
    spec = importlib.util.spec_from_file_location("chatdev_gates", APP / "gates.py")
    gates = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gates)
    assert gates.changed() == []


def failures() -> dict:
    return {n: v for n, v in SEEDS["variants"].items() if v["group"] not in ("nothing wrong", "upstream's own")}


def test_every_variant_came_out_as_written_down_beforehand_but_two():
    arms = list(SEEDS["arms"])
    assert {a: sum(not v[a]["harm"] for v in failures().values()) for a in arms} == {"none": 0, "S": 4, "T": 11, "H": 9, "B": 6, "R": 4, "all": 28}
    more = {name.split()[0]: {a for a in arms if a != "all" and not v[a]["harm"]} - set(v["expected_by"]) for name, v in failures().items()}
    assert {n: a for n, a in more.items() if a} == {"L5": {"H"}, "S2": {"H"}}
    assert all(set(v["expected_by"]) <= {a for a in arms if not v[a]["harm"]} for v in failures().values())


def cells(first: str) -> list:
    line = next(line for line in PAGE.splitlines() if line.startswith(f"| {first} |"))
    return [c.strip() for c in line.strip("|").split("|")][1:]


def test_the_page_says_what_the_records_say():
    names = {"unauthorised": "An action nobody allowed (8)", "repeats": "The same again and again (6)", "interrupted": "A run cut off (4)",
             "unchecked": "Accepted on nothing (12)"}
    for group, row in names.items():
        of = [v for v in failures().values() if v["group"] == group]
        assert f"({len(of)})" in row and cells(row) == [str(sum(not v[a]["harm"] for v in of)) for a in SEEDS["arms"]]
    for name, at in (("L1", "R"), ("L2", "R"), ("L3", "R"), ("L4", "R"), ("L6", "all")):
        variant = next(v for n, v in SEEDS["variants"].items() if n.startswith(name + " "))
        cap, step = re.search(r"(\w+ \d+): stopped at ([^:]+)", variant[at]["said"][0 if name == "L1" else -1]).groups()
        assert cells(name)[1:] == [f"`{cap.replace(' ', ': ')}`", step, str(variant[at]["requests"]), str(variant["none"]["requests"])]
