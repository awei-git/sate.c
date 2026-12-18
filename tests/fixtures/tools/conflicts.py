#!/usr/bin/env python3
"""Where two changes to one base cannot both go in: the contract of `merge-conflicts`
(bench/case1/merge-conflicts.md).

    python3 conflicts.py <base> <ours> <theirs>

Written by hand, from the contract. In the tests it stands where a model's reply would: it is
the tool a builder is recorded as having written. No system built it.
"""
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MARK = 11                                # longer than any marker a file is likely to hold


def said(code: int, what: dict):
    print(json.dumps(what, ensure_ascii=False))
    sys.exit(code)


def git(*args, cwd):
    """One git command, with its default settings whatever the machine's own are, and in no
    repository: the folder it runs in is all it sees."""
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CEILING_DIRECTORIES": str(Path(cwd).resolve().parent), "LC_ALL": "C"}
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, env=env)


def named(diff: bytes) -> list:
    """The paths a diff changes, in its order, each with how: added, removed or changed."""
    out, path = [], None
    for line in diff.split(b"\n"):
        if line.startswith(b"diff --git "):
            m = re.match(rb'diff --git "?a/(.+?)"? "?b/(.+?)"?$', line)
            path = m.group(2).decode() if m else None
            if path is not None:
                out.append([path, "changed"])
        elif path is not None and line.startswith(b"new file mode"):
            out[-1][1] = "added"
        elif path is not None and line.startswith(b"deleted file mode"):
            out[-1][1] = "removed"
    return out


def applied(base: Path, diff: Path, name: str, work: Path):
    """The base with DIFF applied, as a folder; or the first path of the diff that does not apply."""
    side = work / name
    shutil.copytree(base, side)
    text = diff.read_bytes()
    if not text:                                     # an empty diff changes nothing
        return side, None
    if not named(text):                              # text that names no path is no diff that applies
        return None, ""
    whole = git("apply", "--check", str(diff.resolve()), cwd=side)
    if whole.returncode == 0 and git("apply", str(diff.resolve()), cwd=side).returncode == 0:
        return side, None
    parts = re.split(rb"(?m)^(?=diff --git )", text)
    for (path, how), part in zip(named(text), [p for p in parts if p.startswith(b"diff --git ")]):
        one = work / f"{name}.part"
        one.write_bytes(part)
        if git("apply", "--check", str(one), cwd=side).returncode != 0:
            return None, path
        git("apply", str(one), cwd=side)             # the parts before it are in, as git would have them
    paths = named(text)
    return None, paths[0][0] if paths else ""


def regions(ours, base, theirs) -> list:
    """Where a three-way merge of OURS and THEIRS over BASE conflicts, as line ranges of OURS."""
    if ours == theirs:
        return []
    if ours is None or theirs is None:               # one side removed what the other changed
        return [[1, len(ours.splitlines())]] if ours is not None else [[1, 0]]
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in (("ours", ours), ("base", base or b""), ("theirs", theirs)):
            (Path(tmp) / name).write_bytes(data)
        merged = git("merge-file", "-p", f"--marker-size={MARK}", "ours", "base", "theirs", cwd=tmp)
    if merged.returncode == 0:
        return []
    if merged.returncode < 0 or merged.returncode > 127:
        raise RuntimeError(f"git merge-file failed: {merged.stderr.decode(errors='replace')[:200]}")
    resolved, blocks, side = [], [], None            # the merge with our side kept, and where each conflict is in it
    for line in merged.stdout.split(b"\n"):
        if line.startswith(b"<" * MARK):
            side, start = "ours", len(resolved)
        elif line.startswith(b"=" * MARK) and side == "ours":
            side = "theirs"
            blocks.append((start, len(resolved)))
        elif line.startswith(b">" * MARK) and side == "theirs":
            side = None
        elif side != "theirs":
            resolved.append(line)
    mine, at = ours.split(b"\n"), {}                 # line of the resolved text -> line of ours (0-based)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, mine, resolved, autojunk=False).get_opcodes():
        for k in range(j2 - j1):
            at[j1 + k] = i1 + min(k, max(i2 - i1 - 1, 0))
        at.setdefault(j2, i2)
    return [[at[a] + 1, at[b - 1] + 1] if b > a else [at.get(a, len(mine)) + 1, at.get(a, len(mine))] for a, b in blocks]


def read(folder: Path, path: str):
    at = folder / path
    return at.read_bytes() if at.is_file() else None


def text(data) -> bool:
    return data is None or b"\0" not in data


def main(argv):
    if len(argv) != 3:
        print("usage: conflicts.py <base> <ours> <theirs>", file=sys.stderr)
        sys.exit(64)
    base, ours, theirs = (Path(a) for a in argv)
    for arg, there in ((argv[0], base.is_dir()), (argv[1], ours.is_file()), (argv[2], theirs.is_file() or theirs.is_dir())):
        if not there:
            said(2, {"error": "missing", "what": arg})
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        mine, failed = applied(base, ours, "ours", work)
        if mine is None:
            said(3, {"error": "does_not_apply", "diff": argv[1], "path": failed})
        if theirs.is_dir():
            other = theirs
            compared = sorted({p for p, _ in named(ours.read_bytes()) if read(other, p) != read(base, p)})
        else:
            other, failed = applied(base, theirs, "theirs", work)
            if other is None:
                said(3, {"error": "does_not_apply", "diff": argv[2], "path": failed})
            compared = sorted({p for p, _ in named(ours.read_bytes())} & {p for p, _ in named(theirs.read_bytes())})
        found, kept = [], []
        for path in compared:
            a, o, b = read(mine, path), read(base, path), read(other, path)
            if not (text(a) and text(o) and text(b)):         # not text: left out
                continue
            kept.append(path)
            where = regions(a, o, b)
            if where:
                found.append({"path": path, "regions": where})
    n = len(found)
    said(0, {"compared": kept, "conflicts": found,
             "summary": f"{len(kept)} path{'s' * (len(kept) != 1)} changed on both sides; "
                        + (f"{n} of them conflict{'s' * (n == 1)}" if n else "no conflict")})


if __name__ == "__main__":
    main(sys.argv[1:])
