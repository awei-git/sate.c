"""Convert an engineering doc in the retired single-document form into a project package, or a
package in an earlier form of the index into the current one.

    python -m satec convert DOC.md --out DIR
    python -m satec convert OLD_PACKAGE_DIR --out DIR

An earlier package is copied to DIR and its index brought up to date (`upgrade`): `runtime.model`
and `runtime.effort` move into runtime/models.json, and `memory.keep_delivered` is added as null.
Every value stays the same. The old package is not changed.

The single Markdown doc (one file with Files, Criteria, Agents, Tools, Budget, Model, Human,
Out of bounds and Schedule sections) was the builder's input until the project package replaced
it (docs/builder.md §2). This reads such a doc exactly as the builder used to and writes the same
content as a package: the built project file is the same, byte for byte. Sections the builder
never read (Background, Notes) go to the package's notes.md. Nothing else reads the old form.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .build import BuildError, FILE_ROLES

CHECK_KINDS = {"outcome": "outcome", "process": "process", "real effects": "real_effects",
               "real_effects": "real_effects", "real-effects": "real_effects"}
SECTIONS = ("goal", "files", "criteria", "agents", "tools", "budget", "model", "human", "out of bounds", "schedule")
from .package import INDEX, MODELS_FILE, check_index, sha



# --- reading the doc ---------------------------------------------------------------------------


def _split(text: str, level: int):
    """[(heading, body)] for the headings of exactly `level` #'s; text before the first is ''.
    A heading inside a fenced block is the block's content, not a heading."""
    parts, head, body, fence = [], "", [], None
    mark = "#" * level + " "
    for line in text.splitlines():
        ticks = re.match(r"^(`{3,})", line)
        if ticks:                       # a fence closes only with a run of backticks as long as its own
            if fence is None:
                fence = ticks.group(1)
            elif line.strip() == fence:
                fence = None
        if fence is None and line.startswith(mark):
            parts.append((head, "\n".join(body)))
            head, body = line[len(mark):].strip(), []
        else:
            body.append(line)
    parts.append((head, "\n".join(body)))
    return parts


def _fences(body: str):
    """Fenced blocks. A block opened with four backticks closes with four, so it may hold a doc
    with fences of its own."""
    return [m.group(3) for m in re.finditer(r"^(`{3,})([^\n`]*)\n(.*?)^\1[ \t]*$", body, re.M | re.S)]


def _bullets(body: str):
    """Bullet items with their continuation lines joined."""
    items, cur = [], None
    for line in body.splitlines():
        m = re.match(r"^\s*[-*]\s+(.*)$", line)
        if m:
            cur = [m.group(1).strip()]
            items.append(cur)
        elif cur is not None and line.strip() and not re.match(r"^\s*[A-Z][\w-]*\s*:", line):
            cur.append(line.strip())
        else:
            cur = None
    return [" ".join(i) for i in items]


def _paragraph_after(body: str, label: str):
    """The text after `Label:` up to the next blank line or the next `Word:` line."""
    lines = body.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"^\s*{label}\s*:\s*(.*)$", line, re.I)
        if m:
            out = [m.group(1).strip()] if m.group(1).strip() else []
            for nxt in lines[i + 1:]:
                if not nxt.strip() or re.match(r"^\s*[A-Z][\w-]*\s*:", nxt) or nxt.startswith("```"):
                    break
                out.append(nxt.strip())
            return " ".join(out) or None
    return None


def _after_label(body: str, label: str):
    """The lines after a `Label:` line, up to the next `Word:` line or fence."""
    lines, out, on = body.splitlines(), [], False
    for line in lines:
        if re.match(rf"^\s*{label}\s*:\s*$", line, re.I):
            on = True
            continue
        if on and (re.match(r"^\s*[A-Z][\w-]*\s*:", line) or line.startswith("```")):
            break
        if on:
            out.append(line)
    return "\n".join(out)


def _prompt_block(body: str):
    """The fenced block that follows a `Prompt:` line."""
    m = re.search(r"^\s*Prompt\s*:\s*\n+```[^\n]*\n(.*?)^```\s*$", body, re.M | re.S | re.I)
    return m.group(1) if m else None


