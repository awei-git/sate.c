"""The adapter of column C (`bench/case4/run_package.py`), run on the package as it was built.

    python3 tests/case4_fixtures/run_as_built.py <day folder> --state <state folder>

`desk-days-as-built/` beside this file is `projects/desk-days` as it stood when the experiment was
locked, before anything was added to it. The adapter names its package in one place, `PACKAGE`;
this file sets that and changes nothing else, so a test that starts the adapter as a command of
its own (under the driver, say) runs the same package as a test that calls it in its process.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case4 import run_package  # noqa: E402

AS_BUILT = HERE / "desk-days-as-built"

if __name__ == "__main__":
    run_package.PACKAGE = AS_BUILT
    raise SystemExit(run_package.main())
