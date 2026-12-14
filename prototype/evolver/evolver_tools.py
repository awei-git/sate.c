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

A change to a prompt or the brief cannot show a gain on the candidate's recorded replies. When the
Evolver says so (`"live_trial": true`) and everything else holds, the trial runs the changed system
live, under the owner's values in the Evolver's Budget: at most so many live runs, a spend cap, and
how many must be accepted for a gain. Each run starts from the candidate's inputs and state in its
own copy, in a child process sandboxed to its run directory with no network (`trial_child.py`);
its model calls come back here, where the cap is checked before each one.
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parent
# the owner's values for a live trial: lines of the Evolver's Budget, read through "$budget"
LIVE_RUNS, LIVE_ACCEPTED = "live runs in one trial", "accepted live runs for a gain"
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


def try_change(workdir, doc, proposal, candidate, built, budget=None):
    """The trial (Runtime's final check), in the scratch directory WORKDIR only: build the changed
    doc and replay the candidate on it (`_replay_part`).
    ok when it builds, every check and replay case passes, no case of the old system is dropped,
    the candidate ends as the proposal expects, and the definition of done is unchanged.
    With "live_trial", when only the gain is missing on the recorded replies, the changed system
    runs live under the Budget lines LIVE_RUNS and LIVE_ACCEPTED (`live_trial`).

    Where a sandbox exists, the replay part runs in a child process that writes only under
    WORKDIR and has no network, and each live run in its own; a system whose tools write or
    connect outside is stopped there, and the trial ends with that as its outcome."""
    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    args = {"workdir": str(work), "doc": str(doc), "proposal": proposal, "candidate": str(candidate),
            "built": str(built)}
    sandboxed = _sandbox([sys.executable, "-B", str(HERE / "trial_child.py"), "replay", str(work / "replay-job.json")],
                         work)
    if sandboxed is None:
        t = _replay_part(**args)
    else:
        job = {"prototype": str(PROTOTYPE), "args": args, "result": str(work / "replay-result.json")}
        (work / "replay-job.json").write_text(json.dumps(job, indent=2) + "\n")
        (work / "replay-result.json").unlink(missing_ok=True)
        (work / "tmp").mkdir(exist_ok=True)
        with open(work / "replay-child.log", "w") as log:
            done = subprocess.run(sandboxed, cwd=work, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                  env={**os.environ, "TMPDIR": str(work / "tmp"), "PYTHONDONTWRITEBYTECODE": "1"},
                                  timeout=1200)
        if not (work / "replay-result.json").is_file():
            tail = (work / "replay-child.log").read_text()[-1500:]
            raise RuntimeError(f"the trial's replay part ended without a result (exit {done.returncode}): {tail}")
        t = json.loads((work / "replay-result.json").read_text())
    if "sha256" not in t:                                    # the proposal could not be read
        return t
    t["outside"] = any("Operation not permitted" in f or "PermissionError" in f for f in t["failed"])
    t["live"] = None
    if t["needs_live_trial"]:
        live = live_trial(work / "live", Path(t["dir"]), json.loads(Path(candidate).read_text()), built,
                          live_rule(budget))
        t["live"] = live
        if live["gain"]:
            t["failed"] = [f for f in t["failed"] if not f.startswith(REPLAY_ONLY)]
        else:
            t["failed"].append("no gain in the live trial: " + live["why"])
            t["outside"] = bool(live.get("outside"))
    t["ok"] = t.pop("built") and not t["failed"]
    return t


# With "live_trial", what the proposal expects is about a live run, so on the recorded replies only
# the build, the replay set and the definition of done can be held to it: these failures are the
# replay's alone.
REPLAY_ONLY = ("no gain on the candidate", "the candidate was ", "the candidate made ")


