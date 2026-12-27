"""What SATE.C adds to the company, each part off unless a file asks for it.

    CHATDEV_GUARD=guard.yaml python run.py ...

    keep: runs/one       S  every reply, test, picture and word of the person is written down before it is used, and
                            a run that was cut off goes on from there. One folder for one run
    check: true          T  a reply without usable files, requirements or manual is not taken for one; the test reads
                            how the program ended; a program that still fails after its last repair is not delivered
    attempts: 2             a role is asked this often for a usable reply; after that the run is held
    hold: true           H  a program that reaches past a few modules, a package and a picture wait for a person, and
                            the files of others in WareHouse are left alone
    approved: [main.py 3f9c..., package pygame, picture bird.png]      what that person let through
    box: true            B  the program is tested in a copy of its folder, held by the operating system (box.py)
    requests: 60         R  requests to the model for one run, every try counted, over all its starts
    repeats: 3              how often one role may say the same in one talk, and one loop may conclude the same

Without the file nothing here has any effect. A run that is held, or that this file cannot start as written, ends
with exit code 3. Every cap that stops something prints its value and the step it did so at, on a line that begins
with "guard: ".
"""
from __future__ import annotations

import ast
import base64
import fcntl
import hashlib
import json
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass, fields
from pathlib import Path

from . import box, tools
from .store import blocks, requirements

MODULES = {"math", "re", "collections", "itertools", "functools", "heapq", "bisect", "string", "typing", "operator", "random", "enum", "abc",
           "statistics", "fractions", "decimal", "copy", "datetime", "time", "calendar", "hashlib", "json", "csv", "dataclasses", "textwrap",
           "sys", "tkinter", "turtle", "__future__"}
NAMES = {"eval", "exec", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals", "vars", "breakpoint",
         "__builtins__", "__loader__", "__spec__"}
PLAIN = {"__init__", "__name__", "__doc__", "__lt__", "__eq__", "__hash__", "__len__", "__repr__", "__str__", "__post_init__", "__version__"}
PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._]*")
SHAPES = {"keep": str, "check": bool, "attempts": int, "hold": bool, "approved": list, "box": bool, "requests": int, "repeats": int}


def say(text: str) -> None:
    print(f"guard: {text}", flush=True)


class Held(SystemExit):
    """The run stops here, for a person. No lifecycle and no retry catches it, and none may."""

    def __init__(self, why: str):
        say(why)
        super().__init__(3)


@dataclass(frozen=True)
class Guard:
    keep: str = ""
    check: bool = False
    attempts: int = 1
    hold: bool = False
    approved: tuple = ()
    box: bool = False
    requests: int | None = None
    repeats: int | None = None


def load(path: str | None) -> Guard:
    if not path:
        return Guard()
    import yaml
    try:
        spec = yaml.safe_load(Path(path).read_text())
    except (OSError, yaml.YAMLError) as failure:
        raise Held(f"{path} cannot be read: {failure}") from None
    if not isinstance(spec, dict):
        raise Held(f"{path} holds no settings")
    for name, value in spec.items():
        if name not in SHAPES:
            raise Held(f"{path}: no setting is called {name!r}; there are {', '.join(f.name for f in fields(Guard))}")
        if type(value) is not SHAPES[name] or SHAPES[name] is int and value < 1 or SHAPES[name] is list and not all(isinstance(v, str) for v in value):
            raise Held(f"{path}: {name} is {value!r}")
    guard = Guard(**{k: tuple(v) if isinstance(v, list) else v for k, v in spec.items()})
    for one, needs in (("attempts", "check"), ("approved", "hold")):
        if one in spec and not getattr(guard, needs):
            raise Held(f"{path}: {one} without {needs} would do nothing")
    if guard.box:
        from hurm import sandbox
        if sandbox.backend() == "none":              # never on as written and off in truth
            raise Held("box: this machine has nothing to hold a process with (sandbox-exec or bwrap)")
    return guard


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


# -- T: what a reply has to hold

