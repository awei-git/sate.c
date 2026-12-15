"""Every recorded case in the prototype, offline, in one command.

    python -m satec evals [--suite NAME ...] [--json FILE]

Four suites, each read from files committed in the repository; no model is called and no
network is used (the model-selecting environment variables are dropped before anything runs):

  built       each built system's replay set (examples/built/*/regression/cases.json) and, where
              the package has them, its tests of its own tools
  architect   the architect's replay cases (architect/cases/*.json)
  dupcharge   the five recorded runs of examples/dupcharge/: the file-built system, answered
              from replay/, must leave exactly what expected/ recorded
  lifecycle   the research-assistant example, all four roles with its fixed regression set,
              must print expected-output.txt

One line per case (ok or FAIL, the suite, the case, why), then a count per suite and a total.
The exit status is 0 only when every case passes.

The builder's replay set is made here too: `cases` derives a built system's cases from its
criteria, and `regress` runs a built directory's set."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from . import checkout
from .frame import _REQ, SYSTEMS_DIR, Plan, _after_acceptance

# The recorded cases stay in the repository: beside this package in a clone, or, when the package
# is installed, in the checkout (satec/checkout.py).
_BESIDE = Path(__file__).resolve().parents[1]
PROTO = _BESIDE if (_BESIDE / "examples" / "built").is_dir() else (checkout.find() or _BESIDE) / "prototype"
BUILT = PROTO / "examples" / "built"
ARCH = PROTO / "architect"
DUP = PROTO / "examples" / "dupcharge"
LIFE = PROTO / "examples" / "research-assistant"

# A real model can be put behind the seam by environment (satec/provider.py, satec/clients.py).
# Evals never use one: these are dropped before any suite runs.
LIVE_ENV = ("SATEC_PROVIDER", "SATEC_MODEL", "SATEC_API_KEY", "SATEC_BASE_URL", "SATEC_SECRETS",
            "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")


# --- built: each built system's replay set and tool tests -------------------------------------


def suite_built() -> list:
    from .build import _run_tool_tests

    rows = []
    for d in sorted(p for p in BUILT.iterdir() if (p / "regression" / "cases.json").exists()):
        for cid, ok, detail in regress(d):
            rows.append((f"{d.name}/{cid}", ok, detail))
        tests = sorted((d / "regression" / "tool-tests").glob("test_*.py"))
        if tests:
            ok, detail = _run_tool_tests(d, [{"name": t.name} for t in tests])
            rows.append((f"{d.name}/tool-tests", ok, detail))
    return rows


# --- architect: its replay cases ----------------------------------------------------------------


def case_variables(case: dict) -> dict:
    """An architect replay case's run variables: its `systems` paths are relative to the prototype
    directory, so the case runs from any working directory."""
    out = dict(case.get("variables") or {})
    if out.get("systems"):
        out["systems"] = ",".join(str((PROTO / x.strip()).resolve()) for x in out["systems"].split(","))
    return out


def suite_architect() -> list:
    from . import execjson
    from .flow import run

    rows = []
    for case in sorted((ARCH / "cases").glob("*.json")):
        c = json.loads(case.read_text())
        with tempfile.TemporaryDirectory(prefix="satec-evals-architect-") as tmp:
            doc = execjson.load(ARCH / "project.json")
            clients = {n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()}
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    out = run(doc, clients=clients, variables={**case_variables(c), "idea": c["idea"], "workdir": f"{tmp}/work"},
                              repo=ARCH, state_dir=Path(tmp) / "state", answers=c["answers"])
            except Exception as exc:  # noqa: BLE001  a run that raises is a failed case
                rows.append((case.stem, False, f"the run stopped: {type(exc).__name__}: {exc}"))
                continue
        exp, life, problems = c["expect"], out["lifecycle"], []
        if "status" in exp and life["status"] != exp["status"]:
            problems.append(f"status is {life['status']!r}, expected {exp['status']!r}")
        if "status_not" in exp and life["status"] == exp["status_not"]:
            problems.append(f"status is {life['status']!r}")
        routes = [r["route"] for r in life["rounds"]]
        if "rounds" in exp and routes != exp["rounds"][:len(routes)]:
            problems.append(f"rounds are {routes}, expected {exp['rounds']}")
        if "calls" in exp and len(out["calls"]) != exp["calls"]:
            problems.append(f"{len(out['calls'])} model calls, expected {exp['calls']}")
        if "asked" in exp and [h["point"] for h in out["human"]] != exp["asked"]:
            problems.append(f"asked {[h['point'] for h in out['human']]}, expected {exp['asked']}")
        if "failed" in exp and not all(r["checks"][exp["failed"]] == "fail" for r in life["rounds"]):
            problems.append(f"{exp['failed']} did not fail in every round")
        if "feedback_has" in exp:
            writes = [x for x in clients["model-architect"].calls if x["key"] == "architect.write"]
            if len(writes) < 2 or exp["feedback_has"] not in writes[1]["prompt"]:
                problems.append(f"the second write is not shown {exp['feedback_has']!r}")
        rows.append((case.stem, not problems, "; ".join(problems) or c["why"]))
    return rows


# --- dupcharge: the recorded runs ---------------------------------------------------------------


class _Scripted:
    """Replies in order from a replay file; a reply {"raise": msg} raises."""

    def __init__(self, name, replies, journal):
        self.name, self.replies, self.journal = name, list(replies), journal

    async def generate(self, prompt, system=None, temperature=None):
        self.journal.append({"client": self.name, "system": system, "prompt": prompt, "temperature": temperature})
        if not self.replies:
            raise RuntimeError(f"{self.name} was asked more often than the recording has replies")
        reply = self.replies.pop(0)
        if isinstance(reply, dict) and set(reply) == {"raise"}:
            raise RuntimeError(reply["raise"])
        return reply if isinstance(reply, str) else json.dumps(reply)

    def get_stats(self):
        return {}


def suite_dupcharge() -> list:
    from . import execjson

    log_name = "tool-log.jsonl"                 # examples/dupcharge/dupcharge_tools.py: LOG
    doc = execjson.load(DUP / "project.json")
    rows = []
    for scenario in sorted(p.stem for p in (DUP / "replay").glob("*.json")):
        table = execjson.load_replay(DUP / "replay" / f"{scenario}.json")
        script = {client: next(iter(steps.values())) for client, steps in table.items()}
        journal = []
        clients = {n: _Scripted(n, r, journal) for n, r in script.items()}
        with tempfile.TemporaryDirectory(prefix="satec-evals-dupcharge-") as tmp:
            workdir = Path(tmp) / "file-built"
            try:
                got = execjson.run(doc, clients=clients, variables={"workdir": str(workdir)}, repo=DUP)
                stop = got["output"].get("reason") if got["output"].get("error_class") == "run.stopped" else None
                result = {"stopped": stop.split(": ", 1)[1]} if stop else got["payload"]
            except Exception as exc:  # noqa: BLE001
                rows.append((scenario, False, f"the run raised {type(exc).__name__}: {exc}"))
                continue
            files = {p.name: p.read_text() for p in sorted(workdir.iterdir())}
        log = [json.loads(line) for line in files.pop(log_name, "").splitlines()]
        got = {"result": result, "calls": journal, "tool_log": log,
               "files": {n: hashlib.sha256(t.encode()).hexdigest() for n, t in files.items()}}
        got = json.loads(json.dumps(got))       # the record went through JSON too
        want = json.loads((DUP / "expected" / f"{scenario}.json").read_text())
        differs = [k for k in sorted(set(want) | set(got)) if got.get(k) != want.get(k)]
        rows.append((scenario, not differs,
                     f"differs from expected/{scenario}.json in {', '.join(differs)}" if differs
                     else f"same calls, tool log, files and result as expected/{scenario}.json"))
    return rows


# --- lifecycle: the research-assistant example --------------------------------------------------


def _mask(text: str) -> str:
    text = re.sub(r"elapsed: [\d.]+", "elapsed: <t>", text)
    text = re.sub(r"dur [\d.]+s", "dur <t>s", text)
    text = re.sub(r"'time': [\d.e-]+", "'time': <t>", text)
    return re.sub(r"state dir: .*", "state dir: <dir>", text)


def suite_lifecycle() -> list:
    from .__main__ import main as cli

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli(["run", str(LIFE / "project.yaml")])
    got, want = _mask(buf.getvalue()).splitlines(), _mask((LIFE / "expected-output.txt").read_text()).splitlines()
    if code != 0:
        return [("research-assistant", False, f"the run exited {code}")]
    if got != want:
        n = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        return [("research-assistant", False, f"output differs from expected-output.txt at line {n + 1}")]
    return [("research-assistant", True,
             f"four roles, one project file: {len(got)} lines, same as expected-output.txt")]


SUITES = {"built": suite_built, "architect": suite_architect, "dupcharge": suite_dupcharge,
          "lifecycle": suite_lifecycle}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m satec evals", description=__doc__.split("\n\n")[0])
    ap.add_argument("--suite", action="append", choices=list(SUITES), help="run only this suite (repeatable)")
    ap.add_argument("--json", type=Path, help="also write every row to this file")
    a = ap.parse_args(argv)
    for k in LIVE_ENV:
        os.environ.pop(k, None)
    if not BUILT.is_dir():
        checkout.require("evals")                  # raises, saying what to do
    os.chdir(PROTO)
    results, counts = [], []
    for name in a.suite or list(SUITES):
        rows = SUITES[name]()
        for cid, ok, detail in rows:
            print(f"{'ok  ' if ok else 'FAIL'} {name:9} {cid}: {detail}", flush=True)
            results.append({"suite": name, "case": cid, "ok": ok, "detail": detail})
        counts.append((name, sum(ok for _, ok, _ in rows), len(rows)))
    print()
    for name, passed, total in counts:
        print(f"{name:9} {passed}/{total}")
    passed, total = sum(c[1] for c in counts), sum(c[2] for c in counts)
    print(f"{'total':9} {passed}/{total} passed")
    if a.json:
        a.json.write_text(json.dumps({"passed": passed, "total": total, "cases": results}, indent=2) + "\n")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())


def cases(p: Plan) -> tuple[list, dict]:
    """Cases derived from the criteria, and the replay files they use (name -> table)."""
    E = p.evaluator["id"] if p.evaluator else None
    ids = [c["id"] for c in p.doc["criteria"]]
    judged = [c for c in ids if c not in _after_acceptance(p)]
    by_kind = lambda k: [c["id"] for c in p.doc["criteria"] if c["check"] == k]  # noqa: E731
    seed = {f["owner"]: {"file": f"../../seed/{f['name']}"} for f in p.artifacts}
    good = {f["owner"]: {"file": f"../known-good/{f['name']}"} for f in p.artifacts}
    first = p.artifacts[0]["owner"]
    note = "REVIEW-1: the criteria are not met yet; change the artifact."
    accept = {"criteria": {c: "pass" for c in judged}, "route": "accept", "notes": "every criterion passes"}
    revise = {"criteria": {c: "fail" for c in judged}, "route": "revise", "notes": note}
    instruments = [k for k, f in (("checks.passed", p.files["checks"]), ("probe.ok", p.files["probe"])) if f]
    instruments += [f"tool_{t['key']}.ok" for t in p.tools if t["mode"] == "observe"]
    acts = [t["name"] for t in p.tools if t["mode"] == "act"]
    replays, out = {}, []

    def came_out(reply):
        """An agent run, replayed: its artifact as the reply gives it, or the starting or known-good file;
        an empty reply is a run that changed nothing, a failed call one whose command failed."""
        f, failed = p.artifacts[0], reply.get("raise") if isinstance(reply, dict) else None
        text = reply if isinstance(reply, str) or failed else \
            f["known_good"] if "known-good/" in reply["file"] else f["text"]
        return {"files": {f["name"]: text} if text and not failed else {}, "refused": [], "denied": [],
                "cost_usd": 0.0, "turns": 1, "basis": "recorded", "models": [], "error": failed, "reported": None}

    def scenario(cid, why, criteria, rounds, judge, expect, prompt_has=None, answers=None, called=None):
        """`rounds`: one {worker id: reply} per round. CALLED: (the replies, the answers) of each system
        the case calls, by `system:NAME`."""
        table = {(w["id"] if w["id"] in p.runs else f"model-{w['id']}"):
                 {f"{w['id']}.work": [came_out(x) if w["id"] in p.runs else x for r in rounds for x in
                                      (r[w["id"]] if isinstance(r[w["id"]], list) else [r[w["id"]]])]}
                 for w in p.workers}
        if E:
            table[f"model-{E}"] = {f"{E}.judge": [x for j in judge for x in (j if isinstance(j, list) else [j])]}
        for ref, (replies, _) in (called or {}).items():
            table.update({f"{ref}/{client}": t for client, t in replies.items()})
        replays[cid] = table
        if p.runs:                      # no apply step: what came back is in the tool log as the run's own line
            expect = {k: v for k, v in expect.items() if not k.startswith("log.apply_patch")}
        turns = sum(len(x) - 1 for r in rounds for x in r.values() if isinstance(x, list)) + \
            sum(len(x) - 1 for x in judge if isinstance(x, list))
        if len(rounds) * p.per_round + turns > p.calls_max:
            expect = {"stopped": "model call limit reached"}
        row = {"id": cid, "kind": "replay", "replay": f"replay/{cid}.json", "criteria": criteria,
               "why": why, "expect": expect, "prompt_has": prompt_has or []}
        if p.points:
            row["answers"] = answers if answers is not None else {
                j["name"]: [{"choice": "approve", "by": p.owner}] for j in p.points}
        given = {ref: a for ref, (_, a) in (called or {}).items() if a}
        if given:
            row["answers"] = {**row.get("answers", {}), **given}
        out.append(row)

    n = p.revise_max
    fails = {"verdict.route": "revise", "rounds": n}
    if instruments:
        fails["any_false"] = instruments
    if acts:
        fails["not_ran"] = acts
    scenario("starting-artifact-refused", "the instruments tell the starting artifacts from finished ones: "
             "sent back unchanged every round, they are never accepted"
             + ("; no act tool runs" if acts else ""),
             by_kind("outcome") + by_kind("real_effects"), [dict(seed)] * n, [revise] * n, fails)
    if p.complete:
        passes = {"verdict.route": "accept", "rounds": 1, "protected.intact": True}
        passes.update({k: True for k in instruments if not k.startswith("tool_")})
        if acts:
            passes["ran"] = acts
        scenario("known-good-accepted", "the package's known-good files pass every instrument and are accepted in one "
                 "round" + ("; the act tools run once, after acceptance" if acts else ""), ids, [dict(good)],
                 [accept], passes)
        for aid, ts in p.agent_tools.items():
            t = ts[0]
            if t.get("mode") == "delegate":
                continue                       # a called system has cases of its own, below
            need = [n for n, d in t["params"] if d is _REQ and n != "workdir" and n not in t["args"]]
            if need:
                continue                       # the case cannot make up a required argument
            call = json.dumps({"call": t["name"], "args": {n: v for n, v in t["args"].items()
                                                            if n in {x for x, _ in t["params"]}}})
            rounds = [{**good, aid: [call, good[aid]]}] if aid != E else [dict(good)]
            judge = [[call, accept]] if aid == E else [accept]
            scenario(f"{aid}-calls-{t['name']}", f"{aid} calls {t['name']} before it answers; the result reaches "
                     "its next prompt and the work is accepted as before", ids, rounds, judge,
                     {k: v for k, v in passes.items()},
                     [{"agent": aid, "call": 1, "text": "Your tool calls in this step, with their results"}])
        for aid, ts in p.agent_tools.items():
            for x in [t for t in ts if t.get("mode") == "delegate"]:
                child = _called_cases(p, x["system"])
                if child is None:
                    continue
                call = json.dumps({"call": x["name"], "args": child["args"]}, ensure_ascii=False)
                rounds = [{**good, aid: [call, good[aid]]}] if aid != E else [dict(good)]
                judge = [[call, accept]] if aid == E else [accept]
                for tag, which, shown in (("", "accepted", '"status": "delivered"'),
                                          ("-not-accepted", "refused", '"status": "partial"')):
                    if which not in child:
                        continue
                    if tag == "":           # claimed accepted: kept only if the build's own run of it says so
                        p.call_cases = {**getattr(p, "call_cases", {}), f"{aid}-calls-{x['name']}": x["system"]}
                    # not accepted: the caller's known-good answer was written for an accepted call, so
                    # how many rounds the caller then takes is not asserted, only what reaches its prompt
                    scenario(f"{aid}-calls-{x['name']}{tag}",
                             f"{aid} calls the system {x['system']}, replayed from its own recorded replies (no model "
                             f"call); its run {'is accepted' if tag == '' else 'is not accepted, and its Output comes back partial'}"
                             ", and that reaches the next prompt" + ("" if tag == "" else " (the caller's own answer "
                             "is not judged here: its known-good answer was written for an accepted call)"), ids, rounds,
                             judge, {"rounds": 1, "protected.intact": True} if tag == "" else {"protected.intact": True},
                             [{"agent": aid, "call": 1, "text": shown}], called={f"system:{x['system']}": child[which]})
        first_reads = set(p.reads[first])
        has = [{"call": len(p.workers), "text": note}] if ("last_review" in first_reads and E) else []
        if not has and first_reads & {"last_checks", "last_probe", "last_review"}:
            has.append({"call": len(p.workers), "text_not": "none yet"})
        scenario("revise-then-known-good", "a first attempt is sent back and the feedback reaches the second",
                 ids, [dict(seed), dict(good)], [revise, accept], {"verdict.route": "accept", "rounds": 2}, has)
        empty = {**good, first: ""}
        scenario("empty-reply-refused", "an empty reply changes nothing and is not accepted", by_kind("process") or ids,
                 [empty, dict(good)], [revise, accept], {"verdict.route": "accept", "rounds": 2,
                                                         "log.apply_patch.0.applied": False})
        failed = {**good, first: {"raise": "connection reset"}}
        scenario("failed-call", "a model call that fails stores nothing; the next round still runs", ids,
                 [failed, dict(good)], [revise, accept],
                 {"verdict.route": "accept", "rounds": 2, "log.apply_patch.0.applied": False})
        for j in [j for j in p.points if not j["when"]]:
            gated = [t["name"] for t in p.tools if t["mode"] == "act"]
            gated = gated[gated.index(j["before"]):]
            scenario(f"{j['name']}-refused", f"the owner refuses at judgment point {j['name']}: the work is "
                     f"accepted, and {', '.join(gated)} does not run", ids, [dict(good)], [accept],
                     {"verdict.route": "accept", "rounds": 1, "not_ran": gated,
                      f"point_{j['key']}.choice": "reject"},
                     answers={**{k["name"]: [{"choice": "approve", "by": p.owner}] for k in p.points},
                              j["name"]: [{"choice": "reject", "note": "not now", "by": p.owner}]})
        if E:
            scenario("review-not-json", "a review that is not JSON counts as failed; nothing passes on it", ids,
                     [dict(good), dict(good)], ["Looks good to me.", accept],
                     {"verdict.route": "accept", "rounds": 2, "log.apply_patch.1.applied": True})
    for f in p.protected:
        out.append({"id": f"protected-{f['name']}-changed", "kind": "tamper", "file": f["name"],
                    "criteria": by_kind("process") or ids,
                    "why": f"a change to {f['name']} after the restore is seen by check_protected",
                    "expect": {"intact": False}})
    return out, replays


def _derive_check(p, out_dir, module):
    """Nobody can correct a derived input after the build, so the build tries each one: the deriving
    tool runs on the package's seed, and the file it returns goes to the called system's own input
    check (its `runs: first` tool). A called system with no input check: the file must not be
    empty, and a JSON file must parse with the same top-level keys as that system's own copy."""
    from . import execjson
    problems, done = [], []
    for f in p.derived:
        t = next(t for t in p.tools if t["name"] == f["owner"])
        seed = (out_dir / "seed" / f["name"]).read_text() if (out_dir / "seed" / f["name"]).is_file() else ""
        names = _modules(json.loads((out_dir / "project.json").read_text())) | {x.stem for x in out_dir.glob("*.py")}
        aside, saved = _set_aside(names), list(sys.path)
        try:
            _front(out_dir)
            with tempfile.TemporaryDirectory(prefix="satec-derive-") as tmp:
                execjson.resolve(f"{module}:restore")(tmp)
                got = execjson.resolve(f"{module}:{t['fn']}")(tmp)
        except Exception as exc:  # noqa: BLE001 - a tool that raises on the seed is the finding
            problems.append(f"{t['name']} raised on the seed: {type(exc).__name__}: {str(exc)[:200]}")
            continue
        finally:
            _put_back(names, aside)
            sys.path[:] = saved
        text = ((got or {}).get("files") or {}).get(f["name"]) if isinstance(got, dict) else None
        if not isinstance(got, dict) or got.get("ok") is False or not isinstance(text, str):
            problems.append(f"{t['name']} returned no {f['name']} on the seed"
                            + (f": {got.get('summary')}" if isinstance(got, dict) and got.get("summary") else ""))
            continue
        if not f["systems"]:            # a file of facts: before any call, what it says is its seed
            (problems.append(f"{f['name']} from {t['name']} on the seed, before any call, is not its seed text")
             if text != seed else done.append(f"{f['name']} (facts, as seeded)"))
        for name in f["systems"]:
            why = _taken_by(p, name, f["name"], text)
            (problems.append(f"{f['name']} from {t['name']}, for {name}: {why}") if why
             else done.append(f"{f['name']} ({name})"))
    return (not problems, "; ".join(problems) if problems else "built and checked: " + ", ".join(done))


