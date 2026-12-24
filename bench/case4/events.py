"""The event state of a world-run of case 4: the driver's side of it, and the stand-in for `claude`.

The driver (`drive.py`) owns one folder for each world-run, outside the state folder. Two things
pass through it.

**Model calls.** The driver names the folder to the system in `CASE4_EVENTS` and writes there
which day is being run and, on day 2, which model call of the day gets no answer. Every model
call is counted in the folder before it is made. There are two ways in, and both count with the
same code (`model.count`):

- `model.py`, for a system written in Python.
- A stand-in for the `claude` command line, for a column whose engine starts `claude` itself:

      python3 bench/case4/events.py --as-claude <the arguments claude would get>

  `install_claude(bin_dir)` writes a command named `claude` that does this, and gives the
  environment to pass on with it. The stand-in counts the call. Then it prints the failed reply,
  or takes the next recorded reply (`CASE3_REPLIES`), or starts the real `claude` and passes its
  output on unchanged.

  An engine may hold its model calls in a sandbox that cannot write to the event folder. Then
  the adapter of that column starts a `Keeper` in its own process and names it in
  `CASE4_KEEPER`. The stand-in asks the keeper over the loopback network; the keeper counts the
  call, and writes the ledger line when the call is over. `Keeper` is case 3's keeper with that
  one addition.

  A process that calls through `model.py` sets `CASE4_COUNTED` for the commands it starts, so a
  stand-in on its `PATH` does not count the same call a second time.

**The checkpoint.** `Events.start()` writes a small command, `<folder>/checkpoint-command`, and
the driver names it to the system in `CASE4_CHECKPOINT`. A system that runs it leaves a request
in the folder and waits (`checkpoint.py`). The driver sees the request (`requests()`) and either
answers it (`answer(token)`) or, on the day of the kill, does not.

Files of the folder:

    now.json              {"day": 2, "fail_call": 3 or null, "call": "03-day2-first"}
    log.jsonl             one line per model call: {"day", "n", "failed", "who", "call"}
    checkpoint-command    what CASE4_CHECKPOINT names
    checkpoint/           <token>.request and <token>.reply
"""
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case4 import checkpoint, model  # noqa: E402
from bench.case4.model import COUNTED_ENV, TRUNCATED  # noqa: E402,F401
from bench.case3 import run_package  # noqa: E402

call_model = model.call_model
ENV = model.EVENTS_ENV
CHECKPOINT_ENV = "CASE4_CHECKPOINT"
KEEPER_ENV = "CASE4_KEEPER"
REAL_ENV = "CASE4_REAL_CLAUDE"


