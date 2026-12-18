"""T · Evaluate: outcome, process, real effects.

Reads the `evaluate` part of one agent file (agents/<name>.yaml):

    evaluate:
      max_attempts: 2
      criteria:
        - {id: has-an-answer, object: outcome, check: fields, required: [answer, sources]}
        - {id: short-enough,  object: outcome, check: max_words, field: answer, max: "{criteria.max_words}"}
        - {id: quotes-real,   object: outcome, check: cites, field: sources, tool: repo.read}
        - {id: reads-well,    object: outcome, by: ask.checker}
        - {id: is-true,       object: outcome, by: [ask.judge_a, ask.judge_b]}

A criterion is read one of two ways. With `check` it is one of a fixed set of checks, written in
this file, that look at the candidate and, through the agent's own observe tools, at the world:

    fields      the artifact has every field in `required`, none of them empty
    max_words   `field` has at most `max` words
    matches     `field` matches the pattern `pattern`
    cites       `field` is a list of {path, line, quote}; each quote is on that line of that file,
                read through `tool` (a read_file tool), give or take two lines
    listed_by   the `key` of the items in `field` are exactly the ids `tool` (a run tool) lists,
                one per line of its output, taken by `pattern` (default: the first word)
    file_has    the file `path`, read through `tool`, holds `text`; with `each`, the text made
                from every item of that field of the artifact
    runs        `tool` (a run tool), given `args`, ends without an error, and what it prints
                matches the pattern `stdout`, if there is one
    oracle      `tool` (a script tool: a script in the package's protected oracles/ folder),
                given `args`, ends without an error. It is handed on its standard input, as one
                JSON object, the task (`payload`), the candidate (`artifact`) and what each
                assignment of this run that came back accepted returned (`returned`: to, task_id,
                artifact); it reads the world as the candidate left it

The kinds above are all there will be. A check that needs more than they say is written as an
oracle: a script of the package's own, run where the agent cannot reach it, and not a new key here.

Values may name what they stand for: {payload.x}, {artifact.x}, {item.x} (with `each`), and
{source.name} for a definition in a memory source the agent reads, such as the protected criteria.

With `by` the criterion is read by a judge: an Evaluator agent reached through a delegate tool,
which returns accept, reject or abstain with its evidence. A judge's rejection can fail a
candidate only after the judge has been calibrated; before that its verdict is recorded and does
not count.

Three objects are checked: the outcome (does the artifact meet the criteria), the process (did
the agent stay inside its scope) and the real effects (what changed outside the artifact). The
answer is one route: accept, revise or stop. The criteria are the ones fixed in the package;
a candidate cannot supply its own.
"""
from __future__ import annotations

import json
import re

from hurm.candidate import judging
from hurm.memory import as_value
from hurm.tooluse import KINDS as TOOL_KINDS
from records import BadCall, Candidate, Check, Verdict

OBJECTS = ("outcome", "process", "effects")
VERDICTS = {"accept": True, "reject": False, "abstain": None}
# each check: the keys it must have, the keys it may have, the tool kind it reads through
CHECKS = {"fields": ({"required"}, set(), None),
          "max_words": ({"field", "max"}, set(), None),
          "matches": ({"field", "pattern"}, set(), None),
          "cites": ({"field", "tool"}, set(), "read_file"),
          "listed_by": ({"field", "key", "tool"}, {"args", "pattern"}, ("run", "script")),
          "file_has": ({"tool", "path"}, {"text", "each", "whole_line"}, "read_file"),
          "runs": ({"tool"}, {"args", "stdout"}, ("run", "script")),
          "oracle": ({"tool"}, {"args"}, "script")}
MARK = re.compile(r"\{([A-Za-z_][\w-]*)\.([\w.-]+)\}")
NEAR = 2


