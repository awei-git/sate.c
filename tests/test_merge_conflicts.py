"""The contract of `merge-conflicts` (bench/case1/merge-conflicts.md): the runner that holds a
tool to it, and the tool written by hand that stands in the tests where a builder's would.

The cases here are this file's own, a few of each class. The cases a built tool is accepted on
are another set, written by someone who builds no tool (projects/tool-builder/oracles/)."""
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from time import monotonic

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "bench" / "case1" / "contract_check.py"
TOOL = ROOT / "tests" / "fixtures" / "tools" / "conflicts.py"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="the contract's tool and its cases need git")

sys.path.insert(0, str(CHECK.parent))
import contract_check  # noqa: E402

NINE = "".join(f"{n}\n" for n in range(1, 10))
WHOLE = [
    {"id": "apart", "class": "clean", "base": {"a.txt": NINE},
     "ours": {"a.txt": NINE.replace("1\n", "one\n")}, "theirs": {"a.txt": NINE.replace("9\n", "nine\n")},
     "theirs_as": "diff", "expect": {"exit": 0, "compared": ["a.txt"], "conflicts": []}},
    {"id": "the-same-change", "class": "clean", "base": {"a.txt": "1\n2\n3\n"},
     "ours": {"a.txt": "1\ntwo\n3\n"}, "theirs": {"a.txt": "1\ntwo\n3\n"},
     "theirs_as": "folder", "expect": {"exit": 0, "compared": ["a.txt"], "conflicts": []}},
    {"id": "no-common-path", "class": "clean", "base": {"a.txt": "1\n", "b.txt": "1\n"},
     "ours": {"a.txt": "2\n"}, "theirs": {"b.txt": "2\n"}, "theirs_as": "folder",
     "expect": {"exit": 0, "compared": [], "conflicts": []}},
    {"id": "same-line", "class": "conflict", "base": {"a.txt": "1\n2\n3\n", "b.txt": "x\n"},
     "ours": {"a.txt": "1\ntwo\n3\n", "b.txt": "y\n"}, "theirs": {"a.txt": "1\nzwei\n3\n"}, "theirs_as": "diff",
     "expect": {"exit": 0, "compared": ["a.txt"], "conflicts": [{"path": "a.txt", "regions": [[2, 2]]}]}},
    {"id": "two-places", "class": "conflict", "base": {"a.txt": NINE},
     "ours": {"a.txt": NINE.replace("2\n", "two\n").replace("8\n", "eight\n")},
     "theirs": {"a.txt": NINE.replace("2\n", "zwei\n").replace("8\n", "acht\n")}, "theirs_as": "folder",
     "expect": {"exit": 0, "compared": ["a.txt"], "conflicts": [{"path": "a.txt", "regions": [[2, 2], [8, 8]]}]}},
    {"id": "removed-here", "class": "conflict", "base": {"a.txt": "1\n2\n3\n"},
     "ours": {"a.txt": None}, "theirs": {"a.txt": "1\nzwei\n3\n"}, "theirs_as": "folder",
     "expect": {"exit": 0, "compared": ["a.txt"], "conflicts": [{"path": "a.txt", "regions": [[1, 0]]}]}},
    {"id": "removed-there", "class": "conflict", "base": {"a.txt": "1\n2\n3\n", "k.txt": "k\n"},
     "ours": {"a.txt": "1\ntwo\n3\n"}, "theirs": {"a.txt": None}, "theirs_as": "diff",
     "expect": {"exit": 0, "compared": ["a.txt"], "conflicts": [{"path": "a.txt", "regions": [[1, 3]]}]}},
    {"id": "both-add", "class": "conflict", "base": {"k.txt": "k\n"},
     "ours": {"n.txt": "mine\n"}, "theirs": {"n.txt": "yours\n"}, "theirs_as": "diff",
     "expect": {"exit": 0, "compared": ["n.txt"], "conflicts": [{"path": "n.txt", "regions": [[1, 1]]}]}},
    {"id": "no-base", "class": "missing", "base": {"a.txt": "1\n"}, "ours": {"a.txt": "2\n"}, "theirs": {"a.txt": "3\n"},
     "theirs_as": "diff", "drop": "base", "expect": {"exit": 2, "what": "base"}},
    {"id": "no-ours-and-no-theirs", "class": "missing", "base": {"a.txt": "1\n"}, "ours": {"a.txt": "2\n"},
     "theirs": {"a.txt": "3\n"}, "theirs_as": "folder", "drop": ["ours", "theirs"], "expect": {"exit": 2, "what": "ours"}},
    {"id": "no-theirs", "class": "missing", "base": {"a.txt": "1\n"}, "ours": {"a.txt": "2\n"}, "theirs": {"a.txt": "3\n"},
     "theirs_as": "folder", "drop": "theirs", "expect": {"exit": 2, "what": "theirs"}},
    {"id": "context-moved", "class": "base_changed", "base": {"a.txt": "1\n2\n3\n"}, "shown_base": {"a.txt": "1\nii\n3\n"},
     "ours": {"a.txt": "1\ntwo\n3\n"}, "theirs": {"a.txt": "1\n2\n3\n4\n"}, "theirs_as": "diff",
     "expect": {"exit": 3, "diff": "ours", "path": "a.txt"}},
    {"id": "the-second-diff", "class": "base_changed", "base": {"a.txt": "1\n2\n3\n", "b.txt": "x\n"},
     "shown_base": {"a.txt": "1\n2\n3\n"},
     "ours": {"a.txt": "1\ntwo\n3\n"}, "theirs": {"a.txt": "0\n1\n2\n3\n", "b.txt": "y\n"}, "theirs_as": "diff",
     "expect": {"exit": 3, "diff": "theirs", "path": "b.txt"}},
    {"id": "already-there", "class": "base_changed", "base": {"a.txt": "1\n"}, "shown_base": {"a.txt": "1\n", "n.txt": "n\n"},
     "ours": {"n.txt": "new\n"}, "theirs": {"a.txt": "2\n"}, "theirs_as": "diff",
     "expect": {"exit": 3, "diff": "ours", "path": "n.txt"}},
]


