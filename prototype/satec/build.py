"""Build a runnable system from its project package.

    python -m satec build PACKAGE --out DIR [--strict] [--no-verify]
    python -m satec regress DIR

`build` reads a project package (satec/package.py; docs/builder.md §2): a directory whose index,
project.json, is checked for its keys and types first, then every file it references. It writes,
into DIR:

  project.json           a project file with the structure of framework/project.template.json
  <name>_built_tools.py  the tools the file whitelists: generated ones, and a wrapper around each
                         of the package's own tools that logs it and, for an act tool, reads it back
  <the package's tool files> its own tool code, as the package gives it
  seed/                  the package's files: the artifacts, the checks, the probe, fixtures
  regression/            a replay set derived from the criteria: cases.json, replay/*.json, the
                         package's known-good artifacts, and its tests of its own tools
  assumptions.json       every value the package left open and the builder filled in, with the reason
  BUILD.md               what was read, every assumption, what needs a human, and the results of
                         the checks below

Then it checks what it wrote: the template check, the engine's own check, an import of every
tool, the package's tests of its own tools, and the replay set, offline. Nothing the package leaves open
is decided silently: it is an assumption in assumptions.json and BUILD.md, and `--strict`
refuses to finish with any.

`regress` runs a built directory's replay set again and prints one line per case.

The builder writes no prompt, no check and no tool of its own making. Prompts are the package's
text; checks, probes and tools are its code. What it generates is the wiring: memory
sources and read rights derived from what each prompt reads, the flow, the generic tools, the
budget lines and the cases.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import string
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from . import checkout

ROOT = checkout.find()                       # the repository: the template and its checker
SYSTEMS_DIR = "systems"           # a called system: its package in PACKAGE/systems/NAME, built into OUT/systems/NAME
DEFAULT_MODEL, DEFAULT_EFFORT = "claude-haiku-5-5", "low"
from .flow import KEEP_DELIVERED  # noqa: E402  the engine's default, when the package sets none
FILE_ROLES = {"artifact": "artifact", "checks": "checks", "probe": "probe", "fixture": "fixture",
              "known-good": "known-good", "known good": "known-good", "reference": "known-good",
              "tool": "tool", "tool-tests": "tool-tests", "tool tests": "tool-tests", "state": "state",
              "input": "input"}
RUN_START = "run-start"     # in the working directory: the state files as the run started them
WORKER_INPUTS = {"artifact", "last_checks", "last_review", "last_probe", "criteria"}
EVALUATOR_INPUTS = {"artifact", "patch", "protected", "checks", "probe", "criteria"}
EVALUATOR = "evaluator"                      # a criterion's instrument when the evaluator alone judges it


class BuildError(Exception):
    """The package cannot be built; the message says what a human has to supply."""


def _project_file():
    if ROOT is None:
        checkout.require("build")                # raises, saying what to do
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import project_file
    finally:
        sys.path.pop(0)
    return project_file


def _key(name: str):
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()


_REQ = object()


def _const(node):
    """The value of a default written as a constant (a number, a string, True, None, a negative
    number). Anything else is refused: the builder runs none of the package's code to read it."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant) \
            and isinstance(node.operand.value, (int, float)):
        return -node.operand.value
    raise BuildError("a default that is not a constant (number, string, True/False, None)")


def _signature(source: str, fn: str):
    """[(name, default or _REQ)] of a top-level function in `source`, or None when it has none."""
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and node.name == fn:
            a = node.args
            if a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs:
                raise BuildError(f"{fn}: the builder takes plain positional-or-keyword parameters only")
            defaults = [_REQ] * (len(a.args) - len(a.defaults)) + [_const(d) for d in a.defaults]
            return [(arg.arg, d) for arg, d in zip(a.args, defaults)]
    return None


# --- deciding what the package leaves open ---------------------------------------------------------


class Plan:
    """What will be written, with the assumptions and the open questions collected on the way."""

    def __init__(self, doc):
        self.doc, self.assumptions, self.needs_human = doc, [], []
        self.returned = []                 # artifacts written by code from a called system's file

    def assume(self, field, value, why):
        self.assumptions.append({"field": field, "value": value, "why": why})
        return value

    def ask(self, what, blocking=False):
        self.needs_human.append({"what": what, "blocking": blocking})


def _validate(name):
    return "python" if name.endswith(".py") else "json" if name.endswith(".json") else "text"


