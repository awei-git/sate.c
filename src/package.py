"""A project package: the one description of a system.

A package is a folder of YAML files, plus optional scripts in `oracles/` and `tools/`, and nothing else. Each
file is read by the part of src that builds what it describes:

    system.yaml          name, goal, entry agent, child systems     the build files
    human.yaml           authorities, judgment points, protected    hurm/human.py
    tooluse.yaml         the tools, each of a fixed kind            hurm/tooluse.py
    runtime.yaml         models, budget, regression, claim window   hurm/runtime.py
    memory.yaml          the sources and what they start with       hurm/memory.py
    agents/<name>.yaml   one agent: its role and its four stages    satec/<role>.py, sate/*.py
    cases.yaml           the regression set: inputs, what must hold hurm/runtime.py
    oracles/             scripts that judge (optional)              hurm/tooluse.py
    tools/               command lines that judge nothing (optional) hurm/tooluse.py

This file reads a package and says everything that is wrong with it at once. Each part is
checked by the file that will build it; what is checked here is what crosses parts.

`oracles/` and `tools/` are the two folders of a package that are not YAML. They hold the scripts
its `script` tools run. Every file in them is named by a tool, with the digest of the file as it
was read; the package is refused when a file there is not named or is not what its digest says,
and the text read here is the one that runs. They differ in whose they are. `oracles/` is the
human's, like the protected criteria: what an `oracle` check judges by lies there and nowhere
else. `tools/` holds command lines that judge nothing, and is the builder's to change in a
candidate package.
"""
from __future__ import annotations

import json
import os
import unicodedata
from pathlib import Path

from hurm import human, memory, runtime, tooluse
from hurm.tooluse import SCRIPTS, sha256
from records import PackageError, case_id_problem
from sate import act, evaluate, improve, recreate
from satec import ROLES

FILES = ("system.yaml", "human.yaml", "tooluse.yaml", "runtime.yaml", "memory.yaml", "cases.yaml")
SYSTEM = ("name", "goal", "entry", "systems")
LOOPS = ("counted", "refused")                       # what `handoffs.loops` of system.yaml may say
SATE = ("recreate", "act", "evaluate", "improve")
CASE = {"id", "payload", "expect", "to", "human", "world", "input"}

# The shape of every file: what each key holds, checked before anything reads it. A mapping lists
# its keys ("*": any key); [x] is a list of x; a tuple is one of; ANY is anything. A key that is
# missing or unknown is left to the checks that follow, which say what belongs there.
ANY, NUM, LIST = object, (int, float), [object]
SHAPE = {
    "system": {"name": str, "goal": str, "entry": str, "systems": (None, {"*": str}), "handoffs": {"loops": str}},
    "human": {"authorities": [{"id": str, "holds": [str]}], "protected": [str],
              "judgment_points": [{"point": str, "daily_cap": int, "timeout_s": NUM, "on_timeout": str,
                                   "escalate_to": [str], "via": str, "rule": {"choice": str, "says": str}}]},
    "tooluse": {"tools": [{"name": str, "kind": str, "paths": [str], "exclude": [str], "argv": [str], "args": dict,
                           "budget": {"*": NUM}, "timeout_s": NUM, "max_lines": int, "max_chars": int,
                           "max_hits": int, "agent": str, "system": str, "source": str, "script": str,
                           "sha256": str}]},
    "runtime": {"models": [{"id": str, "provider": str, "model": str, "family": str, "version": str,
                            "effort": str, "timeout_s": NUM}],
                "budget": [{"dimension": str, "warning": NUM, "hard_cap": NUM}],
                "regression": {"select": int}, "claim_window_s": NUM},
    "memory": {"sources": [{"id": str, "form": str, "from": str, "items": dict}]},
    "agent": {"name": str, "role": str, "fan_out": int, "asks": [str], "calibration": (None, {"min_agreement": NUM,
                                                                         "references": {"source": str, "name": str}}),
              "recreate": {"model": str, "config_version": str, "reads": [str], "writes": [str], "tools": [str],
                           "requires": [str], "seed": int, "temperature": NUM},
              "act": {"kind": str, "prompt": str, "max_steps": int, "argv": [str], "files": [str],
                      "reads_files": [str], "timeout_s": NUM, "env": [str]},
              "evaluate": {"max_attempts": int, "criteria": [{"id": str, "object": str, "check": str,
                                                              "by": (str, [str]), "args": dict, "required": [str]}]},
              "improve": {"n": int, "by": (None, str), "then": (None, str)}},
    "cases": [{"id": str, "to": str, "payload": dict, "expect": dict, "human": dict, "world": dict, "input": str}],
}


