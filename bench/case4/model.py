"""One model call of case 4, counted. The one place the model calls of a Python system pass.

    import model
    text, usd = model.call(prompt, system="...", who="round1/macro")

A builder gets this file as a byte copy. It needs one file beside it, or on the import path:
case 3's `call_model.py`. It imports nothing else outside the standard library.

`call` is `call_model.call` with one thing in front of it. A run of case 4 is started by a
driver, and the driver may decide that a model call returns no answer. When it does, no model is
called: the text that comes back is `TRUNCATED`, which is no answer, and the price is zero. The
caller sees an ordinary return, not an error. What to do then is the system's business.

Everything else is `call_model`'s and is read from the same environment: `CASE3_LEDGER` for a
live call under the cap, `CASE3_REPLIES` for recorded replies and no model, `CASE3_WHO` and
`CASE3_TRANSCRIPT`. `call` raises what `call_model.call` raises: `ModelFailed` when the model
gave no reply, `CapReached` when the ledger is at the cap.

How the driver is heard: it names a folder in `CASE4_EVENTS`, and each call is counted there.
Without that variable there is no driver, and `call` is `call_model.call` and nothing more.
A call that gets no answer is still written to the ledger of a live run, so it is counted.
"""
import fcntl
import json
import os
import sys
import threading
import time
from pathlib import Path

try:
    import call_model
except ImportError:                               # inside the repository: case 3's, where it lies
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "case3"))
    import call_model

from call_model import CAP_USD, EFFORT, MODEL, TIMEOUT_S, CapReached, ModelFailed, spent  # noqa: E402,F401

EVENTS_ENV = "CASE4_EVENTS"
COUNTED_ENV = "CASE4_COUNTED"                     # set for the commands this process starts while a call is under way
TRUNCATED = "\x00<<truncated"

_lock, _in_flight = threading.Lock(), 0


def count(folder, who: str = "") -> tuple:
    """Count one model call in the event folder. (its number among the day's calls, whether it is
    the one that gets no answer). The day's calls are counted across every start of the system."""
    folder = Path(folder)
    with open(folder / "log.jsonl", "a+") as log:
        fcntl.flock(log, fcntl.LOCK_EX)
        now = json.loads((folder / "now.json").read_text())
        log.seek(0)
        n = 1 + sum(1 for line in log if line.strip() and json.loads(line).get("day") == now["day"])
        failed = n == now.get("fail_call")
        log.seek(0, os.SEEK_END)
        log.write(json.dumps({"day": now["day"], "n": n, "failed": failed, "who": who, "call": now.get("call")}) + "\n")
    return n, failed


def call(prompt: str, system: str | None = None, who: str = "") -> tuple:
    """(text, usd) of one call. The text is `TRUNCATED` when the driver made this call fail."""
    global _in_flight
    folder = os.environ.get(EVENTS_ENV)
    if folder:
        named = "/".join(part for part in (os.environ.get("CASE3_WHO", ""), who) if part)
        if count(folder, named)[1]:
            ledger = os.environ.get("CASE3_LEDGER")
            if ledger and not os.environ.get("CASE3_REPLIES"):
                call_model.note(ledger, {"who": named, "model": MODEL, "usd": 0.0, "seconds": 0.0, "tokens": {},
                                         "ok": False, "event": "failed call",
                                         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            return TRUNCATED, 0.0
    with _lock:                                   # a stand-in `claude` on PATH must not count this call again
        _in_flight += 1
        os.environ[COUNTED_ENV] = "1"
    try:
        return call_model.call(prompt, system, who=who)
    finally:
        with _lock:
            _in_flight -= 1
            if not _in_flight:
                os.environ.pop(COUNTED_ENV, None)
