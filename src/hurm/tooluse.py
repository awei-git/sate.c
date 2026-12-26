"""U · toolUse: scoped tools for observing, acting and delegating, including other agents.

Reads `tooluse.yaml` of a project package. A package holds no code except the scripts in `oracles/`
and `tools/` that its `script` tools name: every tool is one of a fixed set of kinds that this file provides,
and the package only chooses kinds and fixes their scope.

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
      - {name: to.refunds,  kind: handoff,    agent: refunds}
      - {name: check.fix,   kind: script,     script: oracles/check.py, sha256: "<64 hex digits>",
                            argv: [python3, "{script}", "{file}"], args: {file: "^checks/[a-z_]+[.]py$"},
                            timeout_s: 20}

The kinds, and the verb of U each one is:

    read_file, list_files, search    observe   files of the world, inside `paths`, minus `exclude`
    run                              observe   one fixed command, run in the world; the caller fills
                                               only the marks in `argv`, and each value must match
                                               its pattern in `args` and may not start with "-"
    script                           observe   a script the package carries, in its protected folder
                                               `oracles/` or in `tools/`, run as a `run` command is; `{script}` in
                                               `argv` is where it goes. It may also be handed text
                                               on its standard input (`input`)
    memory_read                      observe   one definition from a memory source, inside the
                                               calling agent's read scope
    write_file                       act       one file of the world inside `paths`; every write is
                                               read back before it counts
    delegate                         delegate  another agent of this system, or a whole child system
    handoff                          handoff   another agent of this system, which takes the task over:
                                               the caller's run ends there and nothing comes back to it

The world is the folder a system is pointed at when it is built. Every tool has a timeout, except
a `handoff`, which nobody waits for. Which tools one agent may call is fixed per agent at Create and
enforced by the interface.

A `run` tool is for a command that reads, such as `git log`. Nothing here can tell what a command
does, so a command that changes the world would be a write with no read-back: the package author
owns that choice, and the only kind that acts is `write_file`.

A `script` tool is how a package carries a check or a small command line of its own, written in
whatever language the machine runs, without a new kind in src. A script that judges lies in the
package's `oracles/` folder, which belongs to the human like the protected criteria; one that
judges nothing lies in `tools/`, and is the builder's to change in a candidate. Either way no
tool and no agent run writes into the running package, and no command reads it. Its `sha256` is the script as the owner read
it. The package is refused when the file is something else; the text read then is the one that
runs, from a folder of its own that the command cannot write; and a script that changed on disk
since is not run at all: the call stops, and a human is asked (hurm/human.py, `freeze`). As a
judge's evidence it is an Oracle: Evaluate's `oracle` check runs it on the candidate (sate/evaluate.py).
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import tempfile
import unicodedata
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from hurm import sandbox
from records import BadCall, PackageError

KINDS = {"read_file": "observe", "list_files": "observe", "search": "observe", "run": "observe",
         "script": "observe", "memory_read": "observe", "write_file": "act", "delegate": "delegate",
         "handoff": "handoff"}
SCOPED = ("read_file", "list_files", "search", "write_file")
KEYS = {"read_file": {"paths", "exclude", "max_lines"}, "list_files": {"paths", "exclude"},
        "search": {"paths", "exclude", "max_hits"}, "write_file": {"paths", "exclude"},
        "run": {"argv", "args", "max_chars"}, "script": {"script", "sha256", "argv", "args", "max_chars"},
        "memory_read": {"source"},
        "delegate": {"agent", "system", "budget"}, "handoff": {"agent"}}
MARK = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
ORACLES = "oracles"                                  # the package's protected folder of scripts
TOOLS = "tools"                                      # its command lines that judge nothing
SCRIPTS = (ORACLES, TOOLS)                           # where a script of a package lies
SCRIPT = "{script}"                                  # where in a script tool's argv the script goes
INPUT = "input"                                      # a script tool's standard input
MOST_INPUT = 200_000


@dataclass
class Tool:
    name: str
    kind: str
    mode: str
    timeout_s: float | None                          # None: a handoff, which nobody waits for
    spec: dict = field(default_factory=dict)
    takes: list = field(default_factory=list)       # the argument names the caller may give
    needs: list = field(default_factory=list)       # the ones it must give
    function: Callable | None = None                 # observe, act: fn(ctx, **args) -> dict
    readback: Callable | None = None                 # act: fn(ctx, args, result) -> bool
    target: str | None = None                        # delegate, handoff: the agent or child system it reaches
    budget: dict = field(default_factory=dict)
    unit: object = None                              # delegate: bound by the build file
    code: bytes | None = None                        # script: the script as the package was read with it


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
        self.paths = [_glob(_nfc(p)) for p in spec.get("paths", [])]
        self.exclude = [_glob(_nfc(p)) for p in spec.get("exclude", [])]

    def allows(self, rel: str) -> bool:
        rel = _nfc(rel)                              # one name, however its accents are stored
        return any(p.match(rel) for p in self.paths) and not any(p.match(rel) for p in self.exclude)

    def resolve(self, world: Path, rel) -> Path:
        """The file REL names in the world, or BadCall. No absolute path, no `..`, no link out."""
        if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
            raise BadCall(f"{rel!r} is not a path inside the world")
        parts = Path(rel).parts
        if ".." in parts:
            raise BadCall(f"{rel} is outside this tool's paths")
        _as_named(world, parts, rel)
        path, root = world / Path(*parts), world.resolve()
        real = path.resolve()
        if root not in real.parents:
            raise BadCall(f"{rel} leads outside the world")
        _as_named(root, real.relative_to(root).parts, rel)       # where it leads, as that is written there
        names = (Path(*parts).as_posix(), real.relative_to(root).as_posix())     # as it was named, and where that is:
        if not all(self.allows(n) for n in names):                               # a link is not a second name for a file
            raise BadCall(f"{rel} is outside this tool's paths")
        return path

    def files(self, world: Path, under: str = "") -> list:
        root = world / under if under else world
        if not root.is_dir():
            return []
        _as_named(world, Path(under).parts, under)
        home = world.resolve()
        if root.resolve() != home and home not in root.resolve().parents:      # a folder link on the way out
            raise BadCall(f"{under} leads outside the world")
        found = []
        for p in sorted(root.rglob("*")):
            rel, real = p.relative_to(world).as_posix(), p.resolve()
            if p.is_file() and not p.is_symlink() and self.allows(rel) and home in real.parents \
                    and self.allows(real.relative_to(home).as_posix()):       # nor through a linked folder
                _as_named(home, real.relative_to(home).parts, rel)
                found.append(rel)
        return found


def _nfc(name: str) -> str:
    return unicodedata.normalize("NFC", name)        # one name, however its accents are stored


def _as_named(world: Path, parts: tuple, rel: str):
    """BadCall if a part of the path is there under another spelling: a file system that takes
    `.GIT` for `.git` does not make that a second name for what a tool leaves out."""
    at = world
    for part in parts:
        if part not in (".", "") and os.path.lexists(at / part) and _nfc(part) not in map(_nfc, os.listdir(at)):
            raise BadCall(f"{rel} is not the name of anything in the world as it is written there")
        at = at / part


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
    def write_file(ctx, path, text):
        if not isinstance(text, str):
            raise BadCall("write_file writes text")
        target = scope.resolve(ctx.world, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        return {"path": path, "chars": len(text)}

    def written(ctx, args, result):
        """Read-back: the file holds exactly the text. Asked with RESULT None when a run restarts
        and must learn whether an interrupted write went through."""
        target = scope.resolve(ctx.world, args["path"])
        return target.is_file() and target.read_text() == args["text"]
    return write_file, written, ["path", "text"], ["path", "text"]


def _fits(tool, names, patterns, values):
    """BadCall unless each mark's value is text that matches its pattern and is not an option."""
    for name in names:
        value = values.get(name)
        if not isinstance(value, str) or value.startswith("-") or not re.fullmatch(patterns[name], value):
            raise BadCall(f"{tool.name}: {name}={value!r} does not match {patterns[name]}")


