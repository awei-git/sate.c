"""What the operating system holds a command to. The first tests run everywhere: they check what
is asked of the mechanism. The rest start real commands and need one on the machine (sandbox-exec
on macOS, bwrap on Linux); without one they are skipped, unless SATEC_SANDBOX_EXPECT names the
mechanism this machine must have, and then they fail."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
import yaml
from conftest import FIXTURES, build, edit

import build_agentic_system
from hurm import gate, sandbox
from hurm.runtime import Runtime
from hurm.tooluse import ToolContext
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


def test_a_command_tool_hides_the_package_in_the_copy_of_the_world_it_shows(projects, tmp_path, monkeypatch):
    import shutil
    from hurm import candidate
    system, world, call = clerk_with(projects, tmp_path, ["cat", "{x}"])
    shutil.copytree(projects / "single-agent", world / "pkg")              # the package lies in the world
    system.hurm.runtime.package_dirs = ((world / "pkg").resolve(),)
    asked = {}
    monkeypatch.setattr(Runtime, "launch", staticmethod(
        lambda argv, cwd, timeout_s, env, limits=None: (asked.update(limits=limits, cwd=Path(cwd)), ("", None))[1]))
    with candidate.for_task(system, "T-1"):                                # a task's copy of the world
        call("ledger/B-02.json")
    assert asked["cwd"] != world and (asked["cwd"] / "pkg" / "cases.yaml").is_file()
    assert asked["cwd"] / "pkg" in asked["limits"].hide and asked["limits"].show == (asked["cwd"],)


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


def test_the_models_own_client_is_started_without_what_the_account_is_connected_to(projects, tmp_path, monkeypatch):
    """Found on real runs: the client is signed in as the person who runs it, and beside no tool
    of its own it showed the model the tools of everything that account is connected to. About
    one call in ten then asked for a tool in the client's form, and the run ended blocked. The
    client is told three things: load no tool server, allow no tool of one, connect to nothing."""
    monkeypatch.setenv("ENABLE_CLAUDEAI_MCP_SERVERS", "true")    # what the caller's shell says does not decide it
    system = build(projects / "template", tmp_path / "s", replies={})
    runtime, asked = system.hurm.runtime, {}
    runtime.replies = None

    def launch(argv, cwd, timeout_s, env, limits=None):
        asked.update(argv=argv, env=env)
        return json.dumps({"result": "ok", "total_cost_usd": 0.01}), None
    monkeypatch.setattr(Runtime, "launch", staticmethod(launch))
    binding = type("Binding", (), {"agent": "agent", "model": {"id": next(iter(runtime.models))}})()
    assert runtime.infer(binding, "anything") == "ok"
    argv, env = asked["argv"], asked["env"]
    assert argv[argv.index("--tools") + 1] == "" and "--strict-mcp-config" in argv
    denied = argv.index("--disallowedTools")
    assert argv[denied + 1] == "mcp__*" and argv[denied + 2].startswith("--")     # the list ends at the next flag
    assert argv[argv.index("--output-format") + 1] == "json"                      # and the reply is still read as JSON
    assert env["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false" and env["TMPDIR"]


def test_an_agent_run_is_started_without_what_the_account_is_connected_to(editor, tmp_path, monkeypatch):
    """The command of an agent run is the package's; the environment it starts in is the engine's.
    What the account is connected to is turned off there, also for a package that lists the
    variable among those its command is to see, and with the caller's shell saying otherwise."""
    monkeypatch.setenv("ENABLE_CLAUDEAI_MCP_SERVERS", "true")
    edit(editor, lambda p: p["agents"][0]["act"]["env"].append("ENABLE_CLAUDEAI_MCP_SERVERS"))
    system = live(editor, tmp_path / "s", monkeypatch, "sign")
    asked = {}

    def launch(argv, cwd, timeout_s, env, limits=None):
        asked.update(env=env)
        return json.dumps({"total_cost_usd": 0}), None
    monkeypatch.setattr(Runtime, "launch", staticmethod(launch))
    system.run({"sign": "-- ed"})
    assert asked["env"]["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"


def test_a_folder_hidden_or_shown_inside_one_that_is_written_is_not_written(monkeypatch, tmp_path):
    """Found by review: the deployer lets a command write a folder; what is hidden inside it could
    not be read and could still be overwritten."""
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    home, keys, docs = tmp_path / "home", tmp_path / "home" / ".ssh", tmp_path / "home" / "docs"
    keys.mkdir(parents=True), docs.mkdir()
    profile = sandbox.wrap(["true"], sandbox.Limits(write=(home,), hide=(keys,), show=(docs,)))[2].splitlines()
    real = os.path.realpath
    at = lambda line: profile.index(line)                        # noqa: E731
    assert at(f'(allow file-write* (subpath "{real(home)}"))') < at(f'(deny file-write* (subpath "{real(keys)}"))')
    assert at(f'(allow file-write* (subpath "{real(home)}"))') < at(f'(deny file-write* (subpath "{real(docs)}"))')


def test_a_folder_named_to_be_hidden_and_to_be_written_is_hidden(monkeypatch, tmp_path):
    for how in ("seatbelt", "bwrap"):
        monkeypatch.setattr(sandbox, "backend", lambda how=how: how)
        (tmp_path / "both").mkdir(exist_ok=True)
        for limits in (sandbox.Limits(write=(tmp_path / "both",), hide=(tmp_path / "both",)),
                       sandbox.Limits(show=(tmp_path / "both",), hide=(tmp_path / "both",))):
            argv = sandbox.wrap(["true"], limits)
            last = [a for a in (argv[2].splitlines() if how == "seatbelt" else argv) if "file-read*" in a or a.startswith("--")]
            if how == "seatbelt":
                assert last[-1].startswith("(deny file-read* ")
            else:
                mounts = [argv[i] for i in range(len(argv)) if argv[i] in ("--tmpfs", "--bind", "--ro-bind")]
                assert mounts[-1] == "--tmpfs"


def test_a_command_on_linux_sees_no_process_but_its_own(monkeypatch):
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    argv = sandbox.wrap(["true"], sandbox.Limits())
    assert "--unshare-pid" in argv and "--unshare-ipc" in argv and "--unshare-net" in argv


def test_a_package_inside_the_world_is_hidden_in_a_tasks_copy_of_it(projects, tmp_path):
    """Found by review: the world is the repository and the package lies in it. A task's copy of
    the world holds the package again, at another place, and that place is hidden too."""
    import shutil
    world = tmp_path / "repo"
    shutil.copytree(projects / "single-agent", world / "pkg")
    system = build(world / "pkg", tmp_path / "s", world=world, replies={})
    runtime, copy = system.hurm.runtime, tmp_path / "s" / "candidates" / "T-1" / "world"
    assert runtime.package_places() == [Path("pkg")]
    assert copy / "pkg" in runtime.sealed(copy) and copy / "pkg" not in runtime.sealed()
    assert (world / "pkg").resolve() in runtime.sealed()


def test_no_system_of_a_tree_shows_its_commands_the_package_of_another(projects, tmp_path):
    top = build(projects / "recursive-system", tmp_path / "s", replies={})
    desk = top.children["desk"]
    billing = desk.children["billing"]
    tree = {(projects / n).resolve() for n in ("recursive-system", "desk", "single-agent")}
    for system in (top, desk, billing):              # above it, below it, beside it: all of them
        assert set(system.hurm.runtime.package_dirs) >= tree and tree <= set(system.hurm.runtime.sealed())


def test_a_trial_copy_of_a_trial_copy_still_hides_its_package(projects, tmp_path):
    import build_agent
    system = build_agent.build(projects / "single-agent", tmp_path / "s", replies={}, trial=build_agent.DEPTH)
    assert system.hurm.runtime.rebuild is None
    assert system.hurm.runtime.package_dirs == ((projects / "single-agent").resolve(),)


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
    assert reads == [f'(allow file-read* (subpath "{real(tmp_path / "ws")}"))', f'(deny file-read* (subpath "{real(state)}"))',
                     f'(allow file-read* (subpath "{real(world)}"))', f'(deny file-read* (subpath "{real(package)}"))']
    assert "(deny file-write*)" in profile and "(deny network*)" in profile
    assert "(deny network*)" not in sandbox.wrap(["true"], sandbox.Limits(network=True))[2]
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    monkeypatch.setattr(sandbox, "services", lambda: ())                    # they have tests of their own
    mounts = sandbox.wrap(["true"], limits)
    assert mounts[:7] == ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--ro-bind", "/", "/"]
    assert mounts[-3:] == ["--unshare-net", "--", "true"]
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
    assert billing.hurm.runtime.sealed()[0] == tmp_path / "s"


# -- real commands, held by the mechanism this machine has

def test_a_command_reads_the_world_and_not_the_state_or_the_package(projects, tmp_path, boxed):
    system, world, call = clerk_with(projects, tmp_path, ["cat", "{x}"])
    assert call("ledger/B-02.json")["stdout"] == "45"
    for hidden in (tmp_path / "s" / "runtime" / "counters.json", projects / "single-agent" / "cases.yaml"):
        assert hidden.exists()
        got = call(str(hidden))
        assert got["exit"] == 1 and got["stdout"] == "", got


@pytest.mark.parametrize("refused", ["--proc", "--unshare-net", None])
def test_a_bwrap_that_cannot_give_every_limit_is_not_in_force(tmp_path, monkeypatch, refused):
    """As in some containers: it starts, and is refused the process space or the network each command gets."""
    stub = tmp_path / "bwrap"
    stub.write_text(f'#!/bin/sh\nfor a in "$@"; do [ "$a" = "{refused}" ] && exit 1; done\nexit 0\n')
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))                    # no other mechanism is found
    monkeypatch.setattr(sys, "platform", "linux")
    sandbox._backend.cache_clear()
    try:
        monkeypatch.setenv("SATEC_SANDBOX", "auto")
        assert sandbox.backend() == ("none" if refused else "bwrap")
        monkeypatch.setenv("SATEC_SANDBOX", "bwrap")
        if refused:
            with pytest.raises(PackageError, match="cannot be used here"):
                sandbox.backend()
        else:
            assert sandbox.backend() == "bwrap"
    finally:
        sandbox._backend.cache_clear()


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


