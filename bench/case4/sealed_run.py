"""The lock, the seal and the sealed run of case 4.

    python3 bench/case4/sealed_run.py lock              write LOCK.json from the files as they are
    python3 bench/case4/sealed_run.py check             compare the files with LOCK.json
    python3 bench/case4/sealed_run.py seal --repo OWNER/NAME --comment-id N
    python3 bench/case4/sealed_run.py days123           every column, every sealed world, twice, days 1 to 3
    python3 bench/case4/sealed_run.py relock            after the one change each: write LOCK-day4.json
    python3 bench/case4/sealed_run.py day4              day 4 of every world-run, from its own state

`lock` writes the SHA-256 of every file a column runs from, of the case's own code and page, of
the case 3 files it leans on, and of the engine, with the model ids and limits. The commit that
adds `LOCK.json` is the lock commit.

`seal` is refused unless `LOCK.json` is committed and unchanged. It reads the reviewer's comment
from the site (`gh api`): its whole body is the string, the UTC date it was made is the `as_of`
of day 4, and it must be later than the lock commit. The seed is `<lock commit>:<string>:
<comment id>`, with `:2`, `:3` added when the generator refuses it.

The comment must stand as it was made: one that was edited is refused, and so is one whose
text or time is no longer what `SEED.json` holds when the run starts.

`days123` is refused when a file differs from `LOCK.json`, when making the sealed batch again
from its seed gives another seed or other bytes, when it is not a live run through the ledger,
or when the results folder is already there: nothing is rerun. World-runs are run side by side,
each with its own state and event folders. When all are through, `DAYS123.json` in the results
folder holds for every world-run a digest of its state folder as day 3 left it.

After day 3 each column gets its one change (the page, "One chance to change"). Only the files
of the three columns may differ from `LOCK.json` then; `relock` checks that and writes their new
hashes to `LOCK-day4.json`. It is refused before `DAYS123.json` is there, and it is written
once. `day4` is refused when a file differs from the two locks, when the results folder was
started for another lock or seed, when a world-run is missing from `DAYS123.json`, or when a
world-run's state folder, its account or the driver's lists of its copies are not what day 3
left: day 4 starts from what the first three days made and from nothing else. A world-run that
left no state or no account by day 3 is named when day 4 starts; it has failed and stays in
every count.

What this file does not do: it does not keep a column's process from reading other folders of
this repository (the columns' code is in the lock and can be read for that), and the case's cap
is looked at before each model call, so calls made side by side can pass it by the price of the
calls then in flight.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case3 import call_model  # noqa: E402
from bench.case3 import drive as drive3  # noqa: E402
from bench.case4 import drive, make  # noqa: E402

LOCK, LOCK4 = HERE / "LOCK.json", HERE / "LOCK-day4.json"
SEALED = HERE / "sealed"
SEED = SEALED / "SEED.json"
RESULTS = HERE / "results" / "sealed"
COLUMNS = ("C", "E", "E2")
WORLDS = ("s1", "s2", "s3")
RUNS = 2
SIDE_BY_SIDE = 6
LARGE_MODEL = "claude-fable-5-2"
COMMON = ("README.md", "stages.py", "new_rule.py", "make.py", "judge.py", "scoreboard.py", "drive.py", "events.py",
          "model.py", "checkpoint.py", "run_written.py", "build_session.py", "sealed_run.py", "change_brief.py",
          "change_package.py", "sample.py")
FROM_CASE3 = ("README.md", "reading.py", "check.py", "call_model.py", "judge.py", "make.py", "run_package.py", "drive.py")
DAYS123 = RESULTS / "DAYS123.json"


def written(column: str) -> dict:
    """A written column: its code, and BUILD.json, the account of the sessions that wrote it."""
    return dict(drive3.tree(HERE / "columns" / column))


def column_files() -> dict:
    """Every file each column runs from, by its path from the repository's root."""
    package = dict(drive3.tree(ROOT / "projects" / "desk-days"))
    if (HERE / "run_package.py").is_file():
        package["bench/case4/run_package.py"] = drive3.sha(HERE / "run_package.py")
    return {"C": package, "E": written("E"), "E2": written("E2")}


