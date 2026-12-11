"""Load a project file (framework/project-file.md) and the agent bindings it names.

The prototype reads the same schema `tools/check_samples.py` checks. It adds a few fields the
schema leaves open, all marked "prototype" in docs/prototype.md: `test` on a criterion, `config`
on a whitelisted tool, `path` on a memory source, `method`/`task`/`definition` on a binding's
stages, and a top-level `prototype:` block (entry agent, seeded definitions, case-law seed).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .records import BindingError, fingerprint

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