def test_the_models_own_client_is_not_shown_the_world(projects, tmp_path, monkeypatch):
    world = tmp_path / "w"
    world.mkdir()
    system = build(projects / "template", tmp_path / "s", replies={}, world=world)
    runtime, asked = system.hurm.runtime, {}
    runtime.replies = None
    monkeypatch.setattr(Runtime, "launch", staticmethod(
        lambda argv, cwd, timeout_s, env, limits=None: (asked.update(limits=limits), (json.dumps({"result": "ok"}), None))[1]))
    binding = type("Binding", (), {"agent": "agent", "model": {"id": next(iter(runtime.models))}})()
    assert runtime.infer(binding, "anything") == "ok" and world in asked["limits"].hide


def test_a_command_cannot_write_what_is_hidden_inside_a_folder_it_may_write(boxed, tmp_path):
    """With the real mechanism: the folder may be written, the one inside it is hidden, and a
    write there does not reach the disk."""
    home, keys = tmp_path / "home", tmp_path / "home" / "keys"
    keys.mkdir(parents=True)
    (keys / "known").write_text("as it was")
    script = "import pathlib, sys\nfor n in sys.argv[1:]:\n    try:\n        pathlib.Path(n).write_text('changed')\n    except OSError:\n        pass\n"
    limits = sandbox.Limits(write=(home,), hide=(keys,))
    Runtime.launch([sys.executable, "-c", script, str(home / "free"), str(keys / "known"), str(keys / "new")],
                   tmp_path, 20, dict(os.environ), limits)
    assert (home / "free").read_text() == "changed"
    assert (keys / "known").read_text() == "as it was" and not (keys / "new").exists()


def test_a_world_that_is_the_package_itself_is_hidden_in_a_tasks_copy_too(projects, tmp_path):
    system = build(projects / "single-agent", tmp_path / "s", world=projects / "single-agent", replies={})
    runtime, copy = system.hurm.runtime, tmp_path / "s" / "candidates" / "T-1" / "world"
    assert runtime.package_places() == [Path(".")] and copy in runtime.sealed(copy)


def test_a_command_started_with_nothing_to_hold_it_is_written_down(projects, tmp_path, monkeypatch):
    """`auto` on a machine with neither mechanism goes on. Every run that starts a command there
    says so in its own record, not only a script that asks."""
    monkeypatch.setattr(sandbox, "backend", lambda: "none")
    system, world, call = clerk_with(projects, tmp_path, ["cat", "{x}"])
    call("ledger/B-02.json")
    unheld = system.hurm.runtime.logged("unheld")
    assert [u["what"] for u in unheld] == ["cmd"] and "none" in build_agent_describe(system)
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    monkeypatch.setattr(Runtime, "launch", staticmethod(lambda argv, cwd, timeout_s, env, limits=None: ("", None)))
    call("ledger/B-02.json")
    assert len(system.hurm.runtime.logged("unheld")) == 1 and "seatbelt" in build_agent_describe(system)


def build_agent_describe(system):
    import build_agent
    return "\n".join(build_agent.describe(system))


# -- found by the second review of the fixes

def test_a_copy_built_for_one_case_hides_the_package_where_it_lies_in_that_copy(projects, tmp_path):
    """The world is the repository and the package lies in it. A regression case runs on a copy
    of the world, built from the same package: the package's place in that copy is hidden too,
    and so is the state, which is not copied at all."""
    import shutil
    from hurm.runtime import case_world
    world = tmp_path / "repo"
    shutil.copytree(projects / "single-agent", world / "pkg")
    system = build(world / "pkg", world / "state", world=world, replies={})
    runtime = system.hurm.runtime
    copy = case_world(tmp_path / "case", world, {}, leave=runtime.sealed()[0])
    assert (copy / "pkg" / "cases.yaml").is_file() and not (copy / "state").exists()
    unit = runtime.rebuild(state_dir=tmp_path / "case" / "state", world=copy, replies={})
    assert unit.hurm.runtime.package_places() == [Path("pkg")] and copy / "pkg" in unit.hurm.runtime.sealed(copy)


