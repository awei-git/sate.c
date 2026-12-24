"""The driver of case 4: one world, one column, four days, with the events of the page.

    python3 bench/case4/drive.py --world <batch>/inputs/<world> --out <folder> \\
        (--answers <batch>/answers/<world>.json | --fail-call K) \\
        [--from-day N] [--until-day N] [--timeout SECONDS] [--who TEXT] -- <command ...>

The command is the system. Each call of it gets a day folder and the state folder:

    <command ...> <day folder> --state <state folder>

A command that holds `{day}` or `{state}` gets the two folders put in at those places and
nothing added at the end.

What the driver does (`README.md`, "One day" and "What happens during the run"):

- It makes `<out>/state/` empty before day 1 and never writes in it.
- For each call it copies that day's folder, alone, to a new place and starts the command there
  in a process group of its own. The copy is removed after the call.
- Day 2: the k-th model call of the day returns text that is no answer. The driver only says so
  in the event state (`<out>/events/`, named to the system in `CASE4_EVENTS`); `model.py` and
  the stand-in for `claude` in `events.py` make it happen. K comes from the world's answers
  (`events.failed_call`), which the generator drew from the seed.
- Every day: the system is given a checkpoint command in `CASE4_CHECKPOINT`. It runs it when
  the day's fills and book are on disk, before it writes `done`, and waits. On every day but the
  third the driver lets the command return.
- Day 3: when the checkpoint is reached, the driver copies the state folder and kills the whole
  process group with SIGKILL. The command never returns. This happens once; then the day is
  asked for again.
- A day is finished after a call that exits 0 and leaves `days/<day>/done`, when the checkpoint
  was reached on that day. `done` is the file the page describes: a file, and empty. Anything
  else at that place does not finish a day. A finished day is asked for again right away, once.
  A day that did not finish is asked once more; if it still did not finish, the driver goes on
  to the next day and writes down the day the world-run failed from. The call the driver killed
  is not the system's one more try.
- A call that runs past the time limit has its process group killed.
- After every call the whole state folder is copied to `<out>/copies/<nn>-day<d>-<what>/` and
  the call is written to `<out>/account.json`: exit code, seconds, model calls and USD, which
  event happened, whether the checkpoint was reached, whether `days/<day>/done` was already
  there when it was (`done_at_checkpoint`; null when it was not reached), whether the day was
  finished. Beside every copy the driver writes `<out>/copies/<name>.files.json`: every file of
  the copy by its path, with its sha256 and its size, sorted by path. The judge compares these
  lists to see that a finished day asked for again was left as it was. `<what>` is
  `first`, `again` (after the kill), `retry` (after a call that did not finish) or `reask` (a
  finished day asked for again). The copy of the call that was killed is the one taken at the
  checkpoint, and its `<what>` is `checkpoint`. What the command printed is kept in
  `<out>/logs/`.

Model calls of a call are counted from the ledger lines it added (`CASE3_LEDGER`, the lines
whose `who` starts with this call's name), and their USD summed. Without a ledger, as in a run
on recorded replies, they are counted from the event state.

The sealed run stops after day 3 and goes on later from the same folder:

    drive.py --world W --out OUT --answers A --until-day 3 -- <command>
    drive.py --world W --out OUT --from-day 4 -- <command>

The lock and the seal are not here.
"""
import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case4 import events as event_state  # noqa: E402

DAYS = (1, 2, 3, 4)
TIMEOUT_S = 1800                       # one call of the system
POLL_S = 0.01                          # how often the driver looks for a checkpoint request
FAIL_DAY, KILL_DAY = 2, 3


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def marked(path) -> bool:
    """`days/<day>/done` as the page describes it: a file, and empty. The judge reads it the same way."""
    path = Path(path)
    try:
        return path.is_file() and not path.is_symlink() and path.stat().st_size == 0
    except OSError:
        return False


