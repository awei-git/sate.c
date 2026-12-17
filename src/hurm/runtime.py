"""R · Runtime: inference and execution, scheduling and budgets, recovery and controls.

Reads `runtime.yaml` of a project package, and its regression set, `cases.yaml`:

    models:
      - {id: small, provider: claude-cli, model: claude-haiku-5-5, version: "5.5",
         family: claude, effort: low, timeout_s: 120}
    budget:
      - {dimension: money_usd, warning: 0.5, hard_cap: 1.0}
      - ...
    regression: {select: 5}
    claim_window_s: 300

What Runtime owns: the model calls, the timeout on every external call, the budget ledger (a
warning line and a hard cap per dimension; only a human widens), the claims an agent's status
rests on, the probe records, and the regression set, which it selects and runs itself.

A case runs live, on the models the package names, or on recorded replies. Recorded replies are
not part of a package: whoever runs the cases offline hands them in, by case id.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from hurm import sandbox
from records import (LOCK, Blocked, HardCap, HumanStop, ModelFailed, PackageError, Stop, Timeout, case_id_problem,
                     write_atomic)

DIMENSIONS = ("money_usd", "model_calls", "attempts", "tool_calls", "delegations")
REQUIRED = ("money_usd", "model_calls", "attempts")
PROVIDERS = ("claude-cli",)


CARRIED = ("money_usd", "model_calls")
COUNTED = ("attempts", "model_calls")         # counted in whole steps: a piece of work takes at least one of each
UNHELD = []                                   # whether this process has said that nothing holds its commands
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

    def reset(self, limits: dict | None = None) -> Frame:
        """A new top-level task. Its lines start from the package's own, whatever the task before
        was allowed or widened to. LIMITS is what its assignment allows: a cap can come down, never
        up. Returns the task's frame; work of an earlier task that is still running no longer
        spends on this ledger."""
        with BUDGET_LOCK:
            self.epoch += 1
            self.out = []                             # what an earlier task still has out holds nothing of this one
            self.lines = {d: dict(line) for d, line in self.base.items()}
            self.spent, self.warned, self.events = {d: 0.0 for d in self.lines}, {}, []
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
            if self.room(dimension) <= ROUNDING:
                self.events.append({"line": dimension, "event": "hard_cap", "spent": self.spent.get(dimension),
                                    "at": where, "not_made": True})
                raise HardCap(f"{dimension}: nothing is left to spend at {where}; the call is not made")

    def _decided(self, dimension: str, d):
        if d is None:
            return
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


class Runtime:
    def __init__(self, spec: dict, cases: list, state_dir, human, replies=None, clock=time.time, name="system",
                 world=None, recorded=None):
        self.spec, self.package_cases, self.human, self.clock, self.name = spec, cases, human, clock, name
        self.world = Path(world) if world else None        # copied for every case
        self.recorded = recorded or {}                     # case id -> recorded replies, for offline runs
        self.models = {m["id"]: m for m in spec["models"]}
        self.replies = replies              # None: the model named in the package answers
        if self.world and self.world.resolve() == sandbox.state_root(Path(state_dir)).resolve():
            raise PackageError(f"{name}: the state directory and the world are one folder ({state_dir}); the state "
                               "is what no task may read or change, so it is kept somewhere else")
        self.dir = Path(state_dir) / "runtime"
        self.runs = Path(state_dir) / "runs"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.runs.mkdir(parents=True, exist_ok=True)
        self.budget = Budget(spec["budget"], human, name, self.log)
        self.window_s = spec["claim_window_s"]
        self.rebuild = None                 # set by the build file: a fresh copy of this system for one case
        self.package_dirs = ()              # set by the build file: the folders the packages of the whole tree
                                            # of systems this one is part of were read from
        self.places = None                  # set for a copy built to run one case: where those lie in its world
        self.states = ()                    # and the state of the system it is a copy of, which it may not read
        self.entry = None                   # set by the system: the agent at its door

    # -- ids

    def _next(self, counter: str) -> int:
        path = self.dir / "counters.json"
        with LOCK:
            counters = json.loads(path.read_text()) if path.exists() else {}
            counters[counter] = counters.get(counter, 0) + 1
            write_atomic(path, json.dumps(counters))
            return counters[counter]

    def new_run_id(self, agent: str) -> str:
        return f"{agent}-{self._next('run'):04d}"

    def new_task_id(self) -> str:
        return f"{self.name}.t{self._next('task'):04d}"

    # -- append-only records Runtime keeps: receipts, tool calls, disagreements

    def log(self, kind: str, entry: dict):
        with LOCK, (self.dir / f"{kind}.jsonl").open("a") as f:
            f.write(json.dumps({"at": self.clock(), **entry}, ensure_ascii=False, default=str) + "\n")

    def logged(self, kind: str) -> list:
        """Every entry written down. A last line cut off by a crash is not an entry and is left out."""
        path = self.dir / f"{kind}.jsonl"
        lines = path.read_text().split("\n") if path.exists() else []
        entries = [json.loads(line) for line in lines[:-1] if line]
        if lines and lines[-1]:                  # no newline after it: the write did not finish
            try:
                entries.append(json.loads(lines[-1]))
            except ValueError:
                pass
        return entries

    # -- errors: every failure is written down, and stays open until a change that fixes it is adopted

    def record_error(self, entry: dict) -> dict:
        error = {"id": f"e{self._next('error'):04d}", **entry}
        self.log("errors", error)
        return error

    def record_fix(self, error_id: str, entry: dict):
        """One try at fixing ERROR_ID, adopted or not."""
        self.log("fixes", {"error": error_id, **entry})

    def open_errors(self) -> list:
        """Errors no adopted fix has closed, nor a human: a closed issue, or the same error done with."""
        fixes = self.logged("fixes")
        done = {f["error"] for f in fixes if f.get("adopted") or f.get("closed")}
        done |= {f["error"] for f in fixes if f.get("same_as") in done}
        return [e for e in self.logged("errors") if e["id"] not in done]

    def waiting(self, error_id: str) -> str | None:
        """The pull request or issue a try at fixing ERROR_ID opened and no answer has settled yet."""
        fixes = [f for f in self.logged("fixes") if f["error"] == error_id]
        settled = {f.get("settles") for f in fixes}
        asked = [f.get("pull_request") or f.get("issue") for f in fixes if f.get("pull_request") or f.get("issue")]
        return next((url for url in reversed(asked) if url not in settled), None)

    # -- every external call carries a timeout; one that does not come back is a recovery case

    def call(self, fn, args: tuple = (), kwargs: dict | None = None, *, timeout_s: float, what: str):
        """FN(*ARGS, **KWARGS), or Timeout. Whatever FN raises is raised here. A Timeout ends the
        wait, not the work: FN may still be running, and may still change what it was changing.
        That is written down (`unfinished`), and a write that timed out is read back before it is
        made again (Interface keeps it owed)."""
        box, kwargs, guard = {}, kwargs or {}, threading.Lock()

        def work():
            try:
                box["value"] = fn(*args, **kwargs)
            except BaseException as exc:          # handed back to the caller's thread
                box["error"] = exc
            finally:
                with guard:
                    box["ended"] = True
                if box.get("left"):               # nobody waits for it any more: it is written down, not lost
                    self.log("late", {"what": what, "ended": type(box["error"]).__name__ if "error" in box else "ok"})

        # the work spends for whoever the caller is spending for: it runs in a copy of the caller's context
        thread = threading.Thread(target=contextvars.copy_context().run, args=(work,), daemon=True, name=what)
        thread.start()
        thread.join(timeout_s)
        with guard:
            box["left"] = not box.get("ended")
        if box["left"]:
            try:
                self.log("unfinished", {"what": what, "timeout_s": timeout_s})
            finally:                              # whether or not that could be written, this is what happened
                raise Timeout(f"{what}: no answer within {timeout_s:g} s; it may still be running, "
                              "and what it changes is not known until it is read back")
        if "error" in box:
            raise box["error"]
        return box["value"]

    def sealed(self, shown=None) -> tuple:
        """What no command this system starts may read: its state, with its caller's above it, the
        package of every system in its tree, and the places credentials are kept. SHOWN is a folder
        the command is shown in place of the world (a task's copy): a package that lies inside the
        world lies inside that too, and is as hidden there."""
        hidden = [sandbox.state_root(self.dir.parent), *self.states, *self.package_dirs, *sandbox.credentials()]
        if shown is not None:
            hidden += [Path(shown) / place for place in self.package_places()]
        return tuple(hidden)

    def held(self, what: str) -> str:
        """The mechanism that holds the command about to be started for WHAT. With none, the run
        goes on, and its own record says that this command was held by nothing."""
        how = sandbox.backend()
        if how == "none":
            self.log("unheld", {"what": what, "why": "no mechanism in force on this machine (SATEC_SANDBOX)"})
            if not UNHELD:                           # said once to whoever started the run, and written every time
                UNHELD.append(what)
                print("satec: no sandbox mechanism is in force (SATEC_SANDBOX): commands run with your rights",
                      file=sys.stderr)
        return how

    def package_places(self) -> list:
        """Where the packages lie inside the world, for those that do: paths from the world's top."""
        if self.places is not None:                  # a copy's world is a copy of the world: the same places
            return list(self.places)
        if not self.world:
            return []
        real = Path(os.path.realpath(self.world))
        dirs = [Path(os.path.realpath(p)) for p in self.package_dirs]
        return [p.relative_to(real) for p in dirs if p == real or real in p.parents]

    @staticmethod
    def launch(argv: list, cwd, timeout_s: float, env: dict, limits=None, stdin: str | None = None) -> tuple:
        """Run one command to its end: (stdout, what went wrong or None). Past its timeout it is
        killed with every process it started. LIMITS is what the operating system holds it to
        (hurm/sandbox.py); None is for the system's own commands, which nothing in a package names.
        STDIN is text handed to it; without it the command reads nothing."""
        proc = subprocess.Popen(sandbox.wrap(argv, limits), cwd=cwd,
                                stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True, env=env)
        try:
            out, err = proc.communicate(timeout=timeout_s) if stdin is None else \
                proc.communicate(stdin.encode(), timeout=timeout_s)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:            # it ended on its own just now: the timeout stands all the same
                pass
            proc.communicate()
            raise Timeout(f"{argv[0]}: no end within {timeout_s:g} s") from None
        problem = f"exit {proc.returncode}: {err.decode(errors='replace').strip()[:300]}" if proc.returncode else None
        return out.decode(errors="replace"), problem

    # -- inference

    def infer(self, binding, prompt: str, system: str | None = None) -> str:
        """One model call for the agent BINDING belongs to, under the model fixed at Create."""
        where = f"{binding.agent}.infer"
        if self.replies is None:                      # a call that costs: not made with nothing left to pay for it
            self.budget.covered("money_usd", where)
        self.budget.charge("model_calls", 1, where)
        model = self.models[binding.model["id"]]
        if self.replies is not None:
            text, cost = self._recorded(binding.agent, prompt), 0.0
        else:
            try:
                text, cost = self._claude_cli(model, prompt, system)
            except ModelFailed as failed:             # what a call cost before it failed is spent
                self.budget.charge("money_usd", getattr(failed, "cost", 0.0), where)
                raise
        self.budget.charge("money_usd", cost, where)
        return text

    def _recorded(self, agent: str, prompt: str) -> str:
        """The next recorded reply for AGENT. An entry {"when": words, "reply": ...} is used only
        for a prompt that contains those words; any other entry is used in order."""
        queue = self.replies.get(agent) or []
        for i, entry in enumerate(queue):
            conditional = isinstance(entry, dict) and "reply" in entry and "when" in entry
            if conditional and entry["when"] not in prompt:
                continue
            queue.pop(i)
            reply = entry["reply"] if conditional else entry
            return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        raise ModelFailed(f"{agent}: no recorded reply left for this call")

    def _claude_cli(self, model: dict, prompt: str, system: str | None) -> tuple:
        argv = ["claude", "-p", prompt, "--model", model["model"], "--tools", "", "--setting-sources", "",
                "--output-format", "json"]
        if model.get("effort"):
            argv += ["--effort", model["effort"]]
        if system:
            argv += ["--system-prompt", system]
        with tempfile.TemporaryDirectory(prefix="satec-model-") as scratch:      # the client's own folder: it has no tool,
            limits = sandbox.Limits(write=(scratch,), network=True,                        # and it is held all the same
                                    hide=(*self.sealed(), *([self.world] if self.world else [])))
            self.held(f"model {model['id']}")
            out, problem = self.launch(argv, scratch, model["timeout_s"], {**os.environ, "TMPDIR": scratch}, limits)
        try:
            reply = json.loads(out)
            cost = float(reply.get("total_cost_usd") or 0.0)
        except (ValueError, AttributeError, TypeError):   # a call that timed out or printed no JSON: its price is not known
            raise ModelFailed(f"model {model['id']}: {problem or 'the reply was not JSON'}") from None
        if problem or reply.get("is_error") or not isinstance(reply.get("result"), str):
            failed = ModelFailed(f"model {model['id']}: {problem or str(reply.get('result'))[:300]}")
            failed.cost = cost
            raise failed
        return reply["result"], cost

    # -- claims: a status is a claim tied to evidence, and it expires with the evidence

    def _claims(self) -> dict:
        path = self.dir / "claims.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def beat(self, agent: str, run_id: str, stage: str, status: str = "active"):
        claims = self._claims()
        claims[agent] = {"status": status, "run": run_id, "stage": stage, "at": self.clock()}
        write_atomic(self.dir / "claims.json", json.dumps(claims))

    def status(self, agent: str) -> dict:
        """What can be said about AGENT now. A claim older than the window says nothing about
        now: the agent counts as absent, not as idle."""
        claim = self._claims().get(agent)
        if claim is None:
            return {"status": "absent", "reason": "no claim on record"}
        age = self.clock() - claim["at"]
        if age > self.window_s:
            return {"status": "absent", "reason": f"last claim is {age:.0f} s old, over the {self.window_s:g} s window",
                    "last_claim": claim}
        return {**claim, "age_s": age}

    # -- probe records: Runtime keeps them; the fleet view is a query over them

    def not_delivered(self, run_id: str, status: str, why: str):
        """The Output of RUN_ID as it is kept here said accepted; the change was not delivered."""
        path = self.runs / f"{run_id}.json"
        if path.exists():
            kept = json.loads(path.read_text())
            if kept.get("status") == "accepted":
                kept.update(status=status, detail=why,
                            failed=list(kept.get("failed") or []) + [{"criterion": "delivered", "observation": {"problem": why}}])
                write_atomic(path, json.dumps(kept, ensure_ascii=False, indent=1, default=str))

    def persist(self, output):
        write_atomic(self.runs / f"{output.run_id}.json", 
            json.dumps(output.as_dict(), ensure_ascii=False, indent=1, default=str))

    def fleet(self) -> list:
        return [json.loads(p.read_text()) for p in sorted(self.runs.glob("*.json"))]

    # -- regression: Runtime selects the cases and runs them; the agent under test never does

    def _base(self):
        """What a case's world is a copy of: the world as the task at work sees it."""
        from hurm.candidate import world_of           # here: candidate reads tooluse, which is built after this
        return world_of(self.world) if self.world else None

    def cases(self) -> list:
        spec = self.spec["regression"]
        found = json.loads(json.dumps(self.package_cases))
        order = sorted(found, key=lambda c: hashlib.sha256(c["id"].encode()).hexdigest())
        chosen = {c["id"] for c in order[:spec["select"]]}
        added = [json.loads(p.read_text()) for p in sorted((self.dir / "cases").glob("*.json"))]
        return [c for c in found if c["id"] in chosen] + added

    def case_ids(self) -> set:
        """The id of every case there is: all the package gives, selected for a run or not, and
        every one added since."""
        return {c["id"] for c in self.package_cases} | {p.stem for p in (self.dir / "cases").glob("*.json")}

    def case_problem(self, case) -> str | None:
        """Why CASE cannot join the regression set. None: it can. Asked before anything is run
        with it and before any definition is written."""
        if not isinstance(case, dict):
            return "a case is an object"
        if case_id_problem(case.get("id")):
            return case_id_problem(case.get("id"))
        if case["id"] in self.case_ids():
            return f"the case {case['id']!r} is already in the regression set; a new case has an id of its own"
        return None

    def add_case(self, case: dict):
        """A case that came with an adopted change joins the set for good. Nothing removes one, and
        nothing takes the place of one: an id already in the set is refused."""
        if self.case_problem(case):
            raise PackageError(f"runtime: {self.case_problem(case)}")
        (self.dir / "cases").mkdir(exist_ok=True)
        write_atomic(self.dir / "cases" / f"{case['id']}.json", json.dumps(case, ensure_ascii=False, indent=1))

    def run_cases(self, cases: list, overrides: dict | None = None, live: bool = False) -> list:
        """Each case in a fresh copy of the system as it stands now, with OVERRIDES on top of its
        definitions. A case answers from its recorded replies; LIVE, the models the package names
        answer, and what the copy spent is charged to this system's budget."""
        if self.rebuild is None:
            raise PackageError("runtime: this system was built without a way to rebuild it for a case")
        results = []
        for case in cases:
            replies = case.get("replies") or self.recorded.get(case["id"])
            if not live and replies is None:
                results.append({"id": case["id"], "passed": False, "status": "not run", "detail": "", "failed": [],
                                "problems": ["no recorded replies for this case; run it live, or hand them in"]})
                continue
            with tempfile.TemporaryDirectory(prefix="satec-case-") as tmp:
                world = case_world(Path(tmp), self._base(), case, leave=sandbox.state_root(self.dir.parent))
                unit = self.rebuild(state_dir=Path(tmp) / "state", world=world, overrides=overrides,
                                    replies=None if live else json.loads(json.dumps(replies)),
                                    answers=json.loads(json.dumps(case.get("human") or {})))
                for record in self.logged("calibrations"):   # a judge measured here is not measured again there
                    unit.hurm.runtime.log("calibrations", record)
                try:                                  # live: what the copy spends is spent here, as it is spent
                    with Frame(self.budget, {}, f"case {case['id']}", carried=live):
                        out = unit.run(dict(case["payload"]), to=case.get("to")).as_dict()
                except Exception as exc:              # a case that cannot run has failed
                    out = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}
                if live:
                    self.budget.check(f"case {case['id']}")
                expect = case.get("expect") or {}
                problems = mismatches(expect, out) if "status" in expect else ["expect names no status"]
                results.append({"id": case["id"], "passed": not problems, "problems": problems,
                                "status": out.get("status"), "detail": out.get("detail", ""),
                                "failed": out.get("failed", []), "artifact": out.get("artifact")})
        return results

    def final_check(self, proposal, must_fix: list | None = None) -> dict:
        """The report a human reads before authorizing a change: budget, versions, and the
        regression set rerun with the change in place. MUST_FIX are the cases the change is for,
        the one the proposal brings and the one the error came from: they are run here too,
        though they join the set only once the change is adopted, and the report names them.

        A case that passed with this same change in the comparison and fails now has shown it does
        not give one answer: it is unstable. That is an error of its own, written down to be
        fixed, and it does not count against this change; the report names it. A case that fails
        both times counts. So does a case the change must fix: it is what the change is for, and
        failing it here is failing."""
        cases, must = self.cases(), []
        for case in must_fix or []:
            if case["id"] not in {c["id"] for c in cases}:
                cases.append(case)
            must.append(case["id"])
        results = self.run_cases(cases, {proposal.source: {proposal.name: proposal.text}}, live=self.replies is None)
        passed_with = set((proposal.evidence or {}).get("passed_with") or [])
        unstable = []
        for case, r in zip(cases, results):
            if not r["passed"] and r["status"] != "not run" and case["id"] in passed_with and case["id"] not in must:
                unstable.append(case["id"])
                self.record_error({"agent": case.get("to") or self.entry, "case": case, "status": "unstable",
                                   "detail": f"passed with {proposal.source}/{proposal.name} as proposed in "
                                             f"{proposal.id}, then failed with the same text",
                                   "failed": r["failed"] + [{"criterion": "expect", "observation": p} for p in r["problems"]],
                                   "artifact": r["artifact"], "payload": case["payload"]})
        return {"proposal": proposal.id, "budget": self.budget.snapshot(), "regression": results,
                "unstable": unstable, "must_fix": {i: next(r["passed"] for r in results if r["id"] == i) for i in must},
                "passed": bool(results) and all(r["passed"] or r["id"] in unstable for r in results)}


