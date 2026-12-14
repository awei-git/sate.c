#!/usr/bin/env python3
"""Generate the project files of the reference systems from their architecture repositories.

    python tools/gen_project_json.py tetra --repo ../tetra-architecture
    python tools/gen_project_json.py mira  --repo ../mira-architecture
    python tools/gen_project_json.py all --tetra DIR --mira DIR [--check]

Structure comes from one place, framework/project.template.json: every object in the output is
built from the template's keys (tools/project_file.py), so the two files have the same keys in
the same order at every level and differ only in content.

Content comes from the source. Prompts, model names, temperatures, timeouts, retry rules, tool
signatures, command lines, limits and unit settings are read out of the code by parsing it
(Python through `ast`, shell and unit files by exact patterns). When the source no longer has
the shape a rule expects, generation stops with an error; it never guesses. What a source file
cannot give (an id, which memory a tool writes, the wording of a criterion) is in the tables at
the top of each section, next to the file it describes, and every file, function and test those
tables name is checked to exist.

`null` means the source sets no value. `"in_extract": false` means the thing runs in production
and the public repository does not contain it.

--check regenerates in memory and fails when a committed project.json differs.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_file as pf  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = {"tetra": ROOT / "samples/projects/tetra/project.json",
       "mira": ROOT / "samples/projects/mira/project.json"}
I = pf.item


class Stop(SystemExit):
    def __init__(self, msg):
        super().__init__(f"gen_project_json: {msg}")


# --- reading source ---------------------------------------------------------------------------


class Py:
    """One Python source file, parsed."""

    def __init__(self, repo: Path, rel: str):
        if not (repo / rel).is_file():
            raise Stop(f"{rel}: no such file in {repo}")
        self.rel = rel
        self.text = (repo / rel).read_text()
        self.tree = ast.parse(self.text)
        self.module = rel[:-3].replace("/", ".")

    def const(self, name):
        for node in self.tree.body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == name for t in node.targets):
                return ast.literal_eval(node.value)
            if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == name:
                return ast.literal_eval(node.value)
        raise Stop(f"{self.rel}: no module constant {name}")

    def node(self, dotted):
        """A function or class by name; 'Class.method' for a method."""
        scope = self.tree.body
        found = None
        for part in dotted.split("."):
            found = next((n for n in scope if isinstance(
                n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == part), None)
            if found is None:
                raise Stop(f"{self.rel}: no definition {dotted}")
            scope = found.body
        return found

    def entry(self, dotted):
        self.node(dotted)
        return f"{self.module}:{dotted}"

    def signature(self, dotted):
        fn = self.node(dotted)
        if isinstance(fn, ast.ClassDef):
            fn = self.node(dotted + ".__init__")
        a = fn.args
        out = []
        pos = a.posonlyargs + a.args
        defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
        for arg, d in zip(pos, defaults):
            if arg.arg in ("self", "cls"):
                continue
            out.append(_param(arg.arg, d, keyword_only=False))
        for arg, d in zip(a.kwonlyargs, a.kw_defaults):
            out.append(_param(arg.arg, d, keyword_only=True))
        return out

    def has_test(self, name):
        return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
                   for n in ast.walk(self.tree))


def _param(name, default, keyword_only):
    p = {"name": name, "required": default is None, "keyword_only": keyword_only}
    if default is not None:
        try:
            p["default"] = ast.literal_eval(default)
        except ValueError:
            p["default_source"] = src(default)
    return I("hurm.tooluse.whitelist.parameters", **p)


def src(node) -> str:
    """The node as source. Python 3.10 writes a lambda with no parameters as `lambda : x`;
    3.11 and later write `lambda: x`, which is what the committed files hold."""
    return re.sub(r"\blambda :", "lambda:", ast.unparse(node))


def tree(code) -> str:
    """Source text or a node, as a syntax tree: two spellings of one expression compare equal."""
    return ast.dump(ast.parse(code, mode="eval").body if isinstance(code, str) else code)


def assigned(py, fn, name):
    """The values assigned to `name` inside function `fn`, in order."""
    return [n.value for n in ast.walk(py.node(fn)) if isinstance(n, ast.Assign) and src(n.targets[0]) == name]


def returned(py, fn):
    """The one value function `fn` returns."""
    found = [n.value for n in ast.walk(py.node(fn)) if isinstance(n, ast.Return)]
    if len(found) != 1:
        raise Stop(f"{py.rel}: {fn} has {len(found)} return statements, expected one")
    return found[0]


def calls(node, attr=None, name=None):
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            if attr and isinstance(f, ast.Attribute) and f.attr == attr:
                yield n
            if name and isinstance(f, ast.Name) and f.id == name:
                yield n


def kw(call, key):
    for k in call.keywords:
        if k.arg == key:
            return k.value
    return None


def esc(text: str) -> str:
    """Literal text inside a python-format template."""
    return text.replace("{", "{{").replace("}", "}}")


def fstring_template(node, name_of) -> tuple[str, list[str]]:
    """An f-string as a python-format template. name_of(expression source) -> placeholder."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return esc(node.value), []
    if not isinstance(node, ast.JoinedStr):
        raise Stop(f"expected a string or f-string, found {src(node)[:60]}")
    out, used = [], []
    for part in node.values:
        if isinstance(part, ast.Constant):
            out.append(esc(part.value))
            continue
        spec = ""
        if part.format_spec is not None:
            if not all(isinstance(v, ast.Constant) for v in part.format_spec.values):
                raise Stop(f"f-string with a computed format spec: {src(part)}")
            spec = ":" + "".join(v.value for v in part.format_spec.values)
        if part.conversion != -1:
            raise Stop(f"f-string with a conversion: {src(part)}")
        ph = name_of(src(part.value))
        out.append("{" + ph + spec + "}")
        used.append(ph)
    return "".join(out), used


def literal_with_templates(node, name_of):
    """A literal whose strings may be f-strings; f-strings become python-format templates."""
    if isinstance(node, ast.Dict):
        return {ast.literal_eval(k): literal_with_templates(v, name_of)
                for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.List):
        return [literal_with_templates(v, name_of) for v in node.elts]
    if isinstance(node, ast.JoinedStr):
        return fstring_template(node, name_of)[0]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return esc(node.value)
    return ast.literal_eval(node)


def seconds(text: str) -> int:
    m = re.fullmatch(r"(\d+)\s*(s|sec|min|m|h)?", text.strip())
    if not m:
        raise Stop(f"cannot read a duration: {text!r}")
    return int(m.group(1)) * {None: 1, "s": 1, "sec": 1, "min": 60, "m": 60, "h": 3600}[m.group(2)]


def shell_var(text: str, name: str, rel: str) -> int:
    m = re.search(rf"^{name}=(?:\$\{{{name}:-)?(\d+)\}}?\s*(?:#.*)?$", text, re.M)
    if not m:
        raise Stop(f"{rel}: no numeric assignment {name}=")
    return int(m.group(1))


def shell_env_defaults(text: str) -> dict:
    """NAME=${ENV:-default} assignments: the environment variable and the default it falls back to."""
    return {m.group(1): m.group(2) for m in re.finditer(
        r'^[A-Za-z_]+="?\$\{([A-Z_]+):-([^}]*)\}[^\n]*$', text, re.M)}


def argparse_options(py: Py) -> list:
    return sorted({c.args[0].value for c in calls(py.tree, attr="add_argument")
                   if c.args and isinstance(c.args[0], ast.Constant)
                   and str(c.args[0].value).startswith("--")})


def commit_of(repo: Path) -> dict:
    def git(*a):
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout.strip()
    top = git("rev-parse", "--show-toplevel")
    if not top or Path(top).resolve() != repo.resolve():
        raise Stop(f"{repo} is not the top of a git checkout; the project file names the commit it was read from")
    return {"commit": git("rev-parse", "HEAD"), "tree_clean": git("status", "--porcelain") == ""}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# --- building template items ------------------------------------------------------------------

NO_READBACK = {"when": "none", "ref": None}


def py_tool(py: Py, tid, mode, name, callers, writes=(), readback=None, timeout=None):
    return I("hurm.tooluse.whitelist", tool=tid, mode=mode, callers=list(callers),
             entrypoint={"kind": "python", "ref": py.entry(name), "file": py.rel,
                         "line": py.node(name).lineno},
             parameters=py.signature(name), writes=list(writes),
             readback=readback or NO_READBACK, timeout_s=timeout)


def cmd_tool(repo: Path, tid, mode, rel, argv, options, callers, writes=(), timeout=None):
    if not (repo / rel).is_file():
        raise Stop(f"{rel}: no such file in {repo}")
    return I("hurm.tooluse.whitelist", tool=tid, mode=mode, callers=list(callers),
             entrypoint={"kind": "command", "argv": list(argv), "file": rel, "line": 1},
             parameters=[I("hurm.tooluse.whitelist.parameters", name=o, required=False, keyword_only=True)
                         for o in options],
             writes=list(writes), readback=NO_READBACK, timeout_s=timeout)


def criterion(repo: Path, cid, check, statement, test, enforced):
    rel, _, name = test.partition("::")
    if not Py(repo, rel).has_test(name):
        raise Stop(f"{rel}: no test {name} (criterion {cid})")
    return I("input.criteria", id=cid, check=check, statement=statement,
             test={"kind": "pytest", "ref": test}, enforced=enforced)


UNIT_KEYS = ("ExecStart", "TimeoutStartSec", "User", "Restart", "OnCalendar", "Persistent",
             "RandomizedDelaySec")


def unit(repo: Path, rel: str):
    u = {}
    for line in (repo / rel).read_text().splitlines():
        m = re.fullmatch(r"([A-Za-z]+)=(.*)", line.strip())
        if m and m.group(1) in UNIT_KEYS:
            u[m.group(1)] = m.group(2)
    return I("hurm.runtime.scheduler", id=Path(rel).name, file=rel,
             kind="systemd-timer" if rel.endswith(".timer") else "systemd-service",
             schedule=u.get("OnCalendar"), command=u.get("ExecStart"),
             timeout_s=seconds(u["TimeoutStartSec"]) if "TimeoutStartSec" in u else None,
             jitter_s=seconds(u["RandomizedDelaySec"]) if "RandomizedDelaySec" in u else None,
             persistent={"true": True, "false": False}.get(u.get("Persistent")),
             restart=u.get("Restart"), user=u.get("User"))


