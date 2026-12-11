"""M · Memory: informs and retains (P2 §Step 3).

Persistent, file-backed, in four forms (P2 "Memory has four forms"):

    log          human-readable log      <state>/<source>/<run>.md        governed
    state        machine-readable state  <state>/<source>/<key>.json      governed
    definitions  versioned methods       <state>/<source>/<name>.json     governed
    workspace    task workspace          <state>/workspace/<run>/         local, not governed

plus `reference` sources: read-only material that lives with the project (calibration answers,
the seeded regression set). The protected criteria live there.

Reads are open to the interface, which checks the whitelist. Governed writes need an
`AdoptTicket`, and only the Adopt change gate (satec/adopt.py) mints one (I-1). That is enforced
by the shape of the API, not by the operating system: Python code that imports private names can
always reach around it. docs/prototype.md lists this under known boundaries.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from ..records import FenceViolation

_GATE_SECRET = object()


class AdoptTicket:
    """Proof that a write came through Adopt change. Minted by AdoptGate only."""

    def __init__(self, secret, proposal_id: str, kind: str, authorized_by: str):
        if secret is not _GATE_SECRET:
            raise FenceViolation("an AdoptTicket can only be minted by the Adopt change gate")
        self.proposal_id = proposal_id
        self.kind = kind
        self.authorized_by = authorized_by


def mint_ticket(proposal_id: str, kind: str, authorized_by: str) -> AdoptTicket:
    """Called by satec.adopt.AdoptGate after Runtime's final check and H's authorization."""
    return AdoptTicket(_GATE_SECRET, proposal_id, kind, authorized_by)


class Memory:
    def __init__(self, state_dir: Path, sources: list, project_root: Path, protected: set):
        self.dir = Path(state_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sources = {s["id"]: s for s in sources}
        self.root = project_root
        self.protected = set(protected)

    # ------------------------------------------------------------------ reads

    def source(self, sid: str) -> dict:
        if sid not in self.sources:
            raise KeyError(f"memory source {sid!r} is not bound by the project file")
        return self.sources[sid]

    def read_reference(self, sid: str):
        """A read-only source that lives with the project (a `definitions` source with write: none)."""
        src = self.source(sid)
        p = (self.root / src["path"]).resolve()
        import yaml
        return yaml.safe_load(p.read_text()) if p.suffix in (".yaml", ".yml") else p.read_text()

    def read_state(self, sid: str, key: str, default=None):
        p = self.dir / sid / f"{key}.json"
        return json.loads(p.read_text()) if p.exists() else default

    def definition(self, sid: str, name: str) -> dict | None:
        doc = self.read_state(sid, name)
        if not doc:
            return None
        cur = doc["current"]
        v = next(v for v in doc["versions"] if v["version"] == cur)
        return {"version": cur, "params": dict(v["params"])}

    def definition_history(self, sid: str, name: str) -> list:
        doc = self.read_state(sid, name) or {"versions": []}
        return doc["versions"]

    def read_log(self, sid: str) -> list:
        d = self.dir / sid
        return sorted(p.name for p in d.glob("*.md")) if d.exists() else []

    # ------------------------------------------------------------------ seeding

    def seed_definitions(self, sid: str, seeds: dict, provenance: str) -> list:
        """First Create on an empty store: the project file's definitions become version 1.

        This is the human's input arriving through Create, not an agent write. Later versions
        exist only through Adopt change.
        """
        seeded = []
        for name, d in (seeds or {}).items():
            if self.read_state(sid, name):
                continue
            self._write_json(sid, name, {
                "current": d["version"],
                "versions": [{"version": d["version"], "params": d["params"], "parent": None,
                              "record": provenance, "authorized_by": "project file"}],
            })
            seeded.append(name)
        return seeded

    # ------------------------------------------------------------------ governed writes

    def _check_write(self, ticket, sid: str):
        if not isinstance(ticket, AdoptTicket):
            raise FenceViolation(f"write to {sid!r} without Adopt change (I-1)")
        if sid in self.protected:
            raise FenceViolation(f"{sid!r} is a protected criterion or instrument (I-2)")
        if self.source(sid).get("write") != "adopt_change":
            raise FenceViolation(f"memory source {sid!r} is not writable (write: "
                                 f"{self.source(sid).get('write')})")

    def commit_state(self, ticket: AdoptTicket, sid: str, key: str, value) -> dict:
        self._check_write(ticket, sid)
        self._write_json(sid, key, value)
        return self.read_state(sid, key)               # read-back

    def commit_log(self, ticket: AdoptTicket, sid: str, name: str, text: str) -> str:
        self._check_write(ticket, sid)
        p = self.dir / sid / f"{name}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p.read_text()                           # read-back

    def commit_definition(self, ticket: AdoptTicket, sid: str, name: str, params: dict,
                          record: str) -> dict:
        self._check_write(ticket, sid)
        doc = self.read_state(sid, name)
        if not doc:
            raise FenceViolation(f"definition {name!r} does not exist; nothing to version")
        parent = doc["current"]
        version = f"v{len(doc['versions']) + 1}"
        doc["versions"].append({"version": version, "params": params, "parent": parent,
                                "rollback_to": parent, "record": record,
                                "authorized_by": ticket.authorized_by,
                                "proposal": ticket.proposal_id})
        doc["current"] = version
        self._write_json(sid, name, doc)
        return self.definition(sid, name)              # read-back

    def rollback_definition(self, ticket: AdoptTicket, sid: str, name: str, to_version: str) -> dict:
        self._check_write(ticket, sid)
        doc = self.read_state(sid, name)
        if not any(v["version"] == to_version for v in doc["versions"]):
            raise FenceViolation(f"{name}: no version {to_version}")
        doc.setdefault("rollbacks", []).append({"from": doc["current"], "to": to_version,
                                                "authorized_by": ticket.authorized_by})
        doc["current"] = to_version
        self._write_json(sid, name, doc)
        return self.definition(sid, name)

    def _write_json(self, sid, key, value):
        p = self.dir / sid / f"{key}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, indent=2, sort_keys=True, default=str))
        tmp.replace(p)

    # ------------------------------------------------------------------ workspace (local)

    def workspace(self, run_id: str) -> Path:
        p = self.dir / "workspace" / run_id
        p.mkdir(parents=True, exist_ok=True)
        return p

    def drop_workspace(self, run_id: str):
        shutil.rmtree(self.dir / "workspace" / run_id, ignore_errors=True)

    def journal(self, agent: str) -> dict | None:
        p = self.dir / "workspace" / "_journal" / f"{agent}.json"
        return json.loads(p.read_text()) if p.exists() else None

    def write_journal(self, agent: str, value: dict | None):
        p = self.dir / "workspace" / "_journal" / f"{agent}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        if value is None:
            p.unlink(missing_ok=True)
        else:
            p.write_text(json.dumps(value, indent=2, default=str))