def shape(value, spec, where: str) -> list:
    """Where VALUE is not what SPEC says it holds, one sentence each, naming the field."""
    if spec is ANY:
        return []
    if isinstance(spec, tuple):
        if any(not shape(value, s, where) for s in spec):
            return []
        return [f"{where}: {_said(value)}, where {' or '.join(_name(s) for s in spec)} belongs"]
    if isinstance(spec, list):
        if not isinstance(value, list):
            return [f"{where}: {_said(value)}, where a list belongs"]
        return [e for i, v in enumerate(value) for e in shape(v, spec[0], f"{where}[{i}]")]
    if isinstance(spec, dict):
        if not isinstance(value, dict):
            return [f"{where}: {_said(value)}, where a mapping belongs"]
        return [e for k, v in value.items() if (s := spec.get(k, spec.get("*", ANY))) is not ANY
                for e in shape(v, s, f"{where}.{k}")]
    if spec is None:
        return [] if value is None else [f"{where}: {_said(value)}, where nothing belongs"]
    if isinstance(value, bool) and spec is not bool or not isinstance(value, spec):
        return [f"{where}: {_said(value)}, where {_name(spec)} belongs"]
    return []


def _name(spec) -> str:
    if spec is None:
        return "nothing"
    if isinstance(spec, list):
        return "a list"
    if isinstance(spec, dict) or spec is dict:
        return "a mapping"
    if isinstance(spec, tuple):
        return " or ".join(_name(s) for s in spec)
    return {str: "text", int: "a whole number", list: "a list"}.get(spec, "a number")


def _said(value) -> str:
    return "nothing" if value is None else f"{type(value).__name__} {json.dumps(value, default=str)[:40]}"


def shapes(package: dict) -> list:
    system = {k: v for k, v in package.items() if k not in ("hurm", "agents", "cases")}
    errors = shape(system, SHAPE["system"], "system.yaml")
    hurm = package.get("hurm") or {}
    for part in ("human", "tooluse", "runtime", "memory"):
        errors += shape(hurm.get(part), SHAPE[part], f"{part}.yaml")
    for a in package.get("agents") or []:
        errors += shape(a, SHAPE["agent"], f"agents/{a.get('name')}.yaml")
    return errors + shape(package.get("cases"), SHAPE["cases"], "cases.yaml")


def _yaml():
    try:
        import yaml
    except ImportError:
        raise PackageError("reading a project package needs PyYAML: pip install pyyaml") from None
    return yaml


def _load(path: Path):
    yaml = _yaml()
    try:
        return yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise PackageError(f"{path}: not YAML: {exc}") from None
    except (OSError, ValueError) as exc:             # bytes that are no text, a folder where the file is due
        raise PackageError(f"{path}: cannot be read as text ({type(exc).__name__})") from None