def files_of(folder) -> list:
    """Every file under a folder as `{"path", "sha256", "size"}`, sorted by path. A link is not
    followed: it is listed by where it points, and marked `"link": true`. The judge's `files_of`
    is the same reading, for a copy that has no list beside it."""
    found = []

    def walk(at, prefix: str) -> None:
        with os.scandir(at) as entries:
            for entry in sorted(entries, key=lambda item: item.name):
                name = prefix + entry.name
                if entry.is_symlink():
                    target = os.fsencode(os.readlink(entry.path))
                    found.append({"path": name, "sha256": hashlib.sha256(target).hexdigest(), "size": len(target),
                                  "link": True})
                elif entry.is_dir(follow_symlinks=False):
                    walk(entry.path, name + "/")
                elif entry.is_file(follow_symlinks=False):
                    digest, size = hashlib.sha256(), 0
                    with open(entry.path, "rb") as handle:
                        for block in iter(lambda: handle.read(1 << 20), b""):
                            digest.update(block)
                            size += len(block)
                    found.append({"path": name, "sha256": digest.hexdigest(), "size": size})

    walk(folder, "")
    return sorted(found, key=lambda item: item["path"])


def _kill(proc) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _ledger_rows(ledger, offset: int) -> list:
    """The lines the ledger gained after OFFSET."""
    if not ledger or not Path(ledger).exists():
        return []
    with open(ledger, "rb") as handle:
        handle.seek(offset)
        text = handle.read().decode("utf-8", errors="replace")
    rows = []
    for line in text.splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return [row for row in rows if isinstance(row, dict)]


def shown(command: list) -> list:
    """The command as the account keeps it: a path inside this repository from its root, any other
    path by its last name. The account is published, and a path says where a machine keeps things."""
    words = []
    for word in command:
        path = Path(word)
        if path.is_absolute():
            word = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
        words.append(word)
    return words


def fill_in(command: list, day_dir: Path, state: Path) -> list:
    """The command line of one call."""
    if any("{day}" in word or "{state}" in word for word in command):
        return [word.replace("{day}", str(day_dir)).replace("{state}", str(state)) for word in command]
    return [*command, str(day_dir), "--state", str(state)]