def locked() -> dict:
    return {
        "columns": column_files(),
        "case": {f"bench/case4/{name}": drive3.sha(HERE / name) for name in COMMON if (HERE / name).is_file()},
        "case3": {f"bench/case3/{name}": drive3.sha(HERE.parent / "case3" / name) for name in FROM_CASE3},
        "original": drive3.tree(HERE / "original"),
        "debug": drive3.tree(HERE / "debug"),
        "engine": drive3.tree(ROOT / "src"),
        "models": {"small": {"model": call_model.MODEL, "effort": call_model.EFFORT, "timeout_s": call_model.TIMEOUT_S},
                   "large": {"model": LARGE_MODEL, "used_for": "writing E and E2, every fix, every change"}},
        "limits": {"cap_usd_with_case3": call_model.CAP_USD, "worlds": list(WORLDS), "runs_per_world": RUNS,
                   "seconds_one_call": drive.TIMEOUT_S, "usd_one_change": 3.0},
    }


def flat(lock: dict) -> dict:
    out = {}
    for part in ("case", "case3", "original", "debug", "engine"):
        out.update(lock.get(part) or {})
    for column in COLUMNS:
        out.update({f"{column}:{path}": digest for path, digest in (lock["columns"].get(column) or {}).items()})
    return out


def differences(kept: dict, now: dict, columns_too: bool = True) -> list:
    a, b = flat(kept), flat(now)
    names = sorted(name for name in a.keys() | b.keys() if a.get(name) != b.get(name))
    if not columns_too:
        names = [name for name in names if name.split(":", 1)[0] not in COLUMNS]
    said = [f"{name} differs" for name in names]
    for part in ("models", "limits"):
        if kept.get(part) != now.get(part):
            said.append(f"{part} differ")
    return said


def lock_commit() -> str | None:
    """The commit that added LOCK.json, when the file is committed and unchanged since."""
    rel = str(LOCK.relative_to(ROOT))
    if drive3.git("status", "--porcelain", "--", rel):
        return None
    touched = drive3.git("log", "--format=%H", "--", rel).split()
    return touched[0] if len(touched) == 1 else None      # a lock that was committed again is no lock


def comment(repo: str, comment_id: str) -> dict:
    """The comment as the site has it now: text, when it was made, when it was last changed."""
    done = subprocess.run(["gh", "api", f"repos/{repo}/issues/comments/{comment_id}"], capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"the comment could not be read from the site: {done.stderr.strip()[:200]}")
    got = json.loads(done.stdout)
    return {"body": got["body"], "created_at": got["created_at"], "updated_at": got["updated_at"], "link": got["html_url"]}


