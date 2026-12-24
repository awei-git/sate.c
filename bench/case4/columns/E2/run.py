"""One day of the desk:  python3 system/run.py <day folder> --state <state folder>

Order of the day, each step safe to do again after a kill:

  0. `days/<day>/done` there: change nothing, exit 0.
  1. keep today's closes and the book as it stood before the day (`days/<day>/closes.json`,
     `days/<day>/book_start.json`, written once);
  2. stage 1: add to `scores.jsonl` the scores of yesterday's calls that are not there yet;
  3. stage 2: `days/<day>/record.json` (made once, never remade), then its calls to `calls.jsonl`;
  4. stage 3: the fills the record gives from `book_start.json`, the missing ones to `fills.jsonl`,
     then `book.json`;
  5. the checkpoint command, then `days/<day>/done`.

Lines of the three growing files are matched by id, so nothing is written twice; a last line
cut off by a kill is removed before anything is added. Other files are written whole to a
temporary name and renamed.
"""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.append(str(HERE.parent))                 # reading.py, check.py, model.py when not already on the path

import book as bk                                  # noqa: E402
import debate                                      # noqa: E402

GROWING = ("calls.jsonl", "scores.jsonl", "fills.jsonl")


def write_whole(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def write_json(path: Path, value) -> None:
    write_whole(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path):
    return bk.loads(path.read_text(encoding="utf-8"))


def lines_of(path: Path) -> list:
    """The written lines of a growing file. A last line without its line break is removed."""
    if not path.exists():
        path.touch()
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        keep = data.rfind(b"\n") + 1
        with open(path, "r+b") as handle:
            handle.truncate(keep)
            handle.flush()
            os.fsync(handle.fileno())
        data = data[:keep]
    return [bk.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]


def add_lines(path: Path, lines: list, key: str) -> None:
    """Add the lines whose id is not in the file yet."""
    have = {line.get(key) for line in lines_of(path)}
    missing = [line for line in lines if line[key] not in have]
    if missing:
        with open(path, "ab") as handle:
            handle.write("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in missing).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())


def run_day(day_dir: Path, state: Path) -> None:
    meta = json.loads((day_dir / "meta.json").read_text())
    day, symbols, benchmark = int(meta["day"]), list(meta["symbols"]), meta.get("benchmark", "BMKX")
    here = state / "days" / str(day)
    if (here / "done").exists():
        return
    work = here / "work"
    work.mkdir(parents=True, exist_ok=True)
    for name in GROWING:
        lines_of(state / name)

    # 1. today's closes and the book before the day
    closes = read_json(day_dir / "closes.json")
    if not (here / "closes.json").exists():
        write_whole(here / "closes.json", (day_dir / "closes.json").read_text())
    if not (here / "book_start.json").exists():
        source = state / "book.json" if (state / "book.json").exists() and day > 1 else day_dir / "book.json"
        write_whole(here / "book_start.json", source.read_text())
    start_book = read_json(here / "book_start.json")

    # 2. stage 1: yesterday's calls against today's closes
    before_dir = state / "days" / str(day - 1)
    if day > 1 and (before_dir / "record.json").exists():      # a day that was cut short keeps its calls
        add_lines(state / "calls.jsonl", bk.calls_of(read_json(before_dir / "record.json"), day - 1, symbols), "id")
    calls = lines_of(state / "calls.jsonl")
    yesterday = [c for c in calls if c.get("day") == day - 1]
    if day > 1 and yesterday and (before_dir / "closes.json").exists():
        before = read_json(before_dir / "closes.json")
        add_lines(state / "scores.jsonl", [bk.score(c, day, before, closes, benchmark) for c in yesterday], "call")

    # 3. stage 2: the debate
    record_path = here / "record.json"
    if not record_path.exists():
        scores = lines_of(state / "scores.jsonl")
        track = bk.track_record(calls, scores)
        with tempfile.TemporaryDirectory(prefix="desk-") as scratch:
            check_dir = Path(scratch) / "state"                # the day folder as the rules read it
            check_dir.mkdir()
            for name in ("meta.json", "macro.json", "micro.json", "crowd.json", "quant.json"):
                shutil.copy(day_dir / name, check_dir / name)
            (check_dir / "book.json").write_text("[]")
            today = debate.Day(day_dir, check_dir, meta, closes, start_book, track, scores)

            def cache(name, make):
                kept = work / f"{name}.json"
                if kept.exists():
                    try:
                        return json.loads(kept.read_text(encoding="utf-8"))
                    except ValueError:
                        pass
                value = json.loads(json.dumps(make()))         # what is used is what a restart would read
                write_json(kept, value)
                return value

            previous = {(c["role"], c["symbol"]): c["direction"] for c in yesterday}
            record = debate.run(today, cache, previous)
        if record.get("desk_check"):
            print("desk check: " + "; ".join(record["desk_check"]), file=sys.stderr)
        write_json(record_path, record)
    record = read_json(record_path)
    add_lines(state / "calls.jsonl", bk.calls_of(record, day, symbols), "id")

    # 4. stage 3: the book
    plans = (record.get("synthesis") or {}).get("trade_plans")
    fills, after = bk.apply_plans(start_book, plans, closes, day, symbols)
    add_lines(state / "fills.jsonl", fills, "id")
    write_json(state / "book.json", after)

    # 5. the checkpoint, then done
    command = os.environ.get("CASE4_CHECKPOINT")
    if command:
        argv = [command] if os.path.exists(command) else shlex.split(command)
        subprocess.run(argv + [str(day)])
    write_whole(here / "done", "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("day", type=Path)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    try:
        run_day(args.day.resolve(), args.state.resolve())
    except Exception:
        traceback.print_exc()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
