"""The architect's tools (docs/architect.md §4).

Act calls `build_system`: the package the architect wrote goes to `satec build`, which writes the
system (project file, tools, regression cases) and checks it. Eval calls the three instruments of
the architect's own criteria on what Act stored (`run`):

    built_ok            A1: the build passed every check and every regression case
    criteria_approved   A2: the human approved the criteria in plain words
    calibrated          A3 (I-9): the built system's own instruments pass every pass example and
                        refuse every fail example the architect showed the human

Each returns `passed` and the reasons, which a revise round reads as feedback.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path


def with_approver(package: Path, approval) -> None:
    """Set the index's `human.criteria_approved_by` from the owner's answer at the criteria
    judgment point, never from what the model wrote: whatever the model put there is replaced, by
    the answer's `by` when the owner approved, else by null. An answer the Evolver's trial marked
    trial_only is no approval outside a trial run."""
    path = Path(package) / "project.json"
    index = json.loads(path.read_text())
    a = approval if isinstance(approval, dict) else {}
    real = a.get("choice") == "approve" and (not a.get("trial_only") or os.environ.get("SATEC_TRIAL_RUN") == "1")
    index["human"]["criteria_approved_by"] = (a.get("by") or "owner") if real else None
    path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")


def _agent_tools(built: Path) -> dict:
    """What each agent of the built system may call by its own choice, in plain words for the owner
    (shown at the judgment point criteria): its tools and their contracts, and the most calls a step."""
    doc = json.loads((built / "project.json").read_text())
    tools = {t["tool"]: t for t in doc["hurm"]["tooluse"]["whitelist"]}
    n = next((ln["hard_cap"] for ln in doc["input"]["budget"]["lines"] if ln["scope"] == "tool calls in one agent step"),
             None)
    return {a["id"]: {"may_call": [{"tool": t.rsplit(".", 1)[-1], "what": tools[t]["contract"]} for t in a["tools"]],
                      "at_most_per_step": n}
            for a in doc["agents"] if a["tools"]}


def _clients(built: Path) -> dict:
    """Each agent's (model, effort), as the built project file binds it."""
    doc = json.loads((built / "project.json").read_text())
    by_id = {c["id"]: (c["model"], c["effort"]) for c in doc["hurm"]["runtime"]["clients"]}
    return {cid[len("model-"):]: v for cid, v in by_id.items() if cid.startswith("model-")}


def pointed(systems) -> list:
    """The packages the person pointed to (run variable `systems`): paths, comma-separated."""
    return [Path(x.strip()).expanduser().resolve() for x in str(systems or "").split(",") if x.strip()]


def describe_systems(systems) -> str:
    """What the architect reads about each system the person pointed to (docs/architect.md §4): its
    name, goal, the files its owner supplies each run (the call's arguments), its artifacts, its
    Budget lines, its owner and judgment points; or why it cannot be called. JSON text."""
    from satec.package import INDEX, read_package
    paths = pointed(systems)
    if not paths:
        return "none: the person pointed to no system"
    out = []
    for path in paths:
        entry = {"path": str(path)}
        try:
            index = json.loads((path / INDEX).read_text())
        except (OSError, ValueError):
            index = None
        if not isinstance(index, dict) or index.get("kind") != "package":
            entry["cannot_be_called"] = (f"{path} holds no package index ({INDEX} of kind package); point to the "
                                         "package directory, not to its built system")
            out.append(entry)
            continue
        doc, problems = read_package(path)
        if problems:
            entry.update(name=index.get("name"), cannot_be_called="the package does not read clean: "
                         + "; ".join(problems[:5]))
            out.append(entry)
            continue
        entry.update(
            name=doc["name"], goal=doc["goal"],
            inputs=[{"file": f["name"], "start": f["text"][:300]} for f in doc["files"] if f["role"] == "input"],
            artifacts=[f["name"] for f in doc["files"] if f["role"] == "artifact"],
            budget=[{k: ln[k] for k in ("dimension", "scope", "hard_cap", "unit")}
                    for ln in index["input"]["budget"]["lines"]],
            owner=doc["owner"], judgment_points=doc["points"],
            acts=[{"tool": t["tool"], "contract": t["contract"]} for t in index["tooluse"]["whitelist"]
                  if t["mode"] == "act"])
        out.append(entry)
    return json.dumps(out, indent=2, ensure_ascii=False)


