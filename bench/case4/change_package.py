"""Column C of case 4: how the package `projects/desk-days` takes a rule that is added later.

A rule about the day's record comes as one Python file with one function,
`check(record, scores) -> list[str]` (an empty list when the record keeps the rule). Three steps,
each run on its own:

    python3 bench/case4/change_package.py place <check file>
    python3 bench/case4/change_package.py propose --state <a copy of a state folder> [--days 2,3]
    python3 bench/case4/change_package.py settle --state <the same copy> approve|refuse

## place: a person puts the check into the acceptance

The file is copied, byte for byte, to `oracles/added/<its name>`. The engine runs a script of
`oracles/` only when a tool names it with its digest, and an answer is held to it only when a
criterion of the agent names that tool. So the step also writes, the same way for any file:

- in `tooluse.yaml`, a tool `added.<name>` with the file's sha256, and the command that runs it;
- in `agents/cio.yaml`, that tool on the synthesizer's list, and one more criterion of its
  acceptance, beside the one that holds rules 1 to 4.

`oracles/rules.py` is not changed, and no prompt is. The command that runs the file (RUNNER
below, written into `tooluse.yaml`) puts the record together as it would be with the plan that
is being checked: the views and the responses from the task, the plan itself, the status as
case 3 reads it, and what the adapter left in the task's folder (`meta.json`, `scores.jsonl`,
`failures.json`). It calls `check(record, scores)` and refuses the plan with the sentences that
come back. With no file placed there is no such tool and no such criterion: nothing changes.

Every state folder follows the package: the engine reads the tools and the criteria from the
package each time it is opened on a state, so the next day of any world is held to the check.

## propose: the failure goes to the tuner

On a copy of one state folder. For each day named, the kept synthesizer run is held to each
added check on the files its own run saw. When none breaks one, the step says so and ends with
exit 3: there is nothing to hand to the tuner. Otherwise the latest such run is said wrong from
outside (`System.wrong`), with what the check returned as the reason. What is expected of the
answer can be said for any rule: every added check was asked about it and none said no. So the
task comes with the error as a case on the files the run saw, and a change is held to it. Then
`System.fix()` runs once: the tuner proposes a new text for one prompt, the engine tries it
(the case must fail as things stand and pass with the change, and no case of the regression set
may be lost), and a change that passes waits in a candidate package for a human. The step prints
all of it as JSON and answers nothing.

Only one run is said wrong: the engine hands every open error to the tuner as a task of its own,
and two would bring two changes to the same prompt, of which one could be adopted. The other
runs that break a check are named in the reason and in what is printed. For the same cause a
state that holds other open errors is refused (exit 4) unless `--hand-others` is given. When no
change came of a try (exit 1), the step can be run again on the same copy: the same error is
handed to the tuner once more.

Model calls are the engine's, through the adapter's stand-in: `CASE3_LEDGER` for a live run
(counted under `CASE3_WHO`, `C/change` when it is not set), `CASE3_REPLIES` for recorded replies.
The tuner's task, with every run the engine tries its proposal with, is one task under the
package's own lines (`runtime.yaml`, 2.5 USD): the call that crosses the line is the last one.

## settle: the human's answer

`approve`: the change is adopted in that state as the engine adopts it (`improve.adopt_promoted`,
the candidate as it was asked about and nothing else), and then written into the package folder
(`improve.write_into_package`): the prompt in `agents/<agent>.yaml`, and the case that came with
the error in `cases.yaml`. Every other state folder takes the new prompt the next time it is
opened (`hurm/memory.py`, `_follow_package`). `refuse`: the answer is written down in that
state, and the package stays as it is. Neither calls a model, and neither needs a ledger.

Exit codes: 0 done (propose: a question waits); 1 no change came of it; 2 not run as asked;
3 no kept run breaks an added check; 4 the state cannot be used.
"""
import argparse
import ast
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402 - the engine reads packages with it

from bench.case4 import run_package  # noqa: E402

