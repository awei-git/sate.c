"""E · Improve, and Adopt change: propose, test, compare; then version, record, roll back.

Reads the `improve` part of one agent file (agents/<name>.yaml):

    improve: {n: 1}                       the improvement loop is off; Act and Evaluate still repeat
    improve: {n: 2, by: ask.evolver}      after an error, hand it to an Evolver once
    improve: {n: 2, by: ask.builder}      or to a builder: a child system that changes the package
    improve: {n: 2, by: ask.builder, then: ask.evolver}
                                          and what the builder answers with no tool goes on to an Evolver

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

A builder. `by` may name a delegate tool that reaches a child system instead of an Evolver. An
Evolver proposes one definition. A builder is an ordinary package whose world is a copy of this
system's package, and what it hands back is that copy changed: a tool written under tools/, its
entry in tooluse.yaml, the lines of a prompt that say when to call it (`build_change`, with
sate/tree.py). The copy is the package as it is in force, with what memory adopted written in,
the packages of its child systems beside it, and no oracle and no cases: a builder does not
read what judges the package it builds for. The error reaches it as an assignment does (a
budget taken out first, a receipt, the tool's timeout). Its own package holds what judges the builder. What comes back goes
the same way a proposal does, each step asking nobody: the fence (it may write scripts under
tools/, the list of tools, and the prompt and list of tools of the one agent whose run failed,
never an evaluator; a change to anything else ends the try, and the human is told), the binding (every script under
tools/ is locked by what its file holds; nobody types a digest), the load, and the trial: the
system is built from the tree with an empty state and the task that failed is run again there,
beside the regression set. It must pass where it failed, with a call that went well to a tool
the change brings, and nothing may be lost; and it must not pass when each of those tools is
emptied (its call is answered with nothing, as one that went well, and the tool is not run),
since then the tool was called and what it said was not used. Recorded replies say this with `when`: the reply after the call is recorded
for the words the tool prints. Runtime's
final check runs on the sealed tree; the tree is promoted (`promoted/<id>/tree/`, with the diff
against the package it was made from) and the human is asked for the adoption, on the digest of
the tree and on the package as it stood. Adopted, the files of the tree that differ are written
into the package and read back. The system that is running was built before them: the next build
has the tool.
"""
from __future__ import annotations

import contextlib
import difflib
import hashlib
import itertools
import json
import re
import shutil
from pathlib import Path

import yaml

from hurm import runtime as runtimes
from hurm.candidate import CANDIDATE
from hurm.memory import mint
from hurm.runtime import same_task
from records import Blocked, NotSent, Output, PackageError, Proposal, Stop, Timeout, ToolCall, fingerprint
from sate import tree

HUMAN_SUPPORT = "human"         # a proposal aimed here is a recommendation and is never adopted
NO_TOOL = "no_tool"             # what came of a builder's change that brings no tool: an Evolver's matter, if one is named
CURRENT_INPUT = "This retry uses the current world as its base (original_input: false)."


class Improve:
    def __init__(self, spec: dict):
        self.n, self.by, self.then = spec["n"], spec.get("by"), spec.get("then")

    def run(self, agent, run, output, error: dict) -> bool:
        """One improvement step after OUTPUT, which is the ERROR Runtime wrote down. True: a change
        was adopted, so the input is refreshed and the agent goes back to Create. False: no gain,
        or stop."""
        iface = agent.interface
        iface.hurm.runtime.beat(agent.name, run.run_id, "improve")
        by, hurm = self.by, iface.hurm

        def evolver(tool):
            return iface.call(run, tool, target=agent.name, status=output.status, artifact=output.artifact,
                              failed=output.failed, task=run.assignment.payload,
                              error={"id": error["id"], "run": error.get("run")})
        if is_builder(hurm, by):                     # a child system: it works on a copy of the package
            back = build_change(hurm, by, error, lambda tool, unit, task: asked(iface, run, tool, unit, task))
            if goes_on(back, self.then):             # no tool in it: what is left to try is a prompt, and that is an Evolver's
                hurm.runtime.record_fix(error["id"], {**fix_record(hurm, by, back, False, came_of(back)[2], error),
                                                      "handed_on": self.then})
                output.detail = f"{output.detail}; improve: {by} returned {back['status']}: {came_of(back)[2]}".lstrip("; ")
                by, back = self.then, evolver(self.then)
        else:
            back = evolver(by)
        result, adopted, why = came_of(back)
        hurm.runtime.record_fix(error["id"], fix_record(hurm, by, back, adopted, why, error))
        if not adopted:                              # the Output says why nothing changed
            output.detail = f"{output.detail}; improve: {by} returned {back['status']}: {why}".lstrip("; ")
        run.stages.append("adopt" if adopted else "promote" if result.get("outcome") == "promoted" else "no-gain")
        if adopted and result.get("source") == tree.SOURCE:      # the package changed: this system was built before it
            output.detail = f"{output.detail}; improve: adopted into the package, in force from the next build".lstrip("; ")
            return False
        return bool(adopted)


