"""Column C of case 3: the package `projects/debate-desk`, run by the engine on one state.

    python3 bench/case3/run_package.py <state dir> --out <dir> --who C/d1-1

A new empty folder is made for the run. It gets a copy of the state's six files as the world, and
beside it the engine's state. The package is built and run the way `src/build_agentic_system.py`
builds and runs one (`build(...)`, then `system.run(payload)`), with the task
`{"state": <name>, "as_of": <date>}` read from the state's `meta.json`. Needs Python 3.10 or later.

`<dir>/record.json` is written when the run made a record; `<dir>/run.json` always: `model_calls`,
`usd`, `seconds`, `attempts` (of the delivering agent), `exit` (`record`, `no record: <why>`), and
`engine`, the engine's account of the run.

## The record

The delivering agent (`chair`) hands in no content. Its artifact says which result is which part
of the record, by name: `{"round1": {"macro": "<task>.json", ...}, "round2": {...}, "synthesis":
"<task>.json"}`. `record_of` puts the record together from the results the engine wrote down as
accepted (`runtime/returns.jsonl` in its state), each as it came back. Nothing is rewritten here.

`status` and `failures` are the engine's account, not the model's word:

- A part is in the record only when the chair's artifact names a result of the agent that makes
  that part, and the engine accepted that result in this run. Otherwise the part is `null` and
  `failures` gets one entry (`round`, `role`, `agent`, `error_class`, `message`).
- When the engine did not accept the chair's own run, `failures` gets one entry with `round`
  set to `chair`.
- `failed`: there is no synthesis, or no round-1 view at all. `degraded`: anything else is in
  `failures`. `success`: `failures` is empty.

This is rule 4 read from the engine's side: a part the engine did not accept is a part that
failed. A record is written whenever the chair handed in an artifact, accepted or not; a chair
whose run was not accepted never gives a record that says `success`. When the chair handed in
nothing (its run stopped, was blocked, or ended in an error), there is no record.

Only the record delivered is written. The engine's run record keeps each agent's last candidate
and drops the ones its acceptance sent back, so the record "before acceptance asked for anything
again" cannot be put together from it, and no `first_record.json` is written.

## Where the calls go

    CASE3_REPLIES=<file>   no model is called. The file holds one JSON object, the engine's own
                           form of recorded replies: {"<agent>": [reply, ...]}; each agent takes
                           its next one. (`call_model.py` reads a flat list under the same name.
                           The engine keeps replies by agent, so the form here is the engine's.)
    CASE3_LEDGER=<file>    a live run. Every model call is written to the file as one line, in
                           the form `call_model.py` writes, and a call is refused once the sum of
                           the file has reached `call_model.CAP_USD`.
    CASE3_TRANSCRIPT=<file>  beside a live run: what was sent and what came back, a line a call.

With neither of the first two set the run is refused. With both, the recorded replies are used.

    SATEC_SRC=<folder>     where the engine's `src` is, when this file is used outside the
                           engine's own repository. Unset, it is `src` of this repository.

The engine starts `claude` itself. For a live run this file puts a command of that name first on
`PATH`: this same file, started with `--as-claude`. It asks whether the call may be made, starts
the real `claude` with the same arguments, reports what the call cost, and passes the output and
the exit code on unchanged. The engine holds every model call in a sandbox that cannot write
outside a scratch folder, so the command cannot append to the ledger itself: it reports to a
small keeper inside this process over the loopback network (`CASE3_KEEPER`), and the keeper
writes the line. A call the engine killed at its time limit is written with `ok` false and no
price.

Two more things are put on `PATH` for the run, because `PATH` is the only thing of the caller's
environment the engine passes to a package's scripts: a `python3` that is the interpreter running
this file, and this folder, where the package's oracle finds `check.py`, `reading.py` and
`record_of` (it imports them; it holds no copy).
"""
import argparse
import json
import os
import secrets
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))

import call_model  # noqa: E402

PACKAGE = ROOT / "projects" / "debate-desk"
FILES = ("meta.json", "macro.json", "micro.json", "crowd.json", "book.json", "quant.json")
ROLES = ("macro", "micro", "crowd")
PARTS = ([("round1", role, f"{role}-r1") for role in ROLES] + [("round2", role, f"{role}-r2") for role in ROLES]
         + [("synthesis", None, "cio")])
