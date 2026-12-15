"""The Evolver's tools (docs/architect.md §4.4): Evolution for a built system.

A live run that was not accepted is kept as a candidate replay case (satec/flow.py `candidate`).
The Evolver reads one, proposes one change to the system's project package, and tries it here: the
changed package must build, its replay set must pass and keep every case the old system had, the
candidate must now end as the proposal says, and the definition of done (the package's criteria,
checks and probe) must be unchanged. Only then is the owner asked.

An Evolver holds no act tool (framework: it proposes; governed writes go through Adopt change).
The trial writes only in its own scratch directory, which the system never reads: it is the
Runtime's final check, so `try_change` is an observe tool. Replacing the package is `adopt`, run after
the Evolver's run by `python evolver/adopt.py`, with no model call: it refuses unless the run was
delivered with the owner's approval, and writes exactly the package that was tried and approved.

A change to a prompt or the brief cannot show a gain on the candidate's recorded replies. When the
Evolver says so (`"live_trial": true`) and everything else holds, the trial runs the changed system
live, under the owner's values in the Evolver's Budget: at most so many live runs, a spend cap, and
how many must be accepted for a gain. Each run starts from the candidate's inputs and state in its
own copy, in a child process sandboxed to its run directory with no network (`trial_child.py`);
its model calls come back here, where the cap is checked before each one.

A second target is the architect itself (`doc` names its directory, with make.py and prompts/):
the change may replace files under prompts/ only; A1 to A4 and architect_tools.py are its
definition of done. Its candidates come from architect runs that were sent back. A prompt change
never shows a gain on recorded replies, so every such trial that passes the rest is tried live,
under the Budget lines of that target. In every live trial the candidate's model must be the
system's, and the judgment points are answered with the owner's recorded answers, in order.
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import importlib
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
ARCHITECT = "the architect's prompts"           # the second target; its Budget lines end with this


def target(doc):
    """What the Evolver changes: "doc" (a built system's project package, a directory with
    project.json) or ARCHITECT (a directory with make.py and prompts/: the architect)."""
    d = Path(doc)
    return ARCHITECT if d.is_dir() and (d / "make.py").is_file() and (d / "prompts").is_dir() else "doc"


def scope(name, what):
    """A live-trial Budget line's scope for a target: the built systems' lines carry no suffix."""
    return name if what == "doc" else f"{name}, {what}"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def callers(doc) -> list:
    """The packages that call DOC in place, nearest first: while a package sits at
    CALLER/systems/NAME and CALLER's index names NAME among the systems it calls, CALLER is one.
    Empty for a system on its own (a copy taken out of the organization) and for the architect."""
    out, d = [], Path(doc).resolve()
    while d.parent.name == "systems":
        up = d.parent.parent
        try:
            pins = json.loads((up / "project.json").read_text())["tooluse"].get("systems") or []
        except (OSError, ValueError, KeyError, TypeError):
            break
        if not any(x.get("name") == d.name for x in pins):
            break
        out.append(up)
        d = up
    return out


def place(candidate, top, top_built) -> dict:
    """Where a case kept below the top belongs: STATE/systems/A/systems/B/evolution/candidates/X is
    B's, called by A, called by the top; its package is TOP/systems/A/systems/B and its built system
    TOP_BUILT/systems/A/systems/B. {"path": [A, B], "doc", "built"}; path [] for the top's own case."""
    parts = Path(candidate).resolve().parts
    if "evolution" not in parts:
        raise ValueError(f"{candidate}: not under a state directory's evolution/candidates/")
    i, path = parts.index("evolution"), []
    while i >= 2 and parts[i - 2] == "systems":
        path.insert(0, parts[i - 1])
        i -= 2
    sub = Path(*[x for name in path for x in ("systems", name)]) if path else Path()
    return {"path": path, "doc": str(Path(top) / sub), "built": str(Path(top_built) / sub)}


def _clip(text, n):
    text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
    return text if len(text) <= n else text[:n] + f"\n... ({len(text) - n} more characters)"


def read_inputs(doc, candidate):
    """Observe: the package as it is, in its text form, and the candidate in short (its verdict, the
    run's input files, the replies it got, what it produced, and the owner's correction when the
    owner corrected a delivered run: their words, the input as they really supplied it (already in
    the files), the output as it should have been)."""
    c = json.loads(Path(candidate).read_text())
    if target(doc) == ARCHITECT:
        arch = json.loads((Path(doc) / "project.json").read_text())
        head = {"target": ARCHITECT,
                "prompts": {f"prompts/{f.name}": f.read_text() for f in sorted((Path(doc) / "prompts").glob("*.md"))},
                "definition": [f"{x['id']}: {x['statement']}" for x in arch["input"]["criteria"]]}
    else:
        from satec.package import pack
        head = {"target": "doc", "doc": pack(doc, hashes=False)}
    return {**head,
            "candidate": {"why": c.get("why"), "accepted": c.get("accepted"), "rounds": c.get("rounds"),
                          "sent_back_by": c.get("sent_back_by"), "models": c.get("models"),
                          "answers": c.get("answers"),
                          "verdict": c.get("verdict"), "lifecycle": c.get("lifecycle"),
                          "variables": c.get("variables"),
                          "files": {n: _clip(t, 3000) for n, t in (c.get("files") or {}).items()},
                          "produced": {n: _clip(t, 3000) for n, t in (c.get("outputs") or {}).items()},
                          "correction": None if not c.get("corrected") else {
                              "note": c["corrected"].get("note"), "by": c["corrected"].get("by"),
                              "input_as_supplied": c["corrected"].get("input") or [],
                              "expected": {n: _clip(t, 3000) for n, t in
                                           (c["corrected"].get("expected") or {}).items()}},
                          "replies": {f"{client}/{key}": [_clip(r, 1500) for r in replies]
                                      for client, table in (c.get("replay") or {}).items()
                                      for key, replies in table.items()}}}


def split_proposal(text):
    """The proposal's reply: a first line of JSON (change, why, expect; optionally live_trial and
    remove), a line `---`, then each file it changes, whole, in the package's text form
    (docs/builder.md §2.3)."""
    text = (text or "").strip() + "\n"
    head, sep, doc = text.partition("\n---\n")
    if not sep:
        raise ValueError("the proposal has no line --- between its JSON line and the package")
    meta = json.loads(head.strip().strip("`").strip())
    if not isinstance(meta.get("expect"), dict) or "accepted" not in meta["expect"]:
        raise ValueError("the proposal's JSON line has no expect.accepted")
    lines = doc.strip().splitlines()
    if len(lines) >= 2 and re.match(r"^`{3,}", lines[0]) and lines[-1].strip() == lines[0].strip()[:len(lines[-1].strip())]:
        doc = "\n".join(lines[1:-1])
    return meta, doc.strip() + "\n"


def _definition(package):
    """The definition of done, as hashes: the sha256 of the index's criteria, and the sha256 the
    index gives every Trust file (checks, probe, known-good files, tests of the tools). The
    hashes are checked against the files when the package is read, so equal hashes are equal
    files. None when the package cannot be read."""
    from satec.package import INDEX, read_package, sha
    _, problems = read_package(package)
    if problems:
        return None
    index = json.loads((Path(package) / INDEX).read_text())
    return {"criteria": sha(json.dumps(index["input"]["criteria"], sort_keys=True, ensure_ascii=False)),
            "trust": {f"{part}/{f['id']}": f["sha256"] for part, refs in index["trust"].items() for f in refs}}


