"""E · Improve, and Adopt change: propose, test, compare; then version, record, roll back.

Reads the `improve` part of one agent file (agents/<name>.yaml):

    improve: {n: 1}                       the improvement loop is off; Act and Evaluate still repeat
    improve: {n: 2, by: ask.evolver}      after an error, hand it to an Evolver once

Improve fixes errors. It starts only after the task loop has produced an Output that is an error,
which Runtime has already written down. It hands the error to an Evolver, which proposes a
reusable change and compares it with the pinned baseline on the regression set Runtime runs; the
change must make the error go away. A supported gain goes to Adopt change; the adopted version is
what the next Create binds. Whatever came of it is written down against the error, which stays
open until a fix is adopted. An error that was not fixed in its run can be fixed later, from the
record (System.fix).

Adopt change is the only way into governed memory. Two kinds of write pass through it:

    run-writeback     an accepted Output, written under the permission package bound at Create:
                      a state copy for the next run and a log a human can read
    reusable-change   a proposal: the proposer's authority, the fence around the protected
                      criteria, Runtime's final check, a human's authorization, the write, the
                      read-back

When the human is asked by pull request (human.yaml, `via: pull_request`), the change is not
written to memory here. It is written into the package's own files on a new branch (the agent's
prompt, or the item in memory.yaml, and the case in cases.yaml), with every comment kept, and
the pull request is the question. Merging it is the approval: the next build reads the package,
and memory takes the new text as a new version.

Two kinds of step, by whether they can be taken back. Everything up to the candidate can: the
proposal, its trial in copies of the system, the final check, and the promotion of a change that
passed it into a candidate package, a copy of the package with the change written in, kept under
the state with its diff (`promoted/<proposal>/`). None of these asks anyone. What cannot be taken
back is a human's: the adoption itself (governed memory, the package, a merge), a change to the
protected criteria or to an oracle (hurm/human.py, `freeze`), and a budget past its hard cap. The
human is asked for the adoption without the run waiting: an answer already there is used, and
otherwise the run ends with its change promoted and the question open. An answer that comes later
is taken up by System.fix, which adopts the promoted change as it stands in the candidate.

A candidate was checked against the definitions as they stood when it was promoted, its baseline,
and it is adopted only on that baseline. If a definition changed while the question was open (a
merged fix, a package edit, another adoption), or the case the change brings now has an id the
regression set already holds, the approval is for a change nobody checked: nothing is written,
the error stays open, and System.fix hands it to the Evolver again. A candidate whose files were
touched, or hold a link, is not adopted either: the human is told (`freeze`), and the error waits
for them.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
from pathlib import Path

from hurm.candidate import CANDIDATE
from hurm.memory import mint
from records import Blocked, Output, PackageError, Proposal

HUMAN_SUPPORT = "human"         # a proposal aimed here is a recommendation and is never adopted


class Improve:
    def __init__(self, spec: dict):
        self.n, self.by = spec["n"], spec.get("by")

    def run(self, agent, run, output, error: dict) -> bool:
        """One improvement step after OUTPUT, which is the ERROR Runtime wrote down. True: a change
        was adopted, so the input is refreshed and the agent goes back to Create. False: no gain,
        or stop."""
        iface = agent.interface
        iface.hurm.runtime.beat(agent.name, run.run_id, "improve")
        back = iface.call(run, self.by, target=agent.name, status=output.status, artifact=output.artifact,
                          failed=output.failed, task=run.assignment.payload, error={"id": error["id"]})
        result = back["artifact"] if isinstance(back["artifact"], dict) else {}
        adopted = back["status"] == "accepted" and result.get("adopted")
        why = back["detail"] or result.get("reason") or result.get("outcome") or "no change proposed"
        iface.hurm.runtime.record_fix(error["id"], fix_record(iface.hurm, self.by, back, adopted, why, error))
        if not adopted:                              # the Output says why nothing changed
            output.detail = f"{output.detail}; improve: {self.by} returned {back['status']}: {why}".lstrip("; ")
        run.stages.append("adopt" if adopted else "promote" if result.get("outcome") == "promoted" else "no-gain")
        return bool(adopted)


def fix_record(hurm, by: str, back: dict, adopted, why: str, error: dict) -> dict:
    """What came of one try at fixing ERROR. A pull request that waits for the human is named; an
    error the Evolver says no change can fix goes to the human as an issue, if they are asked by
    pull request."""
    result = back["artifact"] if isinstance(back["artifact"], dict) else {}
    record = {"by": by, "adopted": bool(adopted), "status": back["status"], "why": None if adopted else why,
              "proposal": result.get("proposal"), "version": result.get("version")}
    if result.get("candidate"):
        record.update(candidate=result["candidate"], candidate_digest=result.get("candidate_digest"))
    if result.get("pull_request"):
        record["pull_request"] = result["pull_request"]
    elif result.get("question"):                     # promoted, and asked as a file: the answer may come later
        record["question"] = result["question"]
    elif back["status"] == "blocked":
        issue = hurm.human.report(f"An error no change could fix: {error['id']} at {error.get('agent')}",
                                  issue_body(error, why))
        if issue:
            record["issue"] = issue
    return record


def issue_body(error: dict, why: str) -> str:
    where = f"regression case `{error['case']['id']}`" if error.get("case") else f"run `{error.get('run')}`"
    return "\n".join([
        f"Error `{error['id']}` at `{error.get('agent')}` ({where}): {error.get('status')}.", "",
        "What failed:", "", "```json", json.dumps(error.get("failed"), ensure_ascii=False, indent=1, default=str)[:3000], "```", "",
        "The task:", "", "```json", json.dumps(error.get("payload"), ensure_ascii=False, indent=1, default=str)[:2000], "```", "",
        f"The Evolver proposed no change: {why}", "",
        "Close this issue when the error is dealt with."])


# -- Adopt change

def adopt(hurm, proposal: Proposal, writes: list, case: dict | None = None, error: dict | None = None) -> dict:
    """Take one proposal through the gate. Returns what happened to it; `adopted` says whether
    governed memory changed, `pull_request` where the human was asked instead."""
    said = {"proposal": proposal.id, "source": proposal.source, "name": proposal.name, "adopted": False}
    if proposal.source == HUMAN_SUPPORT:             # a change to what the human holds is theirs to make
        hurm.human.hold("adopt_or_rollback", {"recommendation": proposal.__dict__})
        return {**said, "outcome": "recommended", "reason": "a change to the Human support is a recommendation"}
    if proposal.source in hurm.human.protected:      # the fence: the definition of better stays where it is
        hurm.runtime.log("blocked", {"agent": proposal.by, "proposal": proposal.id, "protected": proposal.source})
        hurm.human.freeze({"proposal": proposal.id, "by": proposal.by, "source": proposal.source, "name": proposal.name,
                           "why": "a change to the protected criteria is the human's to make"})
        return {**said, "outcome": "refused", "reason": f"{proposal.source!r} holds the protected criteria"}
    if proposal.source not in writes:                # outside the proposer's authority: it goes to its owner
        hurm.human.hold("adopt_or_rollback", {"sent_to_owner": proposal.__dict__})
        return {**said, "outcome": "sent_to_owner", "reason": f"{proposal.by} may not write {proposal.source!r}"}
    must_fix = ([case] if case else []) + ([error["case"]] if error and isinstance(error.get("case"), dict) else [])
    report = hurm.runtime.final_check(proposal, must_fix)   # the regression set and what the change is for, rerun
    if not report["passed"]:
        return {**said, "outcome": "refused", "reason": "Runtime's final check failed", "report": report}
    promoted = promote(hurm, proposal, case, error)  # can be taken back: made without asking anyone
    if promoted is None and hurm.tooluse.home is not None and Path(hurm.tooluse.home).is_dir():
        return {**said, "outcome": "not_promoted",       # a package that cannot hold the change: no one adopts it
                "reason": "the change could not be written into a candidate package, so it is not adopted",
                "report": report}
    digest = sealed(promoted) if promoted else None  # what the human is asked about, and nothing else, is adopted
    said = {**said, **({"candidate": promoted, "candidate_digest": digest} if promoted else {})}
    question = {"proposal": proposal.id, "by": proposal.by,
                "change": {"source": proposal.source, "name": proposal.name, "text": proposal.text,
                           "reason": proposal.reason},
                "evidence": proposal.evidence, "report": report, "candidate": promoted, "candidate_digest": digest}
    sources = hurm.memory.sources
    decision = hurm.human.submit(                    # cannot be taken back: a human's, and the run does not wait
        "adopt_or_rollback", question,
        f"Fix {(error or {}).get('id') or proposal.id}: {proposal.source}/{proposal.name}",
        pull_request_body(proposal, report, case, error),
        lambda package_dir: write_into_package(package_dir, sources, proposal.source, proposal.name, proposal.text, case),
        wait=False)
    if decision.how == "submitted":                  # the pull request is the question; its merge is the write
        return {**said, "outcome": "submitted", "pull_request": decision.note,
                "reason": f"submitted as a pull request: {decision.note}"}
    if decision.how == "not_yet" and promoted:       # nobody has answered yet: the change waits in its candidate
        return {**said, "outcome": "promoted", "question": decision.question,
                "reason": f"promoted to a candidate package ({promoted}); the adoption waits for a human"}
    if decision.choice != "approve":                 # rejected, or nobody may be asked today: nothing is written
        return {**said, "outcome": "not_authorized", "reason": f"{decision.choice} ({decision.how}, {decision.by})"}
    return {**said, **adopted(hurm, proposal, decision.by), "adopted": True, "outcome": "adopted",
            "authorized_by": decision.by}


def adopted(hurm, proposal: Proposal, by: str) -> dict:
    """The write a human authorized: the new version in governed memory, read back."""
    record = hurm.memory.commit(mint("reusable-change", proposal.id, by), proposal.source, proposal.name, proposal.text)
    hurm.runtime.log("adoptions", {**record, "proposal": proposal.id, "authorized_by": by})
    return record


# -- the candidate package: a change that passed the final check, made where nothing reads it yet

def promote(hurm, proposal: Proposal, case=None, error=None) -> str | None:
    """Write the change into a copy of the package under the state, with its diff and the
    proposal beside it, and say where. None: there is no package folder to copy (a system built
    from a package read elsewhere), or the change cannot be written into one; the human is still
    asked. Nothing that runs reads this copy, so making it takes nothing from anyone."""
    home = hurm.tooluse.home
    if home is None or not Path(home).is_dir():
        return None
    at = hurm.runtime.dir.parent / "promoted" / re.sub(r"[^A-Za-z0-9._-]", "_", proposal.id)
    shutil.rmtree(at, ignore_errors=True)
    shutil.copytree(home, at / "package", ignore=shutil.ignore_patterns(".git", "__pycache__"))
    try:
        changed = write_into_package(at / "package", hurm.memory.sources, proposal.source, proposal.name,
                                     proposal.text, case)
    except PackageError as problem:
        hurm.runtime.log("not_promoted", {"proposal": proposal.id, "problem": str(problem)})
        shutil.rmtree(at, ignore_errors=True)
        return None
    diff = "".join(line for rel in changed for line in difflib.unified_diff(
        (Path(home) / rel).read_text().splitlines(keepends=True), (at / "package" / rel).read_text().splitlines(keepends=True),
        f"a/{rel}", f"b/{rel}"))
    (at / "change.diff").write_text(diff)
    (at / "proposal.json").write_text(json.dumps({"proposal": proposal.__dict__, "case": case,
                                                  "error": (error or {}).get("id"), "baseline": baseline(hurm)},
                                                 ensure_ascii=False, indent=1, default=str))
    hurm.runtime.log("promoted", {"proposal": proposal.id, "source": proposal.source, "name": proposal.name,
                                  "files": changed, "at": str(at)})
    return str(at)


def baseline(hurm) -> dict:
    """What a change is checked against: the version of every definition as it stands now and,
    when the system was built from a package folder, the digest of that package's files and of
    every package under it (`package_tree`). A criterion, a tool or a child changed on disk is a
    change of the baseline as much as a definition adopted in memory."""
    memory = hurm.memory
    said = {sid: memory.versions(sid) for sid, source in sorted(memory.sources.items()) if source["form"] == "definitions"}
    home = hurm.tooluse.home
    if home is not None and Path(home).is_dir():
        said[TREE] = package_tree(Path(home), state=hurm.runtime.dir.parent)
    return said


TREE = "package files"                               # the key of the package digest in a baseline


def package_tree(home: Path, state: Path | None = None) -> str:
    """The digest of the package at HOME and of every package its `systems:` names, followed down:
    each file's path and bytes, with the folder of each child named as system.yaml names it. A
    folder of state, of git or of compiled files is not part of a package."""
    import package as packages                      # the package reader; imported here, as the build does
    from hurm import sandbox
    skip = {sandbox.state_root(state).resolve()} if state is not None else set()
    digest, todo, seen = hashlib.sha256(), [("", Path(home).resolve())], set()
    while todo:
        label, folder = todo.pop(0)
        if folder in seen:
            continue
        seen.add(folder)
        files = sorted(p for p in folder.rglob("*") if p.is_file()
                       and not {".git", "__pycache__"} & set(p.relative_to(folder).parts)
                       and not any(s == p.resolve() or s in p.resolve().parents for s in skip))
        for path in files:
            digest.update(f"{label}{path.relative_to(folder).as_posix()}".encode() + b"\0" + path.read_bytes() + b"\0")
        try:
            systems = packages.read(folder).get("systems") or {}
        except Exception:                            # not a package to read: its files are all there is
            systems = {}
        todo += [(f"{label}{name}/", (folder / str(rel)).resolve()) for name, rel in sorted(systems.items())]
    return digest.hexdigest()


def sealed(at) -> str:
    """The digest of a promoted candidate: its proposal, its diff and every file of its package.
    A link anywhere in it is refused (ValueError): what it points at is not the candidate's."""
    at, digest = Path(at), hashlib.sha256()
    links = [p for p in [at, *at.rglob("*")] if p.is_symlink()]
    if links:
        raise ValueError(f"the candidate holds a link: {links[0]}")
    for path in sorted(p for p in at.rglob("*") if p.is_file()):
        digest.update(path.relative_to(at).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def adopt_promoted(hurm, fix: dict, by: str) -> dict:
    """A human approved the question FIX put (a line of the fixes log: its candidate, the digest
    the candidate had then, the question). The change is adopted as it stands in the candidate,
    and its case with it, only if the candidate is still what it was when the human was asked and
    the question still shows that change. Otherwise nothing is adopted, and a human is told
    (`frozen`). An approval given on another baseline than the one the candidate was checked on,
    or for a case whose id is taken since, is stale: nothing is adopted, and the change is to be
    checked again (`stale`)."""
    at, problem = Path(fix["candidate"]), None
    try:
        now, kept = sealed(at), json.loads((at / "proposal.json").read_text())
        asked = json.loads((hurm.human.dir / f"{fix['question']}.question.json").read_text())
        shown, change = asked.get("change") or {}, kept["proposal"]
        if now != fix.get("candidate_digest"):
            problem = "the candidate changed after it was promoted"
        elif asked.get("candidate_digest") != now or any(shown.get(k) != change.get(k) for k in ("source", "name", "text")):
            problem = "the question shows another change than the one promoted"
    except (OSError, ValueError, KeyError, TypeError) as failure:
        problem = f"the candidate or its question cannot be read ({type(failure).__name__})"
    if problem is None and (change.get("source") in hurm.human.protected or change.get("source") == HUMAN_SUPPORT):
        problem = f"the change is to {change.get('source')!r}, which only a human writes"
    if problem:
        hurm.runtime.log("blocked", {"candidate": str(at), "protected": True, "problem": problem})
        hurm.human.freeze({"candidate": str(at), "why": f"an approval for a change that is not the one asked about: {problem}"})
        return {"adopted": False, "frozen": True,
                "why": f"approved, but it is not what the human was asked about: {problem}"}
    case = kept.get("case") if isinstance(kept.get("case"), dict) else None
    stale = None
    proposal = Proposal(**kept["proposal"])
    if already_adopted(hurm, proposal, kept.get("baseline")):   # an adoption cut off after the definition was written
        record = {"source": proposal.source, "name": proposal.name, "readback": True, "resumed": True,
                  "version": hurm.memory.versions(proposal.source).get(proposal.name)}
        if case is not None and case.get("id") in hurm.runtime.case_ids():
            if stored_case(hurm.runtime, case["id"]) != case:   # the id holds another case: this one never joined
                problem = (f"the definition is in effect, but the id of its case {case['id']!r} "
                           "holds another case since")
                hurm.runtime.log("blocked", {"candidate": str(at), "proposal": proposal.id, "problem": problem})
                hurm.human.freeze({"candidate": str(at), "proposal": proposal.id,
                                   "why": f"an adoption cut off before its case was written cannot finish: {problem}"})
                return {"adopted": False, "frozen": True, "why": f"approved, but not finished: {problem}"}
        elif case is not None:
            hurm.runtime.add_case(case)
        hurm.runtime.log("adoptions", {**record, "proposal": proposal.id, "authorized_by": by})
        return record
    if kept.get("baseline") != baseline(hurm):
        now, was = baseline(hurm), kept.get("baseline") or {}
        moved = sorted(f"{sid}/{name}" for sid in set(now) | set(was) if sid != TREE
                       for name in set(now.get(sid, {})) | set(was.get(sid, {}))
                       if now.get(sid, {}).get(name) != was.get(sid, {}).get(name))
        moved += ["the package's files"] if now.get(TREE) != was.get(TREE) else []
        stale = f"the definitions changed since the candidate was checked ({', '.join(moved) or 'no baseline kept'})"
    elif case is not None and hurm.runtime.case_problem(case):
        stale = f"the case it brings cannot join the regression set: {hurm.runtime.case_problem(case)}"
    if stale:                                        # checked on another system than the one it would join
        hurm.runtime.log("stale_approvals", {"candidate": str(at), "proposal": change.get("id"), "problem": stale})
        return {"adopted": False, "stale": True, "why": f"approved, but not on what it was checked against: {stale}; "
                                                         "it is to be checked again"}
    record = adopted(hurm, proposal, by)             # the definition, then its case: cut off between the two, the
                                                     # next approval of the same question finishes (already_adopted)
    if case is not None:
        hurm.runtime.add_case(case)
    return record


def stored_case(runtime, case_id: str) -> dict | None:
    """The case the regression set holds under CASE_ID, as written: one added since, or one the
    package gives. None: there is none."""
    path = runtime.dir / "cases" / f"{case_id}.json"
    if path.is_file():
        return json.loads(path.read_text())
    return next((json.loads(json.dumps(c)) for c in runtime.package_cases if c["id"] == case_id), None)


def already_adopted(hurm, proposal: Proposal, was) -> bool:
    """Whether PROPOSAL is in effect already, written by an adoption that was cut off before its
    case joined the set: the definition's current version is this proposal's, with its text, and
    everything else stands as the candidate was checked on. A read is not enough: the version
    must name the proposal that wrote it."""
    memory, was = hurm.memory, was or {}
    current = memory.versions(proposal.source).get(proposal.name) if proposal.source in memory.sources else None
    if current is None:
        return False
    made = next((h for h in memory.history(proposal.source, proposal.name) if h["version"] == current), {})
    if made.get("reference") != proposal.id or made.get("kind") != "reusable-change" \
            or memory.read(proposal.source, proposal.name) != proposal.text:
        return False
    now = baseline(hurm)
    before = was.get(proposal.source, {}).get(proposal.name)
    rest = lambda b: {s: ({n: v for n, v in names.items() if n != proposal.name} if s == proposal.source else names)  # noqa: E731
                      for s, names in b.items()}                 # the package digest is a string, kept as it is
    return before != current and rest(now) == rest(was)


def pull_request_body(proposal: Proposal, report: dict, case, error) -> str:
    ev = proposal.evidence or {}
    lines = ["A fix proposed by the Evolver, for an error the system wrote down. **Merge to adopt it, close to reject it.**", ""]
    if error:
        where = f"regression case `{error['case']['id']}`" if isinstance(error.get("case"), dict) else "a run"
        lines += [f"**The error:** `{error.get('id')}`, from {where}.", ""]
    lines += [f"**The change:** `{proposal.source}/{proposal.name}`, by `{proposal.by}` (proposal `{proposal.id}`).", "",
              proposal.reason, "",
              f"**The comparison** on the regression set, with and without the change "
              f"(baseline `{ev.get('baseline')}`): {ev.get('baseline_passed')} cases passed before, "
              f"{ev.get('candidate_passed')} with it.", "",
              f"- must pass with it, and failed without it: {', '.join(ev.get('must_fix') or []) or 'none'}",
              f"- fixed: {', '.join(ev.get('fixed') or []) or 'none'}",
              f"- broken: {', '.join(ev.get('regressions') or []) or 'none'}", "",
              f"**Runtime's final check:** {'passed' if report.get('passed') else 'failed'} "
              f"({sum(r['passed'] for r in report.get('regression', []))} of {len(report.get('regression', []))} cases)."]
    if report.get("must_fix"):
        lines += ["", "**The cases this change is for**, run again in the final check: " +
                  ", ".join(f"`{i}` {'passed' if ok else 'failed'}" for i, ok in report["must_fix"].items()) + "."]
    if report.get("unstable"):
        lines += ["", f"**Unstable:** {', '.join(report['unstable'])} passed with this change in the comparison and "
                      "failed with it in the final check. It is written down as an error of its own and does not count "
                      "against this change; look at it before you merge."]
    if case:
        lines += ["", f"The case `{case['id']}` joins `cases.yaml`, so the error is checked from now on."]
    return "\n".join(lines) + "\n"


# -- the change, written into the package's own files

def write_into_package(package_dir, sources: dict, source: str, name: str, text: str, case=None) -> list:
    """Write one definition, and a case, into the package at PACKAGE_DIR, keeping every comment.
    Returns the files changed, relative to the package. The package is read back: the text must
    come out as given, and nothing else may change."""
    import package as packages
    package_dir = Path(package_dir)
    before = packages.load(package_dir)
    try:
        if sources.get(source, {}).get("from") == "agents":
            path = package_dir / "agents" / f"{name}.yaml"
            path.write_text(set_block(path.read_text(), ["act", "prompt"], text))
        else:
            path = package_dir / "memory.yaml"
            path.write_text(set_item(path.read_text(), source, name, text))
    except (StopIteration, FileNotFoundError):
        raise PackageError(f"the package has no {source}/{name} to change") from None
    changed = [str(path.relative_to(package_dir))]
    if case:
        case = {k: v for k, v in case.items() if k != "replies"}    # recorded replies never go in a package
        cases = package_dir / "cases.yaml"
        import yaml
        added = yaml.safe_dump([case], allow_unicode=True, sort_keys=False, width=100)
        cases.write_text(cases.read_text().rstrip("\n") + "\n\n" + added)
        changed.append("cases.yaml")
    after = packages.load(package_dir)
    got = (next(a for a in after["agents"] if a["name"] == name)["sate"]["act"]["prompt"]
           if sources.get(source, {}).get("from") == "agents"
           else next(s for s in after["hurm"]["memory"]["sources"] if s["id"] == source)["items"][name])
    if got != text:
        raise PackageError(f"the change to {source}/{name} did not read back as written")
    if len(after["cases"]) != len(before["cases"]) + (1 if case else 0):
        raise PackageError("cases.yaml did not read back with the one case added")
    return changed


def block(text: str, indent: int) -> list:
    """TEXT as a YAML block scalar whose lines start at INDENT: the indicator, then the lines."""
    chomp = "|-" if not text.endswith("\n") else "|+" if text.endswith("\n\n") else "|"
    body = text.rstrip("\n").split("\n")
    extra = [""] * (len(text) - len(text.rstrip("\n")) - 1) if chomp == "|+" else []
    return [chomp] + [" " * indent + line if line else "" for line in body] + extra


def _replace_value(lines: list, at: int, text: str) -> list:
    """Lines with the value of the key on line AT replaced by TEXT. The key's comment stays."""
    key = re.match(r"^(\s*(?:- )?)([\w.-]+):", lines[at])
    indent = len(key.group(1))
    end = at + 1
    while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > indent):
        end += 1
    while end > at + 1 and not lines[end - 1].strip() and not text.endswith("\n\n"):
        end -= 1                                                     # blank lines after the value are kept,
                                                                     # unless the value keeps its own (|+)
    indicator, *body = block(text, indent + 2)
    return lines[:at] + [f"{lines[at][:key.end()]} {indicator}"] + body + lines[end:]


