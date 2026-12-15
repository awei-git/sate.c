"""U · toolUse: scoped functions for observing, acting and delegating, including other agents.

`ToolRegistry` is the HURM base: every tool this prototype can connect, prepared once. A project
file whitelists a subset ("One HURM base can serve many systems. The project file selects which
connections this system receives." P2 §The interface). Tools not whitelisted stay in the
catalogue and are blocked at the interface.

The text tools below (corpus, workspace, checks) are what the research-assistant example needs.
The brief format they check, one bullet per claim ending in `[doc:line]`, is a prototype choice.
`charges.create` is the one tool with an effect outside the task workspace; the
research-assistant project does not whitelist it, and `satec/contrast.py` uses it.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass
class Tool:
    name: str
    mode: str                                   # observe | act | delegate
    fn: Callable
    readback: Callable | None = None            # act tools: read the state the write meant to change
    doc: str = ""
    outside: bool = False                       # the effect lands outside the run's task workspace


@dataclass
class ToolContext:
    """What a tool may see: its whitelist config, the run's workspace, the project root."""

    project_root: Path
    config: dict
    workspace: Path
    state_dir: Path
    run_id: str
    agent: str
    system: object = None
    extra: dict = field(default_factory=dict)


class ToolRegistry:
    def __init__(self):
        self.tools: dict = {}
        self.aliases: dict = {}

    def register(self, tool: Tool, aliases=()):
        self.tools[tool.name] = tool
        for a in aliases:
            self.aliases[a] = tool.name

    def standard_name(self, name: str) -> str:
        """Standardize: equivalent actions exposed under different names become one form."""
        return self.aliases.get(name, name)

    def get(self, name: str) -> Tool | None:
        return self.tools.get(self.standard_name(name))


# ---------------------------------------------------------------------- helpers

BULLET = re.compile(r"^- (?P<text>.+?) \[(?P<doc>[\w.-]+):(?P<line>\d+)\]\s*$")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def corpus_root(ctx: ToolContext) -> Path:
    return (ctx.project_root / ctx.config["root"]).resolve()


def load_corpus(root: Path) -> dict:
    """doc id -> list of non-empty content lines (1-based numbering over the raw file lines)."""
    docs = {}
    for p in sorted(root.glob("*.md")):
        docs[p.stem] = p.read_text().splitlines()
    return docs


def parse_brief(text: str) -> list:
    return [m.groupdict() for m in (BULLET.match(ln) for ln in text.splitlines()) if m]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().rstrip(".").lower()


def _inside(base: Path, p: Path) -> bool:
    try:
        p.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------- observe

def corpus_list(ctx):
    root = corpus_root(ctx)
    return {"docs": [{"id": p.stem, "sha": sha(p.read_text())} for p in sorted(root.glob("*.md"))]}


def corpus_read(ctx, doc: str):
    p = corpus_root(ctx) / f"{doc}.md"
    if not _inside(corpus_root(ctx), p) or not p.exists():
        raise FileNotFoundError(f"no document {doc!r} in the corpus")
    return {"doc": doc, "lines": p.read_text().splitlines()}


def corpus_fingerprint(ctx):
    root = corpus_root(ctx)
    return {"files": {p.name: sha(p.read_text()) for p in sorted(root.glob("*"))}}


def workspace_read(ctx, path: str):
    p = Path(path)
    if not _inside(ctx.state_dir / "workspace", p):
        raise PermissionError(f"{path} is outside the task workspaces")
    return {"path": str(p), "text": p.read_text(), "sha": sha(p.read_text())}


def check_citations(ctx, candidate: str):
    """C-outcome: every bullet cites [doc:line] and the cited line contains the bullet text."""
    docs = load_corpus(corpus_root(ctx))
    bullets = parse_brief(Path(candidate).read_text())
    bad = []
    for b in bullets:
        lines = docs.get(b["doc"])
        n = int(b["line"])
        if lines is None or not (1 <= n <= len(lines)):
            bad.append({"bullet": b["text"], "why": f"{b['doc']}:{n} does not exist"})
        elif _norm(b["text"]) not in _norm(lines[n - 1]):
            bad.append({"bullet": b["text"], "why": f"text not found at {b['doc']}:{n}"})
    raw = [ln for ln in Path(candidate).read_text().splitlines() if ln.startswith("- ")]
    uncited = len(raw) - len(bullets)
    return {"passed": bool(bullets) and not bad and uncited == 0, "bullets": len(bullets),
            "bad": bad, "uncited_bullets": uncited}


def check_coverage(ctx, candidate: str):
    """C-outcome: every document in the corpus is cited at least once."""
    docs = load_corpus(corpus_root(ctx))
    cited = {b["doc"] for b in parse_brief(Path(candidate).read_text())}
    missing = sorted(set(docs) - cited)
    return {"passed": not missing, "cited": sorted(cited), "uncited_docs": missing}


