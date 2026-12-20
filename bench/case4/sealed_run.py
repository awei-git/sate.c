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

`days123` is refused when a file differs from `LOCK.json`, when making the sealed batch again
from its seed gives another seed or other bytes, when it is not a live run through the ledger,
or when the results folder is already there: nothing is rerun. World-runs are run side by side,
each with its own state and event folders.

After day 3 each column gets its one change (the page, "One chance to change"). Only the files
of the three columns may differ from `LOCK.json` then; `relock` checks that and writes their new
hashes to `LOCK-day4.json`, and `day4` is refused when a file differs from the two.
"""
import argparse
import json
import os
import shutil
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
          "change_package.py")
FROM_CASE3 = ("reading.py", "check.py", "call_model.py", "judge.py", "make.py", "run_package.py")


def written(column: str) -> dict:
    return {path: digest for path, digest in drive3.tree(HERE / "columns" / column).items()
            if not path.endswith("BUILD.json")}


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
    return drive3.git("log", "--diff-filter=A", "--format=%H", "-1", "--", rel) or None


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
        said = drive3.comment(args.repo, args.comment_id)
        made = datetime.fromisoformat(said["created_at"].replace("Z", "+00:00"))
        if made <= datetime.fromisoformat(drive3.git("log", "-1", "--format=%cI", commit)):
            parser.error("the comment was not made after the lock commit")
        held = {"lock_commit": commit, "string": said["body"], "comment_id": str(args.comment_id),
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

    if args.what == "days123":
        if differences(kept, locked()):
            parser.error("a file differs from LOCK.json")
        if RESULTS.exists():
            parser.error("results/sealed is already there: nothing is rerun")
        RESULTS.mkdir(parents=True)
        (RESULTS / "STARTED.json").write_text(json.dumps({"lock_commit": seed["lock_commit"], "seed": seed["seed"]}) + "\n")
        run_all(1, 3)
        return 0

    said = differences(kept, locked(), columns_too=False)
    if said:
        parser.error("only the columns may change after day 3: " + "; ".join(said[:5]))
    if args.what == "relock":
        LOCK4.write_text(json.dumps({"columns": column_files(), "changed": differences(kept, locked())},
                                    indent=2, sort_keys=True) + "\n")
        print("wrote bench/case4/LOCK-day4.json")
        return 0
    if not LOCK4.is_file() or json.loads(LOCK4.read_text())["columns"] != column_files():
        parser.error("the columns differ from LOCK-day4.json")
    if (RESULTS / "DAY4.json").exists():
        parser.error("day 4 was started already: nothing is rerun")
    (RESULTS / "DAY4.json").write_text(json.dumps({"lock_day4": drive3.sha(LOCK4)}) + "\n")
    run_all(4, 4)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
