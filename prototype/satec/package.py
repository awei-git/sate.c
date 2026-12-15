"""The project package: the one source of a built system (docs/builder.md §2).

A package is one directory. Its index, `project.json`, is JSON with a fixed set of keys in the
framework's eight parts (Input, Agents, C, Human, toolUse, Runtime, Memory, Trust); every other
file it holds is referenced from the index by path and sha256: the agent bindings (JSON, one per
agent), the prompt texts, the data files, the checks and tools. `check_index` checks the index's
keys and types with no reading of prose; `read_package` checks every reference (inside the
package, present, its sha256) and gives the builder what it builds from. `satec build` completes
the package to the full project file of the framework's template.

A package travels as text in the transport form, one fence per file (`pack`, `unpack`): the
architect replies with it and the Evolver proposes in it. The Markdown there is only a container.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

INDEX = "project.json"
ROLES = ("worker", "evaluator", "orchestrator", "evolver")
CHECKS = ("outcome", "process", "real_effects")
SUPPLIED = ("package", "owner", "system")
# the models a package may assign, and the efforts the `claude` command line takes
MODELS = ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MODELS_FILE = "runtime/models.json"
# the Budget lines an author sets, by scope: (dimension, the builder's name for the value)
BUDGET = {"attempts in one run": ("attempts", "attempts"),
          "model calls in one run": ("attempts", "model_calls"),
          "one check or probe run": ("time", "tool_s"),
          "one model call": ("time", "model_call_s"),
          "tool calls in one agent step": ("attempts", "tool_calls"),
          "money in one run": ("money", "money_usd")}

# --- the index's keys and types -----------------------------------------------------------------
# A type is: str, int, float (a number), bool, dict (any object), a tuple of allowed literal values,
# a schema dict (exactly these keys), a one-item list (a list of that), or ("null", type).

NUM = (int, float)
REF = {"file": str, "sha256": str}
FILE = {"id": str, "file": str, "sha256": str}
SCHEMA = {
    "sate_c": int, "kind": ("package",), "name": str,
    "input": {
        "goal": str,
        "criteria": [{"id": str, "check": CHECKS, "statement": str, "test": {"ref": ("null", str)}}],
        "scope": {"out_of_bounds": [{"value": str}]},
        "budget": {"lines": [{"dimension": ("attempts", "time", "money"), "scope": tuple(BUDGET), "hard_cap": NUM,
                              "unit": str}]},
        "notes": ("null", REF)},
    "agents": [{"id": str, "role": ROLES, "tools": [str], "binding": REF}],
    "interactions": {},
    "human": {"authorities": [{"id": str}], "criteria_approved_by": ("null", str),
              "gates": [{"id": str, "before": str, "timeout_s": ("null", NUM), "on_timeout": ("null", ("freeze", "skip")),
                         "only_when": ("null", {"tool": str, "field": str, "is": bool})}]},
    "tooluse": {"whitelist": [{"tool": str, "mode": ("observe", "act", "delegate"), "contract": ("null", str),
                               "entrypoint": {"ref": ("null", str)}, "readback": {"ref": ("null", str)},
                               "runs": ("null", ("first",)), "args": dict}],
                "files": [FILE],
                # the systems this one calls as tools (toolUse, recursion): each a whole package in
                # systems/NAME/, its index pinned by sha256; GRANT, Budget lines of this system for
                # the call, so the called system runs within the smaller of its own lines and these
                "systems": [{"name": str, "index": REF, "grant": [{"dimension": ("attempts", "time"),
                                                                   "scope": tuple(BUDGET), "hard_cap": NUM,
                                                                   "unit": str}]}]},
    "runtime": {"models": ("null", REF), "scheduler": [{"schedule": str}]},
    "memory": {"sources": [{"id": str, "file": str, "sha256": str, "supplied_by": SUPPLIED, "writers": [str]}],
               "keep_delivered": ("null", int)},
    "trust": {"checks": [FILE], "probe": [FILE], "known_good": [FILE], "tool_tests": [FILE]},
}
BINDING = {"id": str, "system_prompt": ("null", REF), "prompt": ("null", REF)}
CHOICE = {"model": ("null", MODELS), "effort": ("null", EFFORTS)}
# a directory given at run time (`"directory": "$checkout"`): read by an agent run, never hashed or restored
DIRECTORY = {"id": str, "directory": str}


def check_models(models, agents, where=MODELS_FILE) -> list:
    """What is wrong with a model assignment: {"default": {model, effort}, "agents": {AGENT: {model,
    effort}}}. Each agent it names is one of AGENTS; one it does not name takes the default."""
    out = []
    _check(models, {"default": CHOICE, "agents": dict}, where, out)
    if out:
        return out
    for aid, choice in models["agents"].items():
        if aid not in agents:
            out.append(f"{where}: agents.{aid} is not an agent of the package ({', '.join(agents)})")
        else:                     # "kind": "cli" makes the agent one agent run (docs/builder.md §2)
            _check({k: v for k, v in choice.items() if k != "kind"} if isinstance(choice, dict) else choice,
                   CHOICE, f"{where}: agents.{aid}", out)
            if isinstance(choice, dict) and choice.get("kind", "cli") != "cli":
                out.append(f"{where}: agents.{aid}.kind: {json.dumps(choice['kind'])} is not \"cli\"")
    return out


def assignment(models) -> dict:
    """The default and each named agent's model and effort, with None for what the file leaves out."""
    if not models:
        return {"default": {"model": None, "effort": None}, "agents": {}}
    d = models["default"]
    return {"default": dict(d), "agents": {a: {"model": c["model"] or d["model"], "effort": c["effort"] or d["effort"],
                                               **({"kind": c["kind"]} if "kind" in c else {})}
                                           for a, c in models["agents"].items()}}


