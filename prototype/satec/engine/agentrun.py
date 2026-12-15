"""A worker that is one whole agent run: its command runs in a copy of only the files it may read
and write, and only what changed in its write scope comes back.

What the copy holds, what comes back and what is refused is decided here, from paths the caller
works out (satec/flow.py `Flow.run_copy`). The caller also hands in the command line and the
environment the command runs with; the engine reads no project file and no secret.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

CHANGE_SET_MAX = 2_000_000      # characters: a larger change set fails closed
LIMIT_CHARGED = "no report from the command; the spend limit it was given"
NOT_READ = "a symlink or not a regular file"
REPLY_KEPT = 2_000              # characters: the end of the agent's reply kept when nothing came back
NOTHING_BACK = "its last agent run brought back no changed file"


def launch(argv, cwd, timeout_s, env):
    """The one place an agent run starts: (its stdout, what went wrong or None). Run in a
    container later, it changes here. A run past its timeout is killed with every process it
    started (I-15). ENV is the whole environment the command runs with."""
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True, env=env)
    try:
        out, err = proc.communicate(timeout=timeout_s)
        return out, f"exit {proc.returncode}: {err.decode(errors='replace').strip()[:300]}" if proc.returncode else None
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        return proc.communicate()[0], f"no end within {timeout_s} s"


def files_in(folder: Path) -> dict:
    """Each file under FOLDER: its bytes, or NOT_READ for a symlink (to a file or a folder) or
    anything else that is not a regular file. Those are never followed or read."""
    found = {}
    for top, dirs, names in os.walk(folder):
        for name in dirs + names:
            path = Path(top) / name
            if path.is_symlink() or (name in names and not path.is_file()):
                found[path.relative_to(folder).as_posix()] = NOT_READ
            elif name in names:
                found[path.relative_to(folder).as_posix()] = path.read_bytes()
    return found


def unchanged(work: Path, files: dict) -> bool:
    """True when no file of FILES (path under WORK: its text, or None for a removed one) differs
    from WORK as it is: the run brought back no changed file."""
    return all((not (work / r).exists()) if t is None else
               ((work / r).is_file() and (work / r).read_bytes() == t.encode()) for r, t in files.items())


def run_copy(argv, work: Path, scope: list, reads: list, directory=None, *, who, left, timeout_s, env) -> dict:
    """Run ARGV in a copy of WORK holding the files SCOPE (its write scope) and READS (files it
    reads), paths relative to WORK. DIRECTORY, when given, is (its name, the directory): copied in
    under its name without .git, and the one artifact (SCOPE[0]) is then the change set of that
    directory, written here from the comparison, never by the command. LEFT is the spend limit the
    command was given: what a run with no usable report is charged. WHO names the worker in a
    refusal. The end of its reply (the report's `result`) is kept, at most REPLY_KEPT characters."""
    folder, source = directory or (None, None)
    with tempfile.TemporaryDirectory(prefix="satec-agent-") as tmp:
        copy, base = Path(tmp), {}
        for name in scope + reads:
            if (work / name).is_file():
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(work / name, copy / name)
        if folder:
            shutil.copytree(source, copy / folder, ignore=shutil.ignore_patterns(".git"))
            base = files_in(copy / folder)
            try:                                 # a revise round goes on from the change set it left
                left_by_it = json.loads((work / scope[0]).read_text())["files"].items()
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                left_by_it = []                  # the starting artifact: no change set yet
            for name, text in left_by_it:
                target = copy / folder / name
                if text is None:
                    target.unlink(missing_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(text)
        given = files_in(copy)
        out, error = launch(argv, copy, timeout_s, env)
        try:
            report = json.loads(out)
        except ValueError:
            report = None
        report = report if isinstance(report, dict) else {}
        cost, turns = report.get("total_cost_usd"), report.get("num_turns")
        if not isinstance(cost, (int, float)) or isinstance(cost, bool) or not math.isfinite(cost) or cost < 0:
            cost, basis = left, LIMIT_CHARGED    # no report, or no cost in it: charged the limit it had
        else:
            basis = "the command's own report"
        now = files_in(copy)
        changed = sorted(r for r in set(given) | set(now) if given.get(r) != now.get(r))
        mine = (lambda r: r.startswith(folder + "/")) if folder else \
            (lambda r: r in scope and isinstance(now.get(r), bytes))  # noqa: E731
        files = {r: now.get(r) for r in changed if mine(r)}
        if folder:
            after = files_in(copy / folder)
            files = {f"{folder}/{r}": after.get(r) for r in sorted(set(base) | set(after)) if base.get(r) != after.get(r)}
            bad = [r for r, b in files.items() if b == NOT_READ   # .git as a file system that ignores case reads it
                   or any(part.lower().rstrip(". ") == ".git" for part in r.split("/"))]
            if bad:                              # it would come back as a link out, or as a git hook
                error = error or f"{bad[0]}: {NOT_READ}, or under .git"
        try:
            files = {} if error else {r: b.decode() if b is not None else None for r, b in files.items()}
        except UnicodeDecodeError:
            error = "a changed file is not text"
        if folder and not error:
            text = json.dumps({"directory": folder, "files": {r[len(folder) + 1:]: t for r, t in files.items()}},
                              ensure_ascii=False, indent=1, sort_keys=True) + "\n"
            error = f"its change set is {len(text)} characters, over {CHANGE_SET_MAX}" \
                if len(text) > CHANGE_SET_MAX else None
            files = {scope[0]: text}
        return {"files": {} if error else files,
                "refused": [f"{r}: " + (f"outside {who}'s write scope" if folder or r not in scope else
                                        "removed, but this system reads it" if r not in now else f"{NOT_READ}; never read")
                            for r in changed if not mine(r)],
                "denied": [f"{d.get('tool_name')} {json.dumps(d.get('tool_input'), ensure_ascii=False)[:200]}"
                           for d in report.get("permission_denials") or [] if isinstance(d, dict)],
                "cost_usd": float(cost), "turns": turns if isinstance(turns, int) and turns > 0 else 1, "basis": basis,
                "models": sorted(m) if isinstance(m := report.get("modelUsage"), dict) else [], "error": error,
                "reported": "the command reported an error" if report.get("is_error") is True else None,
                "reply": reply[-REPLY_KEPT:] if isinstance(reply := report.get("result"), str) else ""}
