"""Every recorded case in the prototype, offline, in one command.

    python -m satec evals [--suite NAME ...] [--json FILE]

Four suites, each read from files committed in the repository; no model is called and no
network is used (the model-selecting environment variables are dropped before anything runs):

  built       each built system's replay set (examples/built/*/regression/cases.json) and, where
              the package has them, its tests of its own tools
  architect   the architect's replay cases (architect/cases/*.json)
  dupcharge   the five recorded runs of examples/dupcharge/: the file-built system, answered
              from replay/, must leave exactly what expected/ recorded
  lifecycle   the research-assistant example, all four roles with its fixed regression set,
              must print expected-output.txt

One line per case (ok or FAIL, the suite, the case, why), then a count per suite and a total.
The exit status is 0 only when every case passes."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from . import checkout

# The recorded cases stay in the repository: beside this package in a clone, or, when the package
# is installed, in the checkout (satec/checkout.py).
_BESIDE = Path(__file__).resolve().parents[1]
PROTO = _BESIDE if (_BESIDE / "examples" / "built").is_dir() else (checkout.find() or _BESIDE) / "prototype"
BUILT = PROTO / "examples" / "built"
ARCH = PROTO / "architect"
DUP = PROTO / "examples" / "dupcharge"
LIFE = PROTO / "examples" / "research-assistant"

# A real model can be put behind the seam by environment (satec/provider.py, satec/clients.py).
# Evals never use one: these are dropped before any suite runs.
LIVE_ENV = ("SATEC_PROVIDER", "SATEC_MODEL", "SATEC_API_KEY", "SATEC_BASE_URL", "SATEC_SECRETS",
            "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")


# --- built: each built system's replay set and tool tests -------------------------------------


def suite_built() -> list:
    from .build import _run_tool_tests, regress

    rows = []
    for d in sorted(p for p in BUILT.iterdir() if (p / "regression" / "cases.json").exists()):
        for cid, ok, detail in regress(d):
            rows.append((f"{d.name}/{cid}", ok, detail))
        tests = sorted((d / "regression" / "tool-tests").glob("test_*.py"))
        if tests:
            ok, detail = _run_tool_tests(d, [{"name": t.name} for t in tests])
            rows.append((f"{d.name}/tool-tests", ok, detail))
    return rows


# --- architect: its replay cases ----------------------------------------------------------------


def case_variables(case: dict) -> dict:
    """An architect replay case's run variables: its `systems` paths are relative to the prototype
    directory, so the case runs from any working directory."""
    out = dict(case.get("variables") or {})
    if out.get("systems"):
        out["systems"] = ",".join(str((PROTO / x.strip()).resolve()) for x in out["systems"].split(","))
    return out


def suite_architect() -> list:
    from . import execjson
    from .flow import run

    rows = []
    for case in sorted((ARCH / "cases").glob("*.json")):
        c = json.loads(case.read_text())
        with tempfile.TemporaryDirectory(prefix="satec-evals-architect-") as tmp:
            doc = execjson.load(ARCH / "project.json")
            clients = {n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()}
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    out = run(doc, clients=clients, variables={**case_variables(c), "idea": c["idea"], "workdir": f"{tmp}/work"},
                              repo=ARCH, state_dir=Path(tmp) / "state", answers=c["answers"])
            except Exception as exc:  # noqa: BLE001  a run that raises is a failed case
                rows.append((case.stem, False, f"the run stopped: {type(exc).__name__}: {exc}"))
                continue
        exp, life, problems = c["expect"], out["lifecycle"], []
        if "status" in exp and life["status"] != exp["status"]:
            problems.append(f"status is {life['status']!r}, expected {exp['status']!r}")
        if "status_not" in exp and life["status"] == exp["status_not"]:
            problems.append(f"status is {life['status']!r}")
        routes = [r["route"] for r in life["rounds"]]
        if "rounds" in exp and routes != exp["rounds"][:len(routes)]:
            problems.append(f"rounds are {routes}, expected {exp['rounds']}")
        if "calls" in exp and len(out["calls"]) != exp["calls"]:
            problems.append(f"{len(out['calls'])} model calls, expected {exp['calls']}")
        if "asked" in exp and [h["point"] for h in out["human"]] != exp["asked"]:
            problems.append(f"asked {[h['point'] for h in out['human']]}, expected {exp['asked']}")
        if "failed" in exp and not all(r["checks"][exp["failed"]] == "fail" for r in life["rounds"]):
            problems.append(f"{exp['failed']} did not fail in every round")
        if "feedback_has" in exp:
            writes = [x for x in clients["model-architect"].calls if x["key"] == "architect.write"]
            if len(writes) < 2 or exp["feedback_has"] not in writes[1]["prompt"]:
                problems.append(f"the second write is not shown {exp['feedback_has']!r}")
        rows.append((case.stem, not problems, "; ".join(problems) or c["why"]))
    return rows


# --- dupcharge: the recorded runs ---------------------------------------------------------------


class _Scripted:
    """Replies in order from a replay file; a reply {"raise": msg} raises."""

    def __init__(self, name, replies, journal):
        self.name, self.replies, self.journal = name, list(replies), journal

    async def generate(self, prompt, system=None, temperature=None):
        self.journal.append({"client": self.name, "system": system, "prompt": prompt, "temperature": temperature})
        if not self.replies:
            raise RuntimeError(f"{self.name} was asked more often than the recording has replies")
        reply = self.replies.pop(0)
        if isinstance(reply, dict) and set(reply) == {"raise"}:
            raise RuntimeError(reply["raise"])
        return reply if isinstance(reply, str) else json.dumps(reply)

    def get_stats(self):
        return {}


def suite_dupcharge() -> list:
    from . import execjson

    log_name = "tool-log.jsonl"                 # examples/dupcharge/dupcharge_tools.py: LOG
    doc = execjson.load(DUP / "project.json")
    rows = []
    for scenario in sorted(p.stem for p in (DUP / "replay").glob("*.json")):
        table = execjson.load_replay(DUP / "replay" / f"{scenario}.json")
        script = {client: next(iter(steps.values())) for client, steps in table.items()}
        journal = []
        clients = {n: _Scripted(n, r, journal) for n, r in script.items()}
        with tempfile.TemporaryDirectory(prefix="satec-evals-dupcharge-") as tmp:
            workdir = Path(tmp) / "file-built"
            try:
                got = execjson.run(doc, clients=clients, variables={"workdir": str(workdir)}, repo=DUP)
                stop = got["output"].get("reason") if got["output"].get("error_class") == "run.stopped" else None
                result = {"stopped": stop.split(": ", 1)[1]} if stop else got["payload"]
            except Exception as exc:  # noqa: BLE001
                rows.append((scenario, False, f"the run raised {type(exc).__name__}: {exc}"))
                continue
            files = {p.name: p.read_text() for p in sorted(workdir.iterdir())}
        log = [json.loads(line) for line in files.pop(log_name, "").splitlines()]
        got = {"result": result, "calls": journal, "tool_log": log,
               "files": {n: hashlib.sha256(t.encode()).hexdigest() for n, t in files.items()}}
        got = json.loads(json.dumps(got))       # the record went through JSON too
        want = json.loads((DUP / "expected" / f"{scenario}.json").read_text())
        differs = [k for k in sorted(set(want) | set(got)) if got.get(k) != want.get(k)]
        rows.append((scenario, not differs,
                     f"differs from expected/{scenario}.json in {', '.join(differs)}" if differs
                     else f"same calls, tool log, files and result as expected/{scenario}.json"))
    return rows


# --- lifecycle: the research-assistant example --------------------------------------------------


def _mask(text: str) -> str:
    text = re.sub(r"elapsed: [\d.]+", "elapsed: <t>", text)
    text = re.sub(r"dur [\d.]+s", "dur <t>s", text)
    text = re.sub(r"'time': [\d.e-]+", "'time': <t>", text)
    return re.sub(r"state dir: .*", "state dir: <dir>", text)


def suite_lifecycle() -> list:
    from .__main__ import main as cli

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli(["run", str(LIFE / "project.yaml")])
    got, want = _mask(buf.getvalue()).splitlines(), _mask((LIFE / "expected-output.txt").read_text()).splitlines()
    if code != 0:
        return [("research-assistant", False, f"the run exited {code}")]
    if got != want:
        n = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        return [("research-assistant", False, f"output differs from expected-output.txt at line {n + 1}")]
    return [("research-assistant", True,
             f"four roles, one project file: {len(got)} lines, same as expected-output.txt")]


SUITES = {"built": suite_built, "architect": suite_architect, "dupcharge": suite_dupcharge,
          "lifecycle": suite_lifecycle}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m satec evals", description=__doc__.split("\n\n")[0])
    ap.add_argument("--suite", action="append", choices=list(SUITES), help="run only this suite (repeatable)")
    ap.add_argument("--json", type=Path, help="also write every row to this file")
    a = ap.parse_args(argv)
    for k in LIVE_ENV:
        os.environ.pop(k, None)
    if not BUILT.is_dir():
        checkout.require("evals")                  # raises, saying what to do
    os.chdir(PROTO)
    results, counts = [], []
    for name in a.suite or list(SUITES):
        rows = SUITES[name]()
        for cid, ok, detail in rows:
            print(f"{'ok  ' if ok else 'FAIL'} {name:9} {cid}: {detail}", flush=True)
            results.append({"suite": name, "case": cid, "ok": ok, "detail": detail})
        counts.append((name, sum(ok for _, ok, _ in rows), len(rows)))
    print()
    for name, passed, total in counts:
        print(f"{name:9} {passed}/{total}")
    passed, total = sum(c[1] for c in counts), sum(c[2] for c in counts)
    print(f"{'total':9} {passed}/{total} passed")
    if a.json:
        a.json.write_text(json.dumps({"passed": passed, "total": total, "cases": results}, indent=2) + "\n")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
