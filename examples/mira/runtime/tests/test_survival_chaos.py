"""Chaos tests for the survival kernel.

Proves the supervisor survives the three death modes that historically killed the agent:
  1. bad import  -> preflight catches it (cycle skipped, not fatal)
  2. hung cycle  -> SIGKILL of the whole process group; detached kids die
  3. crash       -> reported as failure; loop continues, no git stash

These spawn real subprocesses so the SIGKILL/process-group guarantees are real, not mocked.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

import pytest

KERNEL = Path(__file__).resolve().parents[1] / "survival_kernel.py"
sys.path.insert(0, str(KERNEL.parent))
import survival_kernel as sk  # noqa: E402

CONFIG = ("APP_DIR", "STATE_DIR", "SUPERVISOR_FILE", "RUN_LEDGER", "SUPERVISOR_LOG", "ALERT_DIR", "REAP_MATCH")


@pytest.fixture
def kernel(tmp_path, monkeypatch):
    """The kernel pointed at tmp_path: app, state, log and (unset) alert dir. Restores the module afterwards."""
    saved = {name: getattr(sk, name) for name in CONFIG}
    sk.configure(app_dir=tmp_path, state_dir=tmp_path / "state", log=tmp_path / "survival.log", reap_match="")
    sk.ALERT_DIR = None
    monkeypatch.setattr(sk, "CYCLE_BUDGET", 30)
    yield sk
    for name, value in saved.items():
        setattr(sk, name, value)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _wait_dead(pid: int, timeout: float = 6.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.1)
    return not _alive(pid)


def _write_fake_core(d: Path, body: str) -> None:
    (d / "core.py").write_text(body, encoding="utf-8")


# --- preflight catches a bad import ---------------------------------------------
def test_preflight_catches_bad_import(tmp_path, kernel):
    _write_fake_core(tmp_path, "import a_module_that_does_not_exist_xyz123\n")
    ok, reason = kernel.preflight()
    assert ok is False
    assert "ModuleNotFound" in reason or "No module" in reason or "xyz123" in reason


def test_preflight_passes_clean(tmp_path, kernel):
    _write_fake_core(tmp_path, "VALUE = 1\n")
    ok, reason = kernel.preflight()
    assert ok is True and reason == ""


# --- a hung cycle is killed, and the WHOLE process group dies ---------------------
def test_run_cycle_kills_hang_and_whole_group(tmp_path, kernel, monkeypatch):
    # fake core.py spawns a grandchild in the same process group, records both
    # pids, then hangs forever. The supervisor must kill the entire group.
    _write_fake_core(
        tmp_path,
        "import json, os, subprocess, sys, time\n"
        "gc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(999)'])\n"
        "open('pids.json','w').write(json.dumps({'child': os.getpid(), 'grandchild': gc.pid}))\n"
        "time.sleep(999)\n",
    )
    monkeypatch.setattr(kernel, "CYCLE_BUDGET", 2)

    result = kernel.run_cycle()
    assert result["killed"] is True
    assert result["exit_code"] == -9
    assert result["duration_s"] >= 2

    pids = json.loads((tmp_path / "pids.json").read_text())
    assert _wait_dead(pids["child"]), "hung cycle child still alive after SIGKILL"
    assert _wait_dead(pids["grandchild"]), "detached grandchild survived (zombie leak not fixed)"


def test_cycle_child_is_told_it_runs_supervised(tmp_path, kernel, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    _write_fake_core(
        tmp_path,
        "import json, os\n"
        "open('env.json','w').write(json.dumps({k: os.environ.get(k) for k in ('SURVIVAL_KERNEL_CHILD', 'CLAUDECODE')}))\n",
    )
    assert kernel.run_cycle()["exit_code"] == 0
    assert json.loads((tmp_path / "env.json").read_text()) == {"SURVIVAL_KERNEL_CHILD": "1", "CLAUDECODE": None}


# --- a crashing cycle is reported, loop survives ----------------------------------
def test_run_cycle_reports_crash(tmp_path, kernel):
    _write_fake_core(tmp_path, "import sys; sys.exit(3)\n")
    result = kernel.run_cycle()
    assert result["exit_code"] == 3 and result["killed"] is False


def test_failure_increments_consec_and_degrades(tmp_path, kernel):
    # must import clean (so preflight passes) but exit nonzero when RUN
    _write_fake_core(tmp_path, "import sys\nif __name__ == '__main__':\n    sys.exit(1)\n")
    state = {"consec": 0}
    kernel.one_supervised_cycle(state)
    assert state["consec"] == 1
    hb = json.loads((tmp_path / "state" / "supervisor.json").read_text())
    assert hb["status"] in ("degraded", "crash_backoff")
    assert hb["last_cycle"]["exit_code"] == 1
    # ledger recorded the failed cycle
    led = (tmp_path / "state" / "run_ledger.jsonl").read_text().strip().splitlines()
    assert any(json.loads(line).get("event") == "cycle" for line in led)


def test_repeated_failure_backs_off_and_success_resets(tmp_path, kernel, monkeypatch):
    monkeypatch.setattr(kernel, "MAX_CONSEC_FAIL", 2)
    monkeypatch.setattr(kernel, "TICK", 1)
    monkeypatch.setattr(kernel, "BACKOFF_SLEEP", 60)
    kernel.ALERT_DIR = tmp_path / "alerts"
    _write_fake_core(tmp_path, "import sys\nif __name__ == '__main__':\n    sys.exit(1)\n")
    state = {"consec": 0}
    kernel.one_supervised_cycle(state)
    assert kernel.backoff_seconds(state["consec"]) == 1
    kernel.one_supervised_cycle(state)
    hb = json.loads((tmp_path / "state" / "supervisor.json").read_text())
    assert hb["status"] == "crash_backoff" and hb["consecutive_failures"] == 2
    assert kernel.backoff_seconds(state["consec"]) == 60
    assert len(list((tmp_path / "alerts").glob("req_superv_*.json"))) == 1     # alerted at the threshold
    _write_fake_core(tmp_path, "VALUE = 1\n")
    kernel.one_supervised_cycle(state)
    assert state["consec"] == 0
    assert json.loads((tmp_path / "state" / "supervisor.json").read_text())["status"] == "ok"


def test_preflight_failure_skips_the_cycle(tmp_path, kernel):
    _write_fake_core(tmp_path, "import a_module_that_does_not_exist_xyz123\nopen('ran', 'w')\n")
    state = {"consec": 0}
    kernel.one_supervised_cycle(state)
    assert not (tmp_path / "ran").exists()
    hb = json.loads((tmp_path / "state" / "supervisor.json").read_text())
    assert hb["status"] == "preflight_failed" and "xyz123" in hb["last_cycle"]["preflight_error"]
    led = [json.loads(line) for line in (tmp_path / "state" / "run_ledger.jsonl").read_text().splitlines()]
    assert [r["event"] for r in led] == ["preflight_failed"]


# --- alerts ---------------------------------------------------------------------
def test_alert_without_alert_dir_is_only_logged(tmp_path, kernel):
    kernel.alert("something broke")
    assert "ALERT: something broke" in (tmp_path / "survival.log").read_text()
    assert not (tmp_path / "alerts").exists()


def test_alert_with_alert_dir_writes_a_request_item(tmp_path, kernel):
    kernel.ALERT_DIR = tmp_path / "alerts"
    kernel.alert("something broke")
    items = list((tmp_path / "alerts").iterdir())
    assert len(items) == 1 and items[0].suffix == ".json"                    # no .tmp left behind
    item = json.loads(items[0].read_text())
    assert item["type"] == "request" and item["status"] == "failed"
    assert item["messages"][0]["content"] == "something broke" and item["error"]["code"] == "survival"


# --- the reaper ---------------------------------------------------------------------
def test_reaper_kills_matching_old_processes_only(kernel, monkeypatch):
    marker = "reap-me-" + uuid.uuid4().hex
    target = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", marker])
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "keep-" + marker[8:]])
    try:
        time.sleep(0.3)
        monkeypatch.setattr(kernel, "REAP_MATCH", "")
        assert kernel.reap_orphans() == 0                                    # empty match: reaper off
        monkeypatch.setattr(kernel, "REAP_MATCH", marker)
        monkeypatch.setattr(kernel, "REAP_AGE", 3600)
        assert kernel.reap_orphans() == 0                                    # too young
        monkeypatch.setattr(kernel, "REAP_AGE", 0)
        assert kernel.reap_orphans() == 1
        assert target.wait(timeout=5) == -9
        assert bystander.poll() is None
    finally:
        for p in (target, bystander):
            if p.poll() is None:
                p.kill()
                p.wait()


# --- configuration ------------------------------------------------------------------
def test_defaults_are_neutral(tmp_path, kernel, monkeypatch):
    for name in ("KERNEL_APP_DIR", "KERNEL_STATE_DIR", "KERNEL_LOG", "KERNEL_ALERT_DIR", "KERNEL_REAP_MATCH"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    kernel.configure()
    assert kernel.APP_DIR == tmp_path.resolve()
    assert kernel.SUPERVISOR_FILE == tmp_path.resolve() / "data" / "state" / "supervisor.json"
    assert kernel.SUPERVISOR_LOG == Path(tempfile.gettempdir()) / "survival-kernel.log"
    assert kernel.ALERT_DIR is None and kernel.REAP_MATCH == "codex exec"


def test_environment_configures_paths(tmp_path, kernel, monkeypatch):
    monkeypatch.setenv("KERNEL_APP_DIR", str(tmp_path / "app"))
    monkeypatch.setenv("KERNEL_STATE_DIR", str(tmp_path / "st"))
    monkeypatch.setenv("KERNEL_ALERT_DIR", str(tmp_path / "al"))
    monkeypatch.setenv("KERNEL_REAP_MATCH", "worker --leaky")
    kernel.configure()
    assert kernel.APP_DIR == (tmp_path / "app").resolve() and kernel.RUN_LEDGER == tmp_path / "st" / "run_ledger.jsonl"
    assert kernel.ALERT_DIR == tmp_path / "al" and kernel.REAP_MATCH == "worker --leaky"


def test_cli_flags_drive_a_once_cycle(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    _write_fake_core(app, "import a_module_that_does_not_exist_xyz123\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("KERNEL_")}
    r = subprocess.run(
        [sys.executable, str(KERNEL), "--once", "--app-dir", str(app), "--state-dir", str(tmp_path / "st"),
         "--log", str(tmp_path / "k.log"), "--alert-dir", str(tmp_path / "al"), "--reap-match", ""],
        env=env, cwd=str(tmp_path), capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / "st" / "supervisor.json").read_text())["status"] == "preflight_failed"
    assert "PREFLIGHT FAILED" in (tmp_path / "k.log").read_text()
    assert len(list((tmp_path / "al").glob("req_superv_*.json"))) == 1
    assert not (app / "data").exists()


def test_self_test_exit_code_follows_preflight(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("KERNEL_")}
    cmd = [sys.executable, str(KERNEL), "--self-test", "--app-dir", str(tmp_path), "--log", str(tmp_path / "k.log"),
           "--reap-match", ""]
    _write_fake_core(tmp_path, "VALUE = 1\n")
    assert subprocess.run(cmd, env=env, capture_output=True, timeout=60).returncode == 0
    assert json.loads((tmp_path / "data" / "state" / "supervisor.json").read_text())["status"] == "self_test"
    _write_fake_core(tmp_path, "import a_module_that_does_not_exist_xyz123\n")
    assert subprocess.run(cmd, env=env, capture_output=True, timeout=60).returncode == 1


# --- the supervisor NEVER invokes git (structural guarantee) ------------------------
def test_source_never_invokes_git():
    # The docstring intentionally explains "never git stash"; what matters is that git is
    # never actually invoked, i.e. no quoted 'git' argv token exists.
    src = KERNEL.read_text()
    assert "'git'" not in src and '"git"' not in src, "survival kernel must never invoke git"


# --- etime parser (reaper relies on it) ---------------------------------------------
@pytest.mark.parametrize(
    "et,secs",
    [("05", 5), ("01:05", 65), ("02:01:05", 7265), ("1-02:01:05", 93665)],
)
def test_etime_parser(et, secs):
    assert sk._etime_to_seconds(et) == secs
