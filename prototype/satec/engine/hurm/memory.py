"""M · Memory: informs and retains (P2 §Step 3).

Persistent, file-backed, in four forms (P2 "Memory has four forms"):

    log          human-readable log      <state>/<source>/<run>.md        governed
    state        machine-readable state  <state>/<source>/<key>.json      governed
    definitions  versioned methods       <state>/<source>/<name>.json     governed
    workspace    task workspace          <state>/workspace/<run>/         local, not governed

plus `reference` sources: read-only material that lives with the project (calibration answers,
the seeded regression set). The protected criteria live there.

Reads are open to the interface, which checks the whitelist. Governed writes need an
`AdoptTicket`, and only the Adopt change gate (satec/engine/adopt.py) mints one (I-1). That is enforced
by the shape of the API, not by the operating system: Python code that imports private names can
always reach around it. docs/prototype.md lists this under known boundaries.
"""

from __future__ import annotations

import json
import threading
import shutil
from pathlib import Path

from ..records import FenceViolation

_GATE_SECRET = object()


from ..records import fingerprint  # noqa: E402


def _run_number(name: str):
    """`r012-writer` or `r012-writer.md` -> 12; anything else -> None."""
    head = name.split("-", 1)[0]
    return int(head[1:]) if head[:1] == "r" and head[1:].isdigit() else None


class AdoptTicket:
    """Proof that a write came through Adopt change. Minted by AdoptGate only."""

    def __init__(self, secret, proposal_id: str, kind: str, authorized_by: str):
        if secret is not _GATE_SECRET:
            raise FenceViolation("an AdoptTicket can only be minted by the Adopt change gate")
        self.proposal_id = proposal_id
        self.kind = kind
        self.authorized_by = authorized_by


def mint_ticket(proposal_id: str, kind: str, authorized_by: str) -> AdoptTicket:
    """Called by satec.engine.adopt.AdoptGate after Runtime's final check and H's authorization."""
    return AdoptTicket(_GATE_SECRET, proposal_id, kind, authorized_by)


class Memory:
    def __init__(self, state_dir: Path, sources: list, project_root: Path, protected: set,
                 read=None):
        self.dir = Path(state_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sources = {s["id"]: s for s in sources}
        self.root = project_root
        self.read = read                 # how a reference file is parsed; None: as text
        self.protected = set(protected)
        self.provenance: list = []                 # every read where the stores disagreed

    # ------------------------------------------------------------------ several stores

    def stores(self, sid: str) -> list:
        """The directories that hold one source: the first, plus its declared mirrors."""
        n = int((self.sources.get(sid) or {}).get("mirrors", 0))
        return [sid] + [f"{sid}.mirror-{k}" for k in range(1, n + 1)]

    def consensus(self, sid: str, key: str) -> dict:
        """Several stores may disagree about current state (P2 §The interface). One value is
        bound, with its provenance: the value most stores hold; on a tie, the one written
        last. "Consensus here does not prove that every source is correct": the losing copies
        stay where they are and are named in the record."""
        copies = []
        for store in self.stores(sid):
            p = self.dir / store / f"{key}.json"
            if not p.exists():
                copies.append({"store": store, "value": None, "sha": None})
                continue
            try:
                v = json.loads(p.read_text())
                copies.append({"store": store, "value": v,
                               "sha": fingerprint(v), "written_at": (v or {}).get("written_at", 0)
                               if isinstance(v, dict) else 0})
            except ValueError:
                copies.append({"store": store, "value": None, "sha": "unreadable"})
        held = [c for c in copies if c["sha"] not in (None, "unreadable")]
        if not held:
            return {"source": sid, "key": key, "value": None, "agreed": True, "copies": copies,
                    "chosen": None, "rule": "no store holds a value"}
        groups: dict = {}
        for c in held:
            groups.setdefault(c["sha"], []).append(c)
        best = max(groups.values(), key=lambda g: (len(g), max(c["written_at"] for c in g)))
        agreed = len(groups) == 1 and len(held) == len(copies)
        rec = {"source": sid, "key": key, "value": best[0]["value"], "agreed": agreed,
               "chosen": [c["store"] for c in best],
               "rejected": [c["store"] for c in copies if c not in best],
               "rule": "majority of stores, then the latest write",
               "copies": [{"store": c["store"], "sha": c["sha"]} for c in copies]}
        if not agreed:
            self.provenance.append({k: v for k, v in rec.items() if k != "value"})
        return rec

    # ------------------------------------------------------------------ reads

    def source(self, sid: str) -> dict:
        if sid not in self.sources:
            raise KeyError(f"memory source {sid!r} is not bound by the project file")
        return self.sources[sid]

    def read_reference(self, sid: str):
        """A read-only source that lives with the project (a `definitions` source with write: none)."""
        src = self.source(sid)
        p = (self.root / src["path"]).resolve()
        return self.read(p) if self.read else p.read_text()

    def read_state(self, sid: str, key: str, default=None):
        if len(self.stores(sid)) > 1:
            got = self.consensus(sid, key)["value"]
            return default if got is None else got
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

    # ------------------------------------------------------------------ decay

    def decay(self) -> list:
        """The forms of memory "decay at different rates" (P1 §Survival). A source that
        declares `retain: {runs: n}` keeps what the last n runs left. Working context older
        than that is deleted. Logs older than that leave the working set for `archive/`; they
        are not deleted. State does not decay, its claims expire (I-12). Definitions and case
        law do not decay: they are versioned, and a rule that retired tests by itself would
        weaken the fence."""
        done = []
        for sid, src in self.sources.items():
            keep = (src.get("retain") or {}).get("runs")
            d = self.dir / sid
            if keep is None or not d.exists():
                continue
            form = src.get("form")
            items = sorted((p for p in d.iterdir() if _run_number(p.name) is not None),
                           key=lambda p: _run_number(p.name))
            if not items:
                continue
            newest = _run_number(items[-1].name)
            old = [p for p in items if _run_number(p.name) <= newest - int(keep)]
            for p in old:
                if form == "workspace":
                    shutil.rmtree(p, ignore_errors=True)
                elif form == "log":
                    (d / "archive").mkdir(exist_ok=True)
                    p.replace(d / "archive" / p.name)
            if old and form in ("workspace", "log"):
                done.append({"source": sid, "form": form, "kept_runs": int(keep),
                             "action": "deleted" if form == "workspace" else "archived",
                             "items": [p.name for p in old]})
        return done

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
        for store in self.stores(sid):             # a governed write reaches every store
            p = self.dir / store / f"{key}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(f".{threading.get_ident()}.tmp")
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