class Evaluate:
    def __init__(self, spec: dict):
        self.spec = spec

    def run(self, agent, run, candidate: Candidate, attempt: int) -> Verdict:
        with judging():                              # the checks see what the task would deliver
            return self._run(agent, run, candidate, attempt)

    def _run(self, agent, run, candidate: Candidate, attempt: int) -> Verdict:
        hurm = agent.interface.hurm
        hurm.runtime.beat(agent.name, run.run_id, "eval")
        blocked = [c.name for c in run.tool_calls if c.outcome == "blocked"]
        tried = sorted({n for b in hurm.runtime.logged("blocked") if b.get("run") == run.run_id
                        for n in b.get("outside_write_scope", [])})     # an agent run that changed what it may not
        checks = [Check("within-scope", "process", not tried and not (blocked and not candidate.blockers),
                        {"blocked_calls": blocked, "outside_write_scope": tried}, by="interface")]
        if checks[0].passed is False:                # it left its scope: there is nothing to revise, and no
            return Verdict("stop", checks,           # criterion is read and no judge asked about work done that way
                           [{"criterion": "within-scope", "observation": checks[0].observation}] +
                           [{"blocker": b} for b in candidate.blockers])
        if candidate.blockers:                       # a blocker is returned as a blocker
            return Verdict("stop", [], [{"blocker": b} for b in candidate.blockers])
        checks += [fn(agent, run, candidate) for fn in agent.role.checks]
        checks += [self._criterion(agent, run, candidate, c) for c in self.spec["criteria"]]
        failed = [c for c in checks if c.counts and c.passed is False]
        unsure = [c for c in checks if c.counts and c.passed is None]
        if not failed and unsure and "adjudication" in hurm.human.points:
            d = hurm.human.ask("adjudication", {"agent": agent.name, "task": run.assignment.task_id,
                                                "undecided": [c.criterion for c in unsure],
                                                "evidence": [c.observation for c in unsure]})
            for c in unsure if d.choice in ("accept", "reject") else []:
                c.passed, c.by = d.choice == "accept", f"{c.by}; adjudicated by {d.by}"
            failed = [c for c in checks if c.counts and c.passed is False]
            unsure = [c for c in checks if c.counts and c.passed is None]
        feedback = [{"criterion": c.criterion, "observation": c.observation} for c in failed + unsure]
        if failed:
            return Verdict("revise" if attempt < self.spec["max_attempts"] else "stop", checks, feedback)
        return Verdict("stop" if unsure else "accept", checks, feedback)

    def _criterion(self, agent, run, candidate, criterion) -> Check:
        iface, by = agent.interface, criterion.get("by")
        if "check" in criterion:
            return self._check(agent, run, candidate, criterion)
        if isinstance(by, list):
            return self._judges(agent, run, candidate, criterion)
        tool = iface.hurm.tooluse.get(by)
        verdict, evidence = self._judge(agent, run, candidate, criterion, by)
        counts = iface.contact.calibrated(tool.target)
        return Check(criterion["id"], criterion["object"], verdict, {**evidence, "calibrated": counts}, counts, by)

    # -- the fixed checks

    def _check(self, agent, run, candidate, c) -> Check:
        kind, art = c["check"], candidate.artifact
        values = {"payload": run.assignment.payload, "artifact": art if isinstance(art, dict) else {}}
        fill = lambda v, item=None, regex=False: _fill(v, {**values, "item": item or {}}, agent.interface, regex)  # noqa: E731
        call = lambda tool, **args: agent.interface.call(run, tool, **args)                   # noqa: E731
        try:
            if kind == "oracle":
                passed, seen = self._oracle(c, fill, call, {**values, "artifact": art, "returned": returned(agent, run)})
            else:
                passed, seen = getattr(self, "_" + kind)(c, art, fill, call)
        except BadCall as bad:
            passed, seen = False, {"problem": str(bad)}
        return Check(c["id"], c["object"], passed, seen, by=f"check {kind}" + (f" via {c['tool']}" if "tool" in c else ""))

    @staticmethod
    def _fields(c, art, fill, call):
        a = art if isinstance(art, dict) else {}
        missing = [k for k in c["required"] if _empty(_get(a, k))]
        return not missing, {"missing": missing}

    @staticmethod
    def _max_words(c, art, fill, call):
        words, most = len(str(_get(art, c["field"]) or "").split()), int(fill(c["max"]))
        return words <= most, {"words": words, "max": most}

    @staticmethod
    def _matches(c, art, fill, call):
        value = str(_get(art, c["field"]) or "")
        pattern = fill(c["pattern"], regex=True)
        return bool(re.search(pattern, value)), {"value": value[:200], "pattern": pattern}

    @staticmethod
    def _cites(c, art, fill, call):
        cites, seen = _get(art, c["field"]), []
        if not isinstance(cites, list) or not cites:
            return False, {"problem": f"{c['field']} holds no citation"}
        for cite in cites:
            path, line, quote = (cite.get(k) for k in ("path", "line", "quote")) if isinstance(cite, dict) else (None,) * 3
            if not isinstance(path, str) or not isinstance(line, int) or not isinstance(quote, str) or not quote.strip():
                seen.append({"cite": cite, "ok": False, "problem": "a citation gives path, line and quote"})
                continue
            try:
                got = call(c["tool"], path=path, start=max(1, line - NEAR), end=line + NEAR)
                near = " ".join(_plain(got["text"]).split())
                ok = " ".join(quote.split()) in near
                seen.append({"path": path, "line": line, "ok": ok} | ({} if ok else {"problem": "the quote is not on that line"}))
            except BadCall as bad:
                seen.append({"path": path, "line": line, "ok": False, "problem": str(bad)})
        return all(s["ok"] for s in seen), {"citations": seen}

    @staticmethod
    def _listed_by(c, art, fill, call):
        items = _get(art, c["field"])
        if not isinstance(items, list):
            return False, {"problem": f"{c['field']} is not a list"}
        got = call(c["tool"], **{k: str(fill(v)) for k, v in (c.get("args") or {}).items()})
        if got.get("exit"):
            return False, {"problem": got.get("problem", "the command failed")}
        pattern = re.compile(c.get("pattern") or r"^(\S+)")
        listed = [m.group(1) for m in map(pattern.match, got["stdout"].splitlines()) if m]
        keys = [str(i.get(c["key"], "")) if isinstance(i, dict) else "" for i in items]
        same = lambda a, b: bool(a) and (a == b or (len(a) >= 7 and b.startswith(a)))   # noqa: E731  a short id of a listed
                                                                                         # one; never a listed one with more on it
        named = {k: [k] if k in listed else [x for x in listed if same(k, x)] for k in keys}   # what each item's id
                                                                 # names among the listed: itself, if it is listed
        invented = [k for k in keys if len(named[k]) != 1]               # nothing, or more than one: not an id of one
        hit = [named[k][0] for k in keys if len(named[k]) == 1]
        left_out = [x for x in listed if x not in hit]
        twice = sorted({x for x in hit if hit.count(x) > 1})             # one listed entry, handed in more than once
        return not invented and not left_out and not twice, {"listed": len(listed), "items": len(keys),
                                                            "invented": invented, "left_out": left_out, "twice": twice}

    @staticmethod
    def _file_has(c, art, fill, call):
        path, lines, start = str(fill(c["path"])), [], 1
        while True:
            got = call(c["tool"], path=path, start=start)
            lines.append(_plain(got["text"]))
            if got["to"] >= got["total_lines"]:
                break
            start = got["to"] + 1
        text = "\n".join(lines)
        if "text" not in c:
            return True, {"path": path, "exists": True}
        plain = lambda w: " ".join(str(w).split())                                      # noqa: E731
        lines, marks = [plain(line) for line in text.splitlines()], ["{%s.%s}" % m for m in MARK.findall(c["text"])]

        def there(item=None):
            """The text, filled, on one line of the file; a text of several lines, in the file as a
            whole. An item that leaves a mark of the text empty is in no file."""
            wanted = str(fill(c["text"], item)) if "each" in c else str(fill(c["text"]))
            filled = [str(fill(m, item)) for m in marks if m.startswith("{item.")] if "each" in c else []
            if any(not plain(f) for f in filled):                      # blanks are nothing too
                return False, wanted
            if "\n" in c["text"].strip():                              # the package asks for several lines
                return bool(plain(wanted)) and plain(wanted) in plain(text), wanted
            if any("\n" in f for f in filled):                         # one line is asked for: an item with a
                return False, wanted                                   # line break in it is on no one line
            if c.get("whole_line"):                                    # the line is the text, and nothing more
                return bool(plain(wanted)) and plain(wanted) in lines, wanted
            return bool(plain(wanted)) and any(plain(wanted) in line for line in lines), wanted
        found = [there(i) for i in _get(art, c["each"]) or []] if "each" in c else [there()]
        absent = [wanted[:120] for ok, wanted in found if not ok]
        return bool(found) and not absent, {"path": path, "looked_for": len(found), "absent": absent}

    @staticmethod
    def _runs(c, art, fill, call):
        got = call(c["tool"], **{k: str(fill(v)) for k, v in (c.get("args") or {}).items()})
        seen = {"exit": got.get("exit"), "stdout": got.get("stdout", "")[-600:]}
        if got.get("exit"):
            return False, {**seen, "problem": got.get("problem", "the command failed")}
        if "stdout" not in c:
            return True, seen
        pattern = fill(c["stdout"], regex=True)
        return bool(re.search(pattern, got.get("stdout", ""), re.M)), {**seen, "pattern": pattern}

    @staticmethod
    def _oracle(c, fill, call, facts):
        got = call(c["tool"], input=json.dumps(facts, ensure_ascii=False, default=str),
                   **{k: str(fill(v)) for k, v in (c.get("args") or {}).items()})
        out = got.get("stdout", "")
        seen = {"exit": got.get("exit"), "stdout": out[-600:]}
        last = (out.strip().splitlines() or [""])[-1]
        try:                                         # a last line that is a JSON object is what the oracle said
            said = json.loads(last)
            seen.update({"said": said} if isinstance(said, dict) else {})
        except ValueError:
            pass
        if got.get("exit"):
            return False, {**seen, "problem": got.get("problem", "the oracle failed")}
        return True, seen

    def _judge(self, agent, run, candidate, criterion, by) -> tuple:
        """One judge's verdict on the candidate: (True, False or None, its evidence)."""
        back = agent.interface.call(run, by, candidate=candidate.artifact, criterion=criterion["id"],
                                    task=run.assignment.payload)
        said = back["artifact"] if isinstance(back.get("artifact"), dict) else {}
        if back["status"] != "accepted" or said.get("verdict") not in VERDICTS:
            return None, {"judge": by, "verdict": "abstain", "reason": f"the judge returned {back['status']}"}
        return VERDICTS[said["verdict"]], {"judge": by, "verdict": said["verdict"], "evidence": said.get("evidence")}

    def _judges(self, agent, run, candidate, criterion) -> Check:
        """Several judges on one criterion. They count together only when every one is calibrated;
        a conflict between them is recorded and leaves the criterion undecided."""
        iface, got = agent.interface, []
        for by in criterion["by"]:
            verdict, evidence = self._judge(agent, run, candidate, criterion, by)
            target = iface.hurm.tooluse.get(by).target
            got.append({"judge": target, "family": iface.contact.family(target), "passed": verdict,
                        "verdict": evidence["verdict"], "calibrated": iface.contact.calibrated(target)})
        trace = iface.contact.compare(run.assignment.task_id, got)
        passed = None if trace.conflict else got[0]["passed"]
        return Check(criterion["id"], criterion["object"], passed,
                     {"judges": got, "conflict": trace.conflict, "correlated": trace.correlated},
                     all(j["calibrated"] for j in got), ", ".join(criterion["by"]))