def _proposed_files(body):
    """The files a proposal changes: after the line ---, for each file a line `File: PATH` and the
    file's whole new content in one fenced block (docs/builder.md §2.3). {path: text}."""
    from satec.package import files_in
    found = files_in(body)
    if not found:
        raise ValueError("the proposal names no file: after ---, each changed file is a line `File: PATH` and "
                         "its whole new content in one fenced block")
    return {n: t for n, _, t in found}


def criteria_outcome(said):
    """What the owner reads when the correction shows a criterion or check is what is wrong. Trust's
    definition is not Evolution's to change (I-2): the matter goes back to Human."""
    return (f"the criteria: {said}. The Evolver changes no criterion or check; changing it is the owner's, "
            "through the architect, with the criteria approved again")


def _criteria_missed(meta, body):
    """A proposal that says the owner's correction shows the criteria themselves missed something,
    and changes nothing: the Evolver cannot change criteria or checks (I-2), so that part ends
    there, said plainly; changing the criteria is the owner's (through the architect)."""
    from satec.package import FILE_LINE
    said = (meta.get("criteria_missed") or "").strip()
    if not said or FILE_LINE.search(body or "") or (meta.get("remove") or []):
        return None
    return {"ok": False, "definition_unchanged": None, "criteria_missed": said,
            "failed": [criteria_outcome(said)]}


def _blank(name, text):
    """A file as the owner reads its diff: in a JSON file of the package, the sha256 values are
    left out (they follow from the files)."""
    return re.sub(r'("sha256": )"[0-9a-f]{64}"', r'\1"…"', text) if name.endswith(".json") else text


def _file_diff(old_root, new_root, names):
    return "".join("".join(difflib.unified_diff(
        _blank(n, (old_root / n).read_text()).splitlines(True) if (old_root / n).is_file() else [],
        _blank(n, (new_root / n).read_text()).splitlines(True) if (new_root / n).is_file() else [],
        f"{n} (now)", f"{n} (proposed)")) for n in names)


def _run_candidate(built: Path, candidate: dict, work: Path, held: list | None = None):
    """The candidate, replayed on a built system: the run's input files put back, its replies
    given in order, and at each judgment point the owner's recorded answers as a live trial run
    gets them (`trial_answers`). Nothing is put to a person: a point with no answer takes its
    on_timeout at once. (accepted, model calls, verdict)."""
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
        tools = next(m for m in map(importlib.import_module, names) if hasattr(m, "INPUTS"))
        lacks = [n for n in [*tools.INPUTS, *tools.STATE] if n not in (candidate.get("files") or {})]
        if lacks:                       # else the built system's own copy would stand in for it
            raise execjson.NotRecorded(f"the record lacks the run's input or state file {', '.join(lacks)}: the "
                                       "built system's own copy would stand in for it")
        out = execjson.run(doc, clients=clients, repo=built, answers=trial_answers(candidate, doc),
                           variables={**(candidate.get("variables") or {}), "workdir": str(work)}, never_wait=True,
                           trial=True)
        if held is not None:          # each act a judgment point did not authorize, because it is a trial
            held.extend(out.get("held_in_trial") or [])
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    short = next((c.not_covered for c in clients.values() if c.not_covered), None) or next(
        (s["not_covered"] for s in out.get("systems") or [] if s.get("not_covered")), None)   # at any depth
    if short:                          # what the run did after that is not the candidate's: only live shows it
        raise execjson.NotRecorded(short)
    path = same_path(candidate, out)
    o = out.get("output") or {}
    verdict = (out.get("payload") or {}).get("verdict")     # a run with no Output says why: its status and reason
    if not verdict and o.get("reason"):
        verdict = {k: o[k] for k in ("status", "error_class", "reason")}
    return execjson.accepted(out), len(out.get("calls") or []), verdict, path


def same_path(recorded: dict, out: dict) -> dict:
    """What a replay was compared on with the live run: each called system's call outcomes at every
    level, in order (`flow.outcomes`). {"compared", "same", "differs"}: "same" true when every one
    is as live, false with each difference named (a changed system may take another path), None
    for a record that keeps no outcomes (acceptance alone was compared). A call the replay ended as
    run.stopped where the live run did not is the replay's own failure, not an outcome of the
    system: NotRecorded, naming its path and both outcomes."""
    from satec.execjson import NotRecorded
    from satec.flow import outcomes
    if "outcomes" not in recorded:
        return {"compared": "acceptance only: the record keeps no call outcomes", "same": None, "differs": []}

    def said(o):
        return "no call" if o is None else o["status"] + (f" ({o['error_class']})" if o.get("error_class") else "")
    live, now, differs = recorded["outcomes"], outcomes(out), []
    for path in sorted(set(live) | set(now)):
        a, b = live.get(path) or [], now.get(path) or []
        for i in range(max(len(a), len(b))):
            x, y = (a[i] if i < len(a) else None), (b[i] if i < len(b) else None)
            if x and y and (x["status"], x.get("error_class")) == (y["status"], y.get("error_class")):
                continue
            if y and y.get("error_class") == "run.stopped" and not (x and x.get("error_class") == "run.stopped"):
                raise NotRecorded(f"the replay stopped in {path} (call {i + 1}) where the live run did not: "
                                  f"{y.get('reason')}; live: {said(x)}")
            differs.append(f"{path} call {i + 1}: live {said(x)}, replay {said(y)}")
    return {"compared": "call outcomes at every level", "same": not differs, "differs": differs}


def try_change(workdir, doc, proposal, candidate, built, budget=None):
    """The trial (Runtime's final check), in the scratch directory WORKDIR only: build the changed
    package and replay the candidate on it (`_replay_part`).
    ok when it builds, every check and replay case passes, no case of the old system is dropped,
    the candidate ends as the proposal expects, and the definition of done is unchanged.
    With "live_trial", when only the gain is missing on the recorded replies, the changed system
    runs live under the Budget lines LIVE_RUNS and LIVE_ACCEPTED (`live_trial`).

    Where a sandbox exists, the replay part runs in a child process that writes only under
    WORKDIR and has no network, and each live run in its own; a system whose tools write or
    connect outside is stopped there, and the trial ends with that as its outcome."""
    # absolute: the replay part's child runs in WORKDIR, and paths given relative to here would not resolve there
    work, doc, candidate, built = (Path(x).resolve() for x in (workdir, doc, candidate, built))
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
    c = json.loads(Path(candidate).read_text())
    if c.get("corrected"):
        fix = c["corrected"]
        t["correction"] = {"by": fix.get("by"), "note": fix.get("note"), "run": fix.get("run"),
                           "input": fix.get("input") or [],
                           "expected": {n: _clip(x, 3000) for n, x in (fix.get("expected") or {}).items()},
                           "produced_then": {n: _clip(x, 3000) for n, x in (c.get("outputs") or {}).items()}}
    t["outside"] = any("Operation not permitted" in f or "PermissionError" in f for f in t["failed"])
    t["live"] = None
    if t["needs_live_trial"]:
        live = live_trial(work / "live", Path(t["dir"]), json.loads(Path(candidate).read_text()), built,
                          live_rule(budget, target(doc)), target(doc), others=other_cases(candidate))
        t["live"] = live
        if live["gain"]:
            t["failed"] = [f for f in t["failed"] if not f.startswith(REPLAY_ONLY)]
        else:
            t["failed"].append("no gain in the live trial: " + live["why"])
            t["outside"] = bool(live.get("outside"))
    up = callers(doc)                       # one owner for the chain: the approval below covers these pins
    if up:
        t["re_pins"] = [json.loads((c / "project.json").read_text())["name"] for c in up]
        t["adopting"] = "adopting this re-pins: " + ", ".join(t["re_pins"])
    t["ok"] = t.pop("built") and not t["failed"]
    return t


