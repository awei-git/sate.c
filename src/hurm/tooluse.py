"""U · toolUse: scoped tools for observing, acting and delegating, including other agents.

Reads `tooluse.yaml` of a project package. A package holds no code: every tool is one of a fixed
set of kinds that this file provides, and the package only chooses kinds and fixes their scope.

    tools:
      - {name: repo.read,   kind: read_file,  paths: ["**/*.py", "**/*.md"], timeout_s: 10}
      - {name: repo.list,   kind: list_files, paths: ["**/*"], exclude: [".git/**"], timeout_s: 10}
      - {name: repo.search, kind: search,     paths: ["**/*.py"], timeout_s: 10}
      - {name: notes.write, kind: write_file, paths: ["RELEASE_NOTES.draft.md"], timeout_s: 10}
      - {name: git.log,     kind: run,        argv: [git, log, "--format=%h %s", "{range}"],
                            args: {range: "^[A-Za-z0-9._/~^-]+[.][.][A-Za-z0-9._/~^-]+$"}, timeout_s: 20}
      - {name: prompt.read, kind: memory_read, source: prompts, timeout_s: 5}
      - {name: ask.checker, kind: delegate,   agent: checker, timeout_s: 300}
      - {name: ask.desk,    kind: delegate,   system: desk, timeout_s: 900, budget: {money_usd: 0.5}}

The kinds, and the verb of U each one is:

    read_file, list_files, search    observe   files of the world, inside `paths`, minus `exclude`
    run                              observe   one fixed command, run in the world; the caller fills
                                               only the marks in `argv`, and each value must match
                                               its pattern in `args` and may not start with "-"
    memory_read                      observe   one definition from a memory source, inside the
                                               calling agent's read scope
    write_file                       act       one file of the world inside `paths`; every write is
                                               read back before it counts
    delegate                         delegate  another agent of this system, or a whole child system

A write is atomic: the text goes to a file beside the target and replaces it in one step. Two
options make a write_file a ledger entry, the contract held by the tool and not by a prompt:

    once: true        the file is written once. Writing the same text again changes nothing and
                      says so (`already: true`); writing other text is refused as a conflict.
    text: <pattern>   the text must match the pattern whole, such as a positive amount.

A delegate tool may name delegate tools it comes `after` (satec/interaction.py): it is reached only
once each of them has returned accepted work in the same run.

The world is the folder a system is pointed at when it is built. Every tool has a timeout. Which
tools one agent may call is fixed per agent at Create and enforced by the interface.

A `run` tool is for a command that reads, such as `git log`. Nothing here can tell what a command
does, so a command that changes the world would be a write with no read-back: the package author
owns that choice, and the only kind that acts is `write_file`.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from records import BadCall, PackageError

KINDS = {"read_file": "observe", "list_files": "observe", "search": "observe", "run": "observe",
         "memory_read": "observe", "write_file": "act", "delegate": "delegate"}
SCOPED = ("read_file", "list_files", "search", "write_file")
KEYS = {"read_file": {"paths", "exclude", "max_lines"}, "list_files": {"paths", "exclude"},
        "search": {"paths", "exclude", "max_hits"}, "write_file": {"paths", "exclude", "once", "text"},
        "run": {"argv", "args", "max_chars"}, "memory_read": {"source"},
        "delegate": {"agent", "system", "budget", "after"}}
MARK = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


@dataclass
class Tool:
    name: str
    kind: str
    mode: str
    timeout_s: float
    spec: dict = field(default_factory=dict)
    takes: list = field(default_factory=list)       # the argument names the caller may give
    needs: list = field(default_factory=list)       # the ones it must give
    function: Callable | None = None                 # observe, act: fn(ctx, **args) -> dict
    readback: Callable | None = None                 # act: fn(ctx, args, result) -> bool
    target: str | None = None                        # delegate: the agent or child system it reaches
    budget: dict = field(default_factory=dict)
    unit: object = None                              # delegate: bound by the build file


@dataclass
class ToolContext:
    """What a tool is handed. It holds no way to write memory."""
    agent: str
    run_id: str
    task_id: str
    world: Path                             # the folder the system's tools act on
    workspace: Path                         # the run's temporary folder
    read: Callable                          # read(source, name) inside the agent's read scope


# -- paths: a glob where `**` crosses folders and `*` does not

def _glob(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


class Scope:
    """The files of the world one tool may touch."""

    def __init__(self, spec: dict):
        self.paths = [_glob(p) for p in spec.get("paths", [])]
        self.exclude = [_glob(p) for p in spec.get("exclude", [])]

    def allows(self, rel: str) -> bool:
        return any(p.match(rel) for p in self.paths) and not any(p.match(rel) for p in self.exclude)

    def resolve(self, world: Path, rel) -> Path:
        """The file REL names in the world, or BadCall. No absolute path, no `..`, no link out."""
        if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
            raise BadCall(f"{rel!r} is not a path inside the world")
        parts = Path(rel).parts
        if ".." in parts or not self.allows(Path(*parts).as_posix()):
            raise BadCall(f"{rel} is outside this tool's paths")
        path, root = world / Path(*parts), world.resolve()
        if root not in path.resolve().parents:
            raise BadCall(f"{rel} leads outside the world")
        return path

    def files(self, world: Path, under: str = "") -> list:
        root = world / under if under else world
        if not root.is_dir():
            return []
        found = []
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(world).as_posix()
            if p.is_file() and not p.is_symlink() and self.allows(rel):
                found.append(rel)
        return found


def _text(path: Path) -> str:
    if not path.is_file():
        raise BadCall(f"{path.name}: no such file")
    try:
        return path.read_text()
    except (UnicodeDecodeError, OSError) as exc:
        raise BadCall(f"{path.name} cannot be read as text: {type(exc).__name__}") from None


# -- the kinds

def _read_file(tool, scope):
    most = tool.spec.get("max_lines", 400)

    def read_file(ctx, path, start=1, end=None):
        lines = _text(scope.resolve(ctx.world, path)).splitlines()
        try:                                         # left out or empty: from the first line, to the last
            start = max(1, int(start)) if start not in (None, "") else 1
            end = int(end) if end not in (None, "") else None
        except (TypeError, ValueError):
            raise BadCall(f"{tool.name}: start and end are line numbers") from None
        end = min(len(lines), start + most - 1, end if end else len(lines))
        return {"path": path, "from": start, "to": end, "total_lines": len(lines),
                "text": "\n".join(f"{n}| {lines[n - 1]}" for n in range(start, end + 1))}
    return read_file, ["path", "start", "end"], ["path"]


def _list_files(tool, scope):
    def list_files(ctx, under=""):
        if under and (not isinstance(under, str) or under.startswith("/") or ".." in Path(under).parts):
            raise BadCall(f"{under!r} is not a folder inside the world")
        return {"files": scope.files(ctx.world, under)}
    return list_files, ["under"], []


def _search(tool, scope):
    most = tool.spec.get("max_hits", 50)

    def search(ctx, text):
        if not isinstance(text, str) or not text.strip():
            raise BadCall("search needs some text to look for")
        hits, needle = [], text.lower()
        for rel in scope.files(ctx.world):
            try:
                lines = (ctx.world / rel).read_text().splitlines()
            except (UnicodeDecodeError, OSError):
                continue
            hits += [{"path": rel, "line": n, "text": line.strip()[:200]}
                     for n, line in enumerate(lines, 1) if needle in line.lower()]
            if len(hits) >= most:
                return {"hits": hits[:most], "more": True}
        return {"hits": hits, "more": False}
    return search, ["text"], ["text"]


def _write_file(tool, scope):
    once, pattern = bool(tool.spec.get("once")), tool.spec.get("text")

    def write_file(ctx, path, text):
        if not isinstance(text, str):
            raise BadCall("write_file writes text")
        if pattern is not None and not re.fullmatch(pattern, text):
            raise BadCall(f"{tool.name}: the text {text[:60]!r} does not match {pattern}")
        target = scope.resolve(ctx.world, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        tmp.write_text(text)
        try:
            if not once:
                os.replace(tmp, target)                   # one step: the old text or the new, never half
                return {"path": path, "chars": len(text)}
            try:
                os.link(tmp, target)                      # one step, and only if there is no entry yet
            except FileExistsError:
                held = target.read_text()
                if held != text:
                    raise BadCall(f"{tool.name}: {path} already holds {held[:60]!r}; it is written once") from None
                return {"path": path, "chars": len(text), "already": True}
            return {"path": path, "chars": len(text)}
        finally:
            tmp.unlink(missing_ok=True)

    def written(ctx, args, result):
        """Read-back: the file holds exactly the text. Asked with RESULT None when a run restarts
        and must learn whether an interrupted write went through."""
        target = scope.resolve(ctx.world, args["path"])
        return target.is_file() and target.read_text() == args["text"]
    return write_file, written, ["path", "text"], ["path", "text"]


def _run(tool, runtime):
    argv, patterns, most = tool.spec["argv"], tool.spec.get("args", {}), tool.spec.get("max_chars", 20000)
    names = sorted({m for a in argv for m in MARK.findall(a)})

    def run(ctx, **values):
        for name in names:
            value = values.get(name)
            if not isinstance(value, str) or value.startswith("-") or not re.fullmatch(patterns[name], value):
                raise BadCall(f"{tool.name}: {name}={value!r} does not match {patterns[name]}")
        line = [MARK.sub(lambda m: values[m.group(1)], a) for a in argv]
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(ctx.workspace),
               "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C"}           # the command sees none of the caller's settings
        out, problem = runtime().launch(line, ctx.world, tool.timeout_s, env)
        return {"exit": 1 if problem else 0, "stdout": out[:most], "truncated": len(out) > most,
                **({"problem": problem} if problem else {})}
    return run, names, names


def _memory_read(tool):
    source = tool.spec["source"]

    def memory_read(ctx, name):
        return {"source": source, "name": name, "text": ctx.read(source, name)}
    return memory_read, ["name"], ["name"]


class ToolUse:
    def __init__(self, spec: dict):
        self.tools, self.runtime = {}, None        # runtime: set by the build file; `run` launches through it
        for t in spec["tools"]:
            kind = t["kind"]
            tool = Tool(name=t["name"], kind=kind, mode=KINDS[kind], timeout_s=t["timeout_s"],
                        spec={k: v for k, v in t.items() if k not in ("name", "kind", "timeout_s")},
                        target=t.get("agent") or t.get("system"), budget=dict(t.get("budget") or {}))
            scope = Scope(t) if kind in SCOPED else None
            if kind == "read_file":
                tool.function, tool.takes, tool.needs = _read_file(tool, scope)
            elif kind == "list_files":
                tool.function, tool.takes, tool.needs = _list_files(tool, scope)
            elif kind == "search":
                tool.function, tool.takes, tool.needs = _search(tool, scope)
            elif kind == "write_file":
                tool.function, tool.readback, tool.takes, tool.needs = _write_file(tool, scope)
            elif kind == "run":
                tool.function, tool.takes, tool.needs = _run(tool, lambda: self.runtime)
            elif kind == "memory_read":
                tool.function, tool.takes, tool.needs = _memory_read(tool)
            self.tools[t["name"]] = tool

    def get(self, name: str) -> Tool | None:
        return self.tools.get(name)

    def takes(self, name: str) -> list:
        """The argument names a tool takes."""
        return list(self.tools[name].takes)

    def misfit(self, name: str, args: dict) -> str | None:
        """Why ARGS do not fit the tool, found before anything runs. None: they fit."""
        tool = self.tools[name]
        if tool.mode == "delegate":
            return None
        unknown = sorted(set(args) - set(tool.takes))
        missing = [a for a in tool.needs if a not in args]
        if unknown or missing:
            return (f"{name} takes {', '.join(tool.takes) or 'no arguments'}"
                    + (f"; unknown: {', '.join(unknown)}" if unknown else "")
                    + (f"; missing: {', '.join(missing)}" if missing else ""))
        return None

    def bind(self, name: str, unit):
        """Connect a delegate tool to the agent or child system it names."""
        self.tools[name].unit = unit


SHAPE = {"tools": [{"name": "str", "kind": "str", "timeout_s": "num", "paths": ["str"], "exclude": ["str"],
                    "max_lines": "int", "max_hits": "int", "argv": ["text"], "args": {"*": "str"}, "max_chars": "int",
                    "source": "str", "agent": "str", "system": "str", "budget": {"*": "num"},
                    "once": "bool", "text": "str", "after": ["str"]}]}


def check(spec: dict, agents=(), systems=(), sources=()) -> list:
    """What is wrong with tooluse.yaml, as a list of sentences. Empty: nothing."""
    if not isinstance(spec, dict) or set(spec) != {"tools"} or not isinstance(spec["tools"], list):
        return ["tooluse.yaml: holds one key, `tools`, a list"]
    errors, seen = [], set()
    for t in spec["tools"]:
        if not isinstance(t, dict):
            errors.append("tooluse.yaml: every tool is a mapping")
            continue
        name, kind = t.get("name"), t.get("kind")
        if not name or name in seen:
            errors.append(f"tool {name!r}: a tool needs a name of its own")
        seen.add(name)
        if kind not in KINDS:
            errors.append(f"tool {name!r}: kind must be one of {', '.join(KINDS)}")
            continue
        timeout = t.get("timeout_s")
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            errors.append(f"tool {name!r}: every tool carries a timeout (`timeout_s`, seconds)")
        unknown = set(t) - {"name", "kind", "timeout_s"} - KEYS[kind]
        if unknown:
            errors.append(f"tool {name!r}: a {kind} tool has no {', '.join(sorted(unknown))}")
        if kind in SCOPED and (not isinstance(t.get("paths"), list) or not t["paths"]
                               or not all(isinstance(p, str) and p for p in t["paths"])):
            errors.append(f"tool {name!r}: a {kind} tool names the files it may touch (`paths`)")
        if kind == "delegate":
            if bool(t.get("agent")) == bool(t.get("system")):
                errors.append(f"tool {name!r}: a delegate tool names one `agent` or one `system`")
            elif t.get("agent") and t["agent"] not in agents:
                errors.append(f"tool {name!r}: there is no agent {t['agent']!r} in this package")
            elif t.get("system") and t["system"] not in systems:
                errors.append(f"tool {name!r}: there is no child system {t['system']!r} in this package")
        if kind == "memory_read" and t.get("source") not in sources:
            errors.append(f"tool {name!r}: source {t.get('source')!r} is not a memory source")
        if kind == "run":
            errors += _check_run(name, t)
        if kind == "write_file" and "text" in t:
            try:
                re.compile(t["text"])
            except (re.error, TypeError):
                errors.append(f"tool {name!r}: text is not a pattern")
    delegates = {t.get("name") for t in spec["tools"] if isinstance(t, dict) and t.get("kind") == "delegate"}
    for t in spec["tools"]:
        for before in (t.get("after") or []) if isinstance(t, dict) else []:
            if before not in delegates or before == t.get("name"):
                errors.append(f"tool {t.get('name')!r}: after {before!r}: another delegate tool of this package")
    return errors


def _check_run(name, t) -> list:
    argv, patterns = t.get("argv"), t.get("args") or {}
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv):
        return [f"tool {name!r}: a run tool fixes its command as `argv`, a list of words"]
    if MARK.search(argv[0]):
        return [f"tool {name!r}: the command itself is fixed; only its arguments may be filled in"]
    marks, errors = {m for a in argv for m in MARK.findall(a)}, []
    for m in sorted(marks - set(patterns)):
        errors.append(f"tool {name!r}: {{{m}}} in argv has no pattern in `args`")
    for m in sorted(set(patterns) - marks):
        errors.append(f"tool {name!r}: args.{m} is not a mark in argv")
    for m, p in patterns.items():
        try:
            re.compile(p)
        except (re.error, TypeError):
            errors.append(f"tool {name!r}: args.{m} is not a pattern")
    return errors


def build(spec: dict) -> ToolUse:
    try:
        return ToolUse(spec)
    except (KeyError, TypeError) as exc:
        raise PackageError(f"tooluse: a tool could not be built: {exc}") from None