def came_of(back: dict) -> tuple:
    """What a try at a fix came to: its artifact, whether a change was adopted, and why not."""
    result = back["artifact"] if isinstance(back["artifact"], dict) else {}
    adopted = back["status"] == "accepted" and bool(result.get("adopted"))
    return result, adopted, back["detail"] or result.get("reason") or result.get("outcome") or "no change proposed"


def goes_on(back: dict, then) -> bool:
    """Whether the error a builder answered with BACK goes on to THEN, the Evolver its agent names.
    One answer does: a change that brings no tool. What is left to try is a prompt, which is an
    Evolver's to propose through its own gate. A builder that handed in nothing, reached for what
    is a human's, or brought a tool that did not do the task has failed as a builder, and the
    error stays with the record."""
    return bool(then) and came_of(back)[0].get("outcome") == NO_TOOL


def fix_record(hurm, by: str, back: dict, adopted, why: str, error: dict) -> dict:
    """What came of one try at fixing ERROR. A pull request that waits for the human is named; an
    error the Evolver says no change can fix goes to the human as an issue, if they are asked by
    pull request."""
    result = back["artifact"] if isinstance(back["artifact"], dict) else {}
    record = {"by": by, "adopted": bool(adopted), "status": back["status"], "why": None if adopted else why,
              "proposal": result.get("proposal"), "version": result.get("version"),
              **input_evidence(error, error.get("case"))}
    if "original_input" in result:
        record["original_input"] = result["original_input"]
    if result.get("frozen"):                         # handed to nobody again until a human deals with it
        record["frozen"] = True
    if result.get("candidate"):
        record.update(candidate=result["candidate"], candidate_digest=result.get("candidate_digest"))
    if result.get("files"):
        record["files"] = result["files"]
    if result.get("pull_request"):
        record["pull_request"] = result["pull_request"]
    elif result.get("question"):                     # promoted, and asked as a file: the answer may come later
        record["question"] = result["question"]
    elif back["status"] == "blocked":
        issue = hurm.human.report(f"An error no change could fix: {error['id']} at {error.get('agent')}",
                                  issue_body(error, why, record))
        if issue:
            record["issue"] = issue
    return record


def issue_body(error: dict, why: str, record: dict) -> str:
    where = f"run `{error['run']}`" if error.get("run") else f"regression case `{error['case']['id']}`"
    return "\n".join([
        f"Error `{error['id']}` at `{error.get('agent')}` ({where}): {error.get('status')}.", "",
        "What failed:", "", "```json", json.dumps(error.get("failed"), ensure_ascii=False, indent=1, default=str)[:3000], "```", "",
        "The task:", "", "```json", json.dumps(error.get("payload"), ensure_ascii=False, indent=1, default=str)[:2000], "```", "",
        f"No change was proposed for it: {why}", "",
        *([CURRENT_INPUT, ""] if record.get("original_input") is False else []),
        "Close this issue when the error is dealt with."])


def input_evidence(error, case) -> dict:
    if (error and error.get("run")) or (case and runtimes.RUN_CASE.fullmatch(case["id"])):
        return {"original_input": bool(case and runtimes.has_original_input(case))}
    return {}


