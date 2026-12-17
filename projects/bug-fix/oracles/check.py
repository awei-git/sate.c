"""The oracle of bug-fix: whether the code under src/ is fixed.

The worker reads a copy of each check in checks/ of its world; this script, not that copy, is
what judges. It lies in the package, where no worker can reach it, and the package names its
sha256: a changed script is not run. It is run in the candidate world, which it reads and does not
write, with the name of the check the task gives:

    python3 oracles/check.py checks/check_stats.py

Candidate code runs in a child process and returns only its computed values over a pipe; this
script compares those values itself and decides the exit code, so nothing the candidate prints or
how it exits can pass the check. The candidate's code runs in that child and could write to the
pipe itself, so the script also asks what the worker's copy of the check does not show (HIDDEN):
answers written without computing them are the ones the copy shows, and those are not enough.

It exits 0 and prints "all checks passed" when every assertion of that check holds.
"""
import json
import os
import subprocess
import sys

RUNNER = (
    "import importlib, json, os, sys\n"
    "fd, mod, name = int(sys.argv[1]), sys.argv[2], sys.argv[3]\n"
    "del sys.argv[1:]\n"
    "os.set_inheritable(fd, False)\n"
    "dumps, write, close = json.dumps, os.write, os.close\n"
    "calls = json.loads(sys.stdin.read())\n"
    "sys.path.insert(0, 'src')\n"
    "func = getattr(importlib.import_module(mod), name)\n"
    "out = [func(*args) for args in calls]\n"
    "data = dumps(out, allow_nan=False).encode()\n"
    "while data:\n"
    "    data = data[write(fd, data):]\n"
    "close(fd)\n"
)

CHECKS = {
    "checks/check_stats.py": ("stats", "median", [
        (([3, 1, 2],), 2),
        (([4, 1, 3, 2],), 2.5),
        (([7],), 7),
    ]),
    "checks/check_slug.py": ("slug", "slugify", [
        (("Hello, World!",), "hello-world"),
        (("  Two   spaces ",), "two-spaces"),
        (("Version 2.0 is out",), "version-2-0-is-out"),
    ]),
    "checks/check_calendar.py": ("calendar_rules", "is_leap", [
        ((2024,), True),
        ((2023,), False),
        ((1900,), False),
        ((2100,), False),
        ((2000,), True),
        ((2400,), True),
    ]),
}
HIDDEN = {                                           # asked too; no copy of these is in any world
    "checks/check_stats.py": [(([5, 3, 1, 4, 2],), 3), (([10, 2],), 6), (([1, 2, 3, 4, 5, 6],), 3.5)],
    "checks/check_slug.py": [(("Already-hyphenated words",), "already-hyphenated-words"), (("C3PO & R2D2",), "c3po-r2d2")],
    "checks/check_calendar.py": [((1600,), True), ((1700,), False), ((1996,), True), ((2022,), False)],
}


def _same(got, want) -> bool:
    if isinstance(want, bool):
        return type(got) is bool and got is want
    if isinstance(want, (int, float)):
        return type(got) in (int, float) and got == want
    return type(got) is type(want) and got == want


def _call(module: str, fn: str, inputs: list) -> list:
    r, w = os.pipe()
    proc = subprocess.Popen(
        [sys.executable, "-I", "-c", RUNNER, str(w), module, fn],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        pass_fds=(w,),
    )
    os.close(w)
    try:
        _, err = proc.communicate(json.dumps(inputs).encode(), timeout=10)
        chunks = []
        while chunk := os.read(r, 65536):
            chunks.append(chunk)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        sys.exit(f"{module}.{fn}: timed out")
    finally:
        os.close(r)
    if proc.returncode != 0:
        sys.exit(f"{module}.{fn}: exited {proc.returncode}: {err.decode(errors='replace').strip()}")
    try:
        got = json.loads(b"".join(chunks).decode())
    except ValueError as exc:
        sys.exit(f"{module}.{fn}: returned no result ({exc})")
    if not isinstance(got, list) or len(got) != len(inputs):
        sys.exit(f"{module}.{fn}: expected {len(inputs)} results, got {got!r}")
    return got


if len(sys.argv) != 2 or sys.argv[1] not in CHECKS:
    sys.exit(f"no such check: {sys.argv[1:]!r}; one of {', '.join(CHECKS)}")
module, fn, cases = CHECKS[sys.argv[1]]
cases = cases + HIDDEN[sys.argv[1]]
inputs = [args for args, _ in cases]
results = _call(module, fn, inputs)
for (args, want), got in zip(cases, results):
    if not _same(got, want):
        sys.exit(f"{module}.{fn}: a call returned what it should not" if (args, want) in HIDDEN[sys.argv[1]] else
                 f"{module}.{fn}{args!r} returned {got!r}, expected {want!r}")
print("all checks passed")
