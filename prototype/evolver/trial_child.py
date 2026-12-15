"""The parts of the Evolver's trial (docs/architect.md §4.5) that run the changed system, each in a
child process the trial starts inside a sandbox: it may write only in its own directory, and has
no network.

    python -B evolver/trial_child.py replay JOB    the build, its replay set and the candidate replayed
    python -B evolver/trial_child.py live JOB      one live run

replay: JOB (JSON) holds prototype, args (for evolver_tools._replay_part) and result.

live: JOB holds prototype, built, work, state, variables, result, and the two file descriptors of
the pipes to the trial (`requests`, `replies`). The system runs here, and so do the systems it
calls; their model calls do not.
Each call is sent to the trial, which holds the clients and the spend cap, as one JSON line
({client, key, prompt, system, temperature}), and the reply comes back as one line ({reply} or
{error}). The run's result is written to JOB's `result`.

A judgment point in a trial run is not put to the owner. One that authorizes an act carries none
out (flow.TRIAL_HOLD; the result's held_in_trial). The others get the answers the trial gives
(JOB's `answers`, evolver_tools.trial_answers): the owner's recorded answers in order, a
rejection replaced by an answer marked trial_only, then trial_only ones. SATEC_TRIAL_RUN is set
here, so an instrument may count a trial_only answer inside this run, and nowhere else. The
questions stay in the run's own state directory; the result lists the points passed trial_only.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path


def replay(job_path) -> int:
    job = json.loads(Path(job_path).read_text())
    sys.path[:0] = [job["prototype"], str(Path(__file__).resolve().parent)]
    from evolver_tools import _replay_part
    got = _replay_part(**job["args"])
    Path(job["result"]).write_text(json.dumps(got, indent=2, ensure_ascii=False, default=str) + "\n")
    return 0


def live(job_path) -> int:
    job = json.loads(Path(job_path).read_text())
    # an answer marked trial_only passes a point here, for the trial's purpose only (evolver_tools.trial_only)
    os.environ["SATEC_TRIAL_RUN"] = "1"
    sys.path[:0] = [job["prototype"], job["built"]]
    from satec import execjson

    requests = os.fdopen(job["requests"], "w", buffering=1)
    replies = os.fdopen(job["replies"], "r")

    class PipeClient(execjson.ReplayClient):
        """A model client whose calls the trial makes (the flow sets `current`, the step's key)."""

        def __init__(self, name):
            super().__init__(name, {}, model="via the trial")

        async def generate(self, prompt, system=None, temperature=None):
            requests.write(json.dumps({"client": self.name, "key": self.current, "prompt": prompt,
                                       "system": system, "temperature": temperature}) + "\n")
            got = json.loads(replies.readline() or '{"error": "the trial closed the pipe"}')
            if "error" in got:
                raise RuntimeError(got["error"])
            self.requests += 1
            return got["reply"]

    built = Path(job["built"])
    doc = execjson.load(built / "project.json")
    for gate in doc["hurm"]["human"]["gates"]:
        gate["timeout_s"], gate["on_timeout"] = 0, "freeze"
    clients = {c["id"]: PipeClient(c["id"]) for c in doc["hurm"]["runtime"]["clients"]}
    for prefix, child in execjson.called_systems(doc, built):     # the systems it calls: through the trial too
        clients.update({prefix + c["id"]: PipeClient(prefix + c["id"]) for c in child["hurm"]["runtime"]["clients"]})
    result = {"accepted": False, "verdict": None, "calls": 0, "status": None, "error": None, "events": []}
    try:
        out = execjson.run(doc, clients=clients, repo=built, state_dir=job["state"],
                           variables={**(job.get("variables") or {}), "workdir": job["work"]},
                           answers=job.get("answers") or None, never_wait=True, trial=True)
        verdict = (out.get("payload") or {}).get("verdict")
        result.update(accepted=execjson.accepted(out), verdict=verdict, calls=len(out.get("calls") or []),
                      rounds=len((out.get("lifecycle") or {}).get("rounds") or []),
                      round_log=[{"route": r.get("route"), "by_human": r.get("by_human"),
                                  "failed": {c: str((r.get("why") or {}).get(c) or "")[:1500]
                                             for c, v in (r.get("checks") or {}).items() if v != "pass"}}
                                 for r in (out.get("lifecycle") or {}).get("rounds") or []],
                      status=(out.get("lifecycle") or {}).get("status"), events=out.get("events") or [],
                      held_in_trial=out.get("held_in_trial") or [])
        if (out.get("output") or {}).get("error_class") == "run.stopped":   # a stop is an Output now, not a raise
            result["error"] = out["output"]["reason"]
    except BaseException as exc:  # noqa: BLE001 - every way a run can end is recorded for the trial
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["trace"] = traceback.format_exc()[-2000:]
    asked = sorted((Path(job["state"]) / "human").glob("*.question.json"))
    result["asked"] = [p.name for p in asked]
    result["trial_only"] = []
    for p in asked:
        answer = p.with_name(p.name.replace(".question.json", ".answer.json"))
        try:
            if answer.is_file() and json.loads(answer.read_text()).get("trial_only"):
                result["trial_only"].append(json.loads(p.read_text()).get("point"))
        except (ValueError, AttributeError):
            continue
    # what the run would have put to the owner, and what it produced: shown to the owner at adopt
    result["questions"] = []
    for p in asked:
        try:
            q = json.loads(p.read_text())
        except ValueError:
            continue
        text = json.dumps(q.get("payload", q), ensure_ascii=False, default=str)
        result["questions"].append({"point": q.get("point"), "shown": _whole(text, p)})
    result["agents"] = _agents(doc, Path(job["work"]))
    try:
        from satec.flow import _artifacts
        result["outputs"] = {n: _whole(t, Path(job["work"]) / n) for n, t in _artifacts(doc, job["work"]).items()}
    except Exception as exc:  # noqa: BLE001 - the outputs are for the owner's eyes; a run without them still ran
        result["outputs"] = {"(not read)": f"{type(exc).__name__}: {exc}"}
    Path(job["result"]).write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str) + "\n")
    requests.close()
    return 0


