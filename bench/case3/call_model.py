"""One model call, counted.

Every run-time model call of columns A, B and E of case 3 goes through `call`. It starts the same
command line the engine starts for a package's model calls (no tools, no settings read from the
machine, the system text passed as the system prompt), in an empty folder of its own, and reads
the price of the call from the reply. The model, the effort and the time limit are fixed here and
recorded in `LOCK.json`, so the three columns and the package call the same model the same way.

    from call_model import call
    text, usd = call(prompt, system="...", who="A/d1-1/round1/macro")

    python3 bench/case3/call_model.py --who E/d1-1 [--system-file FILE] < prompt.txt
    -> {"text": "...", "usd": 0.0123}

Two environment variables decide where a call goes:

    CASE3_LEDGER=<file>    a live call. One JSON line per call is appended to the file. When the
                           sum of the file has reached the cap, the call is refused (CapReached).
    CASE3_REPLIES=<file>   no model is called. The file holds a JSON list of recorded replies; each
                           call takes the next one. An entry is a string, or {"when": "<text the
                           prompt or system must contain>", "reply": "..."} to be picked by content.

With neither set, a call is refused: there is no live call outside the ledger.

    CASE3_WHO=<text>          written to the ledger in front of whatever name the call gives itself,
                              so a run's calls can be counted whatever the program calls them.
    CASE3_TRANSCRIPT=<file>   beside a live call, what was sent and what came back is appended to
                              the file, one JSON line per call, for reading by hand.
"""
import argparse
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MODEL = "claude-haiku-5-5"
EFFORT = "low"
TIMEOUT_S = 300
CAP_USD = 100.0
TOKENS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


class ModelFailed(Exception):
    """The call did not give a reply. `usd` is what it cost all the same, when that is known."""
    usd = 0.0


class CapReached(Exception):
    """The ledger has reached the cap of the case: no further live call is made."""


def spent(ledger) -> float:
    path = Path(ledger)
    if not path.exists():
        return 0.0
    return sum(float(json.loads(line).get("usd") or 0.0) for line in path.read_text().splitlines() if line.strip())


def note(ledger, entry: dict) -> None:
    """Append one line to the ledger, one writer at a time."""
    with open(ledger, "a") as out:
        fcntl.flock(out, fcntl.LOCK_EX)
        out.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


def _recorded(path: str, prompt: str, system) -> str:
    """Take the next recorded reply out of the file (the file is rewritten without it)."""
    with open(path, "r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        queue = json.load(handle)
        seen = f"{system or ''}\n{prompt}"
        for i, entry in enumerate(queue):
            picked = isinstance(entry, dict) and "when" in entry
            if picked and entry["when"] not in seen:
                continue
            queue.pop(i)
            handle.seek(0)
            handle.truncate()
            json.dump(queue, handle, ensure_ascii=False)
            reply = entry["reply"] if picked else entry
            return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
    raise ModelFailed("no recorded reply left for this call")


def call(prompt: str, system: str | None = None, *, who: str = "") -> tuple:
    """(text, usd) of one call. Raises ModelFailed, or CapReached before a live call is made."""
    who = "/".join(part for part in (os.environ.get("CASE3_WHO", ""), who) if part)
    replies, ledger = os.environ.get("CASE3_REPLIES"), os.environ.get("CASE3_LEDGER")
    if replies:
        return _recorded(replies, prompt, system), 0.0
    if not ledger:
        raise ModelFailed("neither CASE3_LEDGER nor CASE3_REPLIES is set: no live call outside the ledger")
    if spent(ledger) >= CAP_USD:
        raise CapReached(f"the ledger has reached {CAP_USD:g} USD")
    argv = ["claude", "-p", prompt, "--model", MODEL, "--tools", "", "--setting-sources", "",
            "--output-format", "json", "--effort", EFFORT]
    if system:
        argv += ["--system-prompt", system]
    started, usd, problem, text, tokens = time.time(), 0.0, None, None, {}
    with tempfile.TemporaryDirectory(prefix="case3-model-") as scratch:
        try:
            done = subprocess.run(argv, cwd=scratch, capture_output=True, text=True, timeout=TIMEOUT_S,
                                  stdin=subprocess.DEVNULL, env={**os.environ, "TMPDIR": scratch})
            reply = json.loads(done.stdout)
            usd = float(reply.get("total_cost_usd") or 0.0)
            used = reply.get("usage") if isinstance(reply.get("usage"), dict) else {}
            tokens = {key: used[key] for key in TOKENS if isinstance(used.get(key), int)}
            if done.returncode or reply.get("is_error") or not isinstance(reply.get("result"), str):
                problem = str(reply.get("result"))[:300]
            else:
                text = reply["result"]
        except subprocess.TimeoutExpired:
            problem = f"no reply within {TIMEOUT_S} s"
        except (OSError, ValueError, AttributeError, TypeError):
            problem = "the reply was not JSON"
    note(ledger, {"who": who, "model": MODEL, "usd": usd, "seconds": round(time.time() - started, 1),
                  "tokens": tokens, "ok": problem is None, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    if os.environ.get("CASE3_TRANSCRIPT"):
        note(os.environ["CASE3_TRANSCRIPT"], {"who": who, "system": system, "prompt": prompt, "text": text})
    if problem is not None:
        failed = ModelFailed(f"model {MODEL}: {problem}")
        failed.usd = usd
        raise failed
    return text, usd


def main() -> int:
    parser = argparse.ArgumentParser(description="One counted model call; the prompt is read from standard input.")
    parser.add_argument("--who", default="", help="written to the ledger beside the price")
    parser.add_argument("--system-file", help="a file holding the system text")
    args = parser.parse_args()
    system = Path(args.system_file).read_text() if args.system_file else None
    try:
        text, usd = call(sys.stdin.read(), system, who=args.who)
    except (ModelFailed, CapReached) as failed:
        print(json.dumps({"error": str(failed), "usd": getattr(failed, "usd", 0.0)}))
        return 1
    print(json.dumps({"text": text, "usd": usd}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
