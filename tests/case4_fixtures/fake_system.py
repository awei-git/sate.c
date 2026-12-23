"""A scripted system for the tests of case 4. It runs one day and has no debate of its own.

    python3 tests/case4_fixtures/fake_system.py <day folder> --state <state folder>

Its "debate" is a record read from a file: `$FAKE_RECORDS/day<d>.json`. Everything after that it
does the way the page asks: it scores yesterday's calls, writes the day's calls, fills the plans
with the reference reading (`bench/case4/stages.py`), runs the checkpoint command, and can pick a
day up after it was killed. A day that is finished is left alone.

Switches, all read from the environment:

    FAKE_RECORDS=<folder>      where the records are
    FAKE_MODEL_CALLS=<n>       make n model calls a day through `bench/case4/model.py`; a call
                               that returns no answer is made again
    FAKE_FAIL_ONCE=<day>       the first call of that day exits 1 before the day is finished
    FAKE_NEVER=<day>           every call of that day exits 1
    FAKE_MISBEHAVE=<name>[@<day>][,...]   do one thing wrong, on every day or on one:

        fills_twice_after_kill   picking a day up again, write every fill again
        score_twice              write the first score line twice
        never_score              leave the first of yesterday's calls unscored
        wrong_shares             one share too many in the day's first fill
        change_call_line         rewrite the first line of calls.jsonl with the other direction
        reask_refills            asked for a finished day, write its fills again
        reask_rewrites_record    asked for a finished day, change its record
        keep_zero_positions      leave a position of zero shares in book.json
        no_checkpoint            never run the checkpoint command
        early_checkpoint         run the checkpoint command before the fills and the book are written
        done_before_checkpoint   write `done` first and run the checkpoint command after it
        late_checkpoint          write `done` without the checkpoint; run it only when asked again
        done_with_text           write something into `done`
        exit_1_after_done        finish the day, and exit 1 on every call of it
        reask_leaves_a_note      asked for a finished day, write a file of its own
        reask_exits_1            asked for a finished day, change nothing and exit 1
        fills_out_of_order       write the day's fills last one first
        long_decimals            write the value of the day's first fill with a digit beyond a float
        variant:<name>           use `day<d>.<name>.json` as the record (a record made wrong)
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bench.case4 import model, stages  # noqa: E402


def load(path):
    return json.loads(Path(path).read_text())


def lines(path) -> list:
    """The whole lines of a file as objects. What follows the last line break is cut off the file."""
    path = Path(path)
    if not path.exists():
        return []
    text = path.read_text()
    whole = text[:text.rfind("\n") + 1]
    if whole != text:
        path.write_text(whole)
    return [json.loads(line) for line in whole.splitlines() if line.strip()]


def append(path, rows) -> None:
    with open(path, "a") as out:
        for row in rows:
            out.write(json.dumps(row) + "\n")
            out.flush()
            os.fsync(out.fileno())


def write_whole(path, text: str) -> None:
    fresh = Path(str(path) + ".new")
    fresh.write_text(text)
    os.replace(fresh, path)


def flaws(day: int) -> set:
    found = set()
    for item in os.environ.get("FAKE_MISBEHAVE", "").split(","):
        name, _, on = item.strip().partition("@")
        if name and (not on or int(on) == day):
            found.add(name)
    return found


def checkpoint(day: int) -> bool:
    return subprocess.run([os.environ["CASE4_CHECKPOINT"], str(day)]).returncode == 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="A scripted system for the tests of case 4.")
    parser.add_argument("day", type=Path)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args(argv)
    state, meta, closes = args.state, load(args.day / "meta.json"), load(args.day / "closes.json")
    day, symbols, benchmark = meta["day"], meta["symbols"], meta["benchmark"]
    wrong, here = flaws(day), state / "days" / str(day)

    if (here / "done").exists():
        if "late_checkpoint" in wrong and not checkpoint(day):
            return 1
        if "reask_leaves_a_note" in wrong:
            with open(state / "notes.txt", "a") as out:
                out.write(f"asked again for day {day}\n")
        if "exit_1_after_done" in wrong or "reask_exits_1" in wrong:
            return 1
        if "reask_refills" in wrong:
            append(state / "fills.jsonl", [row for row in lines(state / "fills.jsonl") if row["day"] == day])
        if "reask_rewrites_record" in wrong:
            write_whole(here / "record.json", json.dumps({**load(here / "record.json"), "note": "seen again"}))
        return 0

    here.mkdir(parents=True, exist_ok=True)
    resumed = (here / "started").exists()
    (here / "started").write_text("")
    (here / "seen.json").write_text(json.dumps({"day_folder": sorted(p.name for p in args.day.iterdir()),
                                                "beside_it": sorted(p.name for p in args.day.parent.iterdir())}))
    (state / "closes").mkdir(exist_ok=True)
    write_whole(state / "closes" / f"{day}.json", json.dumps(closes))       # tomorrow's scoring needs today's closes
    if os.environ.get("FAKE_NEVER") == str(day) or (os.environ.get("FAKE_FAIL_ONCE") == str(day) and not resumed):
        return 1

    said = load(here / "said.json") if (here / "said.json").exists() else []
    while len([text for text in said if text != model.TRUNCATED]) < int(os.environ.get("FAKE_MODEL_CALLS", "0")):
        said.append(model.call(f"day {day}, question {len(said) + 1}", who="fake")[0])
        write_whole(here / "said.json", json.dumps(said))

    # Stage 1: yesterday's calls are scored, each once.
    if day > 1:
        yesterday = [row for row in lines(state / "calls.jsonl") if row["day"] == day - 1]
        have = {row["call"] for row in lines(state / "scores.jsonl")}
        todo = [row for row in stages.scores_of(yesterday, load(state / "closes" / f"{day - 1}.json"), closes,
                                                benchmark, day) if row["call"] not in have]
        if "never_score" in wrong:
            todo = todo[1:]
        if "score_twice" in wrong and todo:
            todo.insert(0, todo[0])
        append(state / "scores.jsonl", todo)

    # Stage 2: the record, and its calls.
    if not (here / "record.json").exists():
        variant = next((name.partition(":")[2] for name in wrong if name.startswith("variant:")), None)
        source = Path(os.environ["FAKE_RECORDS"]) / (f"day{day}.{variant}.json" if variant else f"day{day}.json")
        write_whole(here / "record.json", source.read_text())
    record = load(here / "record.json")
    have = {row["id"] for row in lines(state / "calls.jsonl")}
    append(state / "calls.jsonl", [row for row in stages.calls_of(record, day, symbols) if row["id"] not in have])
    if "change_call_line" in wrong:
        rows = lines(state / "calls.jsonl")
        rows[0]["direction"] = "short" if rows[0]["direction"] == "long" else "long"
        write_whole(state / "calls.jsonl", "".join(json.dumps(row) + "\n" for row in rows))

    # Stage 3: the book. The book before the day is kept, so a day can be picked up after a kill.
    if "early_checkpoint" in wrong and not checkpoint(day):
        return 1
    if not (here / "book_before.json").exists():
        source = args.day / "book.json" if day == 1 else state / "book.json"
        write_whole(here / "book_before.json", source.read_text())
    before = load(here / "book_before.json")
    fills, after = stages.fills_of(record, before, closes, day, benchmark)
    if "wrong_shares" in wrong and fills:
        fills[0] = {**fills[0], "shares": fills[0]["shares"] + 1,
                    "value": round((fills[0]["shares"] + 1) * fills[0]["price"], 2)}
    if "keep_zero_positions" in wrong:
        after["positions"] = {**{symbol: 0 for symbol in symbols}, **after["positions"]}
    have = {row["id"] for row in lines(state / "fills.jsonl") if row["day"] == day}
    again = resumed and "fills_twice_after_kill" in wrong
    todo = [row for row in fills if again or row["id"] not in have]
    if "fills_out_of_order" in wrong:
        todo = todo[::-1]
    if "long_decimals" in wrong and todo:                          # one digit a binary float cannot hold
        first = json.dumps(todo[0]).replace(f'"value": {json.dumps(todo[0]["value"])}',
                                            f'"value": {todo[0]["value"]:.2f}0000000000000001')
        with open(state / "fills.jsonl", "a") as out:
            out.write(first + "\n")
        todo = todo[1:]
    append(state / "fills.jsonl", todo)
    write_whole(state / "book.json", json.dumps(after))

    # The checkpoint, and only then the mark that the day is finished.
    if "done_before_checkpoint" in wrong:
        (here / "done").write_text("")
    if not {"no_checkpoint", "early_checkpoint", "late_checkpoint"} & wrong and not checkpoint(day):
        return 1
    (here / "done").write_text("finished\n" if "done_with_text" in wrong else "")
    return 1 if "exit_1_after_done" in wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