def _directories(index) -> tuple[list, list]:
    """The memory entries that are a directory given at run time, taken out of INDEX (its sources are
    then files only), and what is wrong with them."""
    sources = index.get("memory", {}).get("sources") if isinstance(index.get("memory"), dict) else None
    if not isinstance(sources, list):
        return [], []
    dirs = [x for x in sources if isinstance(x, dict) and "directory" in x]
    index["memory"]["sources"] = [x for x in sources if not (isinstance(x, dict) and "directory" in x)]
    out = []
    for d in dirs:
        _check(d, DIRECTORY, f"memory.sources (directory {d.get('id')})", out)
    return dirs, out


def _check(value, schema, where, out):
    if isinstance(schema, tuple) and schema and schema[0] == "null":
        if value is not None:
            _check(value, schema[1], where, out)
        return
    if isinstance(schema, tuple) and all(isinstance(s, str) for s in schema) and schema and schema != NUM:
        if value not in schema:
            out.append(f"{where}: {json.dumps(value)} is not one of {', '.join(schema)}")
        return
    if schema == NUM:
        if isinstance(value, bool) or not isinstance(value, NUM):
            out.append(f"{where}: expected a number, got {type(value).__name__}")
        return
    if isinstance(schema, dict):
        if not isinstance(value, dict):
            out.append(f"{where or 'the index'}: expected an object, got {type(value).__name__}")
            return
        missing, extra = [k for k in schema if k not in value], [k for k in value if k not in schema]
        label = where or "the index"
        if missing:
            out.append(f"{label}: missing key{'s' if len(missing) > 1 else ''} {', '.join(missing)}")
        if extra:
            out.append(f"{label}: unknown key{'s' if len(extra) > 1 else ''} {', '.join(extra)} (it has "
                       f"exactly the keys {', '.join(schema) or 'none'})")
        for k in schema:
            if k in value:
                _check(value[k], schema[k], f"{where}.{k}" if where else k, out)
        return
    if isinstance(schema, list):
        if not isinstance(value, list):
            out.append(f"{where}: expected a list, got {type(value).__name__}")
            return
        for i, v in enumerate(value):
            _check(v, schema[0], f"{where}[{i}]", out)
        return
    if schema is bool and not isinstance(value, bool):
        out.append(f"{where}: expected true or false, got {type(value).__name__}")
    elif schema in (int, str, dict) and (not isinstance(value, schema) or isinstance(value, bool)):
        out.append(f"{where}: expected {'a string' if schema is str else 'an integer' if schema is int else 'an object'}, "
                   f"got {type(value).__name__}")


# Keys added to the index after its first form. An index written before one was added is read
# with that key's default, and the build lists it as an assumption: a new key never makes an
# existing package refuse to build. Every key added from here on comes with a default here.
LATER_KEYS = {
    ("memory", "keep_delivered"): (None, "the index has no memory.keep_delivered (added later): read as null, "
                                         "the default number of delivered runs kept"),
    ("runtime", "models"): (None, "the index has no runtime.models (added later): read as null, the "
                                  "builder's default model for every agent"),
    ("tooluse", "systems"): ([], "the index has no tooluse.systems (added later): read as none, the "
                                 "package calls no other system"),
}
SYSTEMS_DIR = "systems"          # a called system's package: SYSTEMS_DIR/NAME/ inside the caller's


