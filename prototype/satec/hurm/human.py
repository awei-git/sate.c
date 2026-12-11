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
        return self._record(point, self.decide(point, report, self.holder(right)))

    def on_held_tool(self, request: dict) -> Decision:
        self.held.append(request)
        return self._record("held tool " + request["tool"],
                            self.decide("held_tool", request, self.holder("authorization")))

    def on_budget_warning(self, dimension: str, spent: float, hard_cap: float) -> Decision:
        """continue (narrow the plan or return partial work inside the cap), stop, or widen
        (`modified={"hard_cap": ...}`); only a human widens."""
        return self._record(f"budget warning {dimension}",
                            self.decide("budget_warning", {"dimension": dimension, "spent": spent,
                                                           "hard_cap": hard_cap},
                                        self.holder("authorization")))

    def adjudicate(self, trace: dict) -> Decision:
        return self._record("adjudicate " + trace.get("criterion", ""),
                            self.decide("adjudicate", trace, self.holder("rubric")))

    def should_stop(self, where: str) -> bool:
        """Pause / stop: the core asks before every stage."""
        return False

    def decide(self, point: str, payload: dict, authority: str) -> Decision:
        raise NotImplementedError


class ScriptedHuman(Human):
    """Decisions fixed in advance. `script` maps a judgment point to a choice; anything not
    scripted falls back to `default`. The example runs with approve-all; tests script refusals."""

    def __init__(self, authorities: list, script: dict | None = None, default: str = "approve",
                 stop_at: tuple = (), emit=print):
        super().__init__(authorities, emit)
        self.script = dict(script or {})
        self.default = default
        self.stop_at = set(stop_at)

    def decide(self, point, payload, authority):
        choice = self.script.get(point, self.default)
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


class ConsoleHuman(Human):
    """Asks on stdin. Used by `python -m satec run ... --human ask`.

    The first option is the safe default: it is used on an empty answer, after three invalid
    answers, or when stdin is closed. Nothing is ever approved by default."""

    OPTIONS = {"held_tool": ("deny", "stop"), "budget_warning": ("continue", "stop"),
               "adjudicate": ("uphold_rejection", "overrule")}

    def decide(self, point, payload, authority):
        import json
        options = self.OPTIONS.get(point, ("reject", "approve"))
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
        return Decision(authority, choice or options[0], "console")