def mem(mid, form, kind, write, ref=None, env=None, default=None, readers=(), writers=()):
    return I("hurm.memory.sources", id=mid, form=form,
             locator={"kind": kind, "ref": ref, "env": env, "default": default},
             write=write, readers=list(readers), writers=list(writers))


def budget(dimension, scope, hard_cap, unit_):
    return I("input.budget.lines", dimension=dimension, scope=scope, warning=None,
             hard_cap=hard_cap, unit=unit_)


def prompt(text, file, in_extract=True):
    return I("prompts.texts", text=text, file=file, sha256=sha(text) if text is not None else None,
             in_extract=in_extract)


def need(repo: Path, rel: str, *phrases) -> str:
    """The file exists and holds each phrase; the tables below lean on these."""
    if not (repo / rel).is_file():
        raise Stop(f"{rel}: no such file in {repo}")
    text = (repo / rel).read_text()
    for p in phrases:
        if p not in text:
            raise Stop(f"{rel}: no longer contains {p!r}")
    return text


def files(repo: Path, *rels) -> list:
    for rel in rels:
        need(repo, rel)
    return list(rels)


def close(values: dict) -> dict:
    """Fill in who reads and writes each memory source, then build the document from the template."""
    agents, tools = values["agents"], values["hurm"]["tooluse"]["whitelist"]
    sources = values["hurm"]["memory"]["sources"]
    ids = {m["id"] for m in sources}
    names = {a["id"] for a in agents} | {t["tool"] for t in tools}
    for a in agents:
        for sid in a["memory"]["read"] + a["memory"]["write"]:
            if sid not in ids:
                raise Stop(f"agent {a['id']}: memory source {sid} is not declared")
        for tid in a["tools"]:
            if tid not in {t["tool"] for t in tools}:
                raise Stop(f"agent {a['id']}: tool {tid} is not on the whitelist")
    for t in tools:
        for sid in t["writes"]:
            if sid not in ids:
                raise Stop(f"tool {t['tool']}: memory source {sid} is not declared")
    for m in sources:
        for who in m["readers"] + m["writers"]:
            if who not in names:
                raise Stop(f"memory {m['id']}: {who} is neither an agent nor a tool")
        m["readers"] = sorted({a["id"] for a in agents if m["id"] in a["memory"]["read"]} | set(m["readers"]))
        m["writers"] = sorted({a["id"] for a in agents if m["id"] in a["memory"]["write"]}
                              | {t["tool"] for t in tools if m["id"] in t["writes"]} | set(m["writers"]))
    doc = pf.fill(pf.template(), values)
    problems = pf.conforms(pf.template(), doc)
    if problems:
        raise Stop("output does not have the template's structure:\n  " + "\n  ".join(problems[:30]))
    return doc


# --- Tetra ------------------------------------------------------------------------------------

TETRA_GOAL = ("Run one research day for public markets: collect data, keep it point-in-time, "
              "analyse it, let three analysts argue trade ideas from separate slices of the data, "
              "record every directional call and score it later against what happened. "
              "Research output only.")

# What each expression in a prompt reads. Key: the expression as llm/debate.py spells it.
TETRA_INPUTS = {
    "as_of.isoformat()": ("date", {"from": "var:as_of", "render": "isoformat"}),
    "role_data[role]": ("data", {"from": "memory:slice.{self}", "render": "json", "indent": 2, "default": "str"}),
    "json.dumps(book, indent=2, default=str)": ("book", {"from": "memory:book", "render": "json", "indent": 2, "default": "str"}),
    "'\\n' + role_track_record if role_track_record else ''": ("track_record", {"from": "memory:track-record", "select": "own_entry", "missing": "", "render": "newline_prefixed_or_empty"}),
    "json.dumps(r1_results[role], indent=2)": ("own_round1", {"from": "run:round1", "select": "self", "render": "json", "indent": 2}),
    "json.dumps(others_summary, indent=2)": ("others_round1", {"from": "run:round1", "select": "others", "render": "json", "indent": 2}),
    "_quant_block(quant_signals)": ("quant", {"from": "memory:quant-signals", "render": "call", "call": "llm.debate:_quant_block"}),
}
for _r in ("macro", "micro", "crowd"):
    for _n, _k in (("1", "r1_results"), ("2", "r2_results")):
        TETRA_INPUTS[f"json.dumps({_k}.get('{_r}', {{}}), indent=2)"] = (
            f"round{_n}_{_r}", {"from": f"run:round{_n}", "select": _r, "missing": {}, "render": "json", "indent": 2})

# Shapes of llm/debate.py the rules above rely on; checked against the source text.
TETRA_SHAPES = {
    "role_data": ("_round1_initial_views",
                  "{'macro': json.dumps(macro_data, indent=2, default=str), "
                  "'micro': json.dumps(micro_data, indent=2, default=str), "
                  "'crowd': json.dumps(crowd_data, indent=2, default=str)}"),
    "others_summary": ("_round2_challenge", "{r: r1_results[r] for r in other_roles}"),
    "other_roles": ("_round2_challenge", "[r for r in r1_results if r != role]"),
    # one text for every analyst or a {role: text} mapping, empty when the caller gave none
    "role_track_record": ("_round1_initial_views",
                          "track_record_ctx.get(role, '') if isinstance(track_record_ctx, dict) else track_record_ctx"),
    "track_record_ctx": ("run_debate", "track_record or ''"),
    # the run's time limit, and the deadline every model call is held to
    "limit": ("run_debate", "_resolve_deadline_seconds(deadline_seconds)"),
    "deadline": ("run_debate", "time.monotonic() + limit if limit is not None else None"),
    # what the run says about itself
    "attribution": ("run_debate", "_attribution(assigned, synthesis_chain, trace)"),
    # the second assignment is the returned record's status after a failed ledger write; the payload
    # is built before it and keeps the first
    "status": ("run_debate", ["_debate_status(failures, list(assigned), trace.get('synthesized_by') is not None)",
                              "'degraded'"]),
}
# What each function behind the run's account returns; checked against the source.
TETRA_RETURNS = {
    "_client_name": "getattr(client, 'name', None) or type(client).__name__",
    "_identity": "{'client': name, 'provider': CLIENT_VENDOR.get(name, name), 'model': getattr(client, 'model', None)}",
    "_failure": "{'round': round_name, 'role': role, 'client': _client_name(client) if client is not None else None, "
                "'error_class': type(exc).__name__, 'message': str(exc)[:_MESSAGE_LIMIT]}",
    "_attribution": "{'roles': {role: _identity(client) for role, client in assigned.items()}, "
                    "'synthesis': {'synthesized_by': trace.get('synthesized_by'), "
                    "'chain': [_client_name(c) for c in synthesis_chain], 'attempts': trace.get('attempts', [])}}",
}
# What the synthesis round notes for each provider it tries; checked against the source.
TETRA_ATTEMPTS = [
    "{**_identity(client), 'outcome': 'ok', 'error_class': None}",
    "{**_identity(client), 'outcome': 'skipped' if isinstance(e, DebateDeadlineExceeded) and (not e.started) "
    "else 'failed', 'error_class': type(e).__name__}",
]
TETRA_CALL_PARAMS = [("client", False), ("prompt", False), ("system", True), ("temperature", True),
                     ("deadline", True)]
# What each value in the payload stands for. Key: the expression as run_debate spells it.
TETRA_PAYLOAD = {
    "r1": "$run.round1", "r2": "$run.round2", "synthesis": "$run.synthesis", "all_stats": "$clients.stats",
    "status": "$run.status", "failures": "$failures",
    "attribution": {"roles": "$assigned",
                    "synthesis": {"synthesized_by": "$answered.synthesizer", "chain": "$chain.synthesizer",
                                  "attempts": "$attempts.synthesizer"}},
    "_independence(attribution)": "$run.independence",
    "_conflict_rulings(synthesis)": "$run.conflict_rulings",
    "bool(track_record)": {"bool": "$memory.track-record"},
    "hashlib.sha256(json.dumps(track_record, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest() "
    "if track_record else None": {"sha256_json": "$memory.track-record"},
    "limit": "$deadline.seconds",
    "any(f['error_class'] == DebateDeadlineExceeded.__name__ for f in failures)":
        {"any": "$failures", "where": {"error_class": "DebateDeadlineExceeded"}},
}
# The functions that work out the run's account, called after the synthesis, in this order:
# (flow step, tool id, definition, arguments, run.* source that keeps the result)
TETRA_ACCOUNT = [
    ("conflict_rulings", "account.conflict_rulings", "_conflict_rulings",
     {"synthesis": "$run.synthesis"}, "run.conflict_rulings"),
    ("independence", "account.independence", "_independence",
     {"attribution": "$payload.attribution"}, "run.independence"),
    ("status", "account.status", "_debate_status",
     {"failures": "$failures", "roles": None, "synthesized": {"bool": "$answered.synthesizer"}}, "run.status"),
]