def set_block(text: str, path: list, value: str) -> str:
    """Set the scalar at PATH (top-level key, then nested keys) in the YAML TEXT."""
    lines, at, indent = text.split("\n"), -1, -1
    for key in path:
        at = next(i for i in range(at + 1, len(lines))
                  if re.match(rf"^\s{{{indent + 1},}}{re.escape(key)}:", lines[i])
                  and len(lines[i]) - len(lines[i].lstrip()) > indent)
        indent = len(lines[at]) - len(lines[at].lstrip())
    return "\n".join(_replace_value(lines, at, value))


def set_item(text: str, source: str, name: str, value: str) -> str:
    """Set items.NAME of the memory source SOURCE in memory.yaml TEXT."""
    lines = text.split("\n")
    start = next((i for i, line in enumerate(lines) if re.match(rf"^\s*- id: {re.escape(source)}\s*(#.*)?$", line)), None)
    if start is None:
        raise PackageError(f"memory.yaml: source {source!r} is not written as a block, so a change cannot be put in it")
    items = next(i for i in range(start, len(lines)) if re.match(r"^\s*items:\s*(#.*)?$", lines[i]))
    item_indent = len(lines[items]) - len(lines[items].lstrip())
    at = next(i for i in range(items + 1, len(lines)) if re.match(rf"^\s{{{item_indent + 1},}}{re.escape(name)}:", lines[i]))
    return "\n".join(_replace_value(lines, at, value))