# -- Adopt change

def adopt(hurm, proposal: Proposal, writes: list, case: dict | None = None, error: dict | None = None) -> dict:
    """Take one proposal through the gate. Returns what happened to it; `adopted` says whether
    governed memory changed, `pull_request` where the human was asked instead."""
    inputs = input_evidence(error, (error or {}).get("case"))
    said = {"proposal": proposal.id, "source": proposal.source, "name": proposal.name, "adopted": False, **inputs}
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
    question = {"proposal": proposal.id, "by": proposal.by, **inputs,
                "change": {"source": proposal.source, "name": proposal.name, "text": proposal.text,
                           "reason": proposal.reason},
                "evidence": proposal.evidence, "report": report, "candidate": promoted, "candidate_digest": digest}
    sources = hurm.memory.sources
    decision = hurm.human.submit(                    # cannot be taken back: a human's, and the run does not wait
        "adopt_or_rollback", question,
        f"Fix {(error or {}).get('id') or proposal.id}: {proposal.source}/{proposal.name}",
        pull_request_body(proposal, report, case, error, inputs),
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


# -- a change to the whole package: a builder's, made in a copy of it (sate/tree.py)

def is_builder(hurm, by) -> bool:
    """Whether the delegate tool BY reaches a child system, not an agent of this one."""
    tool = hurm.tooluse.get(by) if by else None
    return tool is not None and tool.mode == "delegate" and hasattr(tool.unit, "children")


def asked(iface, run, tool, unit, task) -> dict:
    """The builder asked from an agent's run: the assignment, written to the run's tool calls as
    any other call of the run is."""
    call, started = ToolCall(tool.name, tool.mode, fingerprint(task), "ok"), iface.hurm.runtime.clock()
    try:
        return iface.contact.assign(iface, run, tool, task, unit=unit)
    except Timeout:
        call.outcome = "unknown"
        raise
    except Stop:
        call.outcome = "stopped"
        raise
    except (Blocked, NotSent):                       # not sent, or sent and not received: no call that went well
        call.outcome = "refused"
        raise
    except Exception:
        call.outcome = "error"
        raise
    finally:
        call.elapsed_s = iface.hurm.runtime.clock() - started
        iface._log(run, call)


def build_change(hurm, by: str, error: dict, send) -> dict:
    """`_build`, and whatever a file that cannot be read or written raises on the way: between any
    two steps of the gate that ends the try, and never the run it was asked from."""
    try:
        return _build(hurm, by, error, send)
    except tree.UNREAD as problem:
        why = f"what the builder left could not be taken through the gate ({type(problem).__name__}: {problem})"
        hurm.runtime.log("not_promoted", {"error": error.get("id"), "by": by, "problem": why})
        return {"status": "not_accepted", "detail": "", "artifact": {"outcome": "refused", "reason": why, "adopted": False}}


def _build(hurm, by: str, error: dict, send) -> dict:
    """Hand ERROR to the builder BY reaches, on a copy of this system's package, and take what it
    built through every step that asks nobody: the fence, the binding, the load, the trial from an
    empty state on the task that failed. A tree that passes goes to `adopt_tree`. Returns what an
    Evolver's run would: `status`, `detail`, and under `artifact` what came of it.

    SEND(tool, unit, task) hands the task over as any assignment to a child system is handed over
    (satec/interaction.py): what it may spend is taken out of what is left here before it is
    sent, it has a receipt, and it is waited for no longer than the tool's timeout."""
    import package as packages
    runtime, tool = hurm.runtime, hurm.tooluse.get(by)
    builder = tool.unit
    case = error.get("case")
    original = runtime.run_input(error.get("run")) if not isinstance(case, dict) else None
    inputs = input_evidence(error, case) if isinstance(case, dict) else {"original_input": original is not None}

    def said(status, outcome, reason, **more):
        return {"status": status, "detail": "",
                "artifact": {"outcome": outcome, "reason": reason, "adopted": False, **inputs, **more}}
    if builder.hurm.runtime.rebuild is None or runtime.rebuild is None:
        return said("abstained", "not_built", "a trial copy asks no builder")
    proposal_id = f"{builder.name}-{error['id']}-{sum(b['error'] == error['id'] for b in runtime.logged('builds')) + 1}"
    at = runtime.dir.parent / "builds" / proposal_id
    runtime.log("builds", {"error": error["id"], "proposal": proposal_id, "by": by, "at": str(at)})
    try:
        tree.materialize(hurm, at)
        world = tree.world(at)
    except PackageError as problem:
        runtime.log("not_promoted", {"proposal": proposal_id, "problem": str(problem)})
        return said("not_accepted", "not_built", f"the package as it is in force could not be copied: {problem}")
    task = {"package": f"tree/{tree.TARGET}", "agent": error.get("agent"), "status": error.get("status"),
            "detail": error.get("detail", ""), "failed": error.get("failed", []),
            "tool_calls": error.get("tool_calls", []), "task": error.get("payload")}
    (world / "error.json").write_text(json.dumps(task, ensure_ascii=False, indent=1, default=str))
    live = runtime.replies is None
    unit = builder.hurm.runtime.rebuild(state_dir=at / "state", world=world, answers={},
                                        replies=None if live else builder.hurm.runtime.replies)
    hurm.human.check_stop(f"improve.{by}")           # a human who said stop is obeyed before a builder is started
    runtime.budget.charge("delegations", 1, f"improve.{by}")
    try:
        out = send(tool, unit, task)
    except (Blocked, Timeout, NotSent) as stopped:   # not sent, or not heard from in time: nothing was built
        return said("not_accepted", "not_built", f"the builder did not hand anything in: {stopped}")
    if out["status"] != "accepted":
        first = next((f.get("observation") for f in out["failed"] or [] if isinstance(f, dict)), None)
        return said(out["status"], "not_built",
                    f"the builder's run ended {out['status']}: {out['detail'] or first or 'nothing handed in'}")
    try:
        changed = tree.changes(at)
    except PackageError as problem:
        return said("not_accepted", "refused", str(problem))
    if not changed:
        return said("not_accepted", "no_change", "the builder changed nothing in the package")
    fenced = tree.fence(at, changed, error.get("agent"))
    if fenced:                                       # the definition of better, and who decides, stay where they are
        runtime.log("blocked", {"proposal": proposal_id, "protected": True, "problem": fenced})
        hurm.human.freeze({"proposal": proposal_id, "by": builder.name, "files": fenced,
                           "why": "a change to what judges the package is a human's to make; nothing of the change set is tried"})
        return said("not_accepted", "refused", "the change set holds what is a human's to change: " + "; ".join(fenced))
    try:
        made = tree.assemble(at, changed)
        target = made / "tree" / tree.TARGET
        packages.load(target)
    except tree.UNREAD as problem:                   # a file that is no text, a folder where a file is due
        return said("not_accepted", "refused", f"what the builder left is not a package: {problem}")
    brought = tree.brought(at, made)                 # a builder's change is a tool; a prompt alone is an Evolver's
    if not brought:
        runtime.log("not_promoted", {"proposal": proposal_id, "problem": "the change brings no tool"})
        return said("not_accepted", NO_TOOL, "the change brings no tool, new or rewritten: a builder hands in a tool, "
                    "and a change to a prompt alone is an Evolver's to propose")
    must = case if isinstance(case, dict) else retry_case(runtime, made, error, original)
    if isinstance(case, dict) and runtime.known_case(must["id"]) is not None \
            and not same_task(runtime.known_case(must["id"]), must):
        return said("not_accepted", "refused", f"the case {must['id']!r} the error came from is held by another task "
                                               "in the regression set: the task that failed could not be tried again")
    cases = runtime.cases()
    if must["id"] not in {c["id"] for c in cases}:
        cases.append(must)
    stood = runtime.run_cases(cases, live=live)
    unasked = runtimes.unasked(stood)
    if unasked:                                      # not failed: not run. Nothing shows what a change would fix there
        runtime.log("not_promoted", {"proposal": proposal_id, "problem": f"cases that could not be set up: {unasked}"})
        return said("not_accepted", "not_built", "the package as it stands could not be asked "
                                                 f"({', '.join(unasked)}): {next(r['detail'] for r in stood if r['id'] in unasked)}")
    before = {r["id"]: r["passed"] for r in stood}
    tried = runtime.run_cases(cases, live=live, package_dir=target)
    after = {r["id"]: r["passed"] for r in tried}
    used = sorted(set(brought) & set(next((r.get("called") or [] for r in tried if r["id"] == must["id"]), [])))
    evidence = {"baseline": tree.of(json.loads((at / "manifest.json").read_text())["files"]), "cases": sorted(before),
                "baseline_passed": sum(before.values()), "candidate_passed": sum(after.values()),
                "fixed": sorted(c for c in before if after[c] and not before[c]),
                "regressions": sorted(c for c in before if before[c] and not after[c]),
                "passed_with": sorted(c for c in after if after[c]), "must_fix": [must["id"]],
                "tools_brought": brought, "tools_called_on_the_task": used}
    if must["id"] in evidence["fixed"] and not evidence["regressions"] and not used:
        return said("not_accepted", "no_gain", f"{must['id']}, the task that failed, passes on the tree with no call to a tool "
                    f"the change brings ({', '.join(brought)}): the tool is not what made it pass", evidence=evidence)
    if must["id"] not in evidence["fixed"] or evidence["regressions"]:
        why = (f"cases lost with it: {', '.join(evidence['regressions'])}" if evidence["regressions"] else
               f"{must['id']}, the task that failed, " + ("passes without the change too" if before[must["id"]] else "fails with it as well"))
        return said("not_accepted", "no_gain", why, evidence=evidence)
    without = runtime.run_cases([must], live=live, package_dir=target, emptied=brought)   # called; and was what it
    if runtimes.unasked(without):                    # said what the task passed by. Not asked: not a task that needs the tool
        return said("not_accepted", "not_built", f"{must['id']} could not be asked with the tools emptied: "
                                                 f"{without[0]['detail']}", evidence=evidence)
    still = without[0]["passed"]
    evidence["passes_with_the_tools_emptied"] = still
    if still:
        return said("not_accepted", "no_gain", f"{must['id']}, the task that failed, passes as well with every tool the change "
                    f"brings emptied ({', '.join(brought)}): what the tool says is not what made it pass", evidence=evidence)
    carried = tree.carry_case(made, must)            # the task it was tried on joins with it, in the same write
    home = hurm.tooluse.home                         # shown is what an approval writes: the package on disk against the
    files = tree.written(home, made)                 # sealed target, with what memory holds and the package does not
    proposal = Proposal(proposal_id, builder.name, tree.SOURCE, tree.TARGET, tree.diff(home, made),
                        f"built by {builder.name} for {error['id']}: {', '.join(files)}", evidence)
    return {"status": "accepted", "detail": "", "artifact": adopt_tree(hurm, proposal, at, files, must, error)}


def retry_case(runtime, made, error: dict, original: dict | None) -> dict:
    """Use the first retry id that is free or already names this task, including in the tree."""
    case = {"payload": error.get("payload") or {}, "expect": {"status": "accepted"},
            **({"world": original} if original is not None else {}),
            **({"to": error["agent"]} if error.get("agent") else {})}
    path = Path(made) / "tree" / tree.TARGET / tree.CASES
    in_tree = {c.get("id"): c for c in (yaml.safe_load(path.read_text()) if path.is_file() else None) or []
               if isinstance(c, dict)}
    for n in itertools.count(1):
        case_id = f"retry-{error['id']}" + (f"-{n}" if n > 1 else "")
        held = [c for c in (runtime.known_case(case_id), in_tree.get(case_id)) if c is not None]
        if all(same_task(c, case) for c in held):
            return {"id": case_id, **case}


def adopt_tree(hurm, proposal: Proposal, at, files: list, must: dict, error: dict) -> dict:
    """The gate for a tree that was tried and gained. Runtime's final check, on the tree as it is
    sealed and from an empty state; the promotion; then the one step that is a human's."""
    at, runtime = Path(at), hurm.runtime
    made = at / "sealed"
    inputs = input_evidence(error, must)
    said = {"proposal": proposal.id, "source": proposal.source, "name": proposal.name, "adopted": False, **inputs}
    checked = tree.of(tree.files(made / "tree"))
    report = runtime.final_check(proposal, [must], package_dir=made / "tree" / tree.TARGET)
    if not report["passed"]:
        return {**said, "outcome": "refused", "reason": "Runtime's final check failed", "report": report}
    if tree.of(tree.files(made / "tree")) != checked:
        return {**said, "outcome": "refused", "reason": "the tree changed while it was checked", "report": report}
    brought = (proposal.evidence or {}).get("tools_brought") or []
    again = next((r.get("called") or [] for r in report["regression"] if r["id"] == must["id"]), [])
    if not set(brought) & set(again):                # the same condition as in the comparison, held here again:
                                                     # a change that brings no tool is refused here too
        return {**said, "outcome": "refused", "report": report,
                "reason": f"in Runtime's final check {must['id']} passed with no call to a tool the change brings"}
    made_from = json.loads((at / "manifest.json").read_text())["baseline"]   # what the tree was made from, not what
    shutil.copyfile(at / "manifest.json", made / "manifest.json")           # there is now: the two are compared below
    (made / "change.diff").write_text(proposal.text)
    (made / "proposal.json").write_text(json.dumps(
        {"kind": "tree", "proposal": proposal.__dict__, "case": None, "error": error.get("id"), "files": files,
         "tree": checked, "baseline": made_from}, ensure_ascii=False, indent=1, default=str))
    promoted = runtime.dir.parent / "promoted" / re.sub(r"[^A-Za-z0-9._-]", "_", proposal.id)
    shutil.rmtree(promoted, ignore_errors=True)
    promoted.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(made), str(promoted))            # can be taken back: made without asking anyone
    runtime.log("promoted", {"proposal": proposal.id, "source": proposal.source, "name": proposal.name,
                             "files": files, "at": str(promoted)})
    digest = sealed(promoted)                        # what the human is asked about, and nothing else, is adopted
    said = {**said, "candidate": str(promoted), "candidate_digest": digest, "files": files}
    question = {"proposal": proposal.id, "by": proposal.by, **inputs,
                "change": {"source": proposal.source, "name": proposal.name, "text": proposal.text, "reason": proposal.reason},
                "evidence": proposal.evidence, "report": report, "candidate": str(promoted), "candidate_digest": digest}
    from_tree = made_from.get("packages") or {}      # the copy a pull request is made in is held to it: every package
    decision = hurm.human.submit(
        "adopt_or_rollback", question, f"Fix {error.get('id') or proposal.id}: {', '.join(files)}",
        pull_request_body(proposal, report, None, error, inputs),
        lambda package_dir: tree.write_into(package_dir, promoted, made_from=from_tree or None), wait=False)
    if decision.how == "submitted":
        return {**said, "outcome": "submitted", "pull_request": decision.note,
                "reason": f"submitted as a pull request: {decision.note}"}
    if decision.how == "not_yet":
        return {**said, "outcome": "promoted", "question": decision.question,
                "reason": f"promoted to a candidate tree ({promoted}); the adoption waits for a human"}
    if decision.choice != "approve":
        return {**said, "outcome": "not_authorized", "reason": f"{decision.choice} ({decision.how}, {decision.by})"}
    try:
        touched = None if sealed(promoted) == digest else "the candidate changed after it was promoted"
    except (OSError, ValueError) as failure:
        touched = f"the candidate cannot be read ({type(failure).__name__})"
    if touched:                                      # not what the human was asked about: a human is told
        runtime.log("blocked", {"candidate": str(promoted), "protected": True, "problem": touched})
        hurm.human.freeze({"candidate": str(promoted), "proposal": proposal.id,
                           "why": f"an approval for a change that is not the one asked about: {touched}"})
        return {**said, "outcome": "frozen", "frozen": True,
                "reason": f"approved, but it is not what the human was asked about: {touched}"}
    if json.loads(json.dumps(tree.baseline(hurm), default=str)) != made_from:
        runtime.log("stale_approvals", {"candidate": str(promoted), "proposal": proposal.id,
                                        "problem": "the package changed while the tree was built and tried"})
        return {**said, "outcome": "stale", "reason": "approved, but the package changed while the tree was built and "
                                                      "tried: it is to be built again"}
    try:
        record = adopted_tree(hurm, promoted, proposal.id, digest, decision.by, made_from)
    except tree.Moved as moved:                      # between the check above and the write: held under the lock
        runtime.log("stale_approvals", {"candidate": str(promoted), "proposal": proposal.id, "problem": str(moved)})
        return {**said, "outcome": "stale", "reason": f"approved, but {moved}: it is to be built again"}
    except (PackageError, OSError) as failed:        # the write did not go through, and was taken back as far as it could be
        return {**said, "outcome": "not_written", "reason": not_written(hurm, promoted, proposal.id, failed)}
    return {**said, **record, "adopted": True, "outcome": "adopted", "authorized_by": decision.by}


