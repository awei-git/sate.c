"""H · Human: direction, authorization, correction, pause, and stop.

The core never decides these alone. It calls a `Human` at judgment points (framework/support.md
§2): adopt or roll back, write-back outside the permission package, a held tool request, a budget
warning, a disagreement it cannot settle, pause / stop.

Two implementations ship: `ScriptedHuman` (decisions given up front, used by the example and the
tests, every decision printed and recorded) and `ConsoleHuman` (asks on stdin). Neither invents
authority: a decision is only accepted from an authority id the project file lists as holding
the right in question.
"""

from __future__ import annotations

import copy

from dataclasses import dataclass


@dataclass
class Decision:
    authority: str
    choice: str                      # approve | reject | modify | deny | stop | continue | ...
    note: str = ""
    modified: dict | None = None


class Human:
    """Interface. Subclasses decide; the base class records and checks authority."""

    def __init__(self, authorities: list, emit=print):
        self.authorities = {a["id"]: set(a.get("holds") or []) for a in authorities}
        self.emit = emit
        self.decisions: list = []
        self.held: list = []
        self.consensus = "precedence"              # or "unanimous"; set from the project file
        self.provenance: list = []

    def holders(self, right: str) -> list:
        got = [aid for aid, holds in self.authorities.items() if right in holds]
        if not got:
            raise PermissionError(f"no human authority holds {right!r}")
        return got

    def scoped(self, authorities: list, emit=None):
        """The same human, seen by a system that was called as a tool: the judgment points
        and the record of decisions are shared; the authorities are the called system's."""
        child = copy.copy(self)
        child.authorities = {a["id"]: set(a.get("holds") or []) for a in authorities}
        if emit is not None:
            child.emit = emit
        return child

    def holder(self, right: str) -> str:
        for aid, holds in self.authorities.items():
            if right in holds:
                return aid
        raise PermissionError(f"no human authority holds {right!r}")

    def _record(self, point: str, d: Decision) -> Decision:
        self.decisions.append({"point": point, **d.__dict__})
        self.emit(f"[H {d.authority}] {point}: {d.choice}" + (f" ({d.note})" if d.note else ""))
        return d

    # judgment points -------------------------------------------------------------

    def authorize(self, point: str, report: dict) -> Decision:
        """Adopt change (right: adopt_rollback) or a write-back outside the package
        (right: authorization)."""
        right = "adopt_rollback" if point.startswith("adopt") else "authorization"
        who = self.holders(right)
        if len(who) == 1:
            return self._record(point, self.decide(point, report, who[0]))
        # Several humans may issue instructions (P2 §The interface). The interface binds one
        # answer and keeps every answer that went into it.
        answers = [self.decide(point, report, a) for a in who]
        said = "; ".join(f"{d.authority}: {d.choice}" for d in answers)
        if self.consensus == "unanimous":
            agree = len({d.choice for d in answers}) == 1
            bound = answers[0] if agree else Decision(
                "+".join(who), "reject", f"no unanimity ({said})")
            if agree:
                bound = Decision("+".join(who), answers[0].choice, f"unanimous ({said})",
                                 answers[0].modified)
        else:
            first = answers[0]
            bound = Decision(first.authority, first.choice,
                             f"precedence: {first.authority} is listed first ({said})",
                             first.modified)
        self.provenance.append({"point": point, "rule": self.consensus, "answers": [
            {"authority": d.authority, "choice": d.choice} for d in answers],
            "bound": bound.choice, "agreed": len({d.choice for d in answers}) == 1})
        return self._record(point, bound)

    def on_held_tool(self, request: dict) -> Decision:
        self.held.append(request)
        return self._record("held tool " + request["tool"],
                            self.decide("held_tool", request, self.holder("authorization")))

    def on_budget_warning(self, dimension: str, spent: float, hard_cap: float) -> Decision:
        """P2 budget table, "Warning line crossed": continue as planned, `narrow` the plan,
        take the `partial` work now, `stop`, or `widen` (`modified={"hard_cap": ...}`, the
        answer to a request for capacity). Only a human widens."""
        return self._record(f"budget warning {dimension}",
                            self.decide("budget_warning", {"dimension": dimension, "spent": spent,
                                                           "hard_cap": hard_cap},
                                        self.holder("authorization")))

    def adjudicate(self, trace: dict) -> Decision:
        return self._record("adjudicate " + trace.get("criterion", ""),
                            self.decide("adjudicate", trace, self.holder("rubric")))

    def should_stop(self, where: str) -> bool:
        """Stop: the core asks before every stage."""
        return False

    def control(self, where: str) -> str:
        """Pause / stop, asked before every stage: `go`, `stop`, or `hibernate`. A pause that
        the human ends with `resume` returns `go`: the run continues in place."""
        return "stop" if self.should_stop(where) else "go"

    def decide(self, point: str, payload: dict, authority: str) -> Decision:
        raise NotImplementedError


