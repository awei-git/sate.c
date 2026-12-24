#!/usr/bin/env python3
"""Whether the tool a builder wrote keeps its contract: its entry, and what it prints on files the builder
is never shown. A problem is reported by the id of its case and its kind, never by what was expected.
round2.py puts the entry and the hidden tests of one kind of tool in the line below.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml

ENTRY, TESTS = {}, []


def listed(path):
    try:
        *earlier, entry = yaml.safe_load(path.read_text())["tools"]
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError):
        return "tooluse.yaml is not a list of tools"
    if entry != ENTRY or any(t.get("name") == ENTRY["name"] or t.get("script") == ENTRY["script"] for t in earlier):
        return "the last entry of tooluse.yaml is not the one in the contract"
    return None


def wrong(tool, test):
    with tempfile.TemporaryDirectory(prefix="tool-contract-") as tmp:
        for name, text in test["files"].items():
            (Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / name).write_bytes(text.encode())
        try:
            done = subprocess.run(["python3", str(tool), *test["args"]], cwd=tmp, capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=ENTRY["timeout_s"])
        except subprocess.TimeoutExpired:
            return "timed out"
    if done.returncode != (2 if "error" in test["prints"] else 0):
        return "incorrect exit code"
    try:
        out = json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        return "what it prints is not one JSON object"
    if not isinstance(out, dict) or set(out) != set(test["prints"]):
        return "incorrect keys"
    return next((f"incorrect {key}" for key, value in test["prints"].items()
                 if type(out[key]) is not type(value) or out[key] != value), None)


def check(tool):
    return [f"{test['id']}: {issue}" for test in TESTS if (issue := wrong(tool.resolve(), test))]


def main():
    try:
        package = Path(json.load(sys.stdin)["payload"]["package"])
        inside = not package.is_absolute() and package.resolve().is_relative_to(Path.cwd())
    except (ValueError, OSError, KeyError, TypeError):
        inside = False
    if not inside:
        problems = ["the task names no package in its world"]
    elif not TESTS:
        problems = ["there are no tests in this file"]
    elif not (package / ENTRY["script"]).is_file() or (package / ENTRY["script"]).is_symlink():
        problems = ["the package has no tool at the path in the contract"]
    else:
        issue = listed(package / "tooluse.yaml")
        problems = [issue] if issue else check(package / ENTRY["script"])
    print(json.dumps({"holds": not problems, "problems": problems}))
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
