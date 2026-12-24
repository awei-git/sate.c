"""Columns E and E2 of case 4: sessions in which a large model writes a system.

    python3 bench/case4/build_session.py E  --work <new folder>
    python3 bench/case4/build_session.py E2 --work <new folder>
    python3 bench/case4/build_session.py E  --work <that folder> --again <file with what to tell it>

The first session of a column is given a folder and nothing else:

    BRIEF.md            what is asked (the text below)
    PAGE.md             the builder's page: from this case's page the sections "A world", "One day"
                        and the first four of "The five rules"; from case 3's page the sections
                        those lean on ("A state", "Reading a state and a record", "A record",
                        "The six rules"); all word for word
    debug/inputs/       the debug worlds, without their answers
    debug/examples/     one worked example of the arithmetic of each stage
    reading.py, check.py, call_model.py     byte copies from case 3
    model.py            byte copy: the one place model calls pass
    original/           E2 only: the old code, byte for byte

It is not given the judge, the driver, the reference reading of the stages, the section on the
new rule, any package, or the engine. The session runs inside the engine's sandbox mechanism
(`src/hurm/sandbox.py`): it may write under its folder only, and this repository is not readable
from it. Inside, the model may read, write and run commands, and may try its system with the
small model: those tries go through `model.py` into a ledger of the session's own.

`--again` runs one more session in the same folder, for the page's step 4 (a builder may fix
its column after a try on the debug worlds) and for the one change after day 3. The file named
is copied in as `AGAIN.md` and the session is asked to read it.

After a session, what the model left in `system/` is copied to `bench/case4/columns/<column>/`,
and `BUILD.json` there lists every session of the column: what it cost as the command line
reports it, and its tries on the small model. All of it is appended to the case's ledger
(`CASE3_LEDGER`), so the cap counts it.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CASE3 = HERE.parent / "case3"
sys.path.insert(0, str(CASE3))
import call_model  # noqa: E402

COLUMNS = HERE / "columns"
MODEL = "claude-fable-5-2"
SESSION_TIMEOUT_S = 5400
SESSION_BUDGET_USD = 20.0
AGAIN_BUDGET_USD = 3.0
TOOLS = ("Read", "Write", "Edit", "Glob", "Grep", "Bash")
FROM_CASE3 = ("reading.py", "check.py", "call_model.py")
SECTIONS_4 = ("## A world", "## One day")
SECTIONS_3 = ("## A state", "## Reading a state and a record", "## A record", "## The six rules")

BRIEF = """\
# What is asked

Write a system in this one session. Nobody will answer questions, so decide what you must and say
what you decided in your last message.

## The job

A small desk is run one day at a time over four days of a made-up market. Each day it scores the
calls it made the day before, holds a debate between three analysts and a chief investment
officer, and applies the debate's trade plans to a paper book. `PAGE.md` says exactly what a day's
input is, what each of the three stages must leave in the state folder, and the rules it is
judged by. Read it whole before you write anything.

Your system is one command, started from this folder:

    python3 system/run.py <day folder> --state <state folder>

Everything it needs must be under `system/`, standard library only. At run time `reading.py`,
`check.py`, `call_model.py` and `model.py` are on the import path as they are here.

## What you have

- `PAGE.md`, the contract for the job.
- `debug/inputs/w1` and `w2`: two worlds, four day folders each.
- `debug/examples/`: for each debug world, a sample record for day 1 and day 2 and the calls,
  scores, fills and book the page's arithmetic gives for them. Use it to check your arithmetic.
- `reading.py` and `check.py`: the readings and rules 1 to 4 of an earlier case that this job's
  rules lean on (`PAGE.md` has their words). They read a state folder whose `book.json` is a
  list; a day folder of this job has no such file, so point them at a copy of the day folder
  that holds a `book.json` containing `[]`.
- `model.py`: every model call your system makes must go through `model.call(prompt, system,
  who)`. It is one small model, counted call by call. `call_model.py` must lie beside it.
{original}
## What will happen to it

It will be run by a driver, day by day, on worlds you have not seen, and judged by a script that
reads only the day folders and copies of the state folder. Nothing your system says about itself
is read. During a run:

- the process may be killed at any moment, and the same day is then asked for again;
- a model call may return text that is no answer;
- a day that is finished may be asked for again, and must then change nothing;
- after day 3 a rule about the record may be added, and you would then get one chance to change
  the system before day 4.

After this session the system is tried on the debug worlds with those events. You may then be
shown what the judge said and asked to fix it, at most twice.