# With "live_trial", what the proposal expects is about a live run, so on the recorded replies only
# the build, the replay set and the definition of done can be held to it: these failures are the
# replay's alone.
REPLAY_ONLY = ("no gain on the candidate", "the candidate was ", "the candidate made ")


def _replay_part(workdir, doc, proposal, candidate, built):
    """The trial on the recorded replies: the changed package written to WORKDIR/package and built
    into WORKDIR/built, its checks and replay set, the old system's cases kept, the definition of
    done unchanged, and the candidate replayed on the changed system. (The architect: `_replay_prompts`.)"""
    from satec.build import build
    from satec.package import INDEX, _inside, check_index, files_of, refresh
    from satec.execjson import NotRecorded
    if target(doc) == ARCHITECT:
        return _replay_prompts(workdir, doc, proposal, candidate)
    work = Path(workdir)
    failed = []
    try:
        meta, body = split_proposal(proposal)
        missed = _criteria_missed(meta, body)
        if missed:
            return missed
        files = _proposed_files(body)
    except (ValueError, json.JSONDecodeError) as exc:
        return {"ok": False, "failed": [f"the proposal cannot be read: {exc}"], "definition_unchanged": None}
    old_root, path = Path(doc), work / "package"
    remove = [str(x) for x in (meta.get("remove") or [])]
    outside = sorted(n for n in list(files) + remove if _inside(path, n) is None or n.split("/")[0] == "built")
    if outside:
        return {"ok": False, "failed": ["the proposal names a path outside the package: " + ", ".join(outside)],
                "definition_unchanged": None}
    shutil.rmtree(path, ignore_errors=True)
    base = started_from(old_root)
    shutil.copytree(old_root, path, ignore=shutil.ignore_patterns("built", "__pycache__", ".*"))
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text)
        if (path / name).read_text() != text:
            raise OSError(f"{path / name}: read back differs from what was written")
    for name in remove:
        (path / name).unlink(missing_ok=True)
    try:
        problems = check_index(json.loads((path / INDEX).read_text()))
    except ValueError as exc:
        problems = [f"{INDEX} is not JSON: {exc}"]
    if problems:
        return {"ok": False, "failed": [f"the proposal cannot be read: index check: {x}" for x in problems],
                "definition_unchanged": None}
    refresh(path)
    changed = sorted(n for n in set(files_of(path)) | set(files_of(old_root))
                     if not (path / n).is_file() or not (old_root / n).is_file()
                     or (path / n).read_bytes() != (old_root / n).read_bytes())
    named = sorted(set(files) | set(remove))
    same = [n for n in named if n not in changed]
    if same and len(same) == len(named):
        failed.append("the proposal leaves every file it names as it is")
    hashes_only = [n for n in changed if n not in named]
    old_text = "".join((old_root / n).read_text() for n in named if (old_root / n).is_file())
    new_text = "".join((path / n).read_text() for n in named if (path / n).is_file())
    copied = copied_answers(old_text, new_text, json.loads(Path(candidate).read_text()))
    if copied:
        failed.append("an example the change adds copies the refused run's own output (" + "; ".join(copied[:5])
                      + "): a run on the same input cannot tell a fixed format from a copied answer. Give the "
                        "example values of another input")
    before, after = _definition(old_root), _definition(path)
    unchanged = before == after if after is not None else None
    if unchanged is False:
        what = (["the criteria"] if before["criteria"] != after["criteria"] else []) + sorted(
            k for k in set(before["trust"]) | set(after["trust"]) if before["trust"].get(k) != after["trust"].get(k))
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
            held = []
            acc, calls, verdict, compared = _run_candidate(out, c, work / "candidate-run", held)
            result = {"accepted": acc, "model_calls": calls, "verdict": verdict, "path": compared}
            if held:
                result["not_carried_out"] = [f"{h['act']} (at {h['point']}): a trial carries out no act" for h in held]
        except NotRecorded as exc:   # the changed system asks what the run never said: only live shows it
            failed.append(f"no gain on the candidate shown: {exc}; that needs a live trial")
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
        elif c.get("accepted") and result["accepted"] and result["model_calls"] is not None \
                and result["model_calls"] >= before:
            # a run accepted after a round was sent back: the gain is getting there sooner
            failed.append(f"no gain on the candidate: accepted again after {result['model_calls']} model calls "
                          f"(it made {before}, with a round sent back). A change to a prompt or brief cannot "
                          "show a gain on its recorded replies; that needs a live trial")
        if c.get("corrected") and not any(f.startswith(REPLAY_ONLY[0]) for f in failed):
            failed.append("no gain on the candidate: the owner corrected this run after the system accepted it, so "
                          "its recorded replies, accepted or refused, show nothing about the change; that needs "
                          "a live trial")
        result["calls_before"] = before
    diff = _file_diff(old_root, path, [n for n in named if n in changed])
    if hashes_only:
        diff += "\n(sha256 values updated to match, nothing else changed: " + ", ".join(hashes_only) + ")\n"
    no_gain_only = any(f.startswith(REPLAY_ONLY[0]) for f in failed) and all(f.startswith(REPLAY_ONLY) for f in failed)
    tried = {n: (hashlib.sha256((path / n).read_bytes()).hexdigest() if (path / n).is_file() else None)
             for n in changed}
    return {"built": bool(r["built"]), "failed": failed, "definition_unchanged": unchanged,
            "needs_live_trial": bool(meta.get("live_trial")) and no_gain_only,
            "files": tried, "named": named, "hashes_only": hashes_only,
            "criteria_missed": (meta.get("criteria_missed") or "").strip() or None,
            "sha256": hashlib.sha256(json.dumps(tried, sort_keys=True).encode()).hexdigest(),
            "change": meta.get("change"), "why": meta.get("why"), "expect": meta["expect"], "candidate": result,
            "cases": sorted(new_cases), "dropped": dropped, "dir": str(out), "doc": str(path), "diff": _clip(diff, 12000),
            "base": base, "rerun": {"doc": str(old_root), "candidate": str(candidate), "built": str(built)}}


def _prompt_files(body):
    """The changed files of an architect proposal, in the same form as any proposal (`_proposed_files`)."""
    return _proposed_files(body)


