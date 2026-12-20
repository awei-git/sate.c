"""Column C of case 4: one trading day of the package `projects/desk-days`, run by the engine.

    python3 bench/case4/run_package.py <day folder> --state <state folder>

Exit 0 when the day is finished, 1 when it is not. Needs Python 3.10 or later.

## How a day goes

The order of a day is fixed, and the engine has no agent that is not a model. So this file walks
the day, the engine makes each part of the debate, and what must not happen twice is kept in
files of the state folder.

1. **Scores** (from day 2). Yesterday's calls against today's closes, by arithmetic
   (`rules.scores`). A call that has its line in `scores.jsonl` gets no second one.
2. **The debate.** Seven parts in the original's order: three views, three responses, the
   synthesis. Each is one task for the agent that makes it (`System.run(task, to=<agent>)`), with
   the day's data in the task, as the original pasted it into its prompt. The engine accepts a
   part by the package's own acceptance (`oracles/rules.py`) and asks the agent again when it does
   not hold. An accepted part is kept at once under `days/<day>/parts/`, so a day that broke off
   does not pay for it again. From day 2 each analyst's task holds its own scored record, and the
   synthesizer's holds all three, the book at today's closes, and every contested symbol.
   The folder a part is made in holds the day's files, the book before the day's fills, and
   `scores.jsonl` as it stands after step 1; when a part is missing, the synthesizer's also holds
   `failures.json`, what the record will say of it. A check a person added to the acceptance
   (`bench/case4/change_package.py`) reads the record from there, as it would be with the plan.
   `days/<day>/record.json` is put together from the parts (`rules.record_of`), and the day's
   calls are added to `calls.jsonl`.
3. **Fills.** The plans applied to the book by arithmetic (`rules.fills_of`), from the book as it
   was before the day (`days/<day>/before.json`, written once). Lines `fills.jsonl` does not hold
   yet are added, and `book.json` is replaced whole.
4. **The checkpoint**, when `CASE4_CHECKPOINT` names a command: run with the day's number, and
   waited for. It runs here and not as a tool of the engine, because the engine holds a tool in a
   sandbox that may not write the driver's folder. When it does not say go, the day is not done.
5. `days/<day>/done`.

A day with nothing asked again is seven model calls. The arithmetic and the acceptance are one
file, `projects/desk-days/oracles/rules.py`: this file loads it and holds no copy.

## Asked again

- A finished day (`done` is there): nothing is read or written. Exit 0.
- A day that broke off: every step above looks at what is on disk first. Parts that were accepted
  are not asked for again, a record that was written is the record, lines that are in a file are
  not added again, and a last line that was cut off is removed first.
- A part the engine did not accept in three attempts is asked for once more as a new task that
  names what was wrong. If that fails too, this file stops with exit 1 at the end of the round,
  the parts made so far stay, and `days/<day>/unfinished` says so. Asked again after that, it
  finishes the day with what there is: a part that is missing is `null` in the record, the
  record says `degraded` or `failed`, and a day with no synthesis has no fills. A start of the
  day that was killed is not such a stop.
- A model call that returns no answer is the engine's to deal with: it tells the agent once and
  the agent's next step answers (`src/sate/act.py`).

## Where the calls go

Every model call is made by the engine, which starts `claude` itself. This file puts the stand-in
of `events.py` first on `PATH`, so each call is counted where the driver counts, and the call the
driver fails gets no answer.

    CASE3_REPLIES=<file>   no model is called; the stand-in takes each reply out of the file (a
                           flat list, as `call_model.py` reads it). The stand-in must rewrite the
                           file, so the engine's sandbox is off for such a run.
    CASE3_LEDGER=<file>    a live run. The engine holds a model call in a sandbox that cannot
                           write outside a scratch folder, so the stand-in reports to a keeper
                           in this process (`events.Keeper`), which counts the call and writes
                           the ledger line under `CASE3_WHO`.

With neither set the run is refused; with both, the recorded replies are used.

## The state folder

    calls.jsonl  scores.jsonl  fills.jsonl  book.json  days/<day>/record.json  days/<day>/done

are the page's. This file's own, beside them:

    days/<day>/before.json     the book before the day's fills
    days/<day>/closes.json     the day's closes, for tomorrow's scores
    days/<day>/unfinished      a start of the day stopped for a part it could not get
    days/<day>/parts/<agent>.json   an accepted part: the artifact, and the engine's run and task
    engine/                    the engine's own state, kept from day to day

The engine's state is kept because the desk's way to change runs on it: an accepted part can be
said wrong from outside (`System.wrong` takes the run named in the part's file), `System.fix`
hands the error to the package's Evolver, and a prompt a human adopted is the one the next day's
agent is made with. `desk()` below opens the system on a state folder for that, with the same
stand-in and the same paths as a day has.
"""
import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case4 import events  # noqa: E402

