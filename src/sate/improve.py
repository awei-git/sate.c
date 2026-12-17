"""E · Improve, and Adopt change: propose, test, compare; then version, record, roll back.

Reads the `improve` part of one agent file (agents/<name>.yaml):

    improve: {n: 1}                       the improvement loop is off; Act and Evaluate still repeat
    improve: {n: 2}                       after an error, the agent proposes a change to its own prompt
    improve: {n: 2, by: ask.evolver}      after an error, hand it to an Evolver once

Improve fixes errors. It starts only after the task loop has produced an Output that is an error,
which Runtime has already written down. With no `by`, the agent itself proposes a new text of
its own prompt, asked in the engine's words (OWN below), so that a prompt that went wrong does not
stand in the way of its fix; it can change nothing else. With `by`, an Evolver proposes. Either
way the change is compared with the pinned baseline on the regression set Runtime runs, and it
must make the error go away. A supported gain goes to Adopt change; the adopted version is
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
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from hurm.memory import mint
from records import Check, ModelFailed, PackageError, Proposal
from sate.act import parse_reply, render

HUMAN_SUPPORT = "human"         # a proposal aimed here is a recommendation and is never adopted
FIELDS = ("source", "name", "text", "reason")


# What an agent is asked when it improves itself. It is the engine's, not the agent's: an agent
# whose own prompt is what went wrong is still asked in words that work.
OWN = """One of your runs went wrong. You may change one thing: your own prompt, given below. Runtime
will run the regression cases with and without your change. The change must make this failure go
away and break nothing, and a person decides whether it is adopted.

Your prompt as it stands:
<prompt>
{prompt}
</prompt>

What happened. "failed" says which checks failed and what they saw, "detail" why the run stopped,
"tool_calls" what the run did, in order, and "task" what you were given:
{run}

If no change to your prompt can fix this, say why as a blocker. Otherwise give the whole new text
of your prompt. Change only what the failure calls for, and keep every mark in single braces
exactly as it is. Add a case that shows the failure: the task exactly as given, and an "expect"
that names the status a right run ends in.

Reply with one JSON object and nothing else. One of:
{"artifact": {"text": "<your whole new prompt>", "reason": "<what went wrong, and how this fixes it>", "case": {"payload": <the task exactly as given>, "expect": {"status": "accepted"}}}}
{"blocker": "<why no change to your prompt can fix this>"}"""


class Improve:
    def __init__(self, spec: dict):
        self.n, self.by = spec["n"], spec.get("by")

    def run(self, agent, run, output, error: dict) -> bool:
        """One improvement step after OUTPUT, which is the ERROR Runtime wrote down. True: a change
        was adopted, so the input is refreshed and the agent goes back to Create. False: no gain,
        or stop."""
        iface = agent.interface
        iface.hurm.runtime.beat(agent.name, run.run_id, "improve")
        seen = {"status": output.status, "artifact": output.artifact, "failed": output.failed,
                "detail": output.detail, "tool_calls": [f"{c.name}: {c.outcome}" for c in run.tool_calls]}
        adopted, why, _ = self.attempt(agent, run, seen, error)
        if not adopted:                              # the Output says why nothing changed
            output.detail = f"{output.detail}; improve: {why}".lstrip("; ")
        run.stages.append("adopt" if adopted else "no-gain")
        return adopted

    def attempt(self, agent, run, seen: dict, error: dict) -> tuple:
        """One try at ERROR: by the agent itself, or by the Evolver `by` names. Written down
        against the error. Returns (adopted, why not)."""
        iface = agent.interface
        if self.by:
            back = iface.call(run, self.by, target=agent.name, task=run.assignment.payload,
                              error={"id": error["id"]}, **{k: seen[k] for k in ("status", "artifact", "failed")})
        else:
            back = own(agent, run, seen, error)
        result = back["artifact"] if isinstance(back["artifact"], dict) else {}
        adopted = back["status"] == "accepted" and bool(result.get("adopted"))
        why = back["detail"] or result.get("reason") or result.get("outcome") or "no change proposed"
        by = self.by or agent.name
        record = fix_record(iface.hurm, by, back, adopted, why, error)
        iface.hurm.runtime.record_fix(error["id"], record)
        return adopted, f"{by} returned {back['status']}: {why}", record


def own(agent, run, seen: dict, error: dict) -> dict:
    """The agent proposes a change to its own prompt, with its own model, in the engine's words.
    The proposal is compared and adopted as an Evolver's is; it can touch nothing but that prompt."""
    hurm = agent.interface.hurm
    shown = json.dumps({**seen, "task": run.assignment.payload}, ensure_ascii=False, indent=1, default=str)
    try:
        reply = parse_reply(hurm.runtime.infer(run.binding, render(OWN, prompt=hurm.memory.read("prompts", agent.name),
                                                                    run=shown)))
    except ModelFailed as bad:
        return {"status": "error", "detail": f"its proposal could not be read: {bad}", "artifact": None}
    if "blocker" in reply:
        return {"status": "blocked", "detail": str(reply["blocker"]), "artifact": None}
    given = reply.get("artifact") if isinstance(reply.get("artifact"), dict) else {}
    case = given.get("case")
    if isinstance(case, dict):                       # the engine names it, so that its id is new
        case = {**case, "id": f"{error['id']}-{agent.name}", "to": agent.name}
    proposal = {"source": "prompts", "name": agent.name, "text": given.get("text"), "reason": given.get("reason"),
                **({"case": case} if case is not None else {})}
    check = compare(hurm, proposal, error, agent.name)
    if not check.passed:
        return {"status": "not_accepted", "artifact": {"evidence": check.observation},
                "detail": f"gain-over-baseline: {json.dumps(check.observation, default=str)[:300]}"}
    result = adopt(hurm, Proposal(run.run_id, agent.name, "prompts", agent.name, proposal["text"], proposal["reason"],
                                  check.observation), ["prompts"], case=case, error=error)
    if result["adopted"] and isinstance(case, dict):
        hurm.runtime.add_case(case)
    return {"status": "accepted", "detail": "", "artifact": {"evidence": check.observation, **result}}


