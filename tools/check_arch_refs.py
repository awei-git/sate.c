#!/usr/bin/env python3
"""Check the architecture-repository citations in the samples.

A citation is a tag, a path and line numbers: `MA docs/coordination.md:40` or
`TA llm/debate.py:201, 224-228`. MA and TA are the two public architecture repositories at the
commits pinned below (framework/README.md, source key). The check: the file exists at that commit
and every cited line is inside it. It cannot check that a line says what the sample says it does;
`--show` prints the cited lines so a reader can.

Usage:
    python tools/check_arch_refs.py --ma ../mira-architecture --ta ../tetra-architecture
    python tools/check_arch_refs.py --ma ... --ta ... --show [FILE...]
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PINS = {"MA": "5fe14fcb54f52cbd7814dc9af55e70140e1eb855",    # awei-git/mira-architecture
        "TA": "3e1929b1c72a34ebc65893f0aba175f74e808cba"}    # awei-git/tetra-architecture
CITE = re.compile(r"\b(MA|TA) ([\w./-]+\.[A-Za-z]+):(\d+(?:-\d+)?(?:, \d+(?:-\d+)?)*)")
SCAN = ("samples", "framework", "docs/prototype.md", "README.md")


def files(args):
    if args:
        return [Path(a).resolve() for a in args]
    out = []
    for entry in SCAN:
        base = ROOT / entry
        out += [base] if base.is_file() else sorted(
            f for f in base.rglob("*") if f.suffix in (".md", ".yaml"))
    return out


def blob(repo, commit, path, cache={}):
    key = (repo, path)
    if key not in cache:
        r = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"],
                           capture_output=True, text=True)
        cache[key] = r.stdout.splitlines() if r.returncode == 0 else None
    return cache[key]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--ma", type=Path, required=True, help="a clone of mira-architecture")
    ap.add_argument("--ta", type=Path, required=True, help="a clone of tetra-architecture")
    ap.add_argument("--show", action="store_true", help="print every cited line")
    a = ap.parse_args()
    repos = {"MA": a.ma, "TA": a.ta}

    bad, n = [], 0
    for f in files(a.files):
        for m in CITE.finditer(f.read_text()):
            tag, path, spans = m.groups()
            lines = blob(repos[tag], PINS[tag], path)
            where = f"{f.relative_to(ROOT)}: {tag} {path}"
            if lines is None:
                bad.append(f"{where}: no such file at {PINS[tag][:7]}")
                continue
            for span in spans.split(", "):
                n += 1
                lo, _, hi = span.partition("-")
                lo, hi = int(lo), int(hi or lo)
                if not (1 <= lo <= hi <= len(lines)):
                    bad.append(f"{where}:{span}: the file has {len(lines)} lines")
                elif a.show:
                    print(f"--- {tag} {path}:{span}")
                    for i in range(lo, min(hi, lo + 11) + 1):
                        print(f"{i:5} {lines[i - 1][:230]}")
    print(f"architecture citations: {n} checked, {len(bad)} bad")
    for b in bad:
        print(f"     bad  {b}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