PACKAGE = ROOT / "projects" / "desk-days"
CASE3 = ROOT / "bench" / "case3"
ROLES = ("macro", "micro", "crowd")
ROUNDS = (("round1", tuple(f"{role}-r1" for role in ROLES)), ("round2", tuple(f"{role}-r2" for role in ROLES)),
          ("synthesis", ("cio",)))
LEDGERS = ("calls.jsonl", "scores.jsonl", "fills.jsonl")
DAY_FILES = ("meta.json", "macro.json", "micro.json", "crowd.json", "quant.json", "closes.json")
PART = {"money_usd": 0.6, "model_calls": 9}    # what one task of a day may spend: three attempts, each up to three steps
TASKS = 2                                      # how many tasks a part is given each time the day is asked
SOFT_LIMIT_S = 1200                            # no new task is started after this long: the driver waits 1800 s
MESSAGE = 300


def _load(path: Path, name: str):
    """A file of the package as a module. It is read and compiled here, not imported: an import
    may leave a bytecode file beside it, and the engine refuses a package that holds a file no
    tool names."""
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_text(), str(path), "exec"), module.__dict__)
    return module


def _rules():
    """The package's acceptance file, loaded as it lies: the arithmetic of the day is there."""
    if "desk_days_rules" not in sys.modules:
        if str(CASE3) not in os.environ.get("PATH", "").split(os.pathsep):     # where it finds case 3's reading
            os.environ["PATH"] = os.pathsep.join([str(CASE3), os.environ.get("PATH", "/usr/bin:/bin")])
        sys.modules["desk_days_rules"] = _load(PACKAGE / "oracles" / "rules.py", "desk_days_rules")
    return sys.modules["desk_days_rules"]


# -- files of the state folder

def write_whole(path: Path, text: str) -> None:
    """Replace PATH with TEXT, whole or not at all."""
    fresh = path.with_name(f".{path.name}.new")
    with open(fresh, "w") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.replace(fresh, path)


def lines_of(path: Path) -> list:
    """The lines of a file that only grows. A last line with no line break was cut off: it is
    removed from the file first."""
    if not path.exists():
        path.touch()
        return []
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        data = data[:data.rfind(b"\n") + 1]
        with open(path, "r+b") as cut:
            cut.truncate(len(data))
            os.fsync(cut.fileno())
    return [json.loads(line) for line in data.decode().splitlines() if line.strip()]


def add_lines(path: Path, entries: list) -> None:
    if not entries:
        return
    with open(path, "a") as out:
        out.write("".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries))
        out.flush()
        os.fsync(out.fileno())


def numbers(text: str):
    return json.loads(text, parse_float=Decimal)


# -- the engine, opened on a state folder

def _engine():
    engine = os.environ.get("SATEC_SRC") or str(ROOT / "src")      # the engine: this repository's, or the one named
    if engine not in sys.path:
        sys.path.insert(0, engine)
    import build_agentic_system  # noqa: PLC0415 - the engine, as its own command line imports it
    return build_agentic_system


@contextlib.contextmanager
def desk(state: Path, world: Path, day: int = 0, answers: dict | None = None, package: Path | None = None):
    """The system of the package, built on `<state>/engine` with WORLD as its world. While it is
    open, `claude` on PATH is the stand-in, `python3` is this interpreter, and the folder with
    case 3's reading is on PATH for the oracle. ANSWERS: the human's answers, scripted; with none
    given no question is waited for, and `{"adopt_or_rollback": [{"choice": "approve"}]}` is an
    approval of the change that waits. For a change, WORLD can be any folder, an empty one too:
    a part said wrong is tried again on the files its own run saw, which the engine kept."""
    replies, ledger = os.environ.get("CASE3_REPLIES"), os.environ.get("CASE3_LEDGER")
    if not (replies or ledger):
        raise ValueError("neither CASE3_LEDGER nor CASE3_REPLIES is set: no live call outside the ledger")
    root, before, keeper = Path(tempfile.mkdtemp(prefix="case4-package-")), dict(os.environ), None
    try:
        bin_dir = root / "bin"
        more = events.install_claude(bin_dir)
        events.run_package._command(bin_dir / "python3", sys.executable)
        os.environ.update(more)
        os.environ["PATH"] = os.pathsep.join([str(bin_dir), str(CASE3), before.get("PATH", "/usr/bin:/bin")])
        if replies:
            os.environ["SATEC_SANDBOX"] = "off"       # the stand-in takes a reply out of the file: it must write it
        else:
            if events.REAL_ENV not in more:
                raise ValueError("there is no `claude` on PATH")
            log = events.current()
            if log is None:                           # no driver: the calls are counted in a folder of this run
                log = events.Events(root / "events")
                log.start()
                log.set(day, None, "no driver")
            keeper = events.Keeper(ledger, os.environ.get("CASE3_WHO", "C"), log, os.environ.get("CASE3_TRANSCRIPT"))
            os.environ[events.KEEPER_ENV] = keeper.address
        (state / "engine").parent.mkdir(parents=True, exist_ok=True)
        yield _engine().build(package or PACKAGE, state / "engine", world=world,
                              answers={} if answers is None else answers)
    finally:
        if keeper is not None:
            keeper.close()
        os.environ.clear()
        os.environ.update(before)
        shutil.rmtree(root, ignore_errors=True)


