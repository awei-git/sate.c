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
            tree/                the same, with every `oracles/` folder and every cases.yaml left out
            error.json           the error: the task, what failed, what the run did
        state/                   the builder's own state for this one job

What the builder leaves in `world/tree` is compared with `tree/`. Five things are then done, in
this order, none of which asks anyone:

    fence     a builder writes scripts under `tools/`, the list of tools, and the file of the one
              agent whose run failed: its list of tools and its prompt if the source is unprotected.
              An evaluator's file is a human's, as are oracles, human.yaml, the cases, the budget,
              the shape of the system, memory.yaml, an agent's role, criteria or authority, any
              other agent, a tool that is not a script under `tools/`, a script another agent has
              or a check is made with, another package of the tree. A change set that does not
              read as a package cannot be shown to stay inside this, and is a human's too. One
              such change and nothing of the change set is tried; the human is told.
    bind      every script under `tools/` that a tool names is locked by the digest of what the
              file holds. The builder does not say what its tool's digest is; the file does. A
              file in which the place of a digest cannot be told (an alias, a key or `tools`
              written twice, keys taken from another entry, a block of lines) is refused.
    load      the tree is read and checked as any package is. One that is refused is not tried.
    try       the regression set, and the task that failed, tried again: each in a system built
              from the tree with an empty state. The task must pass now, with a call that went
              well to a tool the change brings, and no case may be lost. It is then tried once
              more with each of those tools emptied (its call is answered with nothing, and as
              one that went well, whatever the tool is written in): a task that passes so too
              did not pass by what the tool said, and nothing is gained.
    seal      the task that failed is written into the tree's cases.yaml, if no case there has
              its id, so the change and its case are adopted in one write. The tree that passed
              is kept with its diff under `<state>/promoted/<id>/`, and its digest is what a
              human is asked about.

