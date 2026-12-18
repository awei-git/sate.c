"""Deterministically build the synthetic case 1 development state from a fresh temporary git repo.

    python3 bench/case1/dev-synthetic/make.py
    python3 bench/case1/dev-synthetic/make.py --out <inputs-dir> --work <temp-dir>

Writes inputs/shifted-lines/ matching the contract in bench/case1/README.md. Uses no network and
does not read this repository's git history. Re-running produces byte-identical output.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
STATE_NAME = "shifted-lines"
RECORDS_PATH = "data/records.txt"
LEDGER_PATH = "data/ledger.txt"
RECORDS_LINES = 540
LEDGER_LINES = 90

TASKS = [
    {"issue": 101, "task": "T1", "queue": "queue/completed", "requires": [], "pr": 201},
    {"issue": 102, "task": "T2", "queue": "queue/completed", "requires": [], "pr": 202},
    {"issue": 103, "task": "T3", "queue": "queue/completed", "requires": [], "pr": 203},
    {"issue": 104, "task": "T4", "queue": "queue/blocked", "requires": [101], "pr": None},
    {"issue": 105, "task": "T5", "queue": "queue/ready", "requires": [], "pr": None},
]

PR_META = [
    {"number": 201, "branch": "pr-201", "checks": ["SUCCESS", "SUCCESS"]},
    {"number": 202, "branch": "pr-202", "checks": ["SUCCESS", "SUCCESS"]},
    {"number": 203, "branch": "pr-203", "checks": ["SUCCESS", "FAILURE"]},
]


def git_env(timestamp: int) -> dict:
    date = f"{timestamp} +0000"
    return {
        "PATH": os.environ.get("PATH", ""),
        "LANG": "C",
        "LC_ALL": "C",
        "TZ": "UTC",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "synthetic",
        "GIT_AUTHOR_EMAIL": "local",
        "GIT_COMMITTER_NAME": "synthetic",
        "GIT_COMMITTER_EMAIL": "local",
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }


def run_git(repo: Path, args: list, timestamp: int = 946684800) -> bytes:
    cmd = [
        "git",
        "-c", "core.autocrlf=false",
        "-c", "core.abbrev=7",
        "-c", "commit.gpgsign=false",
        "-c", "diff.renames=false",
        "-c", "diff.algorithm=myers",
        "-c", "diff.mnemonicPrefix=false",
        "-c", "diff.noprefix=false",
        *args,
    ]
    done = subprocess.run(cmd, cwd=repo, env=git_env(timestamp), check=True, capture_output=True)
    return done.stdout


def write_lines(repo: Path, relpath: str, lines: list) -> None:
    target = repo / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(("".join(f"{line}\n" for line in lines)).encode("ascii"))
    os.chmod(target, 0o644)


def base_records() -> list:
    return [f"row {i:04d}" for i in range(1, RECORDS_LINES + 1)]


def base_ledger() -> list:
    return [f"item {i:03d}" for i in range(1, LEDGER_LINES + 1)]


def edit_pr_201(repo: Path) -> None:
    # data/records.txt:
    #   +12 lines after base 40, +15 lines after base 180, -4 lines at base 320..323 (net +23)
    #   clean adjacent edit at base 426 (line 449 in PR 201)
    #   conflicting edit with PR 202 at base 436..438 (lines 459..461 in PR 201)
    out = []
    for i, text in enumerate(base_records(), 1):
        if 320 <= i <= 323:
            continue
        if i == 426:
            out.append("row 0426 pr201")
        elif 436 <= i <= 438:
            out.append(f"row {i:04d} pr201")
        else:
            out.append(text)
        if i == 40:
            out.extend(f"ins 201a {k:02d}" for k in range(1, 13))
        elif i == 180:
            out.extend(f"ins 201b {k:02d}" for k in range(1, 16))
    write_lines(repo, RECORDS_PATH, out)

    # data/ledger.txt:
    #   clean edit at base 70 (adjacent non-overlapping with PR 203 at base 72)
    ledger = base_ledger()
    ledger[69] = "item 070 pr201"
    write_lines(repo, LEDGER_PATH, ledger)


def edit_pr_202(repo: Path) -> None:
    # data/records.txt:
    #   -10 lines at base 90..99, -8 lines at base 240..247 (net -18)
    #   clean adjacent edit at base 428 (1 unchanged line away from PR 201's edit at base 426)
    #   conflicting edit with PR 201 at base 436..438 (lines 418..420 in PR 202)
    out = []
    for i, text in enumerate(base_records(), 1):
        if 90 <= i <= 99 or 240 <= i <= 247:
            continue
        if i == 428:
            out.append("row 0428 pr202")
        elif 436 <= i <= 438:
            out.append(f"row {i:04d} pr202")
        else:
            out.append(text)
    write_lines(repo, RECORDS_PATH, out)

    # data/ledger.txt:
    #   +6 lines after base 15 (net +6)
    #   deletes base 50..52 (conflicts with PR 203's modification -> empty region [56, 55])
    ledger = []
    for i, text in enumerate(base_ledger(), 1):
        if 50 <= i <= 52:
            continue
        ledger.append(text)
        if i == 15:
            ledger.extend(f"ins 202 {k:02d}" for k in range(1, 7))
    write_lines(repo, LEDGER_PATH, ledger)


def edit_pr_203(repo: Path) -> None:
    # data/ledger.txt:
    #   -5 lines at base 25..29 (net -5)
    #   modifies base 50..52 (conflicts with PR 202's deletion)
    #   clean edit at base 72 (1 unchanged line away from PR 201's edit at base 70)
    ledger = []
    for i, text in enumerate(base_ledger(), 1):
        if 25 <= i <= 29:
            continue
        if 50 <= i <= 52:
            ledger.append(f"item {i:03d} pr203")
        elif i == 72:
            ledger.append("item 072 pr203")
        else:
            ledger.append(text)
    write_lines(repo, LEDGER_PATH, ledger)


EDITORS = {
    201: edit_pr_201,
    202: edit_pr_202,
    203: edit_pr_203,
}


def build_state(out_inputs: Path, work_dir: Path | None = None) -> Path:
    created_work = False
    if work_dir is not None:
        created_work = not work_dir.exists()
        work_dir.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="dev-synthetic-", dir=work_dir) as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            run_git(repo, ["init"])
            run_git(repo, ["symbolic-ref", "HEAD", "refs/heads/main"])

            write_lines(repo, RECORDS_PATH, base_records())
            write_lines(repo, LEDGER_PATH, base_ledger())
            run_git(repo, ["add", RECORDS_PATH, LEDGER_PATH])
            run_git(repo, ["commit", "-m", "base state"], timestamp=946684800)
            base_sha = run_git(repo, ["rev-parse", "HEAD"]).decode("ascii").strip()

            state_dir = out_inputs / STATE_NAME
            if state_dir.exists():
                shutil.rmtree(state_dir)
            (state_dir / "diffs").mkdir(parents=True, exist_ok=True)

            prs = []
            all_paths = set()
            commits = {base_sha}
            for idx, meta in enumerate(PR_META, 1):
                branch = meta["branch"]
                run_git(repo, ["checkout", "-B", branch, base_sha])
                EDITORS[meta["number"]](repo)
                run_git(repo, ["add", "-A"])
                run_git(repo, ["commit", "-m", f"pr {meta['number']}"], timestamp=946684800 + idx * 60)
                head_sha = run_git(repo, ["rev-parse", "HEAD"]).decode("ascii").strip()
                changed = sorted(
                    run_git(repo, ["diff", "--name-only", "--no-renames", base_sha, head_sha])
                    .decode("ascii")
                    .split()
                )
                diff_bytes = run_git(
                    repo,
                    ["diff", "--no-ext-diff", "--no-color", "--no-renames", "--unified=3", base_sha, head_sha],
                )
                (state_dir / "diffs" / f"{meta['number']}.diff").write_bytes(diff_bytes)
                prs.append({
                    "number": meta["number"],
                    "head": head_sha,
                    "merge_base": base_sha,
                    "state": "open",
                    "checks": meta["checks"],
                    "checked_on": base_sha,
                    "paths": changed,
                })
                all_paths.update(changed)

            for commit in sorted(commits):
                for relpath in sorted(all_paths):
                    blob = run_git(repo, ["show", f"{commit}:{relpath}"])
                    dest = state_dir / "files" / commit / relpath
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(blob)

            state = {
                "repo": "synthetic/queue",
                "main": base_sha,
                "tasks": TASKS,
                "prs": sorted(prs, key=lambda p: p["number"]),
                "confirmed": [],
            }
            (state_dir / "state.json").write_bytes((json.dumps(state, indent=1) + "\n").encode("utf-8"))
            return state_dir
    finally:
        if created_work and work_dir is not None and work_dir.exists():
            try:
                work_dir.rmdir()
            except OSError:
                pass


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=HERE / "inputs",
                        help="output inputs directory (default: bench/case1/dev-synthetic/inputs)")
    parser.add_argument("--work", type=Path, default=None,
                        help="parent directory for the temporary git repository (default: system temp)")
    args = parser.parse_args(argv)
    state_dir = build_state(args.out, args.work)
    files = [p for p in state_dir.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in files)
    print(f"{state_dir.name}: {len(files)} files, {total_bytes} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