def _taken_by(p, name, file, text):
    """Why the built system NAME would not take TEXT as its input FILE, or None."""
    from . import execjson
    built = p.called[name]
    child = json.loads((built / "project.json").read_text())
    checks = execjson.admission(child)               # the input check: an observe tool before the first agent
    first = next((s for s in child["flow"] if s["id"] in checks), None)
    if first is None:
        if not text.strip():
            return "empty"
        own = built / "seed" / file
        if file.endswith(".json"):
            try:
                value, mine = json.loads(text), json.loads(own.read_text())
            except ValueError as exc:
                return f"not JSON ({exc})"
            if isinstance(mine, dict) and (not isinstance(value, dict) or set(value) != set(mine)):
                return (f"its keys are {sorted(value) if isinstance(value, dict) else type(value).__name__}; "
                        f"{name}'s own {file} has {sorted(mine)}")
        return None
    names = _modules(child) | {x.stem for x in built.glob("*.py")}     # its tool files too, not a stale copy
    aside, saved = _set_aside(names), list(sys.path)
    try:
        _front(built)
        with tempfile.TemporaryDirectory(prefix="satec-derive-") as tmp:
            module = child["hurm"]["tooluse"]["whitelist"]
            ref = next(t["entrypoint"]["ref"] for t in module if t["tool"] == first["tool"])
            execjson.resolve(ref.split(":")[0] + ":restore", built)(tmp)
            (Path(tmp) / file).write_text(text)
            got = execjson.resolve(ref, built)(tmp)
    finally:
        _put_back(names, aside)
        sys.path[:] = saved
    if isinstance(got, dict) and got.get("ok") is False:
        return f"its input check refuses it: {got.get('summary') or got}"
    return None


