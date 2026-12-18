"""Answer case 1 from a frozen state and its pull request diffs."""

import argparse
import ast
from difflib import SequenceMatcher
from itertools import combinations
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

HUNK = re.compile(rb"@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")
BINARY = object()


def local_path(root, *parts):
    path = root.joinpath(*parts).resolve()
    if not path.is_relative_to(root):
        raise ValueError("path leaves the frozen state")
    return path


def lines(data):
    """Split Git's byte-oriented lines while preserving the final newline status."""
    complete = data.split(b"\n")
    return [line + b"\n" for line in complete[:-1]] + ([complete[-1]] if complete[-1] else [])


def patch_path(name, prefix=b""):
    name = name.removesuffix(b"\n").removesuffix(b"\t")
    if name == b"/dev/null":
        return None
    if name.startswith(b'"'):
        try:
            name = ast.literal_eval("b" + name.decode("ascii"))
        except (SyntaxError, ValueError) as error:
            raise ValueError("invalid quoted path in pull request diff") from error
    if not isinstance(name, bytes) or not name.startswith(prefix):
        raise ValueError("invalid path in pull request diff")
    return os.fsdecode(name[len(prefix):])


def same_header_path(header):
    # These headers have the same path on each side even for an addition or removal.
    for split in re.finditer(rb' (?="b/|b/)', header):
        left = header[:split.start()]
        right = header[split.end():].removesuffix(b"\n")
        if ((left.startswith(b"a/") and right.startswith(b"b/") and left[2:] == right[2:])
                or (left.startswith(b'"a/') and right.startswith(b'"b/') and left[3:] == right[3:])):
            return patch_path(left, b"a/")
    raise ValueError("cannot read path in pull request diff header")


def apply_hunks(original, patch):
    source = lines(original)
    result = []
    cursor = 0
    at = 0
    while at < len(patch):
        match = HUNK.match(patch[at])
        if match is None:
            raise ValueError("invalid hunk header in pull request diff")
        start, count = match.groups()
        count = 1 if count is None else int(count)
        start = int(start) - (count != 0)
        if not cursor <= start <= len(source):
            raise ValueError("invalid hunk offset in pull request diff")
        result.extend(source[cursor:start])
        cursor = start
        at += 1
        while at < len(patch) and patch[at][:1] in (b" ", b"+", b"-"):
            kind, content = patch[at][:1], patch[at][1:]
            at += 1
            if at < len(patch) and patch[at].startswith(b"\\ No newline"):
                content = content.removesuffix(b"\n")
                at += 1
            if kind != b"+":
                if cursor >= len(source) or source[cursor] != content:
                    raise ValueError("pull request diff does not match its merge base")
                cursor += 1
            if kind != b"-":
                result.append(content)
        if cursor != start + count:
            raise ValueError("incorrect hunk length in pull request diff")
    result.extend(source[cursor:])
    return b"".join(result)


