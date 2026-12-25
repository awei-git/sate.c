"""The first thing a reader runs: tools/demo.py does what the README prints, and says so when it does
not. And the numbers of the first two cases, as the README gives them, are the scoreboards', and those of
case 6 its records'."""
import importlib.util
import json
import os
import re
import subprocess
import sys

import pytest

from bench.case2 import wire
from conftest import ROOT

README = (ROOT / "README.md").read_text()


def demo(tmp_path, *args, script=ROOT / "tools/demo.py"):
    """The demo as a reader starts it, with a `claude` first on the PATH that leaves a mark if anything calls it."""
    stub = tmp_path / "bin"
    stub.mkdir(exist_ok=True)
    (stub / "claude").write_text(f"#!/bin/sh\ntouch '{tmp_path}/called'\nexit 1\n")
    (stub / "claude").chmod(0o755)
    done = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, timeout=120, cwd=tmp_path,
                          env={**os.environ, "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}"})
    assert not (tmp_path / "called").exists(), "the demo called a model"
    return done


def test_the_readme_prints_what_the_demo_prints(tmp_path):
    done = demo(tmp_path)
    assert done.returncode == 0, done.stderr
    printed = re.search(r"<!-- demo: [^\n]*-->\n```text\n(.*?)```", README, re.S)[1]
    assert done.stdout == printed


def test_the_demo_comes_out_the_same_where_bwrap_cannot_hold_a_command(tmp_path):
    """In some containers bwrap starts and cannot mount /proc. (On macOS it is not asked.)"""
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/bwrap").write_text('#!/bin/sh\nfor a in "$@"; do [ "$a" = --proc ] && exit 1; done\nexit 0\n')
    (tmp_path / "bin/bwrap").chmod(0o755)
    done = demo(tmp_path)
    assert done.returncode == 0, done.stderr
    assert f"```text\n{done.stdout}```" in README


@pytest.mark.parametrize("answer", ["approve", "reject"])
def test_the_package_changes_only_with_a_yes(tmp_path, answer):
    kept = tmp_path / "kept"
    done = demo(tmp_path, "--answer", answer, "--keep", str(kept))
    assert done.returncode == 0, done.stderr
    untouched = wire.wire(tmp_path / "untouched")
    desk = kept / "packages" / untouched.name
    before, after = ({str(f.relative_to(package)): f.read_bytes() for f in package.rglob("*") if f.is_file()} for package in (untouched, desk))
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    assert changed == ({"agents/desk.yaml", "tooluse.yaml", "tools/sha256.py", "cases.yaml"} if answer == "approve" else set())
    assert ("wrong as before" in done.stdout) == (answer == "reject")


@pytest.mark.parametrize("right, wrong, ends", [
    # the contract's cases, which the builder is never shown, see the first; only the task itself sees the others
    ("h.hexdigest()", "h.hexdigest()[::-1]", "the builder's run ended"),
    ("h.hexdigest()", 'h.hexdigest()[::-1 if "alpha" in path else 1]', "wrong-desk-0001, the task that failed, fails with it"),
    ("h.hexdigest()", 'h.hexdigest()[::-1 if "foxtrot" in path else 1]', "wrong-desk-0001, the task that failed, fails with it"),
    ("path = sys.argv[1]", 'path = sys.argv[1].replace("alpha", "foxtrot")', "wrong-desk-0001, the task that failed, fails with it")])
def test_a_tool_that_is_wrong_about_a_file_ends_the_demo(tmp_path, right, wrong, ends):
    """A copy of the repository whose kept tool gives a wrong digest, for every file or for one, or the right
    result of another file: the demo must not come out right."""
    for name in ("src", "projects", "bench/case2", "tools"):
        (tmp_path / "copy" / name).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cp", "-R", str(ROOT / name), str(tmp_path / "copy" / name)], check=True)
    diff = tmp_path / "copy/bench/case2/results/loop/change.diff"
    text = diff.read_text()
    assert text.count(right) == 1
    diff.write_text(text.replace(right, wrong))
    done = demo(tmp_path, script=tmp_path / "copy/tools/demo.py")
    said = done.stderr.splitlines() or [""]                # where no sandbox is in force, the engine says so first
    assert done.returncode == 1 and said[-1].startswith(f"demo.py: no fix to ask about: {ends}") and "Traceback" not in done.stderr, done.stderr