def with_defaults(index):
    """(INDEX with each later key it lacks set to its default, [(field, value, why)] taken, the model
    and effort of the earlier form or None). The earlier form named one model for every agent in
    runtime.model and runtime.effort; it is read as the default of runtime/models.json."""
    if not isinstance(index, dict):
        return index, [], None
    index = json.loads(json.dumps(index))
    taken, earlier = [], None
    rt = index.get("runtime")
    if isinstance(rt, dict) and ("model" in rt or "effort" in rt) and "models" not in rt:
        earlier = {"model": rt.pop("model", None), "effort": rt.pop("effort", None)}
        taken.append(("runtime.models", None, f"the index names runtime.model {earlier['model']!r} and "
                      f"runtime.effort {earlier['effort']!r} (its earlier form): read as the default model and "
                      "effort of every agent"))
        index["runtime"] = {"models": None, **rt}
    for (part, key), (value, why) in LATER_KEYS.items():
        if isinstance(index.get(part), dict) and key not in index[part]:
            index[part][key] = value
            if not (part == "runtime" and earlier is not None):
                taken.append((f"{part}.{key}", value, why))
    return index, taken, earlier


def check_index(index) -> list:
    """What is wrong with the index's keys and types: one line each; [] when it is right."""
    out = []
    _check(index, SCHEMA, "", out)
    part = (lambda k: index.get(k) if isinstance(index, dict) and isinstance(index.get(k), dict) else {})
    old = ["runtime." + k for k in ("model", "effort") if k in part("runtime")]
    old += ["memory without keep_delivered"] if part("memory") and "keep_delivered" not in part("memory") else []
    if old:
        out.append(", ".join(old) + ": the index's earlier form (the current form names each agent's model in "
                   "runtime/models.json and has memory.keep_delivered)")
    if not out and index["sate_c"] != 1:
        out.append("sate_c: this builder reads version 1")
    if not out and index["memory"]["keep_delivered"] is not None and index["memory"]["keep_delivered"] < 1:
        out.append("memory.keep_delivered: at least 1 (the delivered runs the owner can still correct)")
    if not out and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", index["name"]):
        out.append(f"name: {index['name']!r} is not lower-case words joined by hyphens")
    if not out:
        for i, line in enumerate(index["input"]["budget"]["lines"]):
            if BUDGET[line["scope"]][0] != line["dimension"]:
                out.append(f"input.budget.lines[{i}]: scope {line['scope']!r} is a line of dimension "
                           f"{BUDGET[line['scope']][0]}")
        names = [x["name"] for x in index["tooluse"]["systems"]]
        for i, x in enumerate(index["tooluse"]["systems"]):
            if x["index"]["file"] != f"{SYSTEMS_DIR}/{x['name']}/{INDEX}":
                out.append(f"tooluse.systems[{i}]: the package of {x['name']} is {SYSTEMS_DIR}/{x['name']}/, its "
                           f"index {SYSTEMS_DIR}/{x['name']}/{INDEX}")
            if names.count(x["name"]) > 1:
                out.append(f"tooluse.systems[{i}]: {x['name']} is named twice")
            own = {ln["scope"]: ln["hard_cap"] for ln in index["input"]["budget"]["lines"]}
            for j, line in enumerate(x["grant"]):
                if BUDGET[line["scope"]][0] != line["dimension"]:
                    out.append(f"tooluse.systems[{i}].grant[{j}]: scope {line['scope']!r} is a line of dimension "
                               f"{BUDGET[line['scope']][0]}")
                elif own.get(line["scope"]) is not None and line["hard_cap"] > own[line["scope"]]:
                    out.append(f"tooluse.systems[{i}].grant[{j}]: {line['hard_cap']:g} {line['unit']} for "
                               f"{line['scope']!r} is more than this system's own line ({own[line['scope']]:g}); a "
                               "grant is the most one call may take out of that line, never extra")
        for i, t in enumerate(index["tooluse"]["whitelist"]):
            ref = t["entrypoint"]["ref"] or ""
            if (t["mode"] == "delegate") != ref.startswith("system:"):
                out.append(f"tooluse.whitelist[{i}] ({t['tool']}): a delegate tool, and only one, has entrypoint.ref "
                           "system:NAME, NAME one of tooluse.systems")
            elif t["mode"] == "delegate" and ref[len("system:"):] not in names:
                out.append(f"tooluse.whitelist[{i}] ({t['tool']}): {ref[len('system:'):]} is not in tooluse.systems "
                           f"({', '.join(names) or 'none'})")
            elif t["mode"] == "delegate" and (t["readback"]["ref"] or t["runs"] or t["args"]):
                out.append(f"tooluse.whitelist[{i}] ({t['tool']}): a called system has no readback, runs or args; "
                           "its own checks are its read-back")
        called = [(t["entrypoint"]["ref"] or "")[len("system:"):] for t in index["tooluse"]["whitelist"]
                  if t["mode"] == "delegate"]
        out += [f"tooluse.systems: {n} has no delegate tool on the whitelist" for n in names if n not in called]
        out += [f"tooluse.whitelist: system:{n} is called by more than one tool" for n in set(called)
                if called.count(n) > 1]
        delegates = {t["tool"] for t in index["tooluse"]["whitelist"] if t["mode"] == "delegate"}
        observers = {t["tool"] for t in index["tooluse"]["whitelist"] if t["mode"] == "observe"}
        for i, s in enumerate(index["memory"]["sources"]):
            if set(s["writers"]) & delegates and len(s["writers"]) > 1:
                out.append(f"memory.sources[{i}] ({s['id']}): writers {', '.join(s['writers'])}: a file a called "
                           "system returns is written by its tool alone, not with an agent or another tool")
            elif set(s["writers"]) & observers and len(s["writers"]) > 1:
                out.append(f"memory.sources[{i}] ({s['id']}): writers {', '.join(s['writers'])}: a file built by code "
                           "is written by its tool alone, not with an agent or another tool")
            if s["writers"] and s["supplied_by"] != "package":
                out.append(f"memory.sources[{i}] ({s['id']}): only a file the package supplies is rewritten by a "
                           "worker; one the owner supplies each run, or the system keeps across runs, has no writers")
    return out


