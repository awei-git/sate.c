"""R · Runtime: the budget ledger.

One warning line and one hard cap per dimension, read from `budget` in runtime.yaml; what an
assignment is given, taken out before it is sent and held until its work ends; and the frames
every charge is written to, from where it happens up to the task. Runtime (hurm/runtime.py) owns
one ledger per system and charges it; this file is the ledger.
"""
from __future__ import annotations

import contextvars
import threading

from records import Blocked, HardCap, HumanStop, Stop

CARRIED = ("money_usd", "model_calls")
COUNTED = ("attempts", "model_calls")         # counted in whole steps: a piece of work takes at least one of each
ROUNDING = 1e-9                               # sums of money are sums of floats      # what a system spends, whoever called it has spent too
FRAME = contextvars.ContextVar("satec-frame", default=None)    # the work the current thread is spending for
BUDGET_LOCK = threading.RLock()             # one for every ledger: a charge is written to several, bottom up


class Frame:
    """One piece of work, and what was spent for it. Three things are frames: a task a system was
    handed (TASK is the number of that task on its ledger), an assignment an agent made (LIMITS is
    what it was given, taken out of what its sender had left before it was sent), and a regression
    case run in a copy (CARRIED says whether what the copy spends is spent here too).

    A frame is entered by the thread that does the work, and every charge made under it is written
    to it and to every frame around it. So an expense is written once, where it happens, and is on
    every ledger above at that moment: there is nothing to settle when the work comes back, and
    nothing is lost when it comes back late or never.

    An assignment is open while its sender waits, abandoned once the sender stopped waiting,
    returned when its work ended, and closed when nothing handed out below it, on any ledger, is
    still out. What it was given is held until it is closed."""

    def __init__(self, budget, limits: dict, where: str, task: int | None = None, carried: bool = True):
        self.budget, self.limits, self.where, self.task, self.carried = budget, dict(limits), where, task, carried
        self.spent, self.parent, self.state, self.epoch = {}, FRAME.get(), "open", budget.epoch
        self.under, self._token = 0, None            # under: assignments handed out below this one that have not ended

    def __enter__(self):
        self._token = FRAME.set(self)
        return self

    def __exit__(self, *exc):
        FRAME.reset(self._token)


def _release(frame: Frame):
    """FRAME's work ended. With nothing still out below it, it is closed: what it held is free, and
    every piece of work it was part of has one fewer out below it, which may close that one too."""
    if frame.state != "returned" or frame.under:
        return
    frame.state = "closed"
    if frame in frame.budget.out:
        frame.budget.out.remove(frame)
    above = frame.parent
    while above is not None:
        above.under -= 1
        _release(above)
        above = above.parent


