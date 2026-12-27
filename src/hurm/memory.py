"""M · Memory: informs a run and retains what it leaves.

Reads `memory.yaml` of a project package:

    sources:
      - {id: prompts,  form: definitions, from: agents}       every agent's prompt, under its name
      - {id: criteria, form: definitions, items: {max_words: 150, rubric: "..."}}
      - {id: results,  form: state}
      - {id: log,      form: log}

Four forms: `log` (a complete account a human can read), `state` (structured state a later run
restores), `definitions` (the versioned prompts, criteria and references an agent works under)
and `workspace` (temporary material of the current run). A definitions source starts with what
the package gives it: the `items` written in memory.yaml, or, with `from: agents`, the prompt of
every agent. A value that is not text is kept as its JSON.

Every source except a workspace is governed: a write needs a ticket, and only Adopt change
(sate/improve.py) mints one. Every write is read back before it counts. Every write makes a new
version, and an earlier version can be put back.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from records import Blocked, ReadbackMismatch, write_atomic

FORMS = ("log", "state", "definitions", "workspace")
KINDS = ("run-writeback", "reusable-change", "rollback")


@dataclass(frozen=True)
class Ticket:
    """The right to make one governed write. Adopt change mints it after the checks and the
    authorization the kind needs; nothing else does."""
    kind: str
    reference: str          # the run or the proposal this write belongs to
    authorized_by: str      # a human authority, or the permission package bound at Create


def mint(kind: str, reference: str, authorized_by: str) -> Ticket:
    if kind not in KINDS or not authorized_by:
        raise Blocked(f"no ticket: kind {kind!r}, authorized by {authorized_by!r}")
    return Ticket(kind, reference, authorized_by)


class Memory:
    def __init__(self, spec: dict, state_dir: Path, protected=(), overrides=None, prompts=None):
        self.sources = {s["id"]: s for s in spec["sources"]}
        self.protected = set(protected)
        self.dir = Path(state_dir) / "memory"
        self.dir.mkdir(parents=True, exist_ok=True)
        for sid, source in self.sources.items():
            if source["form"] != "workspace" and not self._file(sid).exists():
                self._save(sid, self._seed(source, prompts or {}))
            elif source["form"] == "definitions":                  # a merged fix: the package now says more
                self._follow_package(sid, source, prompts or {})
        for sid, names in (overrides or {}).items():       # a trial: the proposed text stands in
            store = self._load(sid)
            for name, text in names.items():
                if name not in store or store[name]["versions"][store[name]["current"]]["text"] != text:
                    self._add(store, name, text, "trial", "trial", "trial")
            self._save(sid, store)

    # -- storage: one file per source, {name: {"current": "v2", "versions": {"v1": {...}}}}

    def _file(self, sid: str) -> Path:
        return self.dir / f"{sid}.json"

    def _load(self, sid: str) -> dict:
        if sid not in self.sources:
            raise Blocked(f"memory: no source {sid!r} in this package")
        if self.sources[sid]["form"] == "workspace":
            raise Blocked(f"memory: {sid!r} is a workspace; it is reached through a run's own folder")
        return json.loads(self._file(sid).read_text())

    def _save(self, sid: str, store: dict):
        write_atomic(self._file(sid), json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True) + "\n")

    @staticmethod
    def _add(store, name, text, by, kind, reference) -> str:
        entry = store.setdefault(name, {"current": None, "versions": {}})
        version = f"v{len(entry['versions']) + 1}"
        entry["versions"][version] = {"text": text, "by": by, "kind": kind, "reference": reference,
                                      "at": time.time(), "replaces": entry["current"]}
        entry["current"] = version
        return version

    def _seed(self, source: dict, prompts: dict) -> dict:
        store = {}
        items = prompts if source.get("from") == "agents" else source.get("items") or {}
        for name in sorted(items):
            self._add(store, name, as_text(items[name]), "package", "seed", "memory.yaml")
        return store

    def _follow_package(self, sid: str, source: dict, prompts: dict):
        """When the package gives a text other than the one it gave last time (a fix merged into
        it), that text becomes a new version. A text adopted since then stays current otherwise."""
        store, changed = self._load(sid), False
        items = prompts if source.get("from") == "agents" else source.get("items") or {}
        for name in sorted(items):
            text = as_text(items[name])
            given = [v for v in (store.get(name) or {}).get("versions", {}).values() if v["by"] == "package"]
            last = max(given, key=lambda v: v["at"])["text"] if given else None
            if last != text:
                self._add(store, name, text, "package", "package", "the package, changed since it was last read")
                changed = True
        if changed:
            self._save(sid, store)

    # -- reads

    def names(self, sid: str) -> list:
        return sorted(self._load(sid))

    def read(self, sid: str, name: str, version: str | None = None) -> str:
        entry = self._load(sid).get(name)
        if entry is None:
            raise Blocked(f"memory: {sid}/{name} does not exist")
        return entry["versions"][version or entry["current"]]["text"]

    def read_json(self, sid: str, name: str):
        return json.loads(self.read(sid, name))

    def prompts(self) -> str | None:
        """The source that holds the agents' prompts."""
        return next((sid for sid, s in self.sources.items() if s.get("from") == "agents"), None)

    def definitions(self) -> dict:
        """Every definition as it stands now: {source: {name: text}}."""
        return {sid: {name: self.read(sid, name) for name in self.names(sid)}
                for sid, source in self.sources.items() if source["form"] == "definitions"}

    def versions(self, sid: str) -> dict:
        return {name: entry["current"] for name, entry in self._load(sid).items()}

    def history(self, sid: str, name: str) -> list:
        entry = self._load(sid).get(name) or {"versions": {}}
        return [{"version": v, **{k: r[k] for k in ("by", "kind", "reference", "replaces")}}
                for v, r in entry["versions"].items()]

    # -- governed writes: a ticket, a new version, a read-back

    def commit(self, ticket: Ticket, sid: str, name: str, text: str) -> dict:
        if not isinstance(ticket, Ticket):
            raise Blocked(f"memory: a write to {sid}/{name} with no ticket; writes enter through Adopt change")
        if sid in self.protected:
            raise Blocked(f"memory: {sid!r} holds the protected criteria; a human owns it and no run writes it")
        store = self._load(sid)
        version = self._add(store, name, text, ticket.authorized_by, ticket.kind, ticket.reference)
        self._save(sid, store)
        landed = self._load(sid).get(name)             # read back from the disk, not from what was just built
        if landed is None or landed["current"] != version or landed["versions"][version]["text"] != text:
            raise ReadbackMismatch(f"memory: {sid}/{name} {version} was written and does not read back")
        return {"source": sid, "name": name, "version": version, "readback": True,
                "rollback_to": store[name]["versions"][version]["replaces"]}

    def rollback(self, ticket: Ticket, sid: str, name: str, to_version: str) -> dict:
        if not isinstance(ticket, Ticket) or ticket.kind != "rollback":
            raise Blocked(f"memory: rolling {sid}/{name} back needs a rollback ticket")
        if sid in self.protected:
            raise Blocked(f"memory: {sid!r} holds the protected criteria")
        store = self._load(sid)
        if to_version not in store.get(name, {"versions": {}})["versions"]:
            raise Blocked(f"memory: {sid}/{name} has no version {to_version}")
        text = store[name]["versions"][to_version]["text"]      # history only grows: the old text comes back
        version = self._add(store, name, text, ticket.authorized_by, ticket.kind, f"back to {to_version}")
        self._save(sid, store)
        landed = self._load(sid).get(name)
        if landed is None or landed["current"] != version or landed["versions"][version]["text"] != text:
            raise ReadbackMismatch(f"memory: {sid}/{name} was rolled back to {to_version} and does not read back")
        return {"source": sid, "name": name, "version": version, "restores": to_version, "readback": True}

    # -- not governed: the run's workspace, and what Create restores: the restore point, and a conversation's owner

    def workspace(self, run_id: str) -> Path:
        path = self.dir.parent / "workspace" / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def restore_point(self, agent: str, task_id: str) -> dict | None:
        path = self.dir / "restore" / f"{agent}.{task_id}.json"
        return json.loads(path.read_text()) if path.exists() else None

    def set_restore_point(self, agent: str, task_id: str, value: dict | None):
        path = self.dir / "restore" / f"{agent}.{task_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if value is None:
            path.unlink(missing_ok=True)
        else:
            write_atomic(path, json.dumps(value, ensure_ascii=False, sort_keys=True))

    def owner(self, conversation: str) -> dict | None:
        """Who has CONVERSATION ("agent"), and while a task of it is under way: the task ("task_id"), the
        handoff that brought it there ("handoff", and "run", the run that made it), who had it before
        ("had"), how many hops it has made ("hops"), and how many handoffs of that task were on record
        then ("past"). None: nobody had it yet."""
        path = self.dir / "owners" / f"{conversation}.json"
        return json.loads(path.read_text()) if path.exists() else None

    def set_owner(self, conversation: str, value: dict):
        path = self.dir / "owners" / f"{conversation}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps(value, ensure_ascii=False, sort_keys=True))
        if self.owner(conversation) != json.loads(json.dumps(value)):
            raise ReadbackMismatch(f"memory: {conversation} was given to {value['agent']} and does not read back")


