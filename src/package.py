"""A project package: the one description of a system.

A package is a folder. `package.json` says what the system is; the other files are what it
names: prompts, tools, regression cases, starting memory, and child packages.

    package.json
      name, goal        what the system is for
      entry             the agent a task from outside goes to
      hurm              human, tooluse, runtime, memory: the supports every agent stands on
      agents            each one a role and the four parts of its lifecycle (`sate`)
      systems           child packages this system may call as tools: {name: folder}

This file reads a package and says everything that is wrong with it at once. Each part is
checked by the file that will build it; what is checked here is what crosses parts.
"""
from __future__ import annotations

import json
from pathlib import Path

from hurm import human, memory, runtime, tooluse
from records import PackageError
from sate import act, evaluate, improve, recreate
from satec import ROLES

KEYS = ("name", "goal", "entry", "hurm", "agents", "systems")
HURM = ("human", "tooluse", "runtime", "memory")
SATE = ("recreate", "act", "evaluate", "improve")


def read(package_dir) -> dict:
    path = Path(package_dir) / "package.json"
    if not path.is_file():
        raise PackageError(f"{package_dir}: no package.json; this is not a project package")
    try:
        return json.loads(path.read_text())
    except ValueError as exc:
        raise PackageError(f"{path}: not JSON: {exc}") from None


def check(package: dict, package_dir) -> list:
    """Everything wrong with PACKAGE, as a list of sentences. Empty: it can be built."""
    package_dir = Path(package_dir)
    if not isinstance(package, dict) or set(package) != set(KEYS):
        return [f"package.json has exactly these keys: {', '.join(KEYS)}"]
    hurm, agents, systems = package["hurm"], package["agents"], package["systems"]
    if not isinstance(hurm, dict) or set(hurm) != set(HURM):
        return [f"hurm has exactly these parts: {', '.join(HURM)}"]
    errors, names = [], [a.get("name") for a in agents]
    if len(set(names)) != len(names) or not all(names):
        errors.append("agents: every agent needs a name of its own")
    if set(names) & set(systems):
        errors.append("an agent and a child system share a name")
    if package["entry"] not in names:
        errors.append(f"entry: {package['entry']!r} is not one of the agents")
    for child, folder in systems.items():
        if not (package_dir / folder / "package.json").is_file():
            errors.append(f"systems.{child}: {folder} holds no package.json")
    sources = {s.get("id"): s for s in hurm["memory"].get("sources", [])}
    tools = {t.get("name"): t for t in hurm["tooluse"].get("tools", [])}
    models = {m.get("id") for m in hurm["runtime"].get("models", [])}
    errors += memory.check(hurm["memory"])
    errors += human.check(hurm["human"], sources)
    errors += runtime.check(hurm["runtime"], package_dir)
    errors += tooluse.check(hurm["tooluse"], package_dir, names, systems)
    if errors:                                   # the parts below read the parts above
        return errors
    held = {sid: _names(package_dir, s) for sid, s in sources.items()}
    for a in agents:
        name, role = a["name"], ROLES.get(a.get("role"))
        if role is None:
            errors.append(f"{name}: role must be one of {', '.join(ROLES)}")
            continue
        if set(a) != {"name", "role", "sate", *role.KEYS} or set(a.get("sate") or {}) != set(SATE):
            errors.append(f"{name}: a {role.NAME} has the keys name, role, sate"
                          f"{''.join(', ' + k for k in role.KEYS)}; sate has {', '.join(SATE)}")
            continue
        s = a["sate"]
        found = recreate.check(s["recreate"], name, models, sources, tools)
        if not found:
            found += act.check(s["act"], name, s["recreate"]["reads"], held)
            found += evaluate.check(s["evaluate"], name, s["recreate"]["tools"], tools)
            found += improve.check(s["improve"], name, s["recreate"]["tools"], tools)
            found += role.check(a, package)
            for sid in s["recreate"]["writes"]:  # the definition of better is in nobody's write scope
                if sid in hurm["human"]["protected"]:
                    found.append(f"{name}: {sid!r} holds the protected criteria and is in its writes")
        errors += found
    return errors


def _names(package_dir: Path, source: dict) -> list:
    root = package_dir / source["path"] if source.get("path") else None
    if root is None or not root.exists():
        return []
    return [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()] if root.is_dir() else [root.name]


def load(package_dir) -> dict:
    """Read and check. A package with anything wrong in it is refused whole."""
    package = read(package_dir)
    errors = check(package, package_dir)
    if errors:
        raise PackageError(f"{package_dir}: the package is refused:\n  - " + "\n  - ".join(errors))
    return package
