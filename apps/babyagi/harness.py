"""The golden set's harness (tests/golden/babyagi/golden.py), used on any script with any case."""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests" / "golden" / "babyagi"))
import golden                                        # noqa: E402

CONVERTED = HERE / "babyagi.py"
JOBS = max(1, min(8, (os.cpu_count() or 2) - 1))


def run(case: dict, script=CONVERTED) -> dict:
    golden.IMPL = Path(script).resolve()
    return golden.run(case)