PACKAGE = run_package.PACKAGE
PLACE = "oracles/added"
AGENT = "cio"                                  # the record is whole with its answer: the plan
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.py")
MARK = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")     # what the engine reads as a blank in a command
BEGIN, END = "  # ----- added check: {name} -----\n", "  # ----- end of added check: {name} -----\n"

# The command an added check is run by, the same for every file. The engine starts it in the
# task's folder and hands it the task and the answer on standard input; the last line it prints
# says whether the answer holds. The record is put together as `record_of` of oracles/rules.py
# puts it together (tests/test_case4_package.py holds the two to each other).
RUNNER = '''\
import json, os, sys
from pathlib import Path

ROLES = ("macro", "micro", "crowd")

def say(reasons):
    print(json.dumps({"holds": not reasons, "reasons": reasons}, ensure_ascii=False))
    sys.exit(1 if reasons else 0)

folder = next((f for f in os.environ.get("PATH", "").split(os.pathsep)
               if f and all((Path(f) / n).is_file() for n in ("check.py", "reading.py"))), None)
if folder is None:
    say(["how a record is read (bench/case3) is not in a folder on PATH; nothing is accepted without it"])
sys.path.insert(0, folder)
import check as case3, reading

facts = json.load(sys.stdin)
payload = facts.get("payload") if isinstance(facts.get("payload"), dict) else dict()
meta = json.loads(Path("meta.json").read_text())
if not Path("scores.jsonl").is_file() and meta["day"] > 1:
    say(["the folder of this task holds no scores.jsonl, so an added check cannot be given the scores"])
scores = ([json.loads(line) for line in Path("scores.jsonl").read_text().splitlines() if line.strip()]
          if Path("scores.jsonl").is_file() else [])
failures = json.loads(Path("failures.json").read_text()) if Path("failures.json").is_file() else []
round1 = payload.get("round1") if isinstance(payload.get("round1"), dict) else dict()
round2 = payload.get("round2") if isinstance(payload.get("round2"), dict) else dict()
plan = facts.get("artifact")
record = dict(state=meta.get("state") or "%s-day%s" % (meta["world"], meta["day"]), status=None, failures=failures,
              round1=dict((role, round1.get(role)) for role in ROLES),
              round2=dict((role, round2.get(role)) for role in ROLES), synthesis=plan)
views = [bool(reading.trades_of(record["round1"][role])) for role in ROLES]
plans = plan.get("trade_plans") if isinstance(plan, dict) else None
planned = isinstance(plans, list) and any(isinstance(p, dict) for p in plans)
whole = all(views) and all(case3.response_ok(record["round2"][role]) for role in ROLES)
record["status"] = "failed" if not planned or not any(views) else "success" if whole and not failures else "degraded"
if record["status"] != "success" and not failures:
    failures.append(dict(round="record", role=None, message="a part of the debate holds nothing usable"))

name = Path(sys.argv[1]).name
try:
    space = dict(__name__="added_check")
    exec(compile(Path(sys.argv[1]).read_text(), name, "exec"), space)
    found = space["check"](record, scores)
    if not isinstance(found, list):
        raise TypeError("check returned %s, not a list of sentences" % type(found).__name__)
except Exception as failed:
    say(["the added check %s could not be run on this record: %s: %s" % (name, type(failed).__name__, failed)])
say([str(reason) for reason in found])
'''
ARGV = ["python3", "-P", "-B", "-c", RUNNER, "{script}"]     # -P: the task's folder is no place to import from


class Refused(Exception):
    """The step is not run as asked. `code` is what the command ends with."""
    def __init__(self, why: str, code: int = 2):
        super().__init__(why)
        self.code = code


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", name[:-3].lower())


def tool_of(name: str) -> str:
    return "added." + slug(name)


def placed(package: Path) -> list:
    """The added checks of PACKAGE as its tool list names them: [{tool, script, sha256, argv}]."""
    tools = yaml.safe_load((package / "tooluse.yaml").read_text())["tools"]
    return [t for t in tools if t.get("kind") == "script" and str(t.get("script", "")).startswith(PLACE + "/")]