def writeback(agent, run, status: str, artifact, verdict) -> list:
    """An accepted run's two copies: state for the next run, a log for the human. Written only to
    the sources the agent's permission package lists."""
    hurm, written = agent.interface.hurm, []
    held = CANDIDATE.get()
    if held is not None and not held.closed:         # written before the task's change is in the world: if that
        held.accepted.append((agent, run.run_id, run.assignment.task_id))     # cannot be put there, this is put right
    ticket = mint("run-writeback", run.run_id, "permission package bound at Create")
    for sid in run.binding.writes:
        form = hurm.memory.sources[sid]["form"]
        if form == "state":
            text = json.dumps({"task": run.assignment.task_id, "status": status, "artifact": artifact},
                              ensure_ascii=False, sort_keys=True, default=str)
            written.append(hurm.memory.commit(ticket, sid, f"{run.assignment.task_id}.json", text))
        elif form == "log":
            lines = [f"# {run.run_id}: {status}", "",
                     f"- agent: {agent.name} ({agent.role.name})",
                     f"- task: {run.assignment.task_id}, from {run.assignment.sender}",
                     f"- model: {run.binding.model['model']} {run.binding.model['version']}, "
                     f"configuration {run.binding.config_version}, seed {run.binding.seed}",
                     f"- definitions: {json.dumps(run.binding.definitions, sort_keys=True)}",
                     f"- tool calls: {', '.join(f'{c.name} ({c.outcome})' for c in run.tool_calls) or 'none'}", ""]
            lines += [f"- {c.criterion} [{c.object}] by {c.by}: "
                      f"{'pass' if c.passed else 'abstain' if c.passed is None else 'fail'}"
                      + ("" if c.counts else " (recorded, does not count)") for c in (verdict.checks if verdict else [])]
            written.append(hurm.memory.commit(ticket, sid, f"{run.run_id}.md", "\n".join(lines) + "\n"))
    return written