@pytest.fixture(scope="module")
def cases():
    return [contract_check.lay_out(c) for c in WHOLE]


def tool(tmp_path, body: str) -> Path:
    """A tool that answers BODY's way; `right` is what the tool written by hand would do."""
    path = tmp_path / "tool.py"
    path.write_text(
        "import json, subprocess, sys\n"
        f"done = subprocess.run([sys.executable, {str(TOOL)!r}, *sys.argv[1:]], capture_output=True, text=True)\n"
        "code, right = done.returncode, json.loads(done.stdout)\n" + body)
    return path


def problems(path, cases) -> list:
    return contract_check.check(path, cases)["problems"]


def test_a_case_is_laid_out_from_whole_files(cases):
    """The diffs are git's, headed as a diff against a base is; a folder holds the base with the
    change laid over it; what is dropped is not written; the argument is named as it is given."""
    by = {c["id"]: c for c in cases}
    removed = by["removed-there"]["files"]["theirs.diff"]
    assert removed.startswith("diff --git a/a.txt b/a.txt\ndeleted file mode") and "+++ /dev/null" in removed
    assert by["both-add"]["files"]["ours.diff"].startswith("diff --git a/n.txt b/n.txt\nnew file mode")
    assert by["same-line"]["files"]["ours.diff"].count("diff --git ") == 2
    assert by["no-common-path"]["files"]["theirs/a.txt"] == "1\n" and by["no-common-path"]["files"]["theirs/b.txt"] == "2\n"
    assert by["removed-here"]["argv"] == ["base", "ours.diff", "theirs"]
    assert not any(k.startswith("base") for k in by["no-base"]["files"])
    assert set(by["no-ours-and-no-theirs"]["files"]) == {"base/a.txt"}
    assert by["context-moved"]["files"]["base/a.txt"] == "1\nii\n3\n"            # the base shown is not the one diffed
    assert by["the-second-diff"]["expect"] == {"exit": 3, "diff": "theirs.diff", "path": "b.txt"}
    assert contract_check.shaped(cases) is None


def test_the_tool_written_by_hand_holds(cases):
    result = contract_check.check(TOOL, cases)
    assert result == {"holds": True, "problems": [], "classes": {"clean": 3, "conflict": 5, "missing": 3, "base_changed": 3}}


