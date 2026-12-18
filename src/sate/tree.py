"""A candidate tree: a change to a whole package, made in a copy of it.

One definition can be changed by an Evolver of the system itself (sate/improve.py). A tool the
system lacks cannot: it is a script, a line in tooluse.yaml and a place on an agent's list, in
three files. So an error may also be handed to a builder: a child system, named by the delegate
tool the agent's `improve.by` gives, that is itself an ordinary package. The builder is not run on
the world. It is run on a copy of the package the error came from:

    <state>/builds/<id>/
        tree/                    the package as it is in force, and each package under it where
            target/              the package says it is: the files, with every definition memory
            ...                  holds a later version of written in, and every case adopted since
        world/                   what the builder is shown and may write
            tree/                the same, with every `oracles/` folder left out
            error.json           the error: the task, what failed, what the run did
        state/                   the builder's own state for this one job

What the builder leaves in `world/tree` is compared with `tree/`. Five things are then done, in
this order, none of which asks anyone:

    fence     a change to what judges the package is a human's: an oracle, human.yaml, the cases,
              the budget, the shape of the system, an agent's role, criteria or authority, the
              protected criteria, a tool that is not a script under `tools/`, another package of
              the tree. One such change and nothing of the change set is tried; the human is told.
    bind      every script under `tools/` that a tool names is locked by the digest of what the
              file holds. The builder does not say what its tool's digest is; the file does.
    load      the tree is read and checked as any package is. One that is refused is not tried.
    try       the regression set, and the task that failed, tried again: each in a system built
              from the tree with an empty state. The task must pass now, and no case may be lost.
    seal      the task that failed is written into the tree's cases.yaml, if no case there has
              its id, so the change and its case are adopted in one write. The tree that passed
              is kept with its diff under `<state>/promoted/<id>/`, and its digest is what a
              human is asked about.

Adoption is the human's step. An approval writes the files of the sealed tree that differ into the
package, and reads them back; the next build of the system reads the package. It is given only on
the tree that was sealed and only while the package is still the one the tree was made from.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import shutil
from pathlib import Path

import yaml

from hurm.memory import as_text
from hurm.tooluse import ORACLES, TOOLS
from records import PackageError

SOURCE = "package"              # what a proposal that is a tree names as its source
TARGET = "target"               # where in a tree the package the change is for lies
HUMANS = ("human.yaml", "cases.yaml", "runtime.yaml", "system.yaml")     # files of a package no builder changes
NOT_ITS_OWN = {".git", "__pycache__"}        # found in a folder, and no part of the package there
CASES = "cases.yaml"            # the tasks a package is checked on, and what is expected of each
KEPT_BACK = (ORACLES, CASES)    # what judges a package: in no copy a builder is given
SKIP = shutil.ignore_patterns(*NOT_ITS_OWN)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def files(root) -> dict:
    """Every file under ROOT by its path from there, with its digest. A link is refused: what it
    points at is not the tree's."""
    root = Path(root)
    found = {}
    for path in sorted(root.rglob("*")):
        if NOT_ITS_OWN & set(path.relative_to(root).parts):
            continue
        if path.is_symlink():
            raise PackageError(f"the tree holds a link: {path.relative_to(root).as_posix()}")
        if path.is_file():
            found[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    return found


def of(tree_files: dict) -> str:
    """One digest for a tree, from the digests of its files."""
    return digest(json.dumps(tree_files, sort_keys=True).encode())


# -- the tree as it is in force

def units(hurm) -> list:
    """This system and every system under it: its package folder and its supports."""
    found = [(Path(hurm.tooluse.home).resolve(), hurm)]
    for tool in hurm.tooluse.tools.values():
        if tool.mode == "delegate" and hasattr(tool.unit, "children"):
            found += units(tool.unit.hurm)
    return found


def materialize(hurm, at) -> dict:
    """Write the package of this system as it is in force under AT/tree/target, and the package of
    every system under it where this one says it is. Returns the manifest, which is also written
    beside the tree. PackageError: there is no package folder, a package lies where the tree cannot
    hold it, or what is in force cannot be written into the files."""
    home, at = hurm.tooluse.home, Path(at)
    if home is None or not Path(home).is_dir():
        raise PackageError("this system was built from a package read elsewhere: there is no folder to copy")
    home, root = Path(home).resolve(), at / "tree"
    shutil.rmtree(at, ignore_errors=True)
    root.mkdir(parents=True)
    inside = Path(os.path.realpath(root))
    placed = []
    for folder, theirs in units(hurm):
        place = Path(os.path.normpath(inside / TARGET / os.path.relpath(folder, home)))
        if inside not in place.parents:
            raise PackageError(f"{folder.name}: a package of the tree lies above the one the change is for")
        if not place.exists():
            shutil.copytree(folder, place, ignore=SKIP, symlinks=True)
        placed.append((place, theirs))
    for place, theirs in placed:                     # once every package is where the others say it is
        _in_force(place, theirs)
    manifest = {"target": TARGET, "files": files(root), "baseline": baseline(hurm)}
    (at / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    return manifest


def _in_force(place: Path, hurm):
    """Write into the copy at PLACE what the system holds and its package does not: a definition
    adopted since, a case adopted since."""
    import package as packages
    from sate import improve
    given = packages.read(place)
    prompts = {a["name"]: (a.get("act") or {}).get("prompt") for a in given["agents"]}
    for sid, source in hurm.memory.sources.items():
        if source["form"] != "definitions":
            continue
        items = prompts if source.get("from") == "agents" else source.get("items") or {}
        for name in hurm.memory.names(sid):
            text = hurm.memory.read(sid, name)
            if name not in items or as_text(items[name]) != text:
                improve.write_into_package(place, hurm.memory.sources, sid, name, text)
    added = sorted((hurm.runtime.dir / "cases").glob("*.json"))
    if added:
        cases = [{k: v for k, v in json.loads(p.read_text()).items() if k != "replies"} for p in added]
        path = place / "cases.yaml"
        path.write_text(path.read_text().rstrip("\n") + "\n\n" +
                        yaml.safe_dump(cases, allow_unicode=True, sort_keys=False, width=100))


def baseline(hurm) -> dict:
    """What a tree is made from and checked against: the files of every package of the system as
    they are on disk now, the version of every definition, and the cases there are (a case that
    joined the set since is one the tree was never run on)."""
    home = Path(hurm.tooluse.home).resolve()
    disk = {}
    for folder, theirs in units(hurm):
        rel = os.path.relpath(folder, home)
        disk[rel] = of(files(folder)) if folder.is_dir() else None
    versions = {os.path.relpath(folder, home): {sid: theirs.memory.versions(sid) for sid, s in sorted(theirs.memory.sources.items())
                                               if s["form"] == "definitions"} for folder, theirs in units(hurm)}
    return {"packages": disk, "versions": versions, "cases": sorted(hurm.runtime.case_ids())}


def world(at) -> Path:
    """The folder a builder works on: the tree without the oracles and the cases of any package in
    it, so that what judges a package is neither changed nor read by what builds for it."""
    at = Path(at)
    shown = at / "world" / "tree"
    shutil.copytree(at / "tree", shown, ignore=lambda folder, names: [
        n for n in names if n in KEPT_BACK and (Path(folder) / "system.yaml").is_file()])
    return at / "world"


# -- what the builder changed

def changes(at) -> dict:
    """The paths under tree/ that the builder's copy holds differently: {path: "added" | "changed"
    | "removed"}. The oracles and the cases were never in its copy: their absence there is no
    removal, and one it wrote there itself is a change."""
    at = Path(at)
    before, after = json.loads((at / "manifest.json").read_text())["files"], files(at / "world" / "tree")
    hidden = {p for p in before if _kept_back(at / "tree", p)}
    found = {p: "added" if p not in before else "changed" for p in sorted(after) if after[p] != before.get(p)}
    found.update({p: "removed" for p in sorted(before) if p not in after and p not in hidden})
    return found


def _oracle(root: Path, path: str) -> bool:
    """Whether PATH lies in the oracles/ folder of a package of the tree at ROOT."""
    parts = Path(path).parts
    return any(part == ORACLES and (root.joinpath(*parts[:i]) / "system.yaml").is_file() for i, part in enumerate(parts))


def _kept_back(root: Path, path: str) -> bool:
    """Whether PATH is one a builder's copy never held: an oracle, or the cases of a package."""
    parts = Path(path).parts
    return _oracle(root, path) or (parts[-1] == CASES and (root.joinpath(*parts[:-1]) / "system.yaml").is_file())


def fence(at, changed: dict, agent=None) -> list:
    """Why CHANGED holds something that is a human's to change. Empty: a builder may make all of
    it. Each line names the path and what it is. AGENT is the agent whose run failed: its file is
    the only agent's file a builder changes, and not if it is an evaluator, whose prompt and
    tools are part of what judges."""
    import package as packages
    at = Path(at)
    said = []
    for path, how in changed.items():
        parts = Path(path).parts
        if parts[0] != TARGET or len(parts) < 2:
            said.append(f"{path}: another package than the one the change is for")
        elif parts[1] == ORACLES:
            said.append(f"{path}: an oracle")
        elif len(parts) == 2 and parts[1] in HUMANS:
            said.append(f"{path}: {parts[1]} is not a builder's to change")
        elif parts[1] == "agents" and how != "changed":
            said.append(f"{path}: an agent is not added or taken away by a builder")
    if said:
        return said
    laid = _lay(at, changed, at / "fenced")          # read as it would be in force: the builder's copy holds no cases
    try:
        before, after = packages.read(at / "tree" / TARGET), packages.read(laid / "tree" / TARGET)
    except (PackageError, OSError, ValueError, yaml.YAMLError):
        return []                                    # not a package any more: found, and said, when it is loaded
    finally:
        shutil.rmtree(laid, ignore_errors=True)
    try:
        said += _memory(before, after) + _agents(before, after, agent) + _tools(before, after, changed, agent)
    except (TypeError, KeyError, AttributeError):    # a shape no package has: found when it is loaded
        return []
    return said


def _memory(before: dict, after: dict) -> list:
    protected = set(before["hurm"]["human"].get("protected") or [])
    was, now = before["hurm"]["memory"], after["hurm"]["memory"]
    bare = lambda memory: [{k: v for k, v in s.items() if k != "items"} for s in memory["sources"]]      # noqa: E731
    said = []
    if {k: v for k, v in was.items() if k != "sources"} != {k: v for k, v in now.items() if k != "sources"} \
            or bare(was) != bare(now):
        said.append("memory.yaml: the sources of memory are not a builder's to change")
    held = lambda memory: {s["id"]: s.get("items") for s in memory["sources"] if s["id"] in protected}   # noqa: E731
    if held(was) != held(now):
        said.append("memory.yaml: the protected criteria")
    return said


def _agents(before: dict, after: dict, agent=None) -> list:
    said, now = [], {a["name"]: a for a in after["agents"]}
    fresh = ({t["name"] for t in after["hurm"]["tooluse"]["tools"]}            # the tools this change brings
             - {t["name"] for t in before["hurm"]["tooluse"]["tools"]})
    for was in before["agents"]:
        name, a = was["name"], now.get(was["name"]) or {}
        rest = lambda spec, part, free: {k: v for k, v in (spec.get(part) or {}).items() if k not in free}   # noqa: E731
        if was != a and name != agent:
            said.append(f"agents/{name}.yaml: an agent other than the one whose run failed")
        elif was != a and was.get("role") == "evaluator":
            said.append(f"agents/{name}.yaml: an evaluator, whose prompt and tools are part of what judges")
        elif {k: v for k, v in was.items() if k not in ("recreate", "act")} != {k: v for k, v in a.items() if k not in ("recreate", "act")}:
            said.append(f"agents/{name}.yaml: an agent's role, criteria and improvement loop")
        elif rest(was, "recreate", ("tools",)) != rest(a, "recreate", ("tools",)):
            said.append(f"agents/{name}.yaml: what an agent reads, writes and runs on")
        elif rest(was, "act", ("prompt",)) != rest(a, "act", ("prompt",)):
            said.append(f"agents/{name}.yaml: how an agent acts, beyond its prompt")
        elif set((was.get("recreate") or {}).get("tools") or []) - set((a.get("recreate") or {}).get("tools") or []):
            said.append(f"agents/{name}.yaml: a tool taken off an agent's list")
        elif set((a.get("recreate") or {}).get("tools") or []) - set((was.get("recreate") or {}).get("tools") or []) - fresh:
            said.append(f"agents/{name}.yaml: a tool the package already had, given to an agent that did not have it")
    return said


def _tools(before: dict, after: dict, changed=(), agent=None) -> list:
    was, now = before["hurm"]["tooluse"], after["hurm"]["tooluse"]
    others = {t for a in before["agents"] if a["name"] != agent for t in (a.get("recreate") or {}).get("tools") or []}
    if {k: v for k, v in was.items() if k != "tools"} != {k: v for k, v in now.items() if k != "tools"}:
        return ["tooluse.yaml: more than its list of tools"]
    mine = lambda t: t.get("kind") == "script" and _under_tools(t.get("script"))                          # noqa: E731
    old, new, said = {t["name"]: t for t in was["tools"]}, {t["name"]: t for t in now["tools"]}, []
    for name, tool in old.items():
        if name not in new:
            said.append(f"tooluse.yaml: the tool {name} taken away")
        elif new[name] != tool and not (mine(tool) and mine(new[name])):
            said.append(f"tooluse.yaml: the tool {name}, which is not a script under {TOOLS}/")
        elif name in others and mine(tool) and (new[name] != tool or f"{TARGET}/{tool['script']}" in changed):
            said.append(f"tooluse.yaml: the tool {name}, which an agent other than the one whose run failed has")
    said += [f"tooluse.yaml: the new tool {name}, which is not a script under {TOOLS}/"
             for name, tool in new.items() if name not in old and not mine(tool)]
    return said


def _under_tools(script) -> bool:
    """Whether SCRIPT names a file under tools/ and nowhere else: no step up, no step aside."""
    parts = str(script).split("/")
    return parts[0] == TOOLS and len(parts) >= 2 and not any(p in ("", ".", "..") for p in parts)


# -- the tree that is tried

def assemble(at, changed: dict) -> Path:
    """The candidate: the tree as it was in force, with what the builder changed laid over it. It
    is made under AT/sealed and bound; returns its folder."""
    made = _lay(at, changed, Path(at) / "sealed")
    bind(made / "tree" / TARGET)
    return made


def _lay(at, changed: dict, made: Path) -> Path:
    """The tree as it was in force, with CHANGED laid over it from the builder's copy, under MADE."""
    at = Path(at)
    shutil.rmtree(made, ignore_errors=True)
    shutil.copytree(at / "tree", made / "tree", symlinks=True)
    for path, how in changed.items():
        target = made / "tree" / path
        if how == "removed":
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(at / "world" / "tree" / path, target)
    return made


def bind(package_dir) -> list:
    """Lock every script under tools/ that a tool of the package names by the digest of what the
    file holds now. Only the digest is written; every other character of tooluse.yaml stays. A
    script under oracles/ is never bound here: its digest is the one its owner read. Returns the
    names of the tools whose digest changed.

    The digest is written where the tool's own entry has it, in quotes. A file in which that
    place cannot be told is refused (PackageError): a key written twice, of which a reader takes
    the last and a writer could take the first, or a digest that is an alias of a value written
    somewhere else, which a write would change there."""
    package_dir = Path(package_dir)
    path = package_dir / "tooluse.yaml"
    text = path.read_text()
    try:
        root = yaml.compose(text)
    except yaml.YAMLError:
        return []
    edits = []
    for tool in _tool_nodes(root):
        fields = {k.value: v for k, v in tool.value if isinstance(k, yaml.ScalarNode)}
        if len(fields) != len(tool.value):
            raise PackageError("tooluse.yaml: a tool with a key written twice, or a key that is not a word")
        script, locked = fields.get("script"), fields.get("sha256")
        if isinstance(locked, yaml.ScalarNode) and not (
                tool.start_mark.index <= locked.start_mark.index and locked.end_mark.index <= tool.end_mark.index):
            raise PackageError("tooluse.yaml: the digest of a tool is an alias of a value written somewhere else")
        if not all(isinstance(n, yaml.ScalarNode) for n in (script, locked, fields.get("name"))):
            continue
        if not _under_tools(script.value):
            continue
        file = package_dir.joinpath(*script.value.split("/"))
        if file.is_symlink() or not file.is_file():
            continue
        now = digest(file.read_bytes())
        if locked.value != now:
            edits.append((locked.start_mark.index, locked.end_mark.index, now, fields["name"].value))
    for start, end, now, _ in sorted(edits, reverse=True):
        text = text[:start] + f'"{now}"' + text[end:]
    if edits:
        path.write_text(text)
    return [name for _, _, _, name in sorted(edits)]


def _tool_nodes(root) -> list:
    if not isinstance(root, yaml.MappingNode):
        return []
    if sum(isinstance(k, yaml.ScalarNode) and k.value == "tools" for k, _ in root.value) > 1:
        raise PackageError("tooluse.yaml: `tools` is written twice")
    tools = next((v for k, v in root.value if isinstance(k, yaml.ScalarNode) and k.value == "tools"), None)
    return [n for n in tools.value if isinstance(n, yaml.MappingNode)] if isinstance(tools, yaml.SequenceNode) else []


def diff(at, changed: dict) -> str:
    """The change as a unified diff of the target package: the tree in force against the sealed one."""
    at, lines = Path(at), []
    for path in sorted(changed):
        if Path(path).parts[0] != TARGET:
            continue
        rel = Path(*Path(path).parts[1:]).as_posix()
        read = lambda p: p.read_text(errors="replace").splitlines(keepends=True) if p.is_file() else []   # noqa: E731
        lines += difflib.unified_diff(read(at / "tree" / path), read(at / "sealed" / "tree" / path), f"a/{rel}", f"b/{rel}")
    return "".join(line if line.endswith("\n") else line + "\n" for line in lines)


def write_into(package_dir, sealed_dir) -> list:
    """The adoption: make the package at PACKAGE_DIR hold what the target of the sealed tree
    holds. Returns the paths written or taken away, and reads them back."""
    package_dir, tree_dir = Path(package_dir), Path(sealed_dir) / "tree" / TARGET
    now, wanted = files(package_dir), files(tree_dir)
    touched = sorted(p for p in set(now) | set(wanted) if now.get(p) != wanted.get(p))
    for path in touched:
        target = package_dir / path
        if path not in wanted:
            target.unlink()
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".adopting")
        shutil.copyfile(tree_dir / path, tmp)
        os.replace(tmp, target)
    if files(package_dir) != wanted:
        raise PackageError("the package does not read back as the tree that was adopted")
    return touched


def carry_case(made, case: dict) -> str | None:
    """Write CASE, the task the tree was tried on, into the cases.yaml of the sealed target, so that
    the adoption that writes the change writes its case with it. Recorded replies stay out, as in
    any cases.yaml. Returns the path written, or None: the target holds a case of that id already."""
    path = Path(made) / "tree" / TARGET / CASES
    held = (yaml.safe_load(path.read_text()) if path.is_file() else None) or []
    if case["id"] in {c.get("id") for c in held if isinstance(c, dict)}:
        return None
    kept = {k: v for k, v in case.items() if k != "replies"}
    before = path.read_text().rstrip("\n") if path.is_file() else ""
    path.write_text((before + "\n\n" if before else "") +
                    yaml.safe_dump([kept], allow_unicode=True, sort_keys=False, width=100))
    return f"{TARGET}/{CASES}"


def brought(at, made) -> list:
    """The names of the tools the tree under MADE has and the tree it was made from has not."""
    def names(folder):
        return {t.get("name") for t in (yaml.safe_load((folder / TARGET / "tooluse.yaml").read_text()) or {}).get("tools") or []
                if isinstance(t, dict)}
    return sorted(names(Path(made) / "tree") - names(Path(at) / "tree"))
