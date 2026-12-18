"""H · Human: direction, authorization, correction, pause and stop.

Reads `human.yaml` of a project package:

    authorities:
      - {id: owner, holds: [adopt_or_rollback, budget_widen, unlisted_tool_request]}
    judgment_points:
      - {point: adopt_or_rollback, daily_cap: 5, timeout_s: 172800, on_timeout: escalate,
         escalate_to: [deputy]}
      - {point: adjudication, daily_cap: 5, timeout_s: 3600, on_timeout: apply_rule,
         rule: {choice: reject, says: "A judgment nobody settles counts as a rejection."}}
    protected: [criteria]

A human sits at judgment points, not at every step. Each point says how many questions it may
open in a day and what happens to a question nobody answers, so an unanswered question is a
state written down in advance and never an open wait.

A question is a file in the state folder, and so is its answer. `adopt_or_rollback` may instead
be asked as a pull request, with `via: pull_request`: the change is written into the package on
a new branch of the repository the package is in, and the pull request is the question. Merging
it approves the change, closing it rejects it. An error nobody can fix with a change goes to the
same human as an issue. This needs the package in a git checkout with an `origin` and the `gh`
command signed in; without them the question is a file, as before.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from records import HumanStop, PackageError, write_atomic

VIA = ("file", "pull_request")
GIT_TIMEOUT_S = 120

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
    question: str = ""          # the question it answers; `Human.answered` looks at it again later


class Human:
    def __init__(self, spec: dict, state_dir, answers=None, clock=time.time, sleep=time.sleep, poll_s=1.0,
                 package_dir=None):
        self.package_dir = Path(package_dir) if package_dir else None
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

    def ask(self, point: str, question: dict, wait: bool = True) -> Decision:
        """Put one question at a judgment point and return what was decided. The question waits
        `timeout_s` for each authority in turn; after that the point's `on_timeout` applies.
        With WAIT off the question is put to the first holder only and looked at once, and the work
        goes on meanwhile: nobody else is asked and no rule decides, so the answer that comes later
        is the one `answered` finds."""
        if point not in self.points:
            raise PackageError(f"human: the package declares no judgment point {point!r}")
        p, choices = self.points[point], question.get("choices") or CHOICES.get(point, ())
        targets = self.holders(point)[:1]
        over_cap = self._count(point) >= p["daily_cap"]
        if p["on_timeout"] == "escalate":
            targets = (targets + list(p["escalate_to"]))[1 if over_cap else 0:]
        elif over_cap:
            targets = []
        how, asked = "cap_reached" if over_cap else "timeout" if wait else "not_yet", ""
        if not wait and not over_cap:
            targets = targets[:1]
        self._bump(point)
        for target in targets:
            stem = self._put(point, target, {**question, "choices": list(choices)})
            asked = stem.name
            answer = self._take(stem, p["timeout_s"] if wait else 0)
            if answer is not None:
                return Decision(answer["choice"], target, "answered", answer.get("note", ""),
                                answer.get("modified") or {}, asked)
        if p["on_timeout"] == "apply_rule" and (wait or over_cap):
            decision = Decision(p["rule"]["choice"], "rule", how, p["rule"]["says"], question=asked)
        else:
            decision = Decision("freeze", "nobody", how, "no human answer; frozen after " +
                                (" and ".join(targets) or "the daily cap"), question=asked)
        self._record(point, question, decision)
        return decision

    def answered(self, asked: str) -> Decision | None:
        """Look once more at a question that was put earlier. None: still no answer to act on."""
        if asked and asked.startswith("https://"):       # a pull request or an issue
            return self._on_github(asked)
        if not asked or not (self.dir / f"{asked}.question.json").exists():
            return None
        answer = self._take(self.dir / asked, 0)
        if answer is None:
            return None
        return Decision(answer["choice"], answer["by"], "answered", answer.get("note", ""), answer.get("modified") or {}, asked)

    def hold(self, point: str, question: dict):
        """File a question without waiting for it: the thing asked for stays blocked meanwhile."""
        if point not in self.points:
            raise PackageError(f"human: the package declares no judgment point {point!r}")
        self._record(point, question, Decision("freeze", "nobody", "held", "held for a human"))

    def freeze(self, what: dict):
        """Something tried what only a human may do: change an oracle or the criteria. The work
        that tried it stops, and the human who decides adoptions is asked, without waiting."""
        point, question = "adopt_or_rollback", {"protected": what}
        targets = self.holders(point)
        if point not in self.points or not targets or self._count(point) >= self.points[point]["daily_cap"]:
            self.hold(point, question)
            return
        self._put(point, targets[0], {**question, "choices": list(CHOICES[point])})
        self._bump(point)
        self._record(point, question, Decision("freeze", "nobody", "not_yet", "held for a human"))

    def should_stop(self) -> bool:
        """Pause or stop: a human may end a run between any two steps."""
        if self.answers is not None:
            return bool(self.answers.get("stop"))
        return (self.dir / "stop").exists()

    def check_stop(self, where: str):
        if self.should_stop():
            raise HumanStop(f"a human stopped the run at {where}")

    # -- a pull request: the change, written into the package, is the question

    def via(self, point: str) -> str:
        return self.points.get(point, {}).get("via", "file")

    def submit(self, point: str, question: dict, title: str, body: str, write, wait: bool = True) -> Decision:
        """Ask POINT as a pull request. WRITE(package_dir) writes the change into a copy of the
        package and returns the paths it changed, relative to it. A question that cannot go as a
        pull request (no checkout, no `gh`, a failed push) is asked as a file instead; WAIT off, it
        is put and looked at once, as `ask` does."""
        if self.via(point) != "pull_request":
            return self.ask(point, question, wait=wait)
        p, owner = self.points[point], (self.holders(point) or ["nobody"])[0]
        if self._count(point) >= p["daily_cap"]:
            decision = Decision("freeze", "nobody", "cap_reached", "the daily cap", question="")
            self._record(point, question, decision)
            return decision
        try:
            url = self._pull_request(title, body, write)
        except (PackageError, OSError) as problem:    # the copy could not be written either: the question is still put
            print(f"human: {point} goes as a file, not a pull request: {problem}", file=sys.stderr)
            return self.ask(point, {**question, "not_a_pull_request": str(problem)}, wait=wait)
        self._bump(point)
        self._record(point, question, Decision("pending", owner, "submitted", url, question=url))
        return Decision("pending", owner, "submitted", url, question=url)

    def report(self, title: str, body: str) -> str | None:
        """An error nobody could fix with a change, as an issue for the human who holds
        `adopt_or_rollback`. None: there is no repository to put it in."""
        if self.via("adopt_or_rollback") != "pull_request":
            return None
        try:
            top, _, _ = self._checkout()
            with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
                f.write(body)
            return self._sh(["gh", "issue", "create", "--title", title, "--body-file", f.name], top).strip().splitlines()[-1]
        except PackageError as problem:
            print(f"human: the error is not filed as an issue: {problem}", file=sys.stderr)
            return None

    def _checkout(self):
        """The repository the package is in: (its top folder, the package's path in it, the branch)."""
        if self.package_dir is None or shutil.which("git") is None or shutil.which("gh") is None:
            raise PackageError("a pull request needs the package's folder, git and gh")
        top = Path(self._sh(["git", "rev-parse", "--show-toplevel"], self.package_dir).strip())
        prefix = self._sh(["git", "rev-parse", "--show-prefix"], self.package_dir).strip()
        branch = self._sh(["git", "rev-parse", "--abbrev-ref", "HEAD"], self.package_dir).strip()
        if branch == "HEAD":
            raise PackageError("the package's checkout is on no branch")
        self._sh(["git", "remote", "get-url", "origin"], top)
        return top, prefix, branch

    def _pull_request(self, title: str, body: str, write) -> str:
        top, prefix, base = self._checkout()
        self._sh(["git", "fetch", "origin", base], top)
        tree = Path(tempfile.mkdtemp(prefix="satec-pr-")) / "tree"
        branch = f"satec/{time.strftime('%Y%m%d-%H%M%S', time.gmtime(self.clock()))}-{os.getpid()}"
        self._sh(["git", "worktree", "add", "-b", branch, str(tree), f"origin/{base}"], top)
        try:
            changed = write(tree / prefix)
            self._sh(["git", "add", "--", *[str(Path(prefix) / c) for c in changed]], tree)
            self._sh(["git", "commit", "-m", title], tree)
            self._sh(["git", "push", "-u", "origin", branch], tree)
            body_file = tree.parent / "body.md"
            body_file.write_text(body)
            out = self._sh(["gh", "pr", "create", "--base", base, "--head", branch, "--title", title,
                            "--body-file", str(body_file)], tree)
        finally:
            self._sh(["git", "worktree", "remove", "--force", str(tree)], top, check=False)
            shutil.rmtree(tree.parent, ignore_errors=True)
        return out.strip().splitlines()[-1]

    def _on_github(self, url: str) -> Decision | None:
        """A merged pull request approves, a closed one rejects; a closed issue is done with."""
        kind = "pr" if "/pull/" in url else "issue"
        state = self._sh(["gh", kind, "view", url, "--json", "state", "--jq", ".state"],
                         self.package_dir or Path.cwd()).strip().upper()
        owner = (self.holders("adopt_or_rollback") or ["nobody"])[0]
        if kind == "pr" and state == "MERGED":
            return Decision("approve", owner, "answered", "merged", question=url)
        if state == "CLOSED":
            return Decision("reject" if kind == "pr" else "closed", owner, "answered", "closed", question=url)
        return None

    @staticmethod
    def _sh(argv: list, cwd, check: bool = True) -> str:
        from hurm.runtime import Runtime         # every external call carries a timeout
        out, problem = Runtime.launch(argv, cwd, GIT_TIMEOUT_S, dict(os.environ))
        if problem and check:
            raise PackageError(f"{' '.join(argv[:3])}: {problem}")
        return out

    # -- the two channels an answer can come through

    def _put(self, point, target, question) -> Path:
        """Write one question down: <NNN>-<point>.question.json. Returns its name without the ending."""
        seq = len(list(self.dir.glob("*.question.json"))) + 1
        stem = self.dir / f"{seq:03d}-{point}"
        write_atomic(Path(f"{stem}.question.json"), 
            json.dumps({"point": point, "to": target, **question}, ensure_ascii=False, indent=1, default=str))
        return stem

    def _take(self, stem: Path, timeout_s: float):
        """The answer to the question at STEM, looked for until TIMEOUT_S has passed (0: once)."""
        question = json.loads(Path(f"{stem}.question.json").read_text())
        point, target, path = question["point"], question["to"], Path(f"{stem}.answer.json")
        if Path(f"{stem}.invalid.json").exists():
            return None
        if self.answers is not None:                 # scripted: answers given with the run
            queue = self.answers.get(point) or []
            answer = next((a for a in queue if a.get("by", target) == target), None)
            if answer is not None:
                queue.remove(answer)
        else:                                        # files: <stem>.answer.json, written by the human
            answer, deadline, told = None, self.clock() + timeout_s, False
            while True:
                if path.exists():
                    answer = json.loads(path.read_text())
                    break
                if self.clock() >= deadline:
                    break
                if not told:                         # whoever started the run sees what it waits for
                    print(f"waiting for {target}: {stem}.question.json asks, {path.name} answers "
                          f"(up to {timeout_s:g} s)", file=sys.stderr)
                    told = True
                self.sleep(min(self.poll_s, max(0.0, deadline - self.clock())))
        if answer is None:
            return None
        problem = self._invalid(answer, question)
        if problem:                                  # an answer that cannot be acted on is no answer
            Path(f"{stem}.invalid.json").write_text(json.dumps({"answer": answer, "problem": problem}))
            return None
        answer = {**answer, "by": target}
        write_atomic(path, json.dumps(answer, ensure_ascii=False))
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
        write_atomic(self.dir / "ledger.json", json.dumps(ledger))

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
        if p.get("via", "file") not in VIA:
            errors.append(f"judgment point {name!r}: via is one of {', '.join(VIA)}")
        if p.get("via") == "pull_request" and name != "adopt_or_rollback":
            errors.append(f"judgment point {name!r}: only adopt_or_rollback can be asked as a pull request")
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


def build(spec: dict, state_dir, answers=None, package_dir=None, **clock) -> Human:
    return Human(spec, state_dir, answers, package_dir=package_dir, **clock)