Adoption is the human's step. An approval writes the files of the sealed tree that differ into the
package, and reads them back. The diff the human is asked about is made of the same files: the
package on disk against the sealed target, so that a definition or a case that only the state held
until now, and that the tree carries, is shown as what it is, a file the adoption writes; the next build of the system reads the package. It is given only on
the tree that was sealed and only while the package, and each case of the system by what it holds,
is still what the tree was made from.
"""
from __future__ import annotations

import contextlib
import difflib
import fcntl
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

import yaml

from hurm.memory import as_text
from hurm.tooluse import ORACLES, TOOLS
from records import PackageError

SOURCE = "package"              # what a proposal that is a tree names as its source
TARGET = "target"               # where in a tree the package the change is for lies
NOT_ITS_OWN = {".git", "__pycache__"}        # found in a folder, and no part of the package there
CASES = "cases.yaml"            # the tasks a package is checked on, and what is expected of each
UNREAD = (PackageError, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, yaml.YAMLError)
"""What reading files a builder left may raise. They are read as what they are, somebody else's
text: whatever goes wrong there ends the try, and never the run."""
KEPT_BACK = (ORACLES, CASES)    # what judges a package: in no copy a builder is given
SKIP = shutil.ignore_patterns(*NOT_ITS_OWN)
COPIES = 2                      # tries at a copy of the package that is the one its baseline was taken from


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
            found += [unit for unit in units(tool.unit.hurm)      # once, whatever the number of tools that reach it
                      if not any(unit[1] is known for _, known in found)]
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
    for _ in range(COPIES):                          # what the tree is checked against is taken first, and the copy
        made_from = baseline(hurm)                   # is held to it: a file a person changed meanwhile is not
        shutil.rmtree(at, ignore_errors=True)        # written back as it was by an adoption of the tree
        root.mkdir(parents=True)
        inside = Path(os.path.realpath(root))
        placed, origins = [], []
        for folder, theirs in units(hurm):
            place = Path(os.path.normpath(inside / TARGET / os.path.relpath(folder, home)))
            if inside not in place.parents:
                raise PackageError(f"{folder.name}: a package of the tree lies above the one the change is for")
            if not place.exists():
                shutil.copytree(folder, place, ignore=SKIP, symlinks=True)
            origins.append((place, folder))
            placed.append((place, theirs))
        if all(of(files(place)) == made_from["packages"][os.path.relpath(folder, home)] for place, folder in origins):
            break
    else:
        raise PackageError("the package changed while it was copied: the copy is not what it is checked against")
    for place, theirs in placed:                     # once every package is where the others say it is
        _in_force(place, theirs)
    for place, origin in origins:                    # a child no tool reaches runs nowhere, and is still a folder the
        _named(place, origin, inside)                # package names: without it the copy is no package
    manifest = {"target": TARGET, "files": files(root), "baseline": made_from}
    (at / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    return manifest


def _named(place: Path, origin: Path, inside: Path, seen=None):
    """Copy under INSIDE each child folder the package at PLACE names (`systems`) and the tree
    does not hold yet, from beside ORIGIN, the folder PLACE was copied from; and theirs in turn,
    also where a child came with the folder above it."""
    seen = set() if seen is None else seen
    if place in seen:
        return
    seen.add(place)
    try:
        named = yaml.safe_load((place / "system.yaml").read_text())
    except (OSError, ValueError, yaml.YAMLError):
        return                                       # not a package: the load says so, with the file's name
    named = named.get("systems") if isinstance(named, dict) else None
    for folder in named.values() if isinstance(named, dict) else ():
        there, here = Path(os.path.normpath(origin / str(folder))), Path(os.path.normpath(place / str(folder)))
        if inside not in here.parents:
            raise PackageError(f"{there.name}: a package of the tree lies above the one the change is for")
        if there.is_dir():
            if not here.exists():
                shutil.copytree(there, here, ignore=SKIP, symlinks=True)
            _named(here, there, inside, seen)


def _in_force(place: Path, hurm):
    """Write into the copy at PLACE what the system holds and its package does not: a definition
    adopted since, a case adopted since. A definition edited on disk since it was last read and
    a case whose id the package already holds are carried as the package has them now."""
    import package as packages
    from sate import improve
    given = packages.read(place)
    prompts = {a["name"]: (a.get("act") or {}).get("prompt") for a in given["agents"]}
    sources = {s["id"]: s for s in given["hurm"]["memory"]["sources"]}
    protected = given["hurm"]["human"]["protected"]
    for sid, source in hurm.memory.sources.items():
        if source["form"] != "definitions" or sid in protected:
            continue
        items = prompts if source.get("from") == "agents" else sources.get(sid, {}).get("items") or {}
        for name in hurm.memory.names(sid):
            text = hurm.memory.read(sid, name)
            if name not in items:                    # adopted under a name the package never had
                improve.write_into_package(place, hurm.memory.sources, sid, name, text)
                continue
            on_disk = as_text(items[name])
            if on_disk == text:
                continue
            last = max((v["version"] for v in hurm.memory.history(sid, name) if v["by"] == "package"),
                       key=lambda version: int(version[1:]), default=None)
            if last is not None and on_disk == hurm.memory.read(sid, name, last):
                improve.write_into_package(place, hurm.memory.sources, sid, name, text)
    path = place / "cases.yaml"
    held = {c.get("id") for c in yaml.safe_load(path.read_text()) or [] if isinstance(c, dict)}
    cases = [{k: v for k, v in json.loads(p.read_text()).items() if k != "replies"}
             for p in sorted((hurm.runtime.dir / "cases").glob("*.json")) if p.stem not in held]
    if cases:
        path.write_text(path.read_text().rstrip("\n") + "\n\n" +
                        yaml.safe_dump(cases, allow_unicode=True, sort_keys=False, width=100))


def baseline(hurm) -> dict:
    """What a tree is made from and checked against: the files of every package of the system as
    they are on disk now, the version of every definition, and the cases of each by what they
    hold (a case that joined the set or changed since is one the tree was never run on)."""
    home = Path(hurm.tooluse.home).resolve()
    disk = {}
    for folder, theirs in units(hurm):
        rel = os.path.relpath(folder, home)
        disk[rel] = of(files(folder)) if folder.is_dir() else None
    versions = {os.path.relpath(folder, home): {sid: theirs.memory.versions(sid) for sid, s in sorted(theirs.memory.sources.items())
                                               if s["form"] == "definitions"} for folder, theirs in units(hurm)}
    cases = {os.path.relpath(folder, home): _cases(theirs.runtime) for folder, theirs in units(hurm)}
    return {"packages": disk, "versions": versions, "cases": cases}


def _cases(runtime) -> dict:
    """Every case of one system, the package's and those added since, by what it holds."""
    held = {c["id"]: c for c in runtime.package_cases}
    for path in sorted((runtime.dir / "cases").glob("*.json")):
        held[path.stem] = json.loads(path.read_text())
    return {name: digest(json.dumps(c, sort_keys=True, ensure_ascii=False, default=str).encode()) for name, c in sorted(held.items())}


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
        elif parts[1] == "agents" and how != "changed":
            said.append(f"{path}: an agent is not added or taken away by a builder")
        elif not (parts[1] == TOOLS and len(parts) >= 3 or parts[1:] == ("tooluse.yaml",)
                  or parts[1] == "agents" and len(parts) == 3):
            said.append(f"{path}: not a script under {TOOLS}/, the list of tools or an agent's file "   # an oracle,
                        "(an oracle, the cases, the budget, memory and what the human holds are a human's)")   # human.yaml...
        elif any((at / "tree").joinpath(*parts[:i], "system.yaml").is_file() for i in range(2, len(parts))):
            said.append(f"{path}: a package inside the one the change is for")
    if said:
        return said
    try:                                             # read as it would be in force: the builder's copy holds no cases
        laid = _lay(at, changed, at / "fenced")
        before, after = packages.read(at / "tree" / TARGET), packages.read(laid / "tree" / TARGET)
        protected = before["hurm"]["human"]["protected"]
        prompts_protected = any(s.get("from") == "agents" and s["id"] in protected
                                for s in before["hurm"]["memory"]["sources"])
        return _agents(before, after, agent, prompts_protected) + _tools(before, after, changed, agent)
    except UNREAD as problem:                        # a file where a folder is due, text that is none, a shape no package has
        return [f"{TARGET}: with the change it does not read as a package ({type(problem).__name__}), "
                "so what the change reaches cannot be told"]
    finally:
        shutil.rmtree(at / "fenced", ignore_errors=True)