def sha(data) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def _refs(index) -> list:
    """Every file the index references: (where, ref)."""
    out = []
    if index["runtime"]["models"]:
        out.append(("runtime.models", index["runtime"]["models"]))
    if index["input"]["notes"]:
        out.append(("input.notes", index["input"]["notes"]))
    out += [(f"agents[{i}].binding", a["binding"]) for i, a in enumerate(index["agents"])]
    out += [(f"tooluse.files[{i}]", f) for i, f in enumerate(index["tooluse"]["files"])]
    out += [(f"tooluse.systems[{i}].index", x["index"]) for i, x in enumerate(index["tooluse"].get("systems") or [])]
    out += [(f"memory.sources[{i}]", f) for i, f in enumerate(index["memory"]["sources"])]
    for part in ("checks", "probe", "known_good", "tool_tests"):
        out += [(f"trust.{part}[{i}]", f) for i, f in enumerate(index["trust"][part])]
    return out


def _inside(root: Path, rel: str):
    """The file REL names in the package ROOT, or None when it would leave the package."""
    if not rel or rel.startswith("/") or "\\" in rel:
        return None
    path = (root / rel).resolve()
    return path if root.resolve() in path.parents else None


def _read(root: Path, ref: dict, where: str, problems: list):
    """A referenced file's text, checked: inside the package, present, its sha256."""
    path = _inside(root, ref["file"])
    if path is None:
        problems.append(f"{where}: {ref['file']} is outside the package (references do not leave it)")
        return None
    if not path.is_file():
        problems.append(f"{where}: {ref['file']} is not in the package")
        return None
    data = path.read_bytes()
    if sha(data) != ref["sha256"]:
        problems.append(f"{where}: {ref['file']} does not match its sha256 in the index")
        return None
    return data.decode()


def files_of(root) -> list:
    """The package's own files, as paths relative to it (not built/, caches or dotfiles)."""
    root = Path(root)
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and not any(part.startswith(".") or part in ("built", "__pycache__")
                                             for part in p.relative_to(root).parts))


def _tool_turns(doc):
    """The most model calls the tool calls of the package's agents (DOC, as read_package gives it)
    may add to one round (`tool_turns`)."""
    from .flow import tool_turns
    return sum(tool_turns(int(doc["budget"].get("tool_calls") or 0)) for a in doc["agents"] if a.get("tools"))