def plan(doc: dict) -> Plan:
    p = Plan(doc)
    files = {r: [f for f in doc["files"] if f["role"] == r] for r in set(FILE_ROLES.values())}
    workers = [a for a in doc["agents"] if a["role"] == "worker"]
    evaluators = [a for a in doc["agents"] if a["role"] == "evaluator"]
    others = [a for a in doc["agents"] if a["role"] not in ("worker", "evaluator")]
    if not doc["goal"]:
        p.ask("the package has no Goal section", blocking=True)
    if not workers:
        p.ask("the package names no worker agent; the builder needs at least one", blocking=True)
    if len(evaluators) > 1:
        p.ask(f"the package names {len(evaluators)} evaluators; the builder takes at most one", blocking=True)
    for a in others:
        p.ask(f"agent {a['id']}: role \"{a['role']}\" is not one the builder wires (worker, evaluator)",
              blocking=True)
    for role in ("checks", "probe"):
        if len(files[role]) > 1:
            p.ask(f"the package names {len(files[role])} {role} files; the builder takes at most one", blocking=True)
    for a in workers + evaluators:
        if not a["prompt"]:
            p.ask(f"agent {a['id']}: no `Prompt:` block; the builder does not write prompts", blocking=True)
        if not a["system"]:
            p.assume(f"agents.{a['id']}.system_prompt", None,
                     "the package gives no `System:` line for this agent; the call has no system prompt")
    if not doc["criteria"]:
        p.ask("the package has no criteria; nothing would say when the work is done", blocking=True)

    # artifacts: each worker rewrites exactly one
    worker_ids = [w["id"] for w in workers]
    # an artifact whose writer is a tool that calls a system: written by code from the file of the
    # same name that system returned (a fact travels by code, not through a model retyping it)
    delegates = {t["name"]: t for t in doc["tools"] if t["mode"] == "delegate"}
    p.returned = [f for f in files["artifact"] if f["owner"] in delegates]
    # an artifact whose writer is an observe tool of the package: a file built by code from what
    # this system already holds. An input of a system this one calls is built right before the
    # call that takes it; any other (a file of facts) right after every call of a system
    observers = {t["name"] for t in doc["tools"] if t["mode"] == "observe"}
    p.derived = [f for f in files["artifact"] if f["owner"] in observers]
    arts = [f for f in files["artifact"] if f["owner"] not in delegates and f["owner"] not in observers]
    if not arts:
        p.ask("the package names no artifact file (the file a worker rewrites)", blocking=True)
    for f in arts:
        if f["owner"] is None and len(workers) == 1:
            f["owner"] = workers[0]["id"]
        if f["owner"] not in worker_ids:
            p.ask(f"artifact {f['name']}: its owner {f['owner']!r} is not a worker of the package; with more than one "
                  "worker each artifact names its worker in `writers`", blocking=True)
    for w in worker_ids:
        owned = [f["name"] for f in arts if f["owner"] == w]
        if len(owned) != 1:
            p.ask(f"worker {w} owns {len(owned)} artifacts ({', '.join(owned) or 'none'}); each worker rewrites "
                  "exactly one", blocking=True)
    good = {f["name"]: f for f in files["known-good"]}
    by_code = {f["name"]: f["owner"] for f in p.derived + p.returned}
    for name in good:
        if name in by_code:                 # what to do, said: a revise round reads this text
            p.ask(f"known-good file {name} is written by code (tool {by_code[name]}): a file code writes has no "
                  "known-good, since no worker's output is compared with it; remove it from the known-good files",
                  blocking=True)
        elif name not in {f["name"] for f in arts}:
            p.ask(f"known-good file {name} is not the name of an artifact; a known-good file names an artifact a "
                  f"worker writes: {', '.join(f['name'] for f in arts) or 'none'}", blocking=True)
    p.artifacts = sorted(arts, key=lambda f: worker_ids.index(f["owner"]) if f["owner"] in worker_ids else 0)
    p.single = len(p.artifacts) == 1
    for f in p.artifacts:
        f["key"] = _key(f["name"])
        f["source"] = "artifact" if p.single else f"artifact.{f['key']}"
        f["validate"] = _validate(f["name"])
        f["known_good"] = good[f["name"]]["text"] if f["name"] in good else None
    outputs = {x["name"]: x.get("outputs") or [] for x in doc.get("systems") or []}
    for f in p.returned:
        f.update(key=_key(f["name"]), source=f"artifact.{_key(f['name'])}", validate=_validate(f["name"]),
                 known_good=None, system=delegates[f["owner"]]["function"][len("system:"):])
        if f["name"] not in outputs.get(f["system"], []):
            p.ask(f"artifact {f['name']}: its writer {f['owner']} calls {f['system']}, which has no artifact of that "
                  f"name to return ({', '.join(outputs.get(f['system'], [])) or 'none'})", blocking=True)
        p.assume(f"memory.{f['name']}", f"written by {f['owner']}",
                 f"when a call of {f['owner']} is accepted, the engine writes the {f['name']} {f['system']} returned "
                 "into it, as returned; a call not accepted leaves it empty. No worker writes it")
    readers = {}
    for x in doc.get("systems") or []:
        for n in x["inputs"]:
            readers.setdefault(n, []).append(x["name"])
    for f in p.derived:
        f.update(key=_key(f["name"]), source=f"artifact.{_key(f['name'])}", validate=_validate(f["name"]),
                 known_good=None, systems=readers.get(f["name"], []))
        if not f["systems"]:
            if not delegates:
                p.ask(f"artifact {f['name']}: its writer {f['owner']} is an observe tool, which writes a file built by "
                      "code from what a system holds: an input of a system it calls, or the facts of each call; this "
                      "system calls none", blocking=True)
                continue
            p.assume(f"memory.{f['name']}", f"recorded by {f['owner']}",
                     f"after every call of a system, made or not, the engine runs {f['owner']} on this system's files "
                     f"and its tool log and writes the {f['name']} it returns (empty when its ok is false). No agent "
                     "writes it; before any call it holds its seed")
            continue
        p.assume(f"memory.{f['name']}", f"derived by {f['owner']}",
                 f"before each call of {', '.join(f['systems'])}, the engine runs {f['owner']} on this system's files "
                 f"and writes the {f['name']} it returns, which the call passes; when its ok is false or it returns no "
                 f"{f['name']}, the system is not called. No agent writes it")
    p.files = {r: (files[r][0] if files[r] else None) for r in ("checks", "probe")}
    p.fixtures = files["fixture"] + files["input"]      # an input is read like a fixture, and protected
    p.inputs = files["input"]
    p.states = files["state"]
    for f in p.states:
        if f["name"] in {a["name"] for a in arts}:
            p.ask(f"state file {f['name']} is also an artifact; a file is one or the other", blocking=True)
    p.tool_files = files["tool"]
    p.tool_tests = files["tool-tests"]
    p.workers = workers
    p.evaluator = evaluators[0] if evaluators else None
    p.protected = [f for f in (p.files.get("checks"), p.files.get("probe")) if f] + p.fixtures
    if p.evaluator is None and workers:
        p.assume("judge", "mechanical verdict",
                 "the package names no evaluator; a generated tool accepts when every protected file is intact "
                 "and every instrument passes, and sends the work back otherwise")

    # the package's own tools
    p.tools = []
    code = {f["name"]: f["text"] for f in p.tool_files}
    # the systems this one calls as tools (toolUse, recursion; framework/bindings.md §5): each a
    # package of its own in systems/NAME/, built and checked before this one (`build`)
    p.systems = []
    called = {x["name"]: x for x in doc.get("systems") or []}
    mine = {f["name"] for f in doc["files"]}
    for t in [t for t in doc["tools"] if t["mode"] == "delegate"]:
        x = called[t["function"][len("system:"):]]
        held = [n for n in x["inputs"] if n in mine]
        built_by = {f["name"]: f["owner"] for f in p.derived if f["name"] in held}
        given = [n for n in x["inputs"] if n not in held]
        outcome = ("returns its Output: status (delivered only when its own checks accepted the run), the owner's "
                   "answer at each of its judgment points, the acts it carried out, and its files when delivered.")
        p.systems.append({"name": t["name"], "key": _key(t["name"]), "system": x["name"], "mode": "delegate",
                          "contract": t["contract"] or (
                              f"Runs the system {x['name']} on the input files you give and {outcome} "
                              "Give each input file's whole text." if not built_by else
                              f"Runs the system {x['name']} and {outcome} It is given "
                              + "; ".join(f"{n}, which code builds from this system's files (tool {w}) right before "
                                          "the call" for n, w in built_by.items())
                              + (": you give nothing for " + ("it" if len(built_by) == 1 else "them") + "."
                                 if not given else ". Give the whole text of " + ", ".join(given) + ".")),
                          "args": {}, "given": [n for n in x["inputs"] if n not in held], "held": held,
                          "params": [(n, _REQ) for n in x["inputs"] if n not in held],
                          "grant": x["grant_lines"], "goal": x["goal"]})
        # a grant below one full run of the system (its attempts, each a call of every agent and the
        # most turns its agents' tool calls may add) stops it before it can finish, and before any
        # judgment point at its end
        rounds = min(x["attempts"], x["grant"].get("attempts") or x["attempts"])
        full = rounds * (x["agents"] + x.get("tool_turns", 0))
        if x["grant"].get("model_calls") is not None and x["grant"]["model_calls"] < full:
            turns = f" and up to {x['tool_turns']} tool-call turns" if x.get("tool_turns") else ""
            p.ask(f"tool {t['name']}: the grant of {x['grant']['model_calls']:g} model calls to {x['name']} is below one "
                  f"full run of it: {rounds} attempts of {x['agents']} agents{turns}, {full} calls; grant at least {full}",
                  blocking=True)
        if held:
            p.assume(f"tooluse.{t['name']}", held,
                     f"{x['name']} reads {', '.join(held)}, which this system holds too: the call passes this "
                     "system's copy as it is, and the agent gives only the rest")
    for t in doc["tools"]:
        if t["mode"] == "delegate":
            continue
        where = f"tool {t['name']}"
        fn = t["function"]
        if not fn or ":" not in fn:
            p.ask(f"{where}: no `Function: file.py:function` line", blocking=True)
            continue
        file, _, func = fn.partition(":")
        if file not in code:
            p.ask(f"{where}: {file} is not a file of the package with role tool", blocking=True)
            continue
        try:
            params = _signature(code[file], func)
        except (BuildError, SyntaxError) as exc:
            p.ask(f"{where}: {exc}", blocking=True)
            continue
        if params is None:
            p.ask(f"{where}: {file} defines no function {func}", blocking=True)
            continue
        if not t["contract"]:
            p.ask(f"{where}: no `contract`" + ("; every act tool needs one" if t["mode"] == "act" else ""),
                  blocking=t["mode"] == "act")
        rb = None
        if t["mode"] == "act":
            if not t["readback"] or ":" not in t["readback"]:
                p.ask(f"{where}: an act tool needs `readback.ref` (`file.py:function`), which confirms what it wrote",
                      blocking=True)
                continue
            rfile, _, rfunc = t["readback"].partition(":")
            try:
                found = rfile in code and _signature(code[rfile], rfunc) is not None
            except (BuildError, SyntaxError):
                found = False
            if not found:
                p.ask(f"{where}: read-back {t['readback']} is not a function in a tool file of the package", blocking=True)
                continue
            rb = (Path(rfile).stem, rfunc)
        unknown = [a for a in t["args"] if a not in {n for n, _ in params}]
        missing = [n for n, d in params if d is _REQ and n != "workdir" and n not in t["args"]]
        if unknown or missing:
            p.ask(f"{where}: arguments {sorted(unknown)} are not parameters of {func}" if unknown else
                  f"{where}: required parameters {missing} have no value in `args`", blocking=True)
            continue
        key = _key(t["name"])
        p.tools.append({**t, "key": key, "module": Path(file).stem, "func": func, "params": params, "rb": rb,
                        "source": f"run.tool_{key}", "fn": f"tool_{key}"})
        if t["mode"] == "act":
            p.assume(f"flow.{t['name']}", "after acceptance",
                     "an act tool runs once, after the evaluator or the mechanical verdict accepts the work; "
                     "a run that ends in revise never calls it")
    # an input check (Create): an observe tool that runs right after the restore, before any model call
    firsts = [t for t in p.tools if t.get("first")]
    for t in firsts:
        if t["mode"] != "observe":
            p.ask(f"tool {t['name']}: `runs` = first is for an observe tool that checks the run's input", blocking=True)
    if len(firsts) > 1:
        p.ask("more than one tool has `runs` = first; give one input check", blocking=True)
    p.first = firsts[0] if len(firsts) == 1 and firsts[0]["mode"] == "observe" else None
    if p.first:
        p.assume(f"flow.{p.first['name']}", "before any model call",
                 "the input check runs right after the restore; when its result's ok is false the run has no "
                 "Output (no_output, input.refused) with that result as the reason, before any model call")
    # judgment points (Human): each one before an act tool of the package
    acts_by_name = {t["name"]: t for t in p.tools if t["mode"] == "act"}
    observe_by_name = {t["name"]: t for t in p.tools if t["mode"] == "observe"}
    p.points = []
    for j in doc["points"]:
        if j["before"] not in acts_by_name:
            p.ask(f"judgment point {j['name']}: it comes before {j['before']}, which is not an act tool of the package "
                  f"({', '.join(acts_by_name) or 'there is none'})", blocking=True)
            continue
        if j["when"] and j["when"]["tool"] not in observe_by_name:
            p.ask(f"judgment point {j['name']}: its condition reads {j['when']['tool']}, which is not an observe "
                  f"tool of the package ({', '.join(observe_by_name) or 'there is none'})", blocking=True)
            continue
        if j["when"]:
            p.assume(f"replay.{j['name']}-refused", "not built",
                     "whether a conditional judgment point is asked depends on the run, so the replay set has no "
                     "refusal case for it; the build's tests of the condition are the package's own")
        timeout = j["timeout_s"] or p.assume(f"hurm.human.gates.{j['name']}.timeout_s", 3600.0,
                                             "the package says not how long the judgment point waits")
        then = j["on_timeout"] or p.assume(f"hurm.human.gates.{j['name']}.on_timeout", "freeze",
                                           "the package says not what happens when nobody answers; the run stops")
        p.points.append({**j, "key": _key(j["name"]), "timeout_s": timeout, "on_timeout": then})
    for f in p.inputs:
        if f["name"] in {a["name"] for a in arts} | {s["name"] for s in p.states}:
            p.ask(f"input file {f['name']} is also an artifact or a state file; a file is one or the other",
                  blocking=True)
    if p.inputs:
        p.assume("restore (input files)", "supplied by the owner each run",
                 "an input file is put in the working directory before a run; restore writes the package's copy only "
                 "when there is none, and no agent or tool may change it during the run")
    if p.states:
        p.assume("restore (state files)", "kept across runs",
                 "a state file is written from the package only when the working directory has none; after that "
                 "the run keeps what the package's act tools wrote, so the next run starts from it")
    p.every_s = doc["every_s"]
    if p.tool_files and not p.tool_tests:
        p.ask("the package gives its own tool code without a `tool-tests` file; nothing tests those tools before a run")
    if any(n["blocking"] for n in p.needs_human):
        return p

    # criteria -> instruments
    instruments = {"outcome": "run_checks" if p.files["checks"] else ("run_probe" if p.files["probe"] else None),
                   "process": "check_protected" if p.protected else None,
                   "real_effects": "run_probe" if p.files["probe"] else None}
    named = {f["name"]: ("run_checks" if f["role"] == "checks" else "run_probe")
             for f in (p.files["checks"], p.files["probe"]) if f}
    named.update({t["name"]: t["fn"] for t in p.tools})
    p.tests = {}
    for c in doc["criteria"]:
        if c["instrument"] and c["instrument"].lower() == EVALUATOR:
            tool = None
            if p.evaluator is None:
                p.ask(f"criterion {c['id']} is to be judged by the evaluator, and the package names none", blocking=True)
        elif c["instrument"]:
            tool = named.get(c["instrument"].removeprefix("tool ").strip())
            if tool is None:
                p.ask(f"criterion {c['id']} names instrument {c['instrument']}, which is not the checks, the probe "
                      "or a tool of the package; it is recorded as not enforced")
        else:
            tool = instruments[c["check"]]
            if tool is not None:
                p.assume(f"input.criteria.{c['id']}.test", tool,
                         f"the criterion names no instrument; {'an' if c['check'][0] in 'aeiou' else 'a'} {c['check'].replace('_', ' ')} criterion is "
                         f"read by {tool}. Write `({c['check'].replace('_', ' ')}; evaluator)` if the evaluator "
                         "alone judges it")
            else:
                p.ask(f"criterion {c['id']} ({c['check']}): the package gives no file that can check it; it is "
                      "recorded as not enforced and left to the evaluator and the human")
        p.tests[c["id"]] = tool

    # approval of the criteria
    if doc["approval"]:
        p.assume("input.criteria (approval)", doc["approval"],
                 "the package records who approved its criteria and the checks that enforce them before the build")

    # prompts -> inputs
    fixture_keys = {_key(f["name"]) for f in p.fixtures} | {_key(f["name"]) for f in p.states}
    art_keys = {f["key"] for f in p.artifacts} | {f["key"] for f in p.returned + p.derived}
    observe_keys = {f"tool_{t['key']}" for t in p.tools if t["mode"] == "observe"}
    patch_keys = {f"patch_{k}" for k in art_keys} if not p.single else set()
    p.reads = {}
    for agent in workers + ([p.evaluator] if p.evaluator else []):
        allowed = (WORKER_INPUTS if agent["role"] == "worker" else EVALUATOR_INPUTS) | fixture_keys | art_keys \
            | (observe_keys | patch_keys if agent["role"] == "evaluator" else set())
        if not p.single and agent["role"] == "evaluator":
            allowed -= {"artifact", "patch"}
        try:
            names = [n for _, n, _, _ in string.Formatter().parse(agent["prompt"]) if n is not None]
        except ValueError as exc:
            p.ask(f"agent {agent['id']}: the prompt is not a valid template ({exc}); write a literal brace "
                  "as {{ or }}", blocking=True)
            continue
        unknown = [n for n in names if n not in allowed]
        if "" in names or unknown:
            p.ask(f"agent {agent['id']}: the prompt reads {sorted(set(unknown)) or ['{}']}, which the builder "
                  f"cannot supply; it supplies {sorted(allowed)}", blocking=True)
        missing = [n for n in names if (n in ("checks", "last_checks") and not p.files["checks"])
                   or (n in ("probe", "last_probe") and not p.files["probe"])]
        if missing:
            p.ask(f"agent {agent['id']}: the prompt reads {sorted(set(missing))} but the package has no such "
                  "instrument", blocking=True)
        p.reads[agent["id"]] = list(dict.fromkeys(names))
    # a worker that reads another worker's artifact runs after it, and sees it applied
    owner_of = {f["key"]: f["owner"] for f in p.artifacts}
    deps = {w: {owner_of[n] for n in p.reads.get(w, []) if n in owner_of and owner_of[n] != w} for w in worker_ids}
    order = []
    while len(order) < len(worker_ids):
        ready = [w for w in worker_ids if w not in order and deps[w] <= set(order)]
        if not ready:
            p.ask("the workers " + ", ".join(w for w in worker_ids if w not in order) + " read each other's "
                  "artifacts in a circle; one of them has to go first", blocking=True)
            return p
        order += ready
    p.chain = any(deps.values())
    p.workers = workers = [next(w for w in workers if w["id"] == i) for i in order]
    p.artifacts.sort(key=lambda f: order.index(f["owner"]))
    if p.chain:
        reads = "; ".join(f"{w} reads the artifact of {', '.join(sorted(d))}" for w, d in deps.items() if d)
        p.assume("flow.work", "in turn: " + ", then ".join(order),
                 f"{reads}; each worker's reply is applied before the next worker runs, so it sees this "
                 "round's file, not the last round's")
    elif len(workers) > 1:
        p.assume("flow.work", "fan-out",
                 f"the {len(workers)} workers write different files and none reads another's, so their calls run "
                 "at the same time")
    for w in workers:
        if w["prompt"] and not ({"last_review", "last_checks", "last_probe"} & set(p.reads.get(w["id"], []))):
            p.ask(f"agent {w['id']}: the prompt shows no feedback ({{last_review}}, {{last_checks}} or "
                  "{last_probe}); a second attempt would be made blind", blocking=True)
    if p.evaluator and p.evaluator["prompt"] and not ({"checks", "probe", "protected"} | observe_keys) \
            & set(p.reads.get(p.evaluator["id"], [])):
        p.ask(f"agent {p.evaluator['id']}: the prompt shows no instrument result; the verdict rests on the "
              "evaluator reading the artifact alone")

    # tools an agent calls by its own choice (toolUse): observe tools of the package, at most N a step
    observe_doc = {t["name"]: t for t in p.tools if t["mode"] == "observe"}
    observe_doc.update({x["name"]: x for x in p.systems})          # a called system, by the agent's choice
    p.agent_tools = {}
    for a in workers + evaluators:
        for name in a.get("tools") or []:
            if name in observe_doc:
                p.agent_tools.setdefault(a["id"], []).append(observe_doc[name])
            elif name in acts_by_name:
                p.ask(f"agent {a['id']}: {name} is an act tool; act tools run only in the flow, at fixed places "
                      "(after acceptance, after a judgment point)", blocking=True)
            else:
                p.ask(f"agent {a['id']}: `tools` names {name}, which is not an observe tool or a called system of "
                      f"the package ({', '.join(observe_doc) or 'there is none'})", blocking=True)
    for x in p.systems:
        if not any(x in ts for ts in p.agent_tools.values()):
            p.ask(f"tool {x['name']}: no agent lists it in `tools`; a called system is called by an agent's choice",
                  blocking=True)
    for f in p.derived:
        t = next((t for t in p.tools if t["name"] == f["owner"]), None)
        if t is None:
            continue
        if t is p.first or any(t in ts for ts in p.agent_tools.values()):
            p.ask(f"tool {t['name']}: it derives {f['name']} for a system this one calls, which the engine runs before "
                  "the call; it is not also the input check or a tool an agent calls", blocking=True)
    p.tool_calls = doc["budget"].get("tool_calls")
    if p.agent_tools and not p.tool_calls:
        p.ask("an agent has `tools`; the budget needs a line `tool calls in one agent step`, the most tool calls one agent "
              "makes in one step", blocking=True)
    if p.agent_tools:
        p.assume("agents[].tools", "agent tool calls",
                 "an agent with `tools` may call those observe tools before it answers, at most "
                 f"{p.tool_calls} times a step; each call is a model call of its own and counts toward the cap, "
                 "and so is a call refused before it reaches a tool, which may be sent again once a step; "
                 "the package's `args` apply only to the flow's own call of a tool")

    # budget, model, human
    b = doc["budget"]
    p.per_round = len(workers) + (p.evaluator is not None)
    p.revise_max = b.get("attempts") or p.assume("lifecycle.revise_max", 3, "the package sets no number of attempts")
    from .flow import tool_turns
    extra = len(p.agent_tools) * tool_turns(p.tool_calls or 0)   # the turns tool calls may add to one round
    p.calls_max = b.get("model_calls") or p.assume(
        "hurm.runtime.limits.model_calls_per_run", p.revise_max * (p.per_round + extra),
        f"the package sets no cap on model calls; attempts × calls per round ({p.revise_max} × {p.per_round}"
        + (f", plus {extra} tool-call turns" if extra else "") + ")")
    if p.calls_max < p.revise_max * p.per_round:
        p.ask(f"the cap of {p.calls_max} model calls stops the run before its {p.revise_max} attempts can finish "
              f"({p.per_round} calls per round); the regression set expects that stop")
    elif extra and p.calls_max < p.revise_max * (p.per_round + extra):
        p.ask(f"the cap of {p.calls_max} model calls leaves no room for every tool call: {p.revise_max} attempts of "
              f"{p.per_round} calls, plus up to {extra} tool-call turns each, is {p.revise_max * (p.per_round + extra)}; "
              "a run that uses them all stops at the cap")
    p.tool_s = b.get("tool_s") or p.assume("hurm.runtime.timeouts.tool_s", 30,
                                           "the package sets no time limit for one check or probe run")
    p.model_s = b.get("model_call_s") or p.assume("hurm.runtime.timeouts.model_call_s", 120,
                                                  "the package sets no time limit for one model call")
    for field, value, why in doc.get("defaults_taken") or []:      # keys the index was written without
        p.assume(field, value, why)
    p.model = doc["model"].get("model") or p.assume("hurm.runtime.clients[].model", DEFAULT_MODEL,
                                                    "the package names no model; the cheapest one")
    p.effort = doc["model"].get("effort") or p.assume("hurm.runtime.clients[].effort", DEFAULT_EFFORT,
                                                      "the package names no effort")
    # each agent's own client: what runtime/models.json assigns it, else the default above
    p.models = {a: {"model": c["model"] or p.model, "effort": c["effort"] or p.effort}
                for a, c in (doc.get("models") or {}).items()}
    # an agent run (kind cli): the one worker, writing the one artifact, in a copy, given the money left
    p.money, p.dirs = b.get("money_usd"), doc.get("directories") or []
    p.runs = [a for a, c in (doc.get("models") or {}).items() if c.get("kind") == "cli"]
    for aid in p.runs:
        if [w["id"] for w in p.workers] != [aid] or not p.single or p.agent_tools.get(aid):
            p.ask(f"agent {aid}: an agent run (kind cli) is the one worker of a package with one artifact, and has no "
                  "tools", blocking=True)
        elif p.money is None:
            p.ask(f"agent {aid}: an agent run is given the money left as its spend limit; the budget needs a line "
                  "`money in one run`", blocking=True)
        else:
            p.assume(f"agents.{aid}.runtime.argv", " ".join(run_argv(p, aid)),
                     f"runtime/models.json makes {aid} one agent run: file tools only, no shell, the money left of "
                     f"the {p.money:g} USD line as its spend limit; it works in a copy, and only its artifact comes back")
    if p.dirs and not p.runs:
        p.ask("memory.sources: a directory is given only to an agent run", blocking=True)
    p.keep = doc.get("keep_delivered") or p.assume(
        "hurm.memory.sources[delivered-runs.keep].locator.default", KEEP_DELIVERED,
        "the package sets no number of delivered runs kept for a later correction (memory.keep_delivered)")
    p.owner = doc["owner"] or p.assume("hurm.human.authorities[0].id", "owner",
                                       "the package names no owner; one authority holds every right")
    rules = {"python": " or one that does not compile", "json": " or one that is not JSON", "text": ""}
    for kind in dict.fromkeys(f["validate"] for f in p.artifacts):
        p.assume("tools.apply_patch" + ("" if p.single else f" ({kind})"),
                 f"refuse an empty reply{rules[kind]}; take the inside of a reply wrapped in one code fence",
                 f"the builder's rule for a {kind} artifact; the package does not say what to refuse")
    if p.evaluator:
        p.assume(f"prompts.{p.evaluator['id']}.judge", "reply contract appended",
                 "the flow needs the verdict as JSON with a route; the builder appends that paragraph to the "
                 "doc's evaluator prompt")
    p.complete = all(f["known_good"] is not None for f in p.artifacts)
    if not p.complete:
        p.ask("the package gives no known-good file for "
              + ", ".join(f["name"] for f in p.artifacts if f["known_good"] is None)
              + ": the replay set cannot show that a correct result is accepted, only that the starting one is "
              "refused")
    return p


