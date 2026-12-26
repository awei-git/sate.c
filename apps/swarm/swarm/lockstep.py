"""A streamed run: the engine, and a generator the caller draws events from.

Upstream's streamed run is a generator: it stands still between two events, runs what the caller
gave it (the client, the instructions, the functions) on the thread that asked for the next event,
and never goes on when nobody asks. An engine run is a call that returns an Output. So the engine
runs on a thread of its own, and only one of the two threads runs at a time: the engine hands
over each event, and each piece of the caller's code, and waits.
"""
import threading
from contextvars import copy_context
from queue import SimpleQueue

from .engine import FRAME


class Closed(BaseException):
    """The caller closed the generator. No `except Exception` on the way may keep the run going."""


class Lockstep:
    def __init__(self):
        self.asks, self.answers, self.closed = SimpleQueue(), SimpleQueue(), False

    # -- the engine's side

    def do(self, fn):
        """FN(), on the caller's thread. What it spends is spent under the work that asks."""
        return self._ask("do", (fn, FRAME.get()))

    def emit(self, event):
        """One event for the caller. Returns when the caller asks for the next one."""
        self._ask("event", event)

    def _ask(self, kind, what):
        if not self.closed:
            self.asks.put((kind, what))
            kind, what = self.answers.get()
            if kind == "done":
                return what
            if kind == "raised":
                raise what
            self.closed = True
        raise Closed()

    def _work(self, work):
        try:
            ended = ("done", work())
        except BaseException as failure:
            ended = ("raised", failure)
        self.asks.put(ended)

    # -- the caller's side

    def events(self, work):
        """What WORK emits, as a generator, which returns what WORK returns."""
        thread = threading.Thread(target=copy_context().run, args=(self._work, work), daemon=True, name="swarm-run")
        thread.start()
        try:
            while True:
                kind, what = self.asks.get()
                if kind == "done":
                    return what
                if kind == "raised":
                    raise what
                if kind == "event":
                    yield what
                    self.answers.put(("done", None))
                else:
                    self.answers.put(self._done(*what))
        finally:                                     # over, or closed half way: the engine's thread never outlives it
            self.answers.put(("closed", None))
            thread.join()

    @staticmethod
    def _done(fn, frame):
        token = FRAME.set(frame)
        try:
            return "done", fn()
        except BaseException as failure:
            return "raised", failure
        finally:
            FRAME.reset(token)
