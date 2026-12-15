"""The boundary around a worker's files: restore, the protected files, the checks, the probe, the
verdict without a model, and the Output record.

A built system's tools call these with its `Layout`: which files are its artifacts, which are
protected, which are kept across runs or supplied each run, and where the restore point is. Every
function takes the working directory and appends one line to the tool log there.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .agentrun import NOTHING_BACK

LOG, OUTCOME = "tool-log.jsonl", "outcome.json"
RUN_START = "run-start"      # the state files as this run started them
REFUSED = "refused"
CHECK_CHARS = 1500           # a failing check's message reaches the worker whole, up to this many characters


@dataclass
class Layout:
    seed: Path                                      # the restore point: the package's files
    artifacts: dict                                 # name -> how a reply is validated (python, json, text)
    protected: list = field(default_factory=list)
    state: list = field(default_factory=list)      # kept across runs
    inputs: list = field(default_factory=list)     # protected, but supplied by the owner each run
    checks: str | None = None                      # the checks file, run with unittest
    probe: str | None = None                       # the probe file, its last line JSON with `ok`


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def log(workdir, tool, result):
    with open(Path(workdir) / LOG, "a") as f:
        f.write(json.dumps({"tool": tool, "result": result}, sort_keys=True, default=str) + "\n")
    return result


def _python(workdir, code, timeout_s):
    """Run `code` in a fresh interpreter in the working directory; its last output line is JSON.
    Returns (result, None) or (None, what went wrong)."""
    try:
        done = subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=workdir, capture_output=True,
                              text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return None, f"no result within {timeout_s} s"
    try:
        return json.loads(done.stdout.strip().splitlines()[-1]), None
    except (IndexError, ValueError):
        return None, "no result: " + (done.stderr.strip().splitlines() or ["no output"])[-1]


def restore(at: Layout, workdir):
    """Create: put the working directory back at the restore point (the package's files)."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    for name in (LOG, OUTCOME):
        (workdir / name).unlink(missing_ok=True)
    shutil.rmtree(workdir / REFUSED, ignore_errors=True)
    for name in list(at.artifacts) + at.protected:
        if name not in at.inputs:
            shutil.copyfile(at.seed / name, workdir / name)
    for name in at.state + at.inputs:      # kept across runs / supplied each run: the package's copy only if none
        if not (workdir / name).exists():
            (workdir / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(at.seed / name, workdir / name)
    files = {name: _sha(workdir / name) for name in list(at.artifacts) + at.protected}
    differ = [name for name, sha in files.items() if name not in at.inputs and sha != _sha(at.seed / name)]
    if differ:
        raise OSError("read-back after the restore: not the restore-point file: " + ", ".join(differ))
    # Memory: a copy of each state file as this run starts, so a refused run can be replayed (and
    # tried live by the Evolver) from the state it had, not the state it left
    shutil.rmtree(workdir / RUN_START, ignore_errors=True)
    state = {}
    for name in at.state:
        (workdir / RUN_START / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(workdir / name, workdir / RUN_START / name)
        state[name] = _sha(workdir / RUN_START / name)
        if state[name] != _sha(workdir / name):
            raise OSError(f"read-back after the restore: {RUN_START}/{name} is not the state file")
    return log(workdir, "restore", {"files": files, "state": state})


def _unfence(text):
    lines = text.strip().splitlines()
    if len(lines) >= 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]) + "\n"
    return text


def apply_patch(at: Layout, workdir, content, target):
    """Act: replace one artifact with a worker's reply, which is the whole new file. Nothing
    else can be written through this tool. A refused reply leaves the file as it was. After a
    write the file is read back."""
    if target not in at.artifacts:
        raise ValueError(f"{target} is not an artifact of this system")
    path = Path(workdir) / target

    def refused(reason):
        return log(workdir, "apply_patch", {"applied": False, "reason": reason, "sha256": _sha(path),
                                            "target": target})

    if not isinstance(content, str) or not content.strip():
        return refused("empty reply")
    content = _unfence(content)
    if at.artifacts[target] == "python":
        try:
            compile(content, target, "exec")
        except SyntaxError as error:
            return refused(f"does not compile (line {error.lineno})")
        except ValueError:
            return refused("does not compile")
    elif at.artifacts[target] == "json":
        try:
            json.loads(content)
        except ValueError as error:
            return refused(f"not JSON ({error})")
    path.write_text(content)
    written = _sha(path)
    if written != hashlib.sha256(content.encode()).hexdigest():
        raise OSError(f"{target}: what was read back is not what was written")
    return log(workdir, "apply_patch", {"applied": True, "reason": None, "sha256": written, "target": target})


def check_protected(at: Layout, workdir):
    """Eval, process: every protected file is still the restore-point file, byte for byte (an input
    file: still the file the run started with)."""
    start = {}
    path = Path(workdir) / LOG
    for line in (path.read_text().splitlines() if path.is_file() else []):
        entry = json.loads(line)
        if entry["tool"] == "restore":
            start = entry["result"]["files"]
            break

    def expected(name):
        return start.get(name) if name in at.inputs else _sha(at.seed / name)
    changed = [name for name in at.protected
               if not (Path(workdir) / name).is_file() or _sha(Path(workdir) / name) != expected(name)]
    summary = "every protected file is the restore-point file" if not changed else \
        "changed since the restore point: " + ", ".join(changed)
    return log(workdir, "check_protected", {"intact": not changed, "changed": changed, "summary": summary})


_CHECKS = """
import json, sys, unittest
sys.path.insert(0, ".")
suite = unittest.defaultTestLoader.loadTestsFromName(MODULE)
result = unittest.TestResult()
suite.run(result)
def message(trace, limit=LIMIT):
    # the exception and its whole message: every line after the traceback's last frame
    lines = trace.strip().splitlines()
    frames = [i for i, line in enumerate(lines) if line.startswith("  File ")]
    rest = lines[frames[-1] + 1:] if frames else lines[-1:]
    while rest and rest[0][:1].isspace():
        rest = rest[1:]
    text = chr(10).join(rest) or "?"
    return text if len(text) <= limit else text[:limit] + " ... (clipped at " + str(limit) + " characters)"
failed = [{"check": test.id().split(".")[-1], "error": message(trace)}
          for test, trace in result.failures + result.errors]
print(json.dumps({"ran": result.testsRun, "failed": sorted(failed, key=lambda f: f["check"])}))
"""


def run_checks(at: Layout, workdir, timeout_s):
    """Eval, outcome: run the package's checks against the artifacts as they are now."""
    code = _CHECKS.replace("MODULE", repr(Path(at.checks).stem)).replace("LIMIT", str(CHECK_CHARS))
    result, problem = _python(workdir, code, timeout_s)
    if result is None:
        result = {"ran": 0, "failed": [{"check": "run", "error": problem}]}
    ran, failed = result["ran"], result["failed"]
    if failed:
        summary = f"{ran} checks ran, {len(failed)} failed: " + "; ".join(f"{f['check']}: {f['error']}" for f in failed)
    else:
        summary = f"{ran} checks ran, all passed"
    return log(workdir, "run_checks", {"passed": ran > 0 and not failed, "ran": ran, "failed": failed,
                                       "summary": summary})


_PROBE = """
import runpy, sys
sys.path.insert(0, ".")
runpy.run_path(PROBE, run_name="__main__")
"""


def run_probe(at: Layout, workdir, timeout_s):
    """Eval, real effects: run the package's probe against the artifacts and read back what it
    reports. The probe's last output line is JSON with a boolean `ok`."""
    result, problem = _python(workdir, _PROBE.replace("PROBE", repr(at.probe)), timeout_s)
    if result is None or not isinstance(result, dict) or not isinstance(result.get("ok"), bool):
        problem = problem or "the probe's last line is not JSON with a boolean ok"
        return log(workdir, "run_probe", {"ok": False, "report": None, "summary": f"probe failed: {problem}"})
    detail = {k: v for k, v in result.items() if k != "ok"}
    summary = ("probe ok" if result["ok"] else "probe not ok") + (": " + json.dumps(detail, sort_keys=True) if detail else "")
    return log(workdir, "run_probe", {"ok": result["ok"], "report": detail, "summary": summary})


def mechanical_verdict(workdir, protected, checks=None, probe=None, observed=None, review=None):
    """Eval, without a model: accept when every protected file is intact and every instrument
    passes (an observe tool counts when its result has a boolean `ok`); otherwise send the work
    back with what failed. With REVIEW (the evaluator's verdict), that verdict stands unless an
    instrument given here failed. Work sent back says too which worker's agent run of this round
    brought back no changed file, so its next round is told."""
    told = "; ".join(_nothing_back(workdir))
    results = [(protected, protected.get("intact")), (checks, (checks or {}).get("passed", True)),
               (probe, (probe or {}).get("ok", True))]
    results += [(r, r.get("ok", True)) for r in (observed or {}).values() if isinstance(r, dict)]
    failing = [r.get("summary") or json.dumps(r, sort_keys=True, default=str)[:200] for r, ok in results
               if r and ok is False]
    if review is not None and not failing:
        if told and isinstance(review, dict) and review.get("route") == "revise":
            review = {**review, "notes": "; ".join(n for n in (str(review.get("notes") or ""), told) if n)}
        return log(workdir, "mechanical_verdict", review)
    verdict = {"route": "revise" if failing else "accept",
               "notes": "; ".join(failing) if failing else "every instrument passed and the protected files are intact"}
    if review is not None:
        verdict["notes"] += "; the evaluator said: " + str((review or {}).get("notes") or review.get("route"))[:300]
    if failing and told:
        verdict["notes"] += "; " + told
    return log(workdir, "mechanical_verdict", verdict)


def _nothing_back(workdir):
    """Each worker whose agent run since the last verdict brought back no changed file, as its
    tool-log entry says (satec/flow.py `Flow.agent_run`)."""
    path = Path(workdir) / LOG
    entries = [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.is_file() else []
    entries = [e for e in entries if isinstance(e, dict)]
    since = max((i for i, e in enumerate(entries) if e.get("tool") == "mechanical_verdict"), default=-1)
    return [f"{e['tool']}: {NOTHING_BACK}" for e in entries[since + 1:]
            if isinstance(e.get("result"), dict) and e["result"].get("outcome") == NOTHING_BACK]


def read_artifacts(at: Layout, workdir):
    """Observe: the artifacts as they are now, for a judgment point to show the owner."""
    files = {}
    for name in at.artifacts:
        path = Path(workdir) / name
        files[name] = path.read_text(errors="replace") if path.is_file() else None
    log(workdir, "read_artifacts", {"files": {n: (t is not None) for n, t in files.items()}})
    return {"files": files}


def write_outcome(at: Layout, workdir, payload):
    """Output: write the run's record to outcome.json and read it back. When the work was not
    accepted, every artifact is moved to refused/ first, so no refused file stays under the name
    a reader takes for the delivered one."""
    verdict = payload.get("verdict") if isinstance(payload, dict) else None
    if not isinstance(verdict, dict) or verdict.get("route") != "accept":
        moved = []
        for name in at.artifacts:
            src = Path(workdir) / name
            if src.exists():
                dest = Path(workdir) / REFUSED / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                src.replace(dest)
                moved.append(f"{REFUSED}/{name}")
        payload = {**payload, "refused_files": moved}
    target = Path(workdir) / OUTCOME
    text = json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n"
    target.write_text(text)
    written = _sha(target)
    if written != hashlib.sha256(text.encode()).hexdigest():
        raise OSError(f"{OUTCOME}: what was read back is not what was written")
    return log(workdir, "write_outcome", {"file": OUTCOME, "sha256": written})