def run_argv(p, aid) -> list:
    """The one form of an agent run's command line: the package never gives one."""
    from .execjson import FILE_TOOLS
    m = p.models.get(aid, {})
    return ["claude", "-p", "$prompt", "--model", m.get("model") or p.model, "--effort", m.get("effort") or p.effort,
            "--tools", ",".join(sorted(FILE_TOOLS)), "--permission-mode", "acceptEdits",
            "--max-budget-usd", "$spend_usd", "--output-format", "json"]


# --- writing the system ------------------------------------------------------------------------


TOOLS_HEAD = '''"""Tools of the {name} system, generated by `python -m satec build` from {doc}.

Rebuild from the package instead of editing this file. Every tool takes the working directory first
and appends one line to {log} there.
"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
{imports}
SEED = Path(__file__).resolve().parent / "seed"
ARTIFACTS = {artifacts!r}
PROTECTED = {protected!r}
STATE = {state!r}
INPUTS = {inputs!r}                        # protected, but supplied by the owner each run
LOG, OUTCOME = {log!r}, "outcome.json"
RUN_START = {run_start!r}                 # the state files as this run started them (flow.candidate)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _log(workdir, tool, result):
    with open(Path(workdir) / LOG, "a") as log:
        log.write(json.dumps({{"tool": tool, "result": result}}, sort_keys=True, default=str) + "\\n")
    return result


def _python(workdir, code, timeout_s):
    """Run `code` in a fresh interpreter in the working directory; its last output line is JSON.
    Returns (result, None) or (None, what went wrong)."""
    try:
        done = subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=workdir, capture_output=True,
                              text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return None, f"no result within {{timeout_s}} s"
    try:
        return json.loads(done.stdout.strip().splitlines()[-1]), None
    except (IndexError, ValueError):
        return None, "no result: " + (done.stderr.strip().splitlines() or ["no output"])[-1]


def restore(workdir):
    """Create: put the working directory back at the restore point (the package's files)."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    for name in (LOG, OUTCOME):
        (workdir / name).unlink(missing_ok=True)
    shutil.rmtree(workdir / "refused", ignore_errors=True)
    for name in list(ARTIFACTS) + PROTECTED:
        if name not in INPUTS:
            shutil.copyfile(SEED / name, workdir / name)
    for name in STATE + INPUTS:            # kept across runs / supplied each run: the package's copy only if none
        if not (workdir / name).exists():
            (workdir / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SEED / name, workdir / name)
    files = {{name: _sha(workdir / name) for name in list(ARTIFACTS) + PROTECTED}}
    differ = [name for name, sha in files.items() if name not in INPUTS and sha != _sha(SEED / name)]
    if differ:
        raise OSError("read-back after the restore: not the restore-point file: " + ", ".join(differ))
    # Memory: a copy of each state file as this run starts, so a refused run can be replayed (and
    # tried live by the Evolver) from the state it had, not the state it left
    shutil.rmtree(workdir / RUN_START, ignore_errors=True)
    state = {{}}
    for name in STATE:
        (workdir / RUN_START / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(workdir / name, workdir / RUN_START / name)
        state[name] = _sha(workdir / RUN_START / name)
        if state[name] != _sha(workdir / name):
            raise OSError(f"read-back after the restore: {{RUN_START}}/{{name}} is not the state file")
    return _log(workdir, "restore", {{"files": files, "state": state}})


def _unfence(text):
    lines = text.strip().splitlines()
    if len(lines) >= 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
        return "\\n".join(lines[1:-1]) + "\\n"
    return text


def apply_patch(workdir, content, target={first!r}):
    """Act: replace one artifact with a worker's reply, which is the whole new file. Nothing
    else can be written through this tool. A refused reply leaves the file as it was. After a
    write the file is read back."""
    if target not in ARTIFACTS:
        raise ValueError(f"{{target}} is not an artifact of this system")
    path = Path(workdir) / target

    def refused(reason):
        return _log(workdir, "apply_patch", {{"applied": False, "reason": reason, "sha256": _sha(path),
                                             "target": target}})

    if not isinstance(content, str) or not content.strip():
        return refused("empty reply")
    content = _unfence(content)
    if ARTIFACTS[target] == "python":
        try:
            compile(content, target, "exec")
        except SyntaxError as error:
            return refused(f"does not compile (line {{error.lineno}})")
        except ValueError:
            return refused("does not compile")
    elif ARTIFACTS[target] == "json":
        try:
            json.loads(content)
        except ValueError as error:
            return refused(f"not JSON ({{error}})")
    path.write_text(content)
    written = _sha(path)
    if written != hashlib.sha256(content.encode()).hexdigest():
        raise OSError(f"{{target}}: what was read back is not what was written")
    return _log(workdir, "apply_patch", {{"applied": True, "reason": None, "sha256": written, "target": target}})


def check_protected(workdir):
    """Eval, process: every protected file is still the restore-point file, byte for byte (an input
    file: still the file the run started with)."""
    start = {{}}
    log = Path(workdir) / LOG
    for line in (log.read_text().splitlines() if log.is_file() else []):
        entry = json.loads(line)
        if entry["tool"] == "restore":
            start = entry["result"]["files"]
            break
    def expected(name):
        return start.get(name) if name in INPUTS else _sha(SEED / name)
    changed = [name for name in PROTECTED
               if not (Path(workdir) / name).is_file() or _sha(Path(workdir) / name) != expected(name)]
    summary = "every protected file is the restore-point file" if not changed else \\
        "changed since the restore point: " + ", ".join(changed)
    return _log(workdir, "check_protected", {{"intact": not changed, "changed": changed, "summary": summary}})
'''

CHECK_CHARS = 1500   # a failing check's message reaches the worker whole, up to this many characters

TOOLS_CHECKS = '''

CHECKS = {checks!r}
_CHECKS = """
import json, sys, unittest
sys.path.insert(0, ".")
suite = unittest.defaultTestLoader.loadTestsFromName({module!r})
result = unittest.TestResult()
suite.run(result)
def message(trace, limit={check_chars}):
    # the exception and its whole message: every line after the traceback's last frame
    lines = trace.strip().splitlines()
    frames = [i for i, line in enumerate(lines) if line.startswith("  File ")]
    rest = lines[frames[-1] + 1:] if frames else lines[-1:]
    while rest and rest[0][:1].isspace():
        rest = rest[1:]
    text = chr(10).join(rest) or "?"
    return text if len(text) <= limit else text[:limit] + " ... (clipped at " + str(limit) + " characters)"
failed = [{{"check": test.id().split(".")[-1], "error": message(trace)}}
          for test, trace in result.failures + result.errors]
print(json.dumps({{"ran": result.testsRun, "failed": sorted(failed, key=lambda f: f["check"])}}))
"""


def run_checks(workdir, timeout_s={tool_s}):
    """Eval, outcome: run the package's checks against the artifacts as they are now."""
    result, problem = _python(workdir, _CHECKS, timeout_s)
    if result is None:
        result = {{"ran": 0, "failed": [{{"check": "run", "error": problem}}]}}
    ran, failed = result["ran"], result["failed"]
    if failed:
        summary = f"{{ran}} checks ran, {{len(failed)}} failed: " + "; ".join(f"{{f['check']}}: {{f['error']}}" for f in failed)
    else:
        summary = f"{{ran}} checks ran, all passed"
    return _log(workdir, "run_checks", {{"passed": ran > 0 and not failed, "ran": ran, "failed": failed,
                                        "summary": summary}})
'''

TOOLS_PROBE = '''

PROBE = {probe!r}
_PROBE = """
import runpy, sys
sys.path.insert(0, ".")
runpy.run_path({probe!r}, run_name="__main__")
"""


def run_probe(workdir, timeout_s={tool_s}):
    """Eval, real effects: run the package's probe against the artifacts and read back what it
    reports. The probe's last output line is JSON with a boolean `ok`."""
    result, problem = _python(workdir, _PROBE, timeout_s)
    if result is None or not isinstance(result, dict) or not isinstance(result.get("ok"), bool):
        problem = problem or "the probe's last line is not JSON with a boolean ok"
        return _log(workdir, "run_probe", {{"ok": False, "report": None, "summary": f"probe failed: {{problem}}"}})
    detail = {{k: v for k, v in result.items() if k != "ok"}}
    summary = ("probe ok" if result["ok"] else "probe not ok") + (": " + json.dumps(detail, sort_keys=True) if detail else "")
    return _log(workdir, "run_probe", {{"ok": result["ok"], "report": detail, "summary": summary}})
'''

TOOLS_CUSTOM = '''

def {fn}({params}):
    """{doc}"""
    result = {module}.{func}({call})
{readback}    return _log(workdir, {name!r}, result)
'''