def _agents(before: dict, after: dict, agent=None, prompts_protected=False) -> list:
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
        elif prompts_protected and (was.get("act") or {}).get("prompt") != (a.get("act") or {}).get("prompt"):
            said.append(f"agents/{name}.yaml: the agent's prompt is protected")
        elif rest(was, "act", ("prompt",)) != rest(a, "act", ("prompt",)):
            said.append(f"agents/{name}.yaml: how an agent acts, beyond its prompt")
        elif set((was.get("recreate") or {}).get("tools") or []) - set((a.get("recreate") or {}).get("tools") or []):
            said.append(f"agents/{name}.yaml: a tool taken off an agent's list")
        elif set((a.get("recreate") or {}).get("tools") or []) - set((was.get("recreate") or {}).get("tools") or []) - fresh:
            said.append(f"agents/{name}.yaml: a tool the package already had, given to an agent that did not have it")
    return said


def _tools(before: dict, after: dict, changed=None, agent=None) -> list:
    changed = changed or {}
    was, now = before["hurm"]["tooluse"], after["hurm"]["tooluse"]
    others = {t for a in before["agents"] if a["name"] != agent or a.get("role") == "evaluator"
              for t in (a.get("recreate") or {}).get("tools") or []}
    others |= {c.get("tool") for a in before["agents"] for c in (a.get("evaluate") or {}).get("criteria") or []
               if isinstance(c, dict)}               # a tool a check is made with is nobody's to build again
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
            said.append(f"tooluse.yaml: the tool {name}, which an agent other than the one whose run failed has, "
                        "or a check is made with")
    for name, tool in new.items():
        if name in old:
            continue
        if not mine(tool):
            said.append(f"tooluse.yaml: the new tool {name}, which is not a script under {TOOLS}/")
        elif tool["script"] in {t.get("script") for t in old.values()}:   # one script, one tool: a second name for a
            said.append(f"tooluse.yaml: the new tool {name}, which runs the script of a tool that was there")   # tool an agent was not given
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
    for path, how in changed.items():                # what goes, first: a folder may come where a file was
        if how == "removed":
            (made / "tree" / path).unlink()
            _prune(made / "tree", (made / "tree" / path).parent)
    for path, how in changed.items():
        if how != "removed":
            target = made / "tree" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(at / "world" / "tree" / path, target)
    return made


