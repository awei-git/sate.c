#!/usr/bin/env python3
"""The equivalence gates of the converted BabyAGI, in one command.

    python apps/babyagi/gates.py

L1  none. Upstream has no tests at any commit, so there is nothing to run. This gate is not passed: it is not there.
L2  tests/golden/babyagi: 41 cases recorded from upstream before there was a conversion, and sealed.

The files copied from upstream are held to upstream/SHA256SUMS as well. Exit 0: L2 is green and the copies
are unchanged. It needs what the README names, no key, and a network once, for tiktoken's word list.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOLDEN = HERE.parents[1] / "tests" / "golden" / "babyagi" / "golden.py"


def changed() -> list:
    """The copied files that are not what SHA256SUMS says, by name."""
    sums = dict(reversed(line.split("  ", 1)) for line in (HERE / "upstream" / "SHA256SUMS").read_text().splitlines())
    here = {p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (*(HERE / "extensions").glob("*.*"), HERE / "upstream" / "LICENSE")}
    return sorted(n for n in sums.keys() | here.keys() if sums.get(n) != here.get(n))


def main() -> int:
    edited = changed()
    print(f"copied files: {'as at e8726e3' if not edited else 'CHANGED: ' + ', '.join(edited)}")
    print("L1: none. Upstream has no tests", flush=True)
    env = {**os.environ, "BABYAGI_IMPL": str(HERE / "babyagi.py"), "PYTHONDONTWRITEBYTECODE": "1"}
    print("L2", flush=True)
    l2 = subprocess.run([sys.executable, str(GOLDEN), "check"], env=env).returncode
    print(f"gates: {'L2 green, L1 none' if not edited and l2 == 0 else 'RED'}")
    return 1 if edited or l2 else 0


if __name__ == "__main__":
    sys.exit(main())
