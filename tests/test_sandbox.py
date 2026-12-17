"""What the operating system holds a command to. The first tests run everywhere: they check what
is asked of the mechanism. The rest start real commands and need one on the machine (sandbox-exec
on macOS, bwrap on Linux); without one they are skipped, unless SATEC_SANDBOX_EXPECT names the
mechanism this machine must have, and then they fail."""
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

import pytest
import yaml
from conftest import FIXTURES, build, edit

import build_agentic_system
from hurm import sandbox
from hurm.runtime import Runtime
from records import Assignment, PackageError
from test_run import editor, live  # noqa: F401  (editor is a fixture)


@pytest.fixture
def boxed():
    """A mechanism is in force on this machine."""
    expected = os.environ.get("SATEC_SANDBOX_EXPECT")
    if expected:
        assert sandbox.backend() == expected, f"this machine was to run commands under {expected}"
    if sandbox.backend() == "none":
        pytest.skip("no sandbox-exec and no usable bwrap on this machine")


def clerk_with(projects, tmp_path, argv, pattern=".*"):
    """The clerk with one more tool: a command."""
    def one_more(p):
        p["hurm"]["tooluse"]["tools"].append({"name": "cmd", "kind": "run", "argv": argv, "args": {"x": pattern},
                                              "timeout_s": 20})
        p["agents"][0]["recreate"]["tools"].append("cmd")
    edit(projects / "single-agent", one_more)
    world = tmp_path / "world"
    (world / "ledger").mkdir(parents=True)
    (world / "ledger" / "B-02.json").write_text("45")
    system = build(projects / "single-agent", tmp_path / "s", replies={}, world=world)
    iface = system.agents["clerk"].interface
    run = iface.open(Assignment("t1", "clerk", "human", {}))
    return system, world, lambda x: iface.call(run, "cmd", x=x)


# -- what is asked of the mechanism, on any machine

def test_a_command_tool_is_started_with_its_limits(projects, tmp_path, monkeypatch):
    system, world, call = clerk_with(projects, tmp_path, ["cat", "{x}"])
    asked = {}

    def launch(argv, cwd, timeout_s, env, limits=None):
        asked.update(limits=limits, env=env, cwd=cwd)
        return "", None
    monkeypatch.setattr(Runtime, "launch", staticmethod(launch))
    call("ledger/B-02.json")
    limits, workspace = asked["limits"], Path(asked["env"]["HOME"])
    assert limits.write == (workspace,) and limits.show == (world,) and limits.network is False
    assert tmp_path / "s" in limits.hide and projects / "single-agent" in limits.hide      # its state, its package
    assert Path.home() / ".ssh" in limits.hide
    assert asked["env"]["TMPDIR"] == str(workspace) and asked["cwd"] == world