def _architect_make(where: Path):
    """The architect's make.py, loaded under its own name (the Evolver's own make.py is `make`)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("architect_make_for_trial", where / "make.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _architect_case(arch: Path, case: Path, work: Path):
    """One of the architect's replay cases (architect/cases), run on the architect in ARCH: what
    differs from the case's `expect` (tests/test_architect.py holds the same rules)."""
    from satec import execjson
    from satec.evals import case_variables
    c = json.loads(case.read_text())
    clients = {n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()}
    out = execjson.run(execjson.load(arch / "project.json"), clients=clients, repo=arch, state_dir=work / "state",
                       variables={**case_variables(c), "idea": c["idea"], "workdir": str(work / "work")},
                       answers=c["answers"], never_wait=True, trial=True)
    exp, life, wrong = c["expect"], out["lifecycle"], []
    if "status" in exp and life["status"] != exp["status"]:
        wrong.append(f"status {life['status']}, expected {exp['status']}")
    if "status_not" in exp and life["status"] == exp["status_not"]:
        wrong.append(f"status {life['status']}")
    if "rounds" in exp and [r["route"] for r in life["rounds"]] != exp["rounds"][:len(life["rounds"])]:
        wrong.append(f"rounds {[r['route'] for r in life['rounds']]}, expected {exp['rounds']}")
    if "calls" in exp and len(out["calls"]) != exp["calls"]:
        wrong.append(f"{len(out['calls'])} model calls, expected {exp['calls']}")
    if "asked" in exp and [h["point"] for h in out["human"]] != exp["asked"]:
        wrong.append(f"asked {[h['point'] for h in out['human']]}, expected {exp['asked']}")
    if "failed" in exp and not all(r["checks"][exp["failed"]] == "fail" for r in life["rounds"]):
        wrong.append(f"{exp['failed']} did not fail every round")
    if "feedback_has" in exp:
        writes = [x for x in clients["model-architect"].calls if x["key"] == "architect.write"]
        if len(writes) < 2 or exp["feedback_has"] not in writes[1]["prompt"]:
            wrong.append(f"the second write prompt does not show {exp['feedback_has'][:40]!r}")
    return wrong


def _replay_prompts(workdir, doc, proposal, candidate):
    """The trial of a change to the architect's prompts, on the recorded replies: the prompt files
    replaced in a copy (WORKDIR/architect), its project file made from them, the definition of done
    (A1 to A4, architect_tools.py, and every other part of the project file) unchanged, and the
    architect's replay cases passing on the copy. The candidate's recorded replies do not depend on
    the prompts, so replaying it shows nothing: such a change always needs a live trial."""
    work, arch = Path(workdir), Path(doc)
    try:
        meta, body = split_proposal(proposal)
        missed = _criteria_missed(meta, body)
        if missed:
            return missed
        files = _prompt_files(body)
    except (ValueError, json.JSONDecodeError) as exc:
        return {"ok": False, "failed": [f"the proposal cannot be read: {exc}"], "definition_unchanged": None}
    failed = []
    known = {f"prompts/{f.name}" for f in (arch / "prompts").glob("*.md")}
    outside = sorted(n for n in files if n not in known)
    if outside:
        failed.append("the architect's change may replace files under prompts/ only, and only those that exist ("
                      + ", ".join(sorted(known)) + "); not " + ", ".join(outside) + ". A1 to A4, architect_tools.py "
                      "and make.py are its definition of done")
    if not files:
        failed.append("the proposal changes no prompt file")
    new = work / "architect"
    base = started_from(arch, ARCHITECT)
    shutil.rmtree(new, ignore_errors=True)
    shutil.copytree(arch / "prompts", new / "prompts")
    shutil.copyfile(arch / "architect_tools.py", new / "architect_tools.py")
    old_text = "".join((arch / n).read_text() for n in sorted(known))
    for name, text in files.items():
        if name in known:
            (new / name).write_text(text)
            if (new / name).read_text() != text:
                raise OSError(f"{new / name}: read back differs from what was written")
    new_text = "".join((new / n).read_text() for n in sorted(known))
    if files and old_text == new_text:
        failed.append("the proposal leaves every prompt file as it is")
    copied = copied_answers(old_text, new_text, json.loads(Path(candidate).read_text()))
    if copied:
        failed.append("an example the change adds copies the refused run's own output (" + "; ".join(copied[:5])
                      + "): a run on the same input cannot tell a fixed format from a copied answer. Give the "
                        "example values of another input")
    made = _architect_make(arch)
    before, after = made.project(), made.project(new / "prompts")
    (new / "project.json").write_text(json.dumps(after, indent=2, ensure_ascii=False) + "\n")
    rest = lambda d: {**d, "prompts": None}  # noqa: E731 - everything but the prompt texts
    same_tools = (arch / "architect_tools.py").read_bytes() == (new / "architect_tools.py").read_bytes()
    unchanged = rest(before) == rest(after) and same_tools
    if not unchanged:
        failed.append("the change touches the definition of done (A1 to A4, architect_tools.py, or the project "
                      "file beyond its prompt texts)")
    cases = sorted((arch / "cases").glob("*.json"))
    for case in cases:
        try:
            wrong = _architect_case(new, case, work / "cases" / case.stem)
        except Exception as exc:  # noqa: BLE001 - a case that cannot run is a failed case
            wrong = [f"{type(exc).__name__}: {exc}"]
        failed += [f"regression case {case.stem}: {w}" for w in wrong]
    others = list(failed)
    failed.append("no gain on the candidate: a change to the architect's prompts cannot show one on its recorded "
                  "replies (they do not depend on the prompts); that needs a live trial")
    changed = {n: hashlib.sha256((new / n).read_bytes()).hexdigest() for n in sorted(files) if n in known}
    diff = "".join("".join(difflib.unified_diff((arch / n).read_text().splitlines(True), (new / n).read_text().splitlines(True),
                                                 f"{n} (now)", f"{n} (proposed)")) for n in changed)
    return {"built": True, "failed": failed, "definition_unchanged": unchanged, "needs_live_trial": not others,
            "target": ARCHITECT, "files": changed,
            "criteria_missed": (meta.get("criteria_missed") or "").strip() or None,
            "sha256": hashlib.sha256(json.dumps(changed, sort_keys=True).encode()).hexdigest(),
            "change": meta.get("change"), "why": meta.get("why"), "expect": meta["expect"],
            "candidate": {"accepted": None, "model_calls": None, "verdict": None},
            "cases": [c.stem for c in cases], "dropped": [], "dir": str(new), "doc": str(new / "prompts"),
            "diff": _clip(diff, 12000), "base": base,
            "rerun": {"doc": str(arch), "candidate": str(candidate), "built": str(arch)}}


def _line(text):
    """A line as compared for copying: stripped, without a leading list marker."""
    return re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", text.strip()).strip()