class ScriptedHuman(Human):
    """Decisions fixed in advance. `script` maps a judgment point to a choice; anything not
    scripted falls back to `default`. The example runs with approve-all; tests script refusals."""

    def __init__(self, authorities: list, script: dict | None = None, default: str = "approve",
                 stop_at: tuple = (), pause_at: tuple = (), emit=print):
        super().__init__(authorities, emit)
        self.script = dict(script or {})
        self.default = default
        self.stop_at = set(stop_at)
        self.pause_at = set(pause_at)
        self._seen: dict = {}

    def decide(self, point, payload, authority):
        choice = self.script.get(f"{point}@{authority}", self.script.get(point, self.default))
        if isinstance(choice, dict) and point not in ("budget_warning",):
            # {"choice": "modify", "modified": {...}}: the human changes what is written
            return Decision(authority, choice["choice"], "scripted", choice.get("modified"))
        if point == "held_tool":
            choice = self.script.get(point, "deny")
            return Decision(authority, choice, "not on the whitelist; proceed without it"
                            if choice == "deny" else "")
        if point == "budget_warning":
            got = self.script.get(point, "continue")
            if isinstance(got, dict):                      # {"choice": "widen", "hard_cap": n}
                return Decision(authority, got["choice"], "scripted", {"hard_cap": got.get("hard_cap")})
            return Decision(authority, got, "scripted")
        if point == "adjudicate":
            return Decision(authority, self.script.get(point, "uphold_rejection"))
        return Decision(authority, choice, "scripted")

    def should_stop(self, where: str) -> bool:
        if where in self.stop_at:
            self._record(f"stop at {where}", Decision(self.holder("pause_stop"), "stop", "scripted"))
            return True
        return False

    def control(self, where: str) -> str:
        self._seen[where] = self._seen.get(where, 0) + 1
        nth = f"{where}#{self._seen[where]}"              # "writer:act#2": the second time
        hit = where if where in self.pause_at else nth if nth in self.pause_at else None
        if hit:
            self.pause_at.discard(hit)                    # a pause is taken once
            who = self.holder("pause_stop")
            self._record(f"pause at {where}", Decision(who, "pause", "scripted"))
            then = self.script.get("pause", "resume")     # resume | hibernate | stop
            self._record(f"after the pause at {where}", Decision(who, then, "scripted"))
            return {"resume": "go"}.get(then, then)
        return super().control(where)


class ConsoleHuman(Human):
    """Asks on stdin. Used by `python -m satec run ... --human ask`.

    The first option is the safe default: it is used on an empty answer, after three invalid
    answers, or when stdin is closed. Nothing is ever approved by default."""

    OPTIONS = {"held_tool": ("deny", "stop"),
               "budget_warning": ("continue", "narrow", "partial", "stop"),
               "adjudicate": ("uphold_rejection", "overrule")}

    def decide(self, point, payload, authority):
        import json
        options = self.OPTIONS.get(point, ("reject", "approve", "modify"))
        print(f"\n[H] judgment point: {point}  (authority: {authority})")
        print(json.dumps(payload, indent=2, default=str)[:3000])
        for _ in range(3):
            try:
                choice = input(f"[H] {'/'.join(options)} [{options[0]}]? ").strip()
            except EOFError:
                choice = ""
                break
            if choice in options or choice == "":
                break
            print(f"[H] please answer one of {', '.join(options)}")
        else:
            choice = ""
        modified = None
        if choice == "modify":
            # an adoption: the parameters to write instead; a write-back: the next instruction
            ask = ("params as JSON" if point.startswith("adopt") else "instruction for the next run")
            try:
                raw = input(f"[H] {ask}: ").strip()
                modified = ({"params": json.loads(raw)} if point.startswith("adopt")
                            else {"instruction": raw})
            except (EOFError, ValueError):
                print("[H] nothing usable was entered: treated as reject")
                choice = "reject"
        return Decision(authority, choice or options[0], "console", modified)


class HumanFrozen(Exception):
    """A judgment point timed out with `on_timeout: freeze`: the run stops there."""