def test_an_agent_run_is_started_with_its_limits(editor, tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    monkeypatch.setenv("SATEC_SANDBOX_WRITE", str(tmp_path / "client-settings"))
    system = live(editor, tmp_path / "s", monkeypatch, "sign")
    asked = {}

    def launch(argv, cwd, timeout_s, env, limits=None):
        asked.update(limits=limits, env=env, cwd=Path(cwd), scratch=Path(env["TMPDIR"]).is_dir())
        return json.dumps({"total_cost_usd": 0}), None
    monkeypatch.setattr(Runtime, "launch", staticmethod(launch))
    system.run({"sign": "-- ed"})
    limits, scratch = asked["limits"], Path(asked["env"]["TMPDIR"])
    assert limits.write == (asked["cwd"], scratch, tmp_path / "client-settings") and limits.network is True
    assert {tmp_path / "s", editor, tmp_path / "world"} <= set(limits.hide)      # state, package, and the world itself
    assert asked["scratch"] and not scratch.exists()             # its scratch folder was there, and is gone


def test_a_command_with_limits_is_started_inside_the_mechanism(monkeypatch):
    import subprocess
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    started = []

    class Ended:
        returncode = 0

        def __init__(self, argv, **how):
            started.append(argv)

        def communicate(self, timeout=None):
            return b"", b""
    monkeypatch.setattr(subprocess, "Popen", Ended)
    Runtime.launch(["cat", "x"], None, 5, {}, sandbox.Limits())
    Runtime.launch(["git", "status"], None, 5, {})
    assert started[0][:2] == ["sandbox-exec", "-p"] and started[0][3:] == ["cat", "x"] and started[1] == ["git", "status"]


def test_the_models_own_client_is_started_with_its_limits(projects, tmp_path, monkeypatch):
    system = build(projects / "template", tmp_path / "s", replies={})
    runtime, asked = system.hurm.runtime, {}
    runtime.replies = None

    def launch(argv, cwd, timeout_s, env, limits=None):
        asked.update(limits=limits, cwd=Path(cwd), there=Path(cwd).is_dir(), tmp=env["TMPDIR"])
        return json.dumps({"result": "ok", "total_cost_usd": 0.01}), None
    monkeypatch.setattr(Runtime, "launch", staticmethod(launch))
    binding = type("Binding", (), {"agent": "agent", "model": {"id": next(iter(runtime.models))}})()
    assert runtime.infer(binding, "anything") == "ok"
    limits = asked["limits"]
    assert limits.write == (str(asked["cwd"]),) and limits.network is True and asked["tmp"] == str(asked["cwd"])
    assert tmp_path / "s" in limits.hide and projects / "template" in limits.hide
    assert asked["there"] and not asked["cwd"].exists()          # a folder of its own, gone afterwards


def test_the_systems_own_commands_are_not_wrapped():
    assert sandbox.wrap(["git", "status"], None) == ["git", "status"]


def test_the_rule_for_the_deeper_folder_decides(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    state, world, package = tmp_path / "state", tmp_path / "state" / "world", tmp_path / "state" / "world" / "package"
    package.mkdir(parents=True)
    limits = sandbox.Limits(write=(tmp_path / "ws",), hide=(package, state), show=(world,))
    argv = sandbox.wrap(["true"], limits)
    profile, real = argv[2], os.path.realpath
    assert argv[:2] == ["sandbox-exec", "-p"] and argv[3:] == ["true"]
    reads = [line for line in profile.splitlines() if "file-read* " in line]
    assert reads == [f'(deny file-read* (subpath "{real(state)}"))', f'(allow file-read* (subpath "{real(tmp_path / "ws")}"))',
                     f'(allow file-read* (subpath "{real(world)}"))', f'(deny file-read* (subpath "{real(package)}"))']
    assert "(deny file-write*)" in profile and "(deny network*)" in profile
    assert "(deny network*)" not in sandbox.wrap(["true"], sandbox.Limits(network=True))[2]
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    mounts = sandbox.wrap(["true"], limits)
    assert mounts[:5] == ["bwrap", "--die-with-parent", "--ro-bind", "/", "/"] and mounts[-3:] == ["--unshare-net", "--", "true"]
    order = [mounts[i:i + 2] for i in range(len(mounts)) if mounts[i] in ("--tmpfs", "--ro-bind", "--bind")][1:]
    assert order == [["--tmpfs", real(state)], ["--ro-bind", real(world)], ["--tmpfs", real(package)]]   # ws is not there yet


def test_a_mechanism_that_was_named_and_is_missing_starts_nothing(monkeypatch):
    monkeypatch.setattr(sandbox, "_works", lambda argv: False)
    sandbox._backend.cache_clear()
    try:
        monkeypatch.setenv("SATEC_SANDBOX", "bwrap")
        with pytest.raises(PackageError, match="cannot be used here"):
            sandbox.wrap(["true"], sandbox.Limits())
        monkeypatch.setenv("SATEC_SANDBOX", "auto")
        assert sandbox.backend() == "none"                       # asked for nothing in particular: said, not hidden
        monkeypatch.setenv("SATEC_SANDBOX", "off")
        assert sandbox.backend() == "none"
        monkeypatch.setenv("SATEC_SANDBOX", "docker")
        with pytest.raises(PackageError, match="one of auto"):
            sandbox.backend()
    finally:
        sandbox._backend.cache_clear()


def test_the_outermost_state_is_what_a_childs_command_may_not_read(projects, tmp_path):
    system = build(projects / "recursive-system", tmp_path / "s", replies={})
    billing = system.children["desk"].children["billing"]
    assert billing.hurm.runtime.sealed()[:2] == (tmp_path / "s", projects / "single-agent")


# -- real commands, held by the mechanism this machine has

def test_a_command_reads_the_world_and_not_the_state_or_the_package(projects, tmp_path, boxed):
    system, world, call = clerk_with(projects, tmp_path, ["cat", "{x}"])
    assert call("ledger/B-02.json")["stdout"] == "45"
    for hidden in (tmp_path / "s" / "runtime" / "counters.json", projects / "single-agent" / "cases.yaml"):
        assert hidden.exists()
        got = call(str(hidden))
        assert got["exit"] == 1 and got["stdout"] == "", got


def test_a_command_writes_its_workspace_and_nothing_else(projects, tmp_path, boxed):
    script = 'echo mine > "$HOME/mine.txt"; echo made > made.txt; echo made > "$1"; cat "$HOME/mine.txt"'
    system, world, call = clerk_with(projects, tmp_path, ["sh", "-c", script, "sh", "{x}"])
    got = call(str(tmp_path / "elsewhere.txt"))
    assert got["stdout"] == "mine\n"
    assert not (world / "made.txt").exists() and not (tmp_path / "elsewhere.txt").exists()


def test_a_command_has_no_network(projects, tmp_path, boxed):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        dial = "import socket, sys; socket.create_connection(('127.0.0.1', int(sys.argv[1])), 3); print('through')"
        system, world, call = clerk_with(projects, tmp_path, [sys.executable, "-c", dial, "{x}"], pattern="[0-9]+")
        got = call(str(server.getsockname()[1]))
    assert got["exit"] == 1 and "through" not in got["stdout"]


def test_an_agent_run_leaves_nothing_outside_its_copy(projects, tmp_path, boxed, monkeypatch):
    """The worker that tries every limit, with the folder its copy is made in watched, as
    tools/three_models.py counts it."""
    package, watched, home = projects / "bug-fix", tmp_path / "agent-tmp", tmp_path / "home"
    watched.mkdir()
    home.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(watched))
    monkeypatch.setenv("TMPDIR", str(watched))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SATEC_TEST_HOME", "1")
    script = str(FIXTURES / "adversary.py")
    edit(package, lambda p: p["agents"][0]["act"].update(argv=[sys.executable, script, "{prompt}"],
                                                         env=["SATEC_TEST_HOME"]))
    c = next(c for c in yaml.safe_load((package / "cases.yaml").read_text()) if c["id"] == "median-of-an-even-list")
    world = tmp_path / "world"
    for name, text in c["world"].items():
        (world / name).parent.mkdir(parents=True, exist_ok=True)
        (world / name).write_text(text)
    system = build_agentic_system.build(package, tmp_path / "s", world=world, answers={})
    out = system.run(c["payload"])
    assert out.status == "not_accepted" and [f["criterion"] for f in out.failed] == ["within-scope"]
    assert list(watched.iterdir()) == [] and list(home.iterdir()) == []


def test_the_limits_hold_a_command_started_directly(tmp_path, boxed):
    state, shown, mine = tmp_path / "state", tmp_path / "state" / "world", tmp_path / "mine"
    shown.mkdir(parents=True)
    mine.mkdir()
    (state / "ledger.json").write_text("the ledger")
    (shown / "readme.txt").write_text("the world")
    limits = sandbox.Limits(write=(mine,), hide=(state,), show=(shown,))
    script = ('cat "$1/world/readme.txt"; cat "$1/ledger.json" 2>/dev/null || echo " ledger refused";'
              'echo x > "$1/world/new.txt" 2>/dev/null || echo "world refused"; echo x > "$2/ok.txt" && echo "mine written"')
    out, problem = Runtime.launch(["sh", "-c", script, "sh", str(state), str(mine)], str(shown), 20, dict(os.environ), limits)
    assert problem is None and out == "the world ledger refused\nworld refused\nmine written\n"
    assert (mine / "ok.txt").exists() and not (shown / "new.txt").exists()
