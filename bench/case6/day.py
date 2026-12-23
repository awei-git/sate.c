#!/usr/bin/env python3
"""One day of the desk from a package folder of one's choice: `bench/case4/run_package.py` as it is,
with the package named in CASE6_PACKAGE.

    CASE6_PACKAGE=<folder> python3 bench/case6/day.py <day folder> --state <state folder>

The package's checks read case 3's code for reading a record. Since the engine lets a check read
only what it is given, that one folder is named to it here (SATEC_SANDBOX_READ).
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ["SATEC_SANDBOX_READ"] = str(ROOT / "bench" / "case3")

from bench.case4 import run_package  # noqa: E402

if os.environ.get("CASE6_PACKAGE"):
    run_package.PACKAGE = Path(os.environ["CASE6_PACKAGE"]).resolve()

if __name__ == "__main__":
    raise SystemExit(run_package.main())