# -- place

def tool_text(name: str, digest: str) -> str:
    """The lines of tooluse.yaml for one added check."""
    code = "".join(f"        {line}\n" if line else "\n" for line in RUNNER.split("\n")[:-1])
    return (BEGIN.format(name=name) +
            "  # Written by bench/case4/change_package.py place. The command is the same for every added\n"
            "  # check: it puts the day's record together as it would be with the plan and asks the file.\n"
            f"  - name: {tool_of(name)}\n    kind: script\n    script: {PLACE}/{name}\n    sha256: {digest}\n"
            "    argv:\n      - python3\n      - \"-P\"\n      - \"-B\"\n      - \"-c\"\n      - |\n" + code +
            "      - \"{script}\"\n    timeout_s: 30\n" + END.format(name=name))


def with_tool(text: str, name: str, digest: str) -> str:
    """tooluse.yaml with the lines for NAME, in place of the ones it had."""
    block = re.compile(re.escape(BEGIN.format(name=name)) + ".*?" + re.escape(END.format(name=name)), re.S)
    text = block.sub("", text)
    return text + ("" if text.endswith("\n") else "\n") + tool_text(name, digest)


def with_criterion(text: str, name: str) -> str:
    """agents/cio.yaml with the tool of NAME on its list and one criterion that asks it. Nothing
    else of the file is touched: the prompt stays as it is, byte for byte."""
    tool = tool_of(name)
    lines = text.split("\n")
    at = [i for i, line in enumerate(lines) if re.fullmatch(r"  tools: \[[^\]]*\]", line)]
    if len(at) != 1:
        raise Refused(f"agents/{AGENT}.yaml: the list of its tools is not one line `  tools: [...]`")
    listed = [w.strip() for w in lines[at[0]][len("  tools: ["):-1].split(",") if w.strip()]
    if tool not in listed:
        lines[at[0]] = "  tools: [" + ", ".join([*listed, tool]) + "]"
    start = next((i for i, line in enumerate(lines) if line == "evaluate:"), None)
    if start is None:
        raise Refused(f"agents/{AGENT}.yaml: no `evaluate:` block")
    end = next((i for i in range(start + 1, len(lines)) if lines[i] and not lines[i].startswith((" ", "#"))), len(lines))
    while end > start and not lines[end - 1].strip():
        end -= 1
    if not any(line.strip() == f"tool: {tool}" for line in lines[start:end]):
        lines[end:end] = [f"    - id: added-{slug(name)}      # a person added it: {PLACE}/{name}",
                          "      object: outcome", "      check: oracle", f"      tool: {tool}"]
    return "\n".join(lines)