def not_written(hurm, promoted, proposal_id, failed) -> str:
    """An approved tree could not be written into the package. Written down, and a human is told:
    the write was taken back, or the failure names the files that are not as they were."""
    why = f"approved, but the change could not be put into the package ({type(failed).__name__}): {failed}"
    hurm.runtime.log("blocked", {"candidate": str(promoted), "proposal": proposal_id, "problem": why})
    hurm.human.freeze({"candidate": str(promoted), "proposal": proposal_id, "why": why})
    return why


def adopted_tree(hurm, promoted, proposal_id: str, digest: str, by: str, made_from: dict) -> dict:
    """The write a human authorized: the package holds what the sealed tree holds, read back. It
    is made only while the system is still what the tree was made from (MADE_FROM), which is
    looked at once more when nobody else can write."""
    with contextlib.ExitStack() as held:             # no case joins any set of the system from the last look to the write
        for _, theirs in sorted(tree.units(hurm), key=lambda unit: str(unit[1].runtime.dir)):
            held.enter_context(theirs.runtime.holding_cases())
        touched = tree.write_into(hurm.tooluse.home, promoted,
                                  still=lambda: json.loads(json.dumps(tree.baseline(hurm), default=str)) == made_from)
    record = {"source": tree.SOURCE, "name": tree.TARGET, "version": digest[:12], "digest": digest, "files": touched,
              "readback": True}
    hurm.runtime.log("adoptions", {**record, "proposal": proposal_id, "authorized_by": by})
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
                                     proposal.text, case, children_at=home)    # the copy is of the package alone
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


