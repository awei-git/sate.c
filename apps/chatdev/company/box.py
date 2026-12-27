"""The company's program, started for a test without a shell, and in a box if the guard asks for one.

`run` starts it, waits as long as upstream does, and kills it with its whole group. `boxed` does that inside the
engine's sandbox (`hurm/sandbox.py`): this file is started as a child in a copy of the program's folder, with no
network, no key in its environment, and nothing to write but that copy, which is thrown away.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

SECONDS = 3


def run(argv: list, folder: str) -> tuple:
    """(exit code, or None if it was still running; its error output)."""
    with tempfile.TemporaryFile() as said:           # a file, so that a program that says much does not wait for a reader
        process = subprocess.Popen(argv, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=said, start_new_session=True)
        try:
            code = process.wait(SECONDS)
        except subprocess.TimeoutExpired:
            code = None
        try:
            os.killpg(process.pid, signal.SIGKILL)   # and what it left running
        except (ProcessLookupError, PermissionError):
            pass
        process.wait()
        process.stdin.close()
        said.seek(0)
        text = said.read().decode("utf-8", "replace")
    for name in {folder, os.path.realpath(folder)}:
        text = text.replace(name + "/", "")
    return code, text


def boxed(folder: str, launch) -> tuple:
    """LAUNCH is the engine's `Runtime.launch`."""
    from hurm.sandbox import Limits
    with tempfile.TemporaryDirectory(prefix="box-") as scratch:
        scratch = os.path.realpath(scratch)
        copy, here = os.path.join(scratch, "program"), Path(__file__).resolve()
        shutil.copytree(folder, copy)
        out, problem = launch([sys.executable, "-I", "-B", str(here), copy], copy, SECONDS + 10,
                              {"PATH": "/usr/bin:/bin", "HOME": scratch, "TMPDIR": scratch, "LANG": "en_US.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"},
                              Limits(write=(scratch,), show=(str(here.parent),), confined=True))
    if problem:                                      # no word on the program at all: not a test that failed
        raise RuntimeError(f"the box did not start: {problem}")
    code, said = json.loads(out)
    return code, said


if __name__ == "__main__":
    print(json.dumps(run([sys.executable, "-B", "main.py"], sys.argv[1])))