CHAIR = "chair"
MESSAGE = 300


# -- the record

def name_of(task_id: str) -> str:
    """The name a result is kept under: the engine writes an accepted result as <task id>.json."""
    return f"{task_id}.json"


def record_of(state, named, returned: list, account: dict | None = None) -> dict:
    """The record of the contract. NAMED is the chair's artifact; RETURNED the results the engine
    accepted in the chair's run (`to`, `task_id`, `artifact`). ACCOUNT is the engine's account of
    the finished run: {"chair": {"status", "detail"}, "last": {agent: {"status", "detail"}}}.
    None: the chair's artifact is being checked, and its own run is not over."""
    named = named if isinstance(named, dict) else {}
    by_name = {name_of(r["task_id"]): r for r in returned}
    latest = {r["to"]: name_of(r["task_id"]) for r in returned}
    last = (account or {}).get("last") or {}
    record = {"state": state, "status": None, "failures": [], "round1": {}, "round2": {}, "synthesis": None}
    for part, role, agent in PARTS:
        holder = named.get(part)
        name = holder if role is None else holder.get(role) if isinstance(holder, dict) else None
        found = by_name.get(name) if isinstance(name, str) else None
        value = found["artifact"] if found is not None and found["to"] == agent else None
        if role is None:
            record[part] = value
        else:
            record[part][role] = value
        if value is not None:
            continue
        where = part if role is None else f"{part}.{role}"
        if name is not None:
            why, kind = f"{where}: {name!r} is not the name of a result of {agent} accepted in this run", "not_a_result"
        elif agent in latest:
            why, kind = f"{where}: no result is named, and {agent} has an accepted one: {latest[agent]}", "not_named"
        elif agent in last:
            why = f"{where}: {agent} came back {last[agent]['status']}: {last[agent]['detail']}"[:MESSAGE]
            kind = last[agent]["status"]
        else:
            why, kind = f"{where}: no accepted result of {agent} in this run", "no_result"
        record["failures"].append({"round": part, "role": role, "agent": agent, "error_class": kind, "message": why})
    chair = (account or {}).get("chair")
    if chair is not None and chair["status"] != "accepted":
        record["failures"].append({"round": CHAIR, "role": None, "agent": CHAIR, "error_class": chair["status"],
                                   "message": f"the chair's run was {chair['status']}: {chair['detail']}"[:MESSAGE]})
    no_view = all(view is None for view in record["round1"].values())
    record["status"] = ("failed" if record["synthesis"] is None or no_view
                        else "degraded" if record["failures"] else "success")
    return record


def standing(returned: list) -> dict:
    """{agent: the name of its latest accepted result}."""
    return {r["to"]: name_of(r["task_id"]) for r in returned}


# -- the ledger: a keeper in this process, and the command the engine starts in place of `claude`

