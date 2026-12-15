#!/usr/bin/env python3
"""Write architect/project.json, the architect's project file, from the one template.

    python architect/make.py            write it
    python architect/make.py --check    exit 1 when the file on disk differs from what this writes

The architect is one agent with one SATE lifecycle (docs/architect.md §4). Its prompts are the
files in architect/prompts/; the form it writes in is docs/builder.md §2 to §6, and its example
package is prototype/examples/packages/storefront-sale, in its text form. Both are copied into the file as constant
memory sources, so a run reads exactly what was checked. Edit those files, then run this.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "prototype"))
from satec.flow import KEEP_DELIVERED  # noqa: E402
from satec.package import assignment, check_models, pack  # noqa: E402
OWNER = "owner"
# the architect's model and effort: one file, architect/models.json, in the same form as a package's
# runtime/models.json (satec.package.check_models); edit it and run this script again
MODELS = json.loads((HERE / "models.json").read_text())
_BAD = check_models(MODELS, ["architect"], "architect/models.json")
if _BAD:
    raise SystemExit("; ".join(_BAD))
MODEL = assignment(MODELS)["agents"].get("architect", MODELS["default"])


def form_text() -> str:
    text = (ROOT / "docs" / "builder.md").read_text()
    start, end = text.index("## 2. The form of the package"), text.index("## 7. Blind proof")
    return text[start:end].strip() + "\n"


def source(sid, form, kind, default=None, readers=(), writers=()):
    return {"id": sid, "form": form, "locator": {"kind": kind, "ref": None, "env": None, "default": default},
            "write": "direct" if kind == "run" else "none", "readers": list(readers), "writers": list(writers)}


def inp(frm, render="text", select=None, missing=None, call=None):
    return {"from": frm, "select": select, "missing": missing, "render": render, "indent": 2 if render == "json" else None,
            "default": None, "call": call}


# The systems the person points to (run variable `systems`, optional): what the architect reads of each
SYSTEMS = inp("var:systems", "call", missing="", call="architect_tools:describe_systems")


def step(prompt, inputs, writes, fmt):
    return {"prompt": prompt, "inputs": inputs, "temperature": None,
            "response": {"format": fmt, "strip_code_fence": fmt == "json"}, "writes": writes,
            "on_error": {"store": None, "record": {"client": "{client}", "error": "{error_class}"}}}


def tool(name, mode, contract, ref, params, writes=(), readback=None, timeout_s=None, optional=()):
    kind = "builtin" if ref.startswith("human:") else "python"
    return {"tool": name, "mode": mode, "contract": contract, "callers": ["architect"],
            "entrypoint": {"kind": kind, "ref": ref, "argv": [], "file": None, "line": None},
            "parameters": [{"name": p, "required": True, "keyword_only": False, "default": None,
                            "default_source": None} for p in params]
                          + [{"name": p, "required": False, "keyword_only": False, "default": None,
                              "default_source": None} for p in optional],
            "writes": list(writes), "readback": {"when": "after_write" if readback else "none", "ref": readback},
            "timeout_s": timeout_s}


BAD_QUESTIONS = {"any": ["$run.questions_check"], "where": {"ok": False}}
# How the person answers the questions (in the question file); architect_tools.TAKES_DEFAULT reads `default`
ANSWER = ("Answer each question by its id, in your own words; answer `default` to take the default it states. "
          "A question you leave unanswered, or no answer in time, takes its default.")


def flow(sid, op, *, agents=(), step=None, tool=None, args=None, store=None):
    return {"id": sid, "op": op, "agents": list(agents), "step": step, "tool": tool, "args": args or {},
            "store": store, "mode": "sequential" if op == "agent_step" else None, "optional": False,
            "on_error": "raise"}


PROMPTS = ("system", "questions", "write", "criteria")


def project(prompts=None) -> dict:
    """The project file. PROMPTS: the directory the prompt files are read from (default
    architect/prompts; the Evolver's trial passes its own copy)."""
    texts = {}
    for key in PROMPTS:
        t = (Path(prompts or HERE / "prompts") / f"{key}.md").read_text()
        texts[f"architect.{key}"] = {"text": t, "file": f"prototype/architect/prompts/{key}.md",
                                     "sha256": hashlib.sha256(t.encode()).hexdigest(), "in_extract": True}
    me = "architect"
    runs = {"run.questions": [], "run.questions_check": ["check_questions"], "run.details": ["ask_details"],
            "run.answers": ["resolve_answers"],
            "run.doc": [], "run.plain": [],
            "run.build": ["build_system"], "run.approval": ["ask_approval"], "run.feedback": [],
            "run.attempt": []}
    sources = [source("form", "definitions", "constant", form_text(), readers=[me]),
               source("example", "definitions", "constant",
                      pack(ROOT / "prototype" / "examples" / "packages" / "storefront-sale", hashes=False),
                      readers=[me])]
    sources += [source(sid, "workspace", "run", readers=[me], writers=[me] + w) for sid, w in runs.items()]
    # the delivered runs the owner can still correct (satec/correct.py): how many are kept
    sources.append(source("delivered-runs.keep", "definitions", "constant", KEEP_DELIVERED))
    criteria = [
        ("A1", "outcome", "The written system builds: the template check, the engine's check, every tool "
                          "imports, the package's tests of its own tools pass, and every regression case passes. The "
                          "package's index has exactly the form's keys and types.",
         "built_ok"),
        ("A2", "process", "The owner approved the built system's criteria, shown in plain words with an "
                          "example that passes and one that fails, before the system counts as built.",
         "criteria_approved"),
        ("A3", "outcome", "Calibration (I-9): the built system's own checks pass every pass example the owner "
                          "was shown and refuse every fail example.", "calibrated"),
        ("A4", "process", "No personal data: no email address in the questions, the package, the criteria or any "
                          "built file. The owner is a plain id the idea's author gives.", "no_personal_data"),
    ]
    return {
        "sate_c": 1, "kind": "project", "format": "json/1", "name": "architect",
        "source": {"repository": None, "commit": None, "tree_clean": None,
                   "generator": "python prototype/architect/make.py"},
        "input": {
            "goal": "From a person's idea in plain words, write and build a SATE.C system that runs: its "
                    "project file, its tools and its regression cases, with criteria the person approved.",
            "criteria": [{"id": cid, "check": kind, "statement": text, "test": {"kind": "tool", "ref": ref},
                          "enforced": True} for cid, kind, text, ref in criteria],
            "scope": {"may_read": ["form", "example"] + list(runs), "may_write": list(runs),
                      "out_of_bounds": [
                          {"id": "OB1", "setting": None, "value": "Nothing is written outside the run's working directory (var workdir)."},
                          {"id": "OB2", "setting": None, "value": "The architect never approves criteria; only the owner does."},
                          {"id": "OB3", "setting": None, "value": "framework/ is not changed."}]},
            "budget": {"lines": [
                {"dimension": "attempts", "scope": "model calls in one run", "warning": None, "hard_cap": 9, "unit": "calls"},
                {"dimension": "attempts", "scope": "revise rounds", "warning": None, "hard_cap": 2, "unit": "rounds"},
                {"dimension": "time", "scope": "one model call", "warning": None, "hard_cap": 600, "unit": "s"}],
                "on_warning": [], "on_hard_cap": "runtime_stops", "widen_authority": OWNER},
        },
        "hurm": {
            "human": {"authorities": [{"id": OWNER, "holds": ["direction", "authorization", "correction",
                                                             "pause_stop", "rubric", "adopt_rollback"]}],
                      "gates": [
                          {"id": "details", "mechanism": "file_flag", "authority": OWNER,
                           "enforced_by": "satec.engine.hurm.human:FileHuman", "daily_cap": 20, "timeout_s": 3600,
                           "on_timeout": "apply_rule",
                           "rule": "the architect uses the default it stated for each question and lists it as an assumption",
                           "escalate_to": []},
                          {"id": "criteria", "mechanism": "file_flag", "authority": OWNER,
                           "enforced_by": "satec.engine.hurm.human:FileHuman", "daily_cap": 20, "timeout_s": 7200,
                           "on_timeout": "freeze", "rule": None, "escalate_to": []}]},
            "tooluse": {"whitelist": [
                tool("check_questions", "observe", "checks what each question's default commits the package to "
                     "(sets): only Budget scopes and models the form knows; otherwise the questions go back",
                     "architect_tools:check_questions", ["questions"], writes=["run.questions_check"], timeout_s=30),
                tool("ask_details", "observe", "asks the owner the questions the idea leaves open (judgment point "
                     "details), with how to answer (answer `default` to take a default); returns their answers, "
                     "or the rule when they do not answer in time",
                     "human:details", ["idea", "questions", "answer"], writes=["run.details"]),
                tool("resolve_answers", "observe", "each question asked with the answer it got, a default taken "
                     "resolved to the default's own text: what the write and criteria steps read and what the "
                     "landing check compares with",
                     "architect_tools:resolve_answers", ["questions", "details"], writes=["run.answers"], timeout_s=30),
                tool("build_system", "act", "writes the package the architect replied with to WORKDIR/package, reads "
                     "every file back, checks the index's keys and types, fills in each reference's sha256 and "
                     "builds it into WORKDIR/built with satec build (each system it calls copied first from the package the person pointed to); returns ok and every failed check, case or "
                     "index problem, each data file in one plain sentence: who supplies it and who may change "
                     "it, each agent with its role, model, effort and tools, each Budget line, and each system it calls with what it is granted. The approver is written into the index from the owner's answer, not from the model",
                     "architect_tools:build_system", ["workdir", "doc", "approval", "idea"], writes=["run.build"],
                     readback="architect_tools:build_system", timeout_s=600,
                     optional=["systems", "questions", "details"]),
                tool("ask_approval", "observe", "shows the owner, first, each answer they gave or default they "
                     "took beside where it landed in the package (one line each, those not carried first), then "
                     "the criteria in plain words, each with an example that passes and one that fails, the tools each agent may call by its own choice, and each data "
                     "file: who supplies it and who may change it, each agent with its role, model, effort and "
                     "tools, the Budget lines, and each system it calls with what it is granted (judgment point "
                     "criteria); returns approve or reject with a note",
                     "human:criteria", ["answers", "criteria", "idea", "agent_tools", "data_files", "agents", "budget",
                                        "systems"],
                     writes=["run.approval"]),
                tool("built_ok", "observe", "A1: whether the build passed every check and regression case",
                     "architect_tools:built_ok", ["run"], timeout_s=30),
                tool("criteria_approved", "observe", "A2: whether the owner approved the criteria",
                     "architect_tools:criteria_approved", ["run"], timeout_s=30),
                tool("calibrated", "observe", "A3: the built system's own checks on every example the owner saw",
                     "architect_tools:calibrated", ["run"], timeout_s=300),
                tool("no_personal_data", "observe", "A4: no email address in the questions, doc, criteria or built files",
                     "architect_tools:no_personal_data", ["run"], timeout_s=60)],
                "on_unlisted": "block_log_hold"},
            "runtime": {"clients": [{"id": "model-architect", "provider": "anthropic",
                                     "entrypoint": "satec.clients:ClaudeCli",
                                     "requires": {"env": None, "binary": "claude"}, "model": MODEL["model"],
                                     "model_env": None, "aliases": {}, "effort": MODEL["effort"],
                                     "max_tokens": None, "temperature_default": None, "timeout_s": 600,
                                     "retry": {"attempts": 1, "on": [], "wait": None}}],
                        "clients_factory": None, "call": None, "routing": {}, "scheduler": [],
                        "timeouts": {"tool_s": 600, "model_call_s": 600},
                        "limits": {"model_calls_per_run": 13}, "environment": {}, "seed": None,
                        "config_version": {"kind": "none", "ref": None}},
            "memory": {"sources": sources},
        },
        "protected_criteria": {"owner": OWNER, "items": ["A1", "A2", "A3", "A4"],
                               "instruments": ["architect_tools.py"]},
        "prompts": {"syntax": "python-format", "texts": texts},
        "agents": [{
            "id": me, "role": "worker", "pool": 1, "in_extract": True,
            "runtime": {"kind": "model_call", "argv": [], "variables": [], "timeout_s": None, "permission_mode": None},
            "model": {"policy": "fallback_chain_first_valid_reply", "prefer": ["model-architect"], "entrypoint": None},
            "system_prompt": "architect.system",
            "steps": {
                "questions": step("architect.questions", {"idea": inp("var:idea"), "form": inp("memory:form"),
                                                          "systems": SYSTEMS,
                                                          "feedback": inp("run:feedback", "json")},
                                  "run.questions", "json"),
                "write": step("architect.write", {
                    "idea": inp("var:idea"), "details": inp("run:answers", "json"), "form": inp("memory:form"),
                    "systems": SYSTEMS, "example": inp("memory:example"), "previous": inp("run:doc"),
                    "feedback": inp("run:feedback", "json")}, "run.doc", "text"),
                "criteria": step("architect.criteria", {"doc": inp("run:doc"), "idea": inp("var:idea"),
                                                        "details": inp("run:answers", "json"),
                                                        "feedback": inp("run:feedback", "json")},
                                 "run.plain", "json")},
            "tools": ["check_questions", "ask_details", "resolve_answers", "build_system", "ask_approval", "built_ok", "criteria_approved", "calibrated", "no_personal_data"],
            "memory": {"read": ["form", "example"] + list(runs), "write": list(runs)}}],
        "flow": [
            # questions that named what the form does not know are asked again, with their feedback
            flow("requestion", "branch", args={"to": "questions", "when": BAD_QUESTIONS, "equals": True}),
            flow("revising", "branch", args={"to": "write", "when": {"bool": "$run.feedback"}, "equals": True}),
            flow("questions", "agent_step", agents=[me], step="questions"),
            flow("check-questions", "tool", tool="check_questions", args={"questions": "$run.questions"},
                 store="run.questions_check"),
            flow("questions-ok", "branch", args={"to": "end", "when": BAD_QUESTIONS, "equals": True}),
            flow("ask-details", "tool", tool="ask_details",
                 args={"idea": "$var.idea", "questions": "$run.questions", "answer": ANSWER}, store="run.details"),
            flow("resolve-answers", "tool", tool="resolve_answers",
                 args={"questions": "$run.questions", "details": "$run.details"}, store="run.answers"),
            flow("write", "agent_step", agents=[me], step="write"),
            flow("build", "tool", tool="build_system", args={"workdir": "$var.workdir", "doc": "$run.doc",
                                                            "idea": "$var.idea", "systems": "$var.systems",
                                                            "questions": "$run.questions", "details": "$run.details"},
                 store="run.build"),
            # The owner is asked to approve criteria only for a system that builds.
            flow("built", "branch", args={"to": "end", "when": {"bool": "$run.build.ok"}, "equals": False}),
            flow("criteria", "agent_step", agents=[me], step="criteria"),
            flow("ask-approval", "tool", tool="ask_approval",
                 args={"answers": "$run.build.answers", "criteria": "$run.plain", "idea": "$var.idea",
                       "agent_tools": "$run.build.agent_tools",
                       "data_files": "$run.build.data_files", "agents": "$run.build.agents",
                       "budget": "$run.build.budget", "systems": "$run.build.systems"},
                 store="run.approval"),
            flow("approved", "branch", args={"to": "end", "when": {"any": ["$run.approval"],
                                                                   "where": {"choice": "approve"}},
                                             "equals": False}),
            # Built again with the approver from the owner's answer (A2 is recorded in the system).
            flow("record-approval", "tool", tool="build_system",
                 args={"workdir": "$var.workdir", "doc": "$run.doc", "approval": "$run.approval",
                       "idea": "$var.idea", "systems": "$var.systems",
                       "questions": "$run.questions", "details": "$run.details"},
                 store="run.build")],
        "lifecycle": {"revise_max": 2, "improve_n": None},
        "interactions": {"assembly": "handoff", "fan_out_max": 1, "wait_max_s": None, "failed_assignment": "report"},
        "output": {"entrypoint": None, "payload": {
            "built": "$run.build.dir", "doc": "$run.build.doc", "approval": "$run.approval",
            "criteria": "$run.plain", "rounds": "$run.attempt", "clients": "$clients.stats"}},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python architect/make.py")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    text = json.dumps(project(), indent=2, ensure_ascii=False) + "\n"
    target = HERE / "project.json"
    if a.check:
        same = target.exists() and target.read_text() == text
        print("architect/project.json is " + ("current" if same else "stale: run python architect/make.py"))
        return 0 if same else 1
    target.write_text(text)
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
