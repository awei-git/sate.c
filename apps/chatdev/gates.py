#!/usr/bin/env python3
"""The equivalence gates of the converted ChatDev, in one command.

    python apps/chatdev/gates.py [CASE ...]     about a minute; with a CASE (C14), only those

L1  upstream has no tests at any commit: this gate is empty, and nothing is counted for it.
L2  the golden set decides: 34 cases recorded from upstream before there was a conversion
    (tests/golden/chatdev), each compared whole: every request word for word, what the program was started
    and installed with, the files that are left, the summary, the exit code and the error.

Runs on a copy of this folder beside a copy of `src/`, in a temporary folder. The files copied from upstream are
held to upstream/SHA256SUMS as well. No key and no network are needed. Python with the packages the README names.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GOLDEN = ROOT / "tests" / "golden" / "chatdev" / "golden.py"


def changed() -> list:
    """The copied files that are not what SHA256SUMS says, by name."""
    sums = dict(reversed(line.split("  ", 1)) for line in (HERE / "upstream" / "SHA256SUMS").read_text().splitlines())
    here = {p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [HERE / "upstream" / "LICENSE", *(HERE / "CompanyConfig").rglob("*")] if p.is_file()}
    return sorted(n for n in sums.keys() | here.keys() if sums.get(n) != here.get(n))


@contextmanager
def staged():
    """This folder with `src/` in it, copied to where nothing else is."""
    place = Path(tempfile.mkdtemp(prefix="chatdev-gates-")).resolve()
    skip = shutil.ignore_patterns("__pycache__", "results", "WareHouse")
    try:
        shutil.copytree(HERE, place / "apps" / "chatdev", ignore=skip)
        shutil.copytree(ROOT / "src", place / "src", ignore=skip)
        shutil.copytree(ROOT / "src", place / "apps" / "chatdev" / "src", ignore=skip)
        yield place / "apps" / "chatdev"
    finally:
        shutil.rmtree(place, ignore_errors=True)


def golden(app: Path, cases: list) -> subprocess.CompletedProcess:
    env = {**os.environ, "CHATDEV_ROOT": str(app), "CHATDEV_PYTHON": os.environ.get("CHATDEV_PYTHON", sys.executable)}
    env.pop("CHATDEV_GUARD", None)
    return subprocess.run([sys.executable, "-B", str(GOLDEN), "check", *cases], env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def main(cases: list) -> int:
    edited = changed()
    print(f"copied files: {'as at 31fd994' if not edited else 'CHANGED: ' + ', '.join(edited)}")
    print("L1: upstream has no tests; nothing to run", flush=True)
    with staged() as app:
        done = golden(app, cases)
    print(done.stdout, end="")
    red = bool(edited or done.returncode)
    print(f"gates: {'RED' if red else 'green'} (L2 alone{', of ' + ' '.join(cases) if cases else ''})")
    return int(red)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
