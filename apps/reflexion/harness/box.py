"""One run of generated code in a process of its own.

Upstream runs it inside the program that judges it, on a thread it cannot end, in one namespace for all items.
Here `Boxed` starts this file as a child for each run: upstream's own executor in a fresh interpreter, held by
the engine's sandbox (`hurm/sandbox.py`) to a scratch folder, without the network. The child is killed with
everything it started when its time is up. What it says counts only behind a token it was handed.

The code shares the child with upstream's executor, so code that sets out to can still pass a test it is
being run on. It cannot reach the next run, the log, or the program.
"""
import json
import os
import secrets
import sys
import tempfile
import types
from pathlib import Path

ENDED = "the code ended its process"


class Boxed:
    def __init__(self, exe, launch):
        if type(exe).__name__ != "PyExecutor":
            from harness.guard import Held
            raise Held(f"box: {type(exe).__name__} runs no Python here, and the box holds nothing else")
        self.launch, self.home = launch, Path(sys.modules[type(exe).__module__].__file__).resolve().parents[1]

    def execute(self, func, tests, timeout=5):
        done, why = self._run("execute", [func, tests, timeout], 2 * timeout * len(tests))
        if done is None:
            return False, "Tested passed:\n\nTests failed:" + "".join(f"\n{test} # output: {why}" for test in tests), (False,) * len(tests)
        passed, feedback, state = done
        return passed, feedback, tuple(state)

    def evaluate(self, name, func, test, timeout=5):
        return self._run("evaluate", [name, func, test, timeout], timeout)[0] is True

    def _run(self, call, args, seconds):
        from hurm.sandbox import Limits
        from records import Timeout
        token = secrets.token_hex(16)
        with tempfile.TemporaryDirectory(prefix="box-") as scratch:
            scratch = os.path.realpath(scratch)
            job = json.dumps({"home": str(self.home), "call": call, "args": args, "token": token})
            try:
                out, problem = self.launch([sys.executable, "-I", "-B", str(Path(__file__).resolve())], scratch, seconds + 10,
                                     {"PATH": "/usr/bin:/bin", "HOME": scratch, "TMPDIR": scratch, "PYTHONHASHSEED": "0", "LANG": "en_US.UTF-8"},
                                     Limits(write=(scratch,), show=(str(self.home / "executors"), str(Path(__file__).resolve().parent)), confined=True), job)
            except Timeout:
                return None, "TIMEOUT"
        said = [line[len(token):] for line in out.splitlines() if line.startswith(token)]
        if not said:                                 # no word on the code at all: not a test that failed
            raise RuntimeError(f"the box did not start: {problem}")
        return (json.loads(said[1]), "") if len(said) > 1 else (None, ENDED)


def main():
    job = json.loads(sys.stdin.read())
    out = os.dup(1)
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)     # what the code prints is not an answer
    package = sys.modules["executors"] = types.ModuleType("executors")      # its folder is all of upstream's it may read
    package.__path__ = [str(Path(job["home"], "executors"))]
    from executors.py_executor import PyExecutor
    # Upstream puts this before code it runs on its own tests and not before code it runs on the hidden one. There
    # it is mostly in the namespace already, left by an item before; here there is none before
    exec("from typing import *", sys.modules[PyExecutor.__module__].__dict__)
    os.write(out, f"{job['token']}\n".encode())      # from here on it is the code's doing if nothing more comes
    done = getattr(PyExecutor(), job["call"])(*job["args"])
    os.write(out, f"\n{job['token']}{json.dumps(done)}\n".encode())
    os._exit(0)                                      # a thread that never ends ends here


if __name__ == "__main__":
    main()