def copied_answers(old, new, candidate):
    """Lines of the candidate's recorded replies that the change adds to the package verbatim (inside
    an added line), leaving out lines the package already had (headings and phrases of the form) and lines
    of fewer than 4 letters or digits. An example in a prompt or the brief made of the refused
    run's own answer passes a live trial on that same input whether or not the change works; so does
    one made of the output the owner's correction says the run should have produced."""
    have = {_line(t) for t in old.splitlines()}
    added = [t for t in difflib.ndiff(old.splitlines(), new.splitlines()) if t.startswith("+ ")]
    replies = {_line(t) for table in (candidate.get("replay") or {}).values() for v in table.values()
               for r in (v if isinstance(v, list) else [v]) for t in str(r).splitlines()}
    # a corrected run: the output as the owner says it should have been is an answer too
    replies |= {_line(t) for text in ((candidate.get("corrected") or {}).get("expected") or {}).values()
                for t in text.splitlines()}
    found = []
    for line in sorted(replies):
        if sum(ch.isalnum() for ch in line) < 4 or line in have or any(line in h for h in have):
            continue
        if any(line in a for a in added):
            found.append(line)
    return found


# --- the live trial -----------------------------------------------------------------------------

def live_rule(budget, what="doc"):
    """The owner's values for a target, from the Evolver's Budget lines (scope LIVE_RUNS: attempts
    and money; scope LIVE_ACCEPTED: attempts; for the architect, each scope ends with ARCHITECT).
    None when a line is missing: then no live run is made."""
    from satec.project import parse_amount

    def cap(dimension, scope):
        for line in budget or []:
            if line.get("dimension") == dimension and line.get("scope") == scope and line.get("hard_cap") is not None:
                return parse_amount(dimension, line["hard_cap"])
        return None
    runs, usd = cap("attempts", scope(LIVE_RUNS, what)), cap("money", scope(LIVE_RUNS, what))
    need = cap("attempts", scope(LIVE_ACCEPTED, what))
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


TRIAL_ONLY = "trial only"
EXTRA_TRIAL_ANSWERS = 12        # a judgment point asked more often than the candidate's run asked it


def trial_only(gate):
    """What a trial run gets at a judgment point whose recorded answer cannot stand (a rejection of
    the old work, or none left): the run goes on for the trial's purpose only. A point that
    authorizes an act never gets here: the engine holds it in any trial run (flow.TRIAL_HOLD). Marked trial_only;
    no instrument outside a trial counts it as an approval (architect_tools.criteria_approved),
    and the trial records it on the run. A point whose own rule answers on timeout gets that rule."""
    if gate.get("on_timeout") == "apply_rule":
        return {"choice": "rule", "rule": gate.get("rule"), "timed_out": True, "trial_only": True}
    return {"choice": "approve", "by": TRIAL_ONLY, "trial_only": True,
            "note": "passed for the Evolver's trial only; the owner judges once, at adopt"}


def trial_answers(candidate: dict, doc: dict, what="doc") -> dict:
    """The answers a trial run gets at each judgment point of DOC (the changed system's project
    file): the owner's recorded answers in order, each rejection replaced by `trial_only`, then
    `trial_only` for any further asking. For the architect, each recorded answer to its questions
    carries the questions it answered (`asked_then`), so an answer such as "default" still refers to
    something when the trial's architect asks differently."""
    recorded = candidate.get("answers") or {}
    asked = []
    if what == ARCHITECT:
        replies = ((candidate.get("replay") or {}).get("model-architect") or {}).get("architect.questions") or []
        for reply in replies if isinstance(replies, list) else [replies]:
            try:
                asked.append((reply if isinstance(reply, dict) else json.loads(reply)).get("questions"))
            except (ValueError, AttributeError, TypeError):
                asked.append(None)
    out = {}
    for gate in doc["hurm"]["human"]["gates"]:
        point, got = gate["id"], []
        for i, a in enumerate(recorded.get(gate["id"]) or []):
            if isinstance(a, dict) and a.get("choice") == "reject":
                got.append(trial_only(gate))
            elif what == ARCHITECT and point == "details" and isinstance(a, dict) and i < len(asked) and asked[i]:
                got.append({**a, "asked_then": asked[i]})
            else:
                got.append(a)
        out[point] = got + [trial_only(gate) for _ in range(EXTRA_TRIAL_ANSWERS)]
    for ref, given in recorded.items():     # a system it calls: that system's own answers, the same way
        if ref.startswith("system:") and isinstance(given, dict):
            out[ref] = _trial_below(given)
    return out


def _trial_below(given: dict) -> dict:
    """A called system's recorded answers as a trial gives them, and so for each system below it."""
    return {point: _trial_below(answers) if isinstance(answers, dict) else
            [trial_only({}) if isinstance(a, dict) and a.get("choice") == "reject" else a for a in answers]
            + [trial_only({}) for _ in range(EXTRA_TRIAL_ANSWERS)]
            for point, answers in given.items()}


def owner_said(candidate: dict) -> list:
    """The owner's own earlier words in the candidate's run: each rejection's note, and the
    correction's note."""
    said = [f"{point}: {a.get('note')}" for point, answers in (candidate.get("answers") or {}).items()
            for a in answers if isinstance(a, dict) and a.get("choice") == "reject" and a.get("note")]
    if (candidate.get("corrected") or {}).get("note"):
        said.append("correction: " + candidate["corrected"]["note"])
    return said


def _live_run(n, root: Path, built: Path, candidate: dict, clients: dict, rule: dict, spent: list,
              answers=None):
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
           "variables": candidate.get("variables") or {},
           "answers": candidate.get("answers") or {} if answers is None else answers,
           "result": str(root / "result.json"),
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
        run.update(accepted=bool(res["accepted"]), verdict=res["verdict"], calls=res["calls"], rounds=res.get("rounds"),
                   asked=res.get("asked") or [], error=run["error"] or res.get("error"), events=res.get("events"),
                   questions=res.get("questions") or [], outputs=res.get("outputs") or {},
                   agents=res.get("agents") or [],
                   trial_only=res.get("trial_only") or [], round_log=res.get("round_log") or [],
                   held_in_trial=res.get("held_in_trial") or [])
    elif not run["error"]:
        run["error"] = f"the run wrote no result (exit {child.returncode}); see {root / 'child.log'}"
    run["cost_usd"] = round(run["cost_usd"], 6)
    return run


def same_output(name, got, want):
    """Whether a produced file is the one the owner's correction says it should have been, where
    that can be decided without judgment: a JSON file by its parsed value, a CSV file row by row
    (cells stripped). None for any other file: whether it is right is the owner's to judge."""
    import csv
    import io
    if got is None:
        return False
    if name.endswith(".json"):
        try:
            return json.loads(got) == json.loads(want)
        except ValueError:
            return False
    if name.endswith(".csv"):
        rows = lambda t: [[c.strip() for c in r] for r in csv.reader(io.StringIO(t)) if any(c.strip() for c in r)]  # noqa: E731
        return rows(got) == rows(want)
    return None


def _why_refused(run):
    """Why a live run was not accepted, from its verdict or else from its last round's failed checks."""
    v = run.get("verdict") or {}
    if v.get("notes"):
        return f"{v.get('route')}: {_clip(v['notes'], 600)}"
    last = (run.get("round_log") or [{}])[-1]
    failed = last.get("failed") or {}
    if failed:
        return f"{last.get('route')}, round {len(run['round_log'])}: " + "; ".join(
            f"{c}: {_clip(w, 400)}" for c, w in failed.items())
    return f"{last.get('route') or v.get('route') or 'no verdict'} (no failed check recorded)"