def _replay_part(workdir, doc, proposal, candidate, built):
    """The trial on the recorded replies: the changed doc written to WORKDIR/system.md and built
    into WORKDIR/built, its checks and replay set, the old system's cases kept, the definition of
    done unchanged, and the candidate replayed on the changed system."""
    from satec.build import build
    work = Path(workdir)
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
    copied = copied_answers(old, new, json.loads(Path(candidate).read_text()))
    if copied:
        failed.append("an example the change adds copies the refused run's own output (" + "; ".join(copied[:5])
                      + "): a run on the same input cannot tell a fixed format from a copied answer. Give the "
                        "example values of another input")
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
        # a live trial (try_change runs one when the proposal asks).
        before = sum(len(v) for t in (c.get("replay") or {}).values() for v in t.values())
        if result["accepted"] is False and result["model_calls"] is not None and result["model_calls"] >= before:
            failed.append(f"no gain on the candidate: still refused, after {result['model_calls']} model calls "
                          f"(it made {before}). Replayed on its recorded replies, a change to a prompt or "
                          "brief cannot show a gain; that needs a live trial")
        result["calls_before"] = before
    diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "doc (now)", "doc (proposed)"))
    no_gain_only = any(f.startswith(REPLAY_ONLY[0]) for f in failed) and all(f.startswith(REPLAY_ONLY) for f in failed)
    return {"built": bool(r["built"]), "failed": failed, "definition_unchanged": unchanged,
            "needs_live_trial": bool(meta.get("live_trial")) and no_gain_only,
            "sha256": hashlib.sha256(new.encode()).hexdigest(),
            "change": meta.get("change"), "why": meta.get("why"), "expect": meta["expect"], "candidate": result,
            "cases": sorted(new_cases), "dropped": dropped, "dir": str(out), "doc": str(path), "diff": _clip(diff, 12000)}


def _line(text):
    """A line as compared for copying: stripped, without a leading list marker."""
    return re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", text.strip()).strip()


def copied_answers(old, new, candidate):
    """Lines of the candidate's recorded replies that the change adds to the doc verbatim (inside an
    added line), leaving out lines the doc already had (headings and phrases of the form) and lines
    of fewer than 4 letters or digits. An example in a prompt or the brief made of the refused
    run's own answer passes a live trial on that same input whether or not the change works."""
    have = {_line(t) for t in old.splitlines()}
    added = [t for t in difflib.ndiff(old.splitlines(), new.splitlines()) if t.startswith("+ ")]
    replies = {_line(t) for table in (candidate.get("replay") or {}).values() for v in table.values()
               for r in (v if isinstance(v, list) else [v]) for t in str(r).splitlines()}
    found = []
    for line in sorted(replies):
        if sum(ch.isalnum() for ch in line) < 4 or line in have or any(line in h for h in have):
            continue
        if any(line in a for a in added):
            found.append(line)
    return found


# --- the live trial -----------------------------------------------------------------------------

def live_rule(budget):
    """The owner's values, from the Evolver's Budget lines (scope LIVE_RUNS: attempts and money;
    scope LIVE_ACCEPTED: attempts). None when a line is missing: then no live run is made."""
    from satec.project import parse_amount

    def cap(dimension, scope):
        for line in budget or []:
            if line.get("dimension") == dimension and line.get("scope") == scope and line.get("hard_cap") is not None:
                return parse_amount(dimension, line["hard_cap"])
        return None
    runs, usd, need = cap("attempts", LIVE_RUNS), cap("money", LIVE_RUNS), cap("attempts", LIVE_ACCEPTED)
    if None in (runs, usd, need):
        return None
    return {"runs": int(runs), "cap_usd": float(usd), "accepted": int(need)}


def _state_files(built: Path):
    """The state files of a built system (Memory sources state.*, files in the working directory)."""
    from satec import execjson
    doc = execjson.load(Path(built) / "project.json")
    return sorted(s["locator"]["ref"][len("$workdir/"):] for s in doc["hurm"]["memory"]["sources"]
                  if s["id"].startswith("state.") and (s["locator"].get("ref") or "").startswith("$workdir/"))


def _live_clients(doc):
    """The changed system's own model clients, as its project file names them: its model, not one
    an environment variable picks (model_env is set aside)."""
    from satec import execjson
    return {c["id"]: execjson.resolve(c["entrypoint"], PROTOTYPE)({**c, "model_env": None})
            for c in doc["hurm"]["runtime"]["clients"]}