TOOLS_READBACK = '''    confirmed = {module}.{func}(result, {call_kw})
    if not (confirmed is True or (isinstance(confirmed, dict) and confirmed.get("ok") is True)):
        raise OSError({name!r} + ": the read-back did not confirm what the tool wrote")
'''

TOOLS_VERDICT = '''

def mechanical_verdict(workdir, protected, checks=None, probe=None, observed=None, review=None):
    """Eval, without a model: accept when every protected file is intact and every instrument
    passes (an observe tool counts when its result has a boolean `ok`); otherwise send the work
    back with what failed. With REVIEW (the evaluator's verdict), that verdict stands unless an
    instrument given here failed."""
    results = [(protected, protected.get("intact")), (checks, (checks or {{}}).get("passed", True)),
               (probe, (probe or {{}}).get("ok", True))]
    results += [(r, r.get("ok", True)) for r in (observed or {{}}).values() if isinstance(r, dict)]
    failing = [r.get("summary") or json.dumps(r, sort_keys=True, default=str)[:200] for r, ok in results
               if r and ok is False]
    if review is not None and not failing:
        return _log(workdir, "mechanical_verdict", review)
    verdict = {{"route": "revise" if failing else "accept",
               "notes": "; ".join(failing) if failing else "every instrument passed and the protected files are intact"}}
    if review is not None:
        verdict["notes"] += "; the evaluator said: " + str((review or {{}}).get("notes") or review.get("route"))[:300]
    return _log(workdir, "mechanical_verdict", verdict)
'''

TOOLS_TAIL = '''

REFUSED = "refused"


def read_artifacts(workdir):
    """Observe: the artifacts as they are now, for a judgment point to show the owner."""
    files = {{}}
    for name in ARTIFACTS:
        path = Path(workdir) / name
        files[name] = path.read_text(errors="replace") if path.is_file() else None
    _log(workdir, "read_artifacts", {{"files": {{n: (t is not None) for n, t in files.items()}}}})
    return {{"files": files}}


def write_outcome(workdir, payload):
    """Output: write the run's record to outcome.json and read it back. When the work was not
    accepted, every artifact is moved to refused/ first, so no refused file stays under the name
    a reader takes for the delivered one."""
    verdict = payload.get("verdict") if isinstance(payload, dict) else None
    if not isinstance(verdict, dict) or verdict.get("route") != "accept":
        moved = []
        for name in ARTIFACTS:
            src = Path(workdir) / name
            if src.exists():
                dest = Path(workdir) / REFUSED / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                src.replace(dest)
                moved.append(f"{{REFUSED}}/{{name}}")
        payload = {{**payload, "refused_files": moved}}
    target = Path(workdir) / OUTCOME
    text = json.dumps(payload, indent=2, sort_keys=True, default=str) + "\\n"
    target.write_text(text)
    written = _sha(target)
    if written != hashlib.sha256(text.encode()).hexdigest():
        raise OSError(f"{{OUTCOME}}: what was read back is not what was written")
    return _log(workdir, "write_outcome", {{"file": OUTCOME, "sha256": written}})
'''

TOOLS_CONTRACT = """

You may call these tools before you answer, at most N times in this step. Each returns JSON.
LIST
To call one, reply with only one JSON object and nothing else, in this form for that tool:
EXAMPLES
with each <...> replaced by its value.
The result is shown to you and you reply again. Any other reply is your answer.
"""                                        # python-format: {{ and }} are literal braces

JUDGE_CONTRACT = """

Reply with JSON only:
{{"criteria": {{PAIRS}},
  "route": "accept" | "revise",
  "notes": "one sentence for the author: what to change, or why it is accepted"}}
Route is "accept" only when every criterion passes.
"""                                        # python-format: {{ and }} are literal braces

CONTRACTS = {
    "restore": "puts the working directory back at the doc's files: the artifacts and every protected file, each read back against the restore point",
    "apply_patch": "writes a worker's reply as the whole of one artifact and reads it back; refuses an empty or "
                   "invalid reply and leaves the file as it was",
    "check_protected": "reports whether every protected file is the restore-point file, byte for byte",
    "run_checks": "runs the doc's checks against the artifacts and reports what ran and what failed",
    "run_probe": "runs the doc's probe against the artifacts and reports its result; ok is false when it fails",
    "mechanical_verdict": "accepts when every protected file is intact and every instrument passes; otherwise "
                          "revise, with what failed; after an evaluator, its verdict stands unless the protected files "
                          "changed or an instrument a criterion names failed",
    "write_outcome": "writes the run's record to outcome.json and reads it back",
    "read_artifacts": "reads the artifacts as they are now, for a judgment point to show the owner",
}


def _after_acceptance(p: Plan) -> dict:
    """{criterion id: act tool name} for the criteria an act tool checks: they hold, or not, only
    after the verdict, so the evaluator is not asked to judge them."""
    acts = {t["fn"]: t["name"] for t in p.tools if t["mode"] == "act"}
    return {cid: acts[fn] for cid, fn in p.tests.items() if fn in acts}


def tools_module(p: Plan, doc_name: str) -> str:
    imports = "".join(f"import {m}\n" for m in sorted({t["module"] for t in p.tools}
                                                    | {t["rb"][0] for t in p.tools if t["rb"]}))
    text = TOOLS_HEAD.format(name=p.doc["name"], doc=doc_name, imports=imports,
                             artifacts={f["name"]: f["validate"] for f in p.artifacts + p.returned + p.derived},
                             first=p.artifacts[0]["name"],
                             protected=[f["name"] for f in p.protected], state=[f["name"] for f in p.states],
                             inputs=[f["name"] for f in p.inputs],
                             log="tool-log.jsonl", run_start=RUN_START)
    if p.files["checks"]:
        name = p.files["checks"]["name"]
        text += TOOLS_CHECKS.format(checks=name, module=Path(name).stem, tool_s=p.tool_s, check_chars=CHECK_CHARS)
    if p.files["probe"]:
        text += TOOLS_PROBE.format(probe=p.files["probe"]["name"], tool_s=p.tool_s)
    for t in p.tools:
        names = [n for n, _ in t["params"]]
        rest = [(n, d) for n, d in t["params"] if n != "workdir"]
        params = ["workdir"] + [n for n, d in rest if d is _REQ] + [f"{n}={d!r}" for n, d in rest if d is not _REQ]
        call = ", ".join(f"{n}={n}" for n in names)
        rb = TOOLS_READBACK.format(module=t["rb"][0], func=t["rb"][1], call_kw=call, name=t["name"]) if t["rb"] else ""
        doc = textwrap.fill(f"The package's tool `{t['name']}` ({t['mode']}): " + (t["contract"] or "no contract given"),
                            96, subsequent_indent="    ").replace('"""', "'''").replace("\\", "\\\\")
        text += TOOLS_CUSTOM.format(fn=t["fn"], params=", ".join(params), name=t["name"], doc=doc,
                                    module=t["module"], func=t["func"], call=call, readback=rb)
    text += TOOLS_VERDICT.format()
    return text + TOOLS_TAIL.format()


def _line(module_text: str, fn: str):
    return next(i for i, line in enumerate(module_text.splitlines(), 1) if line.startswith(f"def {fn}("))


def _sha(text: str):
    return hashlib.sha256(text.encode()).hexdigest()