def read(package_dir) -> dict:
    """The package as one structure: the parts of system.yaml, `hurm` (the four HURM files),
    `agents` (one entry per file in agents/, named by the file) and `cases`."""
    package_dir = Path(package_dir)
    if not (package_dir / "system.yaml").is_file():
        raise PackageError(f"{package_dir}: no system.yaml; this is not a project package")
    missing = [f for f in FILES if not (package_dir / f).is_file()]
    if missing:
        raise PackageError(f"{package_dir}: a package holds {', '.join(FILES)} and agents/; missing: {', '.join(missing)}")
    others = sorted(p.relative_to(package_dir).as_posix() for p in package_dir.rglob("*")
                    if p.is_file() and p.name not in FILES and not (p.parent.name == "agents" and p.suffix == ".yaml")
                    and p.relative_to(package_dir).parts[0] not in SCRIPTS)
    if others:
        raise PackageError(f"{package_dir}: a package is YAML only; not part of one: {', '.join(others)}")
    system = _load(package_dir / "system.yaml")
    package = dict(system) if isinstance(system, dict) else {"system.yaml": system}
    package["hurm"] = {part: _load(package_dir / f"{part}.yaml") for part in ("human", "tooluse", "runtime", "memory")}
    package["agents"] = []
    for path in sorted((package_dir / "agents").glob("*.yaml")):
        spec = _load(path)
        package["agents"].append({"name": path.stem, **spec} if isinstance(spec, dict) else {"name": path.stem})
    package["cases"] = _load(package_dir / "cases.yaml")
    return package


def as_agent(spec: dict) -> dict:
    """One agent as the build files take it: the four stages under `sate`."""
    return {**{k: v for k, v in spec.items() if k not in SATE}, "sate": {k: spec[k] for k in SATE}}


def check(package: dict, package_dir, children_at=None) -> list:
    """Everything wrong with PACKAGE, as a list of sentences. Empty: it can be built. The shape of
    every file is checked first; what the checks after it find is added, as far as they can read
    a package of the wrong shape. CHILDREN_AT: the folder the child systems are named from, when
    the package is read somewhere else (a copy of it alone, as a candidate is)."""
    found = shapes(package)
    try:
        return found + [e for e in _check(package, Path(package_dir), children_at) if e not in found]
    except (TypeError, AttributeError, KeyError, ValueError, IndexError):
        if not found:
            raise
        return found


def _check(package: dict, package_dir: Path, children_at=None) -> list:
    system = {k: v for k, v in package.items() if k not in ("hurm", "agents", "cases")}
    if set(system) - {"handoffs"} != set(SYSTEM):
        return [f"system.yaml has exactly these keys: {', '.join(SYSTEM)}; and `handoffs` when agents hand tasks over"]
    hurm, agents, systems = package["hurm"], package["agents"], package["systems"] or {}
    if not isinstance(systems, dict):
        return ["system.yaml: `systems` maps a child's name to its package folder ({} for none)"]
    errors, names = [], [a["name"] for a in agents]
    if not agents:
        errors.append("agents/: no agent; a system has at least one")
    if set(names) & set(systems):
        errors.append("an agent and a child system share a name")
    if package["entry"] not in names:
        errors.append(f"system.yaml: entry {package['entry']!r} is not one of the agents in agents/")
    for child, folder in systems.items():
        if not (Path(children_at or package_dir) / str(folder) / "system.yaml").is_file():
            errors.append(f"system.yaml: systems.{child}: {folder} holds no system.yaml")
    found = memory.check(hurm["memory"])
    errors += found
    if found:                                    # the parts below name the sources
        return errors
    sources = {s["id"]: s for s in hurm["memory"]["sources"]}
    errors += human.check(hurm["human"], sources)
    errors += runtime.check(hurm["runtime"])
    errors += cases_check(package["cases"])
    errors += tooluse.check(hurm["tooluse"], names, systems, sources)
    if errors:                                   # the agents below read the parts above
        return errors
    errors += oracles_check(hurm["tooluse"]["tools"], package_dir)
    tools = {t["name"]: t for t in hurm["tooluse"]["tools"]}
    models = {m.get("id") for m in hurm["runtime"].get("models", [])}
    whole = {**package, "agents": [as_agent(a) if set(SATE) <= set(a) else a for a in agents]}
    for a in agents:
        name, role = a["name"], ROLES.get(a.get("role"))
        if role is None:
            errors.append(f"agents/{name}.yaml: role must be one of {', '.join(ROLES)}")
            continue
        if set(a) - set(getattr(role, "OPTIONAL", ())) != {"name", "role", *SATE, *role.KEYS}:
            errors.append(f"agents/{name}.yaml: a {role.NAME} has the keys role, "
                          f"{', '.join(SATE)}{''.join(', ' + k for k in role.KEYS)}"
                          f"{''.join(f', and may have {k}' for k in getattr(role, 'OPTIONAL', ()))}")
            continue
        if not all(isinstance(a[k], dict) for k in SATE):
            errors.append(f"agents/{name}.yaml: {', '.join(SATE)} are each a mapping")
            continue
        found = recreate.check(a["recreate"], name, models, sources, tools)
        if not found:
            found += act.check(a["act"], name, a["recreate"]["reads"], sources)
            found += evaluate.check(a["evaluate"], name, a["recreate"]["tools"], tools, a["recreate"]["reads"])
            found += improve.check(a["improve"], name, a["recreate"]["tools"], tools)
            found += role.check(as_agent(a), whole)
            for sid in a["recreate"]["writes"]:  # the definition of better is in nobody's write scope
                if sid in hurm["human"]["protected"]:
                    found.append(f"{name}: {sid!r} holds the protected criteria and is in its writes")
        errors += found
    return errors + handoffs_check(package, tools)