# (id, mode, file, definition, callers, memory written, read-back)
TETRA_PY_TOOLS = [
    ("data.macro", "observe", "llm/debate.py", "DataSlices.macro", ["runtime"], [], None),
    ("data.micro", "observe", "llm/debate.py", "DataSlices.micro", ["runtime"], [], None),
    ("data.crowd", "observe", "llm/debate.py", "DataSlices.crowd", ["runtime"], [], None),
    ("data.book", "observe", "llm/debate.py", "DataSlices.book", ["runtime"], [], None),
    ("data.quant_signals", "observe", "llm/debate.py", "DataSlices.quant_signals", ["runtime"], [], None),
    ("model.generate", "delegate", "llm/clients.py", "BaseLLMClient.generate", ["runtime"], [], None),
    ("pit.as_of", "observe", "pit/pit_store.py", "PitStore.as_of", ["runtime"], [], None),
    ("model.call", "delegate", "llm/debate.py", "_call", ["runtime"], [], None),
    ("signal-ledger.record_debate", "act", "signal_eval/record.py", "record_debate", ["runtime"],
     ["signal-ledger", "attempt-log"], {"when": "after_write", "ref": "signal_eval.record:_read_back"}),
    ("signal-ledger.append", "act", "signal_eval/ledger.py", "append", ["runtime"],
     ["signal-ledger"], {"when": "before_write", "ref": "signal_eval.ledger:verify"}),
    ("prereg.require_frozen", "observe", "prereg/prereg.py", "require_frozen", ["runtime"], [], None),
    ("pipeline.run_day", "act", "pipeline/run_platform_day.py", "run_day", ["scheduler", "operator"],
     ["pipeline-receipts"], {"when": "after_write", "ref": "pipeline.run_platform_day:classify"}),
    ("paper.run_book", "act", "strategy_lab/paper_daily.py", "run_book", ["scheduler", "operator"],
     ["paper-ledgers"], {"when": "after_write", "ref": "strategy_lab.paper_daily:check_nav"}),
    ("paper.post_alerts", "act", "strategy_lab/paper_daily.py", "post_alerts", ["runtime"], [], None),
    ("paper.observation_period", "observe", "strategy_lab/paper_daily.py", "observation_period",
     ["runtime", "operator"], [], None),
    ("score.track_record_blocks", "observe", "signal_eval/score.py", "track_record_blocks", ["operator"], [], None),
]
# (id, mode, file, callers, memory written): shell scripts
TETRA_SH_TOOLS = [
    ("pipeline.scheduled_chain", "act", "deploy/pipeline.sh", ["scheduler"], ["pipeline-receipts"]),
    ("forward.capture", "act", "forward/deploy/run.sh", ["scheduler"], ["forward-chain", "anchor-repo"]),
    ("deploy.install_export", "act", "deploy/install_export.sh", ["operator"], []),
]
# Python command lines; options are read from their argparse calls
TETRA_PY_CLIS = [
    ("cli.paper_daily", "strategy_lab/paper_daily.py", ["paper-ledgers"]),
    ("cli.signal_eval_run", "signal_eval/signal_eval_run.py", ["signal-ledger", "attempt-log"]),
    ("cli.anchor", "forward/anchor_cli.py", ["anchor-repo"]),
    ("cli.run_platform_day", "pipeline/run_platform_day.py", ["pipeline-receipts"]),
]
TETRA_UNITS = ["deploy/systemd/tetra-workbench-pipeline.timer", "deploy/systemd/tetra-workbench-pipeline.service",
               "deploy/systemd/tetra-workbench-api.service", "forward/deploy/tetra-pit-forward.timer",
               "forward/deploy/tetra-pit-forward.service"]
# (id, check, statement, test, enforced). enforced: the path that runs refuses or stops on a
# violation; false when the check exists and the running path can go on without it.
TETRA_CRITERIA = [
    ("no-lookahead", "process", "A read at a cutoff returns nothing published after the cutoff.",
     "pit/tests/test_replay.py::test_one_minute_before_release_has_no_actual", True),
    ("calls-recorded", "real_effects",
     "Every directional call of a debate is appended to the signal ledger with the time it was known. "
     "The sink is optional; a debate that is given none records nothing.",
     "llm/tests/test_analysis_debate.py::test_signal_ledger_sink_records_every_directional_call", False),
    ("write-read-back", "real_effects",
     "After each append the recorder reads the ledger again; a write that did not land raises, and the "
     "debate reports it as not recorded.",
     "llm/tests/test_debate_accountability.py::test_read_back_catches_a_write_that_did_not_land", True),
    ("status-says-what-happened", "process",
     "A run with no synthesis, or with no round-1 view at all, has status failed; a run in which a call or "
     "the ledger write failed has status degraded.",
     "llm/tests/test_debate_accountability.py::test_no_synthesis_is_failed", True),
    ("roles-attributed", "process",
     "The payload names the client, vendor and model behind each analyst role and the provider whose "
     "synthesis was accepted.",
     "llm/tests/test_debate_accountability.py::test_fallback_synthesis_is_attributed_to_the_provider_that_wrote_it",
     True),
    ("run-bounded", "process",
     "A debate run has one deadline: a call in flight when it passes is abandoned, later calls are skipped, "
     "and each is listed as a failure.",
     "llm/tests/test_debate_accountability.py::test_deadline_abandons_the_call_in_flight_and_skips_the_rest", True),
    ("ledger-tamper-evident", "process", "An edited ledger row breaks the hash chain and is detected.",
     "signal_eval/tests/test_signal_eval.py::test_ledger_chain_detects_edits", True),
    ("frozen-protocol-before-scoring", "process",
     "Scoring refuses a protocol that is not frozen unless --allow-draft is passed, and logs the attempt.",
     "signal_eval/tests/test_signal_eval.py::test_score_cli_refuses_draft_without_flag_and_logs_attempt", True),
    ("stage-timeout-is-failure", "process", "A pipeline stage that runs past its timeout is recorded as failed.",
     "pipeline/tests/test_run_platform_day.py::test_timeout_is_failed", True),
    ("paper-book-code-drift", "process", "A paper book whose strategy code changed refuses to write.",
     "strategy_lab/tests/test_paper_daily.py::test_code_drift_refuses_to_write", True),
    ("observation-period-counted", "outcome",
     "A paper book's observation period is counted from its verified ledger and is complete at 20 sessions. "
     "The check is a command; nothing in the repository runs it before a result is reported.",
     "strategy_lab/tests/test_paper_daily.py::test_check_observation_exits_non_zero_until_the_period_is_complete",
     False),
    ("scheduled-stage-bounded", "process",
     "A stage of the scheduled chain that passes its time limit is ended, marked timeout in the receipt, and "
     "the stages after it still run.",
     "deploy/tests/test_workbench_deploy.py::test_pipeline_stage_timeout_is_recorded_and_later_stages_still_run",
     True),
]


def _tetra_placeholder(expr):
    rules = {tree(k): v for k, v in TETRA_INPUTS.items()}
    if tree(expr) not in rules:
        raise Stop(f"llm/debate.py: a prompt reads an expression this generator has no rule for: {expr}")
    return rules[tree(expr)][0]


def _inputs_for(used, self_id):
    table = {name: spec for name, spec in TETRA_INPUTS.values()}
    out = {}
    for name in used:
        spec = dict(table[name])
        spec["from"] = spec["from"].replace("{self}", self_id)
        out[name] = I("agents.steps.inputs", **spec)
    return out


def _generate_call(fn, rel):
    found = list(calls(fn, name="_call"))
    if len(found) != 1 or list(calls(fn, attr="generate")):
        raise Stop(f"{rel}: expected {fn.name} to make its one model call through _call")
    if [src(a) for a in found[0].args] != ["client", "prompt"] or src(kw(found[0], "deadline")) != "deadline":
        raise Stop(f"{rel}: {fn.name} no longer calls _call(client, prompt, ..., deadline=deadline)")
    if not list(calls(fn, name="_parse_json")):
        raise Stop(f"{rel}: {fn.name} no longer parses the reply with _parse_json")
    return src(kw(found[0], "system")), ast.literal_eval(kw(found[0], "temperature"))


def _failure_record(fn, rel, step, role, limit):
    """What a failed call of this round adds to the run's failure list: the dict _failure
    returns (TETRA_RETURNS), with the round and the role this call site passes."""
    found = [c.args[0] for c in calls(fn, attr="append")
             if src(c.func) == "failures.append" and len(c.args) == 1 and isinstance(c.args[0], ast.Call)
             and src(c.args[0].func) == "_failure"]
    if len(found) != 1:
        raise Stop(f"{rel}: {fn.name} no longer appends one _failure(...) to failures")
    args = [src(a) for a in found[0].args]
    want = [repr(step), "role" if role is None else repr(role), "client", "e"]
    if args != want:
        raise Stop(f"{rel}: {fn.name} records _failure({', '.join(args)}), expected {', '.join(want)}")
    return {"round": step, "role": role, "client": "{client}", "error_class": "{error_class}",
            "message": "{error:.%d}" % limit}


def _error_value(fn, rel, expr_names, limit):
    """What a round stores when a call fails: the dict assigned or returned on the error path."""
    def name_of(expr):
        if expr in expr_names:
            return "error"
        if expr in {f"str({n})[:_MESSAGE_LIMIT]" for n in expr_names}:
            return "error:.%d" % limit                 # the message, cut at the limit
        raise Stop(f"{rel}: unexpected expression in {fn.name}'s failure value: {expr}")
    for handler in [n for n in ast.walk(fn) if isinstance(n, ast.ExceptHandler)]:
        for stmt in ast.walk(handler):
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Dict):
                return literal_with_templates(stmt.value, name_of)
    last = fn.body[-1]
    if isinstance(last, ast.Return) and isinstance(last.value, ast.Dict):
        return literal_with_templates(last.value, name_of)
    raise Stop(f"{rel}: no failure value found in {fn.name}")


