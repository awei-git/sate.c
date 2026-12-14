"""The five tools of the duplicate-charge fixer.

Plain functions. The hand-written system (handbuilt.py) calls them directly; the project file
(project.json) lists them on its whitelist and the executor calls them from its flow. Every
tool takes the working directory first and appends one line to tool-log.jsonl there.
"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

SEED = Path(__file__).resolve().parent / "seed"
SERVICE, CHECKS, LOG, OUTCOME = "charge.py", "checks.py", "tool-log.jsonl", "outcome.json"


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _log(workdir, tool, result):
    with open(Path(workdir) / LOG, "a") as log:
        log.write(json.dumps({"tool": tool, "result": result}, sort_keys=True) + "\n")
    return result


def restore(workdir):
    """Create: put the working directory back at the restore point."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    for name in (LOG, OUTCOME):
        (workdir / name).unlink(missing_ok=True)
    for name in (SERVICE, CHECKS):
        shutil.copyfile(SEED / name, workdir / name)
    files = {name: _sha(workdir / name) for name in (SERVICE, CHECKS)}
    differ = [name for name, sha in files.items() if sha != _sha(SEED / name)]
    if differ:      # read-back: the copies are the restore-point files
        raise OSError("read-back after the restore: not the restore-point file: " + ", ".join(differ))
    return _log(workdir, "restore", {"files": files})


def apply_patch(workdir, content):
    """Act: replace charge.py with the fixer's reply, which is the whole new file.

    Nothing else can be written through this tool. A reply that is empty or does not compile is
    refused and the file stays as it was. After a write the file is read back.
    """
    target = Path(workdir) / SERVICE

    def refused(reason):
        return _log(workdir, "apply_patch", {"applied": False, "reason": reason, "sha256": _sha(target)})

    if not isinstance(content, str) or not content.strip():
        return refused("empty reply")
    try:
        compile(content, SERVICE, "exec")
    except SyntaxError as error:
        return refused(f"does not compile (line {error.lineno})")
    except ValueError:
        return refused("does not compile")
    target.write_text(content)
    written = _sha(target)
    if written != hashlib.sha256(content.encode()).hexdigest():
        raise OSError(f"{SERVICE}: what was read back is not what was written")
    return _log(workdir, "apply_patch", {"applied": True, "reason": None, "sha256": written})


def _python(workdir, code, timeout_s):
    """Run `code` in a fresh interpreter inside the working directory; its last output line is
    JSON. Returns (result, None) or (None, what went wrong)."""
    try:
        done = subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=workdir, capture_output=True,
                              text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return None, f"no result within {timeout_s} s"
    try:
        return json.loads(done.stdout.strip().splitlines()[-1]), None
    except (IndexError, ValueError):
        return None, "no result: " + (done.stderr.strip().splitlines() or ["no output"])[-1]


_CHECKS = """
import json, sys, unittest
sys.path.insert(0, ".")
suite = unittest.defaultTestLoader.loadTestsFromName("checks")
result = unittest.TestResult()
suite.run(result)
failed = [{"check": test.id().split(".")[-1], "error": trace.strip().splitlines()[-1]}
          for test, trace in result.failures + result.errors]
print(json.dumps({"ran": result.testsRun, "failed": sorted(failed, key=lambda f: f["check"])}))
"""


def run_checks(workdir, timeout_s=30):
    """Eval, outcome and process: run checks.py against the patched service, and compare
    checks.py itself with the restore point."""
    result, problem = _python(workdir, _CHECKS, timeout_s)
    if result is None:
        result = {"ran": 0, "failed": [{"check": "run", "error": problem}]}
    ran, failed = result["ran"], result["failed"]
    intact = _sha(Path(workdir) / CHECKS) == _sha(SEED / CHECKS)
    if failed:
        summary = f"{ran} checks ran, {len(failed)} failed: " + "; ".join(f"{f['check']}: {f['error']}" for f in failed)
    else:
        summary = f"{ran} checks ran, all passed"
    if not intact:
        summary += "; checks.py is not the restore-point file"
    return _log(workdir, "run_checks", {"passed": ran > 0 and not failed and intact, "ran": ran, "failed": failed,
                                        "instrument_intact": intact, "summary": summary})


_REPLAY = """
import json, sys
sys.path.insert(0, ".")
import charge
ledger = charge.Ledger()
for _ in range({requests}):
    charge.checkout(ledger, "req-1", "order-77", 1250)
print(json.dumps({{"charges": sum(1 for c in ledger.charges if c["order"] == "order-77")}}))
"""


def replay_retry(workdir, retries=1, timeout_s=30):
    """Eval, real effects: send one checkout and `retries` retries of it, all with one request
    id, to the patched service, then read the ledger back."""
    requests = 1 + retries
    result, problem = _python(workdir, _REPLAY.format(requests=requests), timeout_s)
    if result is None:
        return _log(workdir, "replay_retry", {"requests": requests, "charges": None,
                                              "summary": f"replay failed: {problem}"})
    charges = result["charges"]
    return _log(workdir, "replay_retry", {
        "requests": requests, "charges": charges,
        "summary": f"{requests} requests with one request id left {charges} charge(s) on the ledger"})


def write_outcome(workdir, payload):
    """Output: write the run's record to outcome.json and read it back."""
    target = Path(workdir) / OUTCOME
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    target.write_text(text)
    written = _sha(target)
    if written != hashlib.sha256(text.encode()).hexdigest():
        raise OSError(f"{OUTCOME}: what was read back is not what was written")
    return _log(workdir, "write_outcome", {"file": OUTCOME, "sha256": written})
