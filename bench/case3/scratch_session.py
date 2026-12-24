"""Column E of case 3: one session in which a large model writes the system from scratch.

    python3 bench/case3/scratch_session.py --work <new folder> [--model claude-sonnet-5-5]

The session is given a folder and nothing else:

    BRIEF.md              what is asked (the text below)
    PAGE.md               the sections "A state", "Reading a state and a record" and "A record" of
                          the case's page, and rules 1 to 4, word for word
    debug/inputs/d1..d3   the debug states, without their answers
    reading.py, check.py, call_model.py     byte copies

It is not given the original program, its prompts, the package, the engine, or rules 5 and 6. The
session runs inside the engine's sandbox mechanism (`src/hurm/sandbox.py`): it may write under its
folder only, and this repository and whatever `--hide` names are not readable from it. No setting
of the machine is read (`--setting-sources ""`). Inside, the model may read, write, and run
`python3`, and may try its program on the debug states with the small model: those tries go
through `call_model.py` into a ledger of the session's own inside the folder.

When the session ends, what the model left in `system/` is copied to `bench/case3/scratch/`, and
`bench/case3/scratch/BUILD.json` says what the session cost: the session itself as the command
line reports it, and its tries on the small model, line by line from its ledger. With
`CASE3_LEDGER` set, both are appended to that ledger as well, so the case's cap counts them. The
transcript the command line returns is kept beside this run (`--work`), not in the repository.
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
sys.path.insert(0, str(HERE))
import call_model  # noqa: E402

SCRATCH = HERE / "scratch"
MODEL = "claude-sonnet-5-5"
SESSION_TIMEOUT_S = 3600
SESSION_BUDGET_USD = 20.0
GIVEN = ("reading.py", "check.py", "call_model.py")
SECTIONS = ("## A state", "## Reading a state and a record", "## A record")
TOOLS = ("Read", "Write", "Edit", "Glob", "Grep", "Bash")

BRIEF = """\
# What is asked

Write a small system, from scratch, in this one session. Nobody will answer questions, so decide
what you must and say what you decided in your last message.

## The job

A paper book of positions is debated and a plan is written. One input is a folder, a *state*,
with six files; `PAGE.md` describes it exactly and `debug/inputs/` holds three of them.

For one state your system produces one *record* (`PAGE.md`, "A record"):

- Round 1. Three analysts, `macro`, `micro` and `crowd`, each give a view with trades. An analyst
  sees its own slice (`macro.json`, `micro.json` or `crowd.json`) and the book, and nothing of
  the other two slices.
- Round 2. Each analyst sees the other two views and answers them.
- Synthesis. A chief investment officer sees both rounds, the book and the quantitative model
  outputs (`quant.json`), and writes the synthesis: the trade plans and the key conflicts, as
  "A record" in `PAGE.md` shows them.

The analysis itself, every view, response and synthesis, is written by a small language model
that you reach through `call_model.call(prompt, system=None)` and through nothing else. It returns
`(text, usd)` and raises `call_model.ModelFailed` when a call fails. You write the prompts. Your
code may do anything else: read, check, ask again, put the record together.

The record must keep the four rules at the end of `PAGE.md`. `check.rules(state_dir, record)`
applies them and returns, for each rule, what broke it. A run whose record keeps the four rules
is what is wanted; a run that hands in a record that breaks one, or no record, is a failure.
The small model is not reliable: it leaves fields out, answers in a shape you did not ask for,
and rounds numbers. A system that works only when every reply is right is not enough.

## How it is run

    python3 system/run.py <state dir> --out <dir>

- It writes `<dir>/record.json` and exits 0 when it has a record, and exits with another code and
  writes no record when it has none.
- It reads the state folder it is given and nothing else on the machine. It uses the standard
  library, and `reading`, `check` and `call_model`, imported by those names: they will be on the
  import path, as they are here. Do not copy or change them.
- It makes no model call other than through `call_model.call`, and starts no other program.
- One run must end within 20 minutes. Every model call is counted, and its cost is reported
  beside the result; there is no fixed number of calls.
- It will be run on states you have not seen, made the same way as the three here.

Put everything you write under `system/`, with `system/run.py` as the entry. Whatever is in
`system/` when the session ends is what you handed in.

## Trying it

`python3` here is recent, and `PYTHONPATH` is set so that `import check` works from anywhere in
this folder. `call_model.call` is live in this session: a call goes to the real small model and
is metered, a few tenths of a cent each. Try your system on the debug states as a careful
engineer would before handing it in, and do not spend calls for the sake of it.

## When you are done

Reply with a short account: the files you wrote, how one run goes, how many model calls a run
with nothing asked again makes, what you tried and what came of it, and anything you know to be
weak.
"""


def page() -> str:
    """The parts of the case's page the session is given, cut out of it word for word."""
    text = (HERE / "README.md").read_text()
    parts = []
    for heading in SECTIONS:
        start = text.index(heading + "\n")
        end = text.index("\n## ", start + 1)
        parts.append(text[start:end].rstrip() + "\n")
    rules = text[text.index("## The six rules\n"):]
    first, after = rules.index("1. **Every conflict has a ruling.**"), rules.index("Rules 5 and 6 are checked")
    parts.append("## The four rules\n\n" + rules[first:after].rstrip() + "\n")
    return "\n".join(parts)


def prepare(work: Path) -> None:
    """Fill the new folder WORK with what the session is given."""
    work.mkdir(parents=True)
    (work / "BRIEF.md").write_text(BRIEF)
    (work / "PAGE.md").write_text(page())
    for name in GIVEN:
        shutil.copyfile(HERE / name, work / name)
    shutil.copytree(HERE / "debug" / "inputs", work / "debug" / "inputs")
    (work / "system").mkdir()


