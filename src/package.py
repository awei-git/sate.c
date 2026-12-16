"""A project package: the one description of a system.

A package is a folder of YAML files and nothing else. Each file is read by the part of src that
builds what it describes:

    system.yaml          name, goal, entry agent, child systems     the build files
    human.yaml           authorities, judgment points, protected    hurm/human.py
    tooluse.yaml         the tools, each of a fixed kind            hurm/tooluse.py
    runtime.yaml         models, budget, regression, claim window   hurm/runtime.py
    memory.yaml          the sources and what they start with       hurm/memory.py
    agents/<name>.yaml   one agent: its role and its four stages    satec/<role>.py, sate/*.py
    cases.yaml           the regression set: inputs, what must hold hurm/runtime.py

This file reads a package and says everything that is wrong with it at once. Each part is
checked by the file that will build it; what is checked here is what crosses parts.
"""
from __future__ import annotations

from pathlib import Path

from hurm import human, memory, runtime, tooluse
from records import PackageError
from sate import act, evaluate, improve, recreate
from satec import ROLES

FILES = ("system.yaml", "human.yaml", "tooluse.yaml", "runtime.yaml", "memory.yaml", "cases.yaml")
SYSTEM = ("name", "goal", "entry", "systems")
SATE = ("recreate", "act", "evaluate", "improve")
CASE = {"id", "payload", "expect", "to", "human", "world"}

# The shape of what is not owned by one part: system.yaml, cases.yaml. Each part's own is beside
# its check, as SHAPE. A shape names the type of every value it knows, where it is there:
#   "str" "int" "num" "bool" "null" "any"; "text" (a word or a number, as YAML reads a version);
#   "scalar" (a word, a number or a yes/no); [item]; {key: shape} ({"*": shape}: any key);
#   (a, b): one of the two.
SYSTEM_SHAPE = {"name": "str", "goal": "str", "entry": "str", "systems": ("null", {"*": "str"})}
CASES_SHAPE = [{"id": "str", "payload": {"*": "any"}, "expect": {"*": "any"}, "to": "str",
                "human": {"*": "any"}, "world": {"*": "any"}}]
_SCALARS = {"str": lambda v: isinstance(v, str),
            "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "num": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "bool": lambda v: isinstance(v, bool),
            "null": lambda v: v is None,
            "any": lambda v: True,
            "text": lambda v: isinstance(v, (str, int, float)) and not isinstance(v, bool),
            "scalar": lambda v: isinstance(v, (str, int, float, bool))}
_NAMES = {"str": "a word", "int": "a whole number", "num": "a number", "bool": "yes or no", "null": "null",
          "any": "anything", "text": "a word or a number", "scalar": "a word, a number or yes/no"}


def _what(value) -> str:
    return {dict: "a mapping", list: "a list", str: "a word", bool: "yes/no", type(None): "nothing"}.get(
        type(value), "a number" if isinstance(value, (int, float)) else type(value).__name__)


def _named(spec) -> str:
    if isinstance(spec, tuple):
        return " or ".join(_named(s) for s in spec)
    return "a list" if isinstance(spec, list) else "a mapping" if isinstance(spec, dict) else _NAMES[spec]


def shape(value, spec, path: str) -> list:
    """Where VALUE does not have the shape SPEC, each place named by its field path. Checked
    before anything reads the value, so a malformed package is refused with what is wrong and
    where, never with a crash."""
    if isinstance(spec, tuple):
        if any(not shape(value, s, path) for s in spec):
            return []
        return [f"{path}: {_named(spec)}, not {_what(value)}"]
    if isinstance(spec, list):
        if not isinstance(value, list):
            return [f"{path}: a list, not {_what(value)}"]
        return [e for i, v in enumerate(value) for e in shape(v, spec[0], f"{path}[{i}]")]
    if isinstance(spec, dict):
        if not isinstance(value, dict):
            return [f"{path}: a mapping, not {_what(value)}"]
        found = [f"{path}: the key {k!r} is not a word" for k in value if not isinstance(k, str)]
        for k, v in value.items():
            if isinstance(k, str) and (k in spec or "*" in spec):
                found += shape(v, spec.get(k, spec.get("*")), f"{path}.{k}")
        return found
    return [] if _SCALARS[spec](value) else [f"{path}: {_NAMES[spec]}, not {_what(value)}"]


