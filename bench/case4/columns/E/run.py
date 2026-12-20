"""One day of the desk:  python3 system/run.py <day folder> --state <state folder>

Scoring, debate, book, checkpoint, done. Each step first looks at what the state folder already
holds and adds only what is missing, so a day that was killed anywhere is finished by running it
again, and a day that is finished is left exactly as it is.

What the state folder holds beyond the files the page names:
    days/<day>/closes.json        the day's closes, for tomorrow's scoring
    days/<day>/book_before.json   the book before the day's first fill
    days/<day>/work/              the replies of the debate accepted so far
"""
import argparse
import os
import shlex
import subprocess
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.append(str(HERE.parent))                 # reading.py, check.py, model.py when not already on the path

import book as bk                                 # noqa: E402
import reading                                    # noqa: E402


def checkpoint(day: int) -> None:
    command = os.environ.get("CASE4_CHECKPOINT")
    if not command:
        return
    argv = [command] if os.path.exists(command) else shlex.split(command)
    try:
        subprocess.run(argv + [str(day)])
    except OSError:
        subprocess.run(f"{command} {day}", shell=True)


def run(day_dir: Path, state: Path) -> int:
    meta = bk.read_json(day_dir / "meta.json")
    day, symbols, benchmark = int(meta["day"]), list(meta["symbols"]), meta.get("benchmark", "BMKX")
    here = state / "days" / str(day)
    if (here / "done").exists():
        return 0
    here.mkdir(parents=True, exist_ok=True)
    closes = bk.read_json(day_dir / "closes.json")

    # What later steps and later days need, kept before anything is changed.
    if not (here / "closes.json").exists():
        bk.write_atomic(here / "closes.json", bk.dumps(closes, indent=1))
    if not (here / "book_before.json").exists():
        source = day_dir / "book.json" if day == 1 or not (state / "book.json").exists() else state / "book.json"
        before = bk.read_json(source) if source.exists() else {"cash": 0, "positions": {}}
        bk.write_atomic(here / "book_before.json", bk.dumps(before, indent=1))
    before = bk.read_json(here / "book_before.json")
    before = {"cash": before.get("cash", 0), "positions": dict(before.get("positions") or {})}

    calls_file, scores_file, fills_file = state / "calls.jsonl", state / "scores.jsonl", state / "fills.jsonl"

    # Stage 1: yesterday's calls against today's closes.
    calls = bk.read_lines(calls_file)
    yesterday = state / "days" / str(day - 1) / "closes.json"
    if day >= 2 and yesterday.exists():
        due = [call for call in calls if call.get("day") == day - 1]
        bk.add_lines(scores_file, bk.scores_for(due, bk.read_json(yesterday), closes, benchmark, day), "call")
    else:
        bk.add_lines(scores_file, [], "call")

    # Stage 2: the debate. A record once written is the day's record for good.
    record_file = here / "record.json"
    record = None
    if record_file.exists():
        try:
            record = bk.read_json(record_file)
        except ValueError:
            record = None
    if not isinstance(record, dict):
        import debate
        scores = bk.read_lines(scores_file)
        track = bk.track_record(calls, scores)
        benched = bk.benched(scores) if day >= 4 else set()      # the rule added from day 4
        record = debate.make_record(debate.Day(day_dir, meta, closes, before, track, benched), here / "work")
        bk.write_atomic(record_file, bk.dumps(record, indent=2))
        record = bk.read_json(record_file)
    bk.add_lines(calls_file, bk.calls_of(record, symbols, day), "id")

    # Stage 3: the plans on the book at today's closes.
    synthesis = record.get("synthesis") if isinstance(record.get("synthesis"), dict) else {}
    fills, after = bk.apply_plans(before, synthesis.get("trade_plans"), closes, symbols, day)
    bk.add_lines(fills_file, fills, "id")
    bk.write_atomic(state / "book.json", bk.dumps(after, indent=2))

    checkpoint(day)
    (here / "done").touch()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", type=Path)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    try:
        return run(args.day, args.state)
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