def _run(tool, runtime):
    argv, patterns, most = tool.spec["argv"], tool.spec.get("args", {}), tool.spec.get("max_chars", 20000)
    names = sorted({m for a in argv for m in MARK.findall(a)})

    def run(ctx, **values):
        _fits(tool, names, patterns, values)
        line = [MARK.sub(lambda m: values[m.group(1)], a) for a in argv]
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(ctx.workspace), "TMPDIR": str(ctx.workspace),
               "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C"}           # the command sees none of the caller's settings
        # held by the operating system: it reads the world and writes nowhere but its own workspace
        limits = sandbox.Limits(write=(ctx.workspace,), hide=runtime().sealed(ctx.world), show=(ctx.world,),
                                confined=True)
        limits = _held(tool, runtime(), ctx, line, limits)
        out, problem = runtime().launch(line, ctx.world, tool.timeout_s, env, limits)
        return {"exit": 1 if problem else 0, "stdout": out[:most], "truncated": len(out) > most,
                **({"problem": problem} if problem else {})}
    return run, names, names


def _held(tool, runtime, ctx, line, limits):
    """LIMITS as the command about to start is held to. Each link in its world that leads where it
    may not read is written down, by its name in the world and not by where it leads. Under
    sandbox-exec, which judges a path where it really lies, where it leads is hidden as well: the
    command finds a link that leads nowhere and does not learn whether a file is there. Under bwrap
    such a link already leads, in the command's root, to nothing or to what is hidden; hiding where
    it really lies would hide it too under a name another link reaches, which the record has in reach."""
    how = runtime.held(tool.name)
    if how == "none":
        return limits
    far = sandbox.out_of_reach(ctx.world, line, limits)
    if far:
        runtime.log("out_of_reach", {"what": tool.name, "run": ctx.run_id, "task": ctx.task_id, "links": list(far)})
    return limits if how == "bwrap" else dataclasses.replace(limits, hide=limits.hide + tuple(far.values()))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _script(tool, runtime):
    """A `run` command whose program is a script of the package. It is written out from what was
    read with the package, into a folder of its own that the command may read and not write."""
    argv, patterns, most = tool.spec["argv"], tool.spec.get("args", {}), tool.spec.get("max_chars", 20000)
    names = sorted({m for a in argv for m in MARK.findall(a)} - {SCRIPT[1:-1]})

    def script(ctx, **values):
        given = values.pop(INPUT, None)
        if given is not None and (not isinstance(given, str) or len(given) > MOST_INPUT):
            raise BadCall(f"{tool.name}: input is text, at most {MOST_INPUT} characters")
        _fits(tool, names, patterns, values)
        if tool.code is None:                         # built without its package: there is nothing reviewed to run
            raise PackageError(f"{tool.name}: {tool.spec['script']} was not read with the package")
        with tempfile.TemporaryDirectory(prefix="satec-oracle-") as home, \
                tempfile.TemporaryDirectory(prefix="satec-oracle-work-") as scratch:
            path = Path(home) / Path(tool.spec["script"]).name
            path.write_bytes(tool.code)
            path.chmod(0o500)
            line = [str(path) if a == SCRIPT else MARK.sub(lambda m: values[m.group(1)], a) for a in argv]
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": scratch,
                   "TMPDIR": scratch, "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1",
                   "PYTHONNOUSERSITE": "1"}
            limits = sandbox.Limits(write=(Path(scratch),), hide=runtime().sealed(ctx.world), show=(ctx.world, Path(home)),
                                    confined=True)
            limits = _held(tool, runtime(), ctx, line, limits)
            more = {} if given is None else {"stdin": given}
            out, problem = runtime().launch(line, ctx.world, tool.timeout_s, env, limits, **more)
        return {"exit": 1 if problem else 0, "stdout": out[:most], "truncated": len(out) > most,
                **({"problem": problem} if problem else {})}
    return script, [*names, INPUT], names


