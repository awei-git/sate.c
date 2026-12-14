"""The architect's tools (docs/architect.md §4).

Act calls `build_system`: the doc the architect wrote goes to `satec build`, which writes the
system (project file, tools, regression cases) and checks it. Eval calls the three instruments of
the architect's own criteria on what Act stored (`run`):

    built_ok            A1: the build passed every check and every regression case
    criteria_approved   A2: the human approved the criteria in plain words
    calibrated          A3 (I-9): the built system's own instruments pass every pass example and
                        refuse every fail example the architect showed the human

Each returns `passed` and the reasons, which a revise round reads as feedback.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import sys
import tempfile
from pathlib import Path


def _unfence(text: str) -> str:
    """The doc as written, without one fence around the whole of it."""
    t = text.strip()
    if t.startswith("```") and t.endswith("```"):
        first, _, rest = t.partition("\n")
        if first.strip("`").strip() in ("", "markdown", "md"):
            return rest.rsplit("```", 1)[0].strip() + "\n"
    return text if text.endswith("\n") else text + "\n"


def build_system(workdir, doc):
    """Act: write the doc to WORKDIR/system.md and build it into WORKDIR/built with `satec
    build`. The doc is read back before the build (I-13): a file that differs raises."""
    from satec.build import build

    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    text = _unfence(doc or "")
    path = work / "system.md"
    path.write_text(text)
    if hashlib.sha256(path.read_bytes()).hexdigest() != hashlib.sha256(text.encode()).hexdigest():
        raise OSError(f"{path}: read back differs from what was written")
    out = work / "built"
    shutil.rmtree(out, ignore_errors=True)
    r = build(path, out)
    failed = [f"{name}: {detail}" for name, ok, detail in r["checks"] if not ok]
    failed += [f"regression case {cid}: {detail}" for cid, ok, detail in r["regression"] if not ok]
    failed += [f"needs a human: {n['what']}" for n in r["needs_human"] if n["blocking"]]
    if not r["built"] and not failed:
        failed.append("not built")
    return {"ok": r["built"] and not failed, "dir": str(out), "doc": str(path), "name": r["name"],
            "failed": failed, "checks": [[n, ok] for n, ok, _ in r["checks"]],
            "regression": [[c, ok] for c, ok, _ in r["regression"]],
            "assumptions": [f"{a['field']} = {json.dumps(a['value'], ensure_ascii=False)[:200]}"
                            for a in r["assumptions"]],
            "unread": r["unread"]}


def built_ok(run):
    """A1: the build passed every check and every regression case."""
    b = (run or {}).get("build") or {}
    if not b:
        return {"passed": False, "why": "nothing was built"}
    return {"passed": bool(b.get("ok")), "why": "; ".join(b.get("failed") or []) or "built; every check passed"}


def criteria_approved(run):
    """A2: the human approved the criteria in plain words. A refusal comes back with the
    human's note, which the next round reads."""
    a = (run or {}).get("approval") or {}
    choice = a.get("choice")
    if choice == "approve":
        return {"passed": True, "why": f"approved by {a.get('by') or 'the owner'}"}
    note = a.get("note") or ("no answer; the criteria are not approved" if not a else "")
    return {"passed": False, "why": f"not approved ({choice}): {note}".strip()}


def _instruments(built: Path):
    """The built system's own checks and probe, as its tools module runs them."""
    doc = json.loads((built / "project.json").read_text())
    refs = {t["tool"].split(".", 1)[1]: t["entrypoint"]["ref"] for t in doc["hurm"]["tooluse"]["whitelist"]}
    module = next(r.split(":")[0] for r in refs.values() if r.endswith("_built_tools:restore"))
    sys.path.insert(0, str(built))
    try:
        sys.modules.pop(module, None)
        m = importlib.import_module(module)
    finally:
        sys.path.remove(str(built))
    return {name: getattr(m, name) for name in ("run_checks", "run_probe") if name in refs}


def calibrated(run):
    """A3 (I-9): every example the architect showed the human, run through the built system's
    own instruments in a copy of its seed. A pass example must pass all of them; a fail example
    must be refused by at least one. At least one example of each kind is needed."""
    run = run or {}
    b = run.get("build") or {}
    examples = ((run.get("plain") or {}).get("examples") or []) if isinstance(run.get("plain"), dict) else []
    if not b.get("ok"):
        return {"passed": False, "why": "nothing to calibrate: the build did not pass"}
    kinds = {e.get("expect") for e in examples if isinstance(e, dict)}
    if not {"pass", "fail"} <= kinds:
        return {"passed": False, "why": "calibration needs at least one pass example and one fail example"}
    built = Path(b["dir"])
    tools = _instruments(built)
    rows, wrong = [], []
    for e in examples:
        tmp = Path(tempfile.mkdtemp(prefix="satec-calibrate-"))
        try:
            shutil.copytree(built / "seed", tmp, dirs_exist_ok=True)
            for name, content in (e.get("files") or {}).items():
                target = (tmp / name).resolve()
                if tmp.resolve() not in target.parents:
                    raise ValueError(f"example {e.get('id')}: {name} is outside the working directory")
                target.write_text(content if isinstance(content, str) else json.dumps(content))
            got = {}
            if "run_checks" in tools:
                got["checks"] = bool(tools["run_checks"](str(tmp))["passed"])
            if "run_probe" in tools:
                got["probe"] = bool(tools["run_probe"](str(tmp))["ok"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        passed = all(got.values()) if got else None
        ok = passed is True if e.get("expect") == "pass" else passed is False
        rows.append({"id": e.get("id"), "criterion": e.get("criterion"), "expect": e.get("expect"),
                     "instruments": got, "agrees": ok})
        if not ok:
            wrong.append(f"example {e.get('id')} ({e.get('criterion')}) expected {e.get('expect')}, "
                         f"instruments said {got or 'nothing (no checks or probe)'}")
    return {"passed": not wrong, "rows": rows,
            "why": "; ".join(wrong) or f"{len(rows)} examples, every one judged as the human was shown"}