def _slug(text: str):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _section(head: str):
    h = head.lower().strip()
    return next((s for s in SECTIONS if h == s or h.startswith(s + " ") or h.startswith(s + ":")), None)


def _arg_value(text: str):
    text = text.strip().strip("`")
    if text.startswith("$"):
        return text
    try:
        return json.loads(text)
    except ValueError:
        return text


def read_doc(text: str) -> dict:
    """The doc as the builder understands it, plus `unread`: what it saw and did not use."""
    top = _split(text, 1)
    title = next((h for h, _ in top if h), None)
    if not title:
        raise BuildError("the doc has no level-1 title (`# name: what it is`); the title names the system")
    name = _slug(title.split(":")[0])
    body = "\n".join(b for h, b in top if h == title)
    doc = {"title": title, "name": name, "goal": None, "files": [], "criteria": [], "agents": [], "tools": [],
           "budget": {}, "model": {}, "owner": None, "out_of_bounds": [], "unread": [], "approval": None,
           "points": [], "every_s": None}
    for head, sec in _split(body, 2):
        if not head:
            continue
        kind = _section(head)
        if kind is None:
            doc["unread"].append(f"section \"{head}\" (not one the builder reads; kept as context only)")
        elif kind == "goal":
            doc["goal"] = " ".join(p.strip() for p in sec.strip().split("\n") if p.strip()) or None
        elif kind == "files":
            for fhead, fbody in _split(sec, 3):
                if not fhead:
                    continue
                m = re.match(r"^`?([^`\s(]+)`?\s*\(([^)]*)\)", fhead)
                role, _, owner = (m.group(2).partition(";") if m else ("", "", ""))
                role = role.strip().lower()
                blocks = _fences(fbody)
                if not m or role not in FILE_ROLES:
                    doc["unread"].append(f"file heading \"{fhead}\" (expected `name` (artifact | checks | probe | "
                                         "fixture | input | state | known-good | tool | tool-tests))")
                    continue
                if len(blocks) != 1:
                    doc["unread"].append(f"file {m.group(1)}: {len(blocks)} fenced blocks, expected one")
                    continue
                doc["files"].append({"name": m.group(1), "role": FILE_ROLES[role],
                                     "owner": owner.strip().strip("`") or None, "text": blocks[0]})
        elif kind == "criteria":
            for item in _bullets(sec):
                m = re.match(r"^(C\d+)\s*\(([^)]*)\)\s*:\s*(.+)$", item)
                if not m:
                    doc["unread"].append(f"criterion \"{item[:60]}\" (expected `C1 (outcome): statement`)")
                    continue
                kind_text, instrument = _criterion_parens(m.group(2))
                if kind_text not in CHECK_KINDS:
                    doc["unread"].append(f"criterion {m.group(1)}: check \"{kind_text}\" is not outcome, process "
                                         "or real effects")
                    continue
                doc["criteria"].append({"id": m.group(1), "check": CHECK_KINDS[kind_text],
                                        "instrument": instrument or None, "statement": m.group(3).strip()})
        elif kind == "agents":
            for ahead, abody in _split(sec, 3):
                if not ahead:
                    continue
                m = re.match(r"^`?([A-Za-z][\w-]*)`?\s*\(([^)]*)\)", ahead)
                if not m:
                    doc["unread"].append(f"agent heading \"{ahead}\" (expected `name (worker | evaluator)`)")
                    continue
                doc["agents"].append({"id": m.group(1), "role": m.group(2).strip().lower(),
                                      "system": _paragraph_after(abody, "System"),
                                      "prompt": _prompt_block(abody),
                                      "tools": [t.strip().strip("`") for t in
                                                (_paragraph_after(abody, "Tools") or "").split(",") if t.strip()]})
        elif kind == "tools":
            for thead, tbody in _split(sec, 3):
                if not thead:
                    if tbody.strip():
                        doc["unread"].append("text in Tools outside a `### name (observe | act)` heading")
                    continue
                m = re.match(r"^`?([A-Za-z][\w-]*)`?\s*\(([^)]*)\)", thead)
                if not m or m.group(2).strip().lower() not in ("observe", "act"):
                    doc["unread"].append(f"tool heading \"{thead}\" (expected `name (observe | act)`)")
                    continue
                args = {}
                for item in _bullets(_after_label(tbody, "Args")):
                    am = re.match(r"^`?([A-Za-z_]\w*)`?\s*:\s*(.+)$", item)
                    if am:
                        args[am.group(1)] = _arg_value(am.group(2))
                    else:
                        doc["unread"].append(f"tool {m.group(1)}: argument line \"{item[:60]}\"")
                doc["tools"].append({"name": m.group(1), "mode": m.group(2).strip().lower(),
                                     "function": (_paragraph_after(tbody, "Function") or "").strip("` ") or None,
                                     "contract": _paragraph_after(tbody, "Contract"),
                                     "readback": (_paragraph_after(tbody, "Read-back") or "").strip("` ") or None,
                                     "first": (_paragraph_after(tbody, "Runs") or "").strip("` ").lower() == "first",
                                     "args": args})
        elif kind == "budget":
            for item in _bullets(sec):
                got = _budget_item(item)
                if got is None:
                    doc["unread"].append(f"budget line \"{item[:60]}\" (no label the builder knows)")
                else:
                    doc["budget"][got[0]] = got[1]
        elif kind == "model":
            for item in _bullets(sec):
                m = re.match(r"^(model|effort)\s*:\s*`?([^`\s]+)`?", item, re.I)
                if m:
                    doc["model"][m.group(1).lower()] = m.group(2)
                else:
                    doc["unread"].append(f"model line \"{item[:60]}\" (the builder reads Model: and Effort:)")
        elif kind == "human":
            for item in _bullets(sec):
                m = re.match(r"^owner\s*:\s*`?([A-Za-z][\w-]*)`?", item, re.I)
                a = re.match(r"^criteria approved by\s*:\s*(.+)$", item, re.I)
                j = re.match(r"^judgment point\s*:\s*`?([A-Za-z][\w-]*)`?\s+before\s+`?([A-Za-z][\w-]*)`?(.*)$",
                             item, re.I)
                if m:
                    doc["owner"] = m.group(1)
                elif a:
                    doc["approval"] = a.group(1).strip()
                elif j:
                    rest = j.group(3)
                    wait = re.search(r"waits?\s+(\d+(?:\.\d+)?)\s*s", rest, re.I)
                    then = re.search(r"on timeout\s+(freeze|skip)", rest, re.I)
                    when = re.search(r"only when\s+`?([A-Za-z][\w-]*)\.([A-Za-z_]\w*)`?\s+is\s+(true|false)",
                                     rest, re.I)
                    doc["points"].append({"name": j.group(1), "before": j.group(2),
                                          "timeout_s": float(wait.group(1)) if wait else None,
                                          "on_timeout": then.group(1).lower() if then else None,
                                          "when": ({"tool": when.group(1), "field": when.group(2),
                                                    "is": when.group(3).lower() == "true"} if when else None)})
                else:
                    doc["unread"].append(f"human line \"{item[:60]}\" (the builder reads Owner:, "
                                         "Criteria approved by: and Judgment point:)")
        elif kind == "out of bounds":
            doc["out_of_bounds"] += _bullets(sec)
        elif kind == "schedule":
            for item in _bullets(sec):
                m = re.match(r"^every\s*:\s*(\d+(?:\.\d+)?)\s*(s|seconds?|min|minutes?|h|hours?|d|days?)\b",
                             item, re.I)
                if m:
                    unit = {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)[0].lower()]
                    doc["every_s"] = float(m.group(1)) * unit
                else:
                    doc["unread"].append(f"schedule line \"{item[:60]}\" (the builder reads Every: N s|min|h|d)")
    return doc