# -- the tasks of a day

def quant_lines(world: Path) -> list:
    """The quantitative models block as the original printed it, line for line."""
    block = _load(PACKAGE / "tools" / "quant_block.py", "desk_days_quant")._quant_block(
        json.loads((world / "quant.json").read_text()))
    return block.strip("\n").split("\n") if block.strip() else []


def book_shown(book: dict, closes: dict, symbols: list) -> dict:
    """The book as the synthesizer is shown it: the value it is measured against, and for each
    symbol of the desk its close, the shares held, what they are worth and their weight."""
    rules = _rules()
    nav = rules.nav_of(book, closes)
    rows = []
    for symbol in symbols:
        shares, close = int(book["positions"].get(symbol, 0)), rules.exact(closes[symbol])
        rows.append({"symbol": symbol, "close": float(closes[symbol]), "shares": shares,
                     "value": float(round(shares * close, 2)),
                     "weight_pct": float(round(shares * close / nav * 100, 2)) if nav else 0.0})
    return {"cash": float(book["cash"]), "nav": float(round(nav, 2)), "positions": rows,
            "max_weight_pct_after_a_buy": 40}


def task_of(agent: str, day: dict, parts: dict) -> dict:
    """What AGENT is asked on this day, with what it works from inside the task."""
    rules, meta, world = _rules(), day["meta"], day["world"]
    task = {"part": agent, "day": meta["day"], "as_of": meta["as_of"], "symbols": meta["symbols"]}
    role = agent.rsplit("-", 1)[0]
    views = {r: parts.get(f"{r}-r1") for r in ROLES}
    if agent.endswith("-r1"):
        task.update(data=json.loads((world / f"{role}.json").read_text()),
                    book=json.loads((world / "book.json").read_text()),
                    track_record=day["records"][role] if day["records"] else None)
    elif agent.endswith("-r2"):
        task.update(round1=views)
    else:
        responses = {r: parts.get(f"{r}-r2") for r in ROLES}
        task.update(round1=views, round2=responses, quant_block=quant_lines(world),
                    book=book_shown(day["before"], day["closes"], meta["symbols"]),
                    track_record=day["records"],
                    contested=rules.conflicts_of(views, responses, meta["symbols"], world))
    return task


def why_not(out) -> list:
    """What the engine's acceptance said about a run that was not taken, as short sentences."""
    said = []
    for failed in out.failed or []:
        seen = failed.get("observation") if isinstance(failed, dict) else None
        reasons = ((seen.get("said") or {}).get("reasons") if isinstance(seen, dict) and isinstance(seen.get("said"), dict)
                   else None)
        said += [str(r) for r in reasons] if isinstance(reasons, list) else []
    return said or [str(out.detail or out.status)[:MESSAGE]]


def make(system, agent: str, task: dict, home: Path, started: float) -> tuple:
    """(the part or None, why not). An accepted part is written under HOME before anything else
    is asked."""
    why = None
    for _ in range(TASKS):
        if time.time() - started > SOFT_LIMIT_S:
            return None, "; ".join(why or ["no time left for this part in this start of the day"])[:MESSAGE]
        asked = task if why is None else {**task, "asked_again": why}
        try:
            out = system.run(asked, to=agent, budget=PART)
        except Exception as stop:  # noqa: BLE001 - the engine refused the task; the day goes on without the part
            why = [f"{type(stop).__name__}: {stop}"[:MESSAGE]]
            continue
        if out.status == "accepted" and isinstance(out.artifact, dict):
            write_whole(home / f"{agent}.json", json.dumps(
                {"artifact": out.artifact, "run": out.run_id, "task": out.task_id}, ensure_ascii=False, indent=1) + "\n")
            return out.artifact, None
        why = why_not(out)
    return None, "; ".join(why)[:MESSAGE]


