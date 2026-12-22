"""The checkpoint command of case 4.

A system runs the command named in `CASE4_CHECKPOINT` with the day's number as its one argument,
when the day's fills and book are on disk and before it writes `done`, and waits for it to
return (`README.md`, "The checkpoint"). The driver points that variable at a small command that
starts this file:

    python3 bench/case4/checkpoint.py --events <event folder> <day>

It leaves a request in the event folder and waits until the driver answers it. Exit 0: go on.
On the day of the kill the driver does not answer: it copies the state folder and kills the
process group, this command with it. Should this command outlive that, the driver tells it so
and it exits 1.

Without `--events` there is no driver to ask, and the command returns at once with exit 0.
Standard library only.
"""
import argparse
import os
import secrets
import time
from pathlib import Path

FOLDER = "checkpoint"
POLL_S = 0.005


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The checkpoint command of case 4.")
    parser.add_argument("--events", type=Path, help="the driver's event folder")
    parser.add_argument("day", help="the number of the day being run")
    args = parser.parse_args(argv)
    if args.events is None:
        return 0
    folder, token = args.events / FOLDER, secrets.token_hex(8)
    fresh = folder / f"{token}.new"
    fresh.write_text(args.day.strip() + "\n")
    os.replace(fresh, folder / f"{token}.request")
    answer = folder / f"{token}.reply"
    while not answer.exists():
        time.sleep(POLL_S)
    return 0 if answer.read_text().strip() == "go" else 1


if __name__ == "__main__":
    raise SystemExit(main())