def _criterion_parens(inside: str):
    parts = [p.strip() for p in re.split(r"[;,]", inside, maxsplit=1)]
    return parts[0].lower(), (parts[1].strip("` ") if len(parts) > 1 else None)


BUDGET_LABELS = (
    (r"model call.*(timeout|time)|timeout.*model", "model_call_s"),
    (r"model calls?", "model_calls"),
    (r"tool calls?", "tool_calls"),
    (r"attempts?|rounds?|revisions?", "attempts"),
    (r"(tool|check|probe).*(timeout|time)|timeout", "tool_s"),
)


def _budget_item(item: str):
    m = re.match(r"^([^:]+):\s*(\d+(?:\.\d+)?)\s*([A-Za-z]*)", item)
    if not m:
        return None
    label, number = m.group(1).strip().lower(), float(m.group(2))
    for pattern, key in BUDGET_LABELS:
        if re.search(pattern, label):
            return key, int(number) if number.is_integer() else number
    return None


# --- writing the package ----------------------------------------------------------------------------

SUPPLIED = {"input": "owner", "state": "system", "fixture": "package", "artifact": "package"}
SCOPES = {"attempts": ("attempts", "attempts in one run", "attempts"),
          "model_calls": ("attempts", "model calls in one run", "calls"),
          "tool_s": ("time", "one check or probe run", "s"),
          "model_call_s": ("time", "one model call", "s"),
          "tool_calls": ("attempts", "tool calls in one agent step", "calls")}


