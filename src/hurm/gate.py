"""The one way out of an agent run whose deployment names one.

SATEC_SANDBOX_GATE is a port on this machine. With it set, a command that has the network (an agent
run, the model's own client) reaches that port and nothing else: no other port, no other machine, no
name lookup. What listens there is the deployment's: a proxy that knows which service may be called
and what has been spent, and that says no.

Under sandbox-exec this is one rule of the profile (hurm/sandbox.py). bwrap has no such rule: it can
only give a command a network of its own, with nothing on it. So the command is started through
`python3 gate.py FD PORT command...`, which listens on that port in there and hands every connection
it takes, itself, up the socket FD; `way` holds the other end and joins it to the real port. FD is
inherited and the command does not get it: there is no name another command could reach it by.
"""
from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

HERE = "127.0.0.1"
CONNECT_S = 5


class _Lines:
    """Every connection open or being opened, so that none outlives the command it was opened for (one still being
    opened when it ends may last CONNECT_S more, and carries nothing)."""

    def __init__(self):
        self.lock, self.open, self.over = threading.Lock(), set(), False

    @contextlib.contextmanager
    def held(self, line):
        with line:
            with self.lock:
                if self.over:
                    raise OSError("the command has ended")
                self.open.add(line)
            try:
                yield line
            finally:
                with self.lock:
                    self.open.discard(line)

    def end(self):
        with self.lock:
            self.over = True
            for line in self.open:
                with contextlib.suppress(OSError):
                    line.shutdown(socket.SHUT_RDWR)


def _copy(one, other):
    with contextlib.suppress(OSError):
        while data := one.recv(65536):
            other.sendall(data)
    with contextlib.suppress(OSError):
        other.shutdown(socket.SHUT_WR)               # the answer may still be on its way back


def _join(one, port: int, lines: _Lines):
    with contextlib.suppress(OSError), lines.held(one), lines.held(socket.socket()) as other:
        other.settimeout(CONNECT_S)                  # a port that takes no connection does not hold this one for good
        other.connect((HERE, port))
        other.settimeout(None)
        if lines.over:                               # it ended while this was being opened, and nobody closed it then
            return
        back = threading.Thread(target=_copy, args=(other, one), daemon=True)
        back.start()
        _copy(one, other)
        back.join()


def _take(up, port: int, lines: _Lines):
    """Every connection that comes up UP, joined to one to PORT, until UP is closed and the last of them is over."""
    joined = []
    with contextlib.suppress(OSError):
        while True:
            said, handed, _, _ = socket.recv_fds(up, 1, 1)
            if not said:
                break
            for fd in handed:
                try:
                    line = socket.socket(fileno=fd)
                except OSError:                      # not a connection: nothing to join
                    os.close(fd)
                    continue
                joined = [t for t in joined if t.is_alive()] + [threading.Thread(target=_join, args=(line, port, lines), daemon=True)]
                try:
                    joined[-1].start()
                except RuntimeError:                 # the machine has no thread left: this one is refused, the next may not be
                    joined.pop()
                    line.close()
    for one in joined:
        one.join(CONNECT_S + 1)


@contextlib.contextmanager
def way(port: int | None):
    """What a command is started through so that PORT of this machine is there for it, for as long as it runs, and the
    file descriptors it has to be started with."""
    if port is None:
        yield [], ()
        return
    up, down = socket.socketpair()
    lines = _Lines()
    with up, down:
        taker = threading.Thread(target=_take, args=(up, port, lines), daemon=True)
        taker.start()
        try:
            yield [sys.executable, "-I", "-S", str(Path(__file__).resolve()), str(down.fileno()), str(port)], (down.fileno(),)
        finally:
            with contextlib.suppress(OSError):
                up.shutdown(socket.SHUT_RDWR)
            lines.end()
            taker.join()


def _hand(listener, down):
    with contextlib.suppress(OSError):
        while True:
            line, _ = listener.accept()
            with line:
                socket.send_fds(down, [b"."], [line.fileno()])


def main(fd: str, port: str, *argv: str) -> int:
    with socket.socket(fileno=int(fd)) as down, socket.create_server((HERE, int(port))) as listener:
        threading.Thread(target=_hand, args=(listener, down), daemon=True).start()
        done = subprocess.run(argv)                  # it inherits none of these
    return done.returncode if done.returncode >= 0 else 128 - done.returncode


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