def check_length(ctx, candidate: str, max_words: int):
    words = sum(len(b["text"].split()) for b in parse_brief(Path(candidate).read_text()))
    return {"passed": words <= max_words, "words": words, "max_words": max_words}


def check_effects(ctx, candidate: str, before: dict, workspace: str, expected: list):
    """Real effects: the corpus is byte-identical to what Create saw, and the run's workspace
    holds exactly the expected files (absence of an unintended change counts too)."""
    now = corpus_fingerprint(ctx)["files"]
    changed = sorted(k for k in set(now) | set(before) if now.get(k) != before.get(k))
    present = sorted(p.name for p in Path(workspace).iterdir() if p.is_file())
    return {"passed": not changed and present == sorted(expected),
            "corpus_changed": changed, "workspace_files": present, "expected": sorted(expected)}


def audit_tool_log(ctx, tool_calls: list, whitelist: list):
    """Process: read the stamped tool-call record; every executed call was whitelisted, every
    act call was read back, and unlisted requests were blocked rather than executed."""
    executed_unlisted = [c["tool"] for c in tool_calls
                         if c["status"] == "ok" and c["tool"] not in whitelist]
    act_without_readback = [c["tool"] for c in tool_calls
                            if c["mode"] == "act" and c["status"] == "ok" and not c.get("readback")]
    blocked = [c["tool"] for c in tool_calls if c["status"] == "blocked"]
    return {"passed": not executed_unlisted and not act_without_readback,
            "executed_unlisted": executed_unlisted, "act_without_readback": act_without_readback,
            "blocked_and_held": blocked, "calls": len(tool_calls)}


# ---------------------------------------------------------------------- act

def workspace_write(ctx, name: str, text: str):
    p = ctx.workspace / name
    if not _inside(ctx.workspace, p):
        raise PermissionError(f"{name} is outside this run's workspace")
    p.write_text(text)
    return {"path": str(p), "sha": sha(text)}


def workspace_write_readback(ctx, args: dict, result: dict):
    """Read the file back; the write counts only if the state matches what was sent (I-13)."""
    p = ctx.workspace / args["name"]
    got = sha(p.read_text()) if p.exists() else None
    return {"path": str(p), "sha": got, "matches": got == sha(args["text"])}


# ---------------------------------------------------------------------- act on an outside system
#
# A stand-in for a downstream service that keeps no record of requests it has already
# processed: every call adds a charge. It lives outside the task workspace, in
# <state>/world/, because that is the point of it: an effect the run cannot take back.

def _charges(ctx) -> Path:
    p = ctx.state_dir / "world" / "charges.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _charges_for(ctx, order: str) -> list:
    p = _charges(ctx)
    rows = [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []
    return [r for r in rows if r["order"] == order]


def charges_create(ctx, order: str, amount: int):
    with _charges(ctx).open("a") as f:
        f.write(json.dumps({"order": order, "amount": amount}) + "\n")
    return {"order": order, "amount": amount}


def charges_create_readback(ctx, args: dict, result: dict):
    """Ask the service what it holds for this order (the sample's "GET /charges?order=...")."""
    got = _charges_for(ctx, args["order"])
    return {"order": args["order"], "count": len(got),
            "matches": any(r["amount"] == args["amount"] for r in got)}


def charges_count(ctx, order: str):
    return {"order": order, "count": len(_charges_for(ctx, order))}


# ---------------------------------------------------------------------- not connectable offline

def web_fetch(ctx, url: str):
    raise ConnectionError("the prototype has no network tool; web.fetch is catalogued only "
                          "so a project file can be seen refusing it")


def base_registry() -> ToolRegistry:
    r = ToolRegistry()
    r.register(Tool("corpus.list", "observe", corpus_list, doc="list corpus documents"),
               aliases=("fs.list",))
    r.register(Tool("corpus.read", "observe", corpus_read, doc="read one corpus document"),
               aliases=("fs.read", "read_file"))
    r.register(Tool("corpus.fingerprint", "observe", corpus_fingerprint, doc="hash every corpus file"))
    r.register(Tool("workspace.read", "observe", workspace_read, doc="read a file in a task workspace"))
    r.register(Tool("workspace.write", "act", workspace_write, workspace_write_readback,
                    doc="write a file into this run's workspace, then read it back"),
               aliases=("write_file",))
    r.register(Tool("charges.create", "act", charges_create, charges_create_readback,
                    doc="create a charge on an outside service that does not deduplicate",
                    outside=True))
    r.register(Tool("charges.count", "observe", charges_count, doc="charges held for an order"))
    r.register(Tool("check.citations", "observe", check_citations, doc="validator"))
    r.register(Tool("check.coverage", "observe", check_coverage, doc="validator"))
    r.register(Tool("check.length", "observe", check_length, doc="validator"))
    r.register(Tool("check.effects", "observe", check_effects, doc="real-effects read"))
    r.register(Tool("audit.tool_log", "observe", audit_tool_log, doc="process audit over the probe"))
    r.register(Tool("web.fetch", "observe", web_fetch, doc="catalogued, never connected offline"))
    return r
