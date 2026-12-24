"""Column E of case 3: the system a large model wrote from scratch (`bench/case3/scratch/`), run on one state.

    python3 bench/case3/run_scratch.py <state dir> --out <dir> --who E/d1-1

The system is started the way its brief says, `python3 run.py <state dir> --out <dir>`, in a new
empty folder. The only modules of the case on its import path are byte copies of `reading.py`,
`check.py` and `call_model.py`, the three it was given when it was written. Its model calls go
through `call_model.call`, so through the ledger (`CASE3_LEDGER`) or the recorded replies
(`CASE3_REPLIES`, a flat list, as `call_model.py` reads it).

`<dir>/record.json` is written when the system handed in one JSON object; `<dir>/run.json` always:
`model_calls` and `usd` counted from the ledger's lines of this run (not from the system's own
word; the ledger may only have grown during the run, or the run is not a result), `seconds`, `attempts` (always 1: what the system asks again inside one run is its own
business and shows in the calls), and `exit`. A system that ran past the time limit, ended with
another exit code, or left something that is not a JSON object made no record.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import call_model  # noqa: E402

SCRATCH = HERE / "scratch"
GIVEN = ("reading.py", "check.py", "call_model.py")
FILES = ("meta.json", "macro.json", "micro.json", "crowd.json", "book.json", "quant.json")
TIMEOUT_S = 1200                       # the 20 minutes its brief gives one run


def _lines(ledger, who: str) -> list:
    try:
        rows = [json.loads(line) for line in Path(ledger).read_text().splitlines() if line.strip()]
    except OSError:
        return []
    return [row for row in rows if row.get("who") == who or str(row.get("who", "")).startswith(who + "/")]


def run(state_dir: Path, who: str, system: Path = SCRATCH) -> tuple:
    """(record or None, what run.json says). Raises CapReached when the ledger is at the cap."""
    replies, ledger = os.environ.get("CASE3_REPLIES"), os.environ.get("CASE3_LEDGER")
    if not (replies or ledger):
        raise ValueError("neither CASE3_LEDGER nor CASE3_REPLIES is set: no live call outside the ledger")
    if not replies and call_model.spent(ledger) >= call_model.CAP_USD:
        raise call_model.CapReached(f"the ledger has reached {call_model.CAP_USD:g} USD")
    if not (system / "run.py").is_file():
        return None, {"model_calls": 0, "usd": 0.0, "seconds": 0.0, "attempts": 0,
                      "exit": "no record: there is no system to run"}
    root = Path(tempfile.mkdtemp(prefix="case3-scratch-"))
    try:
        state, lib, out, code = root / "state", root / "lib", root / "out", root / "system"
        state.mkdir(), lib.mkdir(), out.mkdir()
        for name in FILES:
            shutil.copyfile(state_dir / name, state / name)
        for name in GIVEN:
            shutil.copyfile(HERE / name, lib / name)
        shutil.copytree(system, code, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "BUILD.json", "BRIEF.md"))
        before = len(json.loads(Path(replies).read_text())) if replies else len(_lines(ledger, who))
        held = b"" if replies or not Path(ledger).exists() else Path(ledger).read_bytes()   # the ledger as it stood
        env = {**os.environ, "PYTHONPATH": str(lib), "CASE3_WHO": who, "PYTHONDONTWRITEBYTECODE": "1"}
        started, problem = time.time(), None
        try:
            done = subprocess.run([sys.executable, str(code / "run.py"), str(state), "--out", str(out)], cwd=root,
                                  capture_output=True, text=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL, env=env)
            if done.returncode != 0:
                last = (done.stderr or done.stdout).strip().splitlines()[-1:] or [""]
                problem = f"the system ended with exit code {done.returncode}: {last[0][:200]}"
        except subprocess.TimeoutExpired:
            problem = f"the system ran past {TIMEOUT_S} seconds"
        seconds = round(time.time() - started, 1)
        if replies:
            calls, usd = before - len(json.loads(Path(replies).read_text())), 0.0
        elif not Path(ledger).exists() or not Path(ledger).read_bytes().startswith(held):
            # The system runs with this process's rights, so nothing but this check stands between it and
            # the ledger: a line taken out or changed is a run that cannot be counted, and is not a result.
            return None, {"model_calls": None, "usd": None, "seconds": seconds, "attempts": 1,
                          "exit": "no record: the ledger's earlier lines were changed during the run"}
        else:
            mine = _lines(ledger, who)[before:]
            calls, usd = len(mine), round(sum(float(row.get("usd") or 0.0) for row in mine), 6)
        record = None
        if problem is None:
            try:
                record = json.loads((out / "record.json").read_text())
            except (OSError, ValueError):
                problem = "the system left no record.json that is JSON"
            else:
                if not isinstance(record, dict):
                    record, problem = None, "what the system left is not a JSON object"
        account = {"model_calls": calls, "usd": usd, "seconds": seconds, "attempts": 1,
                   "exit": "record" if record is not None else f"no record: {problem}"}
        if not replies and call_model.spent(ledger) >= call_model.CAP_USD:
            raise call_model.CapReached(f"the ledger has reached {call_model.CAP_USD:g} USD")
        return record, account
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run the system written from scratch on one state (column E).")
    parser.add_argument("state", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--who", default="E", help="written to the ledger beside each call")
    parser.add_argument("--system", type=Path, default=SCRATCH, help="the system to run (default: scratch/)")
    args = parser.parse_args(argv)
    if not (os.environ.get("CASE3_LEDGER") or os.environ.get("CASE3_REPLIES")):
        parser.error("set CASE3_LEDGER (a live run) or CASE3_REPLIES (recorded replies)")
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        record, account = run(args.state.resolve(), args.who, args.system.resolve())
    except call_model.CapReached as stop:
        (args.out / "run.json").write_text(json.dumps({"exit": f"stopped: {stop}"}, indent=2) + "\n")
        return 2
    if record is not None:
        (args.out / "record.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    (args.out / "run.json").write_text(json.dumps(account, indent=2, ensure_ascii=False) + "\n")
    return 0 if record is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