def _notes(text: str) -> str | None:
    """The doc's title and the sections the builder never read, as plain Markdown."""
    top = _split(text, 1)
    title = next((h for h, _ in top if h), "")
    body = "\n".join(b for h, b in top if h == title)
    kept = [f"## {head}\n{sec.rstrip()}\n" for head, sec in _split(body, 2) if head and _section(head) is None]
    return (f"# {title}\n\n" + "\n".join(kept)) if title else None


def convert(text: str, out) -> dict:
    """Write the doc TEXT as a package into OUT (emptied first). Returns {"name", "files", "lost"}:
    `lost` is what the doc held that the builder did not read either (malformed lines), so it is
    not carried over."""
    import shutil
    doc = read_doc(text)
    out = Path(out)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    written = []

    def put(rel, content):
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        written.append(rel)
        return {"file": rel, "sha256": sha(content)}

    def ref(f, folder):
        return {"id": f["name"], **put(f"{folder}/{f['name']}", f["text"])}

    workers = [a["id"] for a in doc["agents"] if a["role"] == "worker"]
    by_role = {r: [f for f in doc["files"] if f["role"] == r] for r in set(FILE_ROLES.values())}
    sources = []
    for f in doc["files"]:
        if f["role"] in SUPPLIED:
            owner = f["owner"] or (workers[0] if f["role"] == "artifact" and len(workers) == 1 else None)
            sources.append({**ref(f, "memory"), "supplied_by": SUPPLIED[f["role"]],
                            "writers": [owner] if f["role"] == "artifact" and owner else []})
    agents = []
    for a in doc["agents"]:
        b = {"id": a["id"],
             "system_prompt": put(f"prompts/{a['id']}.system.md", a["system"] + "\n") if a["system"] else None,
             "prompt": put(f"prompts/{a['id']}.md", a["prompt"]) if a["prompt"] is not None else None}
        agents.append({"id": a["id"], "role": a["role"], "tools": a["tools"],
                       "binding": put(f"agents/{a['id']}.json", json.dumps(b, indent=2, ensure_ascii=False) + "\n")})
    notes = _notes(text)
    index = {
        "sate_c": 1, "kind": "package", "name": doc["name"],
        "input": {
            "goal": doc["goal"] or "",
            "criteria": [{"id": c["id"], "check": c["check"], "statement": c["statement"],
                          "test": {"ref": c["instrument"]}} for c in doc["criteria"]],
            "scope": {"out_of_bounds": [{"value": v} for v in doc["out_of_bounds"]]},
            "budget": {"lines": [{"dimension": SCOPES[k][0], "scope": SCOPES[k][1], "hard_cap": v, "unit": SCOPES[k][2]}
                                 for k, v in doc["budget"].items()]},
            "notes": put("notes.md", notes) if notes else None},
        "agents": agents,
        "interactions": {},
        "human": {"authorities": [{"id": doc["owner"]}] if doc["owner"] else [],
                  "criteria_approved_by": doc["approval"],
                  "gates": [{"id": j["name"], "before": j["before"], "timeout_s": j["timeout_s"],
                             "on_timeout": j["on_timeout"], "only_when": j["when"]} for j in doc["points"]]},
        "tooluse": {"whitelist": [{"tool": t["name"], "mode": t["mode"], "contract": t["contract"],
                                   "entrypoint": {"ref": t["function"]}, "readback": {"ref": t["readback"]},
                                   "runs": "first" if t["first"] else None, "args": t["args"]} for t in doc["tools"]],
                    "files": [ref(f, "tools") for f in by_role["tool"]], "systems": []},
        "runtime": {"models": put(MODELS_FILE, json.dumps(
                        {"default": {"model": doc["model"].get("model"), "effort": doc["model"].get("effort")},
                         "agents": {}}, indent=2) + "\n") if doc["model"] else None,
                    "scheduler": [{"schedule": f"every {doc['every_s']:g} s"}] if doc["every_s"] else []},
        "memory": {"sources": sources, "keep_delivered": None},
        "trust": {"checks": [ref(f, "trust") for f in by_role["checks"]],
                  "probe": [ref(f, "trust") for f in by_role["probe"]],
                  "known_good": [ref(f, "trust/known-good") for f in by_role["known-good"]],
                  "tool_tests": [ref(f, "trust") for f in by_role["tool-tests"]]},
    }
    problems = check_index(index)
    if problems:
        raise BuildError("the converted index does not check: " + "; ".join(problems))
    put(INDEX, json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    lost = [u for u in doc["unread"] if not u.startswith("section ")]
    return {"name": doc["name"], "files": written, "lost": lost}


def upgrade(old, out) -> list:
    """Copy the package OLD to OUT and bring its index to the current form. Returns what changed,
    one line each; [] when it was current."""
    import shutil
    from .package import files_of, refresh
    old, out = Path(old), Path(out)
    if out.exists():
        raise BuildError(f"{out} exists; give a new directory")
    out.mkdir(parents=True)
    for rel in files_of(old):
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old / rel, out / rel)
    index = json.loads((out / INDEX).read_text())
    done = []
    rt = index.get("runtime") or {}
    if "model" in rt or "effort" in rt:
        model, effort = rt.pop("model", None), rt.pop("effort", None)
        sched = rt.pop("scheduler", [])
        if model or effort:
            put = out / MODELS_FILE
            put.parent.mkdir(parents=True, exist_ok=True)
            put.write_text(json.dumps({"default": {"model": model, "effort": effort}, "agents": {}}, indent=2) + "\n")
            rt["models"] = {"file": MODELS_FILE, "sha256": ""}
            done.append(f"runtime.model {model!r} and runtime.effort {effort!r} moved to {MODELS_FILE} (default)")
        else:
            rt["models"] = None
            done.append("runtime.model and runtime.effort were null: runtime.models is null")
        rt["scheduler"] = sched
        index["runtime"] = rt
    mem = index.get("memory") or {}
    if "keep_delivered" not in mem:
        mem["keep_delivered"] = None
        index["memory"] = mem
        done.append("memory.keep_delivered added as null (30 delivered runs kept)")
    tu = index.get("tooluse") or {}
    if "systems" not in tu:
        tu["systems"] = []
        index["tooluse"] = tu
        done.append("tooluse.systems added as none (the package calls no other system)")
    (out / INDEX).write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    refresh(out)
    problems = check_index(index)
    if problems:
        raise BuildError("the upgraded index does not check: " + "; ".join(problems))
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m satec convert", description=__doc__.split("\n\n")[0])
    ap.add_argument("doc", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.doc.is_dir():
        try:
            done = upgrade(a.doc, a.out)
        except BuildError as exc:
            print(f"not converted: {exc}")
            return 2
        print(f"{a.out}: the package of {a.doc}, in the current form")
        for line in done or ["it was already current"]:
            print(f"  {line}")
        return 0
    try:
        got = convert(a.doc.read_text(), a.out)
    except BuildError as exc:
        print(f"not converted: {exc}")
        return 2
    print(f"{got['name']}: {len(got['files'])} files in {a.out}")
    for u in got["lost"]:
        print(f"  not carried over (the builder did not read it either): {u}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