def _prune(root: Path, folder: Path):
    """Take away FOLDER and the folders above it under ROOT that hold nothing any more."""
    while folder != root and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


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
        if any(k.tag == "tag:yaml.org,2002:merge" for k, _ in tool.value):
            raise PackageError("tooluse.yaml: a tool that takes its keys from another entry (<<)")
        script, locked = fields.get("script"), fields.get("sha256")
        if isinstance(locked, yaml.ScalarNode) and not (
                tool.start_mark.index <= locked.start_mark.index and locked.end_mark.index <= tool.end_mark.index):
            raise PackageError("tooluse.yaml: the digest of a tool is an alias of a value written somewhere else")
        if isinstance(locked, yaml.ScalarNode) and locked.style in ("|", ">"):
            raise PackageError("tooluse.yaml: the digest of a tool is written as a block of lines")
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
    for tool in (yaml.safe_load(text) or {}).get("tools") or []:     # what the loader reads, not what was written:
        if isinstance(tool, dict) and _under_tools(tool.get("script")):   # a list of tools that comes from somewhere
            file = package_dir.joinpath(*str(tool["script"]).split("/"))   # else in the file was not found above
            if file.is_file() and not file.is_symlink() and tool.get("sha256") != digest(file.read_bytes()):
                raise PackageError(f"tooluse.yaml: the digest of {tool.get('name')} cannot be written where it is read from")
    return [name for _, _, _, name in sorted(edits)]


def _tool_nodes(root) -> list:
    if not isinstance(root, yaml.MappingNode):
        return []
    if sum(isinstance(k, yaml.ScalarNode) and k.value == "tools" for k, _ in root.value) > 1:
        raise PackageError("tooluse.yaml: `tools` is written twice")
    tools = next((v for k, v in root.value if isinstance(k, yaml.ScalarNode) and k.value == "tools"), None)
    return [n for n in tools.value if isinstance(n, yaml.MappingNode)] if isinstance(tools, yaml.SequenceNode) else []


def written(package_dir, sealed_dir) -> list:
    """The paths an adoption of the sealed tree writes into, or takes away from, the package at
    PACKAGE_DIR: every file the package holds differently from the tree's target. The diff a human
    is shown and the write that follows an approval are both made of these, and of nothing else."""
    return _differ(files(package_dir), files(Path(sealed_dir) / "tree" / TARGET))


def _differ(now: dict, wanted: dict) -> list:
    return sorted(p for p in set(now) | set(wanted) if now.get(p) != wanted.get(p))


def diff(package_dir, sealed_dir) -> str:
    """The change as a unified diff of the package as it is on disk against the target of the
    sealed tree: every file an adoption would write. The tree in force is not the start of it, for
    what memory holds and the package does not (a definition adopted since, a case added since) is
    written with the change, and so is shown with it."""
    package_dir, tree_dir, lines = Path(package_dir), Path(sealed_dir) / "tree" / TARGET, []
    read = lambda p: p.read_text(errors="replace").splitlines(keepends=True) if p.is_file() else []   # noqa: E731
    for rel in written(package_dir, sealed_dir):
        lines += difflib.unified_diff(read(package_dir / rel), read(tree_dir / rel), f"a/{rel}", f"b/{rel}")
    return "".join(line if line.endswith("\n") else line + "\n" for line in lines)


class Moved(PackageError):
    """The package is not, or is no longer, the one the tree was made from: nothing was written."""