def _tetra_clients(py: Py, vendors: dict) -> list:
    default_timeout = py.const("DEFAULT_TIMEOUT_SECONDS")
    factory = py.node("create_clients")
    made = {}
    for node in ast.walk(factory):
        if not isinstance(node, ast.If):
            continue
        test = src(node.test)
        for stmt in ast.walk(node):
            if not (isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call)
                    and isinstance(stmt.targets[0], ast.Subscript)
                    and src(stmt.targets[0].value) == "clients"):
                continue
            cid = ast.literal_eval(stmt.targets[0].slice)
            cls = src(stmt.value.func)
            m = re.fullmatch(r"env\.get\('([A-Z_]+)'\)", test)
            w = re.fullmatch(r"shutil\.which\('([a-z]+)'\)", test)
            if not (m or w):
                raise Stop(f"{py.rel}: create_clients has a condition with no rule: {test}")
            entry = {"id": cid, "requires": {"env": m.group(1) if m else None, "binary": w.group(1) if w else None},
                     "model_env": None, "model_arg": None}
            model = kw(stmt.value, "model")
            if model is not None:
                mm = re.fullmatch(r"env\.get\('([A-Z_]+)'\) or '([^']+)'", src(model))
                if mm:
                    entry["model_env"], entry["model_arg"] = mm.group(1), mm.group(2)
                else:
                    entry["model_arg"] = ast.literal_eval(model)
            made[cls] = entry
    out = []
    for cls_name, entry in made.items():
        cls = py.node(cls_name)
        init = py.node(f"{cls_name}.__init__")
        defaults = {p["name"]: p["default"] for p in py.signature(f"{cls_name}.__init__")}
        sup = next(iter(calls(init, attr="__init__")), None)
        if not (sup and sup.args and ast.literal_eval(sup.args[0]) == entry["id"]):
            raise Stop(f"{py.rel}: {cls_name} no longer registers under the name {entry['id']}")
        if entry["id"] not in vendors:
            raise Stop(f"llm/debate.py: CLIENT_VENDOR names no vendor for client {entry['id']}")
        gen = next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "generate")
        retry = {"attempts": 1, "on": [], "wait": None}
        for dec in gen.decorator_list:
            if isinstance(dec, ast.Call) and src(dec.func) == "retry":
                on = kw(dec, "retry")
                kinds = [] if on is None else on.args[0].elts if isinstance(on.args[0], ast.Tuple) else [on.args[0]]
                retry = {"attempts": ast.literal_eval(kw(dec, "stop").args[0]),
                         "on": [src(e) for e in kinds] if on is not None else ["any_exception"],
                         "wait": src(kw(dec, "wait"))}
        # the request timeout: the class's own default, else the module's; every request passes it
        passed = [src(k.value) for c in ast.walk(gen) if isinstance(c, ast.Call)
                  for k in c.keywords if k.arg == "timeout"]
        passed += [src(v) for d in ast.walk(gen) if isinstance(d, ast.Dict) for k_, v in zip(d.keys, d.values)
                   if isinstance(k_, ast.Constant) and k_.value == "timeout"]
        if len(passed) != 1 or passed[0] not in ("self._request_timeout()", "self.timeout_seconds"):
            raise Stop(f"{py.rel}: {cls_name}.generate no longer passes the client's timeout on its request: {passed}")
        own = [n.value for n in cls.body if isinstance(n, ast.Assign)
               and src(n.targets[0]) == "DEFAULT_TIMEOUT_SECONDS"]
        out.append(I("hurm.runtime.clients", id=entry["id"], provider=vendors[entry["id"]],
                     entrypoint=py.entry(cls_name),
                     requires=entry["requires"], model=entry["model_arg"] or defaults.get("model"),
                     model_env=entry["model_env"], aliases={}, effort=None,
                     max_tokens=defaults.get("max_tokens"), temperature_default=defaults.get("temperature"),
                     timeout_s=ast.literal_eval(own[0]) if own else default_timeout, retry=retry))
    return sorted(out, key=lambda c: c["id"])


def _acl(steps):
    read, write = set(), set()
    for s in steps:
        for spec in s["inputs"].values():
            kind, _, sid = spec["from"].partition(":")
            if kind == "memory":
                read.add(sid)
            elif kind == "run":
                read.add("run." + sid)
        if s["writes"]:
            write.add(s["writes"])
    return {"read": sorted(read), "write": sorted(write)}


def _sink_name(expr):
    if expr not in ("as_of", "known_at"):
        raise Stop(f"llm/debate.py: the sink formats {expr}, no rule for it")
    return expr


