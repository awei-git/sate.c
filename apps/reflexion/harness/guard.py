"""What SATE.C adds to the converted loops, each part off unless a file asks for it.

    REFLEXION_GUARD=guard.yaml python main.py ...

    keep: runs/one          S  every reply is written down before it is used, and a run that was cut off goes on
                               from there without asking again. One folder for one run
    check: true             T  a reply without a usable test, code or reflection is not taken for one
    attempts: 2                asked this often for a usable one; after that the row says there was none
    hold: true              H  code is read before it is run, and code that reaches past a few modules waits for a person
    approved: [3f9c...]        what that person let through, by fingerprint
    tools: [Search]            the only tools a question agent may use
    box: true               B  each run of code in a process of its own, held by the operating system
    requests: 24            R  model requests for one item, or one trial at one question, over all its starts
    repeats: 3                 how often the same code or the same action counts

Without the file nothing here has any effect, and the loops do what upstream's do. A run that is held, or that
this file cannot start as written, ends with exit code 3. Every cap that stops something prints its value and
the step it did so at, on a line that begins with "guard: ".
"""
from __future__ import annotations

import ast
import fcntl
import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass, fields
from pathlib import Path

MODULES = {"math", "re", "collections", "itertools", "functools", "heapq", "bisect", "string", "typing", "operator", "random",
           "statistics", "fractions", "decimal", "copy", "datetime", "hashlib"}
NAMES = {"open", "eval", "exec", "compile", "input", "exit", "quit", "__import__", "getattr", "setattr", "delattr", "globals",
         "locals", "vars", "breakpoint", "__builtins__", "__loader__", "__spec__"}
PLAIN = {"__init__", "__name__", "__doc__", "__lt__", "__eq__", "__hash__", "__len__", "__repr__", "__str__"}
JUDGE = {"function_with_timeout", "get_output", "get_call_str", "PyExecutor", "ExecuteResult", "astunparse"}
SHAPES = {"keep": str, "check": bool, "attempts": int, "hold": bool, "approved": list, "tools": list, "box": bool,
          "requests": int, "repeats": int}


def say(text: str) -> None:
    print(f"guard: {text}", flush=True)


class Held(SystemExit):
    """The run stops here, for a person. No loop of upstream's catches it, and none may."""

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
    tools: tuple | None = None
    box: bool = False
    requests: int | None = None
    repeats: int | None = None

    @property
    def asks(self) -> int:
        """How often a part is asked for something usable."""
        return self.attempts if self.check else 1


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
    for one, needs in (("attempts", "check"), ("approved", "hold"), ("tools", "hold")):
        if one in spec and not getattr(guard, needs):
            raise Held(f"{path}: {one} without {needs} would do nothing")
    if guard.box:
        from hurm import sandbox
        if sandbox.backend() == "none":              # never on as written and off in truth
            raise Held("box: this machine has nothing to hold a process with (sandbox-exec or bwrap)")
    return guard


def fingerprint(value) -> str:
    text = value if isinstance(value, str) else repr(value)
    return hashlib.sha256(re.sub(r"0x[0-9a-f]+", "0x", text).encode()).hexdigest()[:16]


def reaches(code: str) -> list:
    """What in CODE a person has to see before it is run. A name can be reached in ways this does not see (a
    module that is allowed holds others): it keeps out what is plain, and `box` is what holds the rest."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):                # nothing of it will run
        return []
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {f"import {a.name}" for a in node.names if a.name.split(".")[0] not in MODULES}
        elif isinstance(node, ast.ImportFrom) and (node.level or (node.module or "").split(".")[0] not in MODULES):
            found.add(f"import {node.module}")
        elif isinstance(node, ast.Name) and node.id in NAMES:
            found.add(node.id)
        elif isinstance(node, ast.Attribute) and re.fullmatch(r"__\w+__", node.attr) and node.attr not in PLAIN:
            found.add(f".{node.attr}")
        bound = ([node.name] if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else
                 [node.id] if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load) else
                 [a.asname or a.name for a in node.names] if isinstance(node, (ast.Import, ast.ImportFrom)) else [])
        found |= {f"{name}, which the tests are run with" for name in bound if name in JUDGE}
    return sorted(found)


class Journal:
    """The replies of one unit, in order, each beside what was asked. The next start is given them again for as
    long as it asks the same; from the first difference on they are dropped, and it asks."""

    def __init__(self, name: str, memory, folder: Path):
        self.name, self.memory, self.folder, self.at = name, memory, folder, 0
        folder.mkdir(parents=True, exist_ok=True)
        self.lock = open(folder / "lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Held(f"{name}: another process is at work on it in {folder}") from None
        kept = memory.restore_point("journal", name) or {"used": 0, "replies": []}
        self.used, self.replies = kept["used"], kept["replies"]
        if self.used:
            say(f"{name}: goes on after {self.used} requests, {len(self.replies)} answers kept")

    def save(self) -> None:
        self.memory.set_restore_point("journal", self.name, {"used": self.used, "replies": self.replies})

    def spend(self) -> None:
        self.used += 1
        self.save()

    def next(self, asked: str):
        """(whether the answer to ASKED is here, the answer)."""
        if self.at < len(self.replies):
            if self.replies[self.at][0] == asked:
                self.at += 1
                return True, self.replies[self.at - 1][1]
            say(f"{self.name}: answer {self.at + 1} was to another question; it and those after it are dropped")
            del self.replies[self.at:]
        return False, None

    def add(self, asked: str, answer):
        self.replies.append([asked, answer])
        self.at += 1
        self.save()
        return answer

    def close(self, forget: bool = False) -> None:
        if forget:                                   # what it was for is in the log now
            shutil.rmtree(self.folder)
        self.lock.close()


def pending(guard: Guard, dataset: list, log_path: str, upstream):
    """The items without a row in the log, each with the number of rows before it. UPSTREAM(dataset, log_path)
    does it by counting rows; this goes by name, and first takes off a last row that was cut off."""
    if not guard.keep:
        yield from upstream(dataset, log_path)
        return
    rows = {r["name"] for r in logged(guard, dataset, log_path)}
    left = [item for item in dataset if item["name"] not in rows]
    for i, item in enumerate(left, len(rows)):
        yield i, item


def solved_before(guard: Guard, dataset: list, log_path: str, upstream: int) -> int:
    return sum(bool(r["is_solved"]) for r in logged(guard, dataset, log_path)) if guard.keep else upstream


def logged(guard: Guard, dataset: list, log_path: str) -> list:
    names = [item.get("name") for item in dataset]
    if None in names or len(set(names)) != len(names):
        raise Held("keep: the items have no names of their own, and rows are found by name")
    keep = Path(guard.keep)
    keep.mkdir(parents=True, exist_ok=True)
    if not (keep / "log").exists():
        (keep / "log").write_text(os.path.abspath(log_path))
    if (keep / "log").read_text() != os.path.abspath(log_path):
        raise Held(f"keep: {keep} belongs to another log")
    path = Path(log_path)
    if not path.exists():
        return []
    data = path.read_bytes()
    whole = data[:data.rfind(b"\n") + 1]
    if whole != data:
        say(f"the last {len(data) - len(whole)} bytes of the log are half a row; taken off")
        os.truncate(path, len(whole))
    try:
        rows = [json.loads(line) for line in whole.splitlines()]
        found = [r["name"] for r in rows]
    except (ValueError, KeyError, TypeError):
        raise Held(f"keep: {path} holds a row that cannot be read") from None
    if set(found) - set(names) or len(set(found)) != len(found):
        raise Held(f"keep: {path} is not the log of these items")
    return rows