def state_digest(run: Path) -> str | None:
    """One digest of every file of a world-run's state folder, by path and bytes."""
    state = run / "state"
    if not state.is_dir():
        return None
    whole = hashlib.sha256()
    for path in sorted(p for p in state.rglob("*") if p.is_file()):
        whole.update(str(path.relative_to(state)).encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return whole.hexdigest()


def left(run: Path) -> dict:
    """What a world-run left for day 4 to start from and for the judge to read: digests of its state
    folder, of the driver's account, and of the driver's lists of every copy. None where one is missing."""
    lists = sorted((run / "copies").glob("*.files.json")) if (run / "copies").is_dir() else []
    whole = hashlib.sha256()
    for path in lists:
        whole.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    account = run / "account.json"
    return {"state": state_digest(run), "account": drive3.sha(account) if account.is_file() else None,
            "lists_of_copies": whole.hexdigest() if lists else None, "copies_listed": len(lists)}


def states() -> dict:
    return {f"{column}/{world}-{run}": left(RESULTS / column / f"{world}-{run}") for column, world, run in world_runs()}


def generate(seed: str, as_of: str, out: Path) -> str:
    for suffix in ("", *(f":{n}" for n in range(2, 10))):
        try:
            if out.exists():
                shutil.rmtree(out)
            make.generate(seed + suffix, out, list(WORLDS), as_of)
            return seed + suffix
        except ValueError:
            continue
    raise SystemExit("the generator refused the seed nine times")


def command(column: str) -> list:
    if column == "C":
        return [sys.executable, str(HERE / "run_package.py")]
    return [sys.executable, str(HERE / "run_written.py"), column]


def world_runs() -> list:
    return [(column, world, run) for world in WORLDS for run in range(1, RUNS + 1) for column in COLUMNS]


def one(column: str, world: str, run: int, from_day: int, until_day: int) -> str:
    out = RESULTS / column / f"{world}-{run}"
    try:
        answers = json.loads((SEALED / "answers" / f"{world}.json").read_text())
        account = drive.run_world(command(column), SEALED / "inputs" / world, out, answers["events"]["failed_call"],
                                  from_day, until_day, drive.TIMEOUT_S, f"{column}/sealed/{world}-{run}",
                                  lambda *words: None)
        return f"{column}/{world}-{run}: days {from_day}-{until_day}, failed from day {account['failed_from_day']}"
    except Exception as error:      # noqa: BLE001 - one world-run that cannot run must not stop the others
        return f"{column}/{world}-{run}: could not run: {type(error).__name__}: {error}"


def run_all(from_day: int, until_day: int) -> None:
    with ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
        for line in pool.map(lambda job: one(*job, from_day, until_day), world_runs()):
            print(line, flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The lock, the seal and the sealed run of case 4.")
    sub = parser.add_subparsers(dest="what", required=True)
    for name in ("lock", "check", "days123", "relock", "day4"):
        sub.add_parser(name)
    seal = sub.add_parser("seal")
    seal.add_argument("--repo", required=True)
    seal.add_argument("--comment-id", required=True)
    args = parser.parse_args(argv)

    if args.what == "lock":
        now = locked()
        if not now["engine"] or not all(now["columns"].values()):
            parser.error("the engine or a column is missing: there is nothing to lock")
        LOCK.write_text(json.dumps(now, indent=2, sort_keys=True) + "\n")
        print("wrote bench/case4/LOCK.json; the commit that adds it is the lock")
        return 0
    if not LOCK.is_file():
        parser.error("there is no LOCK.json")
    kept = json.loads(LOCK.read_text())
    if args.what == "check":
        said = differences(kept, locked())
        print("\n".join(said) if said else "the files match LOCK.json")
        return 1 if said else 0

    if args.what == "seal":
        commit = lock_commit()
        if commit is None or differences(kept, locked()):
            parser.error("LOCK.json must be committed and every file must match it")
        if SEED.exists():
            parser.error("the sealed batch is made once")
        said = comment(args.repo, args.comment_id)
        if said["updated_at"] != said["created_at"]:
            parser.error("the comment was edited after it was made")
        made = datetime.fromisoformat(said["created_at"].replace("Z", "+00:00"))
        if made <= datetime.fromisoformat(drive3.git("log", "-1", "--format=%cI", commit)):
            parser.error("the comment was not made after the lock commit")
        held = {"lock_commit": commit, "string": said["body"], "repo": args.repo, "comment_id": str(args.comment_id),
                "comment": said["link"], "comment_made": said["created_at"],
                "as_of": made.astimezone(timezone.utc).date().isoformat()}
        used = generate(drive3.base_seed(held), held["as_of"], SEALED)
        SEED.write_text(json.dumps({**held, "seed": used}, indent=2, ensure_ascii=False) + "\n")
        print(f"sealed batch made from the seed {used!r}")
        return 0

    if not SEED.is_file():
        parser.error("there is no sealed batch")
    seed = json.loads(SEED.read_text())
    if seed.get("lock_commit") != lock_commit():
        parser.error("the sealed batch was made for another lock")
    with tempfile.TemporaryDirectory(prefix="case4-seal-") as again:
        if generate(drive3.base_seed(seed), seed.get("as_of"), Path(again) / "sealed") != seed.get("seed"):
            parser.error("SEED.json does not hold the seed its lock commit, string and comment id give")
        if not drive3.same_bytes(Path(again) / "sealed", SEALED):
            parser.error("making the sealed batch again from its seed gives other files or bytes")
    if not os.environ.get("CASE3_LEDGER") or os.environ.get("CASE3_REPLIES"):
        parser.error("the sealed batch is run live, through the ledger (CASE3_LEDGER, and no CASE3_REPLIES)")

    started = {"lock_commit": seed["lock_commit"], "seed": seed["seed"]}
    if args.what == "days123":
        if differences(kept, locked()):
            parser.error("a file differs from LOCK.json")
        if RESULTS.exists():
            parser.error("results/sealed is already there: nothing is rerun")
        now = comment(seed["repo"], seed["comment_id"])
        if (now["body"], now["created_at"], now["updated_at"]) != (seed["string"], seed["comment_made"], seed["comment_made"]):
            parser.error("the comment the seed was made from is no longer what SEED.json holds")
        made = datetime.fromisoformat(now["created_at"].replace("Z", "+00:00"))
        if made.astimezone(timezone.utc).date().isoformat() != seed.get("as_of"):
            parser.error("the as_of of SEED.json is not the UTC date the comment was made")
        if made <= datetime.fromisoformat(drive3.git("log", "-1", "--format=%cI", seed["lock_commit"])):
            parser.error("the comment was not made after the lock commit")
        RESULTS.mkdir(parents=True)
        (RESULTS / "STARTED.json").write_text(json.dumps(started) + "\n")
        run_all(1, 3)
        DAYS123.write_text(json.dumps({**started, "states_after_day_3": states()}, indent=2, sort_keys=True) + "\n")
        return 0

    if not (RESULTS / "STARTED.json").is_file() or json.loads((RESULTS / "STARTED.json").read_text()) != started:
        parser.error("results/sealed was not started for this lock and seed")
    if not DAYS123.is_file():
        parser.error("days 1 to 3 are not through: there is no DAYS123.json")
    through = json.loads(DAYS123.read_text())
    if {key: through.get(key) for key in started} != started or set(through["states_after_day_3"]) != set(states()):
        parser.error("DAYS123.json is not of this lock and seed, or does not name every world-run")

    said = differences(kept, locked(), columns_too=False)
    if said:
        parser.error("only the columns may change after day 3: " + "; ".join(said[:5]))
    if args.what == "relock":
        if LOCK4.exists():
            parser.error("LOCK-day4.json is written once")
        LOCK4.write_text(json.dumps({"columns": column_files(), "changed": differences(kept, locked())},
                                    indent=2, sort_keys=True) + "\n")
        print("wrote bench/case4/LOCK-day4.json")
        return 0
    if not LOCK4.is_file() or json.loads(LOCK4.read_text())["columns"] != column_files():
        parser.error("the columns differ from LOCK-day4.json")
    if (RESULTS / "DAY4.json").exists():
        parser.error("day 4 was started already: nothing is rerun")
    now = states()
    moved = sorted(name for name, digest in now.items() if digest != through["states_after_day_3"][name])
    if moved:
        parser.error("a world-run is not what day 3 left (state, account or lists of copies): " + ", ".join(moved[:6]))
    bare = sorted(name for name, digest in now.items() if None in digest.values())
    if bare:                                         # said, not refused: such a world-run has failed, and its day 4 will say so
        print("left no state, no account or no lists by day 3: " + ", ".join(bare), flush=True)
    (RESULTS / "DAY4.json").write_text(json.dumps({"lock_day4": drive3.sha(LOCK4)}) + "\n")
    run_all(4, 4)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