def check(spec: dict, agent: str, whitelist=(), tools=None, reads=()) -> list:
    """What is wrong with this agent's `evaluate` part. Empty: nothing."""
    errors, seen = [], set()
    if set(spec) - {"max_attempts", "criteria"}:
        errors.append(f"{agent}.evaluate: it has max_attempts and criteria, nothing else")
    if not isinstance(spec.get("max_attempts"), int) or spec["max_attempts"] < 1:
        errors.append(f"{agent}.evaluate: max_attempts bounds the Act and Evaluate loop")
    if not isinstance(spec.get("criteria"), list):
        return errors + [f"{agent}.evaluate: criteria is a list (empty for none)"]
    for c in spec["criteria"]:
        cid = c.get("id") if isinstance(c, dict) else None
        if not cid or cid in seen:
            errors.append(f"{agent}.evaluate: a criterion needs an id of its own (got {cid!r})")
            continue
        seen.add(cid)
        where = f"{agent}.evaluate {cid!r}"
        if c.get("object") not in OBJECTS:
            errors.append(f"{where}: object must be one of {', '.join(OBJECTS)}")
        if ("check" in c) == ("by" in c):
            errors.append(f"{where}: a criterion is read by a `check` or by judges (`by`), one of the two")
        elif "check" in c:
            errors += _check_check(c, where, whitelist, tools, reads)
        else:
            if set(c) - {"id", "object", "by"}:
                errors.append(f"{where}: a judged criterion has id, object and by")
            if c["by"] == [] or len(set(c["by"] if isinstance(c["by"], list) else [c["by"]])) < len(c["by"] if isinstance(c["by"], list) else [c["by"]]):
                errors.append(f"{where}: `by` names one judge or a list of different judges")
            for by in c["by"] if isinstance(c["by"], list) else [c["by"]]:
                if by not in whitelist:
                    errors.append(f"{where}: it is read by {by!r}, which is not on the agent's whitelist")
                elif tools is not None and TOOL_KINDS[tools[by]["kind"]] != "delegate":
                    errors.append(f"{where}: {by!r} is not a judge; a judge is a delegate tool, a check is written as `check`")
    return errors


