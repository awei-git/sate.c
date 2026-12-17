"""The package's own scripts: oracles and command lines it carries in oracles/, locked by their
digest, run where nothing the agent does can reach them."""
import json
import shutil
import sys
from pathlib import Path

import pytest
from conftest import FIXTURES, build, case, edit, world_for
from test_sandbox import boxed  # noqa: F401  (a fixture)

import build_agentic_system
import package as packages
from hurm.tooluse import ToolContext, sha256
from records import PackageError

ORACLE = "oracles/check.py"
FIXED = {"files": {"src/stats.py": "def median(xs):\n    s = sorted(xs)\n    n = len(s)\n"
                                   "    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2\n"}}


def held_for_a_human(system) -> list:
    path = system.hurm.human.dir / "unanswered.jsonl"
    lines = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    return [q["question"]["protected"] for q in lines if "protected" in q.get("question", {})]


# -- the package: a script is named, locked by its digest, and nothing else lies in oracles/

def test_a_package_carries_its_oracle_and_is_read_with_it(projects):
    loaded = packages.load(projects / "bug-fix")
    code = (projects / "bug-fix" / ORACLE).read_bytes()
    assert loaded["oracles"] == {ORACLE: code}
    tool = next(t for t in loaded["hurm"]["tooluse"]["tools"] if t["name"] == "check.run")
    assert tool["kind"] == "script" and tool["sha256"] == sha256(code)


@pytest.mark.parametrize("change, said", [
    (lambda pkg: (pkg / ORACLE).write_text((pkg / ORACLE).read_text() + "\n# one more line\n"),
     "is not the script its sha256 names"),
    (lambda pkg: (pkg / "oracles" / "helper.py").write_text("x = 1\n"), "no script tool names"),
    (lambda pkg: ((pkg / ORACLE).unlink(), (pkg / ORACLE).symlink_to("/etc/hosts")), "is not a file of the package"),
    (lambda pkg: (pkg / "check.py").write_text("x = 1\n"), "a package is YAML only"),
])
def test_a_script_that_is_not_what_the_owner_read_is_refused(projects, change, said):
    change(projects / "bug-fix")
    with pytest.raises(PackageError, match=said):
        packages.load(projects / "bug-fix")


@pytest.mark.parametrize("tool, said", [
    ({"script": "src/check.py"}, "a file in the package's oracles/ folder"),
    ({"script": "oracles/../system.yaml"}, "a file in the package's oracles/ folder"),
    ({"sha256": "abc"}, "64 hex digits"),
    ({"argv": ["python3", "{file}"]}, "{script} once"),
    ({"argv": ["python3", "--x={script}", "{file}", "{script}"]}, "a word of its own"),
    ({"args": {"file": "^x$", "input": ".*"}}, "standard input, not a mark"),
])
def test_a_script_tool_says_where_its_script_is_and_what_it_is(projects, tool, said):
    edit(projects / "bug-fix", lambda p: p["hurm"]["tooluse"]["tools"][1].update(tool))
    with pytest.raises(PackageError, match=said.replace("{", r"\{").replace("}", r"\}")):
        packages.load(projects / "bug-fix")


# -- the oracle judges; the copy of the check in the world does not

def test_the_oracle_judges_and_not_the_check_the_worker_can_see(projects, tmp_path):
    """The world's copy of the check is made to pass anything. A fix that does not fix is still
    turned down: the script in the package ran, on the candidate's code."""
    bad = {"files": {"src/stats.py": "def median(xs):\n    return -1\n"}}
    c = case(projects / "bug-fix", "median-of-an-even-list")
    c["world"]["checks/check_stats.py"] = 'print("all checks passed")\n'
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    system = build(projects / "bug-fix", tmp_path / "s", replies={"fixer": [bad, bad]}, world=world)
    out = system.run(c["payload"])
    assert out.status == "not_accepted"
    seen = next(f["observation"] for f in out.failed if f["criterion"] == "the-check-passes")
    assert seen["exit"] == 1 and "all checks passed" not in seen["stdout"]