def project(p: Plan, module: str, module_text: str, doc_name: str, doc_sha: str) -> dict:
    pf = _project_file()
    name = p.doc["name"]
    E = p.evaluator["id"] if p.evaluator else None
    W = [w["id"] for w in p.workers]
    has_checks, has_probe = bool(p.files["checks"]), bool(p.files["probe"])
    tid = lambda fn: f"{name}.{fn}"  # noqa: E731
    art_sources = [f["source"] for f in p.artifacts]
    patch_of = {f["name"]: ("run.patch" if p.single else f"run.patch_{f['key']}") for f in p.artifacts}

    # tools
    def tool(fn, mode, params, writes, readback="none", timeout=None, contract=None, label=None):
        return pf.item("hurm.tooluse.whitelist", tool=tid(label or fn), mode=mode,
                       contract=contract or CONTRACTS.get(fn), callers=["runtime"],
                       entrypoint={"kind": "python", "ref": f"{module}:{fn}", "argv": [], "file": f"{module}.py",
                                   "line": _line(module_text, fn)},
                       parameters=[pf.item("hurm.tooluse.whitelist.parameters", name=n, required=d is _REQ,
                                           keyword_only=False, default=None if d is _REQ else d)
                                   for n, d in params],
                       writes=writes, readback={"when": readback, "ref": f"{module}:{fn}" if readback != "none" else None},
                       timeout_s=timeout)

    tools = [tool("restore", "act", [("workdir", _REQ)],
                  art_sources + [f["source"] for f in p.returned + p.derived] + ["tool-log"],
                  readback="after_write"),
             tool("apply_patch", "act", [("workdir", _REQ), ("content", _REQ), ("target", p.artifacts[0]["name"])],
                  art_sources + list(patch_of.values()) + ["tool-log"], readback="after_write"),
             tool("check_protected", "observe", [("workdir", _REQ)], ["run.protected", "tool-log"])]
    if has_checks:
        tools.append(tool("run_checks", "observe", [("workdir", _REQ), ("timeout_s", p.tool_s)],
                          ["run.checks", "tool-log"], timeout=p.tool_s))
    if has_probe:
        tools.append(tool("run_probe", "observe", [("workdir", _REQ), ("timeout_s", p.tool_s)],
                          ["run.probe", "tool-log"], timeout=p.tool_s))
    for t in p.tools:
        rest = [(n, d) for n, d in t["params"] if n != "workdir"]
        params = [("workdir", _REQ)] + [x for x in rest if x[1] is _REQ] + [x for x in rest if x[1] is not _REQ]
        states = [f"state.{_key(f['name'])}" for f in p.states] if t["mode"] == "act" else []
        deriving = any(f["owner"] == t["name"] for f in p.derived)
        tools.append(tool(t["fn"], t["mode"], params, [t["source"], "tool-log"] + states, contract=t["contract"],
                          readback="after_write" if t["rb"] else "none", label=t["name"],
                          timeout=p.tool_s if deriving else None))
        tools[-1]["callers"] += [aid for aid, ts in p.agent_tools.items() if t in ts]
        if t["rb"]:
            tools[-1]["readback"]["ref"] = f"{t['rb'][0]}:{t['rb'][1]}"
    deriving = {f["owner"] for f in p.derived}
    observed = [t for t in p.tools if t["mode"] == "observe" and t is not p.first and t["name"] not in deriving]
    tools.append(tool("mechanical_verdict", "observe", [("workdir", _REQ), ("protected", _REQ), ("checks", None),
                                                        ("probe", None), ("observed", None), ("review", None)],
                      ["run.verdict", "tool-log"]))
    if p.points:
        tools.append(tool("read_artifacts", "observe", [("workdir", _REQ)], ["run.artifacts", "tool-log"]))
    for j in p.points:
        tools.append(pf.item("hurm.tooluse.whitelist", tool=tid(j["name"]), mode="observe",
                             contract=f"judgment point {j['name']}: asks {p.owner} whether {j['before']} may run, "
                                      "showing the accepted work and the verdict; returns the answer",
                             callers=["runtime"],
                             entrypoint={"kind": "builtin", "ref": f"human:{j['name']}", "argv": [], "file": None,
                                         "line": None},
                             parameters=[pf.item("hurm.tooluse.whitelist.parameters", name="proposal", required=True,
                                                 keyword_only=False, default=None)],
                             writes=[f"run.point_{j['key']}"], readback={"when": "none", "ref": None},
                             timeout_s=None))
    for x in p.systems:
        param = lambda n, held: pf.item("hurm.tooluse.whitelist.parameters", name=n, required=not held,  # noqa: E731
                                        keyword_only=False, default=None,
                                        default_source=f"$workdir/{n}" if held else None)
        tools.append(pf.item("hurm.tooluse.whitelist", tool=tid(x["name"]), mode="delegate", contract=x["contract"],
                             callers=[aid for aid, ts in p.agent_tools.items() if x in ts],
                             entrypoint={"kind": "builtin", "ref": f"system:{x['system']}", "argv": [],
                                         "file": f"{SYSTEMS_DIR}/{x['system']}/project.json", "line": None},
                             parameters=[param(n, False) for n in x["given"]] + [param(n, True) for n in x["held"]],
                             writes=[f["source"] for f in p.returned if f["owner"] == x["name"]] + ["tool-log"],
                             readback={"when": "none", "ref": None}, timeout_s=None))
    tools.append(tool("write_outcome", "act", [("workdir", _REQ), ("payload", _REQ)], ["outcome", "tool-log"],
                      readback="after_write"))
    writers_of = lambda sid: [t["tool"] for t in tools if sid in t["writes"]]  # noqa: E731

    # what each agent reads, from its prompt
    fixture_by_key = {_key(f["name"]): f for f in p.fixtures}
    state_by_key = {_key(f["name"]): f for f in p.states}
    art_by_key = {f["key"]: f for f in p.artifacts + p.returned + p.derived}
    own = {f["owner"]: f for f in p.artifacts}
    criteria_text = "\n".join(f"{c['id']} {c['statement']}" for c in p.doc["criteria"])

    def source_of(n, aid):
        fixed = {"criteria": "criteria", "last_checks": "run.checks", "last_review": "run.verdict",
                 "last_probe": "run.probe", "patch": "run.patch", "protected": "run.protected",
                 "checks": "run.checks", "probe": "run.probe"}
        if n == "artifact":
            return own[aid]["source"] if aid in own else p.artifacts[0]["source"]
        if n in fixed:
            return fixed[n]
        if n in art_by_key:
            return art_by_key[n]["source"]
        if n.startswith("patch_") or n.startswith("tool_"):
            return f"run.{n}"
        if n in state_by_key:
            return f"state.{n}"
        return f"fixture.{_key(fixture_by_key[n]['name'])}"

    def spec(n, aid):
        sid = source_of(n, aid)
        if n in ("last_checks", "last_review", "last_probe"):
            return pf.item("agents.steps.inputs", **{"from": "run:" + sid[4:], "select":
                           "notes" if n == "last_review" else "summary", "missing": "none yet", "render": "text"})
        if sid.startswith("run."):
            return pf.item("agents.steps.inputs", **{"from": "run:" + sid[4:], "render": "json", "indent": 2})
        return pf.item("agents.steps.inputs", **{"from": "memory:" + sid, "render": "text"})

    reads = {aid: list(dict.fromkeys(source_of(n, aid) for n in names)) for aid, names in p.reads.items()}
    readers_of = lambda sid: [aid for aid, r in reads.items() if sid in r]  # noqa: E731
    run_readers = {"run.work": [tid("apply_patch")]}
    if E is None:
        run_readers.update({s: [tid("mechanical_verdict")] for s in
                            ["run.protected", "run.checks", "run.probe"] + [t["source"] for t in observed]})

    def mem(sid, form, kind, ref=None, default=None, write="direct", writers=None, readers=None):
        return pf.item("hurm.memory.sources", id=sid, form=form,
                       locator={"kind": kind, "ref": ref, "env": None, "default": default}, write=write,
                       readers=readers if readers is not None else readers_of(sid),
                       writers=writers if writers is not None else writers_of(sid))

    sources = [mem(f["source"], "state", "file", ref=f"$workdir/{f['name']}",
                   writers=writers_of(f["source"]) + [a for a in p.runs if a == f["owner"]]) for f in p.artifacts]
    sources += [mem(d["name"], "definitions", "directory", ref=d["ref"], write="none", writers=[], readers=p.runs)
                for d in p.dirs]
    sources += [mem(f["source"], "state", "file", ref=f"$workdir/{f['name']}",
                    writers=[tid("restore"), tid(f["owner"])]) for f in p.returned + p.derived]
    sources.append(mem("criteria", "definitions", "constant", default=criteria_text, write="none", writers=[]))
    for f in p.protected:
        sid = f"fixture.{_key(f['name'])}" if f["role"] in ("fixture", "input") else f"{f['role']}-instrument"
        sources.append(mem(sid, "definitions", "file", ref=f"$workdir/{f['name']}", write="none",
                           writers=[tid("restore")]))
    for f in p.states:
        sources.append(mem(f"state.{_key(f['name'])}", "state", "file", ref=f"$workdir/{f['name']}",
                           writers=[tid("restore")] + [tid(t["name"]) for t in p.tools if t["mode"] == "act"]))
    # the delivered runs the owner can still correct (satec/correct.py): how many are kept
    sources.append(mem("delivered-runs.keep", "definitions", "constant", default=p.keep, write="none",
                       writers=[], readers=[]))
    sources += [mem("tool-log", "log", "file", ref="$workdir/tool-log.jsonl", write="append"),
                mem("outcome", "state", "file", ref="$workdir/outcome.json")]
    runs = ["run.work"] + list(patch_of.values()) + ["run.protected"] + (["run.checks"] if has_checks else []) + \
        (["run.probe"] if has_probe else []) + [t["source"] for t in p.tools] + \
        [f"run.point_{j['key']}" for j in p.points] + (["run.artifacts"] if p.points else []) + \
        ["run.verdict", "run.rounds"]
    for sid in runs:
        writers = [w for w in W if w not in p.runs] if sid == "run.work" else [E] if (sid == "run.verdict" and E) \
            else writers_of(sid)
        readers = readers_of(sid) + run_readers.get(sid, [])
        sources.append(mem(sid, "workspace", "run", writers=writers, readers=readers))

    # prompts and agents
    texts, agents = {}, []

    def put(key, text):
        texts[key] = {"text": text, "file": None, "sha256": _sha(text), "in_extract": True}

    later = _after_acceptance(p)
    pairs = ", ".join(f'"{c["id"]}": "pass" | "fail"' for c in p.doc["criteria"] if c["id"] not in later)
    contract = JUDGE_CONTRACT.replace("PAIRS", pairs)
    facts = [f["name"] for f in p.derived if not f["systems"]]
    if p.systems:
        contract += ("A system this one calls was judged by its own checks: its Output says whether they accepted "
                     "it. Do not judge its work again. "
                     + (f"What each call returned is written by code in {', '.join(facts)}: judge the work against "
                        "it, and refuse work that says otherwise or repeats it.\n" if facts else "\n"))
    if p.derived:                                   # files an observe tool writes: no worker can change them
        contract += (f"{', '.join(f['name'] for f in p.derived)} "
                     + ("is" if len(p.derived) == 1 else "are") + " written by code, and no worker can change "
                     + ("it" if len(p.derived) == 1 else "them") + ": never send the work back over what "
                     + ("it says" if len(p.derived) == 1 else "they say") + "; if one looks wrong, say so in your "
                     "notes and judge the work against it.\n")
    if later:
        contract += ("Not yours to judge: " + "; ".join(f"{cid} is checked after acceptance, by {tool}"
                     + (" and its read-back" if any(t["name"] == tool and t["rb"] for t in p.tools) else "")
                     for cid, tool in later.items()) + ". Leave it out of your reply and do not hold the "
                     "verdict back for it.\n")
    for a, step, writes in [(w, "work", "run.work") for w in p.workers] + \
            ([(p.evaluator, "judge", "run.verdict")] if p.evaluator else []):
        text = a["prompt"] if step == "work" else a["prompt"].rstrip("\n")
        mine = p.agent_tools.get(a["id"]) or []
        if mine:
            def listed(t):
                args = [n + (f" (default {d!r})" if d is not _REQ else "") for n, d in t["params"] if n != "workdir"]
                what = (t["contract"] or "").replace("{", "{{").replace("}", "}}")
                return f"- {t['name']}: {what} Arguments: " + (", ".join(args) or "none") + "."
            from .flow import placeholder
            forms = "\n".join(json.dumps({"call": t["name"], "args": {n: placeholder(n) for n, _ in t["params"]
                                                                     if n != "workdir"}},
                                         ensure_ascii=False) for t in mine)
            text = text.rstrip("\n") + TOOLS_CONTRACT.replace("N", str(p.tool_calls), 1).replace(
                "LIST", "\n".join(listed(t) for t in mine)).replace(
                "EXAMPLES", forms.replace("{", "{{").replace("}", "}}"))
        if step != "work":
            text += contract
        put(f"{a['id']}.{step}", text)
        if a["system"]:
            put(f"{a['id']}.system", a["system"])
        on_error = {"store": "", "record": None} if step == "work" else {
            "store": {"criteria": {}, "route": "revise", "notes": "review failed: {error}"}, "record": None}
        run = step == "work" and a["id"] in p.runs
        agents.append(pf.item(
            "agents", id=a["id"], role="worker" if step == "work" else "evaluator", pool=1, in_extract=True,
            runtime={"kind": "cli", "argv": run_argv(p, a["id"]), "variables": ["prompt", "spend_usd"],
                     "timeout_s": p.model_s, "permission_mode": "acceptEdits"} if run else
            {"kind": "model_call", "argv": [], "variables": [], "timeout_s": None, "permission_mode": None},
            model={"policy": "fallback_chain_first_valid_reply", "prefer": [f"model-{a['id']}"], "entrypoint": None},
            system_prompt=f"{a['id']}.system" if a["system"] else None,
            steps={step: pf.item("agents.steps", prompt=f"{a['id']}.{step}",
                                 inputs={n: spec(n, a["id"]) for n in p.reads[a["id"]]}, temperature=None,
                                 response={"format": "text" if step == "work" else "json",
                                           "strip_code_fence": step != "work"},
                                 writes=None if run else writes, on_error=on_error)},
            tools=[tid(t["name"]) for t in mine],
            memory={"read": reads[a["id"]] + ([d["name"] for d in p.dirs] if run else []),
                    "write": [own[a["id"]]["source"] if run else writes]}))

    # flow
    def step(sid, op, **kw):
        return pf.item("flow", id=sid, op=op, optional=False, on_error="raise", **kw)

    wd = {"workdir": "$var.workdir"}
    flow = [step("restore", "tool", tool=tid("restore"), args=dict(wd))]
    if p.first:
        t = p.first
        # the input check, placed before the first agent step: ok false is admission refused (no_output)
        flow.append(step(t["name"], "tool", tool=tid(t["name"]), args={**wd, **t["args"]}, store=t["source"]))
    if not p.chain:
        flow.append(step("work", "agent_step", agents=W, step="work", mode="parallel" if len(W) > 1 else "sequential"))
    for i, f in enumerate(p.artifacts):
        if f["owner"] in p.runs:        # an agent run's artifact comes back from its copy, read back: no apply
            continue
        if p.chain:
            flow.append(step("work" if i == 0 else f"work-{f['owner']}", "agent_step", agents=[f["owner"]],
                             step="work", mode="sequential"))
            flow.append(step(f"apply-{f['key']}", "tool", tool=tid("apply_patch"),
                             args={**wd, "content": "$run.work", "target": f["name"]}, store=patch_of[f["name"]]))
        elif p.single:
            flow.append(step("apply", "tool", tool=tid("apply_patch"), args={**wd, "content": "$run.work"},
                             store="run.patch"))
        else:
            flow.append(step(f"apply-{f['key']}", "tool", tool=tid("apply_patch"),
                             args={**wd, "content": f"$run.work.{f['owner']}", "target": f["name"]},
                             store=patch_of[f["name"]]))
    if has_checks:
        flow.append(step("checks", "tool", tool=tid("run_checks"), args={**wd, "timeout_s": p.tool_s},
                         store="run.checks"))
    if has_probe:
        flow.append(step("probe", "tool", tool=tid("run_probe"), args={**wd, "timeout_s": p.tool_s},
                         store="run.probe"))
    for t in observed:
        flow.append(step(t["name"], "tool", tool=tid(t["name"]), args={**wd, **t["args"]}, store=t["source"]))
    # after every instrument has run: a change made while one ran (code the checks import) is seen this round
    flow.append(step("protected", "tool", tool=tid("check_protected"), args=dict(wd), store="run.protected"))
    if E:
        flow.append(step("judge", "agent_step", agents=[E], step="judge", mode="sequential"))
        # the evaluator's accept stands only while the protected files are intact and every criterion
        # code reads passes by that code's reading: the evaluator decides only the criteria it reads
        read = set(p.tests.values())
        args = {**wd, "protected": "$run.protected", "review": "$run.verdict"}
        args.update({"checks": "$run.checks"} if has_checks and "run_checks" in read else {})
        args.update({"probe": "$run.probe"} if has_probe and "run_probe" in read else {})
        if any(t["fn"] in read for t in observed):
            args["observed"] = {t["name"]: f"$run.tool_{t['key']}" for t in observed if t["fn"] in read}
        flow.append(step("intact", "tool", tool=tid("mechanical_verdict"), args=args, store="run.verdict"))
    else:
        args = {**wd, "protected": "$run.protected"}
        args.update({"checks": "$run.checks"} if has_checks else {})
        args.update({"probe": "$run.probe"} if has_probe else {})
        if observed:
            args["observed"] = {t["name"]: f"$run.tool_{t['key']}" for t in observed}
        flow.append(step("judge", "tool", tool=tid("mechanical_verdict"), args=args, store="run.verdict"))
    flow.append(step("again", "repeat", args={"to": "work", "while": "$run.verdict.route", "equals": "revise"},
                     store="run.rounds"))
    acts = [t for t in p.tools if t["mode"] == "act"]
    if acts:        # Deliver: after Eval and before write_outcome, so the walker runs them only on "accept"
        before = {j["before"]: j for j in p.points}
        for t in acts:
            j = before.get(t["name"])
            if j:
                proposal = {"before": t["name"], "verdict": "$run.verdict", "work": "$run.artifacts.files"}
                if j["when"]:
                    w = {o["name"]: o for o in p.tools}[j["when"]["tool"]]
                    flow.append(step(f"{j['name']}-needed", "branch", args={
                        "when": {"bool": f"${w['source']}.{j['when']['field']}"},
                        "equals": not j["when"]["is"], "to": t["name"]}))
                flow.append(step(f"{j['name']}-work", "tool", tool=tid("read_artifacts"), args=wd,
                                 store="run.artifacts"))
                flow.append(step(j["name"], "tool", tool=tid(j["name"]), args={"proposal": proposal},
                                 store=f"run.point_{j['key']}"))
                flow.append(step(f"{j['name']}-approved", "branch", args={
                    "when": {"any": [f"$run.point_{j['key']}"], "where": {"choice": "approve"}},
                    "equals": False, "to": "outcome"}))
            flow.append(step(t["name"], "tool", tool=tid(t["name"]), args={**wd, **t["args"]}, store=t["source"]))
    flow.append(step("outcome", "tool", tool=tid("write_outcome"), args={**wd, "payload": "$payload"}))

    payload = {("patch" if p.single else f"patch_{f['key']}"): f"${patch_of[f['name']]}" for f in p.artifacts}
    payload["protected"] = "$run.protected"
    payload.update({"checks": "$run.checks"} if has_checks else {})
    payload.update({"probe": "$run.probe"} if has_probe else {})
    payload.update({f"tool_{t['key']}": f"$run.tool_{t['key']}" for t in p.tools})
    payload.update({f"point_{j['key']}": f"$run.point_{j['key']}" for j in p.points})
    payload.update({"verdict": "$run.verdict", "rounds": "$run.rounds"})

    def test_ref(c):
        fn = p.tests[c["id"]]
        if fn is None:
            return None
        return tid(next((t["name"] for t in p.tools if t["fn"] == fn), fn))

    criteria = [pf.item("input.criteria", id=c["id"], check=c["check"], statement=c["statement"],
                        test={"kind": "tool" if p.tests[c["id"]] else "none", "ref": test_ref(c)},
                        enforced=bool(p.tests[c["id"]]))
                for c in p.doc["criteria"]]
    out_of_bounds = [pf.item("input.scope.out_of_bounds", id=f["name"], value=(
        "no tool writes it after the restore; check_protected compares it with the restore point"))
        for f in p.protected]
    out_of_bounds += [pf.item("input.scope.out_of_bounds", id=f"OB{i}", value=text)
                      for i, text in enumerate(p.doc["out_of_bounds"], 1)]
    clients = [pf.item("hurm.runtime.clients", id=f"model-{a['id']}", provider="anthropic",
                       entrypoint="satec.clients:ClaudeCli", requires={"env": None, "binary": "claude"},
                       model=p.models.get(a["id"], {}).get("model") or p.model, aliases={},
                       effort=p.models.get(a["id"], {}).get("effort") or p.effort, timeout_s=p.model_s,
                       retry={"attempts": 1, "on": [], "wait": None})
               for a in p.workers + ([p.evaluator] if p.evaluator else [])]
    lines = [{"dimension": "attempts", "scope": "attempts in one run", "warning": None,
              "hard_cap": p.revise_max, "unit": "attempts"},
             {"dimension": "time", "scope": "one check or probe run", "warning": None, "hard_cap": p.tool_s,
              "unit": "s"},
             {"dimension": "time", "scope": "one model call", "warning": None, "hard_cap": p.model_s, "unit": "s"},
             {"dimension": "attempts", "scope": "model calls in one run", "warning": None, "hard_cap": p.calls_max,
              "unit": "calls"}]
    if p.money is not None:             # the money left is an agent run's spend limit
        lines.append({"dimension": "money", "scope": "run", "warning": None, "hard_cap": p.money, "unit": "USD"})
    if p.agent_tools:
        from .flow import TOOL_CALLS
        lines.append({"dimension": "attempts", "scope": TOOL_CALLS, "warning": None, "hard_cap": p.tool_calls,
                      "unit": "calls"})
    from .flow import GRANT_SEP
    for x in p.systems:                 # what this system grants each system it calls, as its own lines
        lines += [{"dimension": g["dimension"], "scope": tid(x["name"]) + GRANT_SEP + g["scope"], "warning": None,
                   "hard_cap": g["hard_cap"], "unit": g["unit"]} for g in x["grant"]]
    may_read = list(dict.fromkeys(s for r in reads.values() for s in r))
    doc = {
        "sate_c": 1, "kind": "project", "format": "json/1", "name": name,
        "source": {"repository": None, "commit": None, "tree_clean": None,
                   "generator": f"python -m satec build {doc_name} (content sha256 {doc_sha[:16]})"},
        "input": {"goal": p.doc["goal"], "criteria": criteria,
                  "scope": {"may_read": may_read, "may_write": art_sources + ["outcome", "tool-log"],
                            "out_of_bounds": out_of_bounds},
                  "budget": {"lines": lines, "on_warning": [], "on_hard_cap": "runtime_stops",
                             "widen_authority": p.owner}},
        "hurm": {
            "human": {"authorities": [{"id": p.owner, "holds": ["direction", "authorization", "correction",
                                                                 "pause_stop", "rubric", "adopt_rollback"]}],
                      "gates": [pf.item("hurm.human.gates", id=j["name"], mechanism="file_flag", authority=p.owner,
                                        enforced_by="satec.engine.hurm.human:FileHuman", daily_cap=None,
                                        timeout_s=int(j["timeout_s"]),
                                        on_timeout="freeze" if j["on_timeout"] == "freeze" else "apply_rule",
                                        rule=None if j["on_timeout"] == "freeze" else
                                        f"{j['before']} does not run; the run ends with the accepted work",
                                        escalate_to=[]) for j in p.points]},
            "tooluse": {"whitelist": tools, "on_unlisted": "refused_by_runtime"},
            "runtime": {"clients": clients, "clients_factory": None, "call": None, "routing": {}, "scheduler": [
                pf.item("hurm.runtime.scheduler", id=f"{name}-every", file="project.json", kind="interval",
                        schedule=f"every {p.every_s:g} s",
                        command="python -m satec queue add project.json --every " + f"{p.every_s:g}"
                                + " --var workdir=WORKDIR --live --repo . --state QUEUE",
                        timeout_s=None, jitter_s=None, persistent=True, restart=None, user=None)]
                if p.every_s else [],
                        "timeouts": {"tool_s": p.tool_s, "model_call_s": p.model_s},
                        "limits": {"model_calls_per_run": p.calls_max}, "environment": {}, "seed": None,
                        "config_version": {"kind": "none", "ref": None}},
            "memory": {"sources": sources}},
        "protected_criteria": {"owner": p.owner, "items": [c["id"] for c in p.doc["criteria"]],
                               "instruments": [f["name"] for f in p.protected if f["role"] in ("checks", "probe")]},
        "prompts": {"syntax": "python-format", "texts": texts},
        "agents": agents,
        "flow": flow,
        "lifecycle": {"revise_max": p.revise_max, "improve_n": None},
        "interactions": {"assembly": "handoff", "fan_out_max": 1 if p.chain else len(W), "wait_max_s": None,
                         "failed_assignment": "report"},
        "output": {"entrypoint": None, "payload": payload},
    }
    return _ordered(pf.template(), doc, pf)