def place(source: Path, package: Path = PACKAGE) -> dict:
    """Put the check file SOURCE into the acceptance of PACKAGE. What it did, as a dict."""
    began, name = time.time(), source.name
    if not NAME.fullmatch(name):
        raise Refused(f"{name}: an added check is named with letters, digits, _ and - and ends in .py")
    data = source.read_bytes()
    try:
        tree = ast.parse(data)                       # read, never imported: nothing of it runs here
    except (SyntaxError, ValueError) as bad:
        raise Refused(f"{name}: not a Python file ({bad})") from bad
    if not any(isinstance(node, ast.FunctionDef) and node.name == "check" for node in tree.body):
        raise Refused(f"{name}: it has no function `check(record, scores)`")
    if MARK.search(RUNNER):
        raise Refused("the command that runs an added check holds a blank the engine would fill")
    taken = [t["script"] for t in placed(package) if t["name"] == tool_of(name) and t["script"] != f"{PLACE}/{name}"]
    if taken:
        raise Refused(f"{name}: its tool would be named {tool_of(name)}, as the tool of {taken[0]} is; give the file another name")
    digest = sha256(data)
    paths = {"file": package / PLACE / name, "tools": package / "tooluse.yaml", "agent": package / "agents" / f"{AGENT}.yaml"}
    before = {key: path.read_bytes() if path.exists() else None for key, path in paths.items()}
    after = {"file": data, "tools": with_tool(before["tools"].decode(), name, digest).encode(),
             "agent": with_criterion(before["agent"].decode(), name).encode()}
    prompt = yaml.safe_load(before["agent"])["act"]["prompt"]
    if yaml.safe_load(after["agent"])["act"]["prompt"] != prompt:
        raise Refused(f"agents/{AGENT}.yaml: the prompt would not stay as it is; nothing is written")
    paths["file"].parent.mkdir(exist_ok=True)
    for key, path in paths.items():
        if before[key] != after[key]:
            run_package.write_whole(path, after[key].decode())
    problems = check_package(package)
    if problems:                                     # not a package the engine takes: as it was before
        for key, path in paths.items():
            if before[key] is None:
                path.unlink()
            elif before[key] != after[key]:
                run_package.write_whole(path, before[key].decode())
        if not any(paths["file"].parent.iterdir()):
            paths["file"].parent.rmdir()
        raise Refused("the package would be refused, so nothing is changed:\n  - " + "\n  - ".join(problems), 1)
    return {"placed": f"{PLACE}/{name}", "sha256": digest, "tool": tool_of(name),
            "criterion": f"added-{slug(name)}", "agent": AGENT,
            "written": sorted(str(path.relative_to(package)) for key, path in paths.items() if before[key] != after[key]),
            "package": "accepted by the engine's check", "seconds": round(time.time() - began, 3)}


def check_package(package: Path) -> list:
    """What the engine's own check says of PACKAGE: nothing, when it is a package it takes."""
    run_package._engine()
    import package as packages  # noqa: PLC0415 - the engine's module, on the path from here on
    try:
        return packages.check(packages.read(package), package)
    except Exception as bad:  # noqa: BLE001 - a file that cannot be read as the package's is a problem too
        return [f"{type(bad).__name__}: {bad}"]


# -- propose

def held(tool: dict, files: dict, payload: dict, artifact, script: Path) -> list:
    """What the added check of TOOL says of ARTIFACT, asked as the engine asks it: the tool's own
    command, in a folder that holds FILES, with the task and the answer on standard input."""
    with tempfile.TemporaryDirectory(prefix="case4-held-") as tmp:
        world = Path(tmp)
        for name, text in files.items():
            path = world / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        line = [sys.executable if word == "python3" else str(script) if word == "{script}" else word for word in tool["argv"]]
        env = {"PATH": os.pathsep.join([str(run_package.CASE3), os.environ.get("PATH", "/usr/bin:/bin")]),
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "LC_ALL": "C", "HOME": tmp, "TMPDIR": tmp}
        done = subprocess.run(line, cwd=world, env=env, input=json.dumps({"payload": payload, "artifact": artifact}),
                              capture_output=True, text=True, timeout=tool.get("timeout_s", 30), check=False)
    last = (done.stdout.strip().splitlines() or [""])[-1]
    try:
        said = json.loads(last)
        reasons = said["reasons"] if isinstance(said, dict) and isinstance(said.get("reasons"), list) else None
    except ValueError:
        reasons = None
    if reasons is None or bool(done.returncode) != bool(reasons):
        return [f"{tool['name']} did not answer (exit {done.returncode}): {(done.stderr or done.stdout).strip()[-300:]}"]
    return [str(reason) for reason in reasons]


def expected(tools: list) -> dict:
    """What is expected of a right answer, for any rule: each added check was asked about it, and
    none said no. A run from before the check was placed does not hold this, and a new one holds
    it only when its first answer keeps the rule."""
    return {"probe": {"tool_calls": {"has": [{"name": t["name"], "exit": 0} for t in tools],
                                     "has_no": [{"name": t["name"], "exit": 1} for t in tools]}}}