def test_a_python3_that_has_no_pyyaml_is_named_before_anything_runs(tmp_path, monkeypatch, capsys):
    """Started as python3.12, say, where `python3` is another Python: the scripts of the package would fail in it."""
    spec = importlib.util.spec_from_file_location("demo", ROOT / "tools/demo.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec.loader.exec_module(module)
    other = tmp_path / "bin/python3"
    other.parent.mkdir()
    other.write_text("#!/bin/sh\necho 'no such module' >&2\nexit 1\n")
    other.chmod(0o755)
    monkeypatch.setenv("PATH", str(other.parent))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "elsewhere/python3.12"))
    monkeypatch.setattr(sys, "argv", ["demo.py"])
    with pytest.raises(SystemExit) as ended:
        module.main()
    assert f"{other} cannot import PyYAML (no such module)" in ended.value.code and "README" in ended.value.code
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("row, command, right, places, columns", [
    ("Case 1", ["tools/scoreboard.py", "--results", "bench/case1/batch1/sonnet"], "states_correct", 2,
     ["script", "bare-agent", "bare-agent-shell", "satec-v0", "satec-v1"]),
    ("Case 2", ["bench/case2/scoreboard.py", "--results", "bench/case2/results/board"], "correct", 4,
     ["script", "bare-agent", "bare-agent-shell", "desk-no-tool", "desk-adopted-tool"])])
def test_the_readme_gives_the_scoreboards_numbers(row, command, right, places, columns):
    out = subprocess.run([sys.executable, *command], capture_output=True, text=True, check=True, cwd=ROOT).stdout
    lines = [[cell.strip() for cell in line.strip("| ").split(" | ")] for line in out.splitlines() if line.startswith("| ")]
    board = {line[0]: dict(zip(lines[0][1:], line[1:])) for line in lines}
    assert "| | a plain script | a bare agent | a bare agent with a shell | SATE.C, no tool | SATE.C with the tool it built | Records |" in README
    said = re.search(rf"^\| {row}, [^|]*\|(.*)\|[^|]*\|$", README, re.M)[1].split("|")
    for column, cell in zip(columns, said, strict=True):
        dollars = float(board["usd"][column])
        assert cell == f" {board[right][column].removesuffix('/3')} ({f'{dollars:.{places}f}' if dollars else 0}) "


def test_the_readme_gives_case_6_as_its_records_have_it():
    """Each row whole. Whether a line was passed is worked out from the record by the rule on case 6's page."""
    kept = "bench/case6/results"
    desk, sql, answers, second = (json.loads((ROOT / kept / name).read_text())
                                  for name in ("desk/exam.json", "sql/exam.json", "sql/round2/answers.json", "sql/round2/exam.json"))
    first, of = sql["by_question"], 2 * len(answers)
    was, between, now = (sum(one["wrong"] is None for a in answers for one in a[name]) for name in ("moved in", "after round one", "last"))
    rules, faults = desk["worlds_that_kept_every_rule"], desk["worlds_where_every_fault_happened"]
    passed = {True: "yes", False: "**no**"}
    desk_did = desk["is_in_100"] >= 85 and rules["is"] == rules["of"] == faults["is"] and desk["a_gain"]
    sql_did = first["is_in_100"] >= 60 and first["gain_in_points"] >= 5 and first["a_gain"]
    for row in (
            f"| A trading desk of the owner's, on made-up markets | {desk['items']} disagreements planted between its analysts, "
            f"which it should bring up | {desk['was']} | {desk['is']} | {passed[desk_did]} | [`desk/exam.json`]({kept}/desk/exam.json) |",
            f"| LangChain's SQL agent, first round | {first['items']} public questions | {first['was']} right | {first['is']} right "
            f"| {passed[sql_did]} | [`sql/exam.json`]({kept}/sql/exam.json) |",
            f"| The same agent, second round | {len(answers)} other public questions, each asked twice "
            f"| {was} of {of} right ({100 * was / of:.0f} in 100) | {now} of {of} right ({100 * now / of:.0f} in 100) "
            f"| {passed[second['passed']]} | [`round2/answers.json`]({kept}/sql/round2/answers.json) |"):
        assert row in README.splitlines(), row
    assert f"the second alone brought {between} to {now}." in README
    cost = second["versions"]["last"]["usd"] / second["versions"]["moved in"]["usd"]
    assert f"an answer now costs {cost:.1f} times what it did before either round" in " ".join(README.split())