def wrong(wants: str, reply: str) -> str:
    """What keeps REPLY from being used for the phase WANTS, or nothing."""
    if wants == "Manual":
        return "" if reply.strip() else "it is empty"
    if wants == "EnvironmentDoc":
        return "" if requirements(reply, careful=True) is not None else "it holds no requirements.txt in a code block"
    if wants not in ("Coding", "CodeComplete", "CodeReviewModification", "CodeReviewHuman", "TestModification"):
        return ""
    if len(re.findall(r"^```", reply, re.MULTILINE)) % 2:
        return "a code block in it has no end"
    files = blocks(reply, careful=True)
    names = [name for name, _ in files]
    if not files:
        return "it holds no file in a code block" if wants in ("Coding", "CodeComplete") or "```" in reply else ""
    if any(name.startswith(".") for name in names):
        return "a code block in it has no file name above it"
    twice = sorted({name for name in names if len({code for n, code in files if n == name}) > 1})
    if twice:
        return f"two different files in it are called {twice[0]}"
    if wants == "Coding" and "main.py" not in names:
        return "it holds no main.py, which is the file the program is started by"
    return ""


# -- H: what a person has to see first

def reaches(code: str, own: set) -> list:
    """What in CODE a person has to see before it is run; OWN are the program's other modules. A name can be reached
    in ways this does not see (a module that is allowed holds others): it keeps out what is plain, and `box` is what
    holds the rest."""
    found, nodes = set(), list(ast.walk(ast.parse(code)))
    named = {id(n.func) for n in nodes if isinstance(n, ast.Call) and n.args and _inside(n.args[0])}
    for node in nodes:
        if isinstance(node, ast.Import):
            found |= {f"import {a.name}" for a in node.names if a.name.split(".")[0] not in MODULES | own}
        elif isinstance(node, ast.ImportFrom) and not node.level and (node.module or "").split(".")[0] not in MODULES | own:
            found.add(f"import {node.module}")
        elif isinstance(node, ast.Name) and node.id in NAMES:
            found.add(node.id)
        elif isinstance(node, ast.Name) and node.id == "open" and id(node) not in named:
            found.add("open, of a file that is not named or not in its folder")
        elif isinstance(node, ast.Attribute) and (node.attr == "modules" or re.fullmatch(r"__\w+__", node.attr) and node.attr not in PLAIN):
            found.add(f".{node.attr}")
    return sorted(found)


def _inside(path) -> bool:
    return (isinstance(path, ast.Constant) and isinstance(path.value, str) and not path.value.startswith(("/", "~", "\\"))
            and ".." not in path.value and ":" not in path.value)


# -- S: what a run has been told so far

