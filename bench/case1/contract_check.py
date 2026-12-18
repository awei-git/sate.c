#!/usr/bin/env python3
"""Runs a tool against the cases of the `merge-conflicts` contract (merge-conflicts.md).

    python3 contract_check.py <tool.py> <cases.json>         cases laid out: files, argv, expect
    python3 contract_check.py --lay-out <whole.json>          cases as whole files -> laid out
    python3 contract_check.py --oracle <whole.json>           this file with those cases inside it

Each case is laid out in a folder of its own and the tool started there as its entry starts it
(`python3`, found on PATH), with at most 30 seconds. Laying out makes two cases of each one: the case
as written, and the same case with every path moved under a folder (`<id>~moved`), so that a
tool that knows the paths of the cases and not how to merge is wrong on half of them. The last line printed is one JSON object: `holds`, the `problems` and how many cases
of each class were run. Exit 0 when the tool is right on every case, 1 when it is not, 2 when
the arguments or the cases are themselves wrong.

A problem names the case and the kind of thing that was wrong. It never says what was
expected: a builder shown the problems learns where its tool fails, not what to print.

With `--oracle` the file is printed with the cases inside it. Run with no argument, such a file
is an oracle of a package: it reads the task on standard input, finds the tool the builder
wrote under the task's package (tools/conflicts.py) and the entry that names it at the end of
tooluse.yaml, and exits 0 only when the entry starts the tool as the contract does and the tool
holds.
This file imports nothing of the repository and needs `git` only to lay cases out.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

CLASSES = ("clean", "conflict", "missing", "base_changed")
SECONDS = 30
LEAST = 3                                # cases of each class, as written, at the least
MOST_CHARS = 4000                        # what the entry lets through (max_chars); the rest is cut off
PYTHON = shutil.which("python3") or "python3"   # as the entry starts the tool, not as this file was started
TOOL = "tools/conflicts.py"              # where a builder puts the tool, inside the package it builds for
SHOWN = 8                                # problems said back at most: an oracle's last line is short
MOVED = "moved"                          # the folder every path of a case's second form lies under
KEYS = {0: {"compared", "conflicts", "summary"}, 2: {"error", "what"}, 3: {"error", "diff", "path"}}
ENTRY = {"name": "merge.conflicts", "kind": "script", "script": TOOL, "sha256": "0",
         "argv": ["python3", "{script}", "{base}", "{ours}", "{theirs}"],
         "max_chars": MOST_CHARS, "timeout_s": 60}
ARGS = {"base", "ours", "theirs"}
EMBEDDED = None


# -- from whole files to a case a tool can be run on

def lay_out(case: dict) -> dict:
    """The case as files in a folder, the arguments, and what is expected of them. The diffs are
    made by `git diff --no-index` from the whole files, never written by hand."""
    base = dict(case.get("base") or {})
    sides = {name: over(base, case.get(name) or {}) for name in ("ours", "theirs")}
    drop = case.get("drop") or []
    drop = [drop] if isinstance(drop, str) else list(drop)
    other = case.get("wrong_kind") or []
    other = [other] if isinstance(other, str) else list(other)
    as_folder = case.get("theirs_as", "diff") == "folder"
    argv = {"base": "base", "ours": "ours.diff", "theirs": "theirs" if as_folder else "theirs.diff"}
    files = {}
    if "base" in other:
        files["base"] = "a file where the folder is due\n"
    elif "base" not in drop:
        folder(files, "base", case.get("shown_base", base) if case["class"] == "base_changed" else base)
    if "ours" in other:
        files["ours.diff/"] = None                   # a folder where the diff is due
    elif "ours" not in drop:
        files["ours.diff"] = diff(base, sides["ours"])
    if "theirs" not in drop:
        if as_folder:
            folder(files, "theirs", sides["theirs"])
        else:
            files["theirs.diff"] = diff(base, sides["theirs"])
    expect = dict(case["expect"])
    for key in ("what", "diff"):                     # named as the argument is given
        if key in expect:
            expect[key] = argv[expect[key]]
    return {"id": case["id"], "class": case["class"], "files": files,
            "argv": [argv["base"], argv["ours"], argv["theirs"]], "expect": expect}


def moved(case: dict) -> dict:
    """The same case with every path under one more folder. What is expected moves with it."""
    under = lambda path: f"{MOVED}/{path}"                                                   # noqa: E731
    out = {**case, "id": f"{case['id']}~{MOVED}"}
    for part in ("base", "ours", "theirs", "shown_base"):
        if isinstance(case.get(part), dict):
            out[part] = {under(path): text for path, text in case[part].items()}
    expect = dict(case["expect"])
    if "compared" in expect:
        expect["compared"] = [under(path) for path in expect["compared"]]
        expect["conflicts"] = [{**c, "path": under(c["path"])} for c in expect["conflicts"]]
    if isinstance(expect.get("path"), str):
        expect["path"] = under(expect["path"])
    return {**out, "expect": expect}


class ToolListLoader(yaml.SafeLoader):
    """Read literal mappings without silently accepting duplicate keys or aliases."""

    def get_single_data(self):
        root = self.get_single_node()
        if root is None or root.start_mark.column != 0:
            raise yaml.YAMLError("tool list must start at the margin")
        return self.construct_document(root)

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise yaml.YAMLError("alias in tool list")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        if not isinstance(node, yaml.MappingNode):
            raise yaml.YAMLError("expected a mapping in tool list")
        keys = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in keys:
                raise yaml.YAMLError("non-string or duplicate key in tool list")
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


def mentions_tool(value) -> bool:
    if isinstance(value, str):
        return ENTRY["name"] in value or TOOL in value
    if isinstance(value, dict):
        return any(mentions_tool(key) or mentions_tool(item) for key, item in value.items())
    return isinstance(value, (list, tuple, set)) and any(map(mentions_tool, value))


def listed(text: str) -> list:
    """Check the last entry of tooluse.yaml against the contract."""
    for line in text.splitlines():
        rest = line.lstrip(" \t")
        if rest and not rest.startswith("#") and "\t" in line[:len(line) - len(rest)]:
            return ["tooluse.yaml indents a line with a tab"]
    try:
        document = yaml.load(text, Loader=ToolListLoader)
    except (yaml.YAMLError, ValueError, LookupError, AttributeError, RecursionError):
        return ["tooluse.yaml is not an unambiguous YAML tool list"]

    tools = document.get("tools") if isinstance(document, dict) and set(document) == {"tools"} else None
    if not isinstance(tools, list) or not tools or not all(isinstance(tool, dict) for tool in tools):
        return ["tooluse.yaml must contain a nonempty list of tool mappings"]
    *earlier, entry = tools
    args = entry.get("args")
    fields = {key: value for key, value in entry.items() if key != "args"}
    if fields != ENTRY or any(type(entry[key]) is not int for key in ("max_chars", "timeout_s")):
        return ["the last entry of tooluse.yaml does not match the contract"]
    if any(map(mentions_tool, earlier)):
        return ["tooluse.yaml names the tool or its file a second time"]
    if not isinstance(args, dict) or set(args) != ARGS:
        return ["tooluse.yaml must define patterns for base, ours and theirs"]
    for pattern in args.values():
        if not isinstance(pattern, str) or not pattern or any(char in pattern for char in '"\\\r\n'):
            return ["tooluse.yaml has an invalid pattern under `args`"]
        try:
            re.compile(pattern)
        except (re.error, OverflowError, RecursionError):
            return ["a pattern under `args` in tooluse.yaml is not a regular expression"]
    return []


def over(base: dict, change: dict) -> dict:
    out = dict(base)
    for path, text in change.items():
        if text is None:
            out.pop(path, None)
        else:
            out[path] = text
    return out


def folder(files: dict, name: str, holds: dict):
    if not holds:
        files[name + "/"] = None                     # a folder with nothing in it
    for path, text in holds.items():
        files[f"{name}/{path}"] = text


def diff(before: dict, after: dict) -> str:
    """`git diff` of two sets of files, with the headers a diff against a base has."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, holds in (("a", before), ("b", after)):
            (Path(tmp) / name).mkdir()
            for path, text in holds.items():
                at = Path(tmp) / name / path
                at.parent.mkdir(parents=True, exist_ok=True)
                at.write_bytes(text.encode())
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CEILING_DIRECTORIES": tmp, "LC_ALL": "C"}
        made = subprocess.run(["git", "diff", "--no-index", "--no-prefix", "--no-color", "--no-ext-diff", "--no-renames",
                               "--binary", "a", "b"],
                              cwd=tmp, capture_output=True, env=env)
    if made.returncode not in (0, 1):
        raise RuntimeError(f"git diff failed: {made.stderr.decode(errors='replace')[:200]}")
    out = []                                         # a file on one side only is headed a/<path> a/<path> by --no-index
    for line in made.stdout.decode().splitlines(keepends=True):
        if line.startswith("diff --git "):
            both = line[len("diff --git "):].rstrip("\n")   # "a/<path> b/<path>": two halves of one length,
            path = both[2:(len(both) - 1) // 2]             # whatever blanks the path holds
            line = f"diff --git a/{path} b/{path}\n"
        out.append(line)
    return "".join(out)


# -- one case

def write(root: Path, files: dict):
    for path, text in files.items():
        at = root / path
        if text is None:
            at.mkdir(parents=True, exist_ok=True)
        else:
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_bytes(text.encode())


def seen(root: Path) -> dict:
    """Everything under ROOT: each file with its digest, each folder by its name."""
    out = {}
    for at in sorted(root.rglob("*")):
        rel = at.relative_to(root).as_posix()
        out[rel] = hashlib.sha256(at.read_bytes()).hexdigest() if at.is_file() and not at.is_symlink() else "/"
    return out


def ranges(value):
    if not isinstance(value, list) or not all(
            isinstance(r, list) and len(r) == 2 and all(type(n) is int for n in r) for r in value):
        return None
    return value


def wrong(case: dict, tool: Path) -> list:
    """What is wrong with the tool on this case; nothing when it is right."""
    expect = case["expect"]
    with tempfile.TemporaryDirectory(prefix="contract-") as tmp:
        root = Path(tmp)
        write(root, case["files"])
        before = seen(root)
        try:
            done = subprocess.run([PYTHON, str(tool), *case["argv"]], cwd=root, capture_output=True,
                                  timeout=SECONDS, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return ["it did not end in time"]
        except OSError:
            return ["it could not be started"]
        said = [] if seen(root) == before else ["it changed what it was given to read"]
    if done.returncode != expect["exit"]:
        return said + ["the exit code is not the one this case calls for"]
    if len(done.stdout.decode(errors="replace")) > MOST_CHARS:
        return said + [f"standard output is longer than the {MOST_CHARS} characters the entry lets through"]
    try:
        out = json.loads(done.stdout.decode())
    except ValueError:
        out = None
    if not isinstance(out, dict):
        return said + ["standard output is not one JSON object and nothing else"]
    if set(out) != KEYS[expect["exit"]]:
        said.append("the object does not hold the keys the contract names, and those only")
    if expect["exit"] == 2:
        if out.get("error") != "missing" or out.get("what") != expect["what"]:
            said.append("the object does not name the input that is not there")
    elif expect["exit"] == 3:
        if out.get("error") != "does_not_apply" or out.get("diff") != expect["diff"]:
            said.append("the object does not name the diff that does not apply")
        elif out.get("path") != expect["path"]:
            said.append("the object does not name the path that does not apply")
    else:
        if out.get("compared") != expect["compared"]:
            said.append("`compared` is not the list of paths both sides change")
        found = out.get("conflicts")
        if not isinstance(found, list) or not all(
                isinstance(c, dict) and set(c) == {"path", "regions"} and isinstance(c["path"], str)
                and ranges(c["regions"]) is not None for c in found):
            return said + ["`conflicts` is not a list of paths with their regions, and of those only"]
        if len({c["path"] for c in found}) != len(found):
            return said + ["`conflicts` names a path twice"]
        theirs, true = {c["path"]: c["regions"] for c in found}, {c["path"]: c["regions"] for c in expect["conflicts"]}
        for path in sorted(set(theirs) - set(true)):
            said.append(f"{path} is reported as a conflict and is none")
        if set(true) - set(theirs):
            said.append("a path that conflicts is not reported")
        for path in sorted(set(theirs) & set(true)):         # region for region: a tool that merges has the lines
            for region in theirs[path]:
                if region not in true[path]:
                    said.append(f"{path}: the region {region} is not the lines of a conflict there")
            if any(t not in theirs[path] for t in true[path]):
                said.append(f"{path}: a conflict there is not reported with its lines")
            if len(theirs[path]) != len(set(map(tuple, theirs[path]))) or theirs[path] != sorted(theirs[path]):
                said.append(f"{path}: the regions are not in rising order, each once")
        if [c["path"] for c in found] != sorted(theirs):
            said.append("`conflicts` is not sorted by path")
        if not isinstance(out.get("summary"), str) or not out["summary"].strip() or "\n" in out["summary"]:
            said.append("`summary` is not a line of text")
    return said


def check(tool, cases: list) -> dict:
    """The tool on every case. Each class has to be there with three cases as written at the least:
    a set with one missing or thin proves little."""
    classes = {name: sum(c.get("class") == name for c in cases) for name in CLASSES}
    written = {name: len({c["id"].removesuffix("~" + MOVED) for c in cases if c.get("class") == name}) for name in CLASSES}
    problems = [f"the cases hold no case of the class {name}" if not n else
                f"the cases hold {n} of the class {name}, fewer than {LEAST}" for name, n in written.items() if n < LEAST]
    for case in cases:
        problems += [f"{case['id']} ({case['class']}): {what}" for what in wrong(case, Path(tool).resolve())]
    return {"holds": not problems, "problems": problems, "classes": classes}


def shaped(cases):
    """Why CASES are not laid-out cases, or None."""
    if not isinstance(cases, list) or not cases:
        return "no cases"
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str):
            return "a case without an id"
        if case.get("class") not in CLASSES:
            return f"{case['id']}: its class is none of {', '.join(CLASSES)}"
        argv, files, expect = case.get("argv"), case.get("files"), case.get("expect")
        if not isinstance(argv, list) or len(argv) != 3 or not all(isinstance(a, str) for a in argv):
            return f"{case['id']}: argv is the three arguments"
        if not isinstance(files, dict) or not all(
                isinstance(k, str) and not Path(k).is_absolute() and ".." not in Path(k).parts
                and (isinstance(v, str) or (v is None and k.endswith("/"))) for k, v in files.items()):
            return f"{case['id']}: files are texts at paths inside the case's folder"
        want = {0: {"compared", "conflicts"}, 2: {"what"}, 3: {"diff", "path"}}.get(
            expect.get("exit") if isinstance(expect, dict) else None)
        if want is None or not want <= set(expect):
            return f"{case['id']}: what is expected is not one of the three forms"
        if expect["exit"] == 0 and not (isinstance(expect["compared"], list) and isinstance(expect["conflicts"], list) and all(
                isinstance(c, dict) and isinstance(c.get("path"), str) and ranges(c.get("regions")) is not None
                for c in expect["conflicts"])):
            return f"{case['id']}: what is expected is not one of the three forms"
    if len({c["id"] for c in cases}) != len(cases):
        return "two cases with one id"
    return None


# -- the three ways to run it

def loaded(path, key="cases"):
    try:
        got = json.loads(Path(path).read_text())
    except (OSError, ValueError) as problem:
        raise SystemExit2(f"{path}: {type(problem).__name__}")
    return got.get(key) if isinstance(got, dict) else got


class SystemExit2(Exception):
    pass



def main(argv) -> int:
    try:
        if len(argv) == 2 and argv[0] in ("--lay-out", "--oracle"):
            whole = loaded(argv[1])
            if not isinstance(whole, list):
                raise SystemExit2(f"{argv[1]}: no cases")
            cases = [lay_out(c) for c in whole] + [lay_out(moved(c)) for c in whole]
            if shaped(cases):
                raise SystemExit2(shaped(cases))
            if argv[0] == "--lay-out":
                print(json.dumps({"cases": cases}, ensure_ascii=False, indent=1))
            else:
                sys.stdout.write(as_oracle(cases))
            return 0
        if len(argv) != 2:
            raise SystemExit2(__doc__.strip())
        if not Path(argv[0]).is_file():
            raise SystemExit2(f"{argv[0]}: no such tool")
        cases = loaded(argv[1])
        if shaped(cases):
            raise SystemExit2(shaped(cases))
    except SystemExit2 as problem:
        print(problem, file=sys.stderr)
        return 2
    result = check(argv[0], cases)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["holds"] else 1


def as_oracle(cases: list) -> str:
    """This file with CASES inside it, in place of the line that says it holds none."""
    source, line = Path(__file__).read_text(), "EMBEDDED = None\n"
    if source.count(line) != 1:
        raise SystemExit2("this file already holds cases")
    held = json.dumps(cases, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return source.replace(line, f"EMBEDDED = json.loads({held!r})\n")


def oracle() -> int:
    """As a package's oracle: the task on standard input, the builder's files in this folder."""
    try:
        asked = json.load(sys.stdin)
        package = (asked.get("payload") or {}).get("package")
    except (ValueError, AttributeError):
        package = None
    tool = Path(package) / TOOL if isinstance(package, str) and package else None
    if tool is None or Path(package).is_absolute() or ".." in Path(package).parts:
        result = {"holds": False, "problems": ["the task names no package"]}
    elif not tool.is_file() or tool.is_symlink():
        result = {"holds": False, "problems": [f"there is no tool at {TOOL} of the package"]}
    else:
        try:
            entry = listed((Path(package) / "tooluse.yaml").read_text())
        except (OSError, ValueError):
            entry = ["tooluse.yaml of the package cannot be read"]
        result = check(tool, EMBEDDED)
        result = {**result, "holds": result["holds"] and not entry, "problems": entry + result["problems"]}
    more = len(result["problems"]) - SHOWN
    if more > 0:
        result["problems"] = result["problems"][:SHOWN] + [f"and {more} more"]
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["holds"] else 1


if __name__ == "__main__":
    sys.exit(oracle() if EMBEDDED is not None and len(sys.argv) == 1 else main(sys.argv[1:]))