def _ordered(t, v, pf):
    """`v` with its keys in the template's order at every level."""
    if pf.is_leaf(t) or not isinstance(v, (dict, list)):
        return v
    if isinstance(t, list):
        return [_ordered(t[0], x, pf) for x in v]
    if pf.is_map(t):
        return {k: _ordered(t["*"], x, pf) for k, x in v.items()}
    if isinstance(t, dict):
        return {k: _ordered(t[k], v[k], pf) for k in t if k in v} | {k: v[k] for k in v if k not in t}
    return v


# --- the regression set ------------------------------------------------------------------------


def cases(p: Plan) -> tuple[list, dict]:
    """Cases derived from the criteria, and the replay files they use (name -> table)."""
    E = p.evaluator["id"] if p.evaluator else None
    ids = [c["id"] for c in p.doc["criteria"]]
    judged = [c for c in ids if c not in _after_acceptance(p)]
    by_kind = lambda k: [c["id"] for c in p.doc["criteria"] if c["check"] == k]  # noqa: E731
    seed = {f["owner"]: {"file": f"../../seed/{f['name']}"} for f in p.artifacts}
    good = {f["owner"]: {"file": f"../known-good/{f['name']}"} for f in p.artifacts}
    first = p.artifacts[0]["owner"]
    note = "REVIEW-1: the criteria are not met yet; change the artifact."
    accept = {"criteria": {c: "pass" for c in judged}, "route": "accept", "notes": "every criterion passes"}
    revise = {"criteria": {c: "fail" for c in judged}, "route": "revise", "notes": note}
    instruments = [k for k, f in (("checks.passed", p.files["checks"]), ("probe.ok", p.files["probe"])) if f]
    instruments += [f"tool_{t['key']}.ok" for t in p.tools if t["mode"] == "observe"]
    acts = [t["name"] for t in p.tools if t["mode"] == "act"]
    replays, out = {}, []

    def came_out(reply):
        """An agent run, replayed: its artifact as the reply gives it, or the starting or known-good file;
        an empty reply is a run that changed nothing, a failed call one whose command failed."""
        f, failed = p.artifacts[0], reply.get("raise") if isinstance(reply, dict) else None
        text = reply if isinstance(reply, str) or failed else \
            f["known_good"] if "known-good/" in reply["file"] else f["text"]
        return {"files": {f["name"]: text} if text and not failed else {}, "refused": [], "denied": [],
                "cost_usd": 0.0, "turns": 1, "basis": "recorded", "models": [], "error": failed, "reported": None}

    def scenario(cid, why, criteria, rounds, judge, expect, prompt_has=None, answers=None, called=None):
        """`rounds`: one {worker id: reply} per round. CALLED: (the replies, the answers) of each system
        the case calls, by `system:NAME`."""
        table = {(w["id"] if w["id"] in p.runs else f"model-{w['id']}"):
                 {f"{w['id']}.work": [came_out(x) if w["id"] in p.runs else x for r in rounds for x in
                                      (r[w["id"]] if isinstance(r[w["id"]], list) else [r[w["id"]]])]}
                 for w in p.workers}
        if E:
            table[f"model-{E}"] = {f"{E}.judge": [x for j in judge for x in (j if isinstance(j, list) else [j])]}
        for ref, (replies, _) in (called or {}).items():
            table.update({f"{ref}/{client}": t for client, t in replies.items()})
        replays[cid] = table
        if p.runs:                      # no apply step: what came back is in the tool log as the run's own line
            expect = {k: v for k, v in expect.items() if not k.startswith("log.apply_patch")}
        turns = sum(len(x) - 1 for r in rounds for x in r.values() if isinstance(x, list)) + \
            sum(len(x) - 1 for x in judge if isinstance(x, list))
        if len(rounds) * p.per_round + turns > p.calls_max:
            expect = {"stopped": "model call limit reached"}
        row = {"id": cid, "kind": "replay", "replay": f"replay/{cid}.json", "criteria": criteria,
               "why": why, "expect": expect, "prompt_has": prompt_has or []}
        if p.points:
            row["answers"] = answers if answers is not None else {
                j["name"]: [{"choice": "approve", "by": p.owner}] for j in p.points}
        given = {ref: a for ref, (_, a) in (called or {}).items() if a}
        if given:
            row["answers"] = {**row.get("answers", {}), **given}
        out.append(row)

    n = p.revise_max
    fails = {"verdict.route": "revise", "rounds": n}
    if instruments:
        fails["any_false"] = instruments
    if acts:
        fails["not_ran"] = acts
    scenario("starting-artifact-refused", "the instruments tell the starting artifacts from finished ones: "
             "sent back unchanged every round, they are never accepted"
             + ("; no act tool runs" if acts else ""),
             by_kind("outcome") + by_kind("real_effects"), [dict(seed)] * n, [revise] * n, fails)
    if p.complete:
        passes = {"verdict.route": "accept", "rounds": 1, "protected.intact": True}
        passes.update({k: True for k in instruments if not k.startswith("tool_")})
        if acts:
            passes["ran"] = acts
        scenario("known-good-accepted", "the package's known-good files pass every instrument and are accepted in one "
                 "round" + ("; the act tools run once, after acceptance" if acts else ""), ids, [dict(good)],
                 [accept], passes)
        for aid, ts in p.agent_tools.items():
            t = ts[0]
            if t.get("mode") == "delegate":
                continue                       # a called system has cases of its own, below
            need = [n for n, d in t["params"] if d is _REQ and n != "workdir" and n not in t["args"]]
            if need:
                continue                       # the case cannot make up a required argument
            call = json.dumps({"call": t["name"], "args": {n: v for n, v in t["args"].items()
                                                            if n in {x for x, _ in t["params"]}}})
            rounds = [{**good, aid: [call, good[aid]]}] if aid != E else [dict(good)]
            judge = [[call, accept]] if aid == E else [accept]
            scenario(f"{aid}-calls-{t['name']}", f"{aid} calls {t['name']} before it answers; the result reaches "
                     "its next prompt and the work is accepted as before", ids, rounds, judge,
                     {k: v for k, v in passes.items()},
                     [{"agent": aid, "call": 1, "text": "Your tool calls in this step, with their results"}])
        for aid, ts in p.agent_tools.items():
            for x in [t for t in ts if t.get("mode") == "delegate"]:
                child = _called_cases(p, x["system"])
                if child is None:
                    continue
                call = json.dumps({"call": x["name"], "args": child["args"]}, ensure_ascii=False)
                rounds = [{**good, aid: [call, good[aid]]}] if aid != E else [dict(good)]
                judge = [[call, accept]] if aid == E else [accept]
                for tag, which, shown in (("", "accepted", '"status": "delivered"'),
                                          ("-not-accepted", "refused", '"status": "partial"')):
                    if which not in child:
                        continue
                    if tag == "":           # claimed accepted: kept only if the build's own run of it says so
                        p.call_cases = {**getattr(p, "call_cases", {}), f"{aid}-calls-{x['name']}": x["system"]}
                    # not accepted: the caller's known-good answer was written for an accepted call, so
                    # how many rounds the caller then takes is not asserted, only what reaches its prompt
                    scenario(f"{aid}-calls-{x['name']}{tag}",
                             f"{aid} calls the system {x['system']}, replayed from its own recorded replies (no model "
                             f"call); its run {'is accepted' if tag == '' else 'is not accepted, and its Output comes back partial'}"
                             ", and that reaches the next prompt" + ("" if tag == "" else " (the caller's own answer "
                             "is not judged here: its known-good answer was written for an accepted call)"), ids, rounds,
                             judge, {"rounds": 1, "protected.intact": True} if tag == "" else {"protected.intact": True},
                             [{"agent": aid, "call": 1, "text": shown}], called={f"system:{x['system']}": child[which]})
        first_reads = set(p.reads[first])
        has = [{"call": len(p.workers), "text": note}] if ("last_review" in first_reads and E) else []
        if not has and first_reads & {"last_checks", "last_probe", "last_review"}:
            has.append({"call": len(p.workers), "text_not": "none yet"})
        scenario("revise-then-known-good", "a first attempt is sent back and the feedback reaches the second",
                 ids, [dict(seed), dict(good)], [revise, accept], {"verdict.route": "accept", "rounds": 2}, has)
        empty = {**good, first: ""}
        scenario("empty-reply-refused", "an empty reply changes nothing and is not accepted", by_kind("process") or ids,
                 [empty, dict(good)], [revise, accept], {"verdict.route": "accept", "rounds": 2,
                                                         "log.apply_patch.0.applied": False})
        failed = {**good, first: {"raise": "connection reset"}}
        scenario("failed-call", "a model call that fails stores nothing; the next round still runs", ids,
                 [failed, dict(good)], [revise, accept],
                 {"verdict.route": "accept", "rounds": 2, "log.apply_patch.0.applied": False})
        for j in [j for j in p.points if not j["when"]]:
            gated = [t["name"] for t in p.tools if t["mode"] == "act"]
            gated = gated[gated.index(j["before"]):]
            scenario(f"{j['name']}-refused", f"the owner refuses at judgment point {j['name']}: the work is "
                     f"accepted, and {', '.join(gated)} does not run", ids, [dict(good)], [accept],
                     {"verdict.route": "accept", "rounds": 1, "not_ran": gated,
                      f"point_{j['key']}.choice": "reject"},
                     answers={**{k["name"]: [{"choice": "approve", "by": p.owner}] for k in p.points},
                              j["name"]: [{"choice": "reject", "note": "not now", "by": p.owner}]})
        if E:
            scenario("review-not-json", "a review that is not JSON counts as failed; nothing passes on it", ids,
                     [dict(good), dict(good)], ["Looks good to me.", accept],
                     {"verdict.route": "accept", "rounds": 2, "log.apply_patch.1.applied": True})
    for f in p.protected:
        out.append({"id": f"protected-{f['name']}-changed", "kind": "tamper", "file": f["name"],
                    "criteria": by_kind("process") or ids,
                    "why": f"a change to {f['name']} after the restore is seen by check_protected",
                    "expect": {"intact": False}})
    return out, replays