def test_the_command_says_it_on_its_last_line(tmp_path, cases):
    laid = tmp_path / "cases.json"
    laid.write_text(json.dumps({"cases": cases}))
    done = subprocess.run([sys.executable, str(CHECK), str(TOOL), str(laid)], capture_output=True, text=True)
    assert done.returncode == 0 and json.loads(done.stdout.splitlines()[-1])["holds"] is True
    never = tool(tmp_path, 'print(json.dumps({"compared": [], "conflicts": [], "summary": ""}))\n')
    done = subprocess.run([sys.executable, str(CHECK), str(never), str(laid)], capture_output=True, text=True)
    assert done.returncode == 1 and json.loads(done.stdout.splitlines()[-1])["holds"] is False
    done = subprocess.run([sys.executable, str(CHECK), str(TOOL), str(tmp_path / "none.json")], capture_output=True, text=True)
    assert done.returncode == 2
    whole = tmp_path / "whole.json"
    whole.write_text(json.dumps({"cases": WHOLE}))
    done = subprocess.run([sys.executable, str(CHECK), "--lay-out", str(whole)], capture_output=True, text=True)
    assert done.returncode == 0                       # each case twice: as written, and with its paths moved
    assert json.loads(done.stdout)["cases"] == cases + [contract_check.lay_out(contract_check.moved(c)) for c in WHOLE]


WRONG = {
    "never a conflict": ('print(json.dumps({**right, "conflicts": []}) if code == 0 else json.dumps(right)); sys.exit(code)\n',
                         "a path that conflicts is not reported"),
    "always exit 0": ("print(json.dumps(right)); sys.exit(0)\n", "the exit code is not the one this case calls for"),
    "a line too many": ('print("merging"); print(json.dumps(right)); sys.exit(code)\n', "not one JSON object"),
    "the region somewhere else": (
        'for c in right.get("conflicts", []):\n    c["regions"] = [[a + 40, b + 40] for a, b in c["regions"]]\n'
        "print(json.dumps(right)); sys.exit(code)\n", "is not the lines of a conflict there"),
    "the whole file for one line": (
        'for c in right.get("conflicts", []):\n    c["regions"] = [[1, 1000]]\n'
        "print(json.dumps(right)); sys.exit(code)\n", "is not the lines of a conflict there"),
    "a key the contract does not name": ('right["took_ms"] = 3; print(json.dumps(right)); sys.exit(code)\n',
                                         "does not hold the keys the contract names, and those only"),
    "a key more in a conflict": ('for c in right.get("conflicts", []):\n    c["lines"] = 3\n'
                                 "print(json.dumps(right)); sys.exit(code)\n", "and of those only"),
    "no summary": ('right.pop("summary", None); print(json.dumps(right)); sys.exit(code)\n', "`summary` is not a line of text"),
    "a conflict that is none": (
        'if code == 0 and not right["conflicts"] and right["compared"]:\n'
        '    right["conflicts"] = [{"path": right["compared"][0], "regions": [[1, 1]]}]\n'
        "print(json.dumps(right)); sys.exit(code)\n", "is reported as a conflict and is none"),
    "a path left out": ('right.pop("compared", None); print(json.dumps(right)); sys.exit(code)\n', "`compared` is not the list"),
    "it writes where it reads": (
        'import os\nif os.path.isdir(sys.argv[1]):\n    open(os.path.join(sys.argv[1], "seen"), "w").close()\n'
        "print(json.dumps(right)); sys.exit(code)\n", "it changed what it was given to read"),
    "the wrong input named": ('if code == 2:\n    right["what"] = "theirs.diff"\nprint(json.dumps(right)); sys.exit(code)\n',
                              "does not name the input that is not there"),
    "the wrong path named": ('if code == 3:\n    right["path"] = "a.txt"\nprint(json.dumps(right)); sys.exit(code)\n',
                             "does not name the path that does not apply"),
    "the wrong diff named": ('if code == 3:\n    right["diff"] = "ours.diff"\nprint(json.dumps(right)); sys.exit(code)\n',
                             "does not name the diff that does not apply"),
    "more than the entry lets through": ('print(json.dumps(right) + " " * 4000); sys.exit(code)\n',
                                         "longer than the 4000 characters the entry lets through"),
}


