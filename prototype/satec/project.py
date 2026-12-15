"""Load a project file (framework/project-file.md) and the agent bindings it names.

The prototype reads the same schema `tools/check_samples.py` checks. It adds a few fields the
schema leaves open, all marked "prototype" in docs/prototype.md: `test` on a criterion, `config`
on a whitelisted tool, `path` on a memory source, `method`/`task`/`definition` on a binding's
stages, and a top-level `prototype:` block (entry agent, seeded definitions, case-law seed).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .engine.records import BindingError, fingerprint

ROLES = ("worker", "orchestrator", "evaluator", "evolver")
CHECKS = ("outcome", "process", "real_effects")


@dataclass
class BudgetLine:
    dimension: str                   # money | time | tokens | attempts
    warning: float
    hard_cap: float


@dataclass
class Project:
    path: Path
    raw: dict
    bindings: dict = field(default_factory=dict)   # agent id -> binding dict
    doc: dict | None = None                        # a JSON project file as written (from_template)

    @property
    def root(self) -> Path:
        return self.path.parent

    @property
    def name(self) -> str:
        return self.raw["name"]

    @property
    def goal(self) -> str:
        return self.raw["input"]["goal"].strip()

    @property
    def criteria(self) -> list:
        return self.raw["input"]["criteria"]

    @property
    def scope(self) -> dict:
        return self.raw["input"]["scope"]

    @property
    def hurm(self) -> dict:
        return self.raw["hurm"]

    @property
    def protected(self) -> set:
        pc = self.raw.get("protected_criteria") or {}
        return set(pc.get("items") or []) | set(pc.get("instruments") or [])

    @property
    def lifecycle(self) -> dict:
        return self.raw.get("lifecycle") or {}

    @property
    def interactions(self) -> dict:
        return self.raw.get("interactions") or {}

    @property
    def proto(self) -> dict:
        return self.raw.get("prototype") or {}

    @property
    def agents(self) -> list:
        return self.raw["agents"]

    def fingerprint(self) -> str:
        return fingerprint(self.raw)

    def budget_lines(self) -> list:
        return [BudgetLine(ln["dimension"], parse_amount(ln["dimension"], ln["warning"]),
                           parse_amount(ln["dimension"], ln["hard_cap"]))
                for ln in self.raw["input"]["budget"]["lines"]]

    def read(self, path: Path):
        """A reference file the project names: YAML parsed, anything else as text."""
        return yaml.safe_load(path.read_text()) if path.suffix in (".yaml", ".yml") else path.read_text()

    def resolve(self, rel: str) -> Path:
        return (self.root / rel).resolve()


def parse_amount(dimension: str, value) -> float:
    """'$0.05' -> 0.05; '30s' / '2m' / '1h' -> seconds; plain numbers pass through."""
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if dimension == "money":
        return float(s.lstrip("$"))
    if dimension == "time":
        m = re.fullmatch(r"([\d.]+)\s*([smh]?)", s)
        if not m:
            raise BindingError(f"cannot read time budget {value!r}")
        return float(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[m.group(2)]
    return float(s)


REQUIRED = [
    "input.goal", "input.criteria", "input.scope", "input.budget.lines",
    "input.budget.widen_authority", "hurm.human.authorities", "hurm.tooluse.whitelist",
    "hurm.runtime.model", "hurm.runtime.config_version", "hurm.runtime.seed",
    "hurm.runtime.temperature", "hurm.memory.sources", "protected_criteria.owner", "agents",
    "lifecycle.revise_max", "lifecycle.improve_n", "output.writeback.approval",
]


def _get(d, dotted):
    for part in dotted.split("."):
        if not isinstance(d, dict) or part not in d:
            return None
        d = d[part]
    return d


def load_project(path) -> Project:
    """Read and minimally validate a project file. Create refuses malformed input (core §3.1)."""
    path = Path(path).resolve()
    raw = yaml.safe_load(path.read_text())
    if not isinstance(raw, dict) or raw.get("sate_c") != 1 or raw.get("kind") != "project":
        raise BindingError(f"{path}: not a SATE.C v1 project file")
    missing = [k for k in REQUIRED if _get(raw, k) in (None, "", [])]
    if missing:
        raise BindingError(f"{path}: missing {', '.join(missing)}")
    for c in raw["input"]["criteria"]:
        if c.get("check") not in CHECKS:
            raise BindingError(f"criterion {c.get('id')}: check must be one of {CHECKS}")
    if raw["hurm"]["tooluse"].get("on_unlisted") != "block_log_hold":
        raise BindingError("hurm.tooluse.on_unlisted must be block_log_hold")
    proj = Project(path=path, raw=raw)
    humans = {a["id"] for a in raw["hurm"]["human"]["authorities"]}
    if raw["input"]["budget"]["widen_authority"] not in humans:
        raise BindingError("only a human may widen the budget (widen_authority)")
    hit = proj.protected & set(raw["input"]["scope"].get("may_write") or [])
    if hit:
        raise BindingError(f"protected criteria in may_write: {sorted(hit)}")
    for a in raw["agents"]:
        if a.get("role") not in ROLES:
            raise BindingError(f"agent {a.get('id')}: role must be one of {ROLES}")
        bpath = proj.resolve(a["binding"])
        b = yaml.safe_load(bpath.read_text())
        if b.get("role") != a["role"]:
            raise BindingError(f"agent {a['id']}: binding role {b.get('role')} != {a['role']}")
        proj.bindings[a["id"]] = b
    return proj


# ---------------------------------------------------------------------- the JSON template

# The names a criterion's machine test may be given (satec/engine/methods.py run_criteria).
EVIDENCE = ("candidate", "workspace", "before", "tool_calls", "whitelist", "run")


def from_template(doc: dict, path) -> Project:
    """Bind a JSON project file (framework/project.template.json) for the role engine.

    The file keeps its own form in `Project.doc`; `Project.raw` holds what the engine reads,
    in the names the YAML form uses, so one engine runs both. Every agent gets the binding its
    role gives by default (framework/bindings.md §1): its stage methods run the agent's prompt
    steps, its tools are the ones the file lists for it, its memory rights are the file's.

    Only what the template states is bound. A budget line is enforced by Runtime's budget when
    its scope is the whole run; a line scoped to one call, one check or one attempt is held by
    the timeout or limit of that call, which the template states separately."""
    path = Path(path).resolve()
    rt = doc["hurm"]["runtime"]
    tools = {t["tool"]: t for t in doc["hurm"]["tooluse"]["whitelist"]}

    def criterion(c):
        out = {"id": c["id"], "check": c["check"], "text": c["statement"]}
        t = c["test"]
        if t["kind"] == "tool" and t["ref"] in tools:
            names = [p["name"] for p in tools[t["ref"]]["parameters"]]
            out["test"] = {"tool": t["ref"], "args": {n: f"${n}" for n in names if n in EVIDENCE}}
        return out

    gates = {g["id"]: g for g in doc["hurm"]["human"]["gates"]}

    def wait_s(t):
        """A judgment point waits as long as its gate says (and a little longer, so the gate's
        own timeout action applies first); any other tool, as long as the file says."""
        ref = t["entrypoint"]["ref"] or ""
        if t["entrypoint"]["kind"] == "builtin" and ref.startswith("human:"):
            return float((gates.get(ref[6:]) or {}).get("timeout_s") or 86400) + 30
        return t["timeout_s"]

    lines = [{"dimension": ln["dimension"],
              "warning": ln["hard_cap"] if ln["warning"] is None else ln["warning"],
              "hard_cap": ln["hard_cap"]}
             for ln in doc["input"]["budget"]["lines"]
             if ln["scope"] == "run" and ln["hard_cap"] is not None]
    cfg = rt["config_version"]
    raw = {
        "sate_c": 1, "kind": "project", "name": doc["name"],
        "input": {"goal": doc["input"]["goal"], "criteria": [criterion(c) for c in doc["input"]["criteria"]],
                  "scope": doc["input"]["scope"],
                  "budget": {"lines": lines, "widen_authority": doc["input"]["budget"]["widen_authority"]}},
        "hurm": {
            "human": {"authorities": doc["hurm"]["human"]["authorities"],
                      "gates": doc["hurm"]["human"]["gates"]},
            "tooluse": {"whitelist": [{"tool": t["tool"], "mode": t["mode"],
                                       "config": {"timeout_s": wait_s(t)} if wait_s(t) else {}}
                                      for t in tools.values()],
                        "on_unlisted": doc["hurm"]["tooluse"]["on_unlisted"]},
            "runtime": {"model": {"name": "clients", "version": fingerprint(rt["clients"]),
                                  "family": "", "provider": "clients"},
                        "config_version": f"{cfg['kind']}:{cfg['ref']}" if cfg["ref"] else cfg["kind"],
                        "seed": rt["seed"] or 0, "temperature": 0,
                        "timeouts": {"external_call_s": rt["timeouts"].get("tool_s") or 60}},
            "memory": {"sources": [{"id": s["id"], "form": s["form"], "read": True,
                                    "write": "local" if s["locator"]["kind"] == "run" else "none"}
                                   for s in doc["hurm"]["memory"]["sources"]]},
        },
        "protected_criteria": doc["protected_criteria"],
        "agents": [{"id": a["id"], "role": a["role"], "binding": f"{path.name}#agents/{a['id']}",
                    "pool": a["pool"] or 1} for a in doc["agents"]],
        "lifecycle": {"revise_max": doc["lifecycle"]["revise_max"] or 3,
                      "improve_n": doc["lifecycle"]["improve_n"] or 1},
        "interactions": {k: v for k, v in doc["interactions"].items() if v is not None},
        "output": {"writeback": {"approval": doc["protected_criteria"]["owner"]}},
        "prototype": {},
    }
    from .execjson import single_agent
    proj = Project(path=path, raw=raw, doc=doc)
    single = single_agent(doc)
    for a in doc["agents"]:
        proj.bindings[a["id"]] = template_binding(a, single)
    return proj


def template_binding(agent: dict, single: bool = False) -> dict:
    """The binding a template agent gets from its role (framework/bindings.md §1): the five
    stages, the version locks, its own tools and memory rights. Act runs the agent's prompt
    step; Eval reads the stored reply back (I-13). The one agent of a file it runs alone
    (`single`) has the whole flow as its Act and the criteria's instruments as its Eval."""
    from .engine.roles import ROLES as SPECS
    r = SPECS[agent["role"]]
    return {
        "role": agent["role"],
        "stages": {"create": {"binds": ["model_version", "config_version", "seed", "temperature"]},
                   "act": {"method": "run_plan" if single else "prompt_step"},
                   "eval": {"method": "check_plan" if single else "check_reply"},
                   "improve": {"method": "none"}, "adopt_change": {}},
        "hurm": {"tooluse": {"allow": list(agent["tools"]), "deny": []},
                 "memory": {"read": list(agent["memory"]["read"]),
                            "write": {"items": list(agent["memory"]["write"])}}},
        "authority": {"writes_candidate": r.writes_candidate, "changes_to_human": r.changes_to_human,
                      "writes_governed_memory_via": "adopt_change"},
    }


