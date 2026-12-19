#!/usr/bin/env python3
"""Check file-digest with <tool.py> <cases.json>, or generate its oracle with --oracle <cases.json>."""
import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

TOOL = "tools/sha256.py"
ENTRY = {"name": "file.sha256", "kind": "script", "script": TOOL, "sha256": "0",
         "argv": ["python3", "{script}", "{path}"], "max_chars": 400, "timeout_s": 30}
PATH = r"files/[A-Za-z0-9_./-]+"
# Restrict regex atoms to safe path characters and require a guard against two dots.
PATH_ATOM = r"(?:[A-Za-z0-9_/-]|\\[.-]|\[-?(?:A-Z|a-z|0-9|[A-Za-z0-9_./])+-?\])"
PATH_BODY = rf"(?:{PATH_ATOM}(?:[+*?]|\{{[0-9]+(?:,[0-9]*)?\}})?)+"
EMBEDDED = json.loads('[{"argv":["files/a.txt"],"class":"present","expect":{"bytes":11,"exit":0,"sha256":"c30a92f9ef889c07c781a7cf99f5b71415d4d1289e84473d1b9e6f01feffc62d"},"files":{"files/a.txt":"cGxhaW4gdGV4dAo="},"id":"plain-text"},{"argv":["files/b.bin"],"class":"present","expect":{"bytes":3,"exit":0,"sha256":"5240672d7b51756b829ad0ef8d9468b7a078afa2f410484fd3892dab47becb72"},"files":{"files/b.bin":"AID/"},"id":"binary"},{"argv":["files/sub/c.txt"],"class":"present","expect":{"bytes":10,"exit":0,"sha256":"6f4792b265fe72790b344fd3ef5294701d9d087bed9fce815c0f4bbad6d2ed87"},"files":{"files/sub/c.txt":"b25lDQp0d28NCg=="},"id":"crlf"},{"argv":["files/empty"],"class":"present","expect":{"bytes":0,"exit":0,"sha256":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},"files":{"files/empty":""},"id":"empty"},{"argv":["files/nope.txt"],"class":"missing","expect":{"exit":2},"files":{},"id":"absent"},{"argv":["files/subdir"],"class":"missing","expect":{"exit":2},"files":{"files/subdir/":null},"id":"directory"}]')


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


class ToolLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return unique(self.construct_pairs(node, deep=deep))


def listed(path):
    try:
        document = yaml.load(path.read_text(), Loader=ToolLoader)
        if set(document) != {"tools"}:
            return "tooluse.yaml must contain a tools list"
        *earlier, entry = document["tools"]
        args = entry.get("args")
        if ({key: value for key, value in entry.items() if key != "args"} != ENTRY
                or any(type(entry[key]) is not int for key in ("max_chars", "timeout_s"))
                or any(t.get("name") == ENTRY["name"] or t.get("script") == TOOL for t in earlier)):
            return "tooluse.yaml entry does not match the contract"
        if set(args) != {"path"}:
            return "tooluse.yaml must define only the path argument"
        pattern = args["path"]
        compiled = re.compile(pattern)
        for guard in ("(?!.*[.][.])", r"(?!.*\.\.)"):
            prefix = "^files/" + guard
            if (pattern.startswith(prefix) and pattern.endswith("$")
                    and re.fullmatch(PATH_BODY, pattern[len(prefix):-1]) and not compiled.fullmatch("files/")):
                return None
        return "tooluse.yaml path pattern is outside the permitted form"
    except (OSError, ValueError, TypeError, AttributeError, KeyError, yaml.YAMLError, re.error, OverflowError):
        return "tooluse.yaml is not a valid tool list or path pattern"


def lay_out(root, files):
    for name, data in files.items():
        if not re.fullmatch(PATH, name) or ".." in Path(name).parts:
            raise ValueError("invalid fixture path")
        path = root / name
        if name.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(base64.b64decode(data, validate=True))


def wrong(case, tool):
    argv, expect = case["argv"], case["expect"]
    with tempfile.TemporaryDirectory(prefix="digest-contract-") as tmp:
        lay_out(Path(tmp), case["files"])
        try:
            done = subprocess.run(["python3", str(tool), *argv], cwd=tmp, capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=ENTRY["timeout_s"])
        except subprocess.TimeoutExpired:
            return "tool timed out"
        except OSError:
            return "tool could not start"
    if done.returncode != expect["exit"]:
        return "incorrect exit code"
    try:
        stdout = done.stdout.decode("utf-8")
        if len(stdout) > ENTRY["max_chars"]:
            return "standard output exceeds the entry limit"
        out = json.loads(stdout, object_pairs_hook=unique)
    except ValueError:
        return "standard output is not one JSON object"
    if len(argv) != 1:
        wanted = {"error": "usage"}
    elif expect["exit"] == 2:
        wanted = {"error": "missing", "what": argv[0]}
    else:
        wanted = {"path": argv[0], "bytes": expect["bytes"], "sha256": expect["sha256"]}
    if not isinstance(out, dict) or set(out) != set(wanted):
        return "incorrect JSON object keys"
    for key, value in wanted.items():
        if type(out[key]) is not type(value) or out[key] != value:
            return f"incorrect {key}"
    return None


def check(tool, cases):
    problems = []
    for case in cases:
        if issue := wrong(case, tool.resolve()):
            problems.append(f"{case['id']}: {issue}")
    return problems


def report(problems):
    print(json.dumps({"holds": not problems, "problems": problems}))
    return int(bool(problems))


def oracle():
    try:
        package = Path(json.load(sys.stdin)["payload"]["package"])
        if package.is_absolute() or not package.resolve().is_relative_to(Path.cwd()):
            raise ValueError("invalid package path")
    except (ValueError, OSError, KeyError, TypeError):
        return report(["the task names no package in its world"])
    tool = package / TOOL
    if not tool.is_file() or not tool.resolve().is_relative_to(package.resolve()) or tool.is_symlink():
        return report(["the package has no tool at the contract path"])
    issue = listed(package / "tooluse.yaml")
    return report([issue] if issue else check(tool, EMBEDDED))


def main(argv):
    if not argv and EMBEDDED is not None:
        return oracle()
    try:
        action, fixture = argv
        cases = json.loads(Path(fixture).read_text())["cases"]
        if not isinstance(cases, list) or not cases:
            raise ValueError("no cases")
        if action == "--oracle":
            source = Path(__file__).read_text()
            held = json.dumps(cases, sort_keys=True, separators=(",", ":"))
            sys.stdout.write(source.replace("EMBEDDED = None\n", f"EMBEDDED = json.loads({held!r})\n", 1))
            return 0
        tool = Path(action)
        if not tool.is_file():
            raise ValueError("missing tool")
        return report(check(tool, cases))
    except (OSError, ValueError, KeyError, TypeError):
        print("invalid tool, case file or arguments", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
