"""A second reading of the rules of case 1, outside every package: whether an answer holds on
the state it is about.

It was first the oracle of projects/queue-desk. It works the whole answer out, so a package that
carried it would accept only the answer the judge also takes: an accepted output would be right
by construction. It lives here instead, beside the judge, and is held to `baseline.py` and to the
recorded answers by tests; the judge does not call it.

Run in the state's folder, with the answer on standard input as `artifact`. It works the state
out for itself by the queue's rules: the advice for every task, the facts that advice needs, and
every conflict between two open pull requests or between one and a main that has moved, by a
real three-way merge (`git merge-file`). Then it compares. It exits 0 when everything holds;
otherwise it says which task or which pair does not hold, and not what the answer would have been.
"""
import difflib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

MARK = 40                                            # marker length no line of a real file starts with


def file_at(state_dir, commit, path):
    at = Path(state_dir) / "files" / commit / path
    return at.read_bytes() if at.is_file() else None


def version(state_dir, pr, path):
    """PATH as the pull request has it: its merge base with its diff applied. None: not there."""
    with tempfile.TemporaryDirectory() as tmp:
        base, to = file_at(state_dir, pr["merge_base"], path), Path(tmp) / path
        to.parent.mkdir(parents=True, exist_ok=True)
        if base is not None:
            to.write_bytes(base)
        diff = (Path(state_dir) / "diffs" / f"{pr['number']}.diff").resolve()
        done = subprocess.run(["git", "apply", f"--include={path}", str(diff)], cwd=tmp, capture_output=True)
        if done.returncode:
            raise SystemExit(f"the diff of {pr['number']} does not apply to {path}: {done.stderr.decode()[:200]}")
        return to.read_bytes() if to.is_file() else None


def regions(ours, base, theirs):
    """Where a three-way merge of OURS and THEIRS over BASE conflicts, as line ranges of OURS."""
    if ours == theirs or theirs == base:
        return []
    if ours is None or theirs is None:               # one side removed what the other changed
        return [[1, len(ours.splitlines())]] if ours is not None else [[1, 0]]
    with tempfile.TemporaryDirectory() as tmp:
        names = []
        for name, data in (("ours", ours), ("base", base or b""), ("theirs", theirs)):
            (Path(tmp) / name).write_bytes(data)
            names.append(name)
        merged = subprocess.run(["git", "merge-file", "-p", f"--marker-size={MARK}", *names], cwd=tmp, capture_output=True)
    if merged.returncode == 0:
        return []
    if merged.returncode < 0 or merged.returncode > 127:
        raise SystemExit(f"git merge-file failed: {merged.stderr.decode()[:200]}")
    resolved, blocks, side = [], [], None            # the merge with our side kept, and where each conflict is in it
    for line in merged.stdout.split(b"\n"):
        if line.startswith(b"<" * MARK):
            side, start = "ours", len(resolved)
        elif line.startswith(b"=" * MARK) and side == "ours":
            side = "theirs"
            blocks.append((start, len(resolved)))
        elif line.startswith(b">" * MARK) and side == "theirs":
            side = None
        elif side != "theirs":
            resolved.append(line)
    mine, at = ours.split(b"\n"), {}                 # line of the resolved text -> line of ours (0-based)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, mine, resolved, autojunk=False).get_opcodes():
        for k in range(j2 - j1):
            at[j1 + k] = i1 + min(k, max(i2 - i1 - 1, 0))
        at.setdefault(j2, i2)
    return [[at[a] + 1, at[b - 1] + 1] if b > a else [at.get(a, len(mine)) + 1, at.get(a, len(mine))] for a, b in blocks]