def write_into(package_dir, sealed_dir, made_from=None, still=None) -> list:
    """The adoption: make the package at PACKAGE_DIR hold what the target of the sealed tree
    holds. Returns the paths written or taken away, and reads them back.

    One adoption writes a package at a time: the write is made under a lock that is the
    package's. MADE_FROM, the digest of the package the tree was made from (or, by their paths
    from it, of every package of the tree: the one the change is for, ".", and each under it),
    and STILL, a check of the caller's, are held under that lock, after which nobody else
    writes: what moved between an approval and its write is not written over (`Moved`). A write
    that fails part way is taken back, file by file, and the package is as it was."""
    package_dir, tree_dir = Path(package_dir), Path(sealed_dir) / "tree" / TARGET
    lock = Path(tempfile.gettempdir()) / f"satec-adopting-{digest(str(package_dir.resolve()).encode())[:24]}.lock"
    with open(lock, "w") as held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Moved("another adoption is writing this package") from None
        now, wanted = files(package_dir), files(tree_dir)
        if made_from is not None and of(now) != (made_from.get(".") if isinstance(made_from, dict) else made_from):
            raise Moved("the package is not the one the tree was made from")
        for rel, was_made in sorted(made_from.items() if isinstance(made_from, dict) else ()):
            folder = Path(os.path.normpath(package_dir / rel))
            if rel != "." and (of(files(folder)) if folder.is_dir() else None) != was_made:
                raise Moved(f"{rel}: a package of the tree is not the one the tree was made from")
        if still is not None and not still():
            raise Moved("the package or its cases changed since the tree was made")
        touched = _differ(now, wanted)
        was = {path: ((package_dir / path).read_bytes(), (package_dir / path).stat().st_mode & 0o7777)
               for path in touched if path in now}
        half = []                                    # every file of ours on its way in: no name of the package's is taken
        try:
            for path in touched:                     # what goes, first: a folder may come where a file was
                if path not in wanted:
                    (package_dir / path).unlink()
                    _prune(package_dir, (package_dir / path).parent)
            for path in touched:
                if path in wanted:
                    target = package_dir / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    handle, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".adopting")
                    half.append(Path(tmp))
                    os.close(handle)
                    shutil.copyfile(tree_dir / path, tmp)
                    os.chmod(tmp, was[path][1] if path in was else (tree_dir / path).stat().st_mode & 0o7777)
                    os.replace(tmp, target)          # a file that was there keeps its mode; a new one has the tree's
            if files(package_dir) != wanted:
                raise PackageError("the package does not read back as the tree that was adopted")
        except BaseException as failure:              # all of it or none of it
            left = _take_back(package_dir, touched, was, half)
            if left:                                  # said, not hidden: these are not as they were
                raise PackageError(f"the adoption failed ({type(failure).__name__}) and could not be taken back whole; "
                                   f"not as they were: {', '.join(left)}") from failure
            raise
        return touched


def _take_back(package_dir: Path, touched: list, was: dict, half=()) -> list:
    """Put PACKAGE_DIR back as it was before a write that did not go through. Every file is tried,
    whatever happens to the one before it; returns the paths that could not be put back."""
    left = []
    for tmp in half:
        try:
            Path(tmp).unlink(missing_ok=True)
        except OSError:
            left.append(Path(tmp).relative_to(package_dir).as_posix())
    for path in sorted(touched, key=lambda p: p in was):      # what was added goes first: a file may come back where
        target = package_dir / path                           # a folder was made
        try:
            if path in was:
                if _as_it_was(target, was[path]):
                    continue                          # never reached
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                target.parent.mkdir(parents=True, exist_ok=True)
                _put(target, *was[path])
            else:
                target.unlink(missing_ok=True)
                _prune(package_dir, target.parent)
        except OSError:
            left.append(path)
    return left


def _as_it_was(target: Path, was: tuple) -> bool:
    """Whether TARGET holds what it held. A file that cannot be read is not known to: it is put back."""
    try:
        return target.is_file() and not target.is_symlink() and (target.read_bytes(), target.stat().st_mode & 0o7777) == was
    except OSError:
        return False


def _put(target: Path, data: bytes, mode: int):
    """TARGET holds DATA with MODE, in one step: what stands there is not written through (it may
    not be writable) and is not removed first (if this fails, it is still there)."""
    handle, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".adopting")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):           # the failure that is told is the first one
            Path(tmp).unlink(missing_ok=True)
        raise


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
    """The names of the tools the change brings: those the tree under MADE has and the tree it was
    made from has not, and those it has differently, by their entry or by what their script holds
    (the digest in the entry is the script's)."""
    def tools(folder):
        return {t.get("name"): t for t in (yaml.safe_load((folder / TARGET / "tooluse.yaml").read_text()) or {}).get("tools") or []
                if isinstance(t, dict)}
    was, now = tools(Path(at) / "tree"), tools(Path(made) / "tree")
    return sorted(name for name, tool in now.items() if was.get(name) != tool)