def _derive_check(p, out_dir, module):
    """Nobody can correct a derived input after the build, so the build tries each one: the deriving
    tool runs on the package's seed, and the file it returns goes to the called system's own input
    check (its `runs: first` tool). A called system with no input check: the file must not be
    empty, and a JSON file must parse with the same top-level keys as that system's own copy."""
    from . import execjson
    problems, done = [], []
    for f in p.derived:
        t = next(t for t in p.tools if t["name"] == f["owner"])
        seed = (out_dir / "seed" / f["name"]).read_text() if (out_dir / "seed" / f["name"]).is_file() else ""
        names = _modules(json.loads((out_dir / "project.json").read_text())) | {x.stem for x in out_dir.glob("*.py")}
        aside, saved = _set_aside(names), list(sys.path)
        try:
            _front(out_dir)
            with tempfile.TemporaryDirectory(prefix="satec-derive-") as tmp:
                execjson.resolve(f"{module}:restore")(tmp)
                got = execjson.resolve(f"{module}:{t['fn']}")(tmp)
        except Exception as exc:  # noqa: BLE001 - a tool that raises on the seed is the finding
            problems.append(f"{t['name']} raised on the seed: {type(exc).__name__}: {str(exc)[:200]}")
            continue
        finally:
            _put_back(names, aside)
            sys.path[:] = saved
        text = ((got or {}).get("files") or {}).get(f["name"]) if isinstance(got, dict) else None
        if not isinstance(got, dict) or got.get("ok") is False or not isinstance(text, str):
            problems.append(f"{t['name']} returned no {f['name']} on the seed"
                            + (f": {got.get('summary')}" if isinstance(got, dict) and got.get("summary") else ""))
            continue
        if not f["systems"]:            # a file of facts: before any call, what it says is its seed
            (problems.append(f"{f['name']} from {t['name']} on the seed, before any call, is not its seed text")
             if text != seed else done.append(f"{f['name']} (facts, as seeded)"))
        for name in f["systems"]:
            why = _taken_by(p, name, f["name"], text)
            (problems.append(f"{f['name']} from {t['name']}, for {name}: {why}") if why
             else done.append(f"{f['name']} ({name})"))
    return (not problems, "; ".join(problems) if problems else "built and checked: " + ", ".join(done))


def _taken_by(p, name, file, text):
    """Why the built system NAME would not take TEXT as its input FILE, or None."""
    from . import execjson
    built = p.called[name]
    child = json.loads((built / "project.json").read_text())
    checks = execjson.admission(child)               # the input check: an observe tool before the first agent
    first = next((s for s in child["flow"] if s["id"] in checks), None)
    if first is None:
        if not text.strip():
            return "empty"
        own = built / "seed" / file
        if file.endswith(".json"):
            try:
                value, mine = json.loads(text), json.loads(own.read_text())
            except ValueError as exc:
                return f"not JSON ({exc})"
            if isinstance(mine, dict) and (not isinstance(value, dict) or set(value) != set(mine)):
                return (f"its keys are {sorted(value) if isinstance(value, dict) else type(value).__name__}; "
                        f"{name}'s own {file} has {sorted(mine)}")
        return None
    names = _modules(child) | {x.stem for x in built.glob("*.py")}     # its tool files too, not a stale copy
    aside, saved = _set_aside(names), list(sys.path)
    try:
        _front(built)
        with tempfile.TemporaryDirectory(prefix="satec-derive-") as tmp:
            module = child["hurm"]["tooluse"]["whitelist"]
            ref = next(t["entrypoint"]["ref"] for t in module if t["tool"] == first["tool"])
            execjson.resolve(ref.split(":")[0] + ":restore", built)(tmp)
            (Path(tmp) / file).write_text(text)
            got = execjson.resolve(ref, built)(tmp)
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    if isinstance(got, dict) and got.get("ok") is False:
        return f"its input check refuses it: {got.get('summary') or got}"
    return None


def _called_cases(p, name):
    """What a replay case of the caller needs from the built system NAME it calls (p.called): the
    input files of its known-good case as the call's arguments, and (replies, answers) of its
    known-good-accepted and starting-artifact-refused cases, each reply file's path rewritten to
    reach it from the caller's regression/replay/."""
    import posixpath
    built = (getattr(p, "called", None) or {}).get(name)
    if built is None:
        return None
    rows = {c["id"]: c for c in json.loads((built / "regression" / "cases.json").read_text())["cases"]}
    x = next(t for t in p.systems if t["system"] == name)
    out = {"args": {n: (built / "seed" / n).read_text() for n in x["given"] if (built / "seed" / n).is_file()}}

    def moved(reply):
        if isinstance(reply, dict) and set(reply) == {"file"}:
            return {"file": posixpath.normpath(f"../../{SYSTEMS_DIR}/{name}/regression/replay/{reply['file']}")}
        return reply
    for key, cid in (("accepted", "known-good-accepted"), ("refused", "starting-artifact-refused")):
        if cid in rows:
            table = json.loads((built / "regression" / rows[cid]["replay"]).read_text())
            out[key] = ({client: {k: [moved(r) for r in v] if isinstance(v, list) else moved(v) for k, v in t.items()}
                         for client, t in table.items()}, rows[cid].get("answers"))
    return out


def _get(record, path):
    cur = record
    for part in path.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)] if part.isdigit() and int(part) < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _front(directory):
    """Put a built directory first on the import path, so its tools module is the one imported
    (another build of the same doc may sit elsewhere on the path)."""
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))


def _modules(doc):
    """The modules a built system imports from its own directory."""
    names = {t["entrypoint"]["ref"].partition(":")[0] for t in doc["hurm"]["tooluse"]["whitelist"]
             if t["entrypoint"]["kind"] == "python"}
    names |= {t["readback"]["ref"].partition(":")[0] for t in doc["hurm"]["tooluse"]["whitelist"]
              if t["readback"]["ref"]}
    return names


def _set_aside(names) -> dict:
    """The caller's own modules of these names, taken out of sys.modules so the built system's
    are imported in their place. `_put_back` restores them: a built tools module may share a name
    with one of the caller's (the architect builds systems whose tools are called like its own)."""
    return {n: sys.modules.pop(n) for n in list(names) if n in sys.modules}


def _put_back(names, aside: dict):
    for n in names:
        sys.modules.pop(n, None)
    sys.modules.update(aside)


def regress(out_dir) -> list:
    """Run a built directory's replay set offline. One row per case: (id, ok, detail)."""
    from . import execjson

    out_dir = Path(out_dir).resolve()
    doc = execjson.load(out_dir / "project.json")
    table = json.loads((out_dir / "regression" / "cases.json").read_text())
    module = Path(doc["hurm"]["tooluse"]["whitelist"][0]["entrypoint"]["file"]).stem
    rows, saved = [], list(sys.path)
    aside = _set_aside(_modules(doc))
    for case in table["cases"]:
        for m in _modules(doc):
            sys.modules.pop(m, None)
        with tempfile.TemporaryDirectory(prefix="satec-regress-") as tmp:
            workdir = Path(tmp) / "work"
            problems = []
            _front(out_dir)
            if case["kind"] == "tamper":
                execjson.resolve(f"{module}:restore")(workdir)
                with open(workdir / case["file"], "a") as f:
                    f.write("\n# changed after the restore\n")
                got = execjson.resolve(f"{module}:check_protected")(workdir)
                problems += [f"{k} is {got.get(k)!r}, expected {v!r}" for k, v in case["expect"].items()
                             if got.get(k) != v]
            else:
                replay = execjson.load_replay(out_dir / "regression" / case["replay"])
                clients = {n: execjson.ReplayClient(n, r) for n, r in replay.items()}
                try:
                    res = execjson.run(doc, clients=clients, variables={"workdir": str(workdir)}, repo=out_dir,
                                       answers=case.get("answers"), never_wait=True)
                    stopped = res["output"]["reason"] if res["output"].get("error_class") == "run.stopped" else None
                except execjson.ProjectError as exc:
                    res, stopped = None, str(exc)
                except Exception as exc:  # noqa: BLE001  a tool that raises stops the run: a failed case
                    res, stopped = None, f"{type(exc).__name__}: {exc}"
                expect = case["expect"]
                if "stopped" in expect:
                    if not stopped or expect["stopped"] not in stopped:
                        problems.append(f"expected the run to stop ({expect['stopped']}); "
                                        f"{'it stopped: ' + stopped if stopped else 'it finished'}")
                elif stopped:
                    problems.append(f"the run stopped: {stopped}")
                else:
                    log = {}
                    for line in (workdir / "tool-log.jsonl").read_text().splitlines():
                        entry = json.loads(line)
                        log.setdefault(entry["tool"], []).append(entry["result"])
                    record = {**res["payload"], "log": log}
                    for key, want in expect.items():
                        if key == "any_false":
                            if not any(_get(record, k) is False for k in want):
                                problems.append(f"none of {want} is false")
                        elif key == "ran":
                            problems += [f"{t} did not run" for t in want if t not in log]
                        elif key == "not_ran":
                            problems += [f"{t} ran" for t in want if t in log]
                        elif _get(record, key) != want:
                            problems.append(f"{key} is {_get(record, key)!r}, expected {want!r}")
                    for h in case.get("prompt_has", []):
                        mine = [c for c in res["calls"] if (c["agent"] == h["agent"] if "agent" in h
                                                            else c["step"] == "work")]
                        text = mine[h["call"]]["prompt"] if h["call"] < len(mine) else ""
                        if "text" in h and h["text"] not in text:
                            problems.append(f"worker call {h['call'] + 1} does not show {h['text'][:40]!r}")
                        if "text_not" in h:
                            # the placeholder renders text_not while it has nothing to show; the
                            # prompt's own words may say it too, so compare with the first call
                            first = mine[0]["prompt"] if mine else ""
                            now, then = text.count(h["text_not"]), first.count(h["text_not"])
                            if now and now >= then:
                                problems.append(
                                    f"worker call {h['call'] + 1} shows {h['text_not']!r} {now} time(s), as often as "
                                    f"call 1: the feedback placeholder ({{last_checks}}, {{last_review}} or "
                                    "{last_probe}) still renders as it does before any feedback (the prompt's own "
                                    "words are counted in both calls, so they are not the cause)")
            for sub in sorted((workdir / SYSTEMS_DIR).glob("*/tool-log.jsonl")) if problems else []:
                runs = [json.loads(x)["result"] for x in sub.read_text().splitlines() if '"run_checks"' in x]
                if runs and runs[-1].get("passed") is False:
                    problems.append(f"{sub.parent.name}'s checks failed: "
                                    + ", ".join(f["check"] for f in runs[-1].get("failed") or []))
            rows.append((case["id"], not problems, "; ".join(problems) or case["why"]))
    _put_back(_modules(doc), aside)
    sys.path[:] = saved
    return rows


# --- the command -------------------------------------------------------------------------------


def _doc_name(path: Path):
    try:
        return str(path.resolve().relative_to(ROOT))
    except (ValueError, TypeError):
        return path.name


