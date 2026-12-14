#!/usr/bin/env python3
"""Run the README's quickstart as written, in a fresh clone, and fail if any command fails.

Usage:
    python tools/run_quickstart.py            # the commit checked out here
    python tools/run_quickstart.py --print    # only print the commands it would run

The block between `<!-- quickstart` and `<!-- /quickstart -->` in README.md is run by bash with
`set -euxo pipefail`, line by line as the reader would type it, in an empty directory. The one
change: its first line clones from GitHub; here it clones this checkout at its current commit,
so a pull request is tested on its own code. The quickstart's own virtual environment is used, so
the `satec` it runs is the one `pip install ./prototype` installed, not this checkout's.
Uncommitted changes are not in the clone.
"""

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLONE = "git clone https://github.com/awei-git/sate.c && cd sate.c"


def block() -> str:
    text = (ROOT / "README.md").read_text()
    m = re.search(r"<!-- quickstart\b.*?-->\s*```bash\n(.*?)```\s*<!-- /quickstart -->", text, re.S)
    if not m:
        sys.exit("README.md has no quickstart block")
    return m.group(1)


def script(commands: str, head: str) -> str:
    first, _, rest = commands.partition("\n")
    if first.strip() != CLONE:
        sys.exit(f"the quickstart's first line is not the clone: {first!r}")
    here = (f"git clone -q --no-checkout {ROOT} sate.c && cd sate.c && "
            f"git checkout -q {head}")
    return "set -euxo pipefail\n" + here + "\n" + rest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--print", action="store_true")
    a = ap.parse_args()
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    body = script(block(), head)
    if a.print:
        print(body)
        return 0
    with tempfile.TemporaryDirectory(prefix="satec-quickstart-") as tmp:
        r = subprocess.run(["bash", "-c", body], cwd=tmp)
    print(f"quickstart: {'PASS' if r.returncode == 0 else 'FAIL'} at {head[:12]}")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
