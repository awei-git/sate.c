"""H · Human: direction, authorization, correction, pause and stop.

Reads the `hurm.human` part of a project package:

    "human": {
      "authorities": [{"id": "owner", "holds": ["adopt_or_rollback", "budget_widen", ...]}],
      "judgment_points": [{"point": "adopt_or_rollback", "daily_cap": 5, "timeout_s": 172800,
                           "on_timeout": "escalate", "escalate_to": ["deputy"]}],
      "protected": ["criteria"]
    }

A human sits at judgment points, not at every step. Each point says how many questions it may
open in a day and what happens to a question nobody answers, so an unanswered question is a
state written down in advance and never an open wait.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from records import HumanStop, PackageError

ON_TIMEOUT = ("freeze", "escalate", "apply_rule")
# A rule cannot adopt a change, widen a budget or admit a tool on a human's behalf.
NEVER_BY_RULE = ("adopt_or_rollback", "budget_widen", "unlisted_tool_request")
CHOICES = {"adopt_or_rollback": ("approve", "reject"),
           "budget_widen": ("widen", "continue", "stop"),
           "unlisted_tool_request": ("noted",),
           "adjudication": ("accept", "reject")}


@dataclass
class Decision:
    choice: str                 # one of the point's choices, or "freeze"
    by: str                     # an authority id, "rule", or "nobody"
    how: str                    # answered | timeout | cap_reached
    note: str = ""
    modified: dict = field(default_factory=dict)


class Human:
    def __init__(self, spec: dict, state_dir, answers=None, clock=time.time, sleep=time.sleep, poll_s=1.0):
        self.authorities = {a["id"]: a for a in spec["authorities"]}
        self.points = {p["point"]: p for p in spec["judgment_points"]}
        self.protected = list(spec.get("protected", []))
        self.dir = Path(state_dir) / "human"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.answers = answers          # None: questions and answers are files in `self.dir`
        self.clock, self.sleep, self.poll_s = clock, sleep, poll_s

    def holders(self, point: str) -> list:
        return [a for a, spec in self.authorities.items() if point in spec["holds"]]

    # -- one question

    def ask(self, point: str, question: dict) -> Decision:
        """Put one question at a judgment point and return what was decided. The question waits
        `timeout_s` for each authority in turn; after that the point's `on_timeout` applies."""
        if point not in self.points:
            raise PackageError(f"human: the package declares no judgment point {point!r}")
        p, choices = self.points[point], question.get("choices") or CHOICES.get(point, ())
        targets = self.holders(point)[:1]
        over_cap = self._count(point) >= p["daily_cap"]
        if p["on_timeout"] == "escalate":
            targets = (targets + list(p["escalate_to"]))[1 if over_cap else 0:]
        elif over_cap:
            targets = []
        how = "cap_reached" if over_cap else "timeout"
        self._bump(point)
        for target in targets:
            answer = self._wait(point, target, {**question, "choices": list(choices)}, p["timeout_s"])
            if answer is not None:
                return Decision(answer["choice"], target, "answered", answer.get("note", ""),
                                answer.get("modified") or {})
        if p["on_timeout"] == "apply_rule":
            decision = Decision(p["rule"]["choice"], "rule", how, p["rule"]["says"])
        else:
            decision = Decision("freeze", "nobody", how, "no human answer; frozen after " +
                                (" and ".join(targets) or "the daily cap"))
        self._record(point, question, decision)
        return decision

    def hold(self, point: str, question: dict):
        """File a question without waiting for it: the thing asked for stays blocked meanwhile."""
        if point not in self.points:
            raise PackageError(f"human: the package declares no judgment point {point!r}")
        self._record(point, question, Decision("freeze", "nobody", "held", "held for a human"))

    def should_stop(self) -> bool:
        """Pause or stop: a human may end a run between any two steps."""
        if self.answers is not None:
            return bool(self.answers.get("stop"))
        return (self.dir / "stop").exists()

    def check_stop(self, where: str):
        if self.should_stop():
            raise HumanStop(f"a human stopped the run at {where}")

    # -- the two channels an answer can come through

    def _wait(self, point, target, question, timeout_s):
        seq = len(list(self.dir.glob("*.question.json"))) + 1
        stem = self.dir / f"{seq:03d}-{point}"
        stem.with_suffix(".question.json").write_text(
            json.dumps({"point": point, "to": target, **question}, ensure_ascii=False, indent=1, default=str))
        if self.answers is not None:                 # scripted: answers given with the run
            queue = self.answers.get(point) or []
            answer = next((a for a in queue if a.get("by", target) == target), None)
            if answer is not None:
                queue.remove(answer)
        else:                                        # files: wait for <stem>.answer.json
            answer, deadline, path = None, self.clock() + timeout_s, stem.with_suffix(".answer.json")
            while answer is None and self.clock() < deadline:
                if path.exists():
                    answer = json.loads(path.read_text())
                else:
                    self.sleep(min(self.poll_s, max(0.0, deadline - self.clock())))
        if answer is None:
            return None
        problem = self._invalid(answer, question)
        if problem:                                  # an answer that cannot be acted on is no answer
            stem.with_suffix(".invalid.json").write_text(json.dumps({"answer": answer, "problem": problem}))
            return None
        stem.with_suffix(".answer.json").write_text(json.dumps({**answer, "by": target}, ensure_ascii=False))
        return answer

    @staticmethod
    def _invalid(answer, question):
        if not isinstance(answer, dict) or answer.get("choice") not in question["choices"]:
            return f"choice must be one of {question['choices']}"
        if answer["choice"] == "widen":
            cap = (answer.get("modified") or {}).get("hard_cap")
            if not isinstance(cap, (int, float)) or isinstance(cap, bool) or cap <= question.get("hard_cap", 0):
                return "widen needs modified.hard_cap, a number above the current hard cap"
        return None

    # -- the day's count per point, and the record of questions nobody answered

    def _ledger(self) -> dict:
        path = self.dir / "ledger.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def _day(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self.clock()))

    def _count(self, point) -> int:
        return self._ledger().get(self._day(), {}).get(point, 0)

    def _bump(self, point):
        ledger = self._ledger()
        day = ledger.setdefault(self._day(), {})
        day[point] = day.get(point, 0) + 1
        (self.dir / "ledger.json").write_text(json.dumps(ledger))

    def _record(self, point, question, decision):
        with (self.dir / "unanswered.jsonl").open("a") as f:
            f.write(json.dumps({"point": point, "question": question, "choice": decision.choice,
                                "how": decision.how, "note": decision.note}, ensure_ascii=False, default=str) + "\n")


