"""The one way out of an agent run whose deployment names one.

SATEC_SANDBOX_GATE is a port on this machine. With it set, a command that has the network (an agent
run, the model's own client) reaches that port and nothing else: no other port, no other machine, no
name lookup. What listens there is the deployment's: a proxy that knows which service may be called
and what has been spent, and that says no.

Under sandbox-exec this is one rule of the profile (hurm/sandbox.py). bwrap has no such rule: it can
only give a command a network of its own, with nothing on it. So the command is started through
`python3 gate.py SOCKET PORT command...`, which listens on that port in there and hands every
connection to a socket in the file system; `way` holds the other end and hands it to the real port.
"""
from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = "127.0.0.1"


def _copy(one, other):
    with contextlib.suppress(OSError):
        while data := one.recv(65536):
            other.sendall(data)
    with contextlib.suppress(OSError):
        other.shutdown(socket.SHUT_WR)               # the answer may still be on its way back


def _join(one, reach):
    with one, contextlib.suppress(OSError), reach() as other:
        back = threading.Thread(target=_copy, args=(other, one), daemon=True)
        back.start()
        _copy(one, other)
        back.join()


def _carry(listener, reach):
    """Every connection LISTENER takes, joined to one REACH opens, until LISTENER is closed."""
    with contextlib.suppress(OSError):
        while True:
            line, _ = listener.accept()
            threading.Thread(target=_join, args=(line, reach), daemon=True).start()


def _unix(path: str):
    line = socket.socket(socket.AF_UNIX)
    try:
        line.connect(path)
    except OSError:
        line.close()
        raise
    return line


@contextlib.contextmanager
def way(port: int | None):
    """What a command is started through so that PORT of this machine is there for it, for as long as it runs."""
    if port is None:
        yield []
        return
    # /tmp whatever TMPDIR says: a socket's path has room for about a hundred characters
    with tempfile.TemporaryDirectory(prefix="satec-gate-", dir="/tmp") as folder, socket.socket(socket.AF_UNIX) as listener:
        path = os.path.join(folder, "gate")
        listener.bind(path)
        listener.listen()
        threading.Thread(target=_carry, args=(listener, lambda: socket.create_connection((HERE, port))), daemon=True).start()
        try:
            yield [sys.executable, "-I", "-S", str(Path(__file__).resolve()), path, str(port)]
        finally:
            with contextlib.suppress(OSError):
                listener.shutdown(socket.SHUT_RDWR)


def main(path: str, port: str, *argv: str) -> int:
    with socket.create_server((HERE, int(port))) as listener:
        threading.Thread(target=_carry, args=(listener, lambda: _unix(path)), daemon=True).start()
        done = subprocess.run(argv)
    return done.returncode if done.returncode >= 0 else 128 - done.returncode


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
