#!/usr/bin/env python3
"""The equivalence gates of the converted swarm, both of them, in one command.

    python apps/swarm/gates.py                      the conversion in this folder
    python apps/swarm/gates.py --upstream DIR       a checkout of openai/swarm at 6af0b4c, by the same gates

L1  upstream's own tests, copied byte for byte from the pinned commit into upstream/ and held to
    SHA256SUMS, run against the package `swarm`.
L2  tests/golden/swarm: 27 cases recorded from upstream before there was a conversion, and sealed.

Exit 0: both are green. It needs `openai` and `pytest`; no key and no network.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE / "upstream"
GOLDEN = HERE.parents[1] / "tests" / "golden" / "swarm" / "golden.py"


def unchanged() -> list:
    """The copied upstream files that are not what SHA256SUMS says, by name."""
    sums = dict(reversed(line.split("  ", 1)) for line in (UPSTREAM / "SHA256SUMS").read_text().splitlines())
    here = {p.relative_to(UPSTREAM).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in UPSTREAM.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != "SHA256SUMS"}
    return sorted(n for n in sums.keys() | here.keys() if sums.get(n) != here.get(n))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--upstream", metavar="DIR", help="run the gates on this checkout instead of the conversion")
    under_test = Path(parser.parse_args().upstream or HERE).resolve()
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(under_test), str(UPSTREAM)]), "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("SWARM_IMPL", None)
    env.pop("SWARM_UTIL", None)
    where = subprocess.run([sys.executable, "-c", "import swarm; print(swarm.__file__)"], cwd=UPSTREAM, env=env,
                           capture_output=True, text=True)
    if where.returncode or Path(where.stdout.strip()).parent != under_test / "swarm":
        print(f"the package under test is not {under_test / 'swarm'}: {where.stdout}{where.stderr}")
        return 2
    edited = unchanged()
    print(f"upstream's tests: {'as copied from 6af0b4c' if not edited else 'CHANGED: ' + ', '.join(edited)}", flush=True)
    print("L1", flush=True)
    l1 = subprocess.run([sys.executable, "-m", "pytest", "-v", "-p", "no:cacheprovider", "-c", os.devnull, "--rootdir", str(UPSTREAM),
                         "tests"], cwd=UPSTREAM, env=env).returncode
    print("L2", flush=True)
    l2 = subprocess.run([sys.executable, str(GOLDEN), "check"], cwd=UPSTREAM, env=env).returncode
    green = not edited and l1 == 0 and l2 == 0
    print(f"gates: {'green' if green else 'RED'}")
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
