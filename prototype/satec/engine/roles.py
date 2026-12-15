"""Four roles, one core (framework/bindings.md).

A role is data: what it owns, what it may write, how it stops, and which stage methods it binds
by default. There is no Worker class, Orchestrator class, Evaluator class or Evolver class. Every
agent is a `satec.engine.core.Agent`; the role only changes the binding (P2 §Specializations: "Branching,
retry rules, stopping conditions, and handoffs can differ without adding new lifecycle stages").

The `stages` column quotes what each stage means for the role (AP table 02 / P2 "The four roles
through SATE.C"). The methods named in `default_methods` live in satec/engine/methods.py.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RoleSpec:
    name: str
    owns: str
    writes_candidate: bool           # may it write the work product? (Evaluator: never, I-8)
    act_tools: bool                  # may it hold `act`-mode tools at all?
    writeback_kind: str              # its governed writes go through Adopt change as this kind
    changes_to_human: str            # none | recommend_only (I-14)
    stops_with: tuple
    admits: str                      # the assignment kind its interface admits
    stages: dict                     # what Input / Act / Eval / Improve / Output mean here
    default_methods: dict            # stage -> method name in satec.engine.methods


ROLES = {
    "worker": RoleSpec(
        name="worker", owns="the task artifact", writes_candidate=True, act_tools=True,
        writeback_kind="run-writeback", changes_to_human="none",
        stops_with=("result", "partial_work", "blockers"), admits="task",
        stages={"input": "task, requirements, relevant memory",
                "act": "research, write, code, use tools",
                "eval": "requirements, process and actual effects",
                "improve": "skills and working methods",
                "output": "task artifact"},
        default_methods={"act": "produce", "eval": "check_criteria", "improve": "none"},
    ),
    "orchestrator": RoleSpec(
        name="orchestrator", owns="bounded coordination", writes_candidate=True, act_tools=True,
        writeback_kind="run-writeback", changes_to_human="none",
        stops_with=("integrated_result", "partial_work", "blockers"), admits="goal",
        stages={"input": "goal, constraints, team state",
                "act": "plan, assign, collect, combine",
                "eval": "goal coverage, conflicts and combined effects",
                "improve": "planning and delegation methods",
                "output": "combined result and decisions"},
        default_methods={"act": "coordinate", "eval": "check_combined", "improve": "delegate_target"},
    ),
    "evaluator": RoleSpec(
        name="evaluator", owns="a judgment", writes_candidate=False, act_tools=False,
        writeback_kind="run-writeback", changes_to_human="none",
        stops_with=("verdict", "rejection", "abstention"), admits="candidate",
        stages={"input": "candidate, criteria, references",
                "act": "inspect, test, form verdict",
                "eval": "evidence supports verdict; uncertainty explicit",
                "improve": "evaluation methods and calibration",
                "output": "verdict or abstention with evidence"},
        default_methods={"act": "judge", "eval": "check_judgment", "improve": "none"},
    ),
    "evolver": RoleSpec(
        name="evolver", owns="proposals through the adoption route", writes_candidate=False,
        act_tools=False, writeback_kind="reusable-change", changes_to_human="recommend_only",
        stops_with=("adopted_version", "proposal_to_owner", "no_gain"), admits="target",
        stages={"input": "target, history, improvement goal",
                "act": "diagnose, propose change",
                "eval": "benefit, regressions and cost against baseline",
                "improve": "its own improvement methods",
                "output": "versioned proposal and comparison evidence"},
        default_methods={"act": "propose", "eval": "compare_baseline", "improve": "none"},
    ),
}