def read_package(root) -> tuple[dict | None, list]:
    """(what the builder builds from, problems). Problems are the index's keys and types first;
    with those right, every reference, every binding, and every file not referenced."""
    root = Path(root)
    try:
        index = json.loads((root / INDEX).read_text())
    except FileNotFoundError:
        return None, [f"the package has no {INDEX} (its index)"]
    except ValueError as exc:
        return None, [f"{INDEX} is not JSON: {exc}"]
    index, taken, earlier = with_defaults(index)
    dirs, problems = _directories(index) if isinstance(index, dict) else ([], [])
    problems += check_index(index)
    if problems:
        return None, problems
    text = {}
    for where, ref in _refs(index):
        got = _read(root, ref, where, problems)
        if got is not None:
            text[ref["file"]] = got
    bindings, prompts = {}, []
    for i, a in enumerate(index["agents"]):
        raw = text.get(a["binding"]["file"])
        if raw is None:
            continue
        try:
            b = json.loads(raw)
        except ValueError as exc:
            problems.append(f"agents[{i}].binding: {a['binding']['file']} is not JSON: {exc}")
            continue
        bad = []
        _check(b, BINDING, a["binding"]["file"], bad)
        if not bad and b["id"] != a["id"]:
            bad.append(f"{a['binding']['file']}: id {b['id']!r} is not the agent's id {a['id']!r}")
        problems += bad
        if bad:
            continue
        bindings[a["id"]] = b
        for key in ("system_prompt", "prompt"):
            if b[key]:
                prompts.append(b[key]["file"])
                got = _read(root, b[key], f"{a['binding']['file']}.{key}", problems)
                if got is not None:
                    text[b[key]["file"]] = got
    models = None
    if index["runtime"]["models"] and index["runtime"]["models"]["file"] in text:
        where = index["runtime"]["models"]["file"]
        try:
            models = json.loads(text[where])
        except ValueError as exc:
            problems.append(f"runtime.models: {where} is not JSON: {exc}")
        else:
            problems += check_models(models, [a["id"] for a in index["agents"]], where)
    systems = []
    for i, x in enumerate(index["tooluse"]["systems"]):
        if x["index"]["file"] not in text:
            continue
        child, bad = read_package(root / SYSTEMS_DIR / x["name"])
        problems += [f"tooluse.systems[{i}] ({x['name']}): {b}" for b in bad]
        if child is not None:
            systems.append({"name": x["name"], "content_sha256": content_sha(child), "goal": child["goal"],
                            "inputs": [f["name"] for f in child["files"] if f["role"] == "input"],
                            "outputs": [f["name"] for f in child["files"] if f["role"] == "artifact"],
                            "attempts": child["budget"].get("attempts") or 3, "agents": len(child["agents"]),
                            "tool_turns": _tool_turns(child),
                            "grant": {BUDGET[ln["scope"]][1]: ln["hard_cap"] for ln in x["grant"]},
                            "grant_lines": [dict(ln) for ln in x["grant"]]})
    named = {r["file"] for _, r in _refs(index)} | set(prompts) | {INDEX}
    theirs = tuple(f"{SYSTEMS_DIR}/{x['name']}/" for x in index["tooluse"]["systems"])   # each checked above
    loose = [f for f in files_of(root) if f not in named and not f.startswith(theirs)]
    if loose:
        problems.append("files the index does not reference: " + ", ".join(loose)
                        + " (every file of the package is referenced, with its sha256)")
    if problems:
        return None, problems
    doc = _doc(index, bindings, text, models)
    if earlier and not models:
        doc["model"] = {k: v for k, v in earlier.items() if v is not None}
    if taken:                     # only then: a current index reads to the same doc, and the same hash
        doc["defaults_taken"] = taken
    if systems:                   # likewise; a changed called system is a changed caller (its content sha)
        doc["systems"] = systems
    if dirs:
        doc["directories"] = [{"name": d["id"], "ref": d["directory"]} for d in dirs]
    return doc, []


def _doc(index, bindings, text, models=None) -> dict:
    """The package as the builder reads it (the same shape the builder has always built from)."""
    def body(ref):
        return text[ref["file"]] if ref else None
    files = []
    for s in index["memory"]["sources"]:
        role = {"owner": "input", "system": "state"}.get(s["supplied_by"]) or ("artifact" if s["writers"] else "fixture")
        files.append({"name": s["id"], "role": role, "owner": (s["writers"][0] if s["writers"] else None),
                      "text": body(s)})
    for part, role in (("checks", "checks"), ("probe", "probe"), ("known_good", "known-good"),
                       ("tool_tests", "tool-tests")):
        files += [{"name": f["id"], "role": role, "owner": None, "text": body(f)} for f in index["trust"][part]]
    files += [{"name": f["id"], "role": "tool", "owner": None, "text": body(f)} for f in index["tooluse"]["files"]]
    budget = {BUDGET[ln["scope"]][1]: ln["hard_cap"] for ln in index["input"]["budget"]["lines"]}
    given = assignment(models)
    model = {k: v for k, v in given["default"].items() if v is not None}
    every = None
    for s in index["runtime"]["scheduler"]:
        m = re.fullmatch(r"every (\d+(?:\.\d+)?) s", s["schedule"])
        every = float(m.group(1)) if m else every
    h = index["human"]
    return {
        "name": index["name"], "goal": index["input"]["goal"], "files": files,
        "criteria": [{"id": c["id"], "check": c["check"], "instrument": c["test"]["ref"], "statement": c["statement"]}
                     for c in index["input"]["criteria"]],
        "agents": [{"id": a["id"], "role": a["role"],
                    "system": (body(bindings[a["id"]]["system_prompt"]) or "").strip() or None,
                    "prompt": body(bindings[a["id"]]["prompt"]), "tools": list(a["tools"])}
                   for a in index["agents"]],
        "tools": [{"name": t["tool"], "mode": t["mode"], "function": t["entrypoint"]["ref"], "contract": t["contract"],
                   "readback": t["readback"]["ref"], "first": t["runs"] == "first", "args": dict(t["args"])}
                  for t in index["tooluse"]["whitelist"]],
        "budget": budget, "model": model, "models": given["agents"],
        "keep_delivered": index["memory"]["keep_delivered"], "owner": (h["authorities"][0]["id"] if h["authorities"] else None),
        "out_of_bounds": [o["value"] for o in index["input"]["scope"]["out_of_bounds"]],
        "approval": h["criteria_approved_by"],
        "points": [{"name": g["id"], "before": g["before"],
                    "timeout_s": float(g["timeout_s"]) if g["timeout_s"] is not None else None,
                    "on_timeout": g["on_timeout"], "when": dict(g["only_when"]) if g["only_when"] else None}
                   for g in h["gates"]],
        "every_s": every,
        "unread": [f"{index['input']['notes']['file']} (input.notes: kept for a human reader; the builder does not "
                   "read it)"] if index["input"]["notes"] else []}