TREE = "the package's files"                             # the key of the package digest in a baseline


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
    """`_adopt_promoted`; and a file that cannot be read on the way is no adoption and no end of
    the pass over the errors: written down, and a human is told."""
    try:
        return _adopt_promoted(hurm, fix, by)
    except OSError as failed:
        return {"adopted": False, "frozen": True, "why": not_written(hurm, fix.get("candidate"), None, failed)}


def _adopt_promoted(hurm, fix: dict, by: str) -> dict:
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
    stale, whole = None, kept.get("kind") == "tree"
    proposal = None if whole else Proposal(**kept["proposal"])
    if proposal is not None and already_adopted(hurm, proposal, kept.get("baseline")):   # an adoption cut off after the definition was written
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
    if kept.get("baseline") != (tree.baseline(hurm) if whole else baseline(hurm)):
        now = tree.baseline(hurm) if whole else baseline(hurm)
        was = kept.get("baseline") or {}
        names = lambda part: part if isinstance(part, dict) else {}   # noqa: E731  (a part that is a list is named whole)
        moved = sorted(f"{sid}/{name}" for sid in set(now) | set(was)
                       for name in set(names(now.get(sid))) | set(names(was.get(sid)))
                       if names(now.get(sid)).get(name) != names(was.get(sid)).get(name))
        moved += sorted(sid for sid in set(now) | set(was)
                        if not isinstance(now.get(sid, was.get(sid)), dict) and now.get(sid) != was.get(sid))
        stale = (f"the {'package' if whole else 'definitions'} changed since the candidate was checked "
                 f"({', '.join(moved) or 'no baseline kept'})")
    elif case is not None and hurm.runtime.case_problem(case):
        stale = f"the case it brings cannot join the regression set: {hurm.runtime.case_problem(case)}"
    if stale:                                        # checked on another system than the one it would join
        hurm.runtime.log("stale_approvals", {"candidate": str(at), "proposal": change.get("id"), "problem": stale})
        return {"adopted": False, "stale": True, "why": f"approved, but not on what it was checked against: {stale}; "
                                                         "it is to be checked again"}
    if whole:                                        # the files of the sealed tree, and nothing else
        try:
            return adopted_tree(hurm, at, change.get("id"), now, by, kept.get("baseline"))
        except tree.Moved as moved:
            hurm.runtime.log("stale_approvals", {"candidate": str(at), "proposal": change.get("id"), "problem": str(moved)})
            return {"adopted": False, "stale": True, "why": f"approved, but not on what it was checked against: {moved}; "
                                                             "it is to be checked again"}
        except (PackageError, OSError) as failed:
            return {"adopted": False, "frozen": True, "why": not_written(hurm, at, change.get("id"), failed)}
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


