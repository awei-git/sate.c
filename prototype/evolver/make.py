#!/usr/bin/env python3
"""Write evolver/project.json, the Evolver's project file, from the one template.

    python evolver/make.py            write it
    python evolver/make.py --check    exit 1 when the file on disk differs from what this writes

The Evolver is one agent with one SATE lifecycle, the fourth role (docs/architect.md §4.4): it
reads a candidate replay case a built system kept from a refused live run, proposes one change to
the system's package, tries it (build, replay set, the candidate), and puts it to the owner. It holds
no act tool: the package is replaced afterwards by Adopt change (python evolver/adopt.py), only when
the run was delivered with the owner's approval. A proposal that only a live run can show (a
prompt or the brief) is tried live under the Budget's live-trial lines. Run variables: doc (the system's package), candidate (the candidate file),
built (the system's built directory), workdir (a scratch directory for the trial). The architect is
a second target: doc and built name its directory, the change replaces prompt files only, and it
is always tried live, under its own live-trial lines.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "architect"))
from make import flow, form_text, inp, source, step  # noqa: E402  the architect's helpers
from evolver_tools import ARCHITECT, LIVE_ACCEPTED, LIVE_RUNS, scope  # noqa: E402
from satec.flow import KEEP_DELIVERED  # noqa: E402
from satec.package import assignment, check_models  # noqa: E402

OWNER = "owner"
# the evolver's model and effort: one file, evolver/models.json, in the same form as a package's
# runtime/models.json (satec.package.check_models); edit it and run this script again
MODELS = json.loads((HERE / "models.json").read_text())
_BAD = check_models(MODELS, ["evolver"], "evolver/models.json")
if _BAD:
    raise SystemExit("; ".join(_BAD))
MODEL = assignment(MODELS)["agents"].get("evolver", MODELS["default"])
ME = "evolver"


def tool(name, mode, contract, ref, params, writes=(), readback=None, timeout_s=None):
    kind = "builtin" if ref.startswith("human:") else "python"
    return {"tool": name, "mode": mode, "contract": contract, "callers": [ME],
            "entrypoint": {"kind": kind, "ref": ref, "argv": [], "file": None, "line": None},
            "parameters": [{"name": p, "required": True, "keyword_only": False, "default": None,
                            "default_source": None} for p in params],
            "writes": list(writes), "readback": {"when": "after_write" if readback else "none", "ref": readback},
            "timeout_s": timeout_s}


def project() -> dict:
    texts = {}
    for key in ("system", "propose"):
        t = (HERE / "prompts" / f"{key}.md").read_text()
        texts[f"{ME}.{key}"] = {"text": t, "file": f"prototype/evolver/prompts/{key}.md",
                                "sha256": hashlib.sha256(t.encode()).hexdigest(), "in_extract": True}
    runs = {"run.inputs": ["read_inputs"], "run.proposal": [], "run.trial": ["try_change"],
            "run.approval": ["ask_adoption"], "run.feedback": [], "run.attempt": []}
    sources = [source("form", "definitions", "constant", form_text(), readers=[ME])]
    sources += [source(sid, "workspace", "run", readers=[ME], writers=[ME] + w) for sid, w in runs.items()]
    # the delivered runs the owner can still correct (satec/correct.py): how many are kept
    sources.append(source("delivered-runs.keep", "definitions", "constant", KEEP_DELIVERED))
    criteria = [
        ("V1", "outcome", "The changed package builds, its replay set passes and keeps every case the system had, "
                          "and the refused run, replayed, ends as the proposal said.", "trial_passed"),
        ("V2", "process", "The definition of done is unchanged: the sha256 of the criteria and of every Trust "
                          "file (checks, probe, known-good files, tests of the tools) are the ones the owner "
                          "approved (for the architect: A1 to A4, architect_tools.py, and its "
                          "project file beyond the prompt texts).", "definition_unchanged"),
        ("V3", "process", "The owner approved the tried change at the judgment point adopt. The package is "
                          "replaced afterwards only through Adopt change (evolver/adopt.py), which replaces "
                          "exactly the files that were tried and approved, each checked by its sha256.", "adoption_approved"),
        ("V4", "process", "No personal data: no email address in the proposal or the tried system.",
         "no_personal_data"),
    ]
    whitelist = [
        tool("read_inputs", "observe", "reads the system's package (for the architect: its prompt files and A1 to "
             "A4) and the candidate replay case; writes nothing",
             "evolver_tools:read_inputs", ["doc", "candidate"], writes=["run.inputs"], timeout_s=30),
        tool("try_change", "observe", "the trial (Runtime's final check): builds the proposed package in the "
             "scratch directory WORKDIR, runs its replay set and the candidate on it; with live_trial, runs the "
             "changed system live under the Budget's live-trial lines, each run in a sandbox that writes only "
             "in its own directory under WORKDIR and has no network, its judgment points answered with the "
             "owner's recorded answers, and only when the candidate ran on the system's model. For the "
             "architect: replaces prompt files only, in a copy, runs its replay cases, and always tries live. "
             "Writes nothing outside WORKDIR, and the system never reads WORKDIR", "evolver_tools:try_change",
             ["workdir", "doc", "proposal", "candidate", "built", "budget"], writes=["run.trial"], timeout_s=7200),
        tool("ask_adoption", "observe", "shows the owner the change, the diff and the trial (judgment point "
             "adopt): for a run the owner corrected, their correction next to what each live run "
             "produced and would have put to them; returns approve or reject with a note", "human:adopt", ["change", "trial"],
             writes=["run.approval"]),
    ] + [tool(ref, "observe", f"{cid}: {text}", f"evolver_tools:{ref}", ["run"], timeout_s=60)
         for cid, _, text, ref in criteria]
    return {
        "sate_c": 1, "kind": "project", "format": "json/1", "name": "evolver",
        "source": {"repository": None, "commit": None, "tree_clean": None,
                   "generator": "python prototype/evolver/make.py"},
        "input": {
            "goal": "From a live run a built system (or the architect) sent back, propose one change to the "
                    "system's package (the architect's prompts), try it against the system's replay set and that "
                    "run, and adopt it only when the owner approves.",
            "criteria": [{"id": cid, "check": kind, "statement": text, "test": {"kind": "tool", "ref": ref},
                          "enforced": True} for cid, kind, text, ref in criteria],
            "scope": {"may_read": ["form"] + list(runs), "may_write": list(runs),
                      "out_of_bounds": [
                          {"id": "OB1", "setting": None, "value": "Nothing is written outside the trial's scratch "
                                                                  "directory (var workdir); the package is replaced only "
                                                                  "by Adopt change, after the run."},
                          {"id": "OB2", "setting": None, "value": "The criteria, checks and probe of the system are "
                                                                  "not changed by the Evolver."},
                          {"id": "OB3", "setting": None, "value": "framework/ is not changed."}]},
            "budget": {"lines": [
                {"dimension": "attempts", "scope": "model calls in one run", "warning": None, "hard_cap": 6, "unit": "calls"},
                {"dimension": "attempts", "scope": "revise rounds", "warning": None, "hard_cap": 2, "unit": "rounds"},
                {"dimension": "time", "scope": "one model call", "warning": None, "hard_cap": 600, "unit": "s"},
                # the live trial (try_change reads these through "$budget"): the owner's values
                {"dimension": "attempts", "scope": LIVE_RUNS, "warning": None, "hard_cap": 3, "unit": "runs"},
                {"dimension": "money", "scope": LIVE_RUNS, "warning": None, "hard_cap": 0.10, "unit": "USD"},
                {"dimension": "attempts", "scope": LIVE_ACCEPTED, "warning": None, "hard_cap": 3, "unit": "runs"},
                # the same for the architect's own Evolution (its prompts)
                {"dimension": "attempts", "scope": scope(LIVE_RUNS, ARCHITECT), "warning": None, "hard_cap": 3,
                 "unit": "runs"},
                {"dimension": "money", "scope": scope(LIVE_RUNS, ARCHITECT), "warning": None, "hard_cap": 5.00,
                 "unit": "USD"},
                {"dimension": "attempts", "scope": scope(LIVE_ACCEPTED, ARCHITECT), "warning": None, "hard_cap": 3,
                 "unit": "runs"}],
                "on_warning": [], "on_hard_cap": "runtime_stops", "widen_authority": OWNER},
        },
        "hurm": {
            "human": {"authorities": [{"id": OWNER, "holds": ["direction", "authorization", "correction",
                                                             "pause_stop", "rubric", "adopt_rollback"]}],
                      "gates": [{"id": "adopt", "mechanism": "file_flag", "authority": OWNER,
                                 "enforced_by": "satec.engine.hurm.human:FileHuman", "daily_cap": 20, "timeout_s": 7200,
                                 "on_timeout": "freeze", "rule": None, "escalate_to": []}]},
            "tooluse": {"whitelist": whitelist, "on_unlisted": "block_log_hold"},
            "runtime": {"clients": [{"id": "model-evolver", "provider": "anthropic",
                                     "entrypoint": "satec.clients:ClaudeCli",
                                     "requires": {"env": None, "binary": "claude"}, "model": MODEL["model"],
                                     "model_env": None, "aliases": {}, "effort": MODEL["effort"],
                                     "max_tokens": None, "temperature_default": None, "timeout_s": 600,
                                     "retry": {"attempts": 1, "on": [], "wait": None}}],
                        "clients_factory": None, "call": None, "routing": {}, "scheduler": [],
                        "timeouts": {"tool_s": 7200, "model_call_s": 600},
                        "limits": {"model_calls_per_run": 6}, "environment": {}, "seed": None,
                        "config_version": {"kind": "none", "ref": None}},
            "memory": {"sources": sources},
        },
        "protected_criteria": {"owner": OWNER, "items": [c[0] for c in criteria],
                               "instruments": ["evolver_tools.py"]},
        "prompts": {"syntax": "python-format", "texts": texts},
        "agents": [{
            "id": ME, "role": "evolver", "pool": 1, "in_extract": True,
            "runtime": {"kind": "model_call", "argv": [], "variables": [], "timeout_s": None, "permission_mode": None},
            "model": {"policy": "fallback_chain_first_valid_reply", "prefer": ["model-evolver"], "entrypoint": None},
            "system_prompt": f"{ME}.system",
            "steps": {"propose": step(f"{ME}.propose", {
                "inputs": inp("run:inputs", "json"), "form": inp("memory:form"), "previous": inp("run:proposal"),
                "feedback": inp("run:feedback", "json")}, "run.proposal", "text")},
            "tools": [t["tool"] for t in whitelist],
            "memory": {"read": ["form"] + list(runs), "write": list(runs)}}],
        "flow": [
            flow("read", "tool", tool="read_inputs", args={"doc": "$var.doc", "candidate": "$var.candidate"},
                 store="run.inputs"),
            flow("propose", "agent_step", agents=[ME], step="propose"),
            flow("try", "tool", tool="try_change",
                 args={"workdir": "$var.workdir", "doc": "$var.doc", "proposal": "$run.proposal",
                       "candidate": "$var.candidate", "built": "$var.built", "budget": "$budget"}, store="run.trial"),
            # The owner is asked only about a change that passed its trial.
            flow("tried", "branch", args={"to": "end", "when": {"bool": "$run.trial.ok"}, "equals": False}),
            flow("ask-adoption", "tool", tool="ask_adoption",
                 args={"change": "$run.trial.change", "trial": "$run.trial"}, store="run.approval"),
            ],
        "lifecycle": {"revise_max": 2, "improve_n": None},
        "interactions": {"assembly": "handoff", "fan_out_max": 1, "wait_max_s": None, "failed_assignment": "report"},
        "output": {"entrypoint": None, "payload": {
            "change": "$run.trial.change", "candidate": "$run.trial.candidate", "trial": "$run.trial",
            "approval": "$run.approval", "rounds": "$run.attempt", "clients": "$clients.stats"}},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python evolver/make.py")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    text = json.dumps(project(), indent=2, ensure_ascii=False) + "\n"
    target = HERE / "project.json"
    if a.check:
        same = target.exists() and target.read_text() == text
        print("evolver/project.json is " + ("current" if same else "stale: run python evolver/make.py"))
        return 0 if same else 1
    target.write_text(text)
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