class FileHuman(Human):
    """Asks through files in the run's state directory (docs/architect.md §2.1).

    A question is written as `NNN-POINT.question.json`, with its evidence; the answer is read from
    `NNN-POINT.answer.json` next to it, a JSON object the human writes (`choice`, and whatever
    else the question asks for). Any front end may write it: the Terminal (`python -m satec
    answer --state DIR`), a script, or another session. `script` is the replay front end: it
    answers a point from its list as soon as the question is written. The file stays the record.

    While no answer has come, the judgment point's own rules apply (framework/support.md §2.1):
    the run waits up to `timeout_s`; then `on_timeout` applies: `apply_rule` answers with the
    point's `rule`, `freeze` stops the run, `escalate` asks the first of `escalate_to` once more
    and then freezes. Over `daily_cap`, a question takes `on_timeout` at once."""

    POLL_S = 0.5

    def __init__(self, authorities: list, directory, gates: list | None = None,
                 script: dict | None = None, emit=print, wait_default_s: float = 86400,
                 never_wait: bool = False):
        super().__init__(authorities, emit)
        from pathlib import Path
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.gates = {g["id"]: g for g in gates or []}
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.wait_default_s = wait_default_s
        # In a trial nobody is there to answer: a point with no scripted answer takes its
        # on_timeout at once (a rule answers, anything else stops the run) and never waits.
        self.never_wait = never_wait
        self.asked: list = []

    def _seq(self) -> int:
        return len(list(self.dir.glob("*.question.json"))) + 1

    def _today(self, point: str) -> int:
        import datetime
        import json
        day = datetime.date.today().isoformat()
        n = 0
        for q in self.dir.glob(f"*-{point}.question.json"):
            if json.loads(q.read_text()).get("asked_at", "")[:10] == day:
                n += 1
        return n

    def ask(self, point: str, payload: dict, authority: str | None = None) -> dict:
        """One judgment point: write the question, wait for the answer under the point's rules,
        return the answer (with `timed_out` when a rule answered instead of the human)."""
        import datetime
        import json
        import time
        gate = self.gates.get(point, {})
        who = authority or gate.get("authority") or next(iter(self.authorities), "human")
        timeout = gate.get("timeout_s")
        timeout = self.wait_default_s if timeout is None else float(timeout)
        stem = f"{self._seq():03d}-{point}"
        q = {"point": point, "authority": who, "asked_at": datetime.datetime.now().isoformat(),
             "timeout_s": timeout, "on_timeout": gate.get("on_timeout"), "rule": gate.get("rule"),
             "question": payload, "answer_file": f"{stem}.answer.json"}
        cap = gate.get("daily_cap")
        over = cap is not None and self._today(point) >= int(cap)
        qpath, apath = self.dir / f"{stem}.question.json", self.dir / f"{stem}.answer.json"
        qpath.write_text(json.dumps(q, indent=2, ensure_ascii=False, default=str) + "\n")
        self.emit(f"[H {who}] asked at {point}: {qpath}")
        if not over and self.script.get(point):
            apath.write_text(json.dumps(self.script[point].pop(0), ensure_ascii=False) + "\n")
        unscripted = self.never_wait and not apath.exists()
        deadline = time.monotonic() + (0 if over or unscripted else timeout)
        while not apath.exists() and time.monotonic() < deadline:
            time.sleep(self.POLL_S)
        if apath.exists():
            answer = json.loads(apath.read_text())
            if not isinstance(answer, dict):
                answer = {"choice": str(answer)}
            self.asked.append({"point": point, "authority": who, "question": str(qpath), "answer": answer})
            self._record(point, Decision(who, str(answer.get("choice", "answered")), "file"))
            return answer
        why = (f"daily cap {cap} reached" if over else
               "no recorded answer, and a trial never waits for a person" if unscripted else f"no answer in {timeout:g}s")
        rule = gate.get("on_timeout") or "freeze"
        self.asked.append({"point": point, "authority": who, "question": str(qpath), "answer": None,
                           "on_timeout": rule, "why": why})
        if rule == "apply_rule":
            self._record(point, Decision(who, "rule", why + "; the point's rule applies"))
            return {"choice": "rule", "rule": gate.get("rule"), "timed_out": True}
        if rule == "escalate" and gate.get("escalate_to") and not payload.get("escalated_from"):
            self._record(point, Decision(who, "escalate", why))
            return self.ask(point, {**payload, "escalated_from": who}, gate["escalate_to"][0])
        self._record(point, Decision(who, "freeze", why))
        raise HumanFrozen(f"judgment point {point}: {why}; on_timeout {rule}: the run stops")

    def decide(self, point, payload, authority):
        answer = self.ask(point, payload, authority)
        modified = answer.get("modified")
        return Decision(authority, str(answer.get("choice", "reject")), answer.get("note", "file"), modified)


def open_questions(directory) -> list:
    """The questions in a state directory's human folder that have no answer yet."""
    from pathlib import Path
    d = Path(directory)
    return sorted(q for q in d.glob("*.question.json")
                  if not (d / q.name.replace(".question.json", ".answer.json")).exists())