def tampered(tool, package_dir) -> str | None:
    """Why the script of TOOL on disk is not the one the package was read with, or None."""
    at = Path(package_dir)
    for part in Path(tool.spec["script"]).parts:
        at = at / part
        if at.is_symlink():
            return f"{tool.spec['script']} is a link now"
    try:
        now = sha256(at.read_bytes())
    except OSError as failure:
        return f"{tool.spec['script']} cannot be read now ({type(failure).__name__})"
    return None if now == tool.spec["sha256"] else f"{tool.spec['script']} changed since the package was read"


def _memory_read(tool):
    source = tool.spec["source"]

    def memory_read(ctx, name):
        return {"source": source, "name": name, "text": ctx.read(source, name)}
    return memory_read, ["name"], ["name"]


class ToolUse:
    def __init__(self, spec: dict, oracles: dict | None = None, home=None):
        self.tools, self.runtime = {}, None        # runtime: set by the build file; `run` launches through it
        self.home = Path(home) if home else None   # the package's folder: where its scripts are looked at again
        for t in spec["tools"]:
            kind = t["kind"]
            tool = Tool(name=t["name"], kind=kind, mode=KINDS[kind], timeout_s=t.get("timeout_s"),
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
            elif kind == "script":
                tool.code = (oracles or {}).get(t["script"])
                tool.function, tool.takes, tool.needs = _script(tool, lambda: self.runtime)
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
        if tool.mode in ("delegate", "handoff"):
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
        if kind == "handoff":
            if "timeout_s" in t:
                errors.append(f"tool {name!r}: a handoff has no `timeout_s`; the caller's run ends and waits for nothing")
        elif not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            errors.append(f"tool {name!r}: every tool carries a timeout (`timeout_s`, seconds)")
        unknown = set(t) - {"name", "kind", "timeout_s"} - KEYS[kind]
        if unknown:
            errors.append(f"tool {name!r}: a {kind} tool has no {', '.join(sorted(map(str, unknown)))}")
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
        if kind == "handoff" and t.get("agent") not in agents:
            errors.append(f"tool {name!r}: a handoff tool names the `agent` of this package that takes over; "
                          f"there is no agent {t.get('agent')!r}")
        if kind == "memory_read" and t.get("source") not in sources:
            errors.append(f"tool {name!r}: source {t.get('source')!r} is not a memory source")
        if kind == "run":
            errors += _check_run(name, t)
        if kind == "script":
            errors += _check_script(name, t)
    return errors


def _check_script(name, t) -> list:
    script, digest, argv = t.get("script"), t.get("sha256"), t.get("argv")
    errors = []
    parts = script.split("/") if isinstance(script, str) else []
    if not isinstance(script, str) or len(parts) < 2 or parts[0] not in SCRIPTS \
            or "\\" in script or any(p in ("", ".", "..") for p in parts):
        errors.append(f"tool {name!r}: `script` is a file in the package's {ORACLES}/ or {TOOLS}/ folder")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        errors.append(f"tool {name!r}: `sha256` is the script's digest as its owner read it (64 hex digits)")
    if not isinstance(argv, list) or argv.count(SCRIPT) != 1 or argv[0] == SCRIPT:
        errors.append(f"tool {name!r}: argv names the program that runs the script, and {SCRIPT} once, as a word "
                      "of its own")
        return errors
    if any(SCRIPT in a and a != SCRIPT for a in argv if isinstance(a, str)):
        return errors + [f"tool {name!r}: {SCRIPT} is a word of its own in argv"]
    if INPUT in (t.get("args") or {}):
        errors.append(f"tool {name!r}: {INPUT!r} is the script's standard input, not a mark")
    run = {**t, "argv": [a for a in argv if a != SCRIPT]}
    return errors + _check_run(name, run)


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


def build(spec: dict, oracles: dict | None = None, home=None) -> ToolUse:
    """ORACLES: the package's scripts, by path, as they were read and checked with it; HOME: the
    package's folder."""
    try:
        return ToolUse(spec, oracles, home)
    except (KeyError, TypeError) as exc:
        raise PackageError(f"tooluse: a tool could not be built: {exc}") from None