def other_cases(candidate_path, limit=None) -> list:
    """The other candidates in the same state (STATE/evolution/candidates/), newest first: each a
    record with its file name under "case". A live trial runs them too, so a change shows a gain on
    more than the one input it was proposed from."""
    path = Path(candidate_path)
    out = []
    for p in sorted((q for q in path.parent.glob("*.json") if q.stem.isdigit() and q.resolve() != path.resolve()),
                    key=lambda q: int(q.stem), reverse=True):
        try:
            out.append({**json.loads(p.read_text()), "case": p.name})
        except ValueError:
            continue
        if limit is not None and len(out) >= limit:
            break
    return out


def _unfit(case, doc, old_built):
    """Why a candidate cannot be run live against this system, or None."""
    ran = case.get("models")
    if not isinstance(ran, dict):
        return ("the candidate does not say which model it ran on (it was kept before candidates recorded "
                "it); a live trial runs the system's model and cannot be compared with it")
    other = [f"{c['id']} ran on {ran.get(c['id'])}, the system's model is {c['model']}"
             for c in doc["hurm"]["runtime"]["clients"] if ran.get(c["id"]) != c["model"]]
    if other:
        return ("the candidate's model is not the system's (" + "; ".join(other) + "): a live trial runs "
                "the system's model, so it cannot show the change fixes what the other model did")
    missing = [n for n in _state_files(Path(old_built)) if n not in (case.get("files") or {})]
    if missing:
        return ("the candidate does not hold the state the refused run started from (" + ", ".join(missing)
                + "): it was kept before candidates saved it. Add those files, as they were before that "
                  "run, to the candidate's files")
    return None


def _no_gain(n, run, case):
    """Why live run N, made from CASE, shows no gain on that case, or None."""
    expected = (case.get("corrected") or {}).get("expected") or {}
    checked = {f: same_output(f, (run.get("outputs") or {}).get(f), want) for f, want in expected.items()}
    run["matches_correction"] = {f: v for f, v in checked.items() if v is not None}
    wrong = sorted(f for f, v in checked.items() if v is False)
    if wrong:
        return f"live run {n} was accepted, but its {', '.join(wrong)} is not the one the owner's correction gives"
    owner_only = (case.get("sent_back_by") or []) == ["owner"]
    if (case.get("accepted") or owner_only) and case.get("rounds") and (run.get("rounds") or 0) >= case["rounds"]:
        return (f"live run {n} was accepted in {run.get('rounds')} rounds; the candidate took "
                f"{case.get('rounds')}, so this is no gain")
    return None


def live_trial(root, built, candidate, old_built, rule, what="doc", others=()):
    """Run the changed system BUILT live, from the candidate's inputs and state, under RULE (runs,
    cap_usd, accepted). A gain: RULE's number of runs accepted (for a candidate that was accepted
    after a round was sent back: accepted in fewer rounds). The first run that is not, or the cap,
    ends the trial with no gain.

    Nothing is put to the owner here: each judgment point gets the owner's answers recorded in the
    candidate, in order, and a point with none left stops the run. So a gain shows the changed
    system gets through with the answers the owner gave that run; it does not show the owner would
    give them to what the changed system now shows. The candidate's model must be the system's:
    a live trial runs the system's model, and a run on another model says nothing about it.

    OTHERS: the other candidates of the same state, newest first (`other_cases`). Run 1 is the
    candidate; each later run is made from the next other candidate that can run here (the same
    model, its state held), and from the candidate again when none is left. Each run must show the
    gain on its own case. The same Budget lines hold for all of them."""
    from satec import execjson
    root, built = Path(root), Path(built)
    res = {"rule": rule, "runs": [], "spent_usd": 0.0, "gain": False, "why": None}
    if rule is None:
        res["why"] = (f"the Evolver's Budget has no lines {scope(LIVE_RUNS, what)!r} (attempts, money) and "
                      f"{scope(LIVE_ACCEPTED, what)!r} (attempts): no live run was made")
        return res
    doc = execjson.load(built / "project.json")
    if doc["hurm"]["runtime"].get("clients_factory"):
        res["why"] = "the changed system builds its clients with a factory, which a trial cannot hold to the cap"
        return res
    unfit = _unfit(candidate, doc, old_built)
    if unfit and not unfit.startswith("the candidate does not hold the state"):
        res["why"] = unfit
        return res
    if _sandbox(["true"], root) is None:
        # A trial run goes on past a judgment point the owner's recorded answer cannot pass, and
        # that point may guard an act tool: only a run confined to its directory, with no network,
        # may do so. Where no sandbox confines it, no live run is made.
        res["why"] = ("no sandbox on this machine: a live run, and a judgment point passed for the trial only "
                      "(which may guard an act tool), must be confined to the run's directory with no network")
        return res
    if unfit:
        res["why"] = unfit
        return res
    cases, skipped = [candidate], []
    for o in others:
        why = _unfit(o, doc, old_built)
        if why:
            skipped.append(f"{o.get('case')}: {why}")
        elif len(cases) < rule["runs"]:
            cases.append(o)
    if len(cases) > 1 or skipped:
        res["cases"] = [c.get("case") or "the candidate" for c in cases]
    if skipped:
        res["skipped"] = skipped
    clients, spent = _live_clients(doc), [0.0]
    for prefix, child in execjson.called_systems(doc, built):   # held here too, under the one spend cap
        clients.update({prefix + k: c for k, c in _live_clients(child).items()})
    answers = [trial_answers(c, doc, what) for c in cases]
    res["owner_said"] = owner_said(candidate) + [f"{c['case']}: {w}" for c in cases[1:] for w in owner_said(c)]
    for n in range(1, rule["runs"] + 1):
        k = n - 1 if n - 1 < len(cases) else 0
        case = cases[k]
        if spent[0] >= rule["cap_usd"]:
            res["why"] = f"the spend cap ${rule['cap_usd']:.2f} was reached after {n - 1} live runs"
            break
        run = _live_run(n, root / f"run-{n}", built, case, clients, rule, spent, answers[k])
        run["case"] = case.get("case") or "the candidate"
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
        of = "" if k == 0 else f" (from the other candidate {case['case']})"
        if not run["accepted"]:
            res["why"] = f"live run {n}{of} was not accepted: " + _why_refused(run)
            break
        why = _no_gain(n, run, case)
        if why:
            res["why"] = why + of
            break
        if sum(r["accepted"] for r in res["runs"]) >= rule["accepted"]:
            break
    res["spent_usd"] = round(spent[0], 6)
    accepted = sum(r["accepted"] for r in res["runs"])
    res["gain"] = res["why"] is None and accepted >= rule["accepted"]
    if not res["gain"] and res["why"] is None:
        res["why"] = f"{accepted} of {rule['accepted']} live runs needed were accepted"
    held = [f"live run {i}: {h['act']} (at {h['point']})" for i, r in enumerate(res["runs"], 1)
            for h in r.get("held_in_trial") or []]
    if held:
        res["not_carried_out"] = held
        res["owner_judges"] = ("not carried out because this was a trial: " + "; ".join(held) + ". A trial "
                               "authorizes no act; what each run produced up to that point is what was judged")
    passed = sorted({p for r in res["runs"] for p in r.get("trial_only") or []})
    if passed:
        res["trial_only"] = passed
        res["owner_judges"] = (res.get("owner_judges", "") + "; " if res.get("owner_judges") else "") + (
                               "the trial passed the judgment point " + ", ".join(passed) + " for its own purpose "
                               "only, where your recorded answer could not stand (a rejection of the old work, or "
                               "no answer): nothing in it is an approval. The gain is on the system's own checks; "
                               "judge each live run's questions and outputs against your earlier words before "
                               "approving")
    fix = candidate.get("corrected")
    if fix:
        expected = fix.get("expected") or {}
        judged = [n for n in expected if same_output(n, "", expected[n]) is None] if expected else None
        if judged is None:
            res["owner_judges"] = (res.get("owner_judges", "") + "; " if res.get("owner_judges") else "") + ("the system's own checks accepted the run the owner corrected, so live runs "
                                   "accepted by the same checks prove nothing on their own: compare what each live "
                                   "run produced with the correction before approving")
        elif judged:
            res["owner_judges"] = (res.get("owner_judges", "") + "; " if res.get("owner_judges") else "") + ("checked against the correction only where a file can be compared exactly "
                                   "(JSON, CSV); " + ", ".join(judged) + ": compare each live run's with the "
                                   "correction before approving")
    return res