def pull_request_body(proposal: Proposal, report: dict, case, error, inputs: dict) -> str:
    ev = proposal.evidence or {}
    lines = [f"A fix proposed by `{proposal.by}`, for an error the system wrote down. **Merge to adopt it, close to reject it.**", ""]
    if error:
        where = f"regression case `{error['case']['id']}`" if isinstance(error.get("case"), dict) else "a run"
        lines += [f"**The error:** `{error.get('id')}`, from {where}.", ""]
    if inputs.get("original_input") is False:
        lines += [CURRENT_INPUT, ""]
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

def write_into_package(package_dir, sources: dict, source: str, name: str, text: str, case=None, children_at=None) -> list:
    """Write one definition, and a case, into the package at PACKAGE_DIR, keeping every comment.
    Returns the files changed, relative to the package. The package is read back: the text must
    come out as given, and nothing else may change. CHILDREN_AT: where the child systems the
    package names are named from, when PACKAGE_DIR is a copy of the package alone."""
    import package as packages
    package_dir = Path(package_dir)
    before = packages.load(package_dir, children_at)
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
    after = packages.load(package_dir, children_at)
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
    n, by, then = spec.get("n"), spec.get("by"), spec.get("then")
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        return [f"{agent}.improve: n is the number of passes through the task loop, 1 or more"]
    if n == 1:
        return [f"{agent}.improve: with n = 1 the loop is off; `{key}` has no use" for key, v in (("by", by), ("then", then)) if v][:1]
    if by not in whitelist:
        return [f"{agent}.improve: with n > 1 it hands its runs to an Evolver, a delegate tool on its whitelist"]
    if tools is not None and tools[by]["kind"] != "delegate":
        return [f"{agent}.improve: {by!r} is not a delegate tool"]
    if then is None:
        return []
    if then == by:
        return [f"{agent}.improve: `then` is the builder itself: what it answers with no tool goes on to an Evolver"]
    if then not in whitelist:
        return [f"{agent}.improve: `then` names an Evolver, a delegate tool on its whitelist"]
    if tools is not None and tools[then]["kind"] != "delegate":
        return [f"{agent}.improve: {then!r} is not a delegate tool"]
    if tools is not None and "system" not in tools[by]:
        return [f"{agent}.improve: `then` takes what only a builder leaves, a change that brings no tool; "
                f"{by!r} is not a builder"]
    if tools is not None and "system" in tools[then]:
        return [f"{agent}.improve: {then!r} is a builder: an error goes on to an Evolver, an agent of this system"]
    return []


def build(spec: dict) -> Improve:
    return Improve(spec)