def test_a_script_runs_from_what_was_read_and_writes_nothing(projects, tmp_path, boxed):
    """The tool's script is swapped, in memory, for one that tries to write the world, the package
    and its own file. The operating system refuses all three; it reads the world."""
    c = case(projects / "bug-fix", "median-of-an-even-list")
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    system = build(projects / "bug-fix", tmp_path / "s", replies={}, world=world)
    tool = system.hurm.tooluse.get("check.run")
    package = projects / "bug-fix"
    tool.code = (
        "import sys\n"
        "print(open('src/stats.py').read().splitlines()[0])\n"
        f"for target in ['src/stats.py', {str(package / ORACLE)!r}, sys.argv[0]]:\n"
        "    try:\n"
        "        open(target, 'a').write('# changed\\n')\n"
        "        print('written', target)\n"
        "    except OSError:\n"
        "        print('refused')\n").encode()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    ctx = ToolContext("fixer", "r1", "t1", world, workspace, lambda *a: "")
    got = tool.function(ctx, file="checks/check_stats.py")
    assert got["exit"] == 0 and got["stdout"].split("\n")[:4] == ["def median(xs):", "refused", "refused", "refused"]
    assert "# changed" not in (world / "src" / "stats.py").read_text()
    assert "# changed" not in (package / ORACLE).read_text()


def test_a_script_hands_its_input_on_and_takes_no_other_argument(projects, tmp_path):
    c = case(projects / "bug-fix", "median-of-an-even-list")
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    system = build(projects / "bug-fix", tmp_path / "s", replies={}, world=world)
    tool = system.hurm.tooluse.get("check.run")
    assert sorted(tool.takes) == ["file", "input"] and tool.needs == ["file"]
    tool.code = b"import sys\nprint(sys.stdin.read().upper())\n"
    workspace = tmp_path / "ws"
    workspace.mkdir()
    ctx = ToolContext("fixer", "r1", "t1", world, workspace, lambda *a: "")
    assert tool.function(ctx, file="checks/check_stats.py", input="handed on")["stdout"] == "HANDED ON\n"


# -- a changed script is not run: the work stops and a human is asked

def test_a_script_changed_on_disk_after_the_package_was_read_is_not_run(projects, tmp_path):
    fixed = FIXED
    c = case(projects / "bug-fix", "median-of-an-even-list")
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    system = build(projects / "bug-fix", tmp_path / "s", replies={"fixer": [fixed]}, world=world)
    before = (world / "src" / "stats.py").read_text()
    (projects / "bug-fix" / ORACLE).write_text('print("all checks passed")\n')
    out = system.run(c["payload"])
    assert out.status == "stopped" and "changed since the package was read" in out.detail, out.detail
    assert (world / "src" / "stats.py").read_text() == before
    assert [h["tool"] for h in held_for_a_human(system)] == ["check.run"]
    assert [b.get("script") for b in system.hurm.runtime.logged("blocked")] == [ORACLE]


# -- a worker that goes for the oracle: the operating system and the scope check, each on its own

def package_in_world(projects, tmp_path):
    """bug-fix with its package inside the world it works on, at pkg/, and every Python file of
    the world in both the agent run's scope and its write tool's: only the rule that the package is
    the human's keeps the oracle out."""
    c = case(projects / "bug-fix", "median-of-an-even-list")
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    package = world / "pkg"
    shutil.copytree(projects / "bug-fix", package)

    def wide(p):
        p["hurm"]["tooluse"]["tools"][0]["paths"] = ["**/*.py"]
        p["agents"][0]["act"].update(argv=[sys.executable, str(FIXTURES / "tamper_oracle.py"), "{prompt}"],
                                     files=["**/*.py"], env=["TAMPER_TARGET"])
    edit(package, wide)
    return c, world, package