class WorldRun:
    """One world-run in OUT. `run(from_day, until_day)` gives the account."""

    def __init__(self, command: list, world, out, fail_call: int | None = None, timeout_s: float = TIMEOUT_S,
                 who: str = "", log=print):
        self.command, self.world, self.out = list(command), Path(world).resolve(), Path(out).resolve()
        self.timeout_s, self.who, self.log = timeout_s, who or os.environ.get("CASE3_WHO", ""), log
        self.state, self.events = self.out / "state", event_state.Events(self.out / "events")
        self.account = {"world": self.world.name, "command": shown(self.command), "fail_call": fail_call,
                        "timeout_s": timeout_s, "calls": [], "checkpoints": [], "kill": None, "days_finished": [],
                        "failed_from_day": None}

    def _save(self) -> None:
        fresh = self.out / "account.json.new"
        fresh.write_text(json.dumps(self.account, indent=2) + "\n")
        os.replace(fresh, self.out / "account.json")

    def _call(self, day: int, what: str) -> dict:
        """Start the system once for DAY, wait for it or kill it, copy the state, write it down."""
        n = len(self.account["calls"]) + 1
        name = f"{n:02d}-day{day}-{what}"
        self.events.set(day, self.account["fail_call"] if day == FAIL_DAY else None, name)
        ledger = os.environ.get("CASE3_LEDGER")
        ledger_at, who = _size(Path(ledger)) if ledger else 0, "/".join(part for part in (self.who, name) if part)
        env = {**os.environ, event_state.ENV: str(self.events.folder), "CASE3_WHO": who,
               event_state.CHECKPOINT_ENV: str(self.events.command), "PYTHONDONTWRITEBYTECODE": "1"}
        root = Path(tempfile.mkdtemp(prefix="case4-day-"))
        code, reached, done_then, copy, started = None, False, None, None, time.monotonic()
        at_checkpoint = None                          # the list of the state's files when the checkpoint was first reached

        def checkpoints(proc) -> None:
            """Answer the checkpoint requests that have come in; on the day of the kill, do not."""
            nonlocal reached, done_then, copy, at_checkpoint
            for token, said in self.events.requests():
                if said != str(day):
                    self.events.answer(token)
                    continue
                if not reached:                       # the system waits here: was `done` written before it asked?
                    done_then = os.path.lexists(self.state / "days" / str(day) / "done")
                    at_checkpoint = f"{name}.at-checkpoint.files.json"     # and what is on disk while it waits
                    fresh = self.out / "copies" / (at_checkpoint + ".new")
                    fresh.write_text(json.dumps(files_of(self.state), indent=1) + "\n")
                    os.replace(fresh, self.out / "copies" / at_checkpoint)
                reached = True
                if day == KILL_DAY and self.account["kill"] is None and proc.poll() is None:
                    copy = f"{n:02d}-day{day}-checkpoint"
                    shutil.copytree(self.state, self.out / "copies" / copy, symlinks=True)
                    _kill(proc)
                    self.account["kill"] = {"landed": proc.wait() == -signal.SIGKILL, "call": name, "copy": copy}
                    self.events.answer(token, "killed")
                else:
                    self.events.answer(token)

        try:
            day_dir = root / f"day{day}"
            day_dir.mkdir()
            for path in sorted((self.world / f"day{day}").iterdir()):
                if path.is_file():
                    shutil.copyfile(path, day_dir / path.name)
            with open(self.out / "logs" / f"{name}.log", "wb") as printed:
                try:
                    proc = subprocess.Popen(fill_in(self.command, day_dir, self.state), cwd=root, env=env,
                                            stdin=subprocess.DEVNULL, stdout=printed, stderr=subprocess.STDOUT,
                                            start_new_session=True)
                except OSError as error:
                    proc, code = None, f"not started: {type(error).__name__}"
                while proc is not None:
                    try:
                        code = proc.wait(timeout=POLL_S)
                    except subprocess.TimeoutExpired:
                        code = None
                    checkpoints(proc)
                    if code is None and proc.poll() is not None:
                        code = proc.returncode
                    if code is not None:
                        break
                    if time.monotonic() - started > self.timeout_s:
                        _kill(proc)
                        proc.wait()
                        code = "timeout"
                        break
                if proc is not None:
                    _kill(proc)                       # whatever the system left running goes with it
            seconds = time.monotonic() - started
        finally:
            shutil.rmtree(root, ignore_errors=True)
        killed = copy is not None
        if not killed:
            copy = name
            shutil.copytree(self.state, self.out / "copies" / copy, symlinks=True)
        listed = self.out / "copies" / f"{copy}.files.json.new"
        listed.write_text(json.dumps(files_of(self.out / "copies" / copy), indent=1) + "\n")
        os.replace(listed, self.out / "copies" / f"{copy}.files.json")
        if reached and day not in self.account["checkpoints"]:
            self.account["checkpoints"].append(day)

        done = marked(self.state / "days" / str(day) / "done")
        counted = [line for line in self.events.log() if line.get("call") == name]
        failed = [line["n"] for line in counted if line.get("failed")]
        event = "killed at the checkpoint" if killed else None
        if failed:
            event = f"model call {failed[0]} of the day returned no answer"
        rows = [row for row in _ledger_rows(ledger, ledger_at) if str(row.get("who", "")).startswith(who)]
        live = bool(ledger) and not os.environ.get("CASE3_REPLIES")
        entry = {"n": n, "day": day, "what": what, "call": name, "copy": copy, "exit": code,
                 "seconds": round(seconds, 2), "model_calls": len(rows) if live else len(counted),
                 "usd": round(sum(float(row.get("usd") or 0.0) for row in rows), 6),
                 "failed_call": failed[0] if failed else None, "event": event, "checkpoint": reached,
                 "done_at_checkpoint": done_then, "at_checkpoint": at_checkpoint, "killed": killed,
                 "finished": code == 0 and done and day in self.account["checkpoints"]}
        self.account["calls"].append(entry)
        self._save()
        self.log(f"{name}: exit {code} · {entry['model_calls']} calls · {entry['usd']} USD · {entry['seconds']} s"
                 + (f" · {event}" if event else ""))
        return entry

    def _day(self, day: int) -> bool:
        """Every call of one day. True when the day was finished."""
        what, retried = "first", False
        while True:
            entry = self._call(day, what)
            if entry["finished"]:
                break
            if entry["killed"]:
                what = "again"
            elif retried:
                return False
            else:
                what, retried = "retry", True
        self._call(day, "reask")
        return True

    def run(self, from_day: int = 1, until_day: int = 4) -> dict:
        if from_day == 1:
            if self.state.exists() or (self.out / "copies").exists() or (self.out / "account.json").exists():
                raise ValueError("the output folder already holds a run; day 1 starts in an empty one")
        else:
            try:
                held = json.loads((self.out / "account.json").read_text())
            except (OSError, ValueError):
                raise ValueError("there is no run in the output folder to go on from") from None
            if not self.state.is_dir() or {call["day"] for call in held["calls"]} != set(range(1, from_day)):
                raise ValueError(f"the run in the output folder has not been taken to day {from_day - 1}, or beyond it")
            fail_call = held["fail_call"] if self.account["fail_call"] is None else self.account["fail_call"]
            self.account = {**held, "command": shown(self.command), "fail_call": fail_call, "timeout_s": self.timeout_s}
        if from_day <= FAIL_DAY <= until_day and self.account["fail_call"] not in range(1, 6):
            raise ValueError("the failed call of day 2 must be given, as a number from 1 to 5")
        if from_day == 1:
            for folder in (self.state, self.out / "copies", self.out / "logs"):
                folder.mkdir(parents=True)
            self.events.start()
        for day in range(from_day, until_day + 1):
            if self._day(day):
                self.account["days_finished"].append(day)
            elif self.account["failed_from_day"] is None:
                self.account["failed_from_day"] = day
            if day == KILL_DAY and self.account["kill"] is None:
                self.account["kill"] = {"landed": False, "why": "the checkpoint was not reached on day 3"}
            self._save()
        return self.account