def content_sha(doc: dict) -> str:
    """The sha256 of what the builder builds from: the same for the same content, whatever carried it.
    The builder reads the files by role, so they are compared by role, each role's in its own
    order; an artifact with no owner named belongs to the only worker, as the builder reads it."""
    workers = [a["id"] for a in doc["agents"] if a["role"] == "worker"]
    files = []
    for role in sorted({f["role"] for f in doc["files"]}):
        for f in doc["files"]:
            if f["role"] == role:
                owner = f["owner"] or (workers[0] if role == "artifact" and len(workers) == 1 else None)
                files.append({**f, "owner": owner})
    body = {k: v for k, v in doc.items() if k not in ("unread", "title")}
    return sha(json.dumps({**body, "files": files}, sort_keys=True, ensure_ascii=False))


def refresh(root, changed=None) -> dict:
    """Write each referenced file's sha256 into the index (and the bindings' prompt hashes into the
    bindings, then the bindings' hashes into the index). CHANGED: only these files, else all.
    Returns {file: sha256} of what changed."""
    root = Path(root)
    index = json.loads((root / INDEX).read_text())
    done = {}

    def fix(ref):                       # a file outside the package, or missing, is left to read_package
        ok = isinstance(ref, dict) and isinstance(ref.get("file"), str)
        path = _inside(root, ref["file"]) if ok else None
        if path is not None and path.is_file() and (changed is None or ref["file"] in changed):
            new = sha(path.read_bytes())
            if new != ref["sha256"]:
                ref["sha256"] = new
                done[ref["file"]] = new
    for a in index["agents"]:
        bpath = _inside(root, a["binding"]["file"])
        try:
            b = json.loads(bpath.read_text())
        except (AttributeError, OSError, ValueError):
            continue
        if not isinstance(b, dict):
            continue
        before = json.dumps(b)
        for key in ("system_prompt", "prompt"):
            fix(b.get(key))
        if json.dumps(b) != before:
            bpath.write_text(json.dumps(b, indent=2, ensure_ascii=False) + "\n")
            changed = None if changed is None else set(changed) | {a["binding"]["file"]}
    for x in index["tooluse"].get("systems") or []:          # a called system's own hashes first
        child = _inside(root, f"{SYSTEMS_DIR}/{x.get('name')}")
        if child is not None and (child / INDEX).is_file():
            prefix = f"{SYSTEMS_DIR}/{x['name']}/"
            mine = None if changed is None else {f[len(prefix):] for f in changed if f.startswith(prefix)}
            if mine is None or mine:
                done.update({prefix + f: v for f, v in refresh(child, mine).items()})
                changed = None if changed is None else set(changed) | {prefix + INDEX}
    for _, ref in _refs(index):
        fix(ref)
    (root / INDEX).write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    return done


# --- the transport form ----------------------------------------------------------------------------

FILE_LINE = re.compile(r"^File: (\S+)[ \t]*\n(`{3,})[^\n]*\n", re.M)     # a file's first two lines