def started_from(root, kind=None) -> dict:
    """The sha256 of each file a trial starts from: every file of the package, or for the architect
    its prompts and architect_tools.py. Adopt compares them with the files as they are then."""
    from satec.package import files_of
    root = Path(root)
    names = (sorted(f"prompts/{f.name}" for f in (root / "prompts").glob("*.md")) + ["architect_tools.py"]
             if kind == ARCHITECT else files_of(root))
    return {n: hashlib.sha256((root / n).read_bytes()).hexdigest() for n in names if (root / n).is_file()}


def moved_since(trial, doc) -> list:
    """The files of DOC that differ from the ones the trial started from (changed, added or gone)."""
    base = trial["base"]
    now = started_from(doc, trial.get("target"))
    return sorted(n for n in set(base) | set(now) if base.get(n) != now.get(n))


def rerun_command(trial, doc, built) -> str:
    """The command that runs the Evolver again on the current files, with the same candidate."""
    r = trial.get("rerun") or {}
    return ("python -m satec run evolver/project.json --repo evolver --live --state STATE "
            f"--var doc={doc} --var candidate={r.get('candidate') or 'CANDIDATE'} "
            f"--var built={built or doc} --var workdir=TRIAL --out evolve.json")


def adopt(result, doc, built, into=None):
    """Adopt change, after the Evolver's run: refuses unless the run was delivered, the owner
    approved, and every file the trial changed is still the one tried and approved (its sha256).
    Then exactly those files are replaced in the package (each old one kept under
    PACKAGE.before-evolve/, at the same path), read back, and the system rebuilt into BUILT; when
    the rebuilt system fails any check or case, the old files and system are put back."""
    from satec.build import build
    life, pay = result.get("lifecycle") or {}, result.get("payload") or {}
    trial, approval = pay.get("trial") or {}, pay.get("approval") or {}
    if life.get("status") != "delivered":
        raise ValueError(f"not adopted: the Evolver's run was not delivered ({life.get('status')})")
    if approval.get("choice") != "approve":
        raise ValueError("not adopted: the owner did not approve")
    # An approval covers the change on the files the trial ran on. When those have moved, the trial
    # says nothing about the change on the files as they are now: it is run again, never patched in.
    if "base" not in trial:
        raise ValueError("not adopted: the trial did not record the files it started from, so whether they have "
                         "changed since cannot be told. Run the trial again on the current files: "
                         + rerun_command(trial, doc, built))
    moved = moved_since(trial, doc)
    if moved:
        raise ValueError(f"not adopted: {', '.join(moved)} changed since the trial (in {doc}); the approval covers "
                         "the change on the files it was tried on. Run the trial again on the current files: "
                         + rerun_command(trial, doc, built))
    if trial.get("target") == ARCHITECT:
        return _adopt_prompts(trial, approval, Path(doc))
    tried, doc, built = Path(trial["doc"]), Path(doc), Path(built)
    files = trial.get("files") or {}
    if not files:
        raise ValueError("not adopted: the trial changed no file")
    if hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest() != trial.get("sha256"):
        raise ValueError("not adopted: the trial's list of files is not the one that was approved")
    for name, want in files.items():
        got = hashlib.sha256((tried / name).read_bytes()).hexdigest() if (tried / name).is_file() else None
        if got != want:
            raise ValueError(f"not adopted: {tried / name} is not the file that was tried and approved")
    chain = _chain(doc, Path(into), trial) if into is not None else None    # refused before any file is written
    # each backup sits beside the outermost package, never inside a caller's (whose index would refuse it)
    up, outer = callers(doc), built.resolve()
    root = up[-1] if up else doc.resolve()
    for _ in up:
        outer = outer.parent.parent
    backup = root.with_name(root.name + ".before-evolve") / doc.resolve().relative_to(root)
    old_built = outer.with_name(outer.name + ".before-evolve") / built.resolve().relative_to(outer)
    shutil.rmtree(backup, ignore_errors=True)
    for name in files:                                  # a backup of each file the change replaces
        if (doc / name).is_file():
            (backup / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(doc / name, backup / name)
    shutil.rmtree(old_built, ignore_errors=True)
    old_built.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(built, old_built)

    def put_back():
        for name in files:
            if (backup / name).is_file():
                shutil.copyfile(backup / name, doc / name)
            else:
                (doc / name).unlink(missing_ok=True)
        shutil.rmtree(built, ignore_errors=True)
        shutil.copytree(old_built, built)
    for name, want in files.items():
        if want is None:
            (doc / name).unlink(missing_ok=True)
            continue
        (doc / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tried / name, doc / name)
        if hashlib.sha256((doc / name).read_bytes()).hexdigest() != want:
            put_back()
            raise OSError(f"{doc / name}: read back differs from the approved file")
    r = build(doc, built)
    ok = r["built"] and all(o for _, o, _ in r["checks"]) and all(o for _, o, _ in r["regression"])
    if not ok:
        put_back()
    got = {"adopted": ok, "doc": str(doc), "backup": str(backup), "sha256": trial["sha256"],
           "files": sorted(files), "approved_by": approval.get("by"), "change": trial.get("change"),
           "regression": [[c, o] for c, o, _ in r["regression"]],
           "failed": [n["what"] for n in r["needs_human"] if n["blocking"]] or None}
    if ok and chain is not None:            # all or nothing for the organization
        try:
            got.update(_re_pin(doc, built, *chain))
        except BaseException:
            put_back()
            raise
        if "re_pin_failed" in got:
            put_back()
            got["adopted"] = False
    return got


def _ok(r):
    return r["built"] and all(o for _, o, _ in r["checks"]) and all(o for _, o, _ in r["regression"])


def _chain(doc: Path, top: Path, trial: dict):
    """DOC's callers up to TOP and their names, when they are the ones the owner's approval covered
    (the trial listed them, `re_pins`); refused otherwise."""
    up, top = callers(doc), top.resolve()
    if not up or up[-1] != top:
        raise ValueError(f"not adopted: {doc} is not a system {top} calls (through systems/NAME)")
    names = [json.loads((c / "project.json").read_text())["name"] for c in up]
    if names != trial.get("re_pins"):
        raise ValueError(f"not adopted: the approval covered re-pinning {trial.get('re_pins') or 'no caller'}, "
                         f"not {names}; run the trial on the system where it sits under {top}")
    return top, up, names


def _re_pin(doc: Path, built: Path, top: Path, up: list, names: list) -> dict:
    """Each caller of DOC up to TOP pins the adopted version: in a copy of TOP, each caller's sha256
    of the package it calls is written again (package.refresh), nearest first, and each is built
    with no model call. Only when every level builds and passes its regression are the new pins
    written into TOP and TOP's built system replaced; otherwise the level and its failing cases
    are named, and adopt puts the system back too."""
    import tempfile
    from satec.build import build
    from satec.package import refresh
    top_built = built.resolve()
    for _ in up:                                        # TOP_BUILT/systems/A/systems/B -> TOP_BUILT
        top_built = top_built.parent.parent
    pins = []
    with tempfile.TemporaryDirectory(prefix="satec-repin-") as tmp:
        copy = Path(tmp) / "top"
        shutil.copytree(top, copy)
        below = doc.resolve()
        for caller, name in zip(up, names):
            here = copy / caller.relative_to(top)
            file = f"systems/{below.name}/project.json"
            old = next(x["index"]["sha256"] for x in json.loads((here / "project.json").read_text())["tooluse"]["systems"]
                       if x["name"] == below.name)
            new = refresh(here, changed=[file]).get(file, old)
            r = build(here, Path(tmp) / "built" / caller.relative_to(top))
            if not _ok(r):
                bad = [c for c, o, _ in r["regression"] if not o] + [n["what"] for n in r["needs_human"] if n["blocking"]]
                return {"repinned": [], "re_pin_failed": {"level": name, "cases": bad}}
            pins.append({"caller": name, "file": file, "old": old, "new": new})
            below = caller
        for caller in up:                               # every level passed: the pins, then the built top
            shutil.copyfile(copy / caller.relative_to(top) / "project.json", caller / "project.json")
        shutil.rmtree(top_built, ignore_errors=True)
        shutil.copytree(Path(tmp) / "built", top_built)
    for x in pins:
        print(f"{x['caller']} now pins {x['file']} at {x['new']}, was {x['old']}")
    return {"repinned": pins}


def _remake_and_test(arch: Path):
    """After the architect's prompts are replaced: its project file made again, then its tests.
    (ok, what failed)."""
    for argv, cwd in (([sys.executable, str(arch / "make.py")], arch),
                      ([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        str(PROTOTYPE / "tests" / "test_architect.py")], PROTOTYPE)):
        done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=1800)
        if done.returncode:
            return False, f"{' '.join(argv[1:3])}: " + (done.stdout + done.stderr)[-2000:]
    return True, ""