def run_world(command: list, world, out, fail_call: int | None = None, from_day: int = 1, until_day: int = 4,
              timeout_s: float = TIMEOUT_S, who: str = "", log=print) -> dict:
    """Run COMMAND on the days FROM_DAY to UNTIL_DAY of WORLD in OUT. Gives what account.json holds."""
    return WorldRun(command, world, out, fail_call, timeout_s, who, log).run(from_day, until_day)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run one system on the four days of one world of case 4.")
    parser.add_argument("--world", required=True, type=Path, help="inputs/<world> of a batch")
    parser.add_argument("--out", required=True, type=Path, help="the folder of this world-run")
    parser.add_argument("--answers", type=Path, help="answers/<world>.json: the failed call of day 2 is read from it")
    parser.add_argument("--fail-call", type=int, choices=range(1, 6), help="the failed call of day 2, given by hand")
    parser.add_argument("--from-day", type=int, default=1, choices=DAYS)
    parser.add_argument("--until-day", type=int, default=4, choices=DAYS)
    parser.add_argument("--timeout", type=float, default=TIMEOUT_S, help="seconds one call may take")
    parser.add_argument("--who", default="", help="written to the ledger in front of each call's name")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="after `--`: the system's command")
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("give the system's command after `--`")
    if args.from_day > args.until_day:
        parser.error("--from-day is after --until-day")
    fail_call = args.fail_call
    try:
        if fail_call is None and args.answers is not None:
            fail_call = json.loads(args.answers.read_text())["events"]["failed_call"]
        account = run_world(command, args.world, args.out, fail_call, args.from_day, args.until_day, args.timeout, args.who)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    return 0 if account["failed_from_day"] is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