def gen_tetra(repo: Path) -> dict:
    debate, clients = Py(repo, "llm/debate.py"), Py(repo, "llm/clients.py")
    for name, (fn, expected) in TETRA_SHAPES.items():
        got = assigned(debate, fn, name)
        if [tree(g) for g in got] != [tree(e) for e in (expected if isinstance(expected, list) else [expected])]:
            raise Stop(f"llm/debate.py: {name} in {fn} is no longer {expected!r}: {[src(g) for g in got]}")
    for fn, expected in TETRA_RETURNS.items():
        if tree(returned(debate, fn)) != tree(expected):
            raise Stop(f"llm/debate.py: {fn} no longer returns {expected!r}: {src(returned(debate, fn))}")
    if [(p["name"], p["keyword_only"]) for p in debate.signature("_call")] != TETRA_CALL_PARAMS:
        raise Stop("llm/debate.py: _call no longer takes (client, prompt, *, system, temperature, deadline)")
    limit = debate.const("_MESSAGE_LIMIT")
    vendors = debate.const("CLIENT_VENDOR")
    run_s = debate.const("DEFAULT_DEBATE_DEADLINE_SECONDS")

    systems = debate.const("ANALYST_SYSTEM")
    prefer = debate.const("DEBATE_ROLE_PREFERENCE")
    synth_order = debate.const("SYNTHESIS_ORDER")
    roles = list(prefer)
    if list(systems) != roles:
        raise Stop("llm/debate.py: ANALYST_SYSTEM and DEBATE_ROLE_PREFERENCE name different roles")
    need(repo, "llm/debate.py", 'if raw.startswith("```")',
         "chain or [llm_clients[next(iter(llm_clients))]]", "if sink is not None:",
         "all_stats = {name: client.get_stats() for name, client in llm_clients.items()}",
         "started=False", "started=True", "if value > 0 else None",
         "failures: List[Dict[str, Any]] = []", "trace: Dict[str, Any] = {}")

    texts = {}
    # round 1: a format template and the keyword arguments it is filled with
    r1 = debate.node("_round1_initial_views")
    tmpl = next(n.value for n in ast.walk(r1) if isinstance(n, ast.Assign)
                and src(n.targets[0]) == "prompt_template")
    r1_used = []
    for k in next(calls(r1, attr="format")).keywords:
        ph = _tetra_placeholder(src(k.value))
        if ph != k.arg:
            raise Stop(f"llm/debate.py: round 1 fills {{{k.arg}}} with {src(k.value)}, expected {ph}")
        r1_used.append(ph)
    texts["round1"] = ast.literal_eval(tmpl)
    sys1, t1 = _generate_call(r1, debate.rel)
    # round 2 and round 3: f-strings
    r2 = debate.node("_round2_challenge")
    p2 = next(n.value for n in ast.walk(r2) if isinstance(n, ast.Assign) and src(n.targets[0]) == "prompt")
    texts["round2"], r2_used = fstring_template(p2, _tetra_placeholder)
    sys2, t2 = _generate_call(r2, debate.rel)
    r3 = debate.node("_round3_synthesis")
    p3 = next(n.value for n in ast.walk(r3) if isinstance(n, ast.Assign) and src(n.targets[0]) == "prompt")
    texts["synthesis"], r3_used = fstring_template(p3, _tetra_placeholder)
    sys3, t3 = _generate_call(r3, debate.rel)
    if (sys1, sys2, sys3) != ("ANALYST_SYSTEM[role]", "ANALYST_SYSTEM[role]", "SYNTHESIS_SYSTEM"):
        raise Stop(f"llm/debate.py: system prompts are not bound as expected: {(sys1, sys2, sys3)}")
    for role in roles:
        texts[f"system.{role}"] = systems[role]
    texts["system.synthesizer"] = debate.const("SYNTHESIS_SYSTEM")
    errors = {"round1": _error_value(r1, debate.rel, {"e"}, limit),
              "round2": _error_value(r2, debate.rel, {"e"}, limit),
              "synthesis": _error_value(r3, debate.rel, {"last_err"}, limit)}
    records = {("round1", None): _failure_record(r1, debate.rel, "round1", None, limit),
               ("round2", None): _failure_record(r2, debate.rel, "round2", None, limit),
               ("synthesis", "synthesizer"): _failure_record(r3, debate.rel, "synthesis", "synthesizer", limit)}
    # what the synthesis round notes for each provider it tries, and whose reply it kept
    noted = [c.args[0] for c in calls(r3, attr="append") if src(c.func) == "attempts.append"]
    if [tree(n) for n in noted] != [tree(x) for x in TETRA_ATTEMPTS]:
        raise Stop(f"llm/debate.py: _round3_synthesis notes its attempts differently: {[src(n) for n in noted]}")
    kept = [n.value for n in ast.walk(r3) if isinstance(n, ast.Assign) and src(n.targets[0]) == "trace['synthesized_by']"]
    if [tree(k) for k in kept] != [tree("None"), tree("_identity(client)")]:
        raise Stop("llm/debate.py: _round3_synthesis no longer sets trace['synthesized_by'] to None, then to the "
                   "identity of the client whose reply it kept")

    # the order of the rounds, as run_debate calls them
    run = debate.node("run_debate")
    known = ("_assign_debate_roles", "_round1_initial_views", "_round2_challenge", "_synthesis_chain",
             "_round3_synthesis", "sink")
    first = {}
    for c in ast.walk(run):
        if isinstance(c, ast.Call) and src(c.func) in known:
            first[src(c.func)] = min(c.lineno, first.get(src(c.func), c.lineno))
    if sorted(first, key=first.get) != list(known):
        raise Stop(f"llm/debate.py: run_debate no longer runs the rounds in the known order: {first}")
    payload = next((n.value for n in ast.walk(run) if isinstance(n, ast.Assign)
                    and src(n.targets[0]) == "payload" and isinstance(n.value, ast.Dict)), None)
    account = next((n.value for n in ast.walk(run) if isinstance(n, ast.Assign)
                    and src(n.targets[0]) == "account" and isinstance(n.value, ast.Dict)), None)
    if payload is None or account is None:
        raise Stop("llm/debate.py: run_debate builds no payload dict, or no account dict")
    if not account.lineno < payload.lineno < assigned(debate, "run_debate", "status")[1].lineno:
        raise Stop("llm/debate.py: the payload is no longer built from the account before the sink is called")
    rules = {tree(k): v for k, v in TETRA_PAYLOAD.items()}

    def stands_for(node):
        if tree(node) in rules:
            return rules[tree(node)]
        if isinstance(node, ast.Dict) and None not in node.keys:
            return {ast.literal_eval(k): stands_for(v) for k, v in zip(node.keys, node.values)}
        raise Stop(f"llm/debate.py: payload holds {src(node)}, which this generator has no rule for")

    out_payload = {}
    for k, v in zip(payload.keys, payload.values):
        if k is None:                                  # **account
            if src(v) != "account":
                raise Stop(f"llm/debate.py: payload spreads {src(v)}, which this generator has no rule for")
            out_payload.update(stands_for(account))
        else:
            out_payload[ast.literal_eval(k)] = stands_for(v)
    # the account's functions: every one is called in run_debate and takes the arguments named here
    account_steps = []
    for sid, tid, fn, args, store in TETRA_ACCOUNT:
        if not list(calls(run, name=fn)):
            raise Stop(f"llm/debate.py: run_debate no longer calls {fn}")
        args = {k: (roles if v is None else v) for k, v in args.items()}
        if [p["name"] for p in debate.signature(fn)] != list(args):
            raise Stop(f"llm/debate.py: {fn} no longer takes ({', '.join(args)})")
        account_steps.append((sid, tid, fn, args, store))
    # how the sink calls the ledger
    rec = next(calls(debate.node("signal_ledger_sink"), name="record_debate"))
    sink_params = {p["name"] for p in debate.signature("signal_ledger_sink")}
    if [src(a) for a in rec.args] != ["payload"]:
        raise Stop("llm/debate.py: the sink no longer passes the payload first")
    record_args = {"payload": "$payload"}
    for k in rec.keywords:
        v = k.value
        if isinstance(v, ast.Name) and v.id in ("as_of", "known_at"):
            record_args[k.arg] = "$" + v.id
        elif isinstance(v, ast.Name) and v.id in sink_params:
            continue                                   # given when the sink is made, not per run
        elif isinstance(v, (ast.JoinedStr, ast.Constant)):
            record_args[k.arg] = fstring_template(v, _sink_name)[0]
        else:
            raise Stop(f"llm/debate.py: the sink passes {k.arg}={src(v)}, no rule for it")

    response = {"format": "json", "strip_code_fence": True}

    def step(name, used, temperature, self_id, writes):
        record = records[(name, None)] if (name, None) in records else records[(name, self_id)]
        return I("agents.steps", prompt=name, inputs=_inputs_for(used, self_id), temperature=temperature,
                 response=response, writes=writes,
                 on_error={"store": errors[name], "record": {**record, "role": self_id}})

    agents = []
    for role in roles:
        steps = {"round1": step("round1", r1_used, t1, role, "run.round1"),
                 "round2": step("round2", r2_used, t2, role, "run.round2")}
        agents.append(I("agents", id=role, role="worker", pool=1, in_extract=True,
                        runtime={"kind": "model_call"},
                        model={"policy": "preferred_unused_else_first_available", "prefer": prefer[role],
                               "entrypoint": debate.entry("_assign_debate_roles")},
                        system_prompt=f"system.{role}", steps=steps, tools=[],
                        memory=_acl(steps.values())))
    steps = {"synthesis": step("synthesis", r3_used, t3, "synthesizer", "run.synthesis")}
    agents.append(I("agents", id="synthesizer", role="orchestrator", pool=1, in_extract=True,
                    runtime={"kind": "model_call"},
                    model={"policy": "fallback_chain_first_valid_reply", "prefer": synth_order,
                           "entrypoint": debate.entry("_synthesis_chain")},
                    system_prompt="system.synthesizer", steps=steps, tools=[],
                    memory=_acl(steps.values())))

    pys = {debate.rel: debate, clients.rel: clients}
    tools = []
    for tid, mode, rel, name, callers, writes, readback in TETRA_PY_TOOLS:
        if rel not in pys:
            pys[rel] = Py(repo, rel)
        if readback:
            mod, _, attr = readback["ref"].partition(":")
            Py(repo, mod.replace(".", "/") + ".py").node(attr)
        tools.append(py_tool(pys[rel], tid, mode, name, callers, writes, readback))
    for sid, tid, fn, args, store in account_steps:
        tools.append(py_tool(debate, tid, "observe", fn, ["runtime"], [store]))
    for tid, mode, rel, callers, writes in TETRA_SH_TOOLS:
        options = sorted(set(re.findall(r"^\s*(--[a-z-]+)\)", need(repo, rel), re.M)))
        tools.append(cmd_tool(repo, tid, mode, rel, [rel], options, callers, writes))
    for tid, rel, writes in TETRA_PY_CLIS:
        tools.append(cmd_tool(repo, tid, "act", rel, ["python", rel], argparse_options(Py(repo, rel)),
                              ["scheduler", "operator"], writes))

    day = Py(repo, "pipeline/run_platform_day.py")
    stage_timeout = next(ast.literal_eval(kw(c, "default")) for c in calls(day.tree, attr="add_argument")
                         if c.args and getattr(c.args[0], "value", None) == "--timeout")
    alert_timeout = next(ast.literal_eval(kw(c, "timeout")) for c in ast.walk(
        Py(repo, "strategy_lab/paper_daily.py").node("GitHubIssueSink.post"))
        if isinstance(c, ast.Call) and kw(c, "timeout") is not None)
    need(repo, "pipeline/run_platform_day.py", '"EXPORT_VERSION"')
    units = [unit(repo, rel) for rel in TETRA_UNITS]
    cap = {u["id"]: u["timeout_s"] for u in units}
    env = dict(re.findall(r"^([A-Z_]+)=(.*)$", need(repo, "deploy/env.example"), re.M))
    need(repo, "signal_eval/attempts.py", "TETRA_SIGNAL_EVAL_DIR", "TETRA_ATTEMPT_LOG", "TETRA_SIGNAL_LEDGER")
    need(repo, "strategy_lab/paper_daily.py", "TETRA_STATE_DIR")
    need(repo, "pipeline/schema/ops_pipeline_run_v1.sql", "ops.pipeline_run")
    need(repo, "pit/schema/pit_v1.sql", "pit.forward_fetch_run")
    client_list = _tetra_clients(clients, vendors)
    attempts = max(c["retry"]["attempts"] for c in client_list)
    base = {p["name"]: p.get("default") for p in clients.signature("BaseLLMClient.__init__")}
    request_s = clients.const("DEFAULT_TIMEOUT_SECONDS")
    track = next((p for p in debate.signature("run_debate") if p["name"] == "track_record"), None)
    if track is None or track["required"] or track["default"] is not None:
        raise Stop("llm/debate.py: run_debate no longer takes track_record with the default None")
    chain = need(repo, "deploy/pipeline.sh", "timeout --kill-after=$KILL_AFTER \"$STAGE_TIMEOUT\"",
                 "STAGE_TIMEOUT=${TETRA_WB_STAGE_TIMEOUT:-$(( RUN_BUDGET / ${#STAGES[@]} ))}")
    m = re.search(r"^UNIT_LIMIT=(\d+) RUN_BUDGET=(\d+) KILL_AFTER=(\d+)$", chain, re.M)
    if not m:
        raise Stop("deploy/pipeline.sh: UNIT_LIMIT, RUN_BUDGET and KILL_AFTER are no longer set on one line")
    unit_limit, run_budget, kill_after = (int(x) for x in m.groups())
    observation = Py(repo, "strategy_lab/paper_daily.py").const("MIN_OBSERVATION_SESSIONS")

    memory = [
        mem("slice.macro", "state", "interface", "external", ref=debate.entry("DataSlices.macro")),
        mem("slice.micro", "state", "interface", "external", ref=debate.entry("DataSlices.micro")),
        mem("slice.crowd", "state", "interface", "external", ref=debate.entry("DataSlices.crowd")),
        mem("book", "state", "interface", "external", ref=debate.entry("DataSlices.book")),
        mem("quant-signals", "state", "interface", "external", ref=debate.entry("DataSlices.quant_signals")),
        mem("track-record", "state", "argument", "none", ref=debate.entry("run_debate") + "#track_record",
            default=track["default"]),
        mem("run.round1", "workspace", "run", "own_key"),
        mem("run.round2", "workspace", "run", "own_key"),
        mem("run.synthesis", "workspace", "run", "own_key"),
    ] + [mem(store, "workspace", "run", "direct") for _, _, _, _, store in account_steps] + [
        mem("signal-ledger", "log", "file", "append_hash_chain", env="TETRA_SIGNAL_LEDGER",
            default="~/.tetra/signal-eval/signals.jsonl"),
        mem("attempt-log", "log", "file", "append_hash_chain", env="TETRA_ATTEMPT_LOG",
            default="~/.tetra/signal-eval/attempts.jsonl"),
        mem("paper-ledgers", "log", "directory", "append_hash_chain", env="TETRA_STATE_DIR",
            default="~/.tetra/strategy_lab/paper"),
        mem("pipeline-receipts", "log", "table", "insert", ref="pipeline/schema/ops_pipeline_run_v1.sql#ops.pipeline_run"),
        mem("pit-store", "state", "schema", "append_only_trigger", ref="pit/schema/pit_v1.sql#pit"),
        mem("forward-chain", "log", "table", "append_hash_chain", ref="pit/schema/pit_v1.sql#pit.forward_fetch_run"),
        mem("anchor-repo", "log", "git", "append_commit", ref="heads.jsonl"),
        mem("protocol-registry", "definitions", "file", "frozen_by_merge", ref=files(repo, "prereg/registry/REGISTRY.md")[0]),
    ]
    switches = ("EMAIL_ENABLED", "ENABLE_EMAIL_REPORTS", "ENABLE_PAPER_TRADING", "ENABLE_LIVE_TRADING")

    return close({
        "name": "tetra",
        "source": {"repository": "awei-git/tetra-architecture", **commit_of(repo),
                   "generator": "tools/gen_project_json.py tetra"},
        "input": {
            "goal": TETRA_GOAL,
            "criteria": [criterion(repo, *c) for c in TETRA_CRITERIA],
            "scope": {
                "may_read": [m["id"] for m in memory if m["locator"]["kind"] != "run"],
                "may_write": sorted({w for t in tools for w in t["writes"] if not w.startswith("run.")}),
                "out_of_bounds": [I("input.scope.out_of_bounds", id=k.lower().replace("_", "-"), setting=k,
                                    value=env[k]) for k in switches],
            },
            "budget": {
                "lines": [
                    budget("time", "pipeline unit", cap["tetra-workbench-pipeline.service"], "s"),
                    budget("time", "forward capture unit", cap["tetra-pit-forward.service"], "s"),
                    budget("time", "stage of the five-stage runner", stage_timeout, "s"),
                    budget("time", "scheduled chain, all stages together", run_budget, "s"),
                    budget("time", "debate run", run_s, "s"),
                    budget("time", "model request", request_s, "s"),
                    budget("attempts", "model call", attempts, "calls"),
                    budget("tokens", "model reply", base["max_tokens"], "tokens"),
                    budget("tokens", "run", None, "tokens"),
                    budget("money", "run", None, "usd"),
                ],
                "on_warning": [], "on_hard_cap": "runtime_stops", "widen_authority": "operator",
            },
        },
        "hurm": {
            "human": {
                "authorities": [I("hurm.human.authorities", id="operator", holds=[
                    "direction", "authorization", "correction", "pause_stop", "rubric", "adopt_rollback"])],
                "gates": [
                    I("hurm.human.gates", id="protocol-freeze", mechanism="pull_request_merge",
                      authority="operator", enforced_by=Py(repo, "prereg/prereg.py").entry("require_frozen")),
                    I("hurm.human.gates", id="open-paper-book", mechanism="manual_command", authority="operator",
                      enforced_by=Py(repo, "strategy_lab/paper_daily.py").entry("run_book")),
                    I("hurm.human.gates", id="install-forward-capture", mechanism="manual_command",
                      authority="operator", enforced_by=files(repo, "forward/deploy/install.sh")[0]),
                ],
            },
            "tooluse": {"whitelist": tools, "on_unlisted": "none"},
            "runtime": {
                "clients": client_list,
                "clients_factory": clients.entry("create_clients"),
                "call": debate.entry("_call"),
                "routing": clients.const("TIER_PREFERENCE"),
                "scheduler": units,
                "timeouts": {"stage_s": stage_timeout, "alert_post_s": alert_timeout, "run_s": run_s,
                             "model_request_s": request_s, "scheduled_unit_s": unit_limit,
                             "scheduled_run_budget_s": run_budget, "scheduled_stage_kill_after_s": kill_after},
                "limits": {"max_tokens_per_reply": base["max_tokens"], "model_call_attempts": attempts,
                           "failure_message_chars": limit, "paper_observation_sessions": observation},
                "environment": {k: env[k] for k in ("TETRA_WB_LLM_PROVIDER", "TETRA_WB_NO_LLM", "APP_ENV")},
                "seed": None,
                "config_version": {"kind": "file", "ref": "EXPORT_VERSION"},
            },
            "memory": {"sources": memory},
        },
        "protected_criteria": {
            "owner": "operator",
            "items": ["frozen-protocol-before-scoring", "ledger-tamper-evident"],
            "instruments": files(repo, "prereg/registry/REGISTRY.md", "prereg/prereg.py", "signal_eval/score.py",
                                 "signal_eval/ledger.py"),
        },
        "prompts": {"syntax": "python-format",
                    "texts": {k: prompt(v, debate.rel) for k, v in texts.items()}},
        "agents": agents,
        "flow": [
            I("flow", id="assign", op="assign_models", agents=roles, args={}, optional=False, on_error="raise"),
            I("flow", id="round1", op="agent_step", agents=roles, step="round1", args={}, mode="sequential",
              optional=False, on_error="raise"),
            I("flow", id="round2", op="agent_step", agents=roles, step="round2", args={}, mode="sequential",
              optional=False, on_error="raise"),
            I("flow", id="synthesis", op="agent_step", agents=["synthesizer"], step="synthesis", args={},
              mode="sequential", optional=False, on_error="raise"),
        ] + [I("flow", id=sid, op="tool", agents=[], tool=tid, args=args, store=store, optional=False,
               on_error="raise") for sid, tid, fn, args, store in account_steps] + [
            I("flow", id="record", op="tool", agents=[], tool="signal-ledger.record_debate", args=record_args,
              optional=True, on_error="log_and_continue"),
        ],
        "lifecycle": {"revise_max": None, "improve_n": None},
        "interactions": {"assembly": "peer-led", "fan_out_max": len(roles),
                         "wait_max_s": run_s, "failed_assignment": "report"},
        "output": {"entrypoint": debate.entry("run_debate"), "payload": out_payload},
    })