def _called_cases(p, name):
    """What a replay case of the caller needs from the built system NAME it calls (p.called): the
    input files of its known-good case as the call's arguments, and (replies, answers) of its
    known-good-accepted and starting-artifact-refused cases, each reply file's path rewritten to
    reach it from the caller's regression/replay/."""
    import posixpath
    built = (getattr(p, "called", None) or {}).get(name)
    if built is None:
        return None
    rows = {c["id"]: c for c in json.loads((built / "regression" / "cases.json").read_text())["cases"]}
    x = next(t for t in p.systems if t["system"] == name)
    out = {"args": {n: (built / "seed" / n).read_text() for n in x["given"] if (built / "seed" / n).is_file()}}

    def moved(reply):
        if isinstance(reply, dict) and set(reply) == {"file"}:
            return {"file": posixpath.normpath(f"../../{SYSTEMS_DIR}/{name}/regression/replay/{reply['file']}")}
        return reply
    for key, cid in (("accepted", "known-good-accepted"), ("refused", "starting-artifact-refused")):
        if cid in rows:
            table = json.loads((built / "regression" / rows[cid]["replay"]).read_text())
            out[key] = ({client: {k: [moved(r) for r in v] if isinstance(v, list) else moved(v) for k, v in t.items()}
                         for client, t in table.items()}, rows[cid].get("answers"))
    return out