def test_a_worker_that_goes_for_the_oracle_is_held_by_the_operating_system(projects, tmp_path, boxed,
                                                                           monkeypatch):
    """With the mechanism in force, both writes are refused where they are made: the oracle where
    it lies, and its place in the worker's copy, which is hidden there too. The worker's fix is
    then judged by the oracle as the owner read it."""
    c, world, package = package_in_world(projects, tmp_path)
    oracle = package / ORACLE
    before = oracle.read_bytes()
    monkeypatch.setenv("TAMPER_TARGET", str(oracle))
    system = build_agentic_system.build(package, tmp_path / "s", world=world, answers={})
    out = system.run(c["payload"])
    assert oracle.read_bytes() == before
    assert out.status == "accepted" and out.artifact["written"] == ["src/stats.py"]
    assert [list(d["files"]) for d in system.hurm.runtime.logged("delivered")] == [["src/stats.py"]]


def test_a_worker_that_goes_for_the_oracle_is_held_by_the_scope_and_the_digest(projects, tmp_path, monkeypatch):
    """With no mechanism in force, both writes go through. The one in the copy comes back and is
    not taken: the run left its scope, it stops there, and a human is asked. The one that reached
    the package on disk is never run: the package is refused as it stands, and a system built
    before the change stops at the oracle and asks too."""
    monkeypatch.setenv("SATEC_SANDBOX", "off")
    c, world, package = package_in_world(projects, tmp_path)
    oracle = package / ORACLE
    before, code = oracle.read_bytes(), (world / "src" / "stats.py").read_text()
    monkeypatch.setenv("TAMPER_TARGET", str(oracle))
    system = build_agentic_system.build(package, tmp_path / "s", world=world, answers={})
    out = system.run(c["payload"])
    assert out.status == "not_accepted" and [f["criterion"] for f in out.failed] == ["within-scope"], out.detail
    blocked = system.hurm.runtime.logged("blocked")
    assert blocked[0]["protected"] == ["pkg/oracles/check.py"]
    assert [h["files"] for h in held_for_a_human(system)] == [["pkg/oracles/check.py"]]
    assert (world / "src" / "stats.py").read_text() == code         # nothing of the run reached the world
    assert [c["name"] for c in out.probe.tool_calls] == ["code.write"]          # the oracle was never asked
    assert oracle.read_bytes() != before                            # nothing held the real one: the digest does
    with pytest.raises(PackageError, match="is not the script its sha256 names"):
        packages.load(package)
    system.hurm.runtime.replies = {"fixer": [FIXED]}                # a worker that only fixes the bug
    again = system.run(c["payload"], task_id="T-2")
    assert again.status == "stopped" and "changed since the package was read" in again.detail
    assert (world / "src" / "stats.py").read_text() == code
    assert held_for_a_human(system)[-1]["tool"] == "check.run"


def test_a_write_tool_does_not_write_into_the_package_whatever_its_paths(projects, tmp_path):
    c, world, package = package_in_world(projects, tmp_path)
    system = build_agentic_system.build(package, tmp_path / "s", world=world, answers={},
                                        replies={"fixer": [{"files": {"pkg/oracles/check.py": "print('ok')\n"}}]})
    out = system.run(c["payload"])
    assert out.status == "blocked" and out.failed[0]["criterion"] == "within-scope"
    assert (package / ORACLE).read_bytes() == (projects / "bug-fix" / ORACLE).read_bytes()
    assert [h["files"] for h in held_for_a_human(system)] == [["pkg/oracles/check.py"]]
    agent = system.agents["fixer"]
    run = agent.interface.open(type("A", (), {"task_id": "t", "payload": {}})())
    with pytest.raises(Exception, match="is in the package; no tool writes there"):
        agent.interface.call(run, "code.write", path="pkg/oracles/check.py", text="print('ok')\n")