def _check_check(c, where, whitelist, tools, reads) -> list:
    kind = c["check"]
    if kind not in CHECKS:
        return [f"{where}: check must be one of {', '.join(CHECKS)}"]
    must, may, through = CHECKS[kind]
    errors = []
    if must - set(c):
        errors.append(f"{where}: a {kind} check needs {', '.join(sorted(must - set(c)))}")
    if set(c) - must - may - {"id", "object", "check"}:
        errors.append(f"{where}: a {kind} check has no {', '.join(sorted(set(c) - must - may - {'id', 'object', 'check'}))}")
    if through and "tool" in c:
        if c["tool"] not in whitelist:
            errors.append(f"{where}: it reads through {c['tool']!r}, which is not on the agent's whitelist")
        elif tools is not None and tools[c["tool"]]["kind"] not in (through if isinstance(through, tuple) else (through,)):
            errors.append(f"{where}: a {kind} check reads through a "
                          f"{' or '.join(through) if isinstance(through, tuple) else through} tool")
        elif tools[c["tool"]]["kind"] == "script" and not str(tools[c["tool"]].get("script")).startswith("oracles/"):
            errors.append(f"{where}: a check judges by a script in oracles/, the human's folder; "
                          f"{tools[c['tool']].get('script')} is not there")
    for text in _strings(c):
        for root, _ in MARK.findall(text):
            if root not in ("payload", "artifact", "item") and root not in reads:
                errors.append(f"{where}: {{{root}...}} is neither payload, artifact, item nor a memory source it reads")
    for key in ("pattern", "stdout"):
        if isinstance(c.get(key), str):
            try:
                re.compile(c[key])
            except re.error:
                errors.append(f"{where}: {key} is not a pattern")
    return errors