def account(system, state: Path, error_id: str) -> dict:
    """What came of the error so far, read from what the engine wrote down in the state."""
    runtime, memory = system.hurm.runtime, system.hurm.memory
    fixes = [f for f in runtime.logged("fixes") if f["error"] == error_id]
    out = {"fix": [{k: v for k, v in f.items() if k != "at"} for f in fixes], "proposal": None,
           "trial_and_gates": None, "question": None}
    asked = next((f for f in reversed(fixes) if f.get("question")), None)
    tried = next((f for f in reversed(fixes) if f.get("proposal")), None)
    if tried is not None:                            # the tuner's own run: what it spent, and what its checks said
        run = next((r for r in runtime.fleet() if r.get("run_id") == tried["proposal"]), None)
        if run is not None:
            out["tuner_run"] = {"run": run["run_id"], "status": run["status"], "detail": run.get("detail", ""),
                                "spent": (run.get("probe") or {}).get("cost"), "failed": run.get("failed", [])}
    if asked is None:
        return out
    question = json.loads((state / "engine" / "human" / f"{asked['question']}.question.json").read_text())
    change = question["change"]
    versions = memory.history(change["source"], change["name"])
    base = (question.get("evidence") or {}).get("baseline") or versions[0]["version"]
    out["proposal"] = {"id": question["proposal"], "by": question["by"], "prompt": f"{change['source']}/{change['name']}",
                       "old_text": memory.read(change["source"], change["name"], base), "new_text": change["text"],
                       "reason": change["reason"], "candidate": question.get("candidate"),
                       "diff": (Path(question["candidate"]) / "change.diff").read_text() if question.get("candidate") else None}
    out["trial_and_gates"] = {"comparison": question.get("evidence"), "final_check": question.get("report")}
    answer = state / "engine" / "human" / f"{asked['question']}.answer.json"
    out["question"] = {"id": asked["question"], "point": question["point"], "to": question["to"],
                       "choices": question["choices"], "file": str(Path("engine") / "human" / f"{asked['question']}.question.json"),
                       "answer": json.loads(answer.read_text()) if answer.exists() else None,
                       "asks": f"adopt the new text of {change['source']}/{change['name']}, or leave the package as it is"}
    return out


def propose(state: Path, days: list, package: Path = PACKAGE, hand_others: bool = False) -> tuple:
    """(what is printed, the exit code)."""
    tools = placed(package)
    if not tools:
        raise Refused(f"no check is placed in {PLACE}/ of the package: there is nothing to hold a run to")
    if not (state / "engine").is_dir():
        raise Refused(f"{state}: no engine state there", 4)
    os.environ.setdefault("CASE3_WHO", "C/change")
    with tempfile.TemporaryDirectory(prefix="case4-change-") as empty, \
            run_package.desk(state, Path(empty), package=package) as system:
        runtime = system.hurm.runtime
        tasks = {t["task_id"]: t for t in runtime.logged("tasks")}
        breaks, unread = [], []
        for day in days:
            kept = state / "days" / str(day) / "parts" / f"{AGENT}.json"
            if not kept.exists():
                unread.append({"day": day, "why": "no kept synthesizer run"})
                continue
            part = json.loads(kept.read_text())
            files, task = runtime.run_input(part["run"]), tasks.get(part["task"])
            if files is None or task is None:
                unread.append({"day": day, "run": part["run"], "why": "the engine kept no files or no task of this run"})
                continue
            if day > 1 and "scores.jsonl" not in files:
                raise Refused(f"day {day}: the run {part['run']} was made in a folder without scores.jsonl (a state from "
                              "before the adapter gave a task its scores); a check cannot be asked about it", 4)
            why = {t["name"]: held(t, files, task["payload"], part["artifact"], package / t["script"]) for t in tools}
            why = {name: reasons for name, reasons in why.items() if reasons}
            if why:
                breaks.append({"day": day, "run": part["run"], "task": part["task"], "breaks": why})
        out = {"checks": [{"tool": t["name"], "file": t["script"], "sha256": t["sha256"]} for t in tools],
               "days": days, "breaking_runs": breaks, "not_read": unread}
        waits = [e for e in runtime.open_errors() if runtime.waiting(e["id"])]
        if waits:                                    # asked before: the same account, and nothing is called
            error = waits[-1]
            return {**out, "errors_said": [shown(error)], "already_asked": True, **account(system, state, error["id"])}, 0
        if not breaks:
            return {**out, "errors_said": [], "said": "no kept run of these days breaks an added check: there is "
                                                      "nothing to hand to the tuner, and no change comes of it"}, 3
        last = breaks[-1]
        others = [e for e in runtime.open_errors()   # this run, said wrong in an earlier try, is no other error
                  if not (e.get("run") == last["run"] and any(f.get("criterion") == "outside" for f in e.get("failed") or []))]
        if others and not hand_others:
            return {**out, "errors_said": [], "open_errors": [shown(e) for e in others],
                    "said": "this state holds open errors of its days; a fix pass hands each of them to the tuner as a "
                            "task of its own. Take a copy of another world's state, or give --hand-others"}, 4
        told = "; ".join(f"{name}: {' '.join(reasons)}" for name, reasons in last["breaks"].items())
        also = "".join(f" The plan of day {b['day']} breaks it too: " + "; ".join(
            f"{name}: {' '.join(reasons)}" for name, reasons in b["breaks"].items()) for b in breaks[:-1])
        why = (f"A rule about the day's record was added to the acceptance after this plan was taken. The record of "
               f"day {last['day']} with this plan does not keep it. {told}{also} A plan must keep the rule the first "
               "time it is handed in.")
        error = system.wrong(last["run"], why, expect=expected(tools))
        tried = system.fix()
        result = {**out, "errors_said": [shown(error)], "handed": [{k: v for k, v in t.items() if k != "at"} for t in tried],
                  **account(system, state, error["id"])}
    return result, 0 if result["question"] else 1