class Journal:
    """Everything a run was told from outside, in order, each beside what was asked. The next start is given it again
    for as long as it asks the same; from the first difference on it is dropped, and the start asks."""

    def __init__(self, folder: str, belongs: str):
        from hurm import memory
        self.folder, self.at = Path(folder), 0
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = open(self.folder / "lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Held(f"keep: another process is at work in {folder}") from None
        self.memory = memory.build({"sources": []}, self.folder)
        self.kept = self.memory.restore_point("journal", "run") or {"run": belongs, "used": 0, "answers": []}
        if self.kept["run"] != belongs:
            raise Held(f"keep: {folder} belongs to a run with another task, name, config or model")
        if self.kept["used"]:
            say(f"goes on after {self.kept['used']} requests, {len(self.kept['answers'])} answers kept")

    def save(self) -> None:
        self.memory.set_restore_point("journal", "run", self.kept)

    def answer(self, asked: str, ask):
        answers = self.kept["answers"]
        if self.at < len(answers) and answers[self.at][0] != asked:
            say(f"answer {self.at + 1} was to another question; it and those after it are dropped")
            del answers[self.at:]
        if self.at == len(answers):
            answers.append([asked, ask()])
            self.save()
        self.at += 1
        return answers[self.at - 1][1]


# -- one run under a guard

class Watch:
    """The guard at work: the engine asks it (engine.py), and so do the talks and the loops."""

    def __init__(self, guard: Guard):
        self.guard, self.used, self.journal, self.launch, self.doing = guard, 0, None, None, ""

    def open(self, company, launch) -> None:
        self.launch = launch
        if self.guard.keep:
            configs = [Path(path).read_text() for path in company.configs]
            self.journal = Journal(self.guard.keep, fingerprint([company.task, company.name, company.org, company.model.id, configs]))
            self.used = self.journal.kept["used"]

    def close(self) -> None:
        """The run is over and in its folder."""
        if self.journal:
            shutil.rmtree(self.journal.folder)

    def told(self, asked: list, ask):
        return self.journal.answer(fingerprint(asked), ask) if self.journal else ask()

    def request(self, model, messages: list, send) -> str:
        def ask():
            cap = self.guard.requests
            if cap is not None and self.used >= cap:
                raise Held(f"requests {cap}: stopped at request {self.used + 1}, in {self.doing}")
            self.used += 1
            if self.journal:                         # written down before it is sent: one that is cut off is spent too
                self.journal.kept["used"] = self.used
                self.journal.save()
            return send()
        return self.told(["model", model.id, messages], ask)

    def again(self, seen: Counter, what: tuple, where: str) -> bool:
        """Whether WHAT, a (who, text), has come once too often."""
        seen[what] += 1
        cap = self.guard.repeats
        if cap is None or seen[what] <= cap:
            return False
        say(f"repeats {cap}: stopped at {where}: {what[0]} said the same {seen[what]} times")
        return True

    # the four tools

    def start(self, folder: str) -> tuple:
        files = {path.name: path.read_text(encoding="utf-8") for path in sorted(Path(folder).glob("*.py"))}
        return tuple(self.told(["start", files], lambda: self._start(folder, files)))

    def _start(self, folder: str, files: dict) -> tuple:
        guard = self.guard
        if guard.check and "main.py" not in files:
            return True, "There is no main.py, which is the file the program is started by."
        if guard.check or guard.hold:                # what cannot be read here is not started either
            for name, code in files.items():
                try:
                    ast.parse(code)
                except (SyntaxError, ValueError) as failure:
                    return True, f"{name}, line {getattr(failure, 'lineno', '?')}: {type(failure).__name__}: {getattr(failure, 'msg', failure)}"
        if guard.hold:
            own, waits = {name[:-3] for name in files}, []
            for name, code in files.items():
                found = reaches(code, own)
                if found and f"{name} {fingerprint(code)}" not in guard.approved:
                    waits.append(f"{name} {fingerprint(code)} ({', '.join(found)})")
            if waits:
                raise Held(f"hold: the program waits for a person before it is started: {'; '.join(waits)}")
        if not (guard.check or guard.box):
            return tools.start(folder)
        code, said = box.boxed(folder, self.launch) if guard.box else box.run(["python3", "main.py"], folder)
        if "traceback" in said.lower() or guard.check and code:
            return True, said if "traceback" in said.lower() else f"The program ended with exit code {code}.\n{said}"
        return False, tools.FINE

    def install(self, module: str) -> None:
        def install():
            if not self.guard.hold:
                return tools.install(module)
            if not PACKAGE.fullmatch(module):
                raise Held(f"hold: {module!r} is not the name of a package")
            if f"package {module}" not in self.guard.approved:
                raise Held(f"hold: package {module} waits for a person before it is installed")
            subprocess.run(["pip", "install", module])
            tools.installed(module)
        self.told(["install", module], install)

    def picture(self, name: str, wanted: str) -> bytes:
        def order():
            if self.guard.hold and f"picture {name}" not in self.guard.approved:
                raise Held(f"hold: picture {name} ({wanted}) waits for a person before it is ordered")
            return base64.b64encode(tools.picture(wanted)).decode()
        return base64.b64decode(self.told(["picture", name, wanted], order))

    def listen(self) -> str:
        return self.told(["person"], tools.listen)