def not_delivered(runs: list, output: Output) -> list:
    """RUNS are the runs of one task that were accepted and wrote that down for the next run to
    read: (agent, run id, task id), the run at the door and every run under it, in child systems
    too. Then the task's change could not be put into the world. Each record says so now, as a
    new version. What comes back is the records that could not be put right, with why; the others
    are put right all the same."""
    stuck, why = [], f"not delivered, so {output.status}: {output.detail}"
    for agent, run_id, task_id in runs:
        memory = agent.interface.hurm.memory
        try:                                         # the Output as it is kept, which says accepted too
            agent.interface.hurm.runtime.not_delivered(run_id, output.status, why)
        except Exception as failure:
            stuck.append(f"the Output of {run_id} ({type(failure).__name__}: {failure})")
        ticket = mint("run-writeback", run_id, "the change was not delivered: the record of the run is put right")
        for sid in agent.interface.writes:
            form = memory.sources[sid]["form"]
            try:
                if form == "state":
                    record = memory.read_json(sid, f"{task_id}.json")
                    if record.get("status") == "accepted":
                        text = json.dumps({**record, "status": output.status, "detail": why},
                                          ensure_ascii=False, sort_keys=True, default=str)
                        memory.commit(ticket, sid, f"{task_id}.json", text)
                elif form == "log":
                    text = memory.read(sid, f"{run_id}.md")
                    if "\n- delivery: not delivered" not in text:
                        memory.commit(ticket, sid, f"{run_id}.md", text + f"\n- delivery: {why}\n")
            except Blocked:                          # no such record: there is nothing to put right
                continue
            except Exception as failure:             # this one stays as it was, and the Output says which
                stuck.append(f"{sid} ({type(failure).__name__}: {failure})")
    return stuck