def files_in(text: str) -> list:
    """The files of a transport text: [(PATH, FENCE, TEXT)]. A file ends at the last line that is its
    fence before the next `File:` line (or the end), so a fence inside it as long as its own does not
    end it early. Text left after that line, a file with no closing fence, or a path given twice
    raises ValueError: nothing is cut silently."""
    heads = list(FILE_LINE.finditer(text or ""))
    found = []
    for i, head in enumerate(heads):
        part = text[head.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        ends = list(re.finditer(r"^" + head.group(2) + r"[ \t]*$", part, re.M))
        if not ends:
            raise ValueError(f"{head.group(1)}: its fenced block is not closed")
        left = part[ends[-1].end():].strip()
        if left:
            raise ValueError(f"{head.group(1)}: text after its closing fence ({left[:60]!r}); a file's fence "
                             "must be longer than any fence inside it, and nothing stands between files")
        found.append((head.group(1), head.group(2), part[:ends[-1].start()]))
    names = [n for n, _, _ in found]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise ValueError("files given twice: " + ", ".join(twice))
    return found


def _fence(text: str) -> str:
    runs = [len(m.group(0)) for m in re.finditer(r"^`{3,}", text, re.M)]
    return "`" * max([3] + [n + 1 for n in runs])


def pack(root, hashes=True) -> str:
    """The package as text: for each file, a line `File: PATH` and the file in one fence (longer
    than any fence inside it). The index comes first. HASHES false: every sha256 in the index and
    the bindings is written as "", the way an author writes a package by hand (`refresh` fills them)."""
    root = Path(root)
    names = [INDEX] + [f for f in files_of(root) if f != INDEX]
    parts = []
    for name in names:
        text = (root / name).read_text()
        if not hashes and name.endswith(".json"):
            text = re.sub(r'("sha256": )"[0-9a-f]{64}"', r'\1""', text)
        if text and not text.endswith("\n"):     # an empty file stays empty: its fence lines meet
            text += "\n"
        fence = _fence(text)
        lang = {"json": "json", "py": "python", "md": "markdown"}.get(name.rsplit(".", 1)[-1], "")
        parts.append(f"File: {name}\n{fence}{lang}\n{text}{fence}\n")
    return "\n".join(parts)


def unpack(text: str, root) -> list:
    """Write the files of a transport text into ROOT (emptied first). Returns the paths written.
    A path outside ROOT, a path given twice, a file cut short (files_in), or text with no file
    raises ValueError."""
    root = Path(root)
    found = files_in(text)
    if not found:
        raise ValueError("no file in the reply: each file is a line `File: PATH` followed by one fenced block")
    names = [n for n, _, _ in found]
    if root.exists():
        import shutil
        shutil.rmtree(root)
    root.mkdir(parents=True)
    for name, _, body in found:
        path = _inside(root, name)
        if path is None:
            raise ValueError(f"{name}: a path outside the package")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    return names


# Memory, as the owner reads it at the judgment point criteria (issue 58, step 3).

_CJK = re.compile(r"[㐀-鿿]")

_PLAIN = {
    "en": {
        "owner": "{id}: you supply it for each run, in the working directory. Nothing changes it during a run. "
                 "The system holds a starting copy ({size}), used only when you supply none.",
        "fixed": "{id}: fixed in the system, as the architect wrote it ({size}). Every run reads this copy, not "
                 "one of yours, and nothing changes it during a run. It changes only through a change you approve.",
        "artifact": "{id}: what the system produces. {writer} rewrites it in each run, starting from the copy "
                    "the system holds ({size}).",
        "system": "{id}: kept by the system from one run to the next. The first run starts from the copy the "
                  "system holds ({size}); after that only {tools} change it.",
        "no_tool": "no tool of the system",
        "size": lambda lines, size: f"{lines} lines" if lines > 1 else f"{size} bytes",
    },
    "zh": {
        "owner": "{id}：每次运行由你提供，放在工作目录里。运行中谁也不改它。系统里只有一份起始样本（{size}），你没提供时才用。",
        "fixed": "{id}：固定在系统里，内容是架构师写的（{size}）。每次运行读的都是这一份，不是你手里的那份。运行中谁也不改它，"
                 "只有经你批准的改动才能改。",
        "artifact": "{id}：系统的产出。每次运行由 {writer} 重写，从系统里那份（{size}）开始。",
        "system": "{id}：系统在两次运行之间保存的记录。第一次运行从系统里那份（{size}）开始，之后只有 {tools} 会改它。",
        "no_tool": "没有任何工具",
        "size": lambda lines, size: f"{lines} 行" if lines > 1 else f"{size} 字节",
    },
}


def data_files(root, idea=""):
    """Each data file of the package in one plain sentence for the owner: who supplies it and who
    may change it (docs/builder.md §2, the table of supplied_by). Deterministic: the same package
    gives the same sentences; Chinese when the owner's idea is written in Chinese."""
    root = Path(root)
    index = json.loads((root / INDEX).read_text())
    words = _PLAIN["zh" if _CJK.search(idea or "") else "en"]
    acts = [t["tool"] for t in index["tooluse"]["whitelist"] if t["mode"] == "act"]
    out = []
    for s in [x for x in index["memory"]["sources"] if "directory" not in x]:
        path = _inside(root, s["file"])
        data = path.read_bytes() if path and path.is_file() else b""
        size = words["size"](data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0), len(data))
        kind = s["supplied_by"] if s["supplied_by"] != "package" else ("artifact" if s["writers"] else "fixed")
        out.append(words[kind].format(id=s["id"], size=size, writer=", ".join(s["writers"]),
                                      tools=", ".join(acts) or words["no_tool"]))
    return out