def handoffs_check(package: dict, tools: dict) -> list:
    """What is wrong with how agents hand tasks to each other: who may, to whom, how often, and
    whether a task may go back to an agent that had it."""
    handing = {n: t for n, t in tools.items() if t["kind"] == "handoff"}
    if not handing:
        return ["system.yaml: `handoffs` is said for a package with no handoff tool"] if "handoffs" in package else []
    errors, agents, holds = [], {a["name"]: a for a in package["agents"]}, {}
    if set(package.get("handoffs") or {}) != {"loops"} or package["handoffs"]["loops"] not in LOOPS:
        errors.append("system.yaml: agents hand tasks over here, so `handoffs: {loops: ...}` says whether a task may go "
                      f"back to an agent that had it: {' or '.join(LOOPS)}")
    if not any(b["dimension"] == "handoffs" for b in package["hurm"]["runtime"]["budget"]):
        errors.append("runtime.yaml: agents hand tasks over here, so the budget has a line `handoffs`: "
                      "the most hops one task may make")
    for name, a in agents.items():
        for t in [handing[n] for n in (a.get("recreate") or {}).get("tools") or [] if n in handing]:
            holds.setdefault(name, []).append(t["name"])
            if t["agent"] == name:
                errors.append(f"{name}: {t['name']!r} hands the task to the agent that has it")
    for name, held in holds.items():
        if agents[name].get("role") != "worker":
            errors.append(f"{name}: only a worker hands its task over; {', '.join(held)} is on the list of a {agents[name].get('role')}")
        elif agents[name]["act"].get("kind") != "model":
            errors.append(f"{name}: an agent run calls no tool, so it hands no task over ({', '.join(held)})")
    for t in handing.values():
        if agents[t["agent"]].get("role") not in ("worker", "orchestrator"):
            errors.append(f"tool {t['name']!r}: the role of {t['agent']} is {agents[t['agent']].get('role')}; a task is handed to "
                          "an agent that does the work")
    for t in tools.values():                         # an assignment comes back to its sender, from whom it was sent to
        if t["kind"] == "delegate" and t.get("agent") in holds:
            errors.append(f"tool {t['name']!r}: {t['agent']} may hand its task over, and an assignment must come back from the "
                          "agent it was sent to")
    return errors


def _nfc(name: str) -> str:
    return unicodedata.normalize("NFC", name)


def _oracle_path(package_dir: Path, rel: str) -> Path | None:
    """The file REL names inside package_dir/oracles/, or None if missing, a link on the way,
    or spelled differently from how it is written on disk."""
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    at = package_dir
    for part in parts:
        if not at.is_dir() or _nfc(part) not in map(_nfc, os.listdir(at)):
            return None
        at = at / part
        if at.is_symlink():
            return None
    return at if at.is_file() else None


def oracle_files(package_dir: Path) -> list:
    """Every file under oracles/ and tools/, from the top of the package."""
    found = []
    for folder in (Path(package_dir) / name for name in SCRIPTS):
        if folder.is_dir() and not folder.is_symlink():
            found += [p.relative_to(package_dir).as_posix() for p in folder.rglob("*") if p.is_file() or p.is_symlink()]
    return sorted(found)