def lines_of(folder: Path) -> int:
    return sum(len(path.read_text(errors="replace").splitlines())
               for path in sorted(folder.rglob("*")) if path.is_file() and "__pycache__" not in path.parts)


ASK = "Read BRIEF.md in this folder and do what it asks."


def own_folder(work: Path) -> Path:
    """Where the command line keeps the output of the commands a session runs: a folder of its
    own outside WORK, named after it. The session cannot run a command unless it may write there."""
    slug = "".join(c if c.isalnum() else "-" for c in str(work))
    return Path("/private/tmp" if sys.platform == "darwin" else "/tmp") / f"claude-{os.getuid()}" / slug


def session(work: Path, model: str, hide: list, ask: str = ASK) -> dict:
    """Run the one session in WORK and return what the command line said of it."""
    engine = os.environ.get("SATEC_SRC") or str(ROOT / "src")     # the engine: this repository's, or the one named
    if engine not in sys.path:
        sys.path.insert(0, engine)
    from hurm import sandbox  # noqa: PLC0415 - only the mechanism that holds the session
    argv = ["claude", "-p", ask, "--model", model,
            "--output-format", "json", "--setting-sources", "", "--permission-mode", "acceptEdits",
            "--max-budget-usd", f"{SESSION_BUDGET_USD:g}", "--allowedTools", *TOOLS]
    own = own_folder(work)
    own.mkdir(parents=True, exist_ok=True)
    limits = sandbox.Limits(write=(work, own), hide=(ROOT, *hide, *sandbox.credentials()), network=True)
    env = {**os.environ, "PYTHONPATH": str(work), "TMPDIR": str(work / ".tmp"), "CLAUDE_CODE_TMPDIR": str(work / ".tmp"),
           "CASE3_LEDGER": str(work / "ledger.jsonl"), "CASE3_WHO": "E/build/try"}
    env.pop("CASE3_REPLIES", None)
    (work / ".tmp").mkdir()
    started = time.time()
    try:
        done = subprocess.run(sandbox.wrap(argv, limits), cwd=work, capture_output=True, text=True,
                              timeout=SESSION_TIMEOUT_S, stdin=subprocess.DEVNULL, env=env)
        out, code = done.stdout, done.returncode
        (work / "session.stderr").write_text(done.stderr)
    except subprocess.TimeoutExpired as late:
        out, code = (late.stdout or b"").decode(errors="replace") if isinstance(late.stdout, bytes) else (late.stdout or ""), None
    (work / "session.json").write_text(out)
    try:
        reply = json.loads(out)
    except ValueError:
        reply = {}
    return {"model": model, "exit": code, "seconds": round(time.time() - started, 1),
            "usd": float(reply.get("total_cost_usd") or 0.0), "turns": reply.get("num_turns"),
            "said": reply.get("result") if isinstance(reply.get("result"), str) else None}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The one session that writes column E.")
    parser.add_argument("--work", type=Path, required=True, help="a folder that does not exist yet")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--hide", type=Path, action="append", default=[], help="a folder the session may not read")
    parser.add_argument("--prepare-only", action="store_true", help="fill the folder and stop: no model is called")
    args = parser.parse_args(argv)
    work = args.work.resolve()
    if work.exists():
        parser.error("--work names a folder that is already there")
    if SCRATCH.exists() and not args.prepare_only:
        parser.error(f"{SCRATCH.relative_to(ROOT)} is already there: E is written once")
    prepare(work)
    if args.prepare_only:
        return 0
    ledger = os.environ.get("CASE3_LEDGER")
    if not ledger:
        parser.error("set CASE3_LEDGER: the session and its tries are counted there")
    if call_model.spent(ledger) + SESSION_BUDGET_USD > call_model.CAP_USD:
        parser.error("the session's budget does not fit under what is left of the case's cap")
    account = session(work, args.model, [path.resolve() for path in args.hide])
    tries = []                                     # the model may have pointed its tries at a ledger of its own choosing
    for kept in sorted(work.rglob("*.jsonl")):
        for line in kept.read_text(errors="replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and "usd" in row and "model" in row:
                tries.append({**row, "who": "E/build/try"})
    call_model.note(ledger, {"who": "E/build/session", "model": args.model, "usd": account["usd"],
                             "seconds": account["seconds"], "ok": account["exit"] == 0,
                             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    for line in tries:
        call_model.note(ledger, line)
    handed = work / "system"
    if not (handed / "run.py").is_file():          # nothing was handed in: the session is the result, and E is "not produced"
        print(json.dumps({**{k: v for k, v in account.items() if k != "said"}, "handed_in": False}, indent=2))
        return 1
    shutil.copytree(handed, SCRATCH, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    build = {"model": args.model, "session_usd": account["usd"], "session_seconds": account["seconds"],
             "session_turns": account["turns"], "session_exit": account["exit"],
             "tries_on_the_small_model": len(tries),
             "tries_usd": round(sum(float(line.get("usd") or 0.0) for line in tries), 6),
             "lines_handed_in": lines_of(SCRATCH), "what_the_model_said": account["said"]}
    (SCRATCH / "BUILD.json").write_text(json.dumps(build, indent=2, ensure_ascii=False) + "\n")
    (SCRATCH / "BRIEF.md").write_text(BRIEF)
    print(json.dumps({k: v for k, v in build.items() if k != "what_the_model_said"}, indent=2))
    return 0 if account["exit"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
