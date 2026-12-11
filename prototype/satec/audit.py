"""An external auditor with declared access.

"An external auditor attaches through the same route, receiving only the access declared in
its project file." (P2 §Interface, recursion, and defence.) The route is the whitelist: the
audited system's project file lists `auditor.<name>` with `config.access`, the names of what the
auditor may read. The auditor reads a state directory through `View`, which opens only those
names. A check whose evidence lies outside the access is reported as `not examined`; it is
never reported as passed.

Prototype choice: this auditor is a fixed set of checks, not an agentic system. The essays
say how an auditor attaches and what it may see; they do not say what it runs.
"""

from __future__ import annotations

import json
from pathlib import Path

SOURCES = {
    "probes": "runtime/probes.jsonl",
    "run-log": "run-log",
    "definitions": "definitions",
    "restore-point": "restore-point",
    "adoptions": "definitions",
}


class View:
    """Read-only, and only what was declared."""

    def __init__(self, state_dir, access):
        self.dir = Path(state_dir)
        unknown = [a for a in access if a not in SOURCES]
        if unknown:
            raise ValueError(f"unknown audit access {unknown}; known: {sorted(SOURCES)}")
        self.access = list(access)
        self.reads: list = []

    def _open(self, name: str) -> Path:
        if name not in self.access:
            raise PermissionError(f"the auditor has no declared access to {name!r}")
        self.reads.append(name)
        return self.dir / SOURCES[name]

    def probes(self) -> list:
        p = self._open("probes")
        return [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []

    def run_logs(self) -> dict:
        p = self._open("run-log")
        return {f.stem: f.read_text() for f in sorted(p.glob("*.md"))} if p.exists() else {}

    def definitions(self) -> dict:
        p = self._open("definitions")
        return {f.stem: json.loads(f.read_text()) for f in sorted(p.glob("*.json"))} if p.exists() else {}

    def states(self) -> dict:
        p = self._open("restore-point")
        return {f.stem: json.loads(f.read_text()) for f in sorted(p.glob("*.json"))} if p.exists() else {}


def _probe_fields(v):
    need = ("cost", "elapsed", "tool_calls", "eval_result", "bound_model", "error_class",
            "input_fingerprint", "no_output")
    bad = [p["run_id"] for p in v.probes() if any(k not in p for k in need)
           or p.get("stamped_by") != "interface"]
    return not bad, f"{len(v.probes())} probes" + (f"; incomplete or unstamped: {bad}" if bad else "")


def _delivered_was_checked(v):
    bad = [p["run_id"] for p in v.probes() if p["status"] == "delivered" and not p["eval_result"]]
    n = sum(p["status"] == "delivered" for p in v.probes())
    return not bad, f"{n} delivered outputs" + (f"; delivered without an eval result: {bad}" if bad else "")


def _every_run_has_a_log(v):
    logs = v.run_logs()
    runs = [p["run_id"] for p in v.probes() if p["run_id"] != "-" and not p["no_output"]]
    missing = [r for r in runs if r not in logs]
    return not missing, f"{len(runs)} runs, {len(logs)} logs" + (f"; no log for {missing}" if missing else "")


def _versions_have_authority(v):
    bad, n = [], 0
    for name, d in v.definitions().items():
        for ver in d.get("versions") or []:
            n += 1
            if not ver.get("authorized_by"):
                bad.append(f"{name}@{ver.get('version')}")
    return not bad, f"{n} definition versions" + (f"; no authority recorded for {bad}" if bad else "")


def _state_matches_probes(v):
    last = {}
    for p in v.probes():
        if p["run_id"] != "-" and not p["no_output"]:
            last[p["agent"]] = p
    bad = [a for a, st in v.states().items()
           if a in last and st.get("last_run") == last[a]["run_id"]
           and st.get("status") != last[a]["status"] and "human_modified" not in st]
    return not bad, f"{len(v.states())} restore points" + (f"; state disagrees with probe: {bad}" if bad else "")


CHECKS = [
    ("A1", "every output carries the eight probe fields, stamped by the interface", _probe_fields),
    ("A2", "nothing is marked delivered without an evaluation result", _delivered_was_checked),
    ("A3", "every run that produced an output left a human-readable log", _every_run_has_a_log),
    ("A4", "every definition version records who authorized it", _versions_have_authority),
    ("A5", "the last confirmed state agrees with the last stamped probe", _state_matches_probes),
]


def audit(state_dir, access, auditor: str = "auditor") -> dict:
    view = View(state_dir, access)
    rows = []
    for cid, what, fn in CHECKS:
        try:
            ok, note = fn(view)
            rows.append({"id": cid, "what": what, "result": "pass" if ok else "FAIL", "note": note})
        except PermissionError as e:
            rows.append({"id": cid, "what": what, "result": "not examined", "note": str(e)})
    return {"auditor": auditor, "access": view.access, "read": sorted(set(view.reads)),
            "checks": rows,
            "examined": sum(r["result"] != "not examined" for r in rows),
            "failed": [r["id"] for r in rows if r["result"] == "FAIL"]}