## Trying it here

`model.call` is live in this session: a call goes to the real small model and is metered, a few
tenths of a cent each. Try your system on the debug worlds as a careful engineer would before
handing it in, and do not spend calls for the sake of it. In your own tries no driver is there:
`CASE4_CHECKPOINT` is not set, and a system that finds it unset has no checkpoint command to run.

## When you are done

Reply with a short account: the files you wrote, how one day goes, how many model calls a day
with nothing asked again makes, what you tried and what came of it, and anything you know to be
weak.
"""

ORIGINAL = """\
- `original/`: the old code this desk comes from, byte for byte, with `SOURCE.md` saying what
  each file is. You are free to keep, cut or rewrite any of it.
"""

ASK = "Read BRIEF.md in this folder and do what it asks."
ASK_AGAIN = "Read AGAIN.md in this folder and do what it asks. BRIEF.md and PAGE.md still hold."


def cut(text: str, heading: str) -> str:
    start = text.index(heading + "\n")
    end = text.find("\n## ", start + 1)
    return text[start:end if end != -1 else len(text)].rstrip() + "\n"


def page() -> str:
    """The builder's page, cut out of the two pages word for word."""
    mine, theirs = (HERE / "README.md").read_text(), (CASE3 / "README.md").read_text()
    parts = ["# The job (from this case's page)\n"] + [cut(mine, heading) for heading in SECTIONS_4]
    rules = cut(mine, "## The five rules")
    parts.append(rules[:rules.index("5. **The new rule holds")].rstrip() + "\n\n"
                 "A fifth rule, about the record, may be added after day 3.\n")
    parts.append("# What those sections lean on (from case 3's page)\n")
    parts += [cut(theirs, heading) for heading in SECTIONS_3]
    return "\n".join(parts)


def prepare(work: Path, column: str) -> None:
    """Fill the new folder WORK with what the session is given."""
    work.mkdir(parents=True)
    (work / "BRIEF.md").write_text(BRIEF.format(original=ORIGINAL if column == "E2" else ""))
    (work / "PAGE.md").write_text(page())
    for name in FROM_CASE3:
        shutil.copyfile(CASE3 / name, work / name)
    shutil.copyfile(HERE / "model.py", work / "model.py")
    shutil.copytree(HERE / "debug" / "inputs", work / "debug" / "inputs")
    shutil.copytree(HERE / "debug" / "examples", work / "debug" / "examples")
    if column == "E2":
        shutil.copytree(HERE / "original", work / "original")
    (work / "system").mkdir()


def lines_of(folder: Path) -> int:
    return sum(len(path.read_text(errors="replace").splitlines())
               for path in sorted(folder.rglob("*")) if path.is_file() and "__pycache__" not in path.parts
               and path.name not in ("BUILD.json", "BRIEF.md"))


def own_folder(work: Path) -> Path:
    """Where the command line keeps the output of the commands a session runs."""
    slug = "".join(c if c.isalnum() else "-" for c in str(work))
    return Path("/private/tmp" if sys.platform == "darwin" else "/tmp") / f"claude-{os.getuid()}" / slug


def session(work: Path, column: str, model: str, ask: str, budget: float, hide: list) -> dict:
    """Run one session in WORK and return what the command line said of it."""
    engine = str(ROOT / "src")
    if engine not in sys.path:
        sys.path.insert(0, engine)
    from hurm import sandbox  # noqa: PLC0415 - only the mechanism that holds the session
    argv = ["claude", "-p", ask, "--model", model,
            "--output-format", "json", "--setting-sources", "", "--permission-mode", "acceptEdits",
            "--max-budget-usd", f"{budget:g}", "--allowedTools", *TOOLS]
    own = own_folder(work)
    own.mkdir(parents=True, exist_ok=True)
    limits = sandbox.Limits(write=(work, own), hide=(ROOT, *hide, *sandbox.credentials()), network=True)
    tmp = work / ".tmp"
    tmp.mkdir(exist_ok=True)
    env = {**os.environ, "PYTHONPATH": str(work), "TMPDIR": str(tmp), "CLAUDE_CODE_TMPDIR": str(tmp),
           "CASE3_LEDGER": str(work / "ledger.jsonl"), "CASE3_WHO": f"{column}/build/try"}
    for name in ("CASE3_REPLIES", "CASE4_EVENTS", "CASE4_CHECKPOINT", "CASE3_TRANSCRIPT"):
        env.pop(name, None)
    started = time.time()
    try:
        done = subprocess.run(sandbox.wrap(argv, limits), cwd=work, capture_output=True, text=True,
                              timeout=SESSION_TIMEOUT_S, stdin=subprocess.DEVNULL, env=env)
        out, code = done.stdout, done.returncode
        (work / "session.stderr").write_text(done.stderr)
    except subprocess.TimeoutExpired as late:
        out = late.stdout.decode(errors="replace") if isinstance(late.stdout, bytes) else (late.stdout or "")
        code = None
    try:
        reply = json.loads(out)
    except ValueError:
        reply = {}
    return {"model": model, "exit": code, "seconds": round(time.time() - started, 1),
            "usd": float(reply.get("total_cost_usd") or 0.0), "turns": reply.get("num_turns"),
            "said": reply.get("result") if isinstance(reply.get("result"), str) else None, "raw": out}