# --- Mira -------------------------------------------------------------------------------------

MIRA_GOAL = ("Take work that is written as issues, hand each one to a worker agent with a fixed set of "
             "tools, keep what every run did on the record, and let nothing reach production without a "
             "signed, approved release.")

# How each tool the worker's command line allows is counted. Key: the string after --allowedTools.
MIRA_WORKER_TOOLS = {
    "Read": "observe", "Edit": "act", "Write": "act", "WebFetch": "observe",
    "Bash(gh:*)": "act", "Bash(git:*)": "act", "Bash(python3:*)": "act", "Bash(mkdir:*)": "act",
    "Bash(curl:*)": "act", "Bash(sips:*)": "act",
    "Bash(ls:*)": "observe", "Bash(cat:*)": "observe", "Bash(grep:*)": "observe", "Bash(shasum:*)": "observe",
    "Bash(file:*)": "observe", "Bash(find:*)": "observe", "Bash(wc:*)": "observe", "Bash(head:*)": "observe",
}
# What a worker tool gives access to. A tool that is missing from the command line takes its rights with it.
MIRA_TOOL_RIGHTS = {
    "Bash(gh:*)": {"read": ["issue-thread"], "write": ["issue-thread"]},
    "Bash(git:*)": {"read": ["repositories"], "write": ["repositories"]},
    "Read": {"read": ["workspace"], "write": []},
    "Edit": {"read": [], "write": ["workspace"]},
    "Write": {"read": [], "write": ["workspace"]},
}
# docs/coordination.md, participants table: row -> (agent id, role). None: not an agent.
MIRA_PARTICIPANTS = {
    "Owner": None,
    "Orchestrator agent": ("orchestrator", "orchestrator"),
    "Claude Code workers": ("claude-worker", "worker"),
    "Codex": ("codex", "worker"),
    "Low-cost model workers": ("low-cost-worker", "worker"),
}
# docs/deployment.md, access matrix, GitHub row: column -> agents, cell -> memory sources
MIRA_MATRIX_COLUMNS = {"Orchestrator": ["orchestrator"], "Coding agents": ["codex"],
                       "Low-cost workers": ["low-cost-worker"]}
MIRA_GITHUB_CELLS = {"Full": ["issue-thread", "repositories"], "Issues only": ["issue-thread"], "None": []}
# Python command lines: (id, mode, file, callers, memory written)
MIRA_PY_CLIS = [
    ("dispatch.probe", "act", "dispatch/poller_probe.py", ["scheduler"], ["issue-thread"]),
    ("evals.runner", "act", "evals/runner/runner.py", ["operator"], ["eval-receipts"]),
    ("evals.check_contract", "observe", "evals/contract/check_contract.py", ["operator"], []),
    ("evals.loop_rule", "observe", "evals/contract/loop_rule.py", ["operator"], []),
    ("evals.paired_accept", "observe", "evals/acceptance/paired_accept.py", ["operator"], []),
    ("evals.calibrate", "observe", "evals/acceptance/calibrate.py", ["operator"], []),
    ("runtime.survival_kernel", "act", "runtime/survival_kernel.py", ["scheduler"], ["kernel-state"]),
    ("release.entrypoint", "act", "release/restricted_entrypoint.py", ["operator"],
     ["release-receipts", "image-config"]),
]
# Python functions: (id, mode, file, definition, callers, memory written)
MIRA_PY_TOOLS = [
    ("evals.receipt.write", "act", "evals/runner/receipt.py", "write", ["runtime"], ["eval-receipts"]),
    ("evals.ledger.append", "act", "evals/acceptance/paired_accept.py", "append_ledger", ["runtime"],
     ["acceptance-ledger"]),
    ("evals.gate.decide", "observe", "evals/acceptance/paired_accept.py", "decide", ["runtime"], []),
    ("evals.loop_rule.round_state", "observe", "evals/contract/loop_rule.py", "round_state", ["runtime"], []),
    ("release.parse_candidate", "observe", "release/release_contract.py", "parse_candidate", ["runtime"], []),
    ("release.authorize", "observe", "release/release_authority.py", "authorize_release", ["runtime"], []),
    ("release.execute_once", "act", "release/restricted_host.py", "execute_once", ["runtime"],
     ["release-receipts", "image-config"]),
    ("bridge.open", "act", "bridge/mira_bridge.py", "Bridge", ["runtime"], ["bridge-folder"]),
]
MIRA_CRITERIA = [
    ("run-gets-configured-model", "process",
     "A run starts with the model and effort the issue's execution config names, and the receipt reports "
     "what actually ran.",
     "dispatch/tests/test_poller_run.py::test_run_gets_model_effort_and_posts_receipt_of_what_actually_ran", True),
    ("one-dispatcher", "process", "While a dispatcher holds the lock, no second dispatcher starts runs.",
     "dispatch/tests/test_poller_run.py::test_live_lock_holder_means_no_second_dispatcher", True),
    ("issue-run-cap", "process",
     "An issue is started at most MAX_RUNS_DAY times in any 24 hours, counted across wake-ups; an issue at "
     "the cap is not started and the probe reports it.",
     "dispatch/tests/test_poller_run.py::test_run_cap_counts_starts_across_wake_ups", True),
    ("receipt-written-once", "process", "An eval receipt is named by the hash of its content and never overwritten.",
     "evals/tests/test_eval_base.py::test_receipt_is_content_addressed_and_never_overwritten", True),
    ("round-complete-by-loop-rule", "outcome",
     "A revision round is complete only when every must-fix criterion passes and every no-regression "
     "criterion still passes; the contract check refuses a verdict whose overall is pass against that rule. "
     "The rule is computed for one verdict; nothing in this repository builds the two sets from the "
     "previous round.",
     "evals/tests/test_loop_rule.py::test_contract_rejects_overall_pass_that_breaks_the_rule", False),
    ("candidate-passes-paired-gate", "outcome",
     "A candidate version replaces the incumbent only when the paired gate's four conditions hold. "
     "The gate is a function; nothing in this repository calls it on a running path.",
     "evals/tests/test_paired_accept.py::test_decide_four_conditions", False),
    ("release-needs-two-signatures", "real_effects",
     "A release is authorized only with a signed build attestation and a separate signed human approval. "
     "The module is not wired into a workflow or a host dispatcher.",
     "release/tests/test_release_authority.py::test_forged_approval_and_same_signer_rejected", False),
    ("release-never-repeats", "real_effects", "An execution with an unknown or successful outcome is never run again.",
     "release/tests/test_release_authority.py::test_executor_never_repeats_unknown_or_successful_effect", True),
    ("supervisor-outlives-app-fault", "process", "An import error in the supervised app does not stop the supervisor.",
     "runtime/tests/test_survival_chaos.py::test_preflight_catches_bad_import", True),
]