def rollback(hurm, source: str, name: str, to_version: str) -> dict:
    """Put an earlier version back. A human decides, as for an adoption."""
    decision = hurm.human.ask("adopt_or_rollback", {"rollback": {"source": source, "name": name, "to": to_version}})
    if decision.choice != "approve":
        return {"rolled_back": False, "reason": f"{decision.choice} ({decision.how}, {decision.by})"}
    record = hurm.memory.rollback(mint("rollback", f"{source}/{name}", decision.by), source, name, to_version)
    hurm.runtime.log("adoptions", {**record, "rollback": True, "authorized_by": decision.by})
    return {"rolled_back": True, **record}


def check(spec: dict, agent: str, whitelist=(), tools=None) -> list:
    """What is wrong with this agent's `sate.improve` part. Empty: nothing."""
    n, by = spec.get("n"), spec.get("by")
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        return [f"{agent}.improve: n is the number of passes through the task loop, 1 or more"]
    if n == 1:
        return [f"{agent}.improve: with n = 1 the loop is off; `by` has no use"] if by else []
    if by not in whitelist:
        return [f"{agent}.improve: with n > 1 it hands its runs to an Evolver, a delegate tool on its whitelist"]
    if tools is not None and tools[by]["kind"] != "delegate":
        return [f"{agent}.improve: {by!r} is not a delegate tool"]
    return []


def build(spec: dict) -> Improve:
    return Improve(spec)