def check(spec: dict, memory_sources=()) -> list:
    """What is wrong with the `hurm.human` part, as a list of sentences. Empty: nothing."""
    errors = []
    authorities = {a.get("id") for a in spec.get("authorities", [])}
    if not authorities:
        errors.append("human: no authority; every system has a human who holds the last word")
    held = {point for a in spec.get("authorities", []) for point in a.get("holds", [])}
    for p in spec.get("judgment_points", []):
        name = p.get("point")
        for key in ("daily_cap", "timeout_s", "on_timeout"):
            if key not in p:
                errors.append(f"judgment point {name!r}: `{key}` is missing")
        if p.get("on_timeout") not in ON_TIMEOUT:
            errors.append(f"judgment point {name!r}: on_timeout must be one of {', '.join(ON_TIMEOUT)}")
        if name not in held:
            errors.append(f"judgment point {name!r}: no authority holds it")
        if p.get("on_timeout") == "apply_rule":
            if name in NEVER_BY_RULE:
                errors.append(f"judgment point {name!r}: a rule cannot decide this; it freezes or escalates")
            rule = p.get("rule")
            if not isinstance(rule, dict) or not rule.get("choice") or not rule.get("says"):
                errors.append(f"judgment point {name!r}: apply_rule needs a rule with `choice` and `says`")
        if p.get("on_timeout") == "escalate":
            targets = p.get("escalate_to") or []
            if not targets:
                errors.append(f"judgment point {name!r}: escalate needs a non-empty escalate_to")
            for t in targets:
                if t not in authorities:
                    errors.append(f"judgment point {name!r}: escalation target {t!r} is not an authority")
    for point in NEVER_BY_RULE:
        if point not in {p.get("point") for p in spec.get("judgment_points", [])}:
            errors.append(f"human: judgment point {point!r} is not declared")
    for sid in spec.get("protected", []):
        if sid not in memory_sources:
            errors.append(f"human: protected source {sid!r} is not a memory source")
    if not spec.get("protected"):
        errors.append("human: `protected` is empty; the definition of better needs a source a human owns")
    return errors


def build(spec: dict, state_dir, answers=None, **clock) -> Human:
    return Human(spec, state_dir, answers, **clock)