class Events:
    """The event state in one folder."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.command = self.folder / "checkpoint-command"

    def start(self) -> None:
        (self.folder / checkpoint.FOLDER).mkdir(parents=True, exist_ok=True)
        (self.folder / "log.jsonl").touch()
        run_package._command(self.command, sys.executable, str(Path(checkpoint.__file__).resolve()),
                             "--events", str(self.folder))

    def set(self, day: int, fail_call: int | None, call: str) -> None:
        """What the driver writes before it starts the system."""
        fresh = self.folder / "now.json.new"
        fresh.write_text(json.dumps({"day": day, "fail_call": fail_call, "call": call}) + "\n")
        os.replace(fresh, self.folder / "now.json")

    def begin(self, who: str = "") -> tuple:
        """Count one model call: (its number among the day's calls, whether it gets no answer)."""
        return model.count(self.folder, who)

    def log(self) -> list:
        try:
            text = (self.folder / "log.jsonl").read_text()
        except OSError:
            return []
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def requests(self) -> list:
        """The checkpoint requests not yet answered: (token, the day the system gave)."""
        found = []
        for path in sorted((self.folder / checkpoint.FOLDER).glob("*.request")):
            if not path.with_suffix(".reply").exists():
                found.append((path.stem, path.read_text().strip()))
        return found

    def answer(self, token: str, word: str = "go") -> None:
        """Let the checkpoint command return: `go`, or anything else for exit 1."""
        fresh = self.folder / checkpoint.FOLDER / f"{token}.answer"
        fresh.write_text(word + "\n")
        os.replace(fresh, self.folder / checkpoint.FOLDER / f"{token}.reply")


def current() -> Events | None:
    """The event state the driver named, or None when there is no driver."""
    folder = os.environ.get(ENV)
    return Events(folder) if folder else None


# -- for a column whose engine starts `claude` itself

class Keeper(run_package.Keeper):
    """Case 3's keeper of the ledger, asking the event state at the start of each call."""

    def __init__(self, ledger, who: str, events: Events, transcript=None):
        super().__init__(ledger, who, transcript)
        self.events = events

    def answer(self, said: dict) -> dict:
        got = super().answer(said)
        if said.get("op") == "begin" and got.get("go"):
            got["fail"] = self.events.begin(f"{self.who}/call{got['n']}")[1]
        return got


def _tell(said: dict) -> dict:
    port, token = os.environ[KEEPER_ENV].split(":")
    with socket.create_connection(("127.0.0.1", int(port)), timeout=30) as line:
        line.sendall((json.dumps({**said, "token": token}) + "\n").encode())
        return json.loads(line.makefile().readline())


def _after(argv: list, flag: str):
    return argv[argv.index(flag) + 1] if flag in argv[:-1] else None


def as_claude(argv: list) -> int:
    """What is started in place of `claude`: count, then fail, replay or pass on."""
    kept, n, failed = os.environ.get(KEEPER_ENV), None, False
    if kept:
        try:
            may = _tell({"op": "begin"})
        except (OSError, ValueError, KeyError) as bad:
            may = {"go": False, "why": f"the keeper does not answer ({type(bad).__name__})"}
        if not may.get("go"):                     # no call is made: the caller reads this as a call that failed
            print(json.dumps({"is_error": True, "result": f"not called: {may.get('why')}", "total_cost_usd": 0.0}))
            return 1
        n, failed = may["n"], bool(may.get("fail"))
    elif current() is not None and not os.environ.get(COUNTED_ENV):
        failed = current().begin("claude")[1]

    prompt, system = _after(argv, "-p"), _after(argv, "--system-prompt")
    code, error, usd, tokens, text = 0, b"", 0.0, {}, None
    if failed:
        output = json.dumps({"is_error": False, "result": TRUNCATED, "total_cost_usd": 0.0, "usage": {}}).encode()
    elif os.environ.get("CASE3_REPLIES"):
        try:
            text = call_model._recorded(os.environ["CASE3_REPLIES"], prompt or "", system)
            output = json.dumps({"is_error": False, "result": text, "total_cost_usd": 0.0, "usage": {}}).encode()
        except call_model.ModelFailed as none_left:
            output, code = json.dumps({"is_error": True, "result": str(none_left), "total_cost_usd": 0.0}).encode(), 1
    else:
        done = subprocess.run([os.environ[REAL_ENV], *argv], stdin=subprocess.DEVNULL, capture_output=True)
        output, error, code = done.stdout, done.stderr, done.returncode
        try:
            reply = json.loads(output)
            usd = float(reply.get("total_cost_usd") or 0.0)
            used = reply.get("usage") if isinstance(reply.get("usage"), dict) else {}
            tokens = {key: used[key] for key in call_model.TOKENS if isinstance(used.get(key), int)}
            if not code and not reply.get("is_error") and isinstance(reply.get("result"), str):
                text = reply["result"]
        except (ValueError, AttributeError, TypeError):
            pass
    if kept:
        try:
            _tell({"op": "end", "n": n, "usd": usd, "tokens": tokens, "ok": text is not None,
                   "prompt": prompt, "text": text})
        except (OSError, ValueError):             # the keeper writes the call down without a price when it closes
            pass
    sys.stdout.buffer.write(output)
    sys.stderr.buffer.write(error)
    return code


def install_claude(bin_dir) -> dict:
    """Write the stand-in as `<bin_dir>/claude`. Gives the environment to add for the system: a
    `PATH` with `bin_dir` first and, when there is a real `claude`, where it is."""
    bin_dir = Path(bin_dir)
    bin_dir.mkdir(parents=True, exist_ok=True)
    real = shutil.which("claude")
    run_package._command(bin_dir / "claude", sys.executable, str(Path(__file__).resolve()), "--as-claude")
    env = {"PATH": os.pathsep.join([str(bin_dir), os.environ.get("PATH", "/usr/bin:/bin")])}
    if real is not None:
        env[REAL_ENV] = real
    return env


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--as-claude"]:
        return as_claude(argv[1:])
    print("usage: events.py --as-claude <the arguments claude would get>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