def _copy_systems(index, pkg: Path, systems, names) -> list:
    """Copy each system the index calls from the path the person gave into PKG/systems/NAME.
    What is wrong, as build failures (an empty list when the copy is done)."""
    from satec.package import INDEX, SYSTEMS_DIR, read_package
    wanted = [s.get("name") for s in (index.get("tooluse") or {}).get("systems") or [] if isinstance(s, dict)]
    written = sorted(n for n in names if n.startswith(SYSTEMS_DIR + "/"))
    if written:
        return [f"index check: the reply writes {written[0]}: the files of a system it calls are copied from the "
                "path the person gave; write none of them"]
    by_name = {}
    for path in pointed(systems):
        try:
            by_name[json.loads((path / INDEX).read_text()).get("name")] = path
        except (OSError, ValueError, AttributeError):
            continue
    failed = []
    for name in wanted:
        if name not in by_name:
            failed.append(f"index check: tooluse.systems names {name}, but the person pointed to no package of that "
                          f"name (pointed to: {', '.join(sorted(map(str, by_name))) or 'none'})")
            continue
        problems = read_package(by_name[name])[1]
        if problems:
            failed.append(f"index check: the system {name} cannot be called: " + "; ".join(problems[:3]))
            continue
        shutil.copytree(by_name[name], pkg / SYSTEMS_DIR / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return failed


def build_system(workdir, doc, approval=None, idea="", systems=None, questions=None, details=None):
    """Act: write the package the architect replied with (its transport form, one fence per file)
    into WORKDIR/package and build it into WORKDIR/built with `satec build`. Before anything is
    built the index is checked for its keys and types; any problem is a failure A1 reads. The
    architect writes no sha256: each reference's hash is the one of the file as written here, and
    the build then checks every reference against it. Every file is read back (I-13): one that
    differs from what was written raises. The approver comes from `approval`, the owner's answer
    (see with_approver). SYSTEMS, the run variable the person gives (paths of packages,
    comma-separated): each system the index's tooluse.systems names is copied from there into
    WORKDIR/package/systems/NAME before the check; the reply itself writes none of its files. `data_files` says, for each data file, who supplies it and who may change
    it, in plain words in the language of IDEA: the owner reads it at the judgment point criteria,
    with `agents` (each agent's role, the model and effort the built project file binds, its tools)
    and `budget` (each Budget line), the spend the owner approves with the criteria."""
    from satec.build import build
    from satec.package import (INDEX, agents_and_budget, check_index, data_files, files_of, refresh, unpack,
                               with_defaults)

    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    pkg, out = work / "package", work / "built"
    shutil.rmtree(out, ignore_errors=True)

    def refused(why):
        return {"ok": False, "dir": str(out), "doc": str(pkg), "name": None, "agent_tools": {}, "failed": why,
                "checks": [], "regression": [], "assumptions": [], "unread": []}
    try:
        names = unpack(doc or "", pkg)
    except ValueError as exc:
        return refused([f"the reply is not a package: {exc}"])
    from satec.package import files_in
    for name, _, body in files_in(doc):
        if (pkg / name).read_text() != body:
            raise OSError(f"{pkg / name}: read back differs from what was written")
    try:
        index = json.loads((pkg / INDEX).read_text()) if INDEX in names else None
    except ValueError as exc:
        return refused([f"index check: {INDEX} is not JSON: {exc}"])
    if index is None:
        return refused([f"index check: the package has no {INDEX}"])
    index = with_defaults(index)[0]          # an index without a later key is read with its default
    problems = check_index(index)
    if problems:
        return refused([f"index check: {x}" for x in problems])
    failed = _copy_systems(index, pkg, systems, names)
    if failed:
        return refused(failed)
    from satec.package import _inside
    refs = _referenced(index, pkg)
    outside = [f for f in refs if _inside(pkg, f) is None]
    missing = [f for f in refs if f not in outside and not (pkg / f).is_file()]
    if outside or missing:
        return refused([f"index check: {f} is outside the package (references do not leave it)" for f in outside]
                       + [f"index check: {f} is referenced but not in the package" for f in missing])
    refresh(pkg)
    with_approver(pkg, approval)
    r = build(pkg, out)
    failed = [f"{name}: {detail}" for name, ok, detail in r["checks"] if not ok]
    failed += [f"regression case {cid}: {detail}" for cid, ok, detail in r["regression"] if not ok]
    failed += [f"needs a human: {n['what']}" for n in r["needs_human"] if n["blocking"]]
    if any(not ok for _, ok, _ in r["regression"]) and (out / "regression" / "known-good").is_dir():
        failed += _known_good_report(out)
    failed += departures(pkg, questions, details)
    answers, landed = landings(pkg, questions, details)
    failed += landed
    if not r["built"] and not failed:
        failed.append("not built")
    return {"ok": r["built"] and not failed, "dir": str(out), "doc": str(pkg), "name": r["name"],
            "files": files_of(pkg),
            "agent_tools": _agent_tools(out) if r["built"] else {},
            "answers": answers, "data_files": data_files(pkg, idea),
            **agents_and_budget(pkg, _clients(out) if r["built"] else {}, idea),
            "failed": failed, "checks": [[n, ok] for n, ok, _ in r["checks"]],
            "regression": [[c, ok] for c, ok, _ in r["regression"]],
            "assumptions": [f"{a['field']} = {json.dumps(a['value'], ensure_ascii=False)[:200]}"
                            for a in r["assumptions"]],
            "unread": r["unread"]}


# Defaults the person accepted (docs/architect.md §4): the answer protocol, and what a question's
# default commits the package to (`sets`), compared by code at build.

TAKES_DEFAULT = ("default", "use the default", "默认", "用默认", "按默认", "按你的默认", "接受默认")


def _bare(text) -> str:
    """An answer as compared: whitespace and surrounding punctuation stripped, lower case."""
    return re.sub(r"^[\s\W_]+|[\s\W_]+$", "", str(text or "")).lower()


def resolve_answers(questions, details) -> list:
    """Each question asked with the answer it got, as the write and criteria steps read it and as
    `landings` checks it: {"id", "ask", "default", "answer", "taken"}. A default taken (answered
    "default" (TAKES_DEFAULT), left unanswered, or no answer in time: the point's rule) is resolved
    by code to the default's own text, taken true; any other answer is the person's own words."""
    qs = [q for q in (questions or {}).get("questions") or [] if isinstance(q, dict) and q.get("id")]
    d = details if isinstance(details, dict) else {}
    answers = d.get("answers") if isinstance(d.get("answers"), dict) else None
    out = []
    for q in qs:
        given = (answers or {}).get(q["id"])
        taken = answers is None or not _bare(given) or _bare(given) in TAKES_DEFAULT
        out.append({"id": q["id"], "ask": q.get("ask"), "default": q.get("default"), "taken": taken,
                    "answer": " ".join(str((q.get("default") if taken else given) or "").split())})
    return out


def check_questions(questions):
    """Each question's `sets`, read when the questions are written: what its default commits the
    package to, {"budget": {SCOPE: NUMBER}, "models": {AGENT or "*": {"model", "effort"}}}. A scope
    that is not one of the form's Budget scopes, or a model or effort the form does not know, sends
    the questions back (A1): otherwise it would never be checked."""
    from satec.package import BUDGET, EFFORTS, MODELS
    failed = []
    for q in (questions or {}).get("questions") or []:
        sets, qid = q.get("sets"), q.get("id")
        if sets is None:
            continue
        if not isinstance(sets, dict) or set(sets) - {"budget", "models"}:
            failed.append(f"{qid}: sets holds only \"budget\" and \"models\"")
            continue
        for scope, value in (sets.get("budget") or {}).items():
            if scope not in BUDGET:
                failed.append(f"{qid}: sets.budget scope {scope!r} is not a Budget scope ({', '.join(BUDGET)})")
            elif isinstance(value, bool) or not isinstance(value, (int, float)):
                failed.append(f"{qid}: sets.budget {scope!r} is not a number")
        for agent, m in (sets.get("models") or {}).items():
            if not isinstance(m, dict) or set(m) - {"model", "effort"}:
                failed.append(f"{qid}: sets.models {agent!r} holds only \"model\" and \"effort\"")
                continue
            if "model" in m and m["model"] not in MODELS:
                failed.append(f"{qid}: sets.models {agent!r}: model {m['model']!r} is not one of {', '.join(MODELS)}")
            if "effort" in m and m["effort"] not in EFFORTS:
                failed.append(f"{qid}: sets.models {agent!r}: effort {m['effort']!r} is not one of {', '.join(EFFORTS)}")
    return {"ok": not failed, "failed": [f"the questions: {x}" for x in failed]}


def accepted_sets(questions, details) -> list:
    """[(QUESTION ID, SETS)] for each question whose default the person took: every one when no
    answer came in time (the point's rule), else each answered `default` (TAKES_DEFAULT, compared
    as _bare) or left unanswered. Any other answer is the person's own words: not checked."""
    qs = [q for q in (questions or {}).get("questions") or [] if isinstance(q.get("sets"), dict)]
    d = details if isinstance(details, dict) else {}
    answers = d.get("answers") if isinstance(d.get("answers"), dict) else None
    if answers is None:                                # the rule applied, or nothing was answered
        return [(q.get("id"), q["sets"]) for q in qs]
    return [(q.get("id"), q["sets"]) for q in qs
            if not _bare(answers.get(q.get("id"))) or _bare(answers.get(q.get("id"))) in TAKES_DEFAULT]


def _departures_section(notes: str, name: str = "Departures") -> str:
    """The text under NAME in notes.md: from the heading line that names it to the next heading. A
    line of prose that mentions NAME (above the heading, say) is not the section."""
    lines = notes.splitlines()
    start = next((i for i, x in enumerate(lines) if x.lstrip().startswith("#") and name in x), None)
    if start is None:
        return ""
    rest = lines[start + 1:]
    end = next((i for i, x in enumerate(rest) if x.lstrip().startswith("#")), len(rest))
    return "\n".join([lines[start]] + rest[:end])


def departures(pkg: Path, questions, details) -> list:
    """Each accepted default (accepted_sets) the package holds another value for, with neither
    the value nor a name in notes.md's "Departures" (the scope or the agent id, as written): one
    failure each, naming the default, the package's value and the rule."""
    from satec.build import DEFAULT_EFFORT, DEFAULT_MODEL
    from satec.package import MODELS_FILE
    index = json.loads((pkg / "project.json").read_text())
    lines = {ln["scope"]: ln["hard_cap"] for ln in index["input"]["budget"]["lines"]}
    agents = {a["id"] for a in index["agents"]}
    try:
        models = json.loads((pkg / MODELS_FILE).read_text())
    except (OSError, ValueError):
        models = {}
    base = {"model": DEFAULT_MODEL, "effort": DEFAULT_EFFORT, **(models.get("default") or {})}
    try:
        named = _departures_section((pkg / "notes.md").read_text())
    except OSError:
        named = ""
    rule = ("a value that differs from a default the person accepted is a departure: make it equal, or name it "
            "in notes.md under \"Departures\" (the scope or agent id as written), with the default, the value and why")
    out = []
    for qid, sets in accepted_sets(questions, details):
        for scope, want in (sets.get("budget") or {}).items():
            have = lines.get(scope)
            if have != want and scope not in named:
                out.append(f"departure not named: {qid}: the person accepted {scope} = {want:g}; the package has "
                           f"{'no such line' if have is None else f'{have:g}'}. {rule}")
        for agent, want in (sets.get("models") or {}).items():
            if agent != "*" and agent not in agents:
                out.append(f"departure not named: {qid}: the person accepted a model for agent {agent!r}, which the "
                           f"package does not have (agents: {', '.join(sorted(agents))}). {rule}")
                continue
            have = base if agent == "*" else {**base, **((models.get("agents") or {}).get(agent) or {})}
            for key, value in want.items():
                if have.get(key) != value and agent not in named:
                    out.append(f"departure not named: {qid}: the person accepted {key} {value} for "
                               f"{'every agent (the default)' if agent == '*' else agent}; the package has "
                               f"{have.get(key)}. {rule}")
    return out


_LANDING = re.compile(r'^\s*[-*]?\s*`?([A-Za-z]\w*)`?\s*(?:[(（]\s*["“「](.+?)["”」]\s*[)）])?\s*[:：]\s*(.*\S)\s*$')
def _holds(text, words) -> bool:
    """TEXT holds WORDS, whitespace normalized; a quote mark the model escaped (\\") is read as one,
    unless the file itself holds the escaped form."""
    flat, said = " ".join(text.split()), " ".join(words.split())
    return said in flat or ('\\"' not in flat and said.replace('\\"', '"') in flat)


_QUOTED = re.compile(r'^(.+?)\s*[:：]\s*["“「](.+)["”」]$')


def _one_line(text, width=90) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= width else text[:width - 1] + "…"


def landings(pkg: Path, questions, details) -> tuple[list, list]:
    """Where each answer the person gave landed, and what is wrong with it. Every question's
    answer is accepted: their own words, or its default when they took it (accepted_sets' rule).
    notes.md says under "Answers" a line for each rule the answer states: `- q1 ("the answer's
    words for this rule"): FILE: "the words in FILE that carry it"` or `- q1 ("…"): not carried:
    why`; the answer's words sit beside the file's, so a line under the wrong question shows. Checked by code on every build: each
    question has at least one line; a cited file is a file of the package (not of a system it
    calls) that holds the quoted words (whitespace aside); "not carried" gives its reason. Whether
    the lines cover every rule is the owner's to judge. Returns (for the owner at the criteria
    point, one entry per question: the whole answer and each of its landings, only the quotation
    cut to one line, those with a part not carried or not landed first; one failure each)."""
    try:
        section = _departures_section((pkg / "notes.md").read_text(), "Answers")
    except OSError:
        section = ""
    said, last = {}, None                               # question id -> its lines, in order
    for line in section.splitlines()[1:]:
        m = _LANDING.match(line)
        if last and line[:1] in (" ", "\t") and line.strip() and line.lstrip()[:1] not in "-*":
            said[last][-1][0] += " " + line.strip()     # a line wrapped under its item
        elif m:
            said.setdefault(m.group(1), []).append([m.group(3), m.group(2)])
            last = m.group(1)
        else:
            last = None
    rule = ('each answer the person gave, and each default they took, lands in the package: in notes.md under '
            '"Answers", a line for each rule the answer states, `- q1 ("the answer\'s words for this rule"): FILE: '
            '"the words in FILE that carry it"`, or `- q1 ("…"): not carried: why`')
    shown, failed = [], []
    for r in resolve_answers(questions, details):          # the table the write step was given
        qid, taken, whole = r["id"], r["taken"], r["answer"]
        landed, first = [], 1
        lines = said.get(qid) or [(None, None)]
        if lines[0][0] is not None and not any(own for _, own in lines):
            why = "its lines quote no words of the answer; each carries them first, (\"…\")"
            failed.append(f"answer not landed: {qid}: {why}. {rule}")
            landed.append(f"not landed: {why}")
            first = 0
        for line, own in lines:
            why, beside = None, f'"{_one_line(own, 60)}" → ' if own else ""
            if own and not all(" ".join(part.split()) in whole for part in re.split(r"…|\.\.\.", own) if part.strip()):
                why = (f"its first quote is not words of {qid}'s {'default' if taken else 'answer'}: "
                       f"{_one_line(own, 60)}")
            elif line is None:
                why = "notes.md has no line for it under \"Answers\""
            elif re.match(r"not carried\b", line, re.I):
                if re.sub(r"^not carried\s*[:：]?\s*", "", line, flags=re.I):
                    landed.append(beside + line)
                    first = 0
                    continue
                why = "\"not carried\" gives no reason"
            else:
                m = _QUOTED.match(line)
                name, words = (m.group(1).strip().strip("`"), m.group(2)) if m else (None, None)
                path = (pkg / name).resolve() if name else None
                if name is None:
                    why = f"its line is neither FILE: \"words\" nor not carried: {_one_line(line, 60)}"
                elif name.startswith("systems/") or not path.is_relative_to(pkg.resolve()) or not path.is_file():
                    why = f"{name} is not a file of this package"
                elif not _holds(path.read_text(errors="replace"), words):
                    why = f"{name} does not hold the words it quotes: {_one_line(words, 60)}"
                else:
                    landed.append(f'{beside}{name}: "{_one_line(words)}"')       # only the quotations are cut
                    continue
            failed.append(f"answer not landed: {qid}: {why}. {rule}")
            landed.append(f"not landed: {why}")
            first = 0
        shown.append((first, {"answer": f"{qid} ({'default' if taken else 'answered'}): {whole}",
                              "landed": landed}))
    return [s for _, s in sorted(shown, key=lambda x: x[0])], failed


def _referenced(index, pkg: Path) -> list:
    """The files the index and its bindings name (a binding that is not JSON yet is left to the build)."""
    from satec.package import _refs
    out = [ref["file"] for _, ref in _refs(index)]
    for a in index["agents"]:
        try:
            b = json.loads((pkg / a["binding"]["file"]).read_text())
        except (OSError, ValueError):
            continue
        out += [b[k]["file"] for k in ("system_prompt", "prompt") if isinstance(b.get(k), dict) and "file" in b[k]]
    return out


class _Imported:
    """The built system's own modules, imported from its directory for the length of a `with`.

    A built system's tool file may share a name with a module already loaded here (this file
    included). Every module the built project names is taken out of sys.modules while it runs
    and put back afterwards, so each side sees its own."""

    def __init__(self, built: Path):
        from satec.build import _modules
        self.built = str(built)
        self.names = _modules(json.loads((built / "project.json").read_text()))

    def __enter__(self):
        self.saved = {n: sys.modules.pop(n) for n in list(self.names) if n in sys.modules}
        sys.path.insert(0, self.built)
        return self

    def module(self, name):
        return importlib.import_module(name)

    def __exit__(self, *exc):
        for n in self.names:
            sys.modules.pop(n, None)
        sys.modules.update(self.saved)
        sys.path.remove(self.built)
        return False


def _known_good_report(built: Path) -> list:
    """Why the doc's known-good files fail: its own checks and probe, run on them in a copy of the
    seed, with what they print. A regression row says only that the known-good was refused."""
    doc = json.loads((built / "project.json").read_text())
    module = next(t["entrypoint"]["ref"].split(":")[0] for t in doc["hurm"]["tooluse"]["whitelist"]
                  if t["entrypoint"]["ref"] and t["entrypoint"]["ref"].endswith("_built_tools:restore"))
    tmp = Path(tempfile.mkdtemp(prefix="satec-known-good-"))
    out = []
    imported = _Imported(built)
    try:
        imported.__enter__()
        m = imported.module(module)
        shutil.copytree(built / "seed", tmp, dirs_exist_ok=True)
        shutil.copytree(built / "regression" / "known-good", tmp, dirs_exist_ok=True)
        for fn in ("run_checks", "run_probe"):
            if hasattr(m, fn):
                res = getattr(m, fn)(str(tmp))
                if not (res.get("passed") if fn == "run_checks" else res.get("ok")):
                    out.append(f"the known-good files under {fn}: {res.get('summary')}")
    except Exception as exc:  # noqa: BLE001 - this report only explains; the build result stands
        out.append(f"the known-good files could not be checked: {type(exc).__name__}: {exc}")
    finally:
        imported.__exit__(None, None, None)
        shutil.rmtree(tmp, ignore_errors=True)
    if out:
        out.append("checks and probes run in the working directory, which holds the doc's artifact, checks, "
                   "probe, fixture and state files only; they cannot import a tool file")
    return out


def built_ok(run):
    """A1: the build passed every check and every regression case (and, before it, the questions
    named only Budget scopes and models the form knows)."""
    q = (run or {}).get("questions_check") or {}
    if q and not q.get("ok"):
        return {"passed": False, "why": "; ".join(q.get("failed") or [])}
    b = (run or {}).get("build") or {}
    if not b:
        return {"passed": False, "why": "nothing was built"}
    return {"passed": bool(b.get("ok")), "why": "; ".join(b.get("failed") or []) or "built; every check passed"}


def criteria_approved(run):
    """A2: the human approved the criteria in plain words. A refusal comes back with the
    human's note, which the next round reads."""
    run = run or {}
    a = run.get("approval") or {}
    choice = a.get("choice")
    plain = run.get("plain") if isinstance(run.get("plain"), dict) else {}
    noted = [f for f in (run.get("feedback") or []) if isinstance(f, dict) and f.get("criterion") == "A2"
             and "not approved (reject)" in str(f.get("why"))]
    if noted and not plain.get("note_answers"):
        return {"passed": False, "why": "the owner's last note was not answered point by point (note_answers: "
                                        "each point, done or not done and why)"}
    if not (run.get("build") or {}).get("ok"):
        return {"passed": False, "why": "not asked: the build did not pass, so there were no criteria to approve"}
    if choice == "approve" and a.get("trial_only"):
        # the Evolver's trial passed this point for its own purpose only (evolver_tools.trial_only)
        if os.environ.get("SATEC_TRIAL_RUN") == "1":
            return {"passed": True, "trial_only": True, "why": "passed for the Evolver's trial only: no owner "
                    "approved these criteria, and nothing here counts as an approval outside the trial"}
        return {"passed": False, "why": "a trial-only answer is no approval outside the Evolver's trial"}
    if choice == "approve":
        return {"passed": True, "why": f"approved by {a.get('by') or 'the owner'}"}
    note = a.get("note") or ("no answer; the criteria are not approved" if not a else "")
    return {"passed": False, "refused_by_human": choice == "reject",
            "why": f"not approved ({choice}): {note}".strip()}


def _instruments(built: Path):
    """Criterion id -> (instrument name, the function the built tools module runs for it), for
    every criterion the built system judges with a tool that takes the working directory alone:
    its checks, its probe, its protected-file check, or a tool of the doc's own."""
    import inspect
    doc = json.loads((built / "project.json").read_text())
    refs = {t["tool"]: t["entrypoint"]["ref"] for t in doc["hurm"]["tooluse"]["whitelist"]}
    if True:                           # the caller holds the built system's imports (_Imported)
        out = {}
        for c in doc["input"]["criteria"]:
            ref = refs.get((c["test"] or {}).get("ref") or "")
            if c["test"]["kind"] != "tool" or ref is None:
                continue
            module, _, fn = ref.partition(":")
            f = getattr(importlib.import_module(module), fn)
            needs = [p for p in inspect.signature(f).parameters.values()
                     if p.default is inspect.Parameter.empty]
            if len(needs) == 1:
                out[c["id"]] = (fn, f)
        return out


def _verdict(result: dict):
    for key in ("passed", "ok", "intact"):
        if isinstance(result, dict) and isinstance(result.get(key), bool):
            return result[key]
    return None


def calibrated(run):
    """A3 (I-9): every example the architect showed the human, run in a copy of the built
    system's seed through the instrument of the criterion it illustrates. A pass example must
    pass it; a fail example must be refused by it. An example of a criterion no tool judges (the
    evaluator alone) is listed as not calibrated. At least one pass and one fail example must be
    calibrated."""
    run = run or {}
    b = run.get("build") or {}
    examples = ((run.get("plain") or {}).get("examples") or []) if isinstance(run.get("plain"), dict) else []
    if not b.get("ok"):
        return {"passed": False, "why": "nothing to calibrate: the build did not pass"}
    built = Path(b["dir"])
    try:
        with _Imported(built):
            rows, wrong, seen = _calibrate(built, examples)
    except Exception as exc:  # noqa: BLE001 - the built system's instruments could not be loaded
        return {"passed": False, "rows": [], "why": f"the instruments could not be loaded: {type(exc).__name__}: {exc}"}
    if not {"pass", "fail"} <= seen:
        wrong.append("calibration needs at least one pass example and one fail example of a criterion a tool judges")
    return {"passed": not wrong, "rows": rows,
            "why": "; ".join(wrong) or f"{len([r for r in rows if 'agrees' in r])} examples, every one judged as the human was shown"}


def _calibrate(built: Path, examples: list):
    tools = _instruments(built)
    rows, wrong, seen = [], [], set()
    for e in examples:
        cid = e.get("criterion")
        if cid not in tools:
            rows.append({"id": e.get("id"), "criterion": cid, "expect": e.get("expect"),
                         "calibrated": False, "why": "no tool judges this criterion"})
            continue
        name, fn = tools[cid]
        tmp = Path(tempfile.mkdtemp(prefix="satec-calibrate-"))
        try:
            shutil.copytree(built / "seed", tmp, dirs_exist_ok=True)
            for fname, content in (e.get("files") or {}).items():
                target = (tmp / fname).resolve()
                if tmp.resolve() not in target.parents:
                    raise ValueError(f"{fname} is outside the working directory")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content if isinstance(content, str) else json.dumps(content))
            result = fn(str(tmp))
            got = _verdict(result)
        except Exception as exc:  # noqa: BLE001 - an example the architect wrote is judged, never fatal
            rows.append({"id": e.get("id"), "criterion": cid, "expect": e.get("expect"), "instrument": name,
                         "agrees": False, "why": f"{type(exc).__name__}: {exc}"})
            wrong.append(f"example {e.get('id')} ({cid}) could not be judged by {name}: {type(exc).__name__}: {exc}")
            continue
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        ok = got is True if e.get("expect") == "pass" else got is False
        seen.add(e.get("expect"))
        summary = str(result.get("summary") or "")[:300] if isinstance(result, dict) else ""
        rows.append({"id": e.get("id"), "criterion": cid, "expect": e.get("expect"), "instrument": name,
                     "said": got, "summary": summary, "agrees": ok})
        if not ok:
            wrong.append(f"example {e.get('id')} ({cid}) expected {e.get('expect')}, {name} said {got}"
                         + (f" ({summary})" if summary else "") + ": the instrument, or the example, is wrong")
    return rows, wrong, seen


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def emails_in(text: str) -> list:
    """Email addresses in a text. The project's commits use a GitHub noreply address; nothing in
    a doc, a question or a built system has a reason to hold one."""
    return sorted(set(EMAIL.findall(text or "")))


def no_personal_data(run):
    """A4: no email address anywhere in what the architect wrote or built: its questions, the doc,
    the criteria in plain words, and every file of the built directory. The `claude` command line
    gives the model the signed-in account's identity, and a model may copy it into its output; the
    owner is a plain id the idea's author gives, never an address."""
    run = run or {}
    found = []
    for key in ("questions", "doc", "plain"):
        value = run.get(key)
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        found += [f"{key}: an email address" for _ in emails_in(text)[:1]]
    built = (run.get("build") or {}).get("dir")
    if built and Path(built).is_dir():
        for path in sorted(Path(built).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                try:
                    text = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                if emails_in(text):
                    found.append(f"built/{path.relative_to(built)}: an email address")
    return {"passed": not found, "found": found,
            "why": "; ".join(found) + ("; write the owner as a plain id such as owner, never an address"
                                       if found else "") or "no email address in the questions, doc, criteria or built files"}
