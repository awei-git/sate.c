"""Build the frozen inputs of batch 1 from this repository's own history.

    git fetch origin 'refs/pull/*/head:refs/remotes/pull/*'      # once: the six pull requests
    python3 bench/case1/freeze.py

Run from the top of a full clone. It writes bench/case1/batch1/inputs/<state>/ as the contract in
README.md describes, and nothing else: no answer is worked out here. Each state is the queue of
source/queue_snapshot.json with what STATES says happened since.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MERGED_196 = "14190af"                               # main after pull request 196 was merged
STATES = {                                           # name: (main, merged pull requests, confirmed issues)
    "review-time": (None, [], []),
    "196-merged-unconfirmed": (MERGED_196, [196], []),
    "196-merged-confirmed": (MERGED_196, [196], [171]),
}


def git(*args) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def full(commit) -> str:
    return git("rev-parse", "--verify", f"{commit}^{{commit}}").strip()


def at(commit, path):
    shown = subprocess.run(["git", "show", f"{commit}:{path}"], capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def freeze(name, main, merged, confirmed, snapshot, out):
    base = full(snapshot["base"])
    main = full(main) if main else base
    prs, paths, commits = [], set(), {main}
    for pr in snapshot["open_prs"]:
        head = full(pr["short_sha"])
        merge_base = git("merge-base", base, head).strip()
        changed = git("diff", "--name-only", merge_base, head).split()
        prs.append({"number": pr["number"], "head": head, "merge_base": merge_base,
                    "state": "merged" if pr["number"] in merged else "open",
                    "checks": pr["checks"], "checked_on": base, "paths": changed})
        paths.update(changed)
        commits.update((merge_base, base))           # base: what the checks ran on top of
        (out / "diffs").mkdir(parents=True, exist_ok=True)
        (out / "diffs" / f"{pr['number']}.diff").write_text(git("diff", merge_base, head))
    for commit in sorted(commits):
        for path in sorted(paths):
            data = at(commit, path)
            if data is not None:
                to = out / "files" / commit / path
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(data)
    state = {"repo": snapshot["repo"], "main": main, "tasks": snapshot["tasks"],
             "prs": sorted(prs, key=lambda p: p["number"]), "confirmed": confirmed}
    (out / "state.json").write_text(json.dumps(state, indent=1) + "\n")


def main():
    snapshot = json.loads((HERE / "source" / "queue_snapshot.json").read_text())
    inputs = HERE / "batch1" / "inputs"
    for name, (main_at, merged, confirmed) in STATES.items():
        out = inputs / name
        if out.exists():
            shutil.rmtree(out)
        freeze(name, main_at, merged, confirmed, snapshot, out)
        print(name, sum(1 for p in out.rglob("*") if p.is_file()), "files")


if __name__ == "__main__":
    sys.exit(main())