def shown(error: dict) -> dict:
    return {k: error.get(k) for k in ("id", "agent", "run", "task", "status", "detail") if k in error} | (
        {"case": error["case"]["id"], "expect": error["case"]["expect"]} if isinstance(error.get("case"), dict) else {})


# -- settle

@contextlib.contextmanager
def no_model(folder: Path):
    """While this is open the engine can call no model, whatever the caller's environment says:
    the stand-in answers from a list of recorded replies, and the list is empty."""
    before = os.environ.get("CASE3_REPLIES")
    none = folder / "no-replies.json"
    none.write_text("[]")
    os.environ["CASE3_REPLIES"] = str(none)
    try:
        yield
    finally:
        if before is None:
            os.environ.pop("CASE3_REPLIES", None)
        else:
            os.environ["CASE3_REPLIES"] = before


def settle(state: Path, choice: str, package: Path = PACKAGE) -> tuple:
    """(what is printed, the exit code). The human's answer to the question that waits in STATE."""
    if choice not in ("approve", "refuse"):
        raise Refused("the answer is approve or refuse")
    if not (state / "engine").is_dir():
        raise Refused(f"{state}: no engine state there", 4)
    answers = {"adopt_or_rollback": [{"choice": "approve" if choice == "approve" else "reject",
                                      "note": f"{choice}d by a person (bench/case4/change_package.py settle)"}]}
    before = check_package(package)
    if before:
        raise Refused("the package is not one the engine takes:\n  - " + "\n  - ".join(before), 1)
    with tempfile.TemporaryDirectory(prefix="case4-change-") as empty, no_model(Path(empty)), \
            run_package.desk(state, Path(empty), answers=answers, package=package) as system:
        from sate import improve  # noqa: PLC0415 - the engine's, on the path once the desk is open
        hurm = system.hurm
        runtime = hurm.runtime
        waits = [(e, runtime.waiting(e["id"])) for e in runtime.open_errors() if runtime.waiting(e["id"])]
        if len(waits) != 1:
            raise Refused(f"{len(waits)} questions wait in this state; settle answers exactly one", 4)
        error, url = waits[0]
        # The first step of System.fix, for this one question. The whole pass would also hand
        # every other open error to the tuner, and settling a question calls no model.
        decision = hurm.human.answered(url)
        if decision is None:
            raise Refused(f"the question {url} took no answer", 4)
        asked = next(f for f in runtime.logged("fixes") if f["error"] == error["id"] and f.get("question") == url)
        record = {"settles": url, "adopted": decision.choice == "approve", "closed": False, "why": decision.note}
        if "original_input" in asked:
            record["original_input"] = asked["original_input"]
        if decision.choice == "approve" and asked.get("candidate"):
            record.update(candidate=asked["candidate"], **improve.adopt_promoted(hurm, asked, decision.by))
        runtime.record_fix(error["id"], record)
        out = {"question": url, "answer": decision.choice, "by": decision.by, "error": error["id"],
               "state": {k: v for k, v in record.items() if k != "candidate"}, "package_changed": []}
        if choice == "refuse":
            return {**out, "said": "refused: the package stays as it is"}, 0
        if not record.get("adopted"):
            return {**out, "said": "approved, but the engine did not adopt it in this state; the package stays as it is"}, 1
        question = json.loads((state / "engine" / "human" / f"{url}.question.json").read_text())
        change = question["change"]
        if hurm.memory.read(change["source"], change["name"]) != change["text"]:
            return {**out, "said": "adopted, but the state does not read the new text back; the package stays as it is"}, 1
        kept = json.loads((Path(asked["candidate"]) / "proposal.json").read_text())
        case = kept.get("case") if isinstance(kept.get("case"), dict) else None
        changed = improve.write_into_package(package, hurm.memory.sources, change["source"], change["name"],
                                             change["text"], case)
        candidate = Path(asked["candidate"]) / "package"
        differs = [rel for rel in changed if (package / rel).read_bytes() != (candidate / rel).read_bytes()]
        out.update(package_changed=sorted(changed), version=record.get("version"))
    problems = check_package(package)
    if differs or problems:
        return {**out, "said": "written, but not as the candidate the human was asked about has it",
                "differs_from_candidate": differs, "package_problems": problems}, 1
    return {**out, "said": f"adopted in this state and written into the package: {', '.join(sorted(changed))}. "
                           "Every other state takes the new text the next time it is opened"}, 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Column C of case 4: a rule added to projects/desk-days later.")
    parser.add_argument("--package", type=Path, default=PACKAGE, help="the package folder (default: projects/desk-days)")
    steps = parser.add_subparsers(dest="step", required=True)
    one = steps.add_parser("place", help="a person's step: put a check file into the acceptance")
    one.add_argument("check", type=Path)
    two = steps.add_parser("propose", help="hand a kept run that breaks an added check to the tuner")
    two.add_argument("--state", type=Path, required=True, help="a copy of one world's state folder")
    two.add_argument("--days", default="2,3", help="the days whose kept run is looked at (default 2,3)")
    two.add_argument("--hand-others", action="store_true", help="go on though the state holds other open errors")
    three = steps.add_parser("settle", help="the human's answer to the question that waits")
    three.add_argument("--state", type=Path, required=True)
    three.add_argument("answer", choices=("approve", "refuse"))
    args = parser.parse_args(argv)
    package = args.package.resolve()
    try:
        if args.step == "place":
            out, code = place(args.check.resolve(), package), 0
        elif args.step == "propose":
            out, code = propose(args.state.resolve(), [int(d) for d in args.days.split(",") if d.strip()], package,
                                args.hand_others)
        else:
            out, code = settle(args.state.resolve(), args.answer, package)
    except (Refused, ValueError) as refused:
        print(f"not done: {refused}", file=sys.stderr)
        return getattr(refused, "code", 2)
    except Exception as refused:  # noqa: BLE001 - the engine's own refusal is said as one; anything else is a fault
        if type(refused).__name__ != "PackageError":
            raise
        print(f"not done: the engine refused: {refused}", file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
