"""The driver of case 3: the lock, the sealed batch, and the one run of every column on it.

    python3 bench/case3/drive.py lock                      write LOCK.json (then commit it: that is the lock)
    python3 bench/case3/drive.py check                     do the files still match LOCK.json?
    python3 bench/case3/drive.py seal --repo OWNER/NAME --comment-id N
                                                           make the sealed batch from the reviewer's comment
    python3 bench/case3/drive.py run [--batch sealed] [--runs 2] [--only A,C]
                                                           run the columns on a batch, in the page's order

`lock` writes the SHA-256 of every file a column runs from, of the case's own code and page, and
of every file of the engine (`src/`), the model ids, and every limit. The commit that adds
`LOCK.json` is the lock commit.

`seal` is refused unless `LOCK.json` is committed and unchanged. It reads the comment from the
site itself (`gh api`): its whole body is the string, the UTC date it was made is the `as_of`,
and it must have been made after the lock commit. The seed is `<lock commit>:<string>:<comment
id>`, with `:2`, `:3` added when the generator refuses it, and what was used is written to
`sealed/SEED.json` with the link of the comment. That it is the reviewer's first comment after
the lock, and that none was deleted, is for a person to look at on the issue: the link is there.

`run` on the sealed batch is refused when a file differs from `LOCK.json`; when the engine is
taken from anywhere but this repository (`SATEC_SRC`); when `sealed/SEED.json` does not hold the
seed its own lock commit, string and comment id give; when making the batch again from that seed
gives another seed, other files or other bytes; when the cost estimated for the runs still to
make does not fit under what is left of the cap; when it is not a live run through the ledger;
when the results folder holds runs the driver did not start; or when another run of it is under
way. On the sealed batch there is
nothing to choose: all five columns, the five states, the number of runs in `LOCK.json`, and
the case's own results folder. The order is state, then run, then the
columns, starting one column later with each state. Every run gets a new empty folder with a copy
of its one state's six files and nothing else. A run that already has a `run.json` is passed
over, never made again: the driver can be started again after a stop, and nothing is rerun. A
column that has nothing to run from (D when no change was adopted, E when nothing was handed in)
is written down as `not run` with the reason. Every live call goes through the ledger
(`CASE3_LEDGER`), and the run stops when the ledger is at the cap.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import call_model  # noqa: E402
import make  # noqa: E402
import run_original  # noqa: E402
import run_scratch  # noqa: E402
import scratch_session  # noqa: E402

LOCK = HERE / "LOCK.json"
SEED = HERE / "sealed" / "SEED.json"
COLUMNS = ("A", "B", "C", "D", "E")
FILES = ("meta.json", "macro.json", "micro.json", "crowd.json", "book.json", "quant.json")
SEALED_STATES = ("s1", "s2", "s3", "s4", "s5")
PACKAGE, PACKAGE_D, SCRATCH = ROOT / "projects" / "debate-desk", ROOT / "projects" / "debate-desk-d", HERE / "scratch"
RUN_TIMEOUT_S = 3600                    # the driver's own limit on one run of any column
COMMON = ("README.md", "reading.py", "check.py", "judge.py", "scoreboard.py", "make.py", "call_model.py",
          "run_original.py", "run_package.py", "run_scratch.py", "scratch_session.py", "drive.py")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(folder: Path) -> dict:
    """Every file under FOLDER by its path from the repository's root."""
    if not folder.is_dir():
        return {}
    return {str(path.relative_to(ROOT)): sha(path) for path in sorted(folder.rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts}


def locked() -> dict:
    """What LOCK.json holds, from the files as they are now."""
    case = {name: sha(HERE / name) for name in COMMON}
    return {
        "columns": {
            "A": {"bench/case3/original/debate.py": sha(HERE / "original" / "debate.py")},
            "B": {"bench/case3/original/debate.py": sha(HERE / "original" / "debate.py")},
            "C": tree(PACKAGE),
            "D": tree(PACKAGE_D) or "not produced",
            "E": tree(SCRATCH) or "not produced",
        },
        "case": {f"bench/case3/{name}": digest for name, digest in case.items()},
        "engine": tree(ROOT / "src"),
        "models": {"small": {"model": call_model.MODEL, "effort": call_model.EFFORT, "timeout_s": call_model.TIMEOUT_S},
                   "large": {"model": scratch_session.MODEL, "used_for": "the session that wrote E; the change that made D"}},
        "limits": {"cap_usd": call_model.CAP_USD, "attempts_B": run_original.ATTEMPTS,
                   "attempts_C_and_D": "evaluate.max_attempts of each agent, in the package's files",
                   "seconds_one_run_E": run_scratch.TIMEOUT_S, "seconds_one_run_any_column": RUN_TIMEOUT_S,
                   "sealed_states": list(SEALED_STATES), "runs_per_state": 2},
    }


def differences() -> list:
    """Where the files differ from LOCK.json; empty when they match."""
    try:
        was = json.loads(LOCK.read_text())
    except (OSError, ValueError):
        return ["there is no LOCK.json"]
    now, found = locked(), []
    for part in ("columns", "case", "engine", "models", "limits"):
        if was.get(part) == now[part]:
            continue
        a, b = was.get(part) or {}, now[part]
        for key in sorted(set(a) | set(b)):
            if a.get(key) == b.get(key):
                continue
            if isinstance(a.get(key), dict) and isinstance(b.get(key), dict):
                found += [f"{part}.{key}: {name}" for name in sorted(set(a[key]) | set(b[key]))
                          if a[key].get(name) != b[key].get(name)]
            else:
                found.append(f"{part}.{key}")
    return found


def git(*words: str) -> str:
    done = subprocess.run(["git", *words], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def lock_commit() -> str | None:
    """The commit that added LOCK.json, when the file is committed as it stands."""
    if git("status", "--porcelain", "--", str(LOCK)):
        return None
    return git("log", "-1", "--format=%H", "--", str(LOCK)) or None


def generate(seed: str, as_of: str, out: Path) -> str:
    """Make the sealed batch in OUT; the seed that the generator took."""
    for suffix in ("", *(f":{n}" for n in range(2, 10))):
        try:
            if out.exists():
                shutil.rmtree(out)
            make.generate(seed + suffix, out, list(SEALED_STATES), as_of)
            return seed + suffix
        except ValueError:
            continue
    raise SystemExit("the generator refused the seed nine times")


def same_bytes(a: Path, b: Path) -> bool:
    """The same folders and files, with the same bytes; SEED.json aside."""
    def names(root, files):
        return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() == files and p != root / "SEED.json")
    return (names(a, False) == names(b, False) and names(a, True) == names(b, True)
            and all((a / n).read_bytes() == (b / n).read_bytes() for n in names(a, True)))


def base_seed(seed: dict) -> str:
    """The seed a lock commit, a string and a comment id give, before the generator is asked."""
    return f"{seed.get('lock_commit')}:{seed.get('string')}:{seed.get('comment_id')}"


def comment(repo: str, comment_id: str) -> dict:
    """The comment as the site has it: body, the time it was made (UTC), its link."""
    done = subprocess.run(["gh", "api", f"repos/{repo}/issues/comments/{comment_id}"], capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"the comment could not be read from the site: {done.stderr.strip()[:200]}")
    got = json.loads(done.stdout)
    return {"body": got["body"], "created_at": got["created_at"], "link": got["html_url"]}


def estimate(results: Path, runs: int, states: list) -> float:
    """What the sealed runs still to make may cost: for each column, the dearest run made so far
    on another batch, times the runs of it that have no account yet. D has no run of its own
    before the sealed batch and is counted at C's price."""
    total = 0.0
    for column in COLUMNS:
        if isinstance(command(column, Path("."), Path("."), ""), str):
            continue
        to_make = sum(1 for state in states for run in range(1, runs + 1)
                      if not (results / "sealed" / column / f"{state}-{run}" / "run.json").exists())
        if not to_make:
            continue
        source = "C" if column == "D" else column
        costs = []
        for path in results.rglob(f"{source}/*/run.json"):
            if "sealed" in path.parts or "build" in path.parts:
                continue
            try:
                usd = json.loads(path.read_text()).get("usd")
            except ValueError:
                continue
            if isinstance(usd, (int, float)) and not isinstance(usd, bool):
                costs.append(float(usd))
        if not costs:
            raise SystemExit(f"no run of column {source} so far to estimate the cost from")
        total += max(costs) * to_make
    return round(total, 4)


def order(states: list, runs: int, columns=COLUMNS) -> list:
    """(state, run, column) in the page's order: one column later with each state."""
    turns = []
    for i, state in enumerate(states):
        shift = i % len(columns)
        for run in range(1, runs + 1):
            turns += [(state, run, column) for column in columns[shift:] + columns[:shift]]
    return turns


def command(column: str, state: Path, out: Path, who: str):
    """The command line of one run, or a string saying why the column cannot run."""
    py = sys.executable
    if column in ("A", "B"):
        wrap = ["--wrap"] if column == "B" else []
        return [py, str(HERE / "run_original.py"), str(state), "--out", str(out), "--who", who, *wrap]
    if column in ("C", "D"):
        package = PACKAGE if column == "C" else PACKAGE_D
        if not package.is_dir():
            return "no change was adopted, so there is no package D"
        return [py, str(HERE / "run_package.py"), str(state), "--out", str(out), "--who", who, "--package", str(package)]
    if not (SCRATCH / "run.py").is_file():
        return "nothing was handed in, so there is no system E"
    return [py, str(HERE / "run_scratch.py"), str(state), "--out", str(out), "--who", who]


def note(out: Path, text: str) -> None:
    (out / "run.json").write_text(json.dumps({"exit": text}, indent=2) + "\n")


def run_batch(batch: Path, results: Path, runs: int, columns=COLUMNS, log=print, states=None) -> int:
    """Run COLUMNS on every state of BATCH (or on STATES). 0, or 2 when the cap stopped it."""
    if states is None:
        states = sorted(path.name for path in (batch / "inputs").iterdir() if path.is_dir())
    for state, run, column in order(states, runs, tuple(columns)):
        out = results / column / f"{state}-{run}"
        if (out / "run.json").exists():
            continue
        out.mkdir(parents=True, exist_ok=True)
        who = f"{column}/{batch.name}/{state}-{run}"
        root = Path(tempfile.mkdtemp(prefix="case3-run-"))
        try:
            fresh = root / state
            fresh.mkdir()
            for name in FILES:
                shutil.copyfile(batch / "inputs" / state / name, fresh / name)
            argv = command(column, fresh, out, who)
            if isinstance(argv, str):
                note(out, f"not run: {argv}")
                log(f"{who}: not run")
                continue
            try:
                done = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=RUN_TIMEOUT_S,
                                      stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                note(out, f"no record: the run was stopped after {RUN_TIMEOUT_S} seconds")
                log(f"{who}: stopped at the time limit")
                continue
            if not (out / "run.json").exists():
                last = (done.stderr or done.stdout).strip().splitlines()[-1:] or [""]
                note(out, f"no record: the adapter ended with exit code {done.returncode}: {last[0][:200]}")
            account = json.loads((out / "run.json").read_text())
            log(f"{who}: {account.get('exit')} · {account.get('model_calls')} calls · "
                f"{account.get('usd')} USD · {account.get('seconds')} s")
            if done.returncode == 2 and str(account.get("exit", "")).startswith("stopped"):
                return 2
        finally:
            shutil.rmtree(root, ignore_errors=True)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The lock, the sealed batch and the run of case 3.")
    sub = parser.add_subparsers(dest="what", required=True)
    sub.add_parser("lock")
    sub.add_parser("check")
    seal = sub.add_parser("seal")
    seal.add_argument("--repo", required=True, help="the repository the issue is in, as owner/name")
    seal.add_argument("--comment-id", required=True, help="the id the site gave the reviewer's comment")
    run = sub.add_parser("run")
    run.add_argument("--batch", default="sealed")
    run.add_argument("--runs", type=int, default=2)
    run.add_argument("--only", default=",".join(COLUMNS), help="columns, comma separated")
    run.add_argument("--results", type=Path, default=HERE / "results")
    args = parser.parse_args(argv)

    if args.what == "lock":
        if not tree(ROOT / "src"):
            parser.error("there is no engine (src/) to lock")
        LOCK.write_text(json.dumps(locked(), indent=2, sort_keys=True) + "\n")
        print(f"wrote {LOCK.relative_to(ROOT)}; the commit that adds it is the lock")
        return 0
    if args.what == "check":
        found = differences()
        print("\n".join(found) if found else "the files match LOCK.json")
        return 1 if found else 0
    if args.what == "seal":
        commit = lock_commit()
        if commit is None or differences():
            parser.error("LOCK.json is not committed as it stands, or a file differs from it")
        if SEED.exists():
            parser.error("the sealed batch is already there: it is made once")
        said = comment(args.repo, args.comment_id)
        locked_at = git("log", "-1", "--format=%cI", commit)
        made = datetime.fromisoformat(said["created_at"].replace("Z", "+00:00"))
        if not locked_at or made <= datetime.fromisoformat(locked_at):
            parser.error("the comment was not made after the lock commit")
        held = {"lock_commit": commit, "string": said["body"], "comment_id": str(args.comment_id),
                "comment": said["link"], "comment_made": said["created_at"],
                "as_of": made.astimezone(timezone.utc).date().isoformat()}
        used = generate(base_seed(held), held["as_of"], HERE / "sealed")
        SEED.write_text(json.dumps({**held, "seed": used}, indent=2, ensure_ascii=False) + "\n")
        print(f"sealed batch made from the seed {used!r}")
        return 0

    columns = tuple(c.strip() for c in args.only.split(",") if c.strip())
    if any(c not in COLUMNS for c in columns):
        parser.error("--only names a column that is not one of A to E")
    if not (os.environ.get("CASE3_LEDGER") or os.environ.get("CASE3_REPLIES")):
        parser.error("set CASE3_LEDGER (a live run) or CASE3_REPLIES (recorded replies)")
    batch = HERE / args.batch
    if batch.resolve() != (HERE / "sealed").resolve():
        if (args.results / args.batch).resolve() == (HERE / "results" / "sealed").resolve():
            parser.error("only the sealed batch is written to the sealed results")
        return run_batch(batch, args.results / args.batch, args.runs, columns)

    found = differences()
    if found:
        parser.error("a file differs from LOCK.json: " + "; ".join(found[:5]))
    if os.environ.get("SATEC_SRC"):
        parser.error("SATEC_SRC is set: the sealed batch is run on the engine LOCK.json holds, this repository's")
    limits = json.loads(LOCK.read_text())["limits"]
    if args.runs != limits["runs_per_state"] or columns != COLUMNS or args.results.resolve() != (HERE / "results").resolve():
        parser.error("on the sealed batch there is nothing to choose: every column, the locked number of runs, "
                     "the case's own results folder")
    try:
        seed = json.loads(SEED.read_text())
    except (OSError, ValueError):
        parser.error("there is no sealed batch yet (drive.py seal)")
    if seed.get("lock_commit") != lock_commit():
        parser.error("the sealed batch was made for another lock commit")
    with tempfile.TemporaryDirectory(prefix="case3-seal-") as again:      # the whole choice of the seed, made again
        if generate(base_seed(seed), seed.get("as_of"), Path(again) / "sealed") != seed.get("seed"):
            parser.error("SEED.json does not hold the seed its lock commit, string and comment id give")
        if not same_bytes(Path(again) / "sealed", batch):
            parser.error("making the sealed batch again from its seed gives other files or bytes")
    ledger = os.environ.get("CASE3_LEDGER")
    if not ledger or os.environ.get("CASE3_REPLIES"):
        parser.error("the sealed batch is run live, through the ledger (CASE3_LEDGER, and no CASE3_REPLIES)")
    results = args.results / "sealed"
    results.mkdir(parents=True, exist_ok=True)
    try:
        held = os.open(results / ".running", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        parser.error("results/sealed/.running is there: another run is under way, or one was killed; "
                     "look before taking the file away")
    try:
        os.close(held)
        started = results / "STARTED.json"                    # the driver's own mark: the runs here are its own
        if not started.exists():
            if any(results.rglob("run.json")):
                parser.error("the sealed results hold runs the driver did not start")
            started.write_text(json.dumps({"lock_commit": seed["lock_commit"], "seed": seed["seed"]}, indent=2) + "\n")
        elif json.loads(started.read_text()) != {"lock_commit": seed["lock_commit"], "seed": seed["seed"]}:
            parser.error("the sealed results were started for another lock or seed")
        needed, left = estimate(args.results, args.runs, list(SEALED_STATES)), call_model.CAP_USD - call_model.spent(ledger)
        if needed > left:
            parser.error(f"the estimate ({needed:g} USD) does not fit under what is left of the cap ({left:g} USD)")
        print(f"estimate for the runs still to make {needed:g} USD; {left:g} USD is left under the cap")
        return run_batch(batch, results, args.runs, COLUMNS, states=list(SEALED_STATES))
    finally:
        (results / ".running").unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