def _sandbox(argv, root):
    """The child's command, sandboxed: it writes only under ROOT (and /dev/null), and opens no
    network connection; what it starts inherits that. None where no sandbox is available: then
    no live run is made."""
    exe = shutil.which("sandbox-exec") if sys.platform == "darwin" else None
    if not exe:
        return None
    root = json.dumps(str(Path(root).resolve()))
    profile = ("(version 1)(allow default)(deny network*)(deny file-write*)"
               f'(allow file-write* (subpath {root}) (literal "/dev/null"))')
    return [exe, "-p", profile] + list(argv)


def _outside(run):
    """Whether the run was stopped trying to write or connect outside its run directory."""
    text = json.dumps([run.get("error"), run.get("events")], default=str)
    return "PermissionError" in text or "Operation not permitted" in text


def _live_run(n, root: Path, built: Path, candidate: dict, clients: dict, rule: dict, spent: list):
    """Live run N: the candidate's input and state files in a fresh copy under ROOT, the changed
    system run in a sandboxed child, its model calls made here under the spend cap."""
    shutil.rmtree(root, ignore_errors=True)
    work, state, tmp = root / "work", root / "state", root / "tmp"
    for d in (work, state, tmp):
        d.mkdir(parents=True)
    for name, text in (candidate.get("files") or {}).items():
        target = (work / name).resolve()
        if work.resolve() in target.parents:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
    req_r, req_w = os.pipe()
    rep_r, rep_w = os.pipe()
    job = {"prototype": str(PROTOTYPE), "built": str(built), "work": str(work), "state": str(state),
           "variables": candidate.get("variables") or {}, "result": str(root / "result.json"),
           "requests": req_w, "replies": rep_r}
    (root / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    argv = _sandbox([sys.executable, "-B", str(HERE / "trial_child.py"), "live", str(root / "job.json")], root)
    run = {"run": n, "accepted": False, "verdict": None, "models": [], "calls": 0, "cost_usd": 0.0,
           "asked": [], "error": None}
    if argv is None:
        for fd in (req_r, req_w, rep_r, rep_w):
            os.close(fd)
        run["error"] = "no sandbox on this machine to confine the run to its directory"
        return run
    with open(root / "child.log", "w") as log:
        child = subprocess.Popen(argv, cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                 pass_fds=(req_w, rep_r), close_fds=True,
                                 env={**os.environ, "TMPDIR": str(tmp), "PYTHONDONTWRITEBYTECODE": "1"})
    os.close(req_w)
    os.close(rep_r)
    with os.fdopen(req_r) as requests, os.fdopen(rep_w, "w", buffering=1) as replies:
        for line in requests:
            ask = json.loads(line)
            client = clients.get(ask["client"])
            if spent[0] >= rule["cap_usd"]:
                answer = {"error": f"the trial's spend cap ${rule['cap_usd']:.2f} is reached"}
                run["capped"] = True
            elif client is None:
                answer = {"error": f"no client {ask['client']} in the changed system"}
            else:
                if hasattr(client, "replies"):              # a recorded client (tests): the step's key
                    client.current = ask["key"]
                before = getattr(client, "cost_usd", 0.0) or 0.0
                try:
                    answer = {"reply": asyncio.run(client.generate(ask["prompt"], system=ask.get("system"),
                                                                   temperature=ask.get("temperature")))}
                except Exception as exc:  # noqa: BLE001 - a failed call fails the run, in the child
                    answer = {"error": f"{type(exc).__name__}: {exc}"}
                cost = (getattr(client, "cost_usd", 0.0) or 0.0) - before
                spent[0] += cost
                run["cost_usd"] += cost
                if client.model not in run["models"]:
                    run["models"].append(client.model)
            replies.write(json.dumps(answer) + "\n")
    try:
        child.wait(timeout=600)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        run["error"] = "the run did not end within 600 s"
    got = root / "result.json"
    if got.is_file():
        res = json.loads(got.read_text())
        run.update(accepted=bool(res["accepted"]), verdict=res["verdict"], calls=res["calls"],
                   asked=res.get("asked") or [], error=run["error"] or res.get("error"), events=res.get("events"))
    elif not run["error"]:
        run["error"] = f"the run wrote no result (exit {child.returncode}); see {root / 'child.log'}"
    run["cost_usd"] = round(run["cost_usd"], 6)
    return run


def live_trial(root, built, candidate, old_built, rule):
    """Run the changed system BUILT live, from the candidate's inputs and state, under RULE (runs,
    cap_usd, accepted). A gain: RULE's number of runs accepted. The first run not accepted, or the
    cap, ends the trial with no gain. Nothing is put to the owner here."""
    from satec import execjson
    root, built = Path(root), Path(built)
    res = {"rule": rule, "runs": [], "spent_usd": 0.0, "gain": False, "why": None}
    if rule is None:
        res["why"] = (f"the Evolver's Budget has no lines {LIVE_RUNS!r} (attempts, money) and "
                      f"{LIVE_ACCEPTED!r} (attempts): no live run was made")
        return res
    doc = execjson.load(built / "project.json")
    if doc["hurm"]["runtime"].get("clients_factory"):
        res["why"] = "the changed system builds its clients with a factory, which a trial cannot hold to the cap"
        return res
    missing = [n for n in _state_files(Path(old_built)) if n not in (candidate.get("files") or {})]
    if missing:
        res["why"] = ("the candidate does not hold the state the refused run started from (" + ", ".join(missing)
                      + "): it was kept before candidates saved it. Add those files, as they were before that "
                        "run, to the candidate's files")
        return res
    clients, spent = _live_clients(doc), [0.0]
    for n in range(1, rule["runs"] + 1):
        if spent[0] >= rule["cap_usd"]:
            res["why"] = f"the spend cap ${rule['cap_usd']:.2f} was reached after {n - 1} live runs"
            break
        run = _live_run(n, root / f"run-{n}", built, candidate, clients, rule, spent)
        res["runs"].append(run)
        if run.get("capped"):
            res["why"] = f"the spend cap ${rule['cap_usd']:.2f} was reached in live run {n}"
            break
        if _outside(run):
            res["why"] = (f"live run {n} tried to act outside its trial directory and was stopped there: "
                          f"{run['error']}; a system that acts outside cannot be tried live")
            res["outside"] = True
            break
        if run["error"] and not run["accepted"]:
            res["why"] = f"live run {n} failed: {run['error']}"
            break
        if not run["accepted"]:
            v = run["verdict"] or {}
            res["why"] = f"live run {n} was not accepted ({v.get('route')}: {_clip(v.get('notes') or '', 300)})"
            break
        if sum(r["accepted"] for r in res["runs"]) >= rule["accepted"]:
            break
    res["spent_usd"] = round(spent[0], 6)
    accepted = sum(r["accepted"] for r in res["runs"])
    res["gain"] = res["why"] is None and accepted >= rule["accepted"]
    if not res["gain"] and res["why"] is None:
        res["why"] = f"{accepted} of {rule['accepted']} live runs needed were accepted"
    return res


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
    live = t.get("live") or {}
    if t.get("outside"):
        # The changed system wrote or connected outside its trial directory, and the sandbox stopped
        # it. Such a system is not tried (live or again); that is the run's outcome.
        got["stop"] = "the changed system acts outside its trial directory, and is not tried: " + got["why"]
    elif t.get("needs_live_trial") and not live.get("gain"):
        # The Evolver said the cause is in a prompt or the brief, and the trial agrees: only a live
        # trial can show a gain, and it did not (or could not run). Another round cannot pass. The run
        # ends: no gain, with the proposal and the live runs in the result.
        got["stop"] = "no gain: " + (live.get("why") or "the live trial was not run")
    elif live.get("gain"):
        got["why"] += (f"; live trial: {len(live['runs'])} runs accepted, ${live['spent_usd']:.4f} of "
                       f"${live['rule']['cap_usd']:.2f}")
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
