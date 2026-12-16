"""U · toolUse: scoped functions for observing, acting and delegating, including other agents.

Reads the `hurm.tooluse` part of a project package:

    "tooluse": {"tools": [
      {"name": "ledger.read",   "mode": "observe",  "function": "tools/ledger.py:read", "timeout_s": 5},
      {"name": "ledger.charge", "mode": "act",      "function": "tools/ledger.py:charge",
                                                    "readback": "tools/ledger.py:charged", "timeout_s": 5},
      {"name": "ask.checker",   "mode": "delegate", "agent": "checker", "timeout_s": 60},
      {"name": "ask.pricing",   "mode": "delegate", "system": "pricing", "timeout_s": 300,
                                                    "budget": {"money_usd": 0.5}}
    ]}

Three modes, the three verbs of U. An `act` tool changes the world and must name a read-back: a
function that reads the changed state afterwards and says whether the change is there. A
`delegate` tool is another agent of this system or a whole child system; either way it is called
like any other tool. Every tool has a timeout.

This file holds what the package may connect. Which of them one agent may call is fixed per agent
at Create and enforced by the interface.
"""
from __future__ import annotations

import importlib.util
import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from records import PackageError

MODES = ("observe", "act", "delegate")


@dataclass
class Tool:
    name: str
    mode: str
    timeout_s: float
    function: Callable | None = None        # observe, act: fn(ctx, **args) -> dict
    readback: Callable | None = None        # act: fn(ctx, args, result) -> bool
    target: str | None = None               # delegate: the agent or child system it reaches
    budget: dict = field(default_factory=dict)
    unit: object = None                     # delegate: bound by the build file


@dataclass
class ToolContext:
    """What a tool function is handed. It holds no way to write memory."""
    agent: str
    run_id: str
    task_id: str
    world: Path                             # the system's own environment: files a tool acts on
    workspace: Path                         # the run's temporary folder
    read: Callable                          # read(source, name) inside the agent's read scope


class ToolUse:
    def __init__(self, spec: dict, package_dir):
        self.package_dir, self._modules, self.tools = Path(package_dir), {}, {}
        for t in spec["tools"]:
            self.tools[t["name"]] = Tool(
                name=t["name"], mode=t["mode"], timeout_s=t["timeout_s"],
                function=self._load(t["function"]) if t.get("function") else None,
                readback=self._load(t["readback"]) if t.get("readback") else None,
                target=t.get("agent") or t.get("system"), budget=dict(t.get("budget") or {}))

    def _load(self, ref: str) -> Callable:
        """`tools/ledger.py:charge` -> the function `charge` in that file of the package."""
        path, _, name = ref.partition(":")
        if path not in self._modules:
            file = self.package_dir / path
            spec = importlib.util.spec_from_file_location(f"package_tool_{abs(hash(str(file)))}", file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self._modules[path] = module
        return getattr(self._modules[path], name)

    def get(self, name: str) -> Tool | None:
        return self.tools.get(name)

    def takes(self, name: str) -> list:
        """The argument names a tool's function takes, after the context it is always handed."""
        tool = self.tools[name]
        return [] if tool.function is None else list(inspect.signature(tool.function).parameters)[1:]

    def misfit(self, name: str, args: dict) -> str | None:
        """Why ARGS do not fit the tool, found before anything runs. None: they fit."""
        tool = self.tools[name]
        if tool.function is None:
            return None
        try:
            inspect.signature(tool.function).bind(None, **args)
        except TypeError as problem:
            return f"{name} takes {', '.join(self.takes(name)) or 'no arguments'}: {problem}"
        return None

    def bind(self, name: str, unit):
        """Connect a delegate tool to the agent or child system it names."""
        self.tools[name].unit = unit


def check(spec: dict, package_dir, agents=(), systems=()) -> list:
    """What is wrong with the `hurm.tooluse` part, as a list of sentences. Empty: nothing."""
    errors, seen = [], set()
    for t in spec.get("tools", []):
        name = t.get("name")
        if not name or name in seen:
            errors.append(f"tool {name!r}: a tool needs a name of its own")
        seen.add(name)
        if t.get("mode") not in MODES:
            errors.append(f"tool {name!r}: mode must be one of {', '.join(MODES)}")
        if not isinstance(t.get("timeout_s"), (int, float)) or isinstance(t.get("timeout_s"), bool) or t["timeout_s"] <= 0:
            errors.append(f"tool {name!r}: every tool carries a timeout (`timeout_s`, seconds)")
        if t.get("mode") == "delegate":
            if bool(t.get("agent")) == bool(t.get("system")):
                errors.append(f"tool {name!r}: a delegate tool names one `agent` or one `system`")
            elif t.get("agent") and t["agent"] not in agents:
                errors.append(f"tool {name!r}: there is no agent {t['agent']!r} in this package")
            elif t.get("system") and t["system"] not in systems:
                errors.append(f"tool {name!r}: there is no child system {t['system']!r} in this package")
            continue
        for key in ("function",) + (("readback",) if t.get("mode") == "act" else ()):
            ref = t.get(key)
            if not ref:
                errors.append(f"tool {name!r}: `{key}` is missing" +
                              ("; a write that is not read back is not known to have happened" if key == "readback" else ""))
                continue
            path, _, fn = ref.partition(":")
            file = Path(package_dir) / path
            if not file.is_file() or not fn or f"def {fn}(" not in file.read_text():
                errors.append(f"tool {name!r}: {ref} is not a function in the package")
    return errors


def build(spec: dict, package_dir) -> ToolUse:
    try:
        return ToolUse(spec, package_dir)
    except (OSError, AttributeError, SyntaxError) as exc:
        raise PackageError(f"tooluse: a tool could not be loaded: {exc}") from None