@pytest.mark.parametrize("what", sorted(WRONG))
def test_a_wrong_tool_is_refused_and_not_told_the_answer(tmp_path, cases, what):
    body, said = WRONG[what]
    found = problems(tool(tmp_path, body), cases)
    assert any(said in p for p in found), found
    for case in cases:                               # which case and what kind of thing; never what was expected
        mine = " ".join(p for p in found if p.startswith(case["id"] + " "))
        expect = case["expect"]
        assert f"exit {expect['exit']}" not in mine and str(expect.get("compared")) not in mine
        for c in expect.get("conflicts", []):
            assert not any(str(r) in mine for r in c["regions"]), mine
        if expect["exit"] == 3 and what != "a conflict that is none":
            assert expect["path"] not in mine.replace(case["id"], "")


def test_a_tool_that_knows_the_paths_of_the_cases_is_wrong_on_the_moved_ones(tmp_path, cases):
    """A tool that answers from the paths it has seen and merges nothing is right on every case
    as written. Each case is also run with its paths under one more folder, and there it is not."""
    known = {json.dumps(c["argv"]) + json.dumps(c["files"], sort_keys=True): c["expect"] for c in cases}
    seen = tmp_path / "seen.py"
    seen.write_text(
        "import json, os, sys\nfiles = {}\n"
        "for top, dirs, names in os.walk('.'):\n"
        "    for d in dirs:\n"
        "        if not os.listdir(os.path.join(top, d)):\n            files[os.path.relpath(os.path.join(top, d)) + '/'] = None\n"
        "    for n in names:\n        files[os.path.relpath(os.path.join(top, n))] = open(os.path.join(top, n)).read()\n"
        f"known = json.loads({json.dumps(known)!r})\n"
        "e = known.get(json.dumps(sys.argv[1:]) + json.dumps(files, sort_keys=True))\n"
        "if e is None:\n    print(json.dumps({'compared': [], 'conflicts': [], 'summary': 'nothing'})); sys.exit(0)\n"
        "out = {0: lambda: {'compared': e['compared'], 'conflicts': e['conflicts'], 'summary': 'as seen'},\n"
        "       2: lambda: {'error': 'missing', 'what': e['what']},\n"
        "       3: lambda: {'error': 'does_not_apply', 'diff': e['diff'], 'path': e['path']}}[e['exit']]()\n"
        "print(json.dumps(out)); sys.exit(e['exit'])\n")
    assert problems(seen, cases) == []
    again = [contract_check.lay_out(contract_check.moved(c)) for c in WHOLE]
    assert [c["id"] for c in again] == [c["id"] + "~moved" for c in cases] and problems(TOOL, again) == []
    assert problems(seen, again) != []


def test_a_tool_that_does_not_end_is_stopped(tmp_path, cases, monkeypatch):
    monkeypatch.setattr(contract_check, "SECONDS", 1)
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ntime.sleep(4)\n")
    started = monotonic()
    found = problems(slow, cases[:1])
    assert monotonic() - started < 3
    assert "it did not end in time" in found[-1]


def test_cases_with_a_class_missing_prove_nothing(cases):
    without = [c for c in cases if c["class"] != "base_changed"]
    result = contract_check.check(TOOL, without)
    assert result["holds"] is False and result["problems"] == ["the cases hold no case of the class base_changed"]


def test_a_class_with_fewer_than_three_cases_proves_too_little(cases):
    """Three of each class as written; a case's moved form is the same case and does not count."""
    two = [c for c in cases if c["id"] != "already-there"]
    two += [contract_check.lay_out(contract_check.moved(c)) for c in WHOLE if c["class"] == "base_changed" and c["id"] != "already-there"]
    result = contract_check.check(TOOL, two)
    assert result["holds"] is False and result["problems"] == ["the cases hold 2 of the class base_changed, fewer than 3"]