def fix_record(hurm, by: str, back: dict, adopted, why: str, error: dict) -> dict:
    """What came of one try at fixing ERROR. A pull request that waits for the human is named; an
    error the Evolver says no change can fix goes to the human as an issue, if they are asked by
    pull request."""
    result = back["artifact"] if isinstance(back["artifact"], dict) else {}
    record = {"by": by, "adopted": bool(adopted), "status": back["status"], "why": None if adopted else why,
              "proposal": result.get("proposal"), "version": result.get("version")}
    if isinstance(result.get("evidence"), dict):     # what the comparison showed, for whoever reads the record
        record["evidence"] = {k: result["evidence"][k] for k in ("fixed", "regressions", "must_fix", "runs", "passes",
                                                                 "still_failing")
                              if k in result["evidence"]}
    if isinstance(result.get("report"), dict):
        r = result["report"]
        record["final_check"] = {"passed": r.get("passed"), "unstable": r.get("unstable"), "already_failing": r.get("already_failing"),
                                 "failed": [x["id"] for x in r.get("regression", []) if not x.get("passed")]}
    if result.get("pull_request"):
        record["pull_request"] = result["pull_request"]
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


def compare(hurm, a, error, by: str) -> Check:
    """The outcome of a proposal A for ERROR: benefit and regressions against the baseline, on the
    same case set, run by Runtime. In a copy of the system nothing is compared."""
    if not isinstance(a, dict) or any(not isinstance(a.get(k), str) or not a[k] for k in FIELDS):
        return Check("gain-over-baseline", "outcome", False, {"problem": f"a proposal gives {', '.join(FIELDS)}"}, by=by)
    if a["source"] == HUMAN_SUPPORT:         # nothing to run: it can only be recommended
        return Check("gain-over-baseline", "outcome", True, {"recommendation": True}, by=by)
    case = a.get("case")
    if isinstance(case, dict) and error and isinstance(error.get("case"), dict) and case.get("id") == error["case"]["id"]:
        case = None                                  # the error's own case again: it is in the set and must pass
    if case is not None and not (isinstance(case, dict) and isinstance(case.get("id"), str)
                                 and isinstance(case.get("payload"), dict) and isinstance(case.get("expect"), dict)
                                 and "status" in case["expect"]):
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": "the case that comes with a proposal gives `id`, `payload` and an `expect` "
                                 "that names a status"}, by=by)
    if case is not None and case["id"] in {c["id"] for c in hurm.runtime.cases()}:
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": f"the case {case['id']!r} is already in the regression set; a new case has an id of its own"}, by=by)
    own = [case] if isinstance(case, dict) else []
    if error is not None and not own and not isinstance(error.get("case"), dict):
        return Check("gain-over-baseline", "outcome", False,
                     {"problem": "the error came from a run, not a case: a fix brings a case that shows it"}, by=by)
    if hurm.human.package_dir is None:               # a copy: what is tried there is the proposal itself
        return Check("gain-over-baseline", "outcome", True,
                     {"compared": False, "why": "a copy of the system runs no comparison and adopts nothing"}, by=by)
    cases = hurm.runtime.cases() + own
    if error is not None and isinstance(error.get("case"), dict) and error["case"]["id"] not in {c["id"] for c in cases}:
        cases.append(error["case"])
    must = [c["id"] for c in own] + ([error["case"]["id"]] if error and isinstance(error.get("case"), dict) else [])
    live = hurm.runtime.replies is None
    k = hurm.runtime.spec["regression"].get("repeat", 1) if live else 1     # a recorded reply gives one answer

    seen = {}                                        # what a case that must be fixed ended in, last, with the change

    def tally(overrides=None):                       # case id -> passed, once for each of the k runs
        runs = [{r["id"]: r for r in hurm.runtime.run_cases(cases, overrides, live=live)} for _ in range(k)]
        if overrides:
            seen.update({c: {k2: str(runs[-1][c].get(k2))[:300] for k2 in ("status", "detail", "problems")}
                         for c in must if not runs[-1][c]["passed"]})
        return {c["id"]: [run[c["id"]]["passed"] for run in runs] for c in cases}
    before, after = tally(), tally({a["source"]: {a["name"]: a["text"]}})
    # A case passes when it passed every run. A fix shows its failure before at least once and never after;
    # a case that did not pass every run before can be neither fixed by luck nor broken by the change.
    evidence = {"baseline": hurm.memory.versions(a["source"]).get(a["name"]), "cases": sorted(before), "runs": k,
                "baseline_passed": sum(all(v) for v in before.values()),
                "candidate_passed": sum(all(v) for v in after.values()),
                "fixed": sorted(c for c in before if all(after[c]) and not all(before[c])),
                "regressions": sorted(c for c in before if all(before[c]) and not all(after[c])),
                "passed_with": sorted(c for c in after if all(after[c])),
                "passed_before": sorted(c for c in before if all(before[c]))}
    if seen:
        evidence["still_failing"] = seen
    if k > 1:
        evidence["passes"] = {c: f"{sum(before[c])}/{k} -> {sum(after[c])}/{k}" for c in sorted(before)}
    evidence["must_fix"] = must
    gained = all(c in evidence["fixed"] for c in must) if must else bool(evidence["fixed"])
    return Check("gain-over-baseline", "outcome", bool(gained) and not evidence["regressions"], evidence, by=by)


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
        return {**said, "outcome": "refused", "reason": f"{proposal.source!r} holds the protected criteria"}
    if proposal.source not in writes:                # outside the proposer's authority: it goes to its owner
        hurm.human.hold("adopt_or_rollback", {"sent_to_owner": proposal.__dict__})
        return {**said, "outcome": "sent_to_owner", "reason": f"{proposal.by} may not write {proposal.source!r}"}
    report = hurm.runtime.final_check(proposal)      # Runtime's final check: the regression set, rerun
    if not report["passed"]:
        return {**said, "outcome": "refused", "reason": "Runtime's final check failed", "report": report}
    question = {"proposal": proposal.id, "by": proposal.by,
                "change": {"source": proposal.source, "name": proposal.name, "text": proposal.text,
                           "reason": proposal.reason},
                "evidence": proposal.evidence, "report": report}
    sources = hurm.memory.sources
    decision = hurm.human.submit(
        "adopt_or_rollback", question,
        f"Fix {(error or {}).get('id') or proposal.id}: {proposal.source}/{proposal.name}",
        pull_request_body(proposal, report, case, error),
        lambda package_dir: write_into_package(package_dir, sources, proposal.source, proposal.name, proposal.text, case))
    if decision.how == "submitted":                  # the pull request is the question; its merge is the write
        return {**said, "outcome": "submitted", "pull_request": decision.note,
                "reason": f"submitted as a pull request: {decision.note}"}
    if decision.choice != "approve":                 # rejected, or nobody answered: nothing is written
        return {**said, "outcome": "not_authorized", "reason": f"{decision.choice} ({decision.how}, {decision.by})"}
    record = hurm.memory.commit(mint("reusable-change", proposal.id, decision.by),
                                proposal.source, proposal.name, proposal.text)
    hurm.runtime.log("adoptions", {**record, "proposal": proposal.id, "authorized_by": decision.by})
    return {**said, **record, "adopted": True, "outcome": "adopted", "authorized_by": decision.by}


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
    if by is None:                                   # the agent improves its own prompt
        return []
    if by not in whitelist:
        return [f"{agent}.improve: `by` names an Evolver, a delegate tool on its whitelist; without it the agent improves itself"]
    if tools is not None and tools[by]["kind"] != "delegate":
        return [f"{agent}.improve: {by!r} is not a delegate tool"]
    return []


def build(spec: dict) -> Improve:
    return Improve(spec)
