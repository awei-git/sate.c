#!/usr/bin/env python3
"""The equivalence gates of the converted Reflexion, in one command.

    python apps/reflexion/gates.py            the copies, the golden set, the five recorded baseline arms
    python apps/reflexion/gates.py golden     only the first two
    python apps/reflexion/gates.py replay simple reflexion-2

L1  upstream has no tests at any commit. What stands in for them, as was settled before the conversion, is
    the sealed baseline: five recorded arms, 10,934 requests (tests/golden/reflexion/baseline).
L2  the golden set (54 cases recorded from upstream before there was a conversion), and that every request
    of the baseline comes again, in the same order and word for word, with the same row for every item.

Both run on a copy of this folder beside a copy of `src/`, in a temporary folder, because the baseline's
sandbox denies a run everything else of a home folder. The files copied from upstream are held to
upstream/SHA256SUMS as well. No key and no network are needed. Python 3.10 with the packages the README names.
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
GOLDEN = ROOT / "tests" / "golden" / "reflexion"
CONVERTED = {"programming_runs/parts.py", "programming_runs/reflexion.py", "programming_runs/simple.py",
             "programming_runs/reflexion_ucs.py", "programming_runs/immediate_reflexion.py",
             "programming_runs/immediate_refinement.py", "programming_runs/test_acc.py", "hotpotqa_runs/agents.py",
             "alfworld_runs/alfworld_trial.py", "alfworld_runs/generate_reflections.py"}


def changed() -> list:
    """The copied files that are not what SHA256SUMS says, by name, and files nobody says are converted."""
    sums = dict(reversed(line.split("  ", 1)) for line in (HERE / "upstream" / "SHA256SUMS").read_text().splitlines())
    here = {p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for part in ("programming_runs", "hotpotqa_runs", "alfworld_runs", "upstream/LICENSE")
            for p in ([HERE / part] if (HERE / part).is_file() else (HERE / part).rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}
    return sorted(n for n in sums.keys() | here.keys() if sums.get(n) != here.get(n) and n not in CONVERTED)


@contextmanager
def staged():
    """This folder and `src/`, copied to where the gates may read them."""
    place = Path(tempfile.mkdtemp(prefix="reflexion-gates-"))
    skip = shutil.ignore_patterns("__pycache__", "results")
    try:
        shutil.copytree(HERE, place / "apps" / "reflexion", ignore=skip)
        shutil.copytree(ROOT / "src", place / "src", ignore=skip)
        yield place / "apps" / "reflexion"
    finally:
        shutil.rmtree(place, ignore_errors=True)


def main(argv: list) -> int:
    what, arms = (argv or ["all"])[0], argv[1:]
    edited = changed()
    print(f"copied files: {'as at 218cf0e' if not edited else 'CHANGED: ' + ', '.join(edited)}", flush=True)
    codes = []
    with staged() as impl:
        env = {**os.environ, "REFLEXION_IMPL": str(impl), "PYTHONDONTWRITEBYTECODE": "1"}
        for name, command in (("golden", ["golden.py", "check"]), ("replay", ["baseline.py", "replay", *arms])):
            if what in ("all", name):
                codes.append(subprocess.run([sys.executable, *command], cwd=GOLDEN, env=env).returncode)
    print(f"gates: {'RED' if edited or any(codes) else 'green'} ({what})")
    return 1 if edited or any(codes) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