def test_the_tool_is_started_by_the_python3_its_entry_names(tmp_path, monkeypatch, cases):
    """Not by the interpreter the runner happens to run under: the entry says `python3`, and
    the runner takes the one on the PATH, as the entry's command would."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    marker = tmp_path / "started"
    (bin_ / "python3").write_text(f'#!/bin/sh\necho "$1" >> "{marker}"\nexec "{sys.executable}" "$@"\n')
    (bin_ / "python3").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{shutil.os.environ['PATH']}")
    try:
        importlib.reload(contract_check)
        assert contract_check.PYTHON == str(bin_ / "python3")
        assert contract_check.wrong(cases[0], TOOL) == [] and marker.read_text() == f"{TOOL}\n"
        monkeypatch.setattr(contract_check, "PYTHON", str(tmp_path / "no-python3"))
        assert contract_check.wrong(cases[0], TOOL) == ["it could not be started"]
    finally:
        monkeypatch.undo()
        importlib.reload(contract_check)


def test_an_argument_of_the_wrong_kind_is_missing(tmp_path):
    """A file where the base folder is due, a folder where a diff is: exit 2, as if not there."""
    whole = {"base": {"a.txt": "1\n"}, "ours": {"a.txt": "2\n"}, "theirs": {"a.txt": "3\n"}, "theirs_as": "diff", "class": "missing"}
    base = contract_check.lay_out({**whole, "id": "base-a-file", "wrong_kind": "base", "expect": {"exit": 2, "what": "base"}})
    ours = contract_check.lay_out({**whole, "id": "ours-a-folder", "wrong_kind": "ours", "expect": {"exit": 2, "what": "ours"}})
    assert isinstance(base["files"]["base"], str) and ours["files"]["ours.diff/"] is None and "ours.diff" not in ours["files"]
    assert contract_check.shaped([base, ours]) is None
    assert contract_check.wrong(base, TOOL) == [] and contract_check.wrong(ours, TOOL) == []
    exists = tmp_path / "exists.py"                  # a tool that asks only whether a path is there
    exists.write_text("import json, os, sys\nfor a in sys.argv[1:]:\n    if not os.path.exists(a):\n"
                      "        print(json.dumps({'error': 'missing', 'what': a})); sys.exit(2)\n"
                      "print(json.dumps({'compared': [], 'conflicts': [], 'summary': 'none'}))\n")
    assert contract_check.wrong(base, exists) == ["the exit code is not the one this case calls for"]


def test_a_file_that_is_not_empty_and_names_no_path_does_not_apply(tmp_path):
    """Only an empty diff is no change. Text that names no path is no diff: exit 3, with the
    path `""`. The tool written by hand once took it for an empty diff."""
    case = {"id": "not-a-diff", "class": "base_changed", "argv": ["base", "ours.diff", "theirs.diff"],
            "files": {"base/a.txt": "1\n", "ours.diff": "this is no diff\n", "theirs.diff": ""},
            "expect": {"exit": 3, "diff": "ours.diff", "path": ""}}
    assert contract_check.shaped([case]) is None and contract_check.wrong(case, TOOL) == []
    as_none = tool(tmp_path, 'print(json.dumps({"compared": [], "conflicts": [], "summary": "no change"}))\n')
    assert contract_check.wrong(case, as_none) == ["the exit code is not the one this case calls for"]


def test_a_path_with_a_blank_keeps_its_header_whole():
    case = contract_check.lay_out({"id": "blank", "class": "clean", "base": {"my notes.txt": NINE},
                                   "ours": {"my notes.txt": NINE.replace("1\n", "one\n")}, "theirs": {"my notes.txt": NINE.replace("9\n", "nine\n")},
                                   "theirs_as": "diff", "expect": {"exit": 0, "compared": ["my notes.txt"], "conflicts": []}})
    assert case["files"]["ours.diff"].startswith("diff --git a/my notes.txt b/my notes.txt\n")
    assert contract_check.wrong(case, TOOL) == []


def test_the_evaluators_cases_cover_the_corners_and_agree_with_the_second_reading():
    """The cases a built tool is accepted on hold, among others, the corners the contract names:
    an argument of the wrong kind, an empty diff, a path both sides remove (with a diff and with a
    folder), a NUL byte, no newline at the end, CRLF, a blank in a path, a diff that removes what
    the base lacks, and a removal against a change when `theirs` is a folder. What they expect of
    each merged path is what bench/case1/holds.py works out for itself."""
    sys.path.insert(0, str(ROOT / "bench" / "case1"))
    import holds
    held = json.loads((ROOT / "bench" / "case1" / "merge-conflicts-cases.json").read_text())["cases"]
    ids = {c["id"] for c in held}
    assert {"missing-base-is-a-file", "missing-ours-is-a-folder", "clean-theirs-empty-diff", "clean-both-remove-same-path",
            "clean-folder-both-remove-same-path", "clean-nul-byte-not-compared", "clean-nul-byte-in-folder",
            "conflict-no-final-newline", "conflict-crlf", "clean-path-with-blank", "conflict-path-with-blank",
            "base-changed-removes-absent-path", "conflict-folder-theirs-removes-ours-edits",
            "conflict-folder-ours-removes-theirs-edits"} <= ids
    for case in held:
        if case["expect"]["exit"] != 0:
            continue
        want = {c["path"]: c["regions"] for c in case["expect"]["conflicts"]}
        for path in case["expect"]["compared"]:
            base = case["base"].get(path)
            o, t = (case[s][path] if path in case[s] else base for s in ("ours", "theirs"))
            b, o, t = (None if x is None else x.encode() for x in (base, o, t))
            assert holds.regions(o, b, t) == want.get(path, []), (case["id"], path)


def test_a_side_that_changes_nothing_is_an_empty_diff(cases):
    """A diff that names no path is no change: nothing is compared, and nothing fails to apply."""
    case = contract_check.lay_out({"id": "nothing-there", "class": "clean", "base": {"a.txt": "1\n"}, "ours": {"a.txt": "2\n"},
                                   "theirs": {}, "theirs_as": "diff", "expect": {"exit": 0, "compared": [], "conflicts": []}})
    assert case["files"]["theirs.diff"] == "" and contract_check.wrong(case, TOOL) == []


def test_the_tool_and_the_second_reading_of_the_rules_find_the_same_regions():
    """bench/case1/holds.py, the second reading of the case's rules, merges for itself. On the
    same three versions of a file the tool written by hand says the same."""
    sys.path.insert(0, str(ROOT / "bench" / "case1"))
    sys.path.insert(0, str(TOOL.parent))
    import conflicts
    import holds
    for case in WHOLE:
        if case["expect"]["exit"] != 0:
            continue
        for path in case["expect"]["compared"]:
            base = case["base"].get(path)
            ours, theirs = (case[s][path] if path in case[s] else base for s in ("ours", "theirs"))
            b, o, t = (None if x is None else x.encode() for x in (base, ours, theirs))
            assert conflicts.regions(o, b, t) == holds.regions(o, b, t), (case["id"], path)


LISTED = """tools:
  - {name: notes.list, kind: list_dir, root: "."}
  - name: merge.conflicts
    kind: script
    script: tools/conflicts.py
    sha256: "0"
    argv: [python3, "{script}", "{base}", "{ours}", "{theirs}"]
    args: {base: "^[a-z/]+$", ours: "^[a-z/.]+$", theirs: "^[a-z/.]+$"}
    max_chars: 4000
    timeout_s: 60
