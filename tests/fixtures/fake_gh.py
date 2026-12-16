"""Stands in for the `gh` command in the tests. It writes what it was asked to FAKE_GH_DIR and
answers as GitHub would: a new pull request or issue gets the next number; the state of one is
OPEN until a test writes MERGED or CLOSED to FAKE_GH_DIR/<pull|issues>-<n>."""
import json
import os
import sys
from pathlib import Path

home = Path(os.environ["FAKE_GH_DIR"])
kind, verb, args = sys.argv[1], sys.argv[2], sys.argv[3:]
opts = dict(zip(args[::2], args[1::2]))
if verb == "create":
    folder = "pull" if kind == "pr" else "issues"
    log = home / f"{folder}.jsonl"
    n = len(log.read_text().splitlines()) + 1 if log.exists() else 1
    record = {"n": n, "cwd": os.getcwd(), **{k.lstrip("-"): v for k, v in opts.items()},
              "body": Path(opts["--body-file"]).read_text()}
    with log.open("a") as f:
        f.write(json.dumps(record) + "\n")
    print(f"https://github.com/example/repo/{folder}/{n}")
elif verb == "view":
    folder, n = args[0].rstrip("/").split("/")[-2:]
    state = home / f"{folder}-{n}"
    print(state.read_text().strip() if state.exists() else "OPEN")
else:
    sys.exit(f"fake gh: {kind} {verb} is not faked")