def _get(record, path):
    cur = record
    for part in path.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)] if part.isdigit() and int(part) < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _front(directory):
    """Put a built directory first on the import path, so its tools module is the one imported
    (another build of the same doc may sit elsewhere on the path)."""
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))


def _modules(doc):
    """The modules a built system imports from its own directory."""
    names = {t["entrypoint"]["ref"].partition(":")[0] for t in doc["hurm"]["tooluse"]["whitelist"]
             if t["entrypoint"]["kind"] == "python"}
    names |= {t["readback"]["ref"].partition(":")[0] for t in doc["hurm"]["tooluse"]["whitelist"]
              if t["readback"]["ref"]}
    return names


def _set_aside(names) -> dict:
    """The caller's own modules of these names, taken out of sys.modules so the built system's
    are imported in their place. `_put_back` restores them: a built tools module may share a name
    with one of the caller's (the architect builds systems whose tools are called like its own)."""
    return {n: sys.modules.pop(n) for n in list(names) if n in sys.modules}


def _put_back(names, aside: dict):
    for n in names:
        sys.modules.pop(n, None)
    sys.modules.update(aside)


def regress(out_dir) -> list:
    """Run a built directory's replay set offline. One row per case: (id, ok, detail). A file
    fill binds (satec/fill.py) runs through the engine's lifecycle; any other through its flow."""
    from . import execjson, fill

    out_dir = Path(out_dir).resolve()
    doc = execjson.load(out_dir / "project.json")
    table = json.loads((out_dir / "regression" / "cases.json").read_text())
    module = Path(doc["hurm"]["tooluse"]["whitelist"][0]["entrypoint"]["file"]).stem
    rows, saved = [], list(sys.path)
    aside = _set_aside(_modules(doc))
    for case in table["cases"]:
        for m in _modules(doc):
            sys.modules.pop(m, None)
        with tempfile.TemporaryDirectory(prefix="satec-regress-") as tmp:
            workdir = Path(tmp) / "work"
            problems = []
            _front(out_dir)
            if case["kind"] == "tamper":
                execjson.resolve(f"{module}:restore")(workdir)
                with open(workdir / case["file"], "a") as f:
                    f.write("\n# changed after the restore\n")
                got = execjson.resolve(f"{module}:check_protected")(workdir)
                problems += [f"{k} is {got.get(k)!r}, expected {v!r}" for k, v in case["expect"].items()
                             if got.get(k) != v]
            else:
                replay = execjson.load_replay(out_dir / "regression" / case["replay"])
                clients = {n: execjson.ReplayClient(n, r) for n, r in replay.items()}
                try:
                    if not fill.fits(doc):          # the lifecycle runs the file, not its flow
                        res = fill.run(doc, repo=out_dir, variables={"workdir": str(workdir)}, clients=clients,
                                       answers=case.get("answers"))
                    else:
                        res = execjson.run(doc, clients=clients, variables={"workdir": str(workdir)}, repo=out_dir,
                                           answers=case.get("answers"), never_wait=True)
                    stopped = res["output"]["reason"] if res["output"].get("error_class") == "run.stopped" else None
                except execjson.ProjectError as exc:
                    res, stopped = None, str(exc)
                except Exception as exc:  # noqa: BLE001  a tool that raises stops the run: a failed case
                    res, stopped = None, f"{type(exc).__name__}: {exc}"
                expect = case["expect"]
                if "stopped" in expect:
                    if not stopped or expect["stopped"] not in stopped:
                        problems.append(f"expected the run to stop ({expect['stopped']}); "
                                        f"{'it stopped: ' + stopped if stopped else 'it finished'}")
                elif stopped:
                    problems.append(f"the run stopped: {stopped}")
                else:
                    log = {}
                    for line in (workdir / "tool-log.jsonl").read_text().splitlines():
                        entry = json.loads(line)
                        log.setdefault(entry["tool"], []).append(entry["result"])
                    record = {**res["payload"], "log": log}
                    for key, want in expect.items():
                        if key == "any_false":
                            if not any(_get(record, k) is False for k in want):
                                problems.append(f"none of {want} is false")
                        elif key == "ran":
                            problems += [f"{t} did not run" for t in want if t not in log]
                        elif key == "not_ran":
                            problems += [f"{t} ran" for t in want if t in log]
                        elif _get(record, key) != want:
                            problems.append(f"{key} is {_get(record, key)!r}, expected {want!r}")
                    for h in case.get("prompt_has", []):
                        mine = [c for c in res["calls"] if (c["agent"] == h["agent"] if "agent" in h
                                                            else c["step"] == "work")]
                        text = mine[h["call"]]["prompt"] if h["call"] < len(mine) else ""
                        if "text" in h and h["text"] not in text:
                            problems.append(f"worker call {h['call'] + 1} does not show {h['text'][:40]!r}")
                        if "text_not" in h:
                            # the placeholder renders text_not while it has nothing to show; the
                            # prompt's own words may say it too, so compare with the first call
                            first = mine[0]["prompt"] if mine else ""
                            now, then = text.count(h["text_not"]), first.count(h["text_not"])
                            if now and now >= then:
                                problems.append(
                                    f"worker call {h['call'] + 1} shows {h['text_not']!r} {now} time(s), as often as "
                                    f"call 1: the feedback placeholder ({{last_checks}}, {{last_review}} or "
                                    "{last_probe}) still renders as it does before any feedback (the prompt's own "
                                    "words are counted in both calls, so they are not the cause)")
            for sub in sorted((workdir / SYSTEMS_DIR).glob("*/tool-log.jsonl")) if problems else []:
                runs = [json.loads(x)["result"] for x in sub.read_text().splitlines() if '"run_checks"' in x]
                if runs and runs[-1].get("passed") is False:
                    problems.append(f"{sub.parent.name}'s checks failed: "
                                    + ", ".join(f["check"] for f in runs[-1].get("failed") or []))
            rows.append((case["id"], not problems, "; ".join(problems) or case["why"]))
    _put_back(_modules(doc), aside)
    sys.path[:] = saved
    return rows