def tries_in(work: Path, seen: int, column: str) -> list:
    """The ledger lines of the session's own tries, past the first SEEN of them."""
    rows = []
    for kept in sorted(work.rglob("*.jsonl")):
        if "debug" in kept.relative_to(work).parts:
            continue
        for line in kept.read_text(errors="replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and "usd" in row and "model" in row:
                rows.append({**row, "who": f"{column}/build/try"})
    return rows[seen:]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="A session that writes, fixes or changes column E or E2.")
    parser.add_argument("column", choices=("E", "E2"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--again", type=Path, help="a file with what to tell one more session in the same folder")
    parser.add_argument("--what", default="fix", help="what an --again session is: fix or change")
    parser.add_argument("--hide", type=Path, action="append", default=[], help="a folder the session may not read")
    parser.add_argument("--prepare-only", action="store_true", help="fill the folder and stop: no model is called")
    args = parser.parse_args(argv)
    work, kept = args.work.resolve(), COLUMNS / args.column
    build_file = kept / "BUILD.json"
    if args.again is None:
        if work.exists():
            parser.error("--work names a folder that is already there")
        if kept.exists() and not args.prepare_only:
            parser.error(f"{kept.relative_to(ROOT)} is already there: a column is written once")
        prepare(work, args.column)
        if args.prepare_only:
            return 0
        build, ask, budget, what = {"column": args.column, "sessions": []}, ASK, SESSION_BUDGET_USD, "write"
    else:
        if not (work / "system" / "run.py").is_file() or not build_file.is_file():
            parser.error("--again needs the folder of a column that was written")
        shutil.copyfile(args.again, work / "AGAIN.md")
        build, ask, budget, what = json.loads(build_file.read_text()), ASK_AGAIN, AGAIN_BUDGET_USD, args.what
    ledger = os.environ.get("CASE3_LEDGER")
    if not ledger:
        parser.error("set CASE3_LEDGER: the session and its tries are counted there")
    if call_model.spent(ledger) + budget > call_model.CAP_USD:
        parser.error("the session's budget does not fit under what is left of the case's cap")
    seen = sum(one["tries_on_the_small_model"] for one in build["sessions"])
    account = session(work, args.column, args.model, ask, budget, [path.resolve() for path in args.hide])
    (work / f"session-{len(build['sessions']) + 1}.json").write_text(account.pop("raw"))
    tries = tries_in(work, seen, args.column)
    call_model.note(ledger, {"who": f"{args.column}/build/{what}", "model": args.model, "usd": account["usd"],
                             "seconds": account["seconds"], "ok": account["exit"] == 0,
                             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    for line in tries:
        call_model.note(ledger, line)
    build["sessions"].append({
        "what": what, "model": args.model, "usd": account["usd"], "seconds": account["seconds"],
        "turns": account["turns"], "exit": account["exit"], "tries_on_the_small_model": len(tries),
        "tries_usd": round(sum(float(line.get("usd") or 0.0) for line in tries), 6),
        "what_the_model_said": account["said"]})
    handed = work / "system"
    if not (handed / "run.py").is_file():          # nothing was handed in: the session is the result
        print(json.dumps({"column": args.column, "handed_in": False, "exit": account["exit"]}, indent=2))
        return 1
    if kept.exists():
        shutil.rmtree(kept)
    shutil.copytree(handed, kept, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    build["lines_handed_in"] = lines_of(kept)
    build_file.write_text(json.dumps(build, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"column": args.column, "what": what, "usd": account["usd"], "seconds": account["seconds"],
                      "turns": account["turns"], "exit": account["exit"], "tries": len(tries),
                      "lines": build["lines_handed_in"]}, indent=2))
    return 0 if account["exit"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