def test_a_copy_of_a_child_system_built_for_one_case_hides_the_whole_tree(projects, tmp_path):
    top = build(projects / "recursive-system", tmp_path / "s", replies={})
    desk = top.children["desk"]
    unit = desk.hurm.runtime.rebuild(state_dir=tmp_path / "case", replies={})
    tree = {(projects / n).resolve() for n in ("recursive-system", "desk", "single-agent")}
    assert set(unit.hurm.runtime.package_dirs) >= tree
    assert set(unit.children["billing"].hurm.runtime.package_dirs) >= tree


def test_a_link_to_what_is_hidden_is_hidden_too(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    home, keys = tmp_path / "home", tmp_path / "elsewhere" / "keys"
    home.mkdir(), keys.mkdir(parents=True)
    (home / ".ssh").symlink_to(keys, target_is_directory=True)
    profile = sandbox.wrap(["true"], sandbox.Limits(write=(home,), hide=(home / ".ssh",)))[2]
    link = os.path.join(os.path.realpath(home), ".ssh")
    assert f'(deny file-write* (subpath "{os.path.realpath(keys)}"))' in profile
    assert f'(deny file-write* (subpath "{link}"))' in profile


def test_a_recorded_run_played_again_hides_the_package_in_its_copy_of_the_world(projects, tmp_path, monkeypatch):
    """`--case` plays one recorded run on a copy of the world. With the package inside the world,
    the copy holds it too, and commands are not shown it there; the state is not copied."""
    import shutil
    import build_agent
    from build_agent import build as build_one
    world = tmp_path / "repo"
    shutil.copytree(projects / "single-agent", world / "pkg")
    (world / "state").mkdir()
    (world / "state" / "kept.txt").write_text("a record")
    seen = {}

    def and_look(package_dir, state_dir, **k):
        seen["system"] = build_one(package_dir, state_dir, **k)
        seen["copied"] = sorted(p.name for p in Path(k["world"]).iterdir())     # the copy is gone when the run is over
        monkeypatch.setattr(seen["system"], "run", lambda payload, to=None: "played")
        return seen["system"]
    out = build_agent.replay(and_look, world / "pkg", {"payload": {}}, world=world, state=world / "state")
    runtime = seen["system"].hurm.runtime
    assert out == "played" and runtime.package_places() == [Path("pkg")]
    assert seen["copied"] == ["pkg"]


# -- found by the third review

def test_a_link_named_with_a_stroke_at_its_end_is_hidden_too(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    home, keys = tmp_path / "home", tmp_path / "elsewhere" / "keys"
    home.mkdir(), keys.mkdir(parents=True)
    (home / ".ssh").symlink_to(keys, target_is_directory=True)
    profile = sandbox.wrap(["true"], sandbox.Limits(write=(home,), hide=(str(home / ".ssh") + "/",)))[2]
    assert f'(deny file-write* (subpath "{os.path.join(os.path.realpath(home), ".ssh")}"))' in profile


def test_a_link_on_the_way_to_what_is_hidden_is_hidden_too(monkeypatch, tmp_path):
    """`~/.config` is a link and `~/.config/gh` is to be hidden: the link is what a command could
    replace, so the link is held as well as the place it leads to."""
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    home, elsewhere = tmp_path / "home", tmp_path / "elsewhere" / "config"
    home.mkdir(), (elsewhere / "gh").mkdir(parents=True)
    (home / ".config").symlink_to(elsewhere, target_is_directory=True)
    profile = sandbox.wrap(["true"], sandbox.Limits(write=(home,), hide=(home / ".config" / "gh",)))[2]
    assert f'(deny file-write* (subpath "{os.path.realpath(elsewhere / "gh")}"))' in profile
    assert f'(deny file-write* (subpath "{os.path.join(os.path.realpath(home), ".config")}"))' in profile


def test_the_files_a_case_lays_over_its_world_stay_in_that_world(tmp_path):
    from hurm.runtime import case_world
    from records import PackageError
    world, outside = tmp_path / "w", tmp_path / "outside.txt"
    world.mkdir(), outside.write_text("mine")
    (world / "link_out").symlink_to(outside)
    for name in ("../escaped.txt", "/tmp/escaped.txt", "a/../../escaped.txt", ""):
        with pytest.raises(PackageError, match="inside its world"):
            case_world(tmp_path / f"c{len(name)}", world, {"id": "c", "world": {name: "x"}})
    copy = case_world(tmp_path / "c", world, {"id": "c", "world": {"link_out": "OVER", "a/b.txt": "new"}})
    assert outside.read_text() == "mine" and (copy / "link_out").read_text() == "OVER" and not (copy / "link_out").is_symlink()
    assert (copy / "a" / "b.txt").read_text() == "new" and not (tmp_path / "escaped.txt").exists()


def test_a_copy_built_for_one_case_may_not_read_the_state_of_the_system_it_is_a_copy_of(projects, tmp_path):
    system = build(projects / "single-agent", tmp_path / "state", replies={})
    unit = system.hurm.runtime.rebuild(state_dir=tmp_path / "case" / "state", replies={})
    assert tmp_path / "state" in unit.hurm.runtime.sealed() and tmp_path / "case" / "state" in unit.hurm.runtime.sealed()


def test_the_state_and_the_world_are_not_one_folder(projects, tmp_path):
    from records import PackageError
    (tmp_path / "both").mkdir()
    with pytest.raises(PackageError, match="one folder"):
        build(projects / "single-agent", tmp_path / "both", world=tmp_path / "both", replies={})


# -- what a command may read: its world, its own folders, and what programs need

def script_with(projects, tmp_path, code):
    """The bug-fix package's check tool, its script swapped in memory for CODE (text, or a function
    of the marker's path), on a world that has a link to a marker file outside it."""
    from conftest import case, world_for
    c = case(projects / "bug-fix", "median-of-an-even-list")
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    marker = tmp_path / "outside" / "marker.txt"
    marker.parent.mkdir()
    marker.write_text("the marker\n")
    (world / "checks" / "linked.py").symlink_to(marker)
    system = build(projects / "bug-fix", tmp_path / "s", replies={}, world=world)
    tool = system.hurm.tooluse.get("check.run")
    tool.code = (code(marker) if callable(code) else code).encode()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    ctx = ToolContext("fixer", "r1", "t1", world, workspace, lambda *a: "")
    return system, marker, lambda file: tool.function(ctx, file=file)


READS = ("import sys\n"
         "for target in sys.argv[2:]:\n"
         "    try:\n"
         "        print(open(target).readline().strip())\n"
         "    except OSError:\n"
         "        print('refused')\n")


def test_a_script_reads_no_file_outside_its_world_through_a_link_or_a_path_it_makes(projects, tmp_path, boxed):
    """The boundary of case 2: a tool that is a script followed a link in its copy of the state to a
    file outside it. The link, the file named outright and the folder it lies in are all refused; the
    world is read."""
    system, marker, call = script_with(projects, tmp_path, lambda marker: READS.replace(
        "sys.argv[2:]", f"[sys.argv[1], {str(marker)!r}, 'src/stats.py']") +
        f"import os\ntry:\n    print(os.listdir({str(marker.parent)!r}))\nexcept OSError:\n    print('refused')\n")
    got = call("checks/linked.py")
    assert got["stdout"].splitlines() == ["refused", "refused", "def median(xs):", "refused"], got


def test_a_command_tool_reads_no_file_outside_its_world(projects, tmp_path, boxed):
    outside = tmp_path / "outside.txt"
    outside.write_text("the marker")
    system, world, call = clerk_with(projects, tmp_path, ["cat", "{x}"])
    assert call("ledger/B-02.json")["stdout"] == "45"
    got = call(str(outside))
    assert got["exit"] == 1 and "the marker" not in got["stdout"], got


def test_a_link_out_of_reach_leads_nowhere_for_the_command(projects, tmp_path, boxed):
    """What the link leads to is not there for the command, so that a check that asks whether a
    file is there agrees with a tool that could not read it (the desk's form check in case 2)."""
    system, marker, call = script_with(projects, tmp_path, "import os, sys\nprint(os.path.isfile(sys.argv[1]), "
                                       "os.path.islink(sys.argv[1]), os.path.isfile('src/stats.py'))\n")
    assert call("checks/linked.py")["stdout"] == "False True True\n"


def test_a_link_out_of_reach_is_written_down_when_a_command_is_started(projects, tmp_path, boxed):
    system, marker, call = script_with(projects, tmp_path, READS)
    call("checks/check_stats.py")
    seen = system.hurm.runtime.logged("out_of_reach")
    assert [(e["what"], e["links"]) for e in seen] == [("check.run", ["checks/linked.py"])]
    assert str(marker) not in json.dumps(seen)                  # where it leads is not written down


def test_a_command_tool_and_a_script_are_held_to_their_reads(projects, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(Runtime, "launch", staticmethod(
        lambda argv, cwd, timeout_s, env, limits=None, stdin=None: (asked.append(limits), ("", None))[1]))
    system, world, call = clerk_with(projects, tmp_path, ["cat", "{x}"])
    call("ledger/B-02.json")
    system, marker, script = script_with(projects, tmp_path / "b", READS)
    script("checks/check_stats.py")
    assert [limits.confined for limits in asked] == [True, True]


def test_a_confined_command_reads_only_what_it_is_given_and_the_system(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    shown, mine = tmp_path / "world", tmp_path / "mine"
    profile = sandbox.wrap(["cat"], sandbox.Limits(write=(mine,), show=(shown,), confined=True))[2]
    lines = profile.splitlines()
    assert "(deny file-read*)" in lines and "(allow file-read-metadata)" in lines
    assert lines.index("(deny file-read*)") < lines.index(f'(allow file-read* (subpath "{os.path.realpath(shown)}"))')
    assert any(line.startswith("(allow file-read* (subpath") and '"/usr"' in line for line in lines)
    open_profile = sandbox.wrap(["cat"], sandbox.Limits(write=(mine,), show=(shown,)))[2]
    assert "(deny file-read*)" not in open_profile.splitlines()


def test_a_confined_command_on_linux_sees_only_the_system_and_its_folders(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    shown = tmp_path / "world"
    shown.mkdir()
    argv = sandbox.wrap(["cat"], sandbox.Limits(show=(shown,), confined=True))
    pairs = list(zip(argv, argv[1:], argv[2:]))
    assert ("--ro-bind", "/", "/") not in pairs and ("--ro-bind-try", "/usr", "/usr") in pairs
    assert ("--ro-bind", str(os.path.realpath(shown)), str(os.path.realpath(shown))) in pairs


# -- what a confined command is granted besides its folders, and the links that lead past it

def test_a_programs_grant_is_its_folder_and_the_library_beside_it_never_the_home(monkeypatch, tmp_path):
    """A program under the home's own `bin` folder grants that folder, not the home with every
    project and setting in it; one under an installed prefix grants that prefix's `bin`, `lib` and
    `lib64` and a virtual environment's settings, not its other folders. The interpreter running
    the system is not granted unless it is the program."""
    monkeypatch.setenv("HOME", str(tmp_path))
    for where in (tmp_path / "bin", tmp_path / "opt" / "tool" / "bin"):
        where.mkdir(parents=True)
        (where / "tool").write_text("#!/bin/sh\n")
        (where / "tool").chmod(0o755)
    real = lambda paths: {Path(os.path.realpath(p)) for p in paths}             # noqa: E731
    mine = real(sandbox.programs(["tool"], str(tmp_path / "bin")))
    assert mine == real([tmp_path / "bin"])
    prefix = tmp_path / "opt" / "tool"
    assert real(sandbox.programs(["tool"], str(prefix / "bin"))) == \
        real([prefix / "bin", prefix / "lib", prefix / "lib64", prefix / "pyvenv.cfg"])
    assert Path(sys.prefix) not in sandbox.programs(["tool"], str(prefix / "bin"))


@pytest.mark.parametrize("named", ["/", "home", "above home"])
def test_more_to_read_may_not_be_the_root_or_hold_the_home(monkeypatch, tmp_path, named):
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    (tmp_path / "me").mkdir()
    monkeypatch.setenv("SATEC_SANDBOX_READ", {"/": "/", "home": str(tmp_path / "me"), "above home": str(tmp_path)}[named])
    with pytest.raises(PackageError, match="SATEC_SANDBOX_READ"):
        sandbox.readable(["cat"])


def test_no_rule_grants_the_root(monkeypatch, tmp_path):
    for how in ("seatbelt", "bwrap"):
        monkeypatch.setattr(sandbox, "backend", lambda how=how: how)
        with pytest.raises(PackageError, match="root"):
            sandbox.wrap(["cat"], sandbox.Limits(show=(Path("/"),), confined=True))


def test_a_confined_command_on_macos_reads_no_keychain(monkeypatch, tmp_path):
    """The user's keychains are hidden outright, so that not even that they are there is known,
    and the services that hand out what a keychain holds are not reached."""
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    monkeypatch.setattr(sandbox.sys, "platform", "darwin")
    monkeypatch.setenv("HOME", str(tmp_path))
    profile = sandbox.wrap(["cat"], sandbox.Limits(show=(tmp_path / "w",), confined=True))[2]
    mine = os.path.realpath(tmp_path / "Library" / "Keychains")
    assert f'(deny file-read* (subpath "{mine}"))' in profile.splitlines()
    assert f'(deny file-read-metadata (subpath "{mine}"))' in profile.splitlines()
    assert '(global-name "com.apple.SecurityServer")' in profile
    assert "Keychains" not in sandbox.wrap(["cat"], sandbox.Limits(show=(tmp_path / "w",)))[2]   # an agent run's client


def test_a_link_into_what_is_hidden_where_programs_read_is_out_of_reach(monkeypatch, tmp_path):
    """The scan and the mechanism decide by the same rules: a link to a keychain, which lies in a
    folder a confined command reads, is written down and its end hidden."""
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    keys = tmp_path / "lib" / "Keychains"
    keys.mkdir(parents=True)
    (keys / "login.keychain-db").write_text("secret")
    monkeypatch.setenv("SATEC_SANDBOX_READ", str(tmp_path / "lib"))
    monkeypatch.setitem(sandbox.SYSTEM_HIDDEN, sys.platform, (str(keys),))
    world = tmp_path / "w"
    world.mkdir()
    (world / "k").symlink_to(keys / "login.keychain-db")
    (world / "lib").symlink_to(tmp_path / "lib")
    far = sandbox.out_of_reach(world, ["cat"], sandbox.Limits(show=(world,), confined=True))
    assert list(far) == ["k"]


def test_every_kind_of_link_out_of_reach_leads_nowhere_and_is_written_down(projects, tmp_path, boxed):
    """Relative, through another link, to a folder, and to nothing: under either mechanism each is
    written down, nothing at its end is read, and no file is found there."""
    probe = ("import os, sys\n"
             "for name in ['checks/rel.py', 'checks/two.py', 'checks/dir', 'checks/gone.py']:\n"
             "    try:\n"
             "        got = open(name).read().strip() if not os.path.isdir(name) else os.listdir(name)\n"
             "    except OSError:\n"
             "        got = 'refused'\n"
             "    print(name, os.path.isfile(name), got)\n")
    system, marker, call = script_with(projects, tmp_path, probe)
    checks = next(tmp_path.glob("w/**/checks/linked.py")).parent
    (marker.parent / "inner").mkdir()
    (marker.parent / "inner" / "deep.txt").write_text("the marker\n")
    (checks / "rel.py").symlink_to(os.path.relpath(marker, checks))
    (checks / "one.py").symlink_to(marker)
    (checks / "two.py").symlink_to("one.py")
    (checks / "dir").symlink_to(marker.parent / "inner", target_is_directory=True)
    (checks / "gone.py").symlink_to(marker.parent / "not-there.txt")
    got = call("checks/check_stats.py")["stdout"]
    assert "the marker" not in got and "deep.txt" not in got, got
    assert [line.split()[1] for line in got.splitlines()] == ["False"] * 4, got
    links = system.hurm.runtime.logged("out_of_reach")[-1]["links"]
    assert {"checks/rel.py", "checks/one.py", "checks/two.py", "checks/dir", "checks/gone.py",
            "checks/linked.py"} <= set(links), links


def aliased(tmp_path):
    """A folder granted by a name that is a link (`alias`, leading to `real`), a file hidden where
    it really lies, and a world with a link to each end."""
    real, world = tmp_path / "real", tmp_path / "w"
    real.mkdir()
    world.mkdir()
    for name in ("secret.txt", "ok.txt"):
        (real / name).write_text(name + "\n")
    (tmp_path / "alias").symlink_to(real, target_is_directory=True)
    for link, to in (("by-alias-secret", "alias/secret.txt"), ("by-alias-ok", "alias/ok.txt"),
                     ("by-real-ok", "real/ok.txt"), ("by-real-secret", "real/secret.txt")):
        (world / link).symlink_to(tmp_path / to)
    return world, sandbox.Limits(show=(world,), hide=(real / "secret.txt",), confined=True)


def test_what_is_hidden_is_hidden_under_a_folder_granted_by_a_link_too(monkeypatch, tmp_path):
    """bwrap mounts a granted folder by its name: what is hidden where that name leads is hidden
    under the name as well, and the scan follows each link as the command would, in its root."""
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    monkeypatch.setenv("SATEC_SANDBOX_READ", str(tmp_path / "alias"))
    world, limits = aliased(tmp_path)
    argv = sandbox.wrap(["cat"], limits)
    assert ("--ro-bind", "/dev/null", str(tmp_path / "alias" / "secret.txt")) in list(zip(argv, argv[1:], argv[2:]))
    assert list(sandbox.out_of_reach(world, ["cat"], limits)) == ["by-alias-secret", "by-real-ok", "by-real-secret"]


def test_a_keychain_is_sealed_whatever_is_granted_inside_it(monkeypatch, tmp_path):
    """A deeper grant decides over a shallower hiding rule, but not over a keychain's: under
    sandbox-exec its denials come last, under bwrap a folder granted inside it is covered."""
    keys = tmp_path / "Keychains"
    (keys / "inner").mkdir(parents=True)
    monkeypatch.setitem(sandbox.SYSTEM_HIDDEN, sys.platform, (str(keys),))
    monkeypatch.setenv("SATEC_SANDBOX_READ", str(keys / "inner"))
    limits = sandbox.Limits(show=(tmp_path / "w",), confined=True)
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    lines = sandbox.wrap(["cat"], limits)[2].splitlines()
    mine, inner = os.path.realpath(keys), os.path.realpath(keys / "inner")
    assert lines.index(f'(deny file-read* (subpath "{mine}"))') > lines.index(f'(allow file-read* (subpath "{inner}"))')
    assert not sandbox.reads(Path(inner) / "login.keychain-db", sandbox._rules(["cat"], limits, "seatbelt"))
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    argv = sandbox.wrap(["cat"], limits)
    pairs = list(zip(argv, argv[1:]))
    assert ("--tmpfs", str(keys / "inner")) in pairs
    assert argv.index(str(keys / "inner"), argv.index("--tmpfs")) > argv.index(str(keys / "inner"))


def test_a_file_granted_inside_a_keychain_is_not_read(monkeypatch, tmp_path, boxed):
    keys = tmp_path / "Keychains"
    (keys / "inner").mkdir(parents=True)
    (keys / "inner" / "login.keychain-db").write_text("the marker\n")
    monkeypatch.setitem(sandbox.SYSTEM_HIDDEN, sys.platform, (str(keys),))
    monkeypatch.setenv("SATEC_SANDBOX_READ", str(keys / "inner"))
    (tmp_path / "w").mkdir()
    got = sandbox_run(["cat", str(keys / "inner" / "login.keychain-db")],
                      sandbox.Limits(show=(tmp_path / "w",), confined=True))
    assert "the marker" not in got.stdout, got

def test_what_the_command_reads_through_a_link_is_what_the_record_says(monkeypatch, tmp_path, boxed):
    """Under the mechanism in force, a link the record has out of reach is not read through, and
    one it has in reach is: for a folder granted by a link, a hidden file in it, and both ends."""
    monkeypatch.setenv("SATEC_SANDBOX_READ", str(tmp_path / "alias"))
    world, limits = aliased(tmp_path)
    far = sandbox.out_of_reach(world, ["cat"], limits)
    assert "by-alias-secret" in far and "by-real-secret" in far
    for link in sorted(os.listdir(world)):
        got = sandbox_run(["cat", str(world / link)], limits)
        assert (got.returncode == 0 and got.stdout.strip() in ("ok.txt", "secret.txt")) == (link not in far), \
            (link, got.returncode, got.stdout, far)
        assert "secret.txt" not in got.stdout, link


def sandbox_run(argv, limits):
    return subprocess.run(sandbox.wrap(argv, limits), capture_output=True, text=True, timeout=60)


def test_where_a_link_out_of_reach_leads_is_hidden_by_its_real_path_only_under_sandbox_exec(projects, tmp_path,
                                                                                          monkeypatch):
    """sandbox-exec judges a path where it really lies, so that is where it is hidden; under bwrap
    the link already leads nowhere in the command's root, and hiding where it really lies would
    hide it under another name too."""
    asked = []
    monkeypatch.setattr(Runtime, "launch", staticmethod(
        lambda argv, cwd, timeout_s, env, limits=None, stdin=None: (asked.append(limits), ("", None))[1]))
    markers = []
    for how in ("seatbelt", "bwrap"):
        monkeypatch.setattr(sandbox, "backend", lambda how=how: how)
        system, marker, script = script_with(projects, tmp_path / how, READS)
        script("checks/check_stats.py")
        markers.append(Path(os.path.realpath(marker)))
    assert markers[0] in asked[0].hide and markers[1] not in asked[1].hide


def test_a_script_reads_through_a_link_just_what_the_record_has_in_reach(projects, tmp_path, monkeypatch, boxed):
    """Through a tool, under the mechanism in force: with a folder granted by a link and a file
    hidden in it, each link the record leaves out is read and each it writes down is not, and what
    is hidden is never read."""
    probe = ("import os\n"
             "for name in sorted(os.listdir('checks')):\n"
             "    if name.startswith('by-'):\n"
             "        try:\n"
             "            got = open(os.path.join('checks', name)).read().strip() or 'empty'\n"
             "        except OSError:\n"
             "            got = 'refused'\n"
             "        print(name, got)\n")
    real = tmp_path / "real"
    real.mkdir()
    for name in ("secret.txt", "ok.txt"):
        (real / name).write_text(name + "\n")
    (tmp_path / "alias").symlink_to(real, target_is_directory=True)
    monkeypatch.setenv("SATEC_SANDBOX_READ", str(tmp_path / "alias"))
    monkeypatch.setenv("SATEC_SANDBOX_HIDE", str(real / "secret.txt"))
    system, marker, call = script_with(projects, tmp_path, probe)
    checks = next(tmp_path.glob("w/**/checks/linked.py")).parent
    for link, to in (("by-alias-secret", "alias/secret.txt"), ("by-alias-ok", "alias/ok.txt"),
                     ("by-real-ok", "real/ok.txt"), ("by-real-secret", "real/secret.txt")):
        (checks / link).symlink_to(tmp_path / to)
    got = dict(line.split(" ", 1) for line in call("checks/check_stats.py")["stdout"].splitlines())
    far = set(system.hurm.runtime.logged("out_of_reach")[-1]["links"])
    assert {"checks/by-alias-secret", "checks/by-real-secret"} <= far, far
    assert sorted(got) == ["by-alias-ok", "by-alias-secret", "by-real-ok", "by-real-secret"], got
    for name, read in got.items():
        assert (read == "ok.txt") == (f"checks/{name}" not in far), (name, read, far)
        assert read != "secret.txt", name


# -- what a program that is not held would do for it

def test_a_command_may_not_have_another_program_do_it(monkeypatch, tmp_path):
    session, own = tmp_path / "session", tmp_path / "own"
    for folder in (session, own):
        folder.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(session))
    client, tool = sandbox.Limits(write=(own,), hide=(own / "kept",), network=True), sandbox.Limits(write=(own,), confined=True)
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    for limits in (client, tool):
        assert "(deny lsopen)\n(deny appleevent-send)\n" in sandbox.wrap(["cat"], limits)[2]
    assert sandbox.wrap(["cat"], client)[2].endswith(
        "(deny network-outbound (remote unix-socket))\n"
        '(allow network-outbound (remote unix-socket (path-literal "/private/var/run/mDNSResponder")))\n'
        f'(allow network-outbound (remote unix-socket (subpath "{os.path.realpath(own)}")))\n'
        f'(deny network-outbound (remote unix-socket (subpath "{os.path.realpath(own)}/kept")))')
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    argv = sandbox.wrap(["cat"], client)
    assert argv[argv.index(os.path.realpath(session)) - 1] == "--tmpfs"
    for given in (session, tmp_path):                                       # it is, or lies in, what the command writes
        argv = sandbox.wrap(["cat"], sandbox.Limits(write=(given,), network=True))
        assert ["--tmpfs", os.path.realpath(session)] not in [argv[i:i + 2] for i in range(len(argv))]


def test_where_programs_listen_on_linux_is_what_the_session_says_too(monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/somewhere/session")
    monkeypatch.setenv("DOCKER_HOST", "unix:///somewhere/docker.sock")
    monkeypatch.setenv("TMUX_TMPDIR", "/somewhere/tmux")
    named = sandbox.services()
    assert {"/run/user", "/run/docker.sock", "/somewhere/session", "/somewhere/docker.sock",
            f"/somewhere/tmux/tmux-{os.getuid()}"} <= set(named)
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:2375")               # no file, and no folder is hidden for it
    for shared in ("/", "/tmp", "/etc", tempfile.gettempdir(), "relative"):         # these hold much else: they are never hidden
        monkeypatch.setenv("XDG_RUNTIME_DIR", shared)
        assert not {"", "tcp://127.0.0.1:2375", shared} & set(sandbox.services())


def test_a_client_installed_in_the_users_hidden_home_starts_and_reads_no_more_than_its_place(tmp_path, monkeypatch, boxed):
    home, own = tmp_path / "home", tmp_path / "own"
    (home / "client").mkdir(parents=True)
    own.mkdir()
    (home / "client/run").write_text("#!/bin/sh\necho started; cat ../home/private.txt\n")
    (home / "client/run").chmod(0o755)
    (home / "private.txt").write_text("private")

    def start():
        return Runtime.launch([str(home / "client/run")], str(own), 30, dict(os.environ),
                              sandbox.Limits(write=(own,), hide=(home,), network=True))
    out, problem = start()
    assert out == "" and problem                                 # hidden by the system, as its state is: nothing is given back
    monkeypatch.setenv("SATEC_SANDBOX_HIDE", str(home))
    assert start()[0] == "started\n"                             # and not a word of the private file
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    place = f'(allow file-read* (subpath "{os.path.realpath(home / "client")}"))'
    for hide, given in (((home,), True), ((home, home), False)):     # named by both, it is the system's to hide
        profile = sandbox.wrap([str(home / "client/run")], sandbox.Limits(write=(own,), hide=hide, network=True))[2]
        assert (place in profile) is given


@pytest.mark.parametrize("hidden_by", ["the deployment", "the system"])
def test_the_way_to_the_gate_starts_though_the_engine_lies_in_what_is_hidden(hidden_by, monkeypatch):
    """In the user's home, or in the world itself when it is this repository that is worked on."""
    engine = Path(gate.__file__).resolve()
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    monkeypatch.setenv("SATEC_SANDBOX_GATE", "8123")
    monkeypatch.setenv("SATEC_SANDBOX_HIDE", str(engine.parents[2]) if hidden_by == "the deployment" else "")
    limits = sandbox.Limits(hide=(engine.parents[2],), network=True)
    argv = sandbox.wrap(["cat"], limits, [sys.executable, "-I", "-S", str(engine), "3", "8123"])
    assert argv[-7:] == [sys.executable, "-I", "-S", str(engine), "3", "8123", "cat"]
    hidden, given = argv.index(str(engine.parents[2])), argv.index(str(engine))
    assert argv[hidden - 1] == "--tmpfs" and argv[given - 1:given + 2] == ["--ro-bind", str(engine), str(engine)] and given > hidden


CONNECT = """
import socket, sys
for name in sys.argv[1:]:
    with socket.socket(socket.AF_UNIX) as line:
        try:
            line.connect(name)
            print("reached")
        except OSError:
            print("refused")
"""


def test_a_command_with_the_network_reaches_no_program_by_its_socket_file_but_its_own(monkeypatch, boxed):
    with tempfile.TemporaryDirectory(prefix="s-", dir="/tmp") as short:      # the name of a socket file has to be short
        session, own = Path(short).resolve() / "session", Path(short).resolve() / "own"
        names = [str(folder / "s") for folder in (session, own)]
        with socket.socket(socket.AF_UNIX) as theirs, socket.socket(socket.AF_UNIX) as its:
            for listener, name in ((theirs, names[0]), (its, names[1])):
                Path(name).parent.mkdir()
                listener.bind(name)
                listener.listen()
            monkeypatch.setenv("XDG_RUNTIME_DIR", str(session))
            ask = [sys.executable, "-I", "-c", CONNECT, *names]
            assert Runtime.launch(ask, None, 30, dict(os.environ))[0].split() == ["reached", "reached"]
            out, problem = Runtime.launch(ask, None, 30, dict(os.environ), sandbox.Limits(write=(own,), network=True))
            assert (out.split(), problem) == (["refused", "reached"], None)


@pytest.mark.parametrize("name, held", [("/run/docker.sock", "refused"), ("/private/var/run/mDNSResponder", "reached")])
def test_a_command_reaches_no_container_service_and_still_looks_names_up(name, held, boxed):
    ask = [sys.executable, "-I", "-c", CONNECT, name]
    if Runtime.launch(ask, None, 30, dict(os.environ))[0].split() != ["reached"]:
        pytest.skip(f"nothing listens on {name} here")
    assert Runtime.launch(ask, None, 30, dict(os.environ), sandbox.Limits(network=True))[0].split() == [held]


@pytest.mark.skipif(sys.platform != "darwin", reason="applications are opened this way on macOS")
@pytest.mark.parametrize("network", [True, False])
def test_a_command_opens_no_application(network, tmp_path, boxed):
    import plistlib
    app, sign, own = tmp_path / "own/Helper.app", tmp_path / "sign", tmp_path / "own"
    (app / "Contents/MacOS").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(
        {"CFBundleExecutable": "helper", "CFBundleIdentifier": "example.sate.test", "CFBundlePackageType": "APPL", "LSBackgroundOnly": True}))
    (app / "Contents/MacOS/helper").write_text(f"#!/bin/sh\necho x > '{sign}'\n")
    (app / "Contents/MacOS/helper").chmod(0o755)
    ask = ["open", "-g", "-n", "-W", str(app)]
    if Runtime.launch(ask, None, 60, dict(os.environ))[1] or not sign.exists():
        pytest.skip("nothing opens this application here, held or not")
    sign.unlink()
    _, problem = Runtime.launch(ask, None, 60, dict(os.environ), sandbox.Limits(write=(own,), network=network))
    time.sleep(1)
    assert problem and not sign.exists()


# -- the gate: the one port a command with the network reaches

def test_with_a_gate_the_network_is_that_one_port(monkeypatch):
    monkeypatch.setenv("SATEC_SANDBOX_GATE", "8123")
    client, tool = sandbox.Limits(network=True), sandbox.Limits()
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    assert sandbox.wrap(["cat"], client)[2].endswith('(deny network*)\n(allow network-outbound (remote ip "localhost:8123"))')
    assert sandbox.wrap(["cat"], tool)[2].endswith("(deny network*)") and sandbox.way_out(client) is None
    monkeypatch.setattr(sandbox, "backend", lambda: "bwrap")
    assert "--unshare-net" in sandbox.wrap(["cat"], client) and "--unshare-net" in sandbox.wrap(["cat"], tool)
    assert sandbox.way_out(client) == 8123 and sandbox.way_out(tool) is None and sandbox.way_out(None) is None
    monkeypatch.delenv("SATEC_SANDBOX_GATE")
    assert "--unshare-net" not in sandbox.wrap(["cat"], client) and sandbox.way_out(client) is None


@pytest.mark.parametrize("named", ["80", "70000", "api.example.com", "localhost:8123", "-1", "\u0668\u0661\u0662\u0663"])
def test_a_gate_is_a_port_of_this_machine(named, monkeypatch):
    monkeypatch.setattr(sandbox, "backend", lambda: "seatbelt")
    monkeypatch.setenv("SATEC_SANDBOX_GATE", named)
    with pytest.raises(PackageError, match="SATEC_SANDBOX_GATE"):
        sandbox.wrap(["cat"], sandbox.Limits(network=True))


def test_a_gate_with_no_mechanism_starts_nothing(projects, tmp_path, monkeypatch):
    system = build(projects / "single-agent", tmp_path / "s", replies={})
    monkeypatch.setattr(sandbox, "backend", lambda: "none")
    monkeypatch.setenv("SATEC_SANDBOX_GATE", "8123")
    with pytest.raises(PackageError, match="no sandbox mechanism is in force"):
        system.hurm.runtime.held("clerk.agent_run")
    for limits in (sandbox.Limits(network=True), sandbox.Limits()):       # nor by the way that asks nobody first
        with pytest.raises(PackageError, match="no sandbox mechanism is in force"):
            Runtime.launch(["touch", str(tmp_path / "started")], None, 30, dict(os.environ), limits)
    assert not (tmp_path / "started").exists()
    assert Runtime.launch(["echo", "ours"], None, 30, dict(os.environ))[0] == "ours\n"      # the system's own commands


ASK = """
import socket, sys
for port in sys.argv[1:]:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=5) as line:
            line.sendall(b"may I")
            line.shutdown(socket.SHUT_WR)
            print(line.makefile().read())
    except OSError:
        print("refused")
sys.exit(3)
"""


def test_a_client_reaches_the_gate_and_no_other_port(monkeypatch, boxed):
    def serve(listener, answer):
        while True:
            try:
                line, _ = listener.accept()
            except OSError:
                return
            with line:
                line.sendall(answer + line.makefile("rb").read())
    with socket.create_server(("127.0.0.1", 0)) as named, socket.create_server(("127.0.0.1", 0)) as other:
        for listener, answer in ((named, b"gate: "), (other, b"other: ")):
            threading.Thread(target=serve, args=(listener, answer), daemon=True).start()
        ports = [str(x.getsockname()[1]) for x in (named, other)]
        ask = [sys.executable, "-I", "-c", ASK, *ports]
        monkeypatch.setenv("SATEC_SANDBOX_GATE", ports[0])
        out, problem = Runtime.launch(ask, None, 30, dict(os.environ), sandbox.Limits(network=True))
        assert out.split("\n")[:2] == ["gate: may I", "refused"] and problem.startswith("exit 3")   # its own exit code
        out, _ = Runtime.launch(ask, None, 30, dict(os.environ), sandbox.Limits())
        assert out.split() == ["refused", "refused"]                      # a tool's command has no network, gate or not
        monkeypatch.delenv("SATEC_SANDBOX_GATE")
        out, _ = Runtime.launch(ask, None, 30, dict(os.environ), sandbox.Limits(network=True))
        assert out.split("\n")[:2] == ["gate: may I", "other: may I"]


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as line:
        return line.getsockname()[1]


def test_the_way_to_the_gate_has_no_name_and_ends_with_the_command(tmp_path):
    """The part of the gate that bwrap needs, without bwrap: a connection is handed over, by nothing that lies in a folder, and
    none is left open when the command is over, though the gate never closes its end."""
    port, held = free_port(), []                     # in here for the command, and the gate's own beside it
    with socket.create_server(("127.0.0.1", 0)) as listener:
        with gate.way(listener.getsockname()[1]) as (through, handed):
            assert not [a for a in through[1:] if a.startswith("/") and a != gate.__file__], through
            with subprocess.Popen([*through[:-1], str(port), sys.executable, "-I", "-c", LINGER, str(port)], pass_fds=handed,
                                  stdout=subprocess.PIPE) as command:
                line, _ = listener.accept()
                held.append(line)
                line.settimeout(20)
                assert line.recv(5) == b"may I"
                line.sendall(b"yes")
                assert command.stdout.readline() == b"yes []\n"            # and it was given nothing but its three
                command.kill()
        assert line.recv(5) == b""                   # closed from the command's side, as soon as `way` is over
        assert not [t for t in threading.enumerate() if t.name.endswith(("(_copy)", "(_take)", "(_join)"))]
    for line in held:
        line.close()


def test_what_is_handed_to_the_gate_and_is_no_connection_does_not_stop_it(tmp_path):
    """A command could hand it a file: the next connection is joined all the same."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        with gate.way(listener.getsockname()[1]) as (_, handed), open(tmp_path / "file", "w") as file:
            with socket.socket(fileno=os.dup(handed[0])) as down:
                socket.send_fds(down, [b"."], [file.fileno()])
                ours, theirs = socket.socketpair()
                socket.send_fds(down, [b"."], [theirs.fileno()])
                theirs.close()
                ours.sendall(b"may I")
                listener.settimeout(10)
                line, _ = listener.accept()
                assert line.recv(5) == b"may I"
                line.close()
                ours.close()


def test_a_connection_that_opens_when_the_command_is_over_is_closed(monkeypatch):
    lines, real, copy, carried = gate._Lines(), socket.socket, gate._copy, []

    class Late(real):
        def connect(self, address):                      # the command ends while this is being opened, and then it opens
            lines.end()
            super().connect(address)
    with socket.create_server(("127.0.0.1", 0)) as listener:
        ours, theirs = socket.socketpair()
        monkeypatch.setattr(gate.socket, "socket", Late)
        monkeypatch.setattr(gate, "_copy", lambda one, other: (carried.append(one), copy(one, other)))
        worker = threading.Thread(target=gate._join, args=(theirs, listener.getsockname()[1], lines), daemon=True)
        worker.start()
        line, _ = listener.accept()                      # and nothing on this side closes it
        worker.join(5)
        monkeypatch.undo()
        assert not worker.is_alive() and not lines.open
        assert not carried                              # on Linux it ends by itself: a socket shut before it connects stays shut
        line.close()
        ours.close()


def test_with_a_gate_a_command_still_talks_through_socket_files_of_its_own(monkeypatch, boxed):
    monkeypatch.setenv("SATEC_SANDBOX_GATE", "8123")
    with tempfile.TemporaryDirectory(prefix="s-", dir="/tmp") as short:
        own = Path(short).resolve()
        code = ("import socket, sys; a, b = socket.socket(socket.AF_UNIX), socket.socket(socket.AF_UNIX); a.bind(sys.argv[1]); a.listen(); "
                "b.connect(sys.argv[1]); c, _ = a.accept(); b.sendall(b'me'); print(c.recv(2).decode())")
        out, problem = Runtime.launch([sys.executable, "-I", "-c", code, str(own / "s")], None, 30, dict(os.environ),
                                      sandbox.Limits(write=(own,), network=True))
        assert (out, problem) == ("me\n", None)
        (own / "mine").mkdir()
        with socket.socket(socket.AF_UNIX) as theirs:                       # one outside them, that it could read, not
            theirs.bind(str(own / "theirs"))
            theirs.listen()
            out, _ = Runtime.launch([sys.executable, "-I", "-c", CONNECT, str(own / "theirs")], None, 30, dict(os.environ),
                                    sandbox.Limits(write=(own / "mine",), network=True))
            assert out.split() == ["refused" if sandbox.backend() == "seatbelt" else "reached"]        # as the docs say


def test_the_gate_waits_for_the_connections_it_joined(monkeypatch):
    over = threading.Event()

    def slow(one, port, lines):
        with one:
            time.sleep(0.5)
        over.set()
    monkeypatch.setattr(gate, "_join", slow)
    with gate.way(9) as (_, handed), socket.socket(fileno=os.dup(handed[0])) as down:
        ours, theirs = socket.socketpair()
        socket.send_fds(down, [b"."], [theirs.fileno()])
        theirs.close()
        time.sleep(0.2)                                  # it has been taken
    assert over.is_set()
    ours.close()


def test_a_port_that_takes_no_connection_holds_nothing_for_good(monkeypatch):
    class Stalled(socket.socket):
        def connect(self, address):                  # as a port whose queue is full: no answer until the wait is over
            time.sleep(60 if self.gettimeout() is None else self.gettimeout())
            raise TimeoutError
    ours, theirs = socket.socketpair()
    monkeypatch.setattr(gate, "CONNECT_S", 0.2)
    monkeypatch.setattr(gate.socket, "socket", Stalled)
    worker = threading.Thread(target=gate._join, args=(theirs, 9, gate._Lines()), daemon=True)
    worker.start()
    worker.join(10)
    ours.settimeout(1)
    assert not worker.is_alive() and ours.recv(1) == b""
    ours.close()


LINGER = """
import os, socket, sys, time
line = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
line.sendall(b"may I")
said = line.recv(3).decode()
given = []
for fd in range(3, 50):
    try:
        os.fstat(fd)
    except OSError:
        continue
    if fd != line.fileno():
        given.append(fd)
print(said, given, flush=True)
time.sleep(60)
"""
