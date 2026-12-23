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
    stub.mkdir()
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


@pytest.mark.parametrize("answer", ["approve", "reject"])
def test_the_package_changes_only_with_a_yes(tmp_path, answer):
    kept = tmp_path / "kept"
    done = demo(tmp_path, "--answer", answer, "--keep", str(kept))
    assert done.returncode == 0, done.stderr
    untouched = wire.wire(tmp_path / "untouched")
    desk = kept / "packages" / untouched.name
    changed = {name for name in ("agents/desk.yaml", "tooluse.yaml", "tools/sha256.py", "cases.yaml")
               if not (untouched / name).exists() and (desk / name).exists()
               or (untouched / name).exists() and (untouched / name).read_text() != (desk / name).read_text()}
    assert changed == ({"agents/desk.yaml", "tooluse.yaml", "tools/sha256.py", "cases.yaml"} if answer == "approve" else set())
    assert ("wrong as before" in done.stdout) == (answer == "reject")


def test_a_tool_that_does_not_work_ends_the_demo(tmp_path):
    """A copy of the repository whose kept tool returns a wrong digest: the demo must not come out right."""
    for name in ("src", "projects", "bench/case2", "tools"):
        (tmp_path / "copy" / name).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cp", "-R", str(ROOT / name), str(tmp_path / "copy" / name)], check=True)
    diff = tmp_path / "copy/bench/case2/results/loop/change.diff"
    text = diff.read_text()
    broken = text.replace("hexdigest()", "hexdigest()[::-1]")
    assert broken != text
    diff.write_text(broken)
    done = demo(tmp_path, script=tmp_path / "copy/tools/demo.py")
    assert done.returncode == 1 and done.stderr.startswith("demo.py: ") and "Traceback" not in done.stderr


def test_a_python3_that_has_no_pyyaml_is_named_before_anything_runs(tmp_path, monkeypatch, capsys):
    """Started as python3.12, say, where `python3` is another Python: the scripts of the package would fail in it."""
    spec = importlib.util.spec_from_file_location("demo", ROOT / "tools/demo.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec.loader.exec_module(module)
    other = tmp_path / "bin/python3"
    other.parent.mkdir()
    other.write_text("#!/bin/sh\nexit 1\n")
    other.chmod(0o755)
    monkeypatch.setenv("PATH", str(other.parent))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "elsewhere/python3.12"))
    monkeypatch.setattr(sys, "argv", ["demo.py"])
    with pytest.raises(SystemExit) as ended:
        module.main()
    assert f"{other} has no PyYAML" in ended.value.code and "README" in ended.value.code
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("row, command, right, columns", [
    ("Case 1", ["tools/scoreboard.py", "--results", "bench/case1/batch1/sonnet"], "states_correct",
     ["script", "bare-agent", "bare-agent-shell", "satec-v0", "satec-v1"]),
    ("Case 2", ["bench/case2/scoreboard.py", "--results", "bench/case2/results/board"], "correct",
     ["script", "bare-agent", "bare-agent-shell", "desk-no-tool", "desk-adopted-tool"])])
def test_the_readme_gives_the_scoreboards_numbers(row, command, right, columns):
    out = subprocess.run([sys.executable, *command], capture_output=True, text=True, check=True, cwd=ROOT).stdout
    lines = [[cell.strip() for cell in line.strip("| ").split(" | ")] for line in out.splitlines() if line.startswith("| ")]
    board = {line[0]: dict(zip(lines[0][1:], line[1:])) for line in lines}
    said = re.search(rf"^\| {row}, [^|]*\|(.*)\|[^|]*\|$", README, re.M)[1].split("|")
    for column, cell in zip(columns, said, strict=True):
        count, dollars = re.fullmatch(r" (\d) \(([\d.]+)\) ", cell).groups()
        assert board[right][column] == f"{count}/3"
        places = len(dollars.partition(".")[2])
        assert f"{float(board['usd'][column]):.{places}f}" == dollars


def test_the_readme_gives_case_6_as_its_records_have_it():
    desk, sql, answers = (json.loads((ROOT / "bench/case6/results" / name).read_text())
                          for name in ("desk/exam.json", "sql/exam.json", "sql/round2/answers.json"))
    first, of = sql["by_question"], 2 * len(answers)
    was, between, now = (sum(one["wrong"] is None for a in answers for one in a[name]) for name in ("moved in", "after round one", "last"))
    for said in (f"| {desk['items']} disagreements planted between its analysts, which it should bring up | {desk['was']} | {desk['is']} | yes |",
                 f"| {first['items']} public questions | {first['was']} right | {first['is']} right | **no** |",
                 f"| {len(answers)} other public questions, each asked twice | {was} of {of} right ({100 * was / of:.0f} in 100) "
                 f"| {now} of {of} right ({100 * now / of:.0f} in 100) | yes |",
                 f"the second alone brought {between} to {now}."):
        assert README.count(said) == 1, said