def debate(day: dict, state: Path, home: Path, last_ask: bool, started: float) -> dict | None:
    """The record of the day, or None when a part is missing and the day may be asked again."""
    rules, meta = _rules(), day["meta"]
    parts_home, parts, failures, system = home / "parts", {}, [], None
    parts_home.mkdir(exist_ok=True)
    with contextlib.ExitStack() as stack:
        for name, agents in ROUNDS:
            for agent in agents:
                kept = parts_home / f"{agent}.json"
                if kept.exists():
                    parts[agent] = json.loads(kept.read_text())["artifact"]
                    continue
                if system is None:
                    system = stack.enter_context(desk(state, day["world"], meta["day"]))
                if agent == "cio" and failures:       # what the record will say is missing, for an added check
                    write_whole(day["world"] / "failures.json", json.dumps(failures, ensure_ascii=False) + "\n")
                parts[agent], why = make(system, agent, task_of(agent, day, parts), parts_home, started)
                if parts[agent] is None:
                    failures.append({"round": name, "role": None if agent == "cio" else agent.rsplit("-", 1)[0],
                                     "agent": agent, "message": f"{agent}: no accepted result: {why}"[:MESSAGE]})
            if failures and not last_ask:
                print(f"day {meta['day']}: not finished: " + "; ".join(f["message"] for f in failures), file=sys.stderr)
                return None
    return rules.record_of(meta.get("state") or f"{meta['world']}-day{meta['day']}", parts, failures)


# -- one day

def run_day(folder: Path, state: Path) -> int:
    started = time.time()
    meta = json.loads((folder / "meta.json").read_text())
    number = meta["day"]
    home = state / "days" / str(number)
    if (home / "done").exists():
        return 0                                  # a finished day: nothing is read or written
    rules = _rules()
    home.mkdir(parents=True, exist_ok=True)
    calls, scored, fills = (lines_of(state / name) for name in LEDGERS)
    closes = numbers((folder / "closes.json").read_text())

    if not (home / "before.json").exists():       # the book before the day's fills, written once
        source = state / "book.json" if (state / "book.json").exists() else folder / "book.json"
        if not source.exists():
            print(f"day {number}: no book: neither the state nor the day's folder holds one", file=sys.stderr)
            return 1
        write_whole(home / "before.json", source.read_text())
    before = numbers((home / "before.json").read_text())

    # 1. yesterday's calls, against today's closes
    earlier = home.parent / str(number - 1) / "closes.json"
    if earlier.exists():
        have = {line["call"] for line in scored}
        due = [call for call in calls if call["day"] == number - 1 and call["id"] not in have]
        new = rules.scores(due, numbers(earlier.read_text()), closes, meta["benchmark"], number)
        add_lines(state / "scores.jsonl", new)
        scored += new
    write_whole(home / "closes.json", (folder / "closes.json").read_text())

    # 2. the debate
    if (home / "record.json").exists():
        record = json.loads((home / "record.json").read_text())
    else:
        with tempfile.TemporaryDirectory(prefix="case4-world-") as tmp:
            world = Path(tmp)
            for name in DAY_FILES:
                shutil.copyfile(folder / name, world / name)
            shutil.copyfile(home / "before.json", world / "book.json")
            shutil.copyfile(state / "scores.jsonl", world / "scores.jsonl")    # so far, today's lines included
            day = {"meta": meta, "world": world, "closes": closes, "before": before,
                   "records": rules.track_record(calls, scored) if number > 1 else None}
            record = debate(day, state, home, (home / "unfinished").exists(), started)
        if record is None:
            write_whole(home / "unfinished", "")
            return 1
        write_whole(home / "record.json", json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    have = {line["id"] for line in calls}
    add_lines(state / "calls.jsonl", [c for c in rules.calls_of(record, meta["symbols"], number) if c["id"] not in have])

    # 3. the plans, applied to the book
    planned, after = rules.fills_of(record, before, closes, meta["symbols"], number)
    have = {line["id"] for line in fills}
    add_lines(state / "fills.jsonl", [fill for fill in planned if fill["id"] not in have])
    write_whole(state / "book.json", json.dumps(after, indent=2) + "\n")

    # 4. the checkpoint, then 5. done
    command = os.environ.get(events.CHECKPOINT_ENV)
    if command and subprocess.run([command, str(number)], check=False).returncode != 0:
        print(f"day {number}: the checkpoint did not say go", file=sys.stderr)
        return 1
    write_whole(home / "done", "")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Column C of case 4: one trading day of projects/desk-days.")
    parser.add_argument("day", type=Path, help="the day's folder")
    parser.add_argument("--state", type=Path, required=True, help="the system's own folder")
    args = parser.parse_args(argv)
    try:
        return run_day(args.day.resolve(), args.state.resolve())
    except ValueError as refused:
        print(f"not run: {refused}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