SHOWN_CHARS = 20000     # what the owner reads at adopt, per question or output; past it, a marked cut


def _whole(text, path):
    """TEXT as the owner reads it at adopt: whole, or cut at SHOWN_CHARS with the cut marked and the
    file that holds all of it named (it stays in the trial's run directory)."""
    if len(text) <= SHOWN_CHARS:
        return text
    return (text[:SHOWN_CHARS] + f"\n[... cut here: {SHOWN_CHARS} of {len(text)} characters shown; the whole "
            f"text is in {path}]")


def _agents(doc, work):
    """Each agent of what the live run built or ran, with its role, model, effort and tools. An
    architect run builds a system in WORKDIR/built: its agents are the ones the owner judges; any
    other system's are its own."""
    built = work / "built" / "project.json"
    try:
        src = json.loads(built.read_text()) if built.is_file() else doc
        clients = {c["id"]: c for c in src["hurm"]["runtime"]["clients"]}
        out = []
        for a in src["agents"]:
            pick = [clients[c] for c in (a.get("model") or {}).get("prefer") or [] if c in clients]
            model = f"{pick[0]['model']}, {pick[0]['effort'] or 'default'} effort" if pick else "no model"
            tools = ", ".join(t if isinstance(t, str) else str(t.get("tool") or t.get("id") or t)
                              for t in a.get("tools") or []) or "none"
            out.append(f"{a['id']} ({a.get('role')}): {model}; tools: {tools}")
        return out
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"(not read: {type(exc).__name__}: {exc})"]


if __name__ == "__main__":
    sys.exit({"replay": replay, "live": live}[sys.argv[1]](sys.argv[2]))