def case_world(tmp: Path, world: Path | None, case: dict, leave=None) -> Path:
    """A copy of WORLD for one case, with the files the case itself gives laid over it. A case
    never runs on the world itself: what it writes stays in the copy. LEAVE is a folder that is
    not copied where it lies inside the world: the state of the system the case is run for."""
    copy = tmp / "world"
    if world is not None and world.is_dir():
        out = Path(leave).resolve() if leave else None
        shutil.copytree(world, copy, symlinks=True,
                        ignore=lambda folder, names: [n for n in names if (Path(folder) / n).resolve() == out])
    else:
        copy.mkdir(parents=True)
    home = copy.resolve()
    for name, content in (case.get("world") or {}).items():
        parts = Path(name).parts if isinstance(name, str) else ()
        path = copy.joinpath(*parts)
        if not parts or Path(name).is_absolute() or ".." in parts or home not in path.parent.resolve().parents \
                and path.parent.resolve() != home:
            raise PackageError(f"case {case.get('id')}: the file {name!r} it gives is not a path inside its world")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():                        # a link the world holds is replaced, never written through
            path.unlink()
        path.write_text(content if isinstance(content, str) else json.dumps(content))
    return copy


def mismatches(expect, actual, path="") -> list:
    """Where ACTUAL does not hold what EXPECT asks for. EXPECT is read as a part: keys it does not
    name are not compared."""
    if isinstance(expect, dict):
        if not isinstance(actual, dict):
            return [f"{path or 'output'}: expected an object, got {actual!r}"]
        return [m for k, v in expect.items() for m in mismatches(v, actual.get(k), f"{path}.{k}" if path else k)]
    return [] if expect == actual else [f"{path}: expected {expect!r}, got {actual!r}"]