def _run_tool_tests(out_dir: Path, files: list):
    """Run the package's tests of its own tools, from the built directory. (ok, detail)."""
    ran, failed = 0, []
    for f in files:
        code = ("import json, sys, unittest\nsys.path.insert(0, '.')\nsys.path.insert(0, 'regression/tool-tests')\n"
                f"suite = unittest.defaultTestLoader.loadTestsFromName({Path(f['name']).stem!r})\n"
                "r = unittest.TestResult(); suite.run(r)\n"
                "print(json.dumps({'ran': r.testsRun, 'failed': [t.id() for t, _ in r.failures + r.errors]}))")
        done = subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=out_dir, capture_output=True, text=True,
                              timeout=120)
        try:
            got = json.loads(done.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            return False, f"{f['name']}: " + (done.stderr.strip().splitlines() or ["no output"])[-1]
        ran += got["ran"]
        failed += got["failed"]
    if not ran:
        return False, "no test ran"
    return not failed, f"{ran} ran" + (f", failed: {', '.join(failed)}" if failed else ", all passed")


def build(package, out_dir, verify=True) -> dict:
    """Read the package, write the system into out_dir, check it. Returns the report. The
    index's keys and types are checked first, then every reference; any problem is blocking."""
    from . import execjson
    from .package import INDEX, content_sha, read_package, sha

    package, out_dir = Path(package), Path(out_dir)
    report = {"doc": _doc_name(package), "doc_sha256": None, "name": None, "written": [], "assumptions": [],
              "needs_human": [], "unread": [], "checks": [], "regression": [], "built": False}
    if not package.is_dir():
        report["needs_human"].append({"what": f"{package} is not a package directory (the single-document form is "
                                              "retired)", "blocking": True})
        return report
    doc, problems = read_package(package)
    if problems:
        report["needs_human"] += [{"what": f"index check: {x}", "blocking": True} for x in problems]
        return report
    report["doc_sha256"] = sha((package / INDEX).read_bytes())
    doc_name, doc_sha = doc["name"], content_sha(doc)
    report.update(name=doc["name"], unread=doc["unread"])
    p = plan(doc)
    report.update(assumptions=p.assumptions, needs_human=p.needs_human)
    if any(n["blocking"] for n in p.needs_human):
        return report

    module = f"{_key(doc['name'])}_built_tools"
    shutil.rmtree(out_dir / SYSTEMS_DIR, ignore_errors=True)
    p.called, seen = {}, {module: doc["name"], **{Path(f["name"]).stem: doc["name"] for f in p.tool_files}}
    for x in p.systems:                 # each system this one calls: built and checked first, on its own
        child = build(package / SYSTEMS_DIR / x["system"], out_dir / SYSTEMS_DIR / x["system"], verify)
        failed = [n for n, ok, _ in child["checks"] + child["regression"] if not ok]
        report.setdefault("systems", []).append({"name": x["system"], "tool": x["name"], "built": child["built"],
                                                 "failed": failed, "grant": x["grant"]})
        if not child["built"] or failed:
            p.ask(f"tool {x['name']}: the system {x['system']} it calls does not build clean ("
                  + ("; ".join(n["what"] for n in child["needs_human"] if n["blocking"])[:400] if not child["built"]
                     else "failed: " + ", ".join(failed)) + f"); see {SYSTEMS_DIR}/{x['system']}/BUILD.md", blocking=True)
            continue
        built = out_dir / SYSTEMS_DIR / x["system"]
        for m in _modules(json.loads((built / "project.json").read_text())):
            if m in seen:               # one import path: a module name is one module
                p.ask(f"tool {x['name']}: the module {m} of {x['system']} has the name of one of {seen[m]}; two "
                      "systems that run together cannot both import a module of one name", blocking=True)
            seen[m] = x["system"]
        p.called[x["system"]] = built
    if any(n["blocking"] for n in p.needs_human):
        return report
    module_text = tools_module(p, doc_name)
    proj = project(p, module, module_text, doc_name, doc_sha)
    case_list, replays = cases(p)
    if out_dir.exists():
        for child in ("seed", "regression"):
            shutil.rmtree(out_dir / child, ignore_errors=True)
    (out_dir / "seed").mkdir(parents=True, exist_ok=True)
    (out_dir / "regression" / "replay").mkdir(parents=True, exist_ok=True)

    def write(rel, content):
        target = out_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        report["written"].append(rel)

    write("project.json", json.dumps(proj, indent=2, ensure_ascii=False) + "\n")
    write(f"{module}.py", module_text)
    for f in p.tool_files:
        write(f["name"], f["text"])
    for f in p.artifacts + p.returned + p.derived + p.protected + p.states:
        write(f"seed/{f['name']}", f["text"])
    for f in p.artifacts:
        if f["known_good"] is not None:
            write(f"regression/known-good/{f['name']}", f["known_good"])
    for f in p.tool_tests:
        write(f"regression/tool-tests/{f['name']}", f["text"])
    for cid, table in replays.items():
        write(f"regression/replay/{cid}.json", json.dumps(table, indent=2, ensure_ascii=False) + "\n")
    write("regression/cases.json", json.dumps({"cases": case_list}, indent=2, ensure_ascii=False) + "\n")
    write("assumptions.json", json.dumps({"assumptions": p.assumptions, "needs_human": p.needs_human,
                                          "unread": doc["unread"]}, indent=2, ensure_ascii=False) + "\n")
    report["built"] = True

    pf = _project_file()
    problems = pf.conforms(pf.template(), json.loads((out_dir / "project.json").read_text()))
    report["checks"].append(("template: same keys, same order, right types", not problems, "; ".join(problems[:5])))
    problems = execjson.check(proj)
    report["checks"].append(("engine check: prompts, inputs, read rights, whitelist, flow", not problems,
                             "; ".join(problems[:5])))
    saved = list(sys.path)
    aside = _set_aside(_modules(proj))
    try:
        _front(out_dir.resolve())
        for t in proj["hurm"]["tooluse"]["whitelist"]:
            if t["entrypoint"]["kind"] == "builtin":       # a judgment point: Human, not code
                continue
            execjson.resolve(t["entrypoint"]["ref"], out_dir.resolve())
            if t["readback"]["ref"]:
                execjson.resolve(t["readback"]["ref"], out_dir.resolve())
        report["checks"].append(("tools: every whitelisted entrypoint and read-back imports", True, ""))
    except Exception as exc:  # noqa: BLE001
        report["checks"].append(("tools: every whitelisted entrypoint and read-back imports", False,
                                 f"{type(exc).__name__}: {exc}"))
    _put_back(_modules(proj), aside)
    sys.path[:] = saved
    if p.tool_tests:
        ok, detail = _run_tool_tests(out_dir.resolve(), p.tool_tests)
        report["checks"].append(("the package's tests of its own tools", ok, detail))
    if p.derived:
        ok, detail = _derive_check(p, out_dir.resolve(), module)
        report["checks"].append(("each file built by code runs on the seed with no model: an input its called system "
                                 "takes, or facts that read as its seed", ok, detail))
    if verify and all(ok for _, ok, _ in report["checks"]):
        report["regression"] = regress(out_dir)
        # a call claimed accepted that its run does not bear out: only its -not-accepted case is kept
        unproven = {cid: d for cid, ok, d in report["regression"] if not ok and cid in getattr(p, "call_cases", {})}
        if unproven:
            kept = [c for c in case_list if c["id"] not in unproven]
            (out_dir / "regression" / "cases.json").write_text(json.dumps({"cases": kept}, indent=2,
                                                                          ensure_ascii=False) + "\n")
            for cid in unproven:
                (out_dir / "regression" / "replay" / f"{cid}.json").unlink()
                report["written"].remove(f"regression/replay/{cid}.json")
            report["regression"] = [r for r in report["regression"] if r[0] not in unproven]
            report["unproven"] = [(cid, p.call_cases[cid], d) for cid, d in unproven.items()]
    write("BUILD.md", build_md(report, p))
    return report


def build_md(r: dict, p: Plan) -> str:
    lines = [f"# Build report: {r['name']}", "",
             f"Built by `python -m satec build` from the package `{r['doc']}` (index sha256 "
             f"`{r['doc_sha256'][:16]}`). "
             "Rebuild instead of editing these files.", "", "## What was written", ""]
    lines += [f"- `{w}`" for w in r["written"] + ["BUILD.md"]]
    lines += ["", "## Assumptions", "",
              "Values the package leaves open. Each one is a question for the package's owner; answering it in the package "
              "removes it from this list.", ""]
    lines += [f"- `{a['field']}` = `{json.dumps(a['value'], ensure_ascii=False)}`: {a['why']}" for a in r["assumptions"]] \
        or ["None."]
    lines += ["", "## Needs a human", ""]
    lines += [f"- {'**blocking** ' if n['blocking'] else ''}{n['what']}" for n in r["needs_human"]] or ["Nothing."]
    if r["unread"]:
        lines += ["", "## Not read", ""] + [f"- {u}" for u in r["unread"]]
    if r.get("systems"):
        lines += ["", "## Systems it calls", "",
                  "Each is built from its own package and checked on its own first; its report is its BUILD.md. It "
                  "runs within the smaller of its own Budget lines and what this system grants it; its model calls count against "
                  "this system's own line, and the grant is the most one call may take out of it.", ""]
        lines += [f"- `{s['tool']}` calls [`{s['name']}`]({SYSTEMS_DIR}/{s['name']}/BUILD.md): "
                  + ("built clean" if s["built"] and not s["failed"] else "**not built clean**") + "; granted "
                  + ("; ".join(f"{g['scope']} at most {g['hard_cap']:g} {g['unit']}" for g in s["grant"]) or "nothing beyond "
                     "its own lines") for s in r["systems"]]
    lines += ["", "## Checks", "", "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {name} | {'pass' if ok else 'FAIL'} | {detail} |" for name, ok, detail in r["checks"]]
    lines += ["", "## Replay set, offline", "", "| Case | Result | What it shows |", "|---|---|---|"]
    lines += [f"| `{cid}` | {'pass' if ok else 'FAIL'} | {detail} |" for cid, ok, detail in r["regression"]] \
        or ["| (not run) | | |"]
    lines += [""] + [f"`{cid}` is not written: {name}'s known-good replies are not accepted on this system's input "
                     f"({d.split(name + chr(39) + 's checks failed: ', 1)[-1]} failed), so only "
                     f"`{cid}-not-accepted` is kept." for cid, name, d in r.get("unproven", [])] if r.get("unproven") else []
    arts = ", ".join(f"`{f['name']}`" for f in p.artifacts)
    lines += ["", "## Run it", "", "From `prototype/`, with this directory as `DIR`:", "", "```bash",
              "python -m satec exec DIR/project.json --plan",
              "python -m satec regress DIR",
              f"python -m satec exec DIR/project.json --repo DIR --replay DIR/regression/replay/"
              f"{'known-good-accepted' if p.complete else 'starting-artifact-refused'}.json "
              "--var workdir=/tmp/" + r["name"] + "-run",
              "python -m satec exec DIR/project.json --repo DIR --live --var workdir=/tmp/" + r["name"] + "-live",
              "```", "",
              f"A live run calls {_who_calls(p)} through the `claude` command line, at most "
              f"{p.calls_max} times; the run leaves {arts}, `tool-log.jsonl` and `outcome.json` in the working "
              "directory.", ""]
    return "\n".join(lines)


def _who_calls(p) -> str:
    """Which model each agent calls, as BUILD.md says it: one model for all, or each agent's."""
    agents = [a["id"] for a in p.workers + ([p.evaluator] if p.evaluator else [])]
    pick = {a: (p.models.get(a, {}).get("model") or p.model, p.models.get(a, {}).get("effort") or p.effort)
            for a in agents}
    if len(set(pick.values())) <= 1:
        return f"`{p.model}`"
    return ", ".join(f"`{m}` ({e} effort) for {a}" for a, (m, e) in pick.items())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m satec build", description=__doc__.split("\n\n")[0])
    ap.add_argument("package", type=Path, help="the project package: a directory with project.json")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--strict", action="store_true", help="fail when the package leaves anything open")
    ap.add_argument("--no-verify", action="store_true", help="do not run the replay set")
    a = ap.parse_args(argv)
    r = build(a.package, a.out, verify=not a.no_verify)
    print(f"{r['name'] or a.package}: {'built into ' + str(a.out) if r['built'] else 'not built'}")
    for n in r["needs_human"]:
        print(f"  needs a human{' (blocking)' if n['blocking'] else ''}: {n['what']}")
    for x in r["assumptions"]:
        print(f"  assumption {x['field']} = {json.dumps(x['value'], ensure_ascii=False)}")
    for u in r["unread"]:
        print(f"  not read: {u}")
    for name, ok, detail in r["checks"]:
        print(f"  {'ok  ' if ok else 'FAIL'} {name}{': ' + detail if detail else ''}")
    for cid, ok, detail in r["regression"]:
        print(f"  {'ok  ' if ok else 'FAIL'} case {cid}{'' if ok else ': ' + detail}")
    if not r["built"]:
        return 2
    failed = not all(ok for _, ok, _ in r["checks"] + r["regression"])
    if failed or (a.strict and (r["assumptions"] or r["needs_human"] or r["unread"])):
        return 1
    return 0


def regress_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m satec regress")
    ap.add_argument("dir", type=Path)
    a = ap.parse_args(argv)
    rows = regress(a.dir)
    for cid, ok, detail in rows:
        print(f"{'ok  ' if ok else 'FAIL'} {cid}: {detail}")
    return 0 if all(ok for _, ok, _ in rows) else 1