def as_text(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)


def as_value(text: str):
    """A definition as a value: its JSON if it is JSON, else the text."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def check(spec: dict) -> list:
    """What is wrong with memory.yaml, as a list of sentences. Empty: nothing."""
    if not isinstance(spec, dict) or set(spec) != {"sources"} or not isinstance(spec["sources"], list):
        return ["memory.yaml: holds one key, `sources`, a list"]
    errors, seen = [], set()
    for s in spec["sources"]:
        if not isinstance(s, dict):
            errors.append("memory.yaml: every source is a mapping")
            continue
        sid = s.get("id")
        if not sid or sid in seen:
            errors.append(f"memory: a source needs an id of its own (got {sid!r})")
        seen.add(sid)
        if s.get("form") not in FORMS:
            errors.append(f"memory source {sid!r}: form must be one of {', '.join(FORMS)}")
        if set(s) - {"id", "form", "items", "from"}:
            errors.append(f"memory source {sid!r}: unknown keys {sorted(set(s) - {'id', 'form', 'items', 'from'})}")
        if ("items" in s or "from" in s) and s.get("form") != "definitions":
            errors.append(f"memory source {sid!r}: only a definitions source starts with content")
        if "items" in s and "from" in s:
            errors.append(f"memory source {sid!r}: content comes from `items` or `from`, not both")
        if "from" in s and s["from"] != "agents":
            errors.append(f"memory source {sid!r}: `from` can only be `agents`")
        if "items" in s and not isinstance(s["items"], dict):
            errors.append(f"memory source {sid!r}: items are names and values")
    if sum(1 for s in spec["sources"] if isinstance(s, dict) and s.get("from") == "agents") > 1:
        errors.append("memory: one source holds the agents' prompts")
    if not any(isinstance(s, dict) and s.get("form") == "log" for s in spec["sources"]):
        errors.append("memory: no source of form `log`; a run's account for the human has nowhere to go")
    if not any(isinstance(s, dict) and s.get("form") == "state" for s in spec["sources"]):
        errors.append("memory: no source of form `state`; a run's result for the next run has nowhere to go")
    return errors


def build(spec: dict, state_dir, protected=(), overrides=None, prompts=None) -> Memory:
    return Memory(spec, Path(state_dir), protected, overrides, prompts)