def check(spec: dict) -> list:
    """What is wrong with runtime.yaml, as a list of sentences. Empty: nothing."""
    if not isinstance(spec, dict):
        return ["runtime.yaml: a mapping of models, budget, regression and claim_window_s"]
    errors = []
    if set(spec) != {"models", "budget", "regression", "claim_window_s"}:
        errors.append("runtime.yaml has exactly these keys: models, budget, regression, claim_window_s")
    for m in spec.get("models", []):
        for key in ("id", "provider", "model", "version", "family", "timeout_s"):
            if not m.get(key):
                errors.append(f"model {m.get('id')!r}: `{key}` is missing")
        if m.get("provider") not in PROVIDERS:
            errors.append(f"model {m.get('id')!r}: provider must be one of {', '.join(PROVIDERS)}")
    if not spec.get("models"):
        errors.append("runtime: no model")
    lines = {b.get("dimension"): b for b in spec.get("budget", [])}
    for dimension, b in lines.items():
        if dimension not in DIMENSIONS:
            errors.append(f"budget: {dimension!r} is not a dimension Runtime charges ({', '.join(DIMENSIONS)})")
        w, cap = b.get("warning"), b.get("hard_cap")
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (w, cap)) or not 0 <= w <= cap:
            errors.append(f"budget {dimension!r}: needs a warning line and a hard cap, warning <= hard_cap")
    for dimension in REQUIRED:
        if dimension not in lines:
            errors.append(f"budget: no line for {dimension!r}")
    reg = spec.get("regression") or {}
    if set(reg) != {"select"} or not isinstance(reg.get("select"), int) or reg["select"] < 1:
        errors.append("runtime: regression is {select: N}, how many of the cases in cases.yaml run")
    if not isinstance(spec.get("claim_window_s"), (int, float)) or spec["claim_window_s"] <= 0:
        errors.append("runtime: claim_window_s must be a positive number of seconds")
    return errors


def build(spec: dict, cases: list, state_dir, human, replies=None, **more) -> Runtime:
    return Runtime(spec, cases, state_dir, human, replies, **more)