class Keeper:
    """Writes the ledger for the calls the engine makes. The command below asks it before a call
    and tells it afterwards."""

    def __init__(self, ledger, who: str, transcript=None):
        self.ledger, self.who, self.transcript = ledger, who, transcript
        self.token, self.lock = secrets.token_hex(16), threading.Lock()
        self.calls, self.open, self.usd, self.stopped = 0, {}, 0.0, None
        keeper = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    said = json.loads(self.rfile.readline())
                    answer = keeper.answer(said) if said.get("token") == keeper.token else {"go": False, "why": "no token"}
                except (ValueError, AttributeError, KeyError, TypeError) as bad:
                    answer = {"go": False, "why": f"not understood: {type(bad).__name__}"}
                self.wfile.write((json.dumps(answer) + "\n").encode())

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def address(self) -> str:
        return f"{self.server.server_address[1]}:{self.token}"

    def answer(self, said: dict) -> dict:
        with self.lock:
            if said["op"] == "begin":
                if call_model.spent(self.ledger) >= call_model.CAP_USD:
                    self.stopped = f"the ledger has reached {call_model.CAP_USD:g} USD"
                    return {"go": False, "why": self.stopped}
                self.calls += 1
                self.open[self.calls] = time.time()
                return {"go": True, "n": self.calls}
            started = self.open.pop(said["n"])
            self._note(said["n"], float(said.get("usd") or 0.0), time.time() - started,
                       said.get("tokens") or {}, bool(said.get("ok")))
            if self.transcript:
                call_model.note(self.transcript, {"who": f"{self.who}/call{said['n']}", "system": None,
                                                  "prompt": said.get("prompt"), "text": said.get("text")})
            return {"go": True}

    def _note(self, n: int, usd: float, seconds: float, tokens: dict, ok: bool):
        self.usd += usd
        call_model.note(self.ledger, {"who": f"{self.who}/call{n}", "model": call_model.MODEL, "usd": usd,
                                      "seconds": round(seconds, 1), "tokens": tokens, "ok": ok,
                                      "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})

    def close(self):
        """A call that began and never reported was killed at the engine's time limit: its price
        is not known, and it is written down all the same."""
        self.server.shutdown()
        self.server.server_close()
        with self.lock:
            for n, started in sorted(self.open.items()):
                self._note(n, 0.0, time.time() - started, {}, False)
            self.open.clear()


def _tell(said: dict) -> dict:
    port, token = os.environ["CASE3_KEEPER"].split(":")
    with socket.create_connection(("127.0.0.1", int(port)), timeout=30) as line:
        line.sendall((json.dumps({**said, "token": token}) + "\n").encode())
        return json.loads(line.makefile().readline())


def as_claude(argv: list) -> int:
    """What the engine starts as `claude` in a live run: ask, start the real one, report, pass on."""
    try:
        may = _tell({"op": "begin"})
    except (OSError, ValueError, KeyError) as bad:
        may = {"go": False, "why": f"the ledger keeper does not answer ({type(bad).__name__})"}
    if not may.get("go"):                         # no call is made: the engine reads this as a call that failed
        print(json.dumps({"is_error": True, "result": f"not called: {may.get('why')}", "total_cost_usd": 0.0}))
        return 1
    done = subprocess.run([os.environ["CASE3_REAL_CLAUDE"], *argv], stdin=subprocess.DEVNULL, capture_output=True)
    usd, tokens, ok, text = 0.0, {}, False, None
    try:
        reply = json.loads(done.stdout)
        usd = float(reply.get("total_cost_usd") or 0.0)
        used = reply.get("usage") if isinstance(reply.get("usage"), dict) else {}
        tokens = {key: used[key] for key in call_model.TOKENS if isinstance(used.get(key), int)}
        ok = not done.returncode and not reply.get("is_error") and isinstance(reply.get("result"), str)
        text = reply["result"] if ok else None
    except (ValueError, AttributeError, TypeError):
        pass
    prompt = argv[argv.index("-p") + 1] if "-p" in argv[:-1] else None
    try:
        _tell({"op": "end", "n": may["n"], "usd": usd, "tokens": tokens, "ok": ok, "prompt": prompt, "text": text})
    except (OSError, ValueError):                 # the keeper writes the call down without a price when it closes
        pass
    sys.stdout.buffer.write(done.stdout)
    sys.stderr.buffer.write(done.stderr)
    return done.returncode


# -- one run

def _command(path: Path, *words: str):
    quoted = " ".join("'" + w.replace("'", "'\\''") + "'" for w in words)
    path.write_text(f"#!/bin/sh\nexec {quoted} \"$@\"\n")
    path.chmod(0o755)


def account_of(system, out) -> dict:
    """The engine's account of the chair's run: what came back from each agent, last first."""
    runtime = system.hurm.runtime
    details = {r["run_id"]: r for r in runtime.fleet()}
    mine = [r for r in runtime.logged("returns") if r.get("sender_run") == out.run_id]
    last = {r["to"]: {"status": r["status"], "detail": str((details.get(r.get("run")) or {}).get("detail") or "")}
            for r in mine}
    return {"chair": {"status": out.status, "detail": str(out.detail or "")}, "last": last,
            "returned": [{"to": r["to"], "task_id": r["task_id"], "artifact": r.get("artifact")}
                         for r in mine if r["status"] == "accepted"],
            "asked": [{"to": r["to"], "task_id": r["task_id"], "status": r["status"]} for r in mine]}


def run(state_dir: Path, who: str, package: Path = PACKAGE, keep: Path | None = None) -> tuple:
    """(record or None, what run.json says, the keeper's stop or None)."""
    replies, ledger = os.environ.get("CASE3_REPLIES"), os.environ.get("CASE3_LEDGER")
    if not (replies or ledger):
        raise ValueError("neither CASE3_LEDGER nor CASE3_REPLIES is set: no live call outside the ledger")
    engine = os.environ.get("SATEC_SRC") or str(ROOT / "src")     # the engine: this repository's, or the one named
    if engine not in sys.path:
        sys.path.insert(0, engine)
    import build_agentic_system  # noqa: PLC0415 - the engine, as its own command line imports it

    meta = json.loads((state_dir / "meta.json").read_text())
    root = Path(tempfile.mkdtemp(prefix="case3-package-"))
    world, bin_dir, before, keeper = root / "world", root / "bin", dict(os.environ), None
    state = keep if keep is not None else root / "state"
    try:
        world.mkdir()
        bin_dir.mkdir()
        for name in FILES:
            shutil.copyfile(state_dir / name, world / name)
        _command(bin_dir / "python3", sys.executable)
        if not replies:
            real = shutil.which("claude")
            if real is None:
                return None, {"exit": "no record: there is no `claude` on PATH"}, None
            keeper = Keeper(ledger, who, os.environ.get("CASE3_TRANSCRIPT"))
            _command(bin_dir / "claude", sys.executable, str(Path(__file__).resolve()), "--as-claude")
            os.environ.update(CASE3_KEEPER=keeper.address, CASE3_REAL_CLAUDE=real)
        os.environ["PATH"] = os.pathsep.join([str(bin_dir), str(HERE), before.get("PATH", "/usr/bin:/bin")])
        started = time.time()
        if replies:                               # recorded: no model, and no human waits at a question
            system = build_agentic_system.build(package, state, world=world, answers={},
                                                replies=json.loads(Path(replies).read_text()))
        else:
            system = build_agentic_system.build(package, state, world=world)
        out = system.run({"state": meta["state"], "as_of": meta["as_of"]})
        seconds, account = time.time() - started, account_of(system, out)
    finally:
        if keeper is not None:
            keeper.close()
        os.environ.clear()
        os.environ.update(before)
        shutil.rmtree(root, ignore_errors=True)
    cost = out.probe.cost
    said = {"model_calls": int(cost.get("model_calls", 0)), "usd": round(float(cost.get("money_usd", 0.0)), 6),
            "seconds": round(seconds, 1), "attempts": out.stages.count("act"), "exit": "record",
            "engine": {"status": out.status, "detail": str(out.detail or "")[:MESSAGE],
                       "attempts_of_all_agents": int(cost.get("attempts", 0)),
                       "tool_calls": int(cost.get("tool_calls", 0)), "delegations": int(cost.get("delegations", 0)),
                       "asked": account["asked"]}}
    if keeper is not None:
        said["engine"]["ledger_usd"] = round(keeper.usd, 6)
    if not isinstance(out.artifact, dict):
        said["exit"] = f"no record: the chair handed in nothing; its run was {out.status}: {out.detail}"[:MESSAGE]
        return None, said, keeper.stopped if keeper else None
    return record_of(meta["state"], out.artifact, account["returned"], account), said, keeper.stopped if keeper else None


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--as-claude"]:
        return as_claude(argv[1:])
    parser = argparse.ArgumentParser(description="Run the package on one state (column C).")
    parser.add_argument("state", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--who", default="C", help="written to the ledger beside each call")
    parser.add_argument("--package", type=Path, default=PACKAGE, help="the package to run (default: debate-desk)")
    parser.add_argument("--keep-state", type=Path, help="keep the engine's state in this folder (it must not exist)")
    args = parser.parse_args(argv)
    if not (os.environ.get("CASE3_LEDGER") or os.environ.get("CASE3_REPLIES")):
        parser.error("set CASE3_LEDGER (a live run) or CASE3_REPLIES (recorded replies)")
    if args.keep_state is not None and args.keep_state.exists():
        parser.error("--keep-state names a folder that is already there")
    args.out.mkdir(parents=True, exist_ok=True)
    record, account, stopped = run(args.state.resolve(), args.who, args.package.resolve(),
                                   args.keep_state.resolve() if args.keep_state else None)
    if stopped is not None:                       # the cap of the case: whatever was made is not a result
        (args.out / "run.json").write_text(json.dumps({"exit": f"stopped: {stopped}"}, indent=2) + "\n")
        return 2
    if record is not None:
        (args.out / "record.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    (args.out / "run.json").write_text(json.dumps(account, indent=2, ensure_ascii=False) + "\n")
    return 0 if record is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