def shapes(package: dict) -> dict:
    """Every shape problem in PACKAGE, by the part it is in: system, human, tooluse, runtime,
    memory, agents, cases."""
    system = {k: v for k, v in package.items() if k not in ("hurm", "agents", "cases")}
    found = {"system": shape(system, SYSTEM_SHAPE, "system.yaml"), "agents": [],
             "cases": shape(package["cases"], CASES_SHAPE, "cases.yaml")}
    for part, module in (("human", human), ("tooluse", tooluse), ("runtime", runtime), ("memory", memory)):
        found[part] = shape(package["hurm"][part], module.SHAPE, f"{part}.yaml")
    for a in package["agents"]:
        role = ROLES.get(a.get("role")) if isinstance(a.get("role"), str) else None
        found["agents"] += shape(a, {"role": "str", "recreate": recreate.SHAPE, "act": act.SHAPE,
                                     "evaluate": evaluate.SHAPE, "improve": improve.SHAPE,
                                     **(getattr(role, "SHAPE", {}) if role else {})}, f"agents/{a['name']}.yaml")
    return found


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
                    if p.is_file() and p.name not in FILES and not (p.parent.name == "agents" and p.suffix == ".yaml"))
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


def check(package: dict, package_dir) -> list:
    """Everything wrong with PACKAGE, as a list of sentences. Empty: it can be built."""
    package_dir = Path(package_dir)
    system = {k: v for k, v in package.items() if k not in ("hurm", "agents", "cases")}
    if set(system) != set(SYSTEM):
        return [f"system.yaml has exactly these keys: {', '.join(SYSTEM)}"]
    bad = shapes(package)                        # shapes first: nothing below reads a value of the wrong type
    if bad["system"] or bad["memory"]:           # everything below reads these two
        return bad["system"] + bad["memory"] + bad["human"] + bad["tooluse"] + bad["runtime"] + bad["agents"] + bad["cases"]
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
        if not (package_dir / str(folder) / "system.yaml").is_file():
            errors.append(f"system.yaml: systems.{child}: {folder} holds no system.yaml")
    found = memory.check(hurm["memory"])
    errors += found
    if found:                                    # the parts below name the sources
        return errors
    sources = {s["id"]: s for s in hurm["memory"]["sources"]}
    errors += bad["human"] or human.check(hurm["human"], sources)
    errors += bad["runtime"] or runtime.check(hurm["runtime"])
    errors += bad["cases"] or cases_check(package["cases"])
    errors += bad["tooluse"] or tooluse.check(hurm["tooluse"], names, systems, sources)
    errors += bad["agents"]
    if errors:                                   # the agents below read the parts above
        return errors
    tools = {t["name"]: t for t in hurm["tooluse"]["tools"]}
    models = {m.get("id") for m in hurm["runtime"].get("models", [])}
    whole = {**package, "agents": [as_agent(a) if set(SATE) <= set(a) else a for a in agents]}
    for a in agents:
        name, role = a["name"], ROLES.get(a.get("role"))
        if role is None:
            errors.append(f"agents/{name}.yaml: role must be one of {', '.join(ROLES)}")
            continue
        if set(a) != {"name", "role", *SATE, *role.KEYS}:
            errors.append(f"agents/{name}.yaml: a {role.NAME} has the keys role, "
                          f"{', '.join(SATE)}{''.join(', ' + k for k in role.KEYS)}")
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
            if a["act"].get("kind") == "agent_run" and role.NAME != "worker":   # granted by role, at assembly
                found.append(f"agents/{name}.yaml: only a worker runs a command (act kind agent_run)")
            for sid in a["recreate"]["writes"]:  # the definition of better is in nobody's write scope
                if sid in hurm["human"]["protected"]:
                    found.append(f"{name}: {sid!r} holds the protected criteria and is in its writes")
        errors += found
    return errors


def cases_check(cases) -> list:
    """What is wrong with cases.yaml. Recorded model replies are test data and stay out of it."""
    if not isinstance(cases, list) or not cases:
        return ["cases.yaml: no case; a system with no regression case cannot be checked"]
    errors, seen = [], set()
    for c in cases:
        if not isinstance(c, dict) or not c.get("id") or c["id"] in seen:
            errors.append("cases.yaml: every case has an id of its own")
            continue
        seen.add(c["id"])
        if not isinstance(c.get("payload"), dict) or not isinstance(c.get("expect"), dict):
            errors.append(f"cases.yaml {c['id']!r}: a case gives a `payload` and what to `expect`")
        if set(c) - CASE:
            errors.append(f"cases.yaml {c['id']!r}: unknown keys {sorted(set(c) - CASE)}"
                          + ("; recorded replies are test data and live with the tests" if "replies" in c else ""))
    return errors


def load(package_dir) -> dict:
    """Read and check. A package with anything wrong in it is refused whole. What comes back is
    what the build files take: each agent's four stages under `sate`."""
    package = read(package_dir)
    errors = check(package, package_dir)
    if errors:
        raise PackageError(f"{package_dir}: the package is refused:\n  - " + "\n  - ".join(errors))
    return {**package, "systems": package["systems"] or {}, "agents": [as_agent(a) for a in package["agents"]]}