class State:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        data = json.loads(local_path(self.root, "state.json").read_bytes())
        self.main = data["main"]
        self.tasks = {task["issue"]: task for task in data["tasks"]}
        self.prs = {pr["number"]: pr for pr in data["prs"]}
        self.confirmed = set(data["confirmed"])
        self.files = {}

    def file(self, commit, path):
        key = (commit, path)
        if key not in self.files:
            try:
                self.files[key] = local_path(self.root, "files", commit, path).read_bytes()
            except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
                self.files[key] = None
        return self.files[key]

    def moved(self, pr):
        if pr["checked_on"] == self.main:
            return []
        return [path for path in sorted(set(pr["paths"]))
                if self.file(pr["checked_on"], path) != self.file(self.main, path)]

    def head(self, pr):
        base = pr["merge_base"]
        patch = local_path(self.root, "diffs", f'{pr["number"]}.diff').read_bytes()
        changed = {}
        removed = {}
        paths = {path: self.file(base, path) for path in pr["paths"]}
        for block in re.split(rb"(?m)^diff --git ", patch)[1:]:
            old = new = None
            renamed = False
            block_lines = lines(block)
            for index, line in enumerate(block_lines[1:], 1):
                if line.startswith((b"rename from ", b"copy from ")):
                    old = patch_path(line.split(b" ", 2)[2])
                elif line.startswith((b"rename to ", b"copy to ")):
                    new = patch_path(line.split(b" ", 2)[2])
                    renamed = line.startswith(b"rename to ")
                elif line.startswith(b"--- "):
                    old = patch_path(line[4:], b"a/")
                    new = patch_path(block_lines[index + 1][4:], b"b/")
                elif line.startswith((b"Binary files ", b"GIT binary patch")):
                    if line.startswith(b"Binary files "):
                        names = line.removeprefix(b"Binary files ").removesuffix(b" differ\n")
                        path = same_header_path(block_lines[0]) if new is None else new
                        old = None if names.startswith(b"/dev/null and ") else (old or path)
                        new = None if names.endswith(b" and /dev/null") else path
                    else:
                        path = same_header_path(block_lines[0]) if new is None else new
                        old = old or path
                        new = path
                    if old is not None:
                        paths.setdefault(old, self.file(base, old))
                        changed[old] = BINARY
                    if new is not None:
                        changed[new] = BINARY
                    break
                elif line.startswith(b"@@ "):
                    original = self.file(base, old) if old is not None else b""
                    if original is None:
                        raise ValueError("pull request diff is missing its merge-base file")
                    updated = apply_hunks(original, block_lines[index:])
                    if new is not None:
                        changed[new] = updated
                    break
            else:
                if new is not None:
                    original = self.file(base, old) if old is not None else b""
                    if original is None:
                        raise ValueError("pull request diff is missing its merge-base file")
                    changed[new] = original
                elif len(block_lines) > 1 and block_lines[1].startswith(b"new file mode "):
                    changed[same_header_path(block_lines[0])] = b""
                elif len(block_lines) > 1 and block_lines[1].startswith(b"deleted file mode "):
                    old = same_header_path(block_lines[0])
            if old is not None and (renamed or new is None) and changed.get(old) is not BINARY:
                paths.setdefault(old, self.file(base, old))
                removed[old] = None
        return paths | removed | changed


def requirement(state, issue):
    number = state.tasks[issue]["pr"]
    return {
        "fact": "requirement", "issue": issue, "pr": number,
        "merged": number is not None and state.prs[number]["state"] == "merged",
        "confirmed": issue in state.confirmed,
    }


def requirements(state, task):
    return [requirement(state, issue) for issue in task["requires"]]


def checks_pass(pr):
    return bool(pr["checks"]) and all(check == "SUCCESS" for check in pr["checks"])


def pr_evidence(state, task, advice):
    pr = state.prs.get(task["pr"])
    if pr is None:
        return []
    number = pr["number"]
    if pr["state"] == "merged":
        if advice in ("done", "reverify"):
            return [{"fact": "merged", "pr": number, "confirmed": task["issue"] in state.confirmed}]
        return []
    evidence = []
    if advice == "review" or (advice == "reverify" and not checks_pass(pr)):
        evidence.append({"fact": "checks", "pr": number, "checks": pr["checks"],
                         "checked_on": pr["checked_on"]})
    if advice == "reverify":
        evidence.extend(
            {"fact": "moved", "pr": number, "path": path, "from": pr["checked_on"], "to": state.main}
            for path in state.moved(pr)
        )
    return evidence


def advise(state, task):
    evidence = requirements(state, task)
    pr = state.prs.get(task["pr"])
    if pr is not None and pr["state"] == "merged":
        advice = "done" if task["issue"] in state.confirmed else "reverify"
    elif any(not (fact["merged"] and fact["confirmed"]) for fact in evidence):
        advice = "blocked"
    elif pr is None:
        advice = "ready"
    elif not checks_pass(pr) or state.moved(pr):
        advice = "reverify"
    else:
        advice = "review"
    return {"issue": task["issue"], "advice": advice,
            "evidence": evidence + pr_evidence(state, task, advice)}


def left_conflicts(output, first_label, second_label, marker_size):
    """Read conflict spans after choosing the first side of every conflict."""
    start_marker = b"<" * marker_size + b" " + first_label
    separator = b"=" * marker_size
    end_marker = b">" * marker_size + b" " + second_label
    selected = []
    spans = []
    start = None
    in_second = False
    for line in lines(output):
        marker = line.removesuffix(b"\n").removesuffix(b"\r")
        if marker == start_marker:
            start = len(selected)
        elif marker == separator and start is not None:
            in_second = True
        elif marker == end_marker and in_second:
            spans.append((start, len(selected) - start))
            start = None
            in_second = False
        elif not in_second:
            selected.append(line)
    if start is not None:
        raise ValueError("incomplete merge conflict markers")
    return selected, spans


