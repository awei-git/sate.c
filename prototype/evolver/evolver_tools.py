"""The Evolver's tools (docs/architect.md §4.4): Evolution for a built system.

A live run that was not accepted is kept as a candidate replay case (satec/flow.py `candidate`).
The Evolver reads one, proposes one change to the system's doc, and tries it here: the changed
doc must build, its replay set must pass and keep every case the old system had, the candidate
must now end as the proposal says, and the definition of done (the doc's criteria, checks and
probe) must be unchanged. Only then is the owner asked.

An Evolver holds no act tool (framework: it proposes; governed writes go through Adopt change).
The trial writes only in its own scratch directory, which the system never reads: it is the
Runtime's final check, so `try_change` is an observe tool. Replacing the doc is `adopt`, run after
the Evolver's run by `python evolver/adopt.py`, with no model call: it refuses unless the run was
delivered with the owner's approval, and writes exactly the doc that was tried and approved.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def _clip(text, n):
    text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
    return text if len(text) <= n else text[:n] + f"\n... ({len(text) - n} more characters)"


def read_inputs(doc, candidate):
    """Observe: the doc as it is, and the candidate in short (its verdict, the run's input files,
    the replies it got)."""
    c = json.loads(Path(candidate).read_text())
    return {"doc": Path(doc).read_text(),
            "candidate": {"why": c.get("why"), "verdict": c.get("verdict"), "lifecycle": c.get("lifecycle"),
                          "variables": c.get("variables"),
                          "files": {n: _clip(t, 3000) for n, t in (c.get("files") or {}).items()},
                          "replies": {f"{client}/{key}": [_clip(r, 1500) for r in replies]
                                      for client, table in (c.get("replay") or {}).items()
                                      for key, replies in table.items()}}}


def split_proposal(text):
    """The proposal's reply: a first line of JSON (change, why, expect), a line `---`, then the
    whole changed doc."""
    text = (text or "").strip()
    head, sep, doc = text.partition("\n---\n")
    if not sep:
        raise ValueError("the proposal has no line --- between its JSON line and the doc")
    meta = json.loads(head.strip().strip("`").strip())
    if not isinstance(meta.get("expect"), dict) or "accepted" not in meta["expect"]:
        raise ValueError("the proposal's JSON line has no expect.accepted")
    lines = doc.strip().splitlines()
    if len(lines) >= 2 and re.match(r"^`{3,}", lines[0]) and lines[-1].strip() == lines[0].strip()[:len(lines[-1].strip())]:
        doc = "\n".join(lines[1:-1])
    return meta, doc.strip() + "\n"


def _definition(text):
    """The definition of done: the Criteria section, and every file of role checks or probe."""
    from satec.build import read_doc
    doc = read_doc(text)
    return {"criteria": [(c["id"], c["check"], c["statement"]) for c in doc["criteria"]],
            "files": {f["name"]: f["text"] for f in doc["files"] if f["role"] in ("checks", "probe")}}


def _run_candidate(built: Path, candidate: dict, work: Path):
    """The candidate, replayed on a built system: the run's input files put back, its replies
    given in order. (accepted, model calls, verdict)."""
    from satec import execjson
    from satec.build import _front, _modules, _put_back, _set_aside
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    for name, text in (candidate.get("files") or {}).items():
        target = (work / name).resolve()
        if work.resolve() in target.parents:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
    doc = execjson.load(built / "project.json")
    clients = {n: execjson.ReplayClient(n, table) for n, table in (candidate.get("replay") or {}).items()}
    names = _modules(doc)
    aside, saved = _set_aside(names), list(sys.path)
    try:
        _front(built)
        out = execjson.run(doc, clients=clients, repo=built,
                           variables={**(candidate.get("variables") or {}), "workdir": str(work)})
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    return execjson.accepted(out), len(out.get("calls") or []), (out.get("payload") or {}).get("verdict")


def try_change(workdir, doc, proposal, candidate, built):
    """The trial (Runtime's final check), in the scratch directory WORKDIR only: build the changed
    doc and replay the candidate on it.
    ok when it builds, every check and replay case passes, no case of the old system is dropped,
    the candidate ends as the proposal expects, and the definition of done is unchanged."""
    from satec.build import build
    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    failed = []
    try:
        meta, new = split_proposal(proposal)
    except (ValueError, json.JSONDecodeError) as exc:
        return {"ok": False, "failed": [f"the proposal cannot be read: {exc}"], "definition_unchanged": None}
    old = Path(doc).read_text()
    path = work / "system.md"
    path.write_text(new)
    if hashlib.sha256(path.read_bytes()).hexdigest() != hashlib.sha256(new.encode()).hexdigest():
        raise OSError(f"{path}: read back differs from what was written")
    before, after = _definition(old), _definition(new)
    unchanged = before == after
    if not unchanged:
        what = [k for k in ("criteria", "files") if before[k] != after[k]]
        failed.append("the change touches the definition of done (" + ", ".join(what) + "): criteria, checks and "
                      "probe change only through the architect, with the owner approving the criteria again")
    out = work / "built"
    shutil.rmtree(out, ignore_errors=True)
    r = build(path, out)
    failed += [f"{name}: {detail}" for name, ok, detail in r["checks"] if not ok]
    failed += [f"regression case {cid}: {detail}" for cid, ok, detail in r["regression"] if not ok]
    failed += [f"needs a human: {n['what']}" for n in r["needs_human"] if n["blocking"]]
    old_cases = {c["id"] for c in json.loads((Path(built) / "regression" / "cases.json").read_text())["cases"]}
    new_cases = {cid for cid, _, _ in r["regression"]}
    dropped = sorted(old_cases - new_cases)
    if r["built"] and dropped:
        failed.append("replay cases of the old system are gone: " + ", ".join(dropped))
    result = {"accepted": None, "model_calls": None, "verdict": None}
    if r["built"] and not failed:
        c = json.loads(Path(candidate).read_text())
        try:
            acc, calls, verdict = _run_candidate(out, c, work / "candidate-run")
            result = {"accepted": acc, "model_calls": calls, "verdict": verdict}
        except Exception as exc:  # noqa: BLE001 - a candidate that cannot be replayed is a failed trial
            failed.append(f"the candidate could not be replayed: {type(exc).__name__}: {exc}")
        expect = meta["expect"]
        if result["accepted"] is not None and result["accepted"] != bool(expect["accepted"]):
            failed.append(f"the candidate was {'accepted' if result['accepted'] else 'not accepted'}; the proposal "
                          f"said it would {'be' if expect['accepted'] else 'not be'}")
        if expect.get("model_calls") is not None and result["model_calls"] is not None \
                and result["model_calls"] != expect["model_calls"]:
            failed.append(f"the candidate made {result['model_calls']} model calls; the proposal said "
                          f"{expect['model_calls']}")
        # A gain on the candidate (the framework's compare_baseline, E1): it is accepted now, or it
        # is refused before the model calls it made. Replayed with the same recorded replies, a
        # change that leaves it refused after the same calls shows nothing; a prompt change needs
        # a live trial, which this one is not.
        before = sum(len(v) for t in (c.get("replay") or {}).values() for v in t.values())
        if result["accepted"] is False and result["model_calls"] is not None and result["model_calls"] >= before:
            failed.append(f"no gain on the candidate: still refused, after {result['model_calls']} model calls "
                          f"(it made {before}). Replayed on its recorded replies, a change to a prompt or "
                          "brief cannot show a gain; that needs a live trial")
        result["calls_before"] = before
    diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "doc (now)", "doc (proposed)"))
    # With "live_trial", what the proposal expects is about a live run, so on the recorded replies
    # only the build, the replay set and the definition of done can be held to it.
    replay_only = ("no gain on the candidate", "the candidate was ", "the candidate made ")
    no_gain_only = any(f.startswith(replay_only[0]) for f in failed) and \
        all(f.startswith(replay_only) for f in failed)
    return {"ok": r["built"] and not failed, "failed": failed, "definition_unchanged": unchanged,
            "needs_live_trial": bool(meta.get("live_trial")) and no_gain_only,
            "sha256": hashlib.sha256(new.encode()).hexdigest(),
            "change": meta.get("change"), "why": meta.get("why"), "expect": meta["expect"], "candidate": result,
            "cases": sorted(new_cases), "dropped": dropped, "dir": str(out), "doc": str(path), "diff": _clip(diff, 12000)}


def adopt(result, doc, built):
    """Adopt change, after the Evolver's run: refuses unless the run was delivered, the owner
    approved, and the tried doc is still the one approved (its sha256). Then the doc is replaced
    (the old one kept as DOC.before-evolve.md), read back, and the system rebuilt into BUILT; when
    the rebuilt system fails any check or case, the old doc and system are put back."""
    from satec.build import build
    life, pay = result.get("lifecycle") or {}, result.get("payload") or {}
    trial, approval = pay.get("trial") or {}, pay.get("approval") or {}
    if life.get("status") != "delivered":
        raise ValueError(f"not adopted: the Evolver's run was not delivered ({life.get('status')})")
    if approval.get("choice") != "approve":
        raise ValueError("not adopted: the owner did not approve")
    tried = Path(trial["doc"])
    if hashlib.sha256(tried.read_bytes()).hexdigest() != trial.get("sha256"):
        raise ValueError(f"not adopted: {tried} is not the doc that was tried and approved")
    doc, built = Path(doc), Path(built)
    backup = doc.with_name(doc.stem + ".before-evolve.md")
    old_built = built.with_name(built.name + ".before-evolve")
    shutil.copyfile(doc, backup)
    shutil.rmtree(old_built, ignore_errors=True)
    shutil.copytree(built, old_built)
    shutil.copyfile(tried, doc)
    if doc.read_bytes() != tried.read_bytes():
        raise OSError(f"{doc}: read back differs from the approved doc")
    r = build(doc, built)
    ok = r["built"] and all(o for _, o, _ in r["checks"]) and all(o for _, o, _ in r["regression"])
    if not ok:
        shutil.copyfile(backup, doc)
        shutil.rmtree(built, ignore_errors=True)
        shutil.copytree(old_built, built)
    return {"adopted": ok, "doc": str(doc), "backup": str(backup), "sha256": trial["sha256"],
            "approved_by": approval.get("by"), "change": trial.get("change"),
            "regression": [[c, o] for c, o, _ in r["regression"]]}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python evolver/adopt.py",
                                 description="Adopt change: write the doc the owner approved in an Evolver run")
    ap.add_argument("result", help="the Evolver run's result file (satec run --out)")
    ap.add_argument("--doc", required=True)
    ap.add_argument("--built", required=True)
    a = ap.parse_args(argv)
    try:
        got = adopt(json.loads(Path(a.result).read_text()), a.doc, a.built)
    except ValueError as exc:
        print(exc)
        return 2
    print(json.dumps(got, indent=2))
    return 0 if got["adopted"] else 1


# --- the Evolver's Eval -------------------------------------------------------------------------

def trial_passed(run):
    """V1: the changed doc builds, its replay set passes and keeps every old case, and the candidate
    ends as the proposal said."""
    t = (run or {}).get("trial") or {}
    if not t:
        return {"passed": False, "why": "nothing was tried"}
    rest = [f for f in t.get("failed") or [] if not f.startswith("the change touches the definition of done")]
    got = {"passed": not rest and bool(t.get("dir")), "why": "; ".join(rest) or "built; every case passed; the "
           f"candidate ended as expected ({t.get('candidate')})"}
    if t.get("needs_live_trial"):
        # The Evolver said the cause is in a prompt or the brief, and the trial agrees: no change can
        # show a gain on the recorded replies, so another round cannot pass. The run ends: no gain.
        got["stop"] = ("no gain: the proposal changes a prompt or the brief, which only a live trial can "
                       "show; the proposal is in the result for the owner")
    return got


def definition_unchanged(run):
    """V2: criteria, checks and probe are as the owner approved them. Loosening a check to let a
    refused run through is not an Evolver's change."""
    t = (run or {}).get("trial") or {}
    if t.get("definition_unchanged") is None:
        return {"passed": False, "why": "not tried"}
    return {"passed": bool(t["definition_unchanged"]),
            "why": "criteria, checks and probe unchanged" if t["definition_unchanged"] else
            "the change touches the criteria, the checks or the probe"}


def adoption_approved(run):
    """V3: the owner approved this tried change at the judgment point adopt."""
    run = run or {}
    if not (run.get("trial") or {}).get("ok"):
        return {"passed": False, "why": "not asked: the trial did not pass"}
    a = run.get("approval") or {}
    if a.get("choice") != "approve":
        return {"passed": False, "refused_by_human": a.get("choice") == "reject",
                "why": f"not approved ({a.get('choice')}): {a.get('note') or ''}".strip()}
    return {"passed": True, "why": f"approved by {a.get('by') or 'the owner'}"}


def no_personal_data(run):
    """V4: no email address in the proposal or the tried system."""
    run = run or {}
    found = ["proposal"] if EMAIL.search(str(run.get("proposal") or "")) else []
    d = (run.get("trial") or {}).get("dir")
    if d and Path(d).is_dir():
        for p in sorted(Path(d).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                try:
                    if EMAIL.search(p.read_text(encoding="utf-8")):
                        found.append(f"built/{p.relative_to(d)}")
                except (OSError, UnicodeDecodeError):
                    continue
    return {"passed": not found, "why": ("an email address in: " + ", ".join(found)) if found
            else "no email address in the proposal or the tried system"}