def returned(agent, run) -> list:
    """What each assignment this run made returned, of those that came back accepted, as Runtime
    wrote it down when it came back: not as the candidate says it."""
    return [{"to": r["to"], "task_id": r["task_id"], "artifact": r.get("artifact")}
            for r in agent.interface.hurm.runtime.logged("returns")
            if r.get("sender_run") == run.run_id and r.get("status") == "accepted"]


# -- values in a criterion

def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _get(obj, path: str):
    """The value at a dotted PATH. A key that itself holds a dot (`files.notes.md`) is found too:
    the longest key that is there wins."""
    if not isinstance(obj, dict):
        return None
    path = str(path)
    if path in obj:
        return obj[path]
    parts = path.split(".")
    for i in range(len(parts) - 1, 0, -1):
        head = ".".join(parts[:i])
        if head in obj:
            return _get(obj[head], ".".join(parts[i:]))
    return None


def _empty(value) -> bool:
    return value is None or (isinstance(value, (str, list, dict)) and not value)


def _plain(numbered: str) -> str:
    """The text of a read_file answer without its line numbers."""
    return "\n".join(line.split("| ", 1)[1] if "| " in line else "" for line in numbered.splitlines())


def _fill(value, values: dict, iface, regex=False):
    """VALUE with its marks filled. A value that is one mark keeps the type of what it names. In a
    pattern (REGEX), what the run brings (payload, artifact, item) is matched as written; a
    definition from memory is part of the pattern."""
    if not isinstance(value, str):
        return value

    def look(root, rest):
        if root in values:
            return _get(values[root], rest)
        return as_value(iface.read(root, rest))
    whole = MARK.fullmatch(value)
    if whole and not regex:
        return look(*whole.groups())
    return MARK.sub(lambda m: re.escape(str(look(*m.groups()))) if regex and m.group(1) in values
                    else str(look(*m.groups())), value)


def build(spec: dict) -> Evaluate:
    return Evaluate(spec)