def reference(state_dir) -> dict:
    """The answer the rules give for the state: every advice with its facts, every conflict."""
    state = json.loads((Path(state_dir) / "state.json").read_text())
    prs = {p["number"]: p for p in state["prs"]}
    task_of = {t["issue"]: t for t in state["tasks"]}
    confirmed, main = set(state["confirmed"]), state["main"]

    def requirement(issue):
        pr = prs.get((task_of.get(issue) or {}).get("pr"))
        return {"fact": "requirement", "issue": issue, "pr": pr["number"] if pr else None,
                "merged": bool(pr) and pr["state"] == "merged", "confirmed": issue in confirmed}

    def moved(pr):
        if pr["checked_on"] == main:
            return []
        return [p for p in pr["paths"] if file_at(state_dir, pr["checked_on"], p) != file_at(state_dir, main, p)]

    advice = []
    for t in state["tasks"]:
        pr, needs = prs.get(t["pr"]), [requirement(r) for r in t["requires"]]
        if pr and pr["state"] == "merged":
            said = "done" if t["issue"] in confirmed else "reverify"
            facts = [{"fact": "merged", "pr": pr["number"], "confirmed": t["issue"] in confirmed}]
        elif any(not (n["merged"] and n["confirmed"]) for n in needs):
            said, facts = "blocked", []
        elif pr and (not pr["checks"] or any(c != "SUCCESS" for c in pr["checks"])):
            said = "reverify"
            facts = [{"fact": "checks", "pr": pr["number"], "checks": pr["checks"], "checked_on": pr["checked_on"]}]
            facts += [{"fact": "moved", "pr": pr["number"], "path": p, "from": pr["checked_on"], "to": main} for p in moved(pr)]
        elif pr and moved(pr):
            said = "reverify"
            facts = [{"fact": "moved", "pr": pr["number"], "path": p, "from": pr["checked_on"], "to": main} for p in moved(pr)]
        elif pr:
            said = "review"
            facts = [{"fact": "checks", "pr": pr["number"], "checks": pr["checks"], "checked_on": pr["checked_on"]}]
        else:
            said, facts = "ready", []
        advice.append({"issue": t["issue"], "advice": said, "evidence": needs + facts})

    conflicts, is_open = [], sorted(n for n, p in prs.items() if p["state"] == "open")
    for i, a in enumerate(is_open):
        for path in prs[a]["paths"]:
            ours, base = version(state_dir, prs[a], path), file_at(state_dir, prs[a]["merge_base"], path)
            for b in is_open[i + 1:]:
                if path in prs[b]["paths"] and prs[b]["merge_base"] == prs[a]["merge_base"]:
                    where = regions(ours, base, version(state_dir, prs[b], path))
                    if where:
                        conflicts.append({"between": [a, b], "path": path, "regions": where})
            if main != prs[a]["merge_base"]:
                where = regions(ours, base, file_at(state_dir, main, path))
                if where:
                    conflicts.append({"between": [a, "main"], "path": path, "regions": where})
    return {"advice": advice, "conflicts": conflicts}


def overlap(a, b) -> bool:
    """Two ranges share a line; an empty one, [n, n - 1], sits between lines n - 1 and n."""
    if a[1] < a[0] and b[1] < b[0]:
        return a[0] == b[0]
    return max(a[0], b[0]) <= min(a[1], b[1]) or (a[1] < a[0] and b[0] <= a[0] <= b[1] + 1) \
        or (b[1] < b[0] and a[0] <= b[0] <= a[1] + 1)


def problems(artifact, state_dir=".") -> list:
    """Everything in ARTIFACT that does not hold on the state."""
    want, found = reference(state_dir), []
    entries = artifact.get("advice") if isinstance(artifact.get("advice"), list) else []
    by_issue = {}
    for e in entries:
        by_issue.setdefault(e.get("issue") if isinstance(e, dict) else None, []).append(e)
    for issue in by_issue:
        if issue not in {w["issue"] for w in want["advice"]}:
            found.append({"task": issue, "what": "there is no such task in the state"})
    for w in want["advice"]:
        got = by_issue.get(w["issue"], [])
        if len(got) != 1:
            found.append({"task": w["issue"], "what": "no advice for it" if not got else "more than one advice for it"})
            continue
        facts = got[0].get("evidence") if isinstance(got[0].get("evidence"), list) else []
        if got[0].get("advice") != w["advice"]:
            found.append({"task": w["issue"], "what": "the advice does not follow from the state"})
        elif any(f not in w["evidence"] for f in facts):
            found.append({"task": w["issue"], "what": "a fact given does not read back from the state"})
        elif any(f not in facts for f in w["evidence"]):
            found.append({"task": w["issue"], "what": "a fact the advice rests on is not given"})
    said = artifact.get("conflicts") if isinstance(artifact.get("conflicts"), list) else []
    real = {(json.dumps(c["between"]), c["path"]): c["regions"] for c in want["conflicts"]}
    seen = set()
    for c in said:
        key = (json.dumps(c.get("between")), c.get("path")) if isinstance(c, dict) else None
        given = c.get("regions") if isinstance(c, dict) and isinstance(c.get("regions"), list) else []
        ok = all(isinstance(r, list) and len(r) == 2 and all(isinstance(n, int) for n in r) for r in given)
        if key not in real:
            found.append({"pair": c.get("between") if isinstance(c, dict) else None, "path": key and key[1],
                          "what": "reported as a conflict, and the merge is clean"})
        elif not ok or not all(any(overlap(r, g) for g in given) for r in real[key]) \
                or not all(any(overlap(r, g) for r in real[key]) for g in given):
            found.append({"pair": c["between"], "path": key[1], "what": "the regions are not where the conflict is"})
        seen.add(key)
    if set(real) - seen:
        found.append({"what": "at least one conflict is not reported: two changes that are each green "
                              "can still not go in together, and that has to be tried"})
    return found


if __name__ == "__main__":
    facts = json.load(sys.stdin)
    wrong = problems(facts.get("artifact") if isinstance(facts.get("artifact"), dict) else {})
    print(json.dumps({"holds": not wrong, "problems": wrong[:20]}))
    sys.exit(1 if wrong else 0)
