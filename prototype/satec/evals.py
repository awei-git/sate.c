"""Every recorded case of the prototype, in one run, offline.

    python -m satec eval                     # all suites
    python -m satec eval --suite architect   # one suite (repeatable); --list shows the names
    python -m satec eval --json report.json  # also write the rows as JSON

A case is a recorded input and a stated expectation: the model replies come from a replay file
committed next to it, the owner's answers from the case itself, so a run calls no model, needs no
key and no network, and gives the same result every time. One line per case, `PASS` or `FAIL`
with the reason, then a count per suite and in total. The exit status is 0 only if every case
passed.

The suites, and where their cases are:

  built/<name>   examples/built/<name>/regression/cases.json, the replay set `build` derived from
                 the doc's criteria (the same rows `python -m satec regress DIR` prints)
  dupcharge      examples/dupcharge/replay/*.json: the hand-written system and the file-built one
                 on the same replies leave the same run, and that run is expected/<scenario>.json
  architect      architect/cases/*.json: the architect's replay cases, model replies and owner
                 answers recorded, checked against the case's `expect`
  lifecycle      examples/research-assistant: the full lifecycle on the deterministic stub model;
                 Runtime's fixed regression set (regression/seed.yaml) runs before every adoption
                 and no case may regress

Not here: tests that build their replies inside the test (the Evolver, the architect's own
Evolution, the edit-the-file tests) and the live tests, which need a model. `python -m pytest`
runs those.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # prototype/
BUILT = HERE / "examples" / "built"
DUP = HERE / "examples" / "dupcharge"
ARCH = HERE / "architect"
RESEARCH = HERE / "examples" / "research-assistant"


# --- built systems: their replay sets ---------------------------------------------------------


def _built(name):
    def run():
        from .build import regress
        return regress(BUILT / name)
    return run


# --- dupcharge: built twice, compared ---------------------------------------------------------


class _Overrun(BaseException):
    """A model was asked more often than the scenario has replies. Not an Exception, so neither
    system can take it for a failed call."""


class _Scripted:
    def __init__(self, name, replies, journal):
        self.name, self.replies, self.journal = name, list(replies), journal

    async def generate(self, prompt, system=None, temperature=None):
        self.journal.append({"client": self.name, "system": system, "prompt": prompt, "temperature": temperature})
        if not self.replies:
            raise _Overrun(self.name)
        reply = self.replies.pop(0)
        if isinstance(reply, dict) and set(reply) == {"raise"}:
            raise RuntimeError(reply["raise"])
        return reply if isinstance(reply, str) else json.dumps(reply)

    def get_stats(self):
        return {}


def _left_behind(workdir, journal, result, log_name):
    files = {p.name: p.read_text() for p in sorted(Path(workdir).iterdir())}
    log = [json.loads(line) for line in files.pop(log_name, "").splitlines()]
    return {"result": result, "calls": journal, "tool_log": log,
            "files": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files.items()}}


def _dupcharge():
    from . import execjson
    sys.path[:0] = [str(DUP)]
    try:
        tools, hand = importlib.import_module("dupcharge_tools"), importlib.import_module("handbuilt")
    finally:
        sys.path.remove(str(DUP))
    doc = execjson.load(DUP / "project.json")
    rows = []
    for path in sorted((DUP / "replay").glob("*.json")):
        table = execjson.load_replay(path)
        script = {client: next(iter(steps.values())) for client, steps in table.items()}
        with tempfile.TemporaryDirectory(prefix="satec-eval-dupcharge-") as tmp:
            journal = []
            clients = {n: _Scripted(n, r, journal) for n, r in script.items()}
            try:
                out = execjson.run(doc, clients=clients, variables={"workdir": f"{tmp}/file"}, repo=DUP)
                result = out["payload"]
            except execjson.ProjectError as stop:
                result = {"stopped": str(stop)}
            built = _left_behind(f"{tmp}/file", journal, result, tools.LOG)
            journal = []
            clients = {n: _Scripted(n, r, journal) for n, r in script.items()}
            try:
                result = asyncio.run(hand.run(f"{tmp}/hand", clients))
            except hand.Stopped as stop:
                result = {"stopped": str(stop)}
            by_hand = _left_behind(f"{tmp}/hand", journal, result, tools.LOG)
        expected = json.loads((DUP / "expected" / path.name).read_text())
        problems = [f"{k} differs from the hand-written system" for k in ("calls", "tool_log", "files", "result")
                    if built[k] != by_hand[k]]
        problems += [f"{k} differs from expected/{path.name}" for k in ("calls", "tool_log", "files", "result")
                     if built[k] != expected.get(k)]
        res = built["result"]
        detail = (f"stopped: {res['stopped']}" if "stopped" in res else
                  f"route {res['verdict'].get('route', '-')} after {res['rounds']} round(s)") + \
            f", {len(built['calls'])} model calls; both systems leave the recorded run"
        rows.append((path.stem, not problems, "; ".join(problems) or detail))
    return rows


# --- the architect: replay cases --------------------------------------------------------------


def _architect():
    from . import execjson
    from .flow import run
    rows = []
    for path in sorted((ARCH / "cases").glob("*.json")):
        c = json.loads(path.read_text())
        with tempfile.TemporaryDirectory(prefix="satec-eval-architect-") as tmp:
            doc = execjson.load(ARCH / "project.json")
            clients = {n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()}
            out = run(doc, clients=clients, variables={"idea": c["idea"], "workdir": f"{tmp}/work"},
                      repo=ARCH, state_dir=f"{tmp}/state", answers=c["answers"])
        exp, life, problems = c["expect"], out["lifecycle"], []
        if "status" in exp and life["status"] != exp["status"]:
            problems.append(f"status is {life['status']!r}, expected {exp['status']!r}")
        if "status_not" in exp and life["status"] == exp["status_not"]:
            problems.append(f"status is {life['status']!r}")
        routes = [r["route"] for r in life["rounds"]]
        if "rounds" in exp and routes != exp["rounds"][:len(routes)]:
            problems.append(f"rounds went {routes}, expected {exp['rounds']}")
        if "calls" in exp and len(out["calls"]) != exp["calls"]:
            problems.append(f"{len(out['calls'])} model calls, expected {exp['calls']}")
        asked = [h["point"] for h in out["human"]]
        if "asked" in exp and asked != exp["asked"]:
            problems.append(f"the owner was asked {asked}, expected {exp['asked']}")
        if "failed" in exp and not all(r["checks"][exp["failed"]] == "fail" for r in life["rounds"]):
            problems.append(f"{exp['failed']} did not fail every round")
        if "feedback_has" in exp:
            writes = [x for x in clients["model-architect"].calls if x["key"] == "architect.write"]
            if len(writes) < 2 or exp["feedback_has"] not in writes[1]["prompt"]:
                problems.append(f"the second write does not show {exp['feedback_has'][:40]!r}")
        rows.append((path.stem, not problems, "; ".join(problems) or
                     f"{c['why']} (status {life['status']}, rounds {routes})"))
    return rows


# --- the research assistant: the full lifecycle -----------------------------------------------


def _lifecycle():
    from .hurm.human import ScriptedHuman
    from .project import load_project
    from .system import System
    project = RESEARCH / "project.yaml"
    with tempfile.TemporaryDirectory(prefix="satec-eval-lifecycle-") as tmp:
        system = System(project, tmp, human=ScriptedHuman(load_project(project).hurm["human"]["authorities"]),
                        emit=lambda m: None)
        out = system.run()
        checks = [json.loads(p.read_text()) for p in sorted((Path(tmp) / "runtime").glob("final-check-*.json"))]
    rows = [("delivered", out.status == "delivered", f"status {out.status}")]
    if not checks:
        rows.append(("final-check", False, "no proposal reached the final check"))
    for rep in checks:
        seed = sorted({r["case"] for r in rep["rows"] if r["set"] == "fixed"})
        ok = bool(seed) and not rep["regressions"]
        rows.append((f"final-check-{rep['proposal']}", ok,
                     f"fixed set {seed}: regressions {rep['regressions'] or 'none'}, gains {rep['gains'] or 'none'}, "
                     f"recommend {rep['recommend']}" if seed else "the fixed regression set was empty"))
    return rows


def suites() -> dict:
    out = {f"built/{d.name}": _built(d.name) for d in sorted(BUILT.iterdir()) if (d / "regression").is_dir()}
    out.update({"dupcharge": _dupcharge, "architect": _architect, "lifecycle": _lifecycle})
    return out


def run_all(names=None, emit=print) -> list:
    """Run the suites; one dict per case, printed as it finishes."""
    rows = []
    for name, fn in suites().items():
        if names and name not in names:
            continue
        started = time.perf_counter()
        try:
            got = fn()
        except Exception as exc:  # noqa: BLE001  a suite that cannot run is one failed row, not a crash
            got = [("(suite)", False, f"{type(exc).__name__}: {exc}")]
        took = time.perf_counter() - started
        for cid, ok, detail in got:
            rows.append({"suite": name, "case": cid, "passed": bool(ok), "detail": detail})
            emit(f"{'PASS' if ok else 'FAIL'}  {name}/{cid}: {detail}")
        emit(f"      {name}: {sum(ok for _, ok, _ in got)}/{len(got)} passed in {took:.2f}s")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m satec eval", description="every recorded case, offline")
    ap.add_argument("--suite", action="append", help="run only this suite (repeatable)")
    ap.add_argument("--list", action="store_true", help="list the suites and stop")
    ap.add_argument("--json", type=Path, metavar="FILE", help="also write the rows to FILE")
    a = ap.parse_args(argv)
    names = list(suites())
    if a.list:
        print("\n".join(names))
        return 0
    unknown = [s for s in a.suite or [] if s not in names]
    if unknown:
        ap.error(f"no suite {unknown[0]}; --list shows them")
    rows = run_all(a.suite)
    print("\n=== Summary ===")
    by_suite: dict = {}
    for r in rows:
        by_suite.setdefault(r["suite"], []).append(r["passed"])
    for s, oks in by_suite.items():
        print(f"{s:28} {sum(oks):>3}/{len(oks):<3} {'ok' if all(oks) else 'FAIL'}")
    passed = sum(r["passed"] for r in rows)
    print(f"{'total':28} {passed:>3}/{len(rows):<3} {'ok' if passed == len(rows) else 'FAIL'}")
    if a.json:
        a.json.write_text(json.dumps({"passed": passed, "total": len(rows), "cases": rows}, indent=2) + "\n")
    return 0 if rows and passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