class Budget:
    """One warning line and one hard cap per dimension. Crossing the warning line asks the human
    once and the run goes on; at the hard cap the answer is looked for once more, and without one
    Runtime stops. Nothing but a human's answer moves a cap up.

    An assignment is given its budget before it is sent (`allot`): the amount is taken out of what
    the sender has left, and an assignment that what is left does not cover is not sent. What the
    receiver then spends is written to this ledger as it is spent, whether the receiver is an agent
    on this ledger or a child system with a ledger of its own. If the sender stops waiting, the
    amount stays held until the work really ends, and the next thing that work spends is written
    down and stops it. What is held is held against everyone else: neither a new assignment nor
    the sender's own spending gets at it.

    One thing no ledger can do: a call's price is known when the call is over. The call that
    crosses a line is written down and is the last one; it is not prevented."""

    def __init__(self, lines: list, human, name: str = "system", log=None):
        self.base = {b["dimension"]: {"warning": b["warning"], "hard_cap": b["hard_cap"]} for b in lines}
        self.human, self.name, self.log = human, name, log or (lambda kind, entry: None)
        self.epoch, self.out = 0, []                  # out: the assignments given a budget and not ended yet
        self.reset()

    def reset(self, limits: dict | None = None, spent: dict | None = None) -> Frame:
        """A new top-level task. Its lines start from the package's own, whatever the task before
        was allowed or widened to. LIMITS is what its assignment allows: a cap can come down, never
        up. SPENT is what the task had used before it was cut off, where that still counts: it is on
        the ledger from the start, and the next charge is held to it. Returns the task's frame; work
        of an earlier task that is still running no longer spends on this ledger."""
        with BUDGET_LOCK:
            self.epoch += 1
            self.out = []                             # what an earlier task still has out holds nothing of this one
            self.lines = {d: dict(line) for d, line in self.base.items()}
            self.spent = {d: float((spent or {}).get(d, 0.0)) for d in self.lines}
            self.warned, self.events = {}, []
            for dimension, most in (limits or {}).items():
                if dimension in self.lines and most < self.lines[dimension]["hard_cap"]:
                    self.lines[dimension] = {"warning": min(self.lines[dimension]["warning"], most), "hard_cap": most}
            return Frame(self, {}, f"{self.name}, task {self.epoch}", task=self.epoch)

    def charge(self, dimension: str, amount: float, where: str):
        """Write AMOUNT down, on this ledger and on every one above it, and then stop the work if a
        line was crossed anywhere. Written first, checked second: what was spent was spent."""
        with BUDGET_LOCK:
            stops = []
            self._record(FRAME.get(), dimension, amount, where, stops)
        if stops:
            raise stops[0]

    def _record(self, frame, dimension: str, amount: float, where: str, stops: list):
        stale, around = False, []
        while frame is not None and frame.budget is self:
            frame.spent[dimension] = frame.spent.get(dimension, 0.0) + amount
            if frame.task is not None:               # the task this work belongs to, on this ledger
                stale, frame = frame.task != self.epoch, frame.parent
                break
            around.append(frame)
            if frame.state == "abandoned":
                self.log("late", {"assignment": frame.where, "dimension": dimension, "amount": amount, "at": where})
                stops.append(Stop(f"{frame.where}: the sender stopped waiting at its timeout; what was spent since "
                                  "is written down, and the work ends here"))
            frame = frame.parent
        if stale:                                    # a later task has this ledger now
            self.log("late", {"task": "an earlier one", "dimension": dimension, "amount": amount, "at": where})
            stops.append(Stop(f"{where}: the task this work belonged to is over"))
        else:
            held = self._held(dimension, around)
            for given in around:                     # what an assignment was given, less what it has handed on
                if dimension in given.limits and given.state != "closed" and \
                        given.spent[dimension] + held(given) > given.limits[dimension] + ROUNDING:
                    stops.append(HardCap(f"{dimension}: the {given.limits[dimension]:g} given to {given.where} "
                                         f"is spent, at {where}"))
            if dimension in self.lines:
                self.spent[dimension] += amount
                try:
                    self._lines(dimension, where, held(None))
                except Stop as stop:
                    stops.append(stop)
        if frame is not None and frame.budget is not self and frame.carried and dimension in CARRIED:
            frame.budget._record(frame, dimension, amount, f"{self.name}: {where}", stops)

    def _lines(self, dimension: str, where: str, held: float = 0.0):
        """HELD is what assignments still out are holding of this line: it is not there to spend."""
        line, spent = self.lines[dimension], self.spent[dimension]
        if spent > line["warning"] and dimension not in self.warned:
            self.events.append({"line": dimension, "event": "warning", "spent": spent, "at": where})
            d = self.human.ask("budget_widen", {"dimension": dimension, "spent": spent, "at": where,
                                                "warning": line["warning"], "hard_cap": line["hard_cap"]}, wait=False)
            self.warned[dimension] = d.question
            self._decided(dimension, d)
        if spent + held > line["hard_cap"] + ROUNDING:
            self._decided(dimension, self.human.answered(self.warned.get(dimension)))    # an answer that came since
            if spent > line["hard_cap"] + ROUNDING:
                self.events.append({"line": dimension, "event": "hard_cap", "spent": spent, "at": where})
                self._ask_past_the_cap(dimension, where)
            if spent > line["hard_cap"] + ROUNDING:      # no answer already put moved the cap past it
                raise HardCap(f"{dimension} hard cap {line['hard_cap']:g} crossed at {where}")
            if spent + held > line["hard_cap"] + ROUNDING:
                self.events.append({"line": dimension, "event": "hard_cap", "spent": spent, "held": held, "at": where})
                raise HardCap(f"{dimension}: {spent:g} is spent and {held:g} of the hard cap {line['hard_cap']:g} is "
                              f"held by assignments that have not ended, at {where}")

    def check(self, where: str):
        """Stop here if a line stands past its hard cap. For what was written to this ledger while
        the work was somewhere else: a regression case run in a copy."""
        with BUDGET_LOCK:
            for budget, around in self._ledgers():
                for dimension in budget.lines if budget is self else [d for d in CARRIED if d in budget.lines]:
                    held = budget._held(dimension, around)
                    for given in around:             # what an assignment was given is a line too
                        if dimension in given.limits and given.state != "closed" and \
                                given.spent.get(dimension, 0.0) + held(given) > given.limits[dimension] + ROUNDING:
                            raise HardCap(f"{dimension}: the {given.limits[dimension]:g} given to {given.where} "
                                          f"is spent, at {where}")
                    budget._lines(dimension, where, held(None))

    def _ledgers(self) -> list:
        """(ledger, the assignments around the caller on it): this ledger, then every ledger above
        that what is spent here is also written to."""
        found, frame, budget = [], FRAME.get(), self
        if frame is not None and frame.budget is not self:           # the caller stands on another ledger:
            return [(self, [])]                                      # this one is looked at by itself
        while True:
            around = []
            while frame is not None and frame.budget is budget and frame.task is None:
                around.append(frame)
                frame = frame.parent
            found.append((budget, around))
            if frame is not None and frame.budget is budget:         # the task this work belongs to here
                frame = frame.parent
            if frame is None or frame.budget is budget or not frame.carried:
                return found
            budget = frame.budget

    def room(self, dimension: str) -> float:
        """What can still be spent on DIMENSION here and on every ledger above that it is written to."""
        with BUDGET_LOCK:
            rooms = []
            for budget, around in self._ledgers():
                if budget is not self and dimension not in CARRIED:
                    break
                held = budget._held(dimension, around)
                rooms += [g.limits[dimension] - g.spent.get(dimension, 0.0) - held(g) for g in around
                          if dimension in g.limits and g.state != "closed"]
                if dimension in budget.lines:
                    rooms.append(budget.lines[dimension]["hard_cap"] - budget.spent[dimension] - held(None))
            return min(rooms) if rooms else float("inf")

    def covered(self, dimension: str, where: str):
        """HardCap unless something of DIMENSION is left to spend: what is about to be started
        costs, and it is not started with nothing to pay for it."""
        with BUDGET_LOCK:
            if self.room(dimension) <= ROUNDING and dimension in self.lines:      # an answer that came since
                self._decided(dimension, self.human.answered(self.warned.get(dimension)))
            if self.room(dimension) <= ROUNDING and dimension in self.lines and self.left(dimension) <= ROUNDING:
                self._ask_past_the_cap(dimension, where)     # this ledger's own line: an answer already put is used
            if self.room(dimension) <= ROUNDING:
                self.events.append({"line": dimension, "event": "hard_cap", "spent": self.spent.get(dimension),
                                    "at": where, "not_made": True})
                raise HardCap(f"{dimension}: nothing is left to spend at {where}; the call is not made")

    def _ask_past_the_cap(self, dimension: str, where: str):
        """The work stops at the hard cap, frozen, and only a human moves the cap: a question to
        widen it is open. The one the warning put, while nobody has answered it; otherwise a new one."""
        if self.warned.get(dimension):
            return
        line = self.lines[dimension]
        d = self.human.ask("budget_widen", {"dimension": dimension, "spent": self.spent[dimension], "at": where,
                                            "warning": line["warning"], "hard_cap": line["hard_cap"],
                                            "stopped": True}, wait=False)
        self.warned[dimension] = d.question
        if d.how == "answered":                       # an answer was there already: it is used, not dropped
            self._decided(dimension, d)

    def _decided(self, dimension: str, d):
        if d is None:
            return
        if d.how == "answered" and d.choice != "widen":     # answered: the next question at this line is a new one
            self.warned[dimension] = ""
        if d.choice == "stop":
            raise HumanStop(f"{d.by} stopped the run at the {dimension} line")
        if d.choice == "widen":
            to = (d.modified or {}).get("hard_cap")
            if not isinstance(to, (int, float)) or isinstance(to, bool) or to <= self.lines[dimension]["hard_cap"]:
                raise HumanStop(f"{d.by} answered widen at the {dimension} line with no higher hard_cap ({to!r})")
            self.lines[dimension]["hard_cap"] = to
            self.warned[dimension] = ""               # that answer is used
            self.events.append({"line": dimension, "event": "widened", "to": d.modified["hard_cap"], "by": d.by})

    # -- an assignment's budget: taken out before it is sent, held until the work ends

    def allot(self, limits: dict, where: str, counted: tuple = COUNTED) -> Frame:
        """The frame of one assignment that may spend LIMITS. Blocked when what the sender has left
        does not cover it: the assignment is not sent. COUNTED are the lines the work will take at
        least one of from this ledger: for a child system, which counts its own attempts, not those."""
        with BUDGET_LOCK:
            for dimension in counted:                # any work takes one of each, whatever the tool names
                if dimension in self.lines and self.left(dimension) < 1:
                    raise Blocked(f"{where}: no {dimension} left here, and any work takes one; not sent")
                if limits.get(dimension, 1) < 1:
                    raise Blocked(f"{where}: it would be given {limits[dimension]:g} {dimension}, and any work "
                                  "takes one; not sent")
            for dimension, most in limits.items():
                left = self.left(dimension)
                if most > left + ROUNDING:           # 0.30 less 0.10 is a hair under 0.20, and covers 0.20
                    raise Blocked(f"{where}: it would be given {most:g} {dimension} and {max(left, 0.0):g} is left; "
                                  "not sent")
            frame = Frame(self, limits, where)
            above = frame.parent
            while above is not None:                 # every piece of work it is part of has one more out below it
                above.under += 1
                above = above.parent
            self.out.append(frame)
            return frame

    def abandon(self, frame: Frame):
        """The sender stopped waiting. What the assignment was given stays held until it ends."""
        with BUDGET_LOCK:
            if frame.state == "open":
                frame.state = "abandoned"

    def close(self, frame: Frame) -> bool:
        """The work ended. What it did not spend is free again once nothing handed out below it is
        still out. True if it ended after its sender had stopped waiting."""
        with BUDGET_LOCK:
            if frame.state not in ("open", "abandoned"):
                return False
            late, frame.state = frame.state == "abandoned", "returned"
            _release(frame)
            return late

    def _holder(self, frame: Frame, dimension: str):
        """The nearest assignment around FRAME on this ledger that still holds DIMENSION; None: the
        ledger itself."""
        above = frame.parent
        while above is not None and above.budget is self and above.task is None:
            if dimension in above.limits and above.state != "closed":
                return above
            above = above.parent
        return None

    def _held(self, dimension: str, around: list):
        """held(BY): what the assignments still out hold of DIMENSION directly under BY (None: under
        the ledger), leaving out the ones AROUND whoever is asking: those are what it spends from."""
        out = [f for f in self.out if f.epoch == self.epoch and f not in around and dimension in f.limits]

        def held(by):
            return sum(max(f.limits[dimension] - f.spent.get(dimension, 0.0), 0.0) for f in out
                       if self._holder(f, dimension) is by)
        return held

    def _around(self) -> list:
        """The assignments on this ledger the caller is working for, innermost first."""
        around, f = [], FRAME.get()
        while f is not None and f.budget is self and f.task is None:
            around.append(f)
            f = f.parent
        return around

    def left(self, dimension: str) -> float:
        """What can still be spent on DIMENSION from where the caller stands: under the hard cap
        and under every assignment it works for, less what assignments still out are holding."""
        with BUDGET_LOCK:
            around = self._around()
            held = self._held(dimension, around)
            rooms = [g.limits[dimension] - g.spent.get(dimension, 0.0) - held(g) for g in around
                     if dimension in g.limits and g.state != "closed"]
            if dimension in self.lines:
                rooms.append(self.lines[dimension]["hard_cap"] - self.spent[dimension] - held(None))
            return min(rooms) if rooms else float("inf")

    def snapshot(self) -> dict:
        with BUDGET_LOCK:
            return {d: {"spent": round(self.spent[d], 6), **self.lines[d]} for d in self.lines}