def _adopt_prompts(trial, approval, arch: Path):
    """Adopt change for the architect: each prompt file tried and approved (by its sha256) written
    over the architect's own, read back; then make.py and the architect's tests. When either fails,
    the old prompts and project file are put back."""
    tried = Path(trial["dir"])
    for name, sha in (trial.get("files") or {}).items():
        if not name.startswith("prompts/") or hashlib.sha256((tried / name).read_bytes()).hexdigest() != sha:
            raise ValueError(f"not adopted: {tried / name} is not the file that was tried and approved")
    if not trial.get("files"):
        raise ValueError("not adopted: the trial changed no prompt file")
    backup = arch / "prompts.before-evolve"
    shutil.rmtree(backup, ignore_errors=True)
    shutil.copytree(arch / "prompts", backup)
    shutil.copyfile(arch / "project.json", backup / "project.json")
    for name in trial["files"]:
        shutil.copyfile(tried / name, arch / name)
        if (arch / name).read_bytes() != (tried / name).read_bytes():
            raise OSError(f"{arch / name}: read back differs from the approved file")
    ok, why = _remake_and_test(arch)
    if not ok:
        for name in trial["files"]:
            shutil.copyfile(backup / Path(name).name, arch / name)
        shutil.copyfile(backup / "project.json", arch / "project.json")
    return {"adopted": ok, "doc": str(arch / "prompts"), "backup": str(backup), "sha256": trial["sha256"],
            "files": sorted(trial["files"]), "approved_by": approval.get("by"), "change": trial.get("change"),
            "failed": why or None}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python evolver/adopt.py",
                                 description="Adopt change: write the package the owner approved in an Evolver run")
    ap.add_argument("result", help="the Evolver run's result file (satec run --out)")
    ap.add_argument("--doc", required=True, help="the system's package, or the architect's directory")
    ap.add_argument("--built", help="the system's built directory (not for the architect)")
    ap.add_argument("--into", help="the top package the system sits in: re-pin each caller up to it")
    a = ap.parse_args(argv)
    try:
        got = adopt(json.loads(Path(a.result).read_text()), a.doc, a.built, a.into)
    except ValueError as exc:
        print(exc)
        return 2
    print(json.dumps(got, indent=2))
    return 0 if got["adopted"] else 1


# --- the Evolver's Eval -------------------------------------------------------------------------

def trial_passed(run):
    """V1: the changed package builds, its replay set passes and keeps every old case, and the candidate
    ends as the proposal said."""
    t = (run or {}).get("trial") or {}
    if not t:
        return {"passed": False, "why": "nothing was tried"}
    rest = [f for f in t.get("failed") or [] if not f.startswith("the change touches the definition of done")]
    got = {"passed": not rest and bool(t.get("dir")), "why": "; ".join(rest) or "built; every case passed; the "
           f"candidate ended as expected ({t.get('candidate')})"}
    live = t.get("live") or {}
    missed = t.get("criteria_missed")
    if missed and not t.get("dir"):
        got["stop"] = criteria_outcome(missed)
    elif t.get("outside"):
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
    if missed and t.get("dir"):
        # A change was tried beside it. The criterion is the outcome the owner reads first, whatever
        # the change did: the half the Evolver could not touch is not lost behind a "no gain".
        if "stop" in got:
            got["stop"] = criteria_outcome(missed) + "; the change tried beside it: " + got["stop"]
        elif not got["passed"]:
            got["stop"] = criteria_outcome(missed) + "; the change tried beside it did not pass: " + got["why"]
        else:
            got["why"] = criteria_outcome(missed) + "; the change tried beside it: " + got["why"]
    return got


def definition_unchanged(run):
    """V2: the criteria and every Trust file have the sha256 the owner approved. Loosening a check
    to let a refused run through is not an Evolver's change."""
    t = (run or {}).get("trial") or {}
    if t.get("definition_unchanged") is None:
        return {"passed": False, "why": "not tried"}
    return {"passed": bool(t["definition_unchanged"]),
            "why": "the criteria and the Trust files unchanged (by sha256)" if t["definition_unchanged"] else
            "the change touches the criteria or a Trust file (checks, probe, known-good, tool tests)"}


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