def _table(text: str, header_first: str, rel: str) -> list:
    """Rows of the markdown table whose first header cell is `header_first`, as dicts."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells[0] == header_first:
            rows = []
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                rows.append(dict(zip(cells, [c.strip() for c in row.strip().strip("|").split("|")])))
            return rows
    raise Stop(f"{rel}: no table starting with {header_first!r}")


def _worker_command(text: str, rel: str):
    """The worker's command line in the dispatcher: the prompt it is given and the other arguments."""
    m = re.search(r'\( t \$CLAUDE_TIMEOUT "\$CLAUDE" -p "(?P<prompt>.*?)(?<!\\)" \\\n(?P<rest>.*?)\n\s*</dev/null',
                  text, re.S)
    if not m:
        raise Stop(f"{rel}: the worker command line is no longer where it was")
    raw = m.group("prompt")
    head = '$(cat "$D/prompt.md")'
    if not raw.startswith(head):
        raise Stop(f"{rel}: the worker prompt no longer starts with the prompt file")
    body = raw[len(head):]
    if "`" in body or "$(" in body or "\\$" in body or "\\\\" in body:
        raise Stop(f"{rel}: the worker prompt has shell syntax this generator has no rule for")
    template = "$base_prompt" + body.replace('\\"', '"')
    names = sorted(set(re.findall(r"\$\{?([a-z_]+)", template)))
    rest = m.group("rest").rstrip().removesuffix("\\").replace("\\\n", " ")
    if "`" in rest:
        raise Stop(f"{rel}: backquotes in the worker command line")
    rest = rest.replace("$(transcript_days)", "$transcript_days")
    if "$(" in rest:
        raise Stop(f"{rel}: a command substitution in the worker command line with no rule")
    argv = ["$claude", "-p", "$prompt"] + shlex.split(rest)
    line = text[:m.start()].count("\n") + 1
    return template, names, argv, line