# ====================================================================== a system from a file


def provider_for(project):
    from .provider import StubProvider
    m = project.hurm["runtime"]["model"]
    if m.get("provider", "stub") == "stub":
        p = StubProvider(version=str(m["version"]))
        if m["name"] != p.name:
            raise BindingError(f"the stub provider is {p.name!r}; the project pins {m['name']!r}")
        return p
    raise BindingError(f"provider {m.get('provider')!r} is not wired in this prototype; a real "
                       "model is chosen by the environment (SATEC_PROVIDER, satec/provider.py)")


def bind_external(project, provider, timeout_s: str | None) -> str:
    """Put the environment's model in the project's model line before anything binds it, so
    Create pins (and the probe stamps) the model that will answer. The stub's made-up price
    goes with it: a real model's cost comes from its own call record."""
    rt = project.hurm["runtime"]
    was = rt["model"]
    rt["model"] = {"name": provider.name, "version": provider.version,
                   "provider": provider.transport.name, "family": provider.family}
    if timeout_s:
        rt.setdefault("timeouts", {})["external_call_s"] = float(timeout_s)
    # the transport gives up when Runtime does, so an abandoned call does not run on unseen
    provider.transport.timeout_s = float((rt.get("timeouts") or {}).get("external_call_s", 60))
    return (f"[U] model from the environment: {provider.name}@{provider.version} (family "
            f"{provider.family}) in place of the project's {was['name']}@{was['version']}"
            + (f"; model calls time out at {float(timeout_s):g}s" if timeout_s else ""))


def open_system(project, state_dir, human=None, provider=None, emit=print, parent=None):
    """A YAML project file, loaded and bound into the engine's System. The model is the
    environment's (SATEC_PROVIDER) if it names one, else the project's own stub. A system
    called as a tool (`parent`) shares its caller's human, with its own authorities."""
    from .audit import audit
    from .engine.system import System
    from .provider import provider_from_env
    project = project if isinstance(project, Project) else load_project(project)
    if parent is not None:
        human = parent.human.scoped(project.hurm["human"]["authorities"])
    if provider is None:
        provider = provider_from_env()
        if provider is not None:
            emit(bind_external(project, provider, os.environ.get("SATEC_TIMEOUT_S")))
        else:
            provider = provider_for(project)
    return System(project, state_dir, human=human, provider=provider, emit=emit,
                  open_system=open_system, auditor=audit)