def oracles_check(tools: list, package_dir: Path) -> list:
    """Every script a tool names is in oracles/ or tools/ and is what its digest says; every file
    there is named by a tool. A link is not a script: what it leads to is outside what was reviewed."""
    for name in SCRIPTS:
        folder = package_dir / name
        if folder.is_symlink():
            return [f"{name}/: a link is not a folder of the package"]
        if folder.exists() and not folder.is_dir():
            return [f"{name}: is not a folder of the package"]
    errors, named, by_fold = [], {t.get("script") for t in tools if t.get("kind") == "script"}, {}
    for t in tools:
        if t.get("kind") != "script":
            continue
        rel = t["script"]
        folded = _nfc(rel).casefold()
        if folded in by_fold and by_fold[folded] != rel:
            errors.append(f"tool {t['name']!r}: {rel} names the same script as {by_fold[folded]!r}")
            continue
        by_fold[folded] = rel
        path = _oracle_path(package_dir, rel)
        if path is None:
            errors.append(f"tool {t['name']!r}: {rel} is not a file of the package")
        elif sha256(path.read_bytes()) != t["sha256"]:
            errors.append(f"tool {t['name']!r}: {rel} is not the script its sha256 names; the owner reads "
                          "a changed script and writes its new digest")
    for rel in oracle_files(package_dir):
        if rel not in named:
            errors.append(f"{rel}: a file in {rel.split('/')[0]}/ that no script tool names")
    return errors


def cases_check(cases) -> list:
    """What is wrong with cases.yaml. Recorded model replies are test data and stay out of it."""
    if not isinstance(cases, list) or not cases:
        return ["cases.yaml: no case; a system with no regression case cannot be checked"]
    errors, seen = [], set()
    for c in cases:
        if not isinstance(c, dict) or not c.get("id"):
            errors.append("cases.yaml: every case has an id of its own")
            continue
        if case_id_problem(c["id"]):                  # before it is looked up: an id need not even be text
            errors.append(f"cases.yaml: {case_id_problem(c['id'])}")
            continue
        if c["id"] in seen:
            errors.append("cases.yaml: every case has an id of its own")
            continue
        seen.add(c["id"])
        if not isinstance(c.get("payload"), dict) or not isinstance(c.get("expect"), dict):
            errors.append(f"cases.yaml {c['id']!r}: a case gives a `payload` and what to `expect`")
        elif "status" not in c["expect"]:
            errors.append(f"cases.yaml {c['id']!r}: `expect` names the status the run ends with; "
                          "a case that expects nothing passes on anything")
        if set(c) - CASE:
            errors.append(f"cases.yaml {c['id']!r}: unknown keys {sorted(set(c) - CASE)}"
                          + ("; recorded replies are test data and live with the tests" if "replies" in c else ""))
    return errors


def load(package_dir, children_at=None) -> dict:
    """Read and check. A package with anything wrong in it is refused whole. What comes back is
    what the build files take: each agent's four stages under `sate`. CHILDREN_AT: see `check`."""
    package = read(package_dir)
    errors = check(package, package_dir, children_at)
    if errors:
        raise PackageError(f"{package_dir}: the package is refused:\n  - " + "\n  - ".join(errors))
    oracles = {}                                     # read once and checked against its digest: what runs
    for t in package["hurm"]["tooluse"]["tools"]:
        if t["kind"] == "script":
            path = _oracle_path(Path(package_dir), t["script"])
            if path is None:
                raise PackageError(f"{package_dir}: {t['script']} changed while the package was read")
            code = path.read_bytes()
            if sha256(code) != t["sha256"]:
                raise PackageError(f"{package_dir}: {t['script']} changed while the package was read")
            oracles[t["script"]] = code
    return {**package, "systems": package["systems"] or {}, "agents": [as_agent(a) for a in package["agents"]],
            "oracles": oracles, "home": Path(package_dir).resolve()}