# Agents and Budget, as the owner reads them at the judgment point criteria: what each agent is
# for, which model it calls at which effort (runtime/models.json), and the caps the run is held to.

_ROLE = {"en": {"worker": "worker", "evaluator": "evaluator", "orchestrator": "orchestrator", "evolver": "evolver"},
         "zh": {"worker": "执行者", "evaluator": "评审者", "orchestrator": "编排者", "evolver": "演化者"}}
_SCOPE_ZH = {"attempts in one run": "一次运行的尝试轮数", "model calls in one run": "一次运行的模型调用",
             "one check or probe run": "一次检查或探针运行", "one model call": "一次模型调用",
             "tool calls in one agent step": "一个 agent 步骤里的工具调用"}
_UNIT_ZH = {"attempts": "轮", "calls": "次", "s": "秒", "USD": "美元"}


def agents_and_budget(root, clients, idea="") -> dict:
    """{"agents": one sentence per agent, "budget": one sentence per Budget line, "systems": one sentence
    per system it calls, with what it is granted}. CLIENTS: each
    agent's (model, effort) as the built project file has them. Chinese when the idea is."""
    index = json.loads((Path(root) / INDEX).read_text())
    zh = bool(_CJK.search(idea or ""))
    lang = "zh" if zh else "en"
    agents = []
    for a in index["agents"]:
        model, effort = clients.get(a["id"], (None, None))
        tools = ", ".join(a["tools"])
        if zh:
            agents.append(f"{a['id']}（{_ROLE[lang][a['role']]}）：{model or '未指定模型'}，{effort or '默认'} 强度；"
                          f"工具：{tools or '无'}")
        else:
            agents.append(f"{a['id']} ({_ROLE[lang][a['role']]}): {model or 'no model named'}, "
                          f"{effort or 'default'} effort; tools: {tools or 'none'}")
    budget = []
    calls_others = bool(index["tooluse"].get("systems"))
    for ln in index["input"]["budget"]["lines"]:
        cap = f"{ln['hard_cap']:g}"
        total = calls_others and ln["scope"] == "model calls in one run"     # one total: the systems it calls included
        budget.append(f"{_SCOPE_ZH.get(ln['scope'], ln['scope'])}：最多 {cap} {_UNIT_ZH.get(ln['unit'], ln['unit'])}"
                      + ("（总数，含它调用的系统）" if total else "")
                      if zh else f"{ln['scope']}: at most {cap} {ln['unit']}"
                      + (" in all, the systems it calls included" if total else ""))
    systems = []
    tools = {(t["entrypoint"]["ref"] or "")[len("system:"):]: t["tool"] for t in index["tooluse"]["whitelist"]
             if t["mode"] == "delegate"}
    def acts_of(file, at="") -> list:               # a called system's act tools, then those of every level below
        try:
            own = json.loads(Path(file).read_text())["tooluse"]
        except (OSError, ValueError, KeyError, TypeError):
            return []
        return [at + t["tool"] for t in own["whitelist"] if t.get("mode") == "act"] + [
            a for y in own.get("systems") or []
            for a in acts_of(Path(file).parent / y["index"]["file"], f"{at}system:{y['name']}/")]
    for x in index["tooluse"].get("systems") or []:
        acts = acts_of(Path(root) / x["index"]["file"])
        grant = [(f"{_SCOPE_ZH.get(g['scope'], g['scope'])}最多 {g['hard_cap']:g} {_UNIT_ZH.get(g['unit'], g['unit'])}"
                  if zh else f"{g['scope']} at most {g['hard_cap']:g} {g['unit']}") for g in x["grant"]]
        if zh:
            systems.append(f"调用系统 {x['name']}（工具 {tools.get(x['name'], '?')}，它的包在 {SYSTEMS_DIR}/{x['name']}/）："
                           f"授予{'，'.join(grant) or '不超出它自己的预算行'}（从本系统自己的预算里扣，不额外增加）；"
                           "它按自己的预算行和这里授予的取较小者运行，"
                           "它的审批点仍问它自己的负责人；"
                           + (f"它的动作工具：{'，'.join(acts)}，在它自己被接受时就执行，不等本系统被接受"
                              if acts else "它没有动作工具"))
        else:
            systems.append(f"calls the system {x['name']} (tool {tools.get(x['name'], '?')}, its package in "
                           f"{SYSTEMS_DIR}/{x['name']}/): granted {'; '.join(grant) or 'nothing beyond its own lines'}, "
                           "taken out of this system's own lines, never extra; it "
                           "runs within the smaller of its own Budget lines and this grant, and its judgment points still "
                           "go to its own owner; "
                           + (f"its act tools: {', '.join(acts)}; they act when it is accepted, not when this system is"
                              if acts else "it has no act tools"))
    return {"agents": agents, "budget": budget, "systems": systems}
