"""The oracle of queue-desk as first built: whether an answer is whole and says nothing the state
does not bear out.

Run in the state's folder, with the answer on standard input as `artifact`. It checks the form
of the answer, that every task of the state has exactly one advice, and that every fact given
reads back from state.json and the files beside it. A conflict must name two open pull requests
that both change the path (or one and a main that has moved) and give regions that lie in the
file.

It does not work out what the advice should be, and it merges nothing: whether the advice
follows from the rules and whether the conflicts reported are all there are is for the judge of
the benchmark, outside the package (bench/case1). An answer it accepts can still be wrong.
"""
import json
import sys
from pathlib import Path

ADVICE = ("done", "review", "blocked", "ready", "reverify")
# the kinds of fact each advice may rest on, besides one requirement fact for every requirement
KINDS = {"done": {"merged"}, "review": {"checks"}, "blocked": set(), "ready": set(),
         "reverify": {"merged", "checks", "moved"}}


def file_at(state_dir, commit, path):
    at = Path(state_dir) / "files" / str(commit) / str(path)
    return at.read_bytes() if at.is_file() else None


def lines_of(state_dir, pr, path):
    """How many lines PATH may have on the pull request's side: at most its merge base's plus what its diff adds."""
    base = file_at(state_dir, pr["merge_base"], path) or b""
    diff = Path(state_dir) / "diffs" / f"{pr['number']}.diff"
    added = sum(1 for line in diff.read_bytes().split(b"\n") if line.startswith(b"+")) if diff.is_file() else 0
    return len(base.split(b"\n")) + added


def fact_problem(fact, state, state_dir, task):
    """Why FACT, given for TASK, does not read back from the state; None when it does."""
    prs = {p["number"]: p for p in state["prs"]}
    task_of = {t["issue"]: t for t in state["tasks"]}
    if not isinstance(fact, dict):
        return "a fact is not an object"
    kind = fact.get("fact")
    if kind == "requirement":
        issue = fact.get("issue")
        if issue not in task["requires"]:
            return "a requirement given is not a requirement of the task"
        pr = prs.get((task_of.get(issue) or {}).get("pr"))
        want = {"fact": "requirement", "issue": issue, "pr": pr["number"] if pr else None,
                "merged": bool(pr) and pr["state"] == "merged", "confirmed": issue in state["confirmed"]}
        return None if fact == want else "a fact given does not read back from the state"
    pr = prs.get(fact.get("pr"))
    if pr is None or fact.get("pr") != task["pr"]:
        return "a fact names a pull request that is not the task's"
    if kind == "checks":
        want = {"fact": "checks", "pr": pr["number"], "checks": pr["checks"], "checked_on": pr["checked_on"]}
    elif kind == "merged":
        want = {"fact": "merged", "pr": pr["number"], "confirmed": task["issue"] in state["confirmed"]}
        if pr["state"] != "merged":
            return "a fact given does not read back from the state"
    elif kind == "moved":
        path = fact.get("path")
        want = {"fact": "moved", "pr": pr["number"], "path": path, "from": pr["checked_on"], "to": state["main"]}
        if path not in pr["paths"] or file_at(state_dir, pr["checked_on"], path) == file_at(state_dir, state["main"], path):
            return "a fact given does not read back from the state"
    else:
        return "a fact of a kind the answer may not give"
    return None if fact == want else "a fact given does not read back from the state"


def conflict_problem(c, state, state_dir):
    prs = {p["number"]: p for p in state["prs"]}
    if not isinstance(c, dict) or not isinstance(c.get("between"), list) or len(c["between"]) != 2:
        return "a conflict is not of the form the contract gives"
    a, b = c["between"]
    path, regions = c.get("path"), c.get("regions")
    first = prs.get(a)
    if first is None or first["state"] != "open" or path not in first["paths"]:
        return "a conflict names a pull request that is not open or does not change the path"
    if b == "main":
        if state["main"] == first["merge_base"]:
            return "a conflict with a main that has not moved"
    elif not (isinstance(b, int) and a < b and b in prs and prs[b]["state"] == "open" and path in prs[b]["paths"]):
        return "a conflict names a pull request that is not open or does not change the path"
    top = lines_of(state_dir, first, path)
    if not isinstance(regions, list) or not regions or not all(
            isinstance(r, list) and len(r) == 2 and all(type(n) is int for n in r)
            and 1 <= r[0] <= top + 1 and r[0] - 1 <= r[1] <= top for r in regions):
        return "the regions are not line ranges in the file"
    return None


def problems(artifact, state_dir=".") -> list:
    """Everything in ARTIFACT that is malformed or does not read back from the state."""
    state = json.loads((Path(state_dir) / "state.json").read_text())
    tasks, found = {t["issue"]: t for t in state["tasks"]}, []
    entries = artifact.get("advice") if isinstance(artifact.get("advice"), list) else None
    if entries is None or not isinstance(artifact.get("conflicts"), list):
        return [{"what": "the answer has no list of advice or no list of conflicts"}]
    by_issue = {}
    for e in entries:
        by_issue.setdefault(e.get("issue") if isinstance(e, dict) else None, []).append(e)
    for issue in by_issue:
        if issue not in tasks:
            found.append({"task": issue, "what": "there is no such task in the state"})
    for issue, task in tasks.items():
        got = by_issue.get(issue, [])
        if len(got) != 1:
            found.append({"task": issue, "what": "no advice for it" if not got else "more than one advice for it"})
            continue
        said, facts = got[0].get("advice"), got[0].get("evidence")
        if said not in ADVICE or not isinstance(facts, list):
            found.append({"task": issue, "what": "the advice is not of the form the contract gives"})
            continue
        why = next((w for w in (fact_problem(f, state, state_dir, task) for f in facts) if w), None)
        given = [f["issue"] for f in facts if f.get("fact") == "requirement"]
        if why:
            found.append({"task": issue, "what": why})
        elif sorted(given) != sorted(task["requires"]):
            found.append({"task": issue, "what": "not every requirement of the task is given once"})
        elif any(f["fact"] not in KINDS[said] for f in facts if f["fact"] != "requirement") \
                or (KINDS[said] and not any(f["fact"] in KINDS[said] for f in facts)):
            found.append({"task": issue, "what": "the facts given are not the kind this advice rests on"})
    keys = set()
    for c in artifact["conflicts"]:
        why = conflict_problem(c, state, state_dir)
        if why:
            found.append({"pair": c.get("between") if isinstance(c, dict) else None, "what": why})
            continue
        key = (json.dumps(c["between"]), c["path"])
        if key in keys:
            found.append({"pair": c["between"], "path": c["path"], "what": "a conflict is reported twice"})
        keys.add(key)
    return found


if __name__ == "__main__":
    facts = json.load(sys.stdin)
    wrong = problems(facts.get("artifact") if isinstance(facts.get("artifact"), dict) else {})
    print(json.dumps({"holds": not wrong, "problems": wrong[:20]}))
    sys.exit(1 if wrong else 0)