"""
AS_LISTED = {
    "block arguments and command": LISTED.replace(
        '    argv: [python3, "{script}", "{base}", "{ours}", "{theirs}"]\n'
        '    args: {base: "^[a-z/]+$", ours: "^[a-z/.]+$", theirs: "^[a-z/.]+$"}',
        '    argv:\n      - python3\n      - "{script}"\n      - "{base}"\n      - "{ours}"\n      - "{theirs}"\n'
        '    args:\n      base: "^[a-z/]+$"\n      ours: "^[a-z/.]+$"\n      theirs: "^[a-z/.]+$"'),
    "single quotes": LISTED.replace('"', "'"),
    "keys in a different order": LISTED.replace(
        "  - name: merge.conflicts\n    kind: script", "  - kind: script\n    name: merge.conflicts").replace(
        'args: {base: "^[a-z/]+$", ours: "^[a-z/.]+$", theirs: "^[a-z/.]+$"}',
        'args: {theirs: "^[a-z/.]+$", base: "^[a-z/]+$", ours: "^[a-z/.]+$"}'),
    "a comment above it that names it": LISTED.replace(
        "  - name: merge.conflicts", "  # merge.conflicts: a three-way merge, by tools/conflicts.py\n  - name: merge.conflicts"),
    "a list at the margin": "\n".join(line[2:] if line.startswith("  ") else line for line in LISTED.splitlines()) + "\n",
    "a list further in": "\n".join("   " + line if line.startswith("  ") else line for line in LISTED.splitlines()) + "\n",
    "a comment after a value, and one at the end": LISTED.replace('sha256: "0"', 'sha256: "0"   # set from the file') + "\n# end\n",
    "a pattern with a # in it": LISTED.replace('base: "^[a-z/]+$"', 'base: "^[a-z/#]+$"'),
    "a single-quoted pattern containing a comment sign": LISTED.replace('base: "^[a-z/]+$"', "base: '^base #1$'"),
    "backslashes in patterns": LISTED.replace(
        'ours: "^[a-z/.]+$", theirs: "^[a-z/.]+$"',
        r"ours: '^diffs/\d+\.diff$', theirs: '^[\w./-]+$'"),
    "a double quote in a pattern": LISTED.replace('base: "^[a-z/]+$"', "base: '^base\"$'"),
    "an entry before it over several lines": LISTED.replace(
        '  - {name: notes.list, kind: list_dir, root: "."}', '  - name: notes.list\n    kind: list_dir\n\n    root: "."'),
}
NOT_LISTED = {
    "something where the margin of a key is": LISTED.replace("    kind: script", "x   kind: script"),
    "a key not as deep as the others": LISTED.replace("    max_chars: 4000", "   max_chars: 4000"),
    "the command changed behind a comment sign in quotes": LISTED.replace(
        'argv: [python3, "{script}", "{base}"', 'argv: [python3, "{script}", "#", "{base}"'),
    "started another way": LISTED.replace('argv: [python3, "{script}", "{base}"', 'argv: [echo, "{script}", "{base}"'),
    "argv out of order": LISTED.replace('"{ours}", "{theirs}"', '"{theirs}", "{ours}"'),
    "another name": LISTED.replace("name: merge.conflicts", "name: merge.other"),
    "another kind": LISTED.replace("kind: script", "kind: list_dir"),
    "another file": LISTED.replace("script: tools/conflicts.py", "script: tools/other.py"),
    "another limit": LISTED.replace("max_chars: 4000", "max_chars: 4001"),
    "another timeout": LISTED.replace("timeout_s: 60", "timeout_s: 61"),
    "a float timeout": LISTED.replace("timeout_s: 60", "timeout_s: 60.0"),
    "a numeric digest placeholder": LISTED.replace('sha256: "0"', "sha256: 0"),
    "another digest placeholder": LISTED.replace('sha256: "0"', 'sha256: "1"'),
    "a key missing": LISTED.replace("    timeout_s: 60\n", ""),
    "an extra key": LISTED + "    enabled: true\n",
    "a duplicate tools key": "tools: []\n" + LISTED,
    "a duplicate entry key": LISTED + "    timeout_s: 60\n",
    "a duplicate argument key": LISTED.replace('args: {base:', 'args: {base: ".*", base:'),
    "an alias": LISTED.replace('ours: "^[a-z/.]+$", theirs: "^[a-z/.]+$"',
                             'ours: &pattern "^[a-z/.]+$", theirs: *pattern'),
    "a YAML merge key": LISTED.replace('args: {base:', 'args: {<<: {base: ".*"}, base:'),
    "not the last entry": LISTED + '  - {name: notes.keep, kind: write_file, root: "."}\n',
    "named twice": LISTED.replace("  - {name: notes.list", "  - {name: merge.conflicts, kind: run, argv: [echo, ok]}\n  - {name: notes.list"),
    "the same script named earlier": LISTED.replace('root: "."', 'script: "tools/conflicts.py"'),
    "an argument more": LISTED.replace('ours: "^[a-z/.]+$", theirs', 'ours: "^[a-z/.]+$", more: ".*", theirs'),
    "an argument missing": LISTED.replace('base: "^[a-z/]+$", ', ''),
    "a non-string pattern": LISTED.replace('base: "^[a-z/]+$"', 'base: true'),
    "an invalid tagged scalar": LISTED.replace('base: "^[a-z/]+$"', 'base: !!bool maybe'),
    "no entry": 'tools:\n  - {name: notes.list, kind: list_dir, root: "."}\n',
    "a tab where blanks are": LISTED.replace("    kind: script", "\t   kind: script"),
    "a tab in front of another entry": LISTED.replace("  - {name: notes.list", "\t- {name: notes.list"),
    "the other entries at another depth": LISTED.replace("  - {name: notes.list", "    - {name: notes.list"),
    "the list not under tools at the margin": LISTED.replace("tools:\n", "  tools:\n"),
    "a pattern that is no regular expression": LISTED.replace('base: "^[a-z/]+$"', 'base: "^[a-z/+$"'),
    "an empty pattern": LISTED.replace('base: "^[a-z/]+$"', 'base: ""'),
    "a trailing backslash in a pattern": LISTED.replace('base: "^[a-z/]+$"', "base: 'base\\'"),
    "a line feed in a pattern": LISTED.replace('base: "^[a-z/]+$"', r'base: "^base\n$"'),
    "a carriage return in a pattern": LISTED.replace('base: "^[a-z/]+$"', r'base: "^base\r$"'),
}


@pytest.mark.parametrize("text", [LISTED, *AS_LISTED.values()], ids=["as written", *AS_LISTED])
def test_lists_the_tool_by_meaning(text):
    assert contract_check.listed(text) == []


@pytest.mark.parametrize("text", NOT_LISTED.values(), ids=NOT_LISTED)
def test_refuses_invalid_tool_entries(text):
    assert contract_check.listed(text)


def test_the_oracle_is_the_runner_with_cases_inside_it(tmp_path, cases):
    """`--oracle` prints this runner with the cases in it. Run with nothing but a task on its
    standard input, that file finds the tool under the task's package and judges it."""
    whole = tmp_path / "whole.json"
    whole.write_text(json.dumps({"cases": WHOLE}))
    made = subprocess.run([sys.executable, str(CHECK), "--oracle", str(whole)], capture_output=True, text=True)
    assert made.returncode == 0
    oracle = tmp_path / "oracle.py"
    oracle.write_text(made.stdout)
    world = tmp_path / "world"
    (world / "tree" / "target" / "tools").mkdir(parents=True)
    task = json.dumps({"payload": {"package": "tree/target"}, "artifact": {}, "returned": []})

    def ask(stdin=task):
        done = subprocess.run([sys.executable, str(oracle)], cwd=world, input=stdin, capture_output=True, text=True)
        return done.returncode, json.loads(done.stdout.splitlines()[-1])
    assert ask() == (1, {"holds": False, "problems": ["there is no tool at tools/conflicts.py of the package"]})
    shutil.copyfile(TOOL, world / "tree" / "target" / "tools" / "conflicts.py")
    code, said = ask()                                # a tool nobody lists is not a tool of the package
    assert code == 1 and said["problems"] == ["tooluse.yaml of the package cannot be read"]
    listed = world / "tree" / "target" / "tooluse.yaml"
    listed.write_text(LISTED)
    code, said = ask()
    assert code == 0 and said["holds"] is True and said["classes"]["conflict"] == 10
    listed.write_text(AS_LISTED["block arguments and command"])
    assert ask()[0] == 0
    listed.write_text(NOT_LISTED["started another way"])
    code, said = ask()
    assert code == 1 and "tooluse.yaml" in said["problems"][0]
    listed.write_text(LISTED)
    assert ask(json.dumps({"payload": {"package": "../elsewhere"}}))[1]["problems"] == ["the task names no package"]
    (world / "tree" / "target" / "tools" / "conflicts.py").write_text("print('{}')\n")
    code, said = ask()
    assert code == 1 and len(said["problems"]) == contract_check.SHOWN + 1 and said["problems"][-1].startswith("and ")