def conflict_coordinates(selected, spans, original):
    # Clean edits from the second side can shift positions in the merge output.
    if original:
        # Git can add a newline before a conflict marker after the final line.
        original[-1] = original[-1].removesuffix(b"\n") + b"\n"
    if selected:
        selected[-1] = selected[-1].removesuffix(b"\n") + b"\n"
    alignment = SequenceMatcher(None, selected, original, autojunk=False).get_opcodes()
    regions = []
    lower_bound = 0
    for offset, length in spans:
        chunk = selected[offset:offset + length]
        for _, start, end, left, right in alignment:
            if start <= offset < end or start == offset:
                expected = min(left + offset - start, right)
                break
        else:
            expected = len(original)
        positions = [
            index for index in range(lower_bound, len(original) - length + 1)
            if original[index:index + length] == chunk
        ]
        if not positions:
            raise ValueError("cannot locate a merge conflict in the first version")
        index = min(positions, key=lambda position: (abs(position - expected), position))
        regions.append([index + 1, index + length])
        lower_bound = index + length
    return regions


def merge_regions(first, base, second):
    if first == second or first == base or second == base:
        return []
    if any(blob is BINARY or (blob is not None and b"\0" in blob[:8000])
           for blob in (first, base, second)):
        return []
    if base is not None and (first is None or second is None):
        return [[1, 0 if first is None else len(lines(first))]]

    versions = (first or b"", base or b"", second or b"")
    first_label, second_label = b"first", b"second"
    marker_size = 7
    input_lines = {line.removesuffix(b"\n").removesuffix(b"\r")
                   for version in versions for line in lines(version)}
    while (b"=" * marker_size in input_lines or
           b"<" * marker_size + b" " + first_label in input_lines or
           b">" * marker_size + b" " + second_label in input_lines):
        marker_size += 1
    with TemporaryDirectory() as directory:
        directory = Path(directory)
        for filename, version in zip(("first", "base", "second"), versions):
            (directory / filename).write_bytes(version)
        result = subprocess.run(
            ["git", "merge-file", "-p", f"--marker-size={marker_size}",
             "-L", first_label.decode(), "-L", "base",
             "-L", second_label.decode(), "first", "base", "second"],
            cwd=directory, capture_output=True,
        )
    if result.returncode == 0:
        return []
    if result.returncode < 0 or result.returncode > 127:
        raise ValueError("git merge-file failed")
    original = lines(versions[0])
    selected, spans = left_conflicts(result.stdout, first_label, second_label, marker_size)
    if not spans:
        raise ValueError("git merge-file did not return readable conflicts")
    return conflict_coordinates(selected, spans, original)


def conflicts(state):
    opens = sorted(number for number, pr in state.prs.items() if pr["state"] == "open")
    heads = {number: state.head(state.prs[number]) for number in opens}
    found = []
    pairs = [(first, second) for first, second in combinations(opens, 2)
             if state.prs[first]["merge_base"] == state.prs[second]["merge_base"]]
    pairs.extend((number, "main") for number in opens)
    for first, second in pairs:
        base = state.prs[first]["merge_base"]
        paths = heads[first].keys()
        if second != "main":
            paths = paths & heads[second].keys()
        for path in sorted(paths):
            other = state.file(state.main, path) if second == "main" else heads[second][path]
            regions = merge_regions(heads[first][path], state.file(base, path), other)
            if regions:
                found.append({"between": [first, second], "path": path, "regions": regions})
    return found


def answer(state):
    return {"state": state.root.name,
            "advice": [advise(state, state.tasks[issue]) for issue in sorted(state.tasks)],
            "conflicts": conflicts(state)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state")
    args = parser.parse_args()
    try:
        print(json.dumps(answer(State(args.state))))
    except FileNotFoundError as error:
        if error.filename == "git":
            parser.exit(1, "case 1 baseline: git merge-file is unavailable\n")
        parser.exit(1, "case 1 baseline: a required state file is missing\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        message = str(error) if isinstance(error, ValueError) else "could not read the frozen state"
        parser.exit(1, f"case 1 baseline: {message}\n")


if __name__ == "__main__":
    main()
