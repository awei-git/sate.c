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

from records import HumanStop, PackageError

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
    question: str = ""          # the question file it answers, or the pull request
    id: str = ""                # the decision this belongs to; `Human.answered` looks at it again later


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

        With WAIT off the question goes to the first authority who may still be asked today, once,
        and the work goes on meanwhile: the Decision is `pending` unless the answer is already
        there. Nothing escalates and no rule applies until `answered` finds the deadline passed.

        One decision has one id. Its record names the authorities it may go to, in order, the
        questions put so far, the deadline of the current one, and whether its answer was used."""
        if point not in self.points:
            raise PackageError(f"human: the package declares no judgment point {point!r}")
        p, choices = self.points[point], question.get("choices") or CHOICES.get(point, ())
        targets = self.holders(point)[:1]
        over_cap = self._count(point) >= p["daily_cap"]
        if p["on_timeout"] == "escalate":
            targets = (targets + list(p["escalate_to"]))[1 if over_cap else 0:]
        elif over_cap:
            targets = []
        self._bump(point)
        record = {"id": self._new_id(point), "point": point, "question": {**question, "choices": list(choices)},
                  "candidates": targets, "stage": -1, "asked": [], "deadline": None, "consumed": False,
                  "how": "cap_reached" if over_cap else "timeout"}
        if not targets:
            return self._settle(record)
        if not wait:
            self._next_stage(record)
            answer = self._take(self.dir / record["asked"][-1], 0)
            if answer is not None:
                return self._answered(record, answer)
            self._save_record(record)
            return Decision("pending", targets[0], "not_yet", question=record["asked"][-1], id=record["id"])
        while record["stage"] + 1 < len(targets):
            self._next_stage(record)
            answer = self._take(self.dir / record["asked"][-1], p["timeout_s"])
            if answer is not None:
                return self._answered(record, answer)
        return self._settle(record)

    def answered(self, asked: str) -> Decision | None:
        """Look once more at a decision put earlier (its id, a question file, or a pull request).
        None: still no answer to act on. A question whose deadline has passed goes on to the next
        authority, or, with none left, the point's `on_timeout` decides."""
        if asked and asked.startswith("https://"):       # a pull request or an issue
            return self._on_github(asked)
        record = self._load_record(asked) if asked else None
        if record is None:                               # a single question file
            if not asked or not (self.dir / f"{asked}.question.json").exists():
                return None
            answer = self._take(self.dir / asked, 0)
            if answer is None:
                return None
            return Decision(answer["choice"], answer["by"], "answered", answer.get("note", ""), answer.get("modified") or {}, asked)
        if record.get("decided"):
            return Decision(**record["decided"])
        for stem in record["asked"]:                     # an earlier authority may still answer
            answer = self._take(self.dir / stem, 0)
            if answer is not None:
                return self._answered(record, answer)
        if record["deadline"] is not None and self.clock() >= record["deadline"]:
            if record["stage"] + 1 < len(record["candidates"]) and self.points[record["point"]]["on_timeout"] == "escalate":
                self._next_stage(record)
                self._save_record(record)
                return None
            return self._settle(record)
        return None

    def consume(self, asked: str) -> Decision | None:
        """An answer to act on, once: what `answered` finds, unless it was used already."""
        record = self._load_record(asked) if asked else None
        decision = self.answered(asked)
        if record is None or decision is None:
            return decision
        record = self._load_record(asked)
        if record.get("consumed"):
            return None
        record["consumed"] = True
        self._save_record(record)
        return decision

    # -- the decision record

    def _new_id(self, point: str) -> str:
        return f"d{len(list(self.dir.glob('d*.decision.json'))) + 1:03d}-{point}"

    def _load_record(self, decision_id: str) -> dict | None:
        path = self.dir / f"{decision_id}.decision.json"
        return json.loads(path.read_text()) if path.exists() else None

    def _save_record(self, record: dict):
        path = self.dir / f"{record['id']}.decision.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1, default=str))
        os.replace(tmp, path)

    def _next_stage(self, record: dict):
        record["stage"] += 1
        target = record["candidates"][record["stage"]]
        record["asked"].append(self._put(record["point"], target, {**record["question"], "decision": record["id"]}).name)
        record["deadline"] = self.clock() + self.points[record["point"]]["timeout_s"]
        self._save_record(record)

    def _answered(self, record: dict, answer: dict) -> Decision:
        decision = Decision(answer["choice"], answer["by"], "answered", answer.get("note", ""),
                            answer.get("modified") or {}, record["asked"][-1], record["id"])
        record["decided"] = decision.__dict__
        self._save_record(record)
        return decision

    def _settle(self, record: dict) -> Decision:
        """Nobody answered in time, or nobody may be asked: the point's `on_timeout` decides."""
        p, asked = self.points[record["point"]], (record["asked"] or [""])[-1]
        if p["on_timeout"] == "apply_rule":
            decision = Decision(p["rule"]["choice"], "rule", record["how"], p["rule"]["says"], question=asked, id=record["id"])
        else:
            decision = Decision("freeze", "nobody", record["how"], "no human answer; frozen after " +
                                (" and ".join(record["candidates"]) or "the daily cap"), question=asked, id=record["id"])
        record["decided"] = decision.__dict__
        self._save_record(record)
        self._record(record["point"], {k: v for k, v in record["question"].items() if k != "choices"}, decision)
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

    # -- a pull request: the change, written into the package, is the question

    def via(self, point: str) -> str:
        return self.points.get(point, {}).get("via", "file")

    def submit(self, point: str, question: dict, title: str, body: str, write) -> Decision:
        """Ask POINT as a pull request. WRITE(package_dir) writes the change into a copy of the
        package and returns the paths it changed, relative to it. A question that cannot go as a
        pull request (no checkout, no `gh`, a failed push) is asked as a file instead."""
        if self.via(point) != "pull_request":
            return self.ask(point, question)
        p, owner = self.points[point], (self.holders(point) or ["nobody"])[0]
        if self._count(point) >= p["daily_cap"]:
            decision = Decision("freeze", "nobody", "cap_reached", "the daily cap", question="")
            self._record(point, question, decision)
            return decision
        try:
            url = self._pull_request(title, body, write)
        except PackageError as problem:
            print(f"human: {point} goes as a file, not a pull request: {problem}", file=sys.stderr)
            return self.ask(point, {**question, "not_a_pull_request": str(problem)})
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
        Path(f"{stem}.question.json").write_text(
            json.dumps({"point": point, "to": target, **question}, ensure_ascii=False, indent=1, default=str))
        return stem

    def _take(self, stem: Path, timeout_s: float):
        """The answer to the question at STEM, looked for until TIMEOUT_S has passed (0: once). An
        answer that cannot be acted on is no answer: it is written down as invalid, and a corrected
        answer is read again. A human may stop the run while it waits."""
        question = json.loads(Path(f"{stem}.question.json").read_text())
        point, target, path = question["point"], question["to"], Path(f"{stem}.answer.json")
        invalid = Path(f"{stem}.invalid.json")
        refused = json.loads(invalid.read_text()).get("answer") if invalid.exists() else None
        if self.answers is not None:                 # scripted: answers given with the run
            queue = self.answers.get(point) or []
            while True:
                answer = next((a for a in queue if not isinstance(a, dict) or a.get("by", target) == target), None)
                if answer is None:
                    return None
                queue.remove(answer)
                problem = self._invalid(answer, question)
                if not problem:
                    break
                invalid.write_text(json.dumps({"answer": answer, "problem": problem}, default=str))
        else:                                        # files: <stem>.answer.json, written by the human
            answer, deadline, told = None, self.clock() + timeout_s, False
            while True:
                self.check_stop(f"the question {stem.name}")
                answer, problem = self._read_answer(path, question)
                if answer is not None and answer != refused:
                    if not problem:
                        break
                    invalid.write_text(json.dumps({"answer": answer, "problem": problem}, default=str))
                    refused = answer
                if self.clock() >= deadline:
                    return None
                if not told:                         # whoever started the run sees what it waits for
                    print(f"waiting for {target}: {stem}.question.json asks, {path.name} answers "
                          f"(up to {timeout_s:g} s)", file=sys.stderr)
                    told = True
                self.sleep(min(self.poll_s, max(0.0, deadline - self.clock())))
        answer = {**answer, "by": target}
        path.write_text(json.dumps(answer, ensure_ascii=False))
        return answer

    def _read_answer(self, path: Path, question: dict) -> tuple:
        """(the answer in the file or None, what is wrong with it or None). A file that is not JSON
        is an answer that cannot be acted on, not a crash."""
        if not path.exists():
            return None, None
        text = path.read_text()
        try:
            answer = json.loads(text)
        except ValueError:
            return {"unreadable": text[:500]}, "the answer file is not JSON"
        return answer, self._invalid(answer, question)

    @staticmethod
    def _invalid(answer, question):
        if not isinstance(answer, dict):
            return "an answer is an object: {choice, note, modified}"
        if set(answer) - {"choice", "note", "modified", "by"}:
            return f"an answer has choice, note and modified; not {sorted(set(answer) - {'choice', 'note', 'modified', 'by'})}"
        if answer.get("choice") not in question["choices"]:
            return f"choice must be one of {question['choices']}"
        if "note" in answer and not isinstance(answer["note"], str):
            return "note is text"
        if "modified" in answer and not isinstance(answer["modified"], dict):
            return "modified is an object"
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


# The shape of human.yaml, checked before anything in it is read (package.py, `shape`).
SHAPE = {"authorities": [{"id": "str", "holds": ["str"]}],
         "judgment_points": [{"point": "str", "daily_cap": "int", "timeout_s": "num", "on_timeout": "str",
                              "escalate_to": ["str"], "rule": {"choice": "str", "says": "str"}, "via": "str"}],
         "protected": ["str"]}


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