def gen_mira(repo: Path) -> dict:
    rel = "dispatch/poller.sh"
    poller = need(repo, rel, 'D="${POLLER_DIR:-$HOME/.claude/claude-issue-poller}"', 'SKIP="$D/skip"',
                  'LOG="$D/run.log"', 'LOGS="$D/logs"', 'LOCK="$D/lock"', '> "$out" 2>&1',
                  "${CLAUDE_PROJECTS:-$HOME/.claude/projects/", 'STARTS="$D/starts"',
                  'cat "$D/max-runs-day"', "$(( $(date +%s) - 86400 ))",
                  'if [ "$cap" -gt 0 ] && [ "$n" -ge "$cap" ]; then run_cap')
    launch = need(repo, "dispatch/launch.sh", '"$H/hold"', "run.sh.rev", "merging a pull request")
    num = {n: shell_var(poller, n, rel) for n in (
        "MAX_PAR", "MAX_RUNS", "MAX_RUNS_DAY", "POLL_EVERY", "MIN_SCAN_GAP", "TICK", "GH_TIMEOUT", "CLAUDE_TIMEOUT",
        "SEARCH_LIMIT", "CACHE_MAX_MIN", "TRANSCRIPT_DAYS")}
    template, names, argv, line = _worker_command(poller, rel)
    expected = {"base_prompt", "ref", "reason", "model", "effort", "src", "notes", "how"}
    if set(names) != expected:
        raise Stop(f"{rel}: the worker prompt reads {sorted(names)}, expected {sorted(expected)}")
    variables = sorted({n for part in argv for n in re.findall(r"\$\{?([A-Za-z_]+)", part)})
    at = argv.index("--allowedTools")
    allowed = argv[at + 1:]
    if any(a.startswith("--") for a in allowed):
        raise Stop(f"{rel}: an option follows --allowedTools; the tool list is no longer last")
    unknown = [a for a in allowed if a not in MIRA_WORKER_TOOLS]
    if unknown:
        raise Stop(f"{rel}: the worker is allowed tools this generator has no rule for: {unknown}")
    permission_mode = argv[argv.index("--permission-mode") + 1]
    m = re.search(r'(\{"fable": "[^}]+\}) as \$ids', poller)
    d = re.search(r'\["(claude-[a-z0-9-]+)", "(low|medium|high)", "default"', poller)
    if not (m and d):
        raise Stop(f"{rel}: the model table or the default model is no longer where it was")
    aliases, default_model, default_effort = json.loads(m.group(1)), d.group(1), d.group(2)

    def tool_id(name):
        inner = re.fullmatch(r"Bash\(([a-z0-9]+):\*\)", name)
        return "worker.bash." + inner.group(1) if inner else "worker." + name.lower()

    tools = [I("hurm.tooluse.whitelist", tool=tool_id(a), mode=MIRA_WORKER_TOOLS[a], callers=["claude-worker"],
               entrypoint={"kind": "builtin", "ref": a, "file": rel, "line": line},
               parameters=[], writes=sorted(set(MIRA_TOOL_RIGHTS.get(a, {}).get("write", []))),
               readback=NO_READBACK, timeout_s=None) for a in allowed]
    poller_env = shell_env_defaults(poller)
    launch_env = shell_env_defaults(launch)
    flags = sorted(set(re.findall(r'\[ -[zn] "\$([A-Z_]+)" \]', poller))
                   - set(re.findall(r"\b([A-Z_]+)=", re.sub(r"^\s*#.*$", "", poller, flags=re.M))))
    tools.append(cmd_tool(repo, "dispatch.poller", "delegate", rel, [rel], sorted(set(poller_env) | set(flags)),
                          ["scheduler"], ["poller-state", "poller-log", "run-logs", "issue-thread"]))
    tools.append(cmd_tool(repo, "dispatch.launch", "act", "dispatch/launch.sh", ["dispatch/launch.sh"],
                          sorted(launch_env), ["scheduler"], ["poller-log"]))
    for tid, mode, prel, callers, writes in MIRA_PY_CLIS:
        tools.append(cmd_tool(repo, tid, mode, prel, ["python3", prel], argparse_options(Py(repo, prel)),
                              callers, writes))
    for tid, mode, prel, name, callers, writes in MIRA_PY_TOOLS:
        tools.append(py_tool(Py(repo, prel), tid, mode, name, callers, writes))

    # the worker's rights follow from the tools on its command line
    rights = {"read": {"worker-prompt"}, "write": set()}
    for a in allowed:
        for side in ("read", "write"):
            rights[side] |= set(MIRA_TOOL_RIGHTS.get(a, {}).get(side, []))
    if "--session-id" in argv:
        rights["write"].add("transcripts")
    inputs = {n: I("agents.steps.inputs", **{"from": "memory:worker-prompt" if n == "base_prompt" else f"var:{n}",
                                             "render": "text"}) for n in sorted(expected)}
    worker = I("agents", id="claude-worker", role="worker", pool=num["MAX_PAR"], in_extract=True,
               runtime={"kind": "cli", "argv": argv, "variables": variables, "timeout_s": num["CLAUDE_TIMEOUT"],
                        "permission_mode": permission_mode},
               model={"policy": "per_assignment", "prefer": [default_model], "entrypoint": f"{rel}:exec_cfg"},
               system_prompt=None,
               steps={"run": I("agents.steps", prompt="worker.run", inputs=inputs, temperature=None,
                               response={"format": "text", "strip_code_fence": False}, writes=None,
                               on_error={"store": None})},
               tools=[tool_id(a) for a in allowed],
               memory={k: sorted(v) for k, v in rights.items()})

    # the content agent: one container per tick, its rights are its mounts
    units = [unit(repo, str(p.relative_to(repo))) for p in sorted((repo / "release/units").iterdir())]
    creator_unit = next(u for u in units if u["id"] == "mira-creator.service")
    cargv = shlex.split(creator_unit["command"])
    creator_memory, cread, cwrite = [], [], []
    for i, tok in enumerate(cargv):
        if tok != "--mount":
            continue
        f = dict(p.split("=", 1) if "=" in p else (p, True) for p in cargv[i + 1].split(","))
        mid = "creator" + f["dst"].replace("/", ".")
        ro = bool(f.get("readonly"))
        creator_memory.append(mem(mid, "state", "file" if "." in Path(f["src"]).name else "directory",
                                  "external" if ro else "direct", ref=f["src"]))
        cread.append(mid)
        if not ro:
            cwrite.append(mid)
    if not creator_memory or "--read-only" not in cargv:
        raise Stop("release/units/mira-creator.service: the container is no longer read-only with bind mounts")
    creator = I("agents", id=cargv[cargv.index("--name") + 1], role="worker", pool=1, in_extract=False,
                runtime={"kind": "cli", "argv": cargv,
                         "variables": sorted({n for p in cargv for n in re.findall(r"\$\{([A-Z_]+)\}", p)}),
                         "timeout_s": creator_unit["timeout_s"], "permission_mode": None},
                model={"policy": "unknown", "prefer": [], "entrypoint": None},
                system_prompt=None, steps={}, tools=[], memory={"read": cread, "write": cwrite})

    # the other participants, as the coordination document and the access matrix list them
    parts = _table(need(repo, "docs/coordination.md"), "Participant", "docs/coordination.md")
    for row in parts:
        if row["Participant"] not in MIRA_PARTICIPANTS:
            raise Stop(f"docs/coordination.md: a participant this generator has no rule for: {row['Participant']}")
    matrix = _table(need(repo, "docs/deployment.md"), "Resource", "docs/deployment.md")
    github = next((r for r in matrix if r["Resource"] == "GitHub"), None)
    shell = next((r for r in matrix if r["Resource"] == "Production: shell"), None)
    if github is None or shell is None:
        raise Stop("docs/deployment.md: the access matrix has no GitHub or production shell row")
    granted = {}
    for col, ids in MIRA_MATRIX_COLUMNS.items():
        if github.get(col) not in MIRA_GITHUB_CELLS:
            raise Stop(f"docs/deployment.md: GitHub access {github.get(col)!r} for {col} has no rule")
        for aid in ids:
            granted[aid] = MIRA_GITHUB_CELLS[github[col]]
    if github.get("Coding agents") != "Full" or not {"issue-thread", "repositories"} <= rights["write"]:
        raise Stop("the worker's tools and the access matrix no longer agree on GitHub access")
    others = []
    for row in parts:
        spec = MIRA_PARTICIPANTS[row["Participant"]]
        if spec is None or spec[0] == "claude-worker":
            continue
        pool = re.search(r"up to (\d+) concurrent", row["Where it runs"])
        others.append(I("agents", id=spec[0], role=spec[1], pool=int(pool.group(1)) if pool else None,
                        in_extract=False, runtime={"kind": "external"},
                        model={"policy": "unknown", "prefer": [], "entrypoint": None},
                        system_prompt=None, steps={}, tools=[],
                        memory={"read": list(granted[spec[0]]), "write": list(granted[spec[0]])}))
    agents = [worker, creator] + others

    kernel = need(repo, "runtime/survival_kernel.py", "KERNEL_STATE_DIR")
    kernel_limits = {"kernel_" + k.group(1).lower(): int(k.group(3)) for k in re.finditer(
        r'^([A-Z_]+) = int\(os\.environ\.get\("(KERNEL_[A-Z_]+)", "(\d+)"\)\)', kernel, re.M)}
    if not kernel_limits:
        raise Stop("runtime/survival_kernel.py: no numeric settings found")
    gate = Py(repo, "evals/acceptance/paired_accept.py")
    gate_limits = {"acceptance_" + n.lower(): gate.const(n) for n in (
        "PARENT_RUNS", "CANDIDATE_RUNS", "MIN_NET", "DEFAULT_MARGIN", "MAX_G", "MAX_SUBGROUP_G", "MAX_STEPS")}
    authority = Py(repo, "release/release_authority.py")
    entry = Py(repo, "release/restricted_entrypoint.py")
    host = Py(repo, "release/restricted_host.py")
    policy_path = re.search(r"^POLICY = Path\('([^']+)'\)", entry.text, re.M)
    state_path = re.search(r"^STATE = Path\('([^']+)'\)", entry.text, re.M)
    image_conf = re.search(r"^SHARED_CONFIG = Path\('([^']+)'\)", host.text, re.M)
    if not (policy_path and state_path and image_conf):
        raise Stop("release/: the policy, state or image configuration path is no longer a module constant")
    need(repo, "evals/runner/receipt.py", "'xb'", "index.jsonl")
    need(repo, "release/release_receipts.py", "sqlite3.connect(path")
    pdir = poller_env["POLLER_DIR"]

    memory = [
        mem("worker-prompt", "definitions", "file", "external", env="POLLER_DIR", default=pdir + "/prompt.md"),
        mem("issue-thread", "log", "service", "direct", ref="github:issues",
            readers=["dispatch.poller", "dispatch.probe", "evals.runner"]),
        mem("repositories", "state", "git", "reviewed_merge", ref="github:repositories"),
        mem("workspace", "workspace", "directory", "direct", ref="working directory of the run"),
        mem("poller-state", "state", "directory", "direct", env="POLLER_DIR", default=pdir,
            readers=["dispatch.poller", "dispatch.probe"]),
        mem("poller-log", "log", "file", "append", env="POLLER_DIR", default=pdir + "/run.log",
            readers=["dispatch.probe"]),
        mem("run-logs", "log", "directory", "direct", env="POLLER_DIR", default=pdir + "/logs"),
        mem("transcripts", "log", "directory", "append", env="CLAUDE_PROJECTS",
            default="$HOME/.claude/projects/<working directory>", readers=["dispatch.poller"]),
        mem("eval-receipts", "log", "directory", "write_once_content_addressed", ref="--out of evals.runner",
            readers=["evals.runner"]),
        mem("acceptance-ledger", "log", "file", "append", ref="ledger argument of evals.paired_accept",
            readers=["evals.paired_accept", "evals.gate.decide"]),
        mem("trust-policy", "definitions", "file", "external", ref=policy_path.group(1),
            readers=["release.entrypoint"]),
        mem("release-receipts", "log", "database", "insert", ref=state_path.group(1),
            readers=["release.entrypoint", "release.execute_once"]),
        mem("image-config", "state", "file", "direct", ref=image_conf.group(1),
            readers=["release.execute_once"]),
        mem("kernel-state", "state", "directory", "direct", env="KERNEL_STATE_DIR",
            readers=["runtime.survival_kernel"]),
        mem("bridge-folder", "state", "directory", "direct", ref="bridge_dir argument of bridge.open",
            readers=["bridge.open"]),
    ] + creator_memory

    return close({
        "name": "mira",
        "source": {"repository": "awei-git/mira-architecture", **commit_of(repo),
                   "generator": "tools/gen_project_json.py mira"},
        "input": {
            "goal": MIRA_GOAL,
            "criteria": [criterion(repo, *c) for c in MIRA_CRITERIA],
            "scope": {
                "may_read": [x["id"] for x in memory],
                "may_write": sorted({w for t in tools for w in t["writes"]} | rights["write"] | set(cwrite)),
                "out_of_bounds": [I("input.scope.out_of_bounds", id="production-shell", setting=shell["Resource"],
                                    value={k: v for k, v in shell.items() if k != "Resource"})],
            },
            "budget": {
                "lines": [
                    budget("time", "worker run", num["CLAUDE_TIMEOUT"], "s"),
                    budget("time", "github call", num["GH_TIMEOUT"], "s"),
                    budget("time", "content agent tick", creator_unit["timeout_s"], "s"),
                    budget("attempts", "runs of one issue per wake-up", num["MAX_RUNS"], "runs"),
                    budget("attempts", "runs of one issue in any 24 hours", num["MAX_RUNS_DAY"], "runs"),
                    budget("concurrency", "worker runs at once", num["MAX_PAR"], "runs"),
                    budget("tokens", "run", None, "tokens"),
                    budget("money", "run", None, "usd"),
                ],
                "on_warning": [], "on_hard_cap": "runtime_stops", "widen_authority": "owner",
            },
        },
        "hurm": {
            "human": {
                "authorities": [I("hurm.human.authorities", id="owner", holds=[
                    "direction", "authorization", "correction", "pause_stop", "rubric", "adopt_rollback"])],
                "gates": [
                    I("hurm.human.gates", id="dispatcher-change", mechanism="pull_request_merge",
                      authority="owner", enforced_by="dispatch/launch.sh"),
                    I("hurm.human.gates", id="dispatcher-hold", mechanism="file_flag", authority="owner",
                      enforced_by="dispatch/launch.sh"),
                    I("hurm.human.gates", id="issue-skip", mechanism="file_flag", authority="owner",
                      enforced_by="dispatch/poller.sh"),
                    I("hurm.human.gates", id="release-approval", mechanism="signature", authority="owner",
                      enforced_by=authority.entry("authorize_release")),
                ],
            },
            "tooluse": {"whitelist": tools, "on_unlisted": "refused_by_runtime"},
            "runtime": {
                "clients": [I("hurm.runtime.clients", id="claude-cli", provider="claude-code-cli", entrypoint=None,
                              requires={"env": None, "binary": poller_env["CLAUDE"]}, model=default_model,
                              model_env=None, aliases=aliases, effort=default_effort, max_tokens=None,
                              temperature_default=None, timeout_s=num["CLAUDE_TIMEOUT"],
                              retry={"attempts": 1, "on": [], "wait": None})],
                "clients_factory": None,
                "routing": {"default": [default_model]},
                "scheduler": units,
                "timeouts": {"worker_run_s": num["CLAUDE_TIMEOUT"], "github_call_s": num["GH_TIMEOUT"],
                             "approval_max_age_s": authority.const("MAX_APPROVAL_AGE")},
                "limits": {"worker_runs_at_once": num["MAX_PAR"], "runs_per_issue_per_wake": num["MAX_RUNS"],
                           "runs_per_issue_per_day": num["MAX_RUNS_DAY"],
                           "poll_every_s": num["POLL_EVERY"], "min_scan_gap_s": num["MIN_SCAN_GAP"],
                           "tick_s": num["TICK"], "search_limit": num["SEARCH_LIMIT"],
                           "cache_max_min": num["CACHE_MAX_MIN"], "transcript_days": num["TRANSCRIPT_DAYS"],
                           **kernel_limits, **gate_limits},
                "environment": {k: v for k, v in sorted({**launch_env, **poller_env}.items()) if not v.isdigit()},
                "seed": None,
                "config_version": {"kind": "file", "ref": "$POLLER_HOME/run.sh.rev"},
            },
            "memory": {"sources": memory},
        },
        "protected_criteria": {
            "owner": "owner",
            "items": ["round-complete-by-loop-rule", "candidate-passes-paired-gate", "receipt-written-once",
                      "release-needs-two-signatures"],
            "instruments": files(repo, "evals/schema/verdict.schema.json", "evals/contract/loop_rule.py",
                                 "evals/acceptance/paired_accept.py", "evals/runner/receipt.py",
                                 "release/release_authority.py"),
        },
        "prompts": {"syntax": "shell-template",
                    "texts": {"worker.base": prompt(None, "$POLLER_DIR/prompt.md", in_extract=False),
                              "worker.run": prompt(template, rel)}},
        "agents": agents,
        "flow": [I("flow", id="run", op="agent_step", agents=["claude-worker"], step="run", args={},
                   mode="parallel", optional=False, on_error="log_and_continue")],
        "lifecycle": {"revise_max": num["MAX_RUNS"], "improve_n": gate.const("MAX_STEPS")},
        "interactions": {"assembly": "manager-led", "fan_out_max": num["MAX_PAR"],
                         "wait_max_s": num["CLAUDE_TIMEOUT"], "failed_assignment": "recover"},
        "output": {"entrypoint": rel, "payload": {"exit_code": "$agent.returncode", "session": "$var.sid"}},
    })


# --- output -----------------------------------------------------------------------------------


def dump(doc) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("which", choices=["tetra", "mira", "all"])
    ap.add_argument("--repo", type=Path)
    ap.add_argument("--tetra", type=Path)
    ap.add_argument("--mira", type=Path)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    repos = {"tetra": a.tetra, "mira": a.mira}
    if a.which != "all":
        repos = {a.which: a.repo or repos[a.which]}
    bad = 0
    for name, repo in repos.items():
        if repo is None:
            raise Stop(f"no repository given for {name}")
        text = dump({"tetra": gen_tetra, "mira": gen_mira}[name](repo.resolve()))
        if a.check:
            same = OUT[name].exists() and OUT[name].read_text() == text
            print(f"{'ok  ' if same else 'DIFF'} {OUT[name].relative_to(ROOT)}")
            bad += not same
        else:
            OUT[name].write_text(text)
            print(f"wrote {OUT[name].relative_to(ROOT)} ({len(text)} bytes)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
