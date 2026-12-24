#!/usr/bin/env python3
"""Round two: the loop of ../run.py on four more kinds of tool, three runs of each.

    python3 apps/tool-by-request/round2/round2.py              every recorded run, replayed: no model, no account, no cost
    python3 apps/tool-by-request/round2/round2.py --live       the twelve runs with models, recorded in results/ (costs money)

One agent, packages/question-desk, may read files and works nothing out. One builder, packages/tool-builder,
writes one tool to a contract. What differs is in kinds/<kind>: the contract, the entry of the tool, its hidden tests
(tests.json, checked against reference.py; no agent is shown either), a question with its files (task/), and the
right answer (task.json, worked out by reference.py).

A run counts if, in this order: the first answer is not right; a tool is built and passes every hidden test; it is
approved and put in; and the same question is then answered with exactly the right object, which a call of the tool
printed in that run. Anything else, a run that broke off among them, is a run that failed. Fewer than 10 of 12: stop.
Exit 0 if all twelve are recorded and every one that counted counts again, by its record and in the replay; 1 otherwise.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import Unexpected, build_agentic_system, count_the_cost, must, spent, yaml  # noqa: E402

KINDS = ("working-days", "percentile", "two-ledgers", "version-range")
RUNS, BAR, MOST_USD = 3, 10, 5.0
RESULTS = HERE / "results"


def of(kind, name):
    text = (HERE / "kinds" / kind / name).read_text()
    return json.loads(text) if name.endswith(".json") else text


def entry(kind) -> dict:
    return yaml.safe_load(of(kind, "entry.yaml"))[0]


def assemble(kind, folder: Path):
    """The two packages for one kind of tool, and the folder the question is asked in."""
    shutil.copytree(HERE / "packages", folder / "packages", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(HERE / "kinds" / kind / "task", folder / "task")
    desk, builder, small = folder / "packages/question-desk", folder / "packages/tool-builder", of(kind, "task.json")["small"]

    def put(file, old, new):
        text = file.read_text()
        must(text.count(old) == 1, f"{file.name} does not have {old!r} once")
        file.write_text(text.replace(old, new))
    put(builder / "oracles/contract.py", "ENTRY, TESTS = {}, []", f"ENTRY, TESTS = {entry(kind)!r}, {of(kind, 'tests.json')!r}")
    for package, script in ((builder, "oracles/contract.py"), (desk, "oracles/form.py")):
        put(package / "tooluse.yaml", 'sha256: "0"', f"sha256: {hashlib.sha256((package / script).read_bytes()).hexdigest()}")
    memory = yaml.safe_load((builder / "memory.yaml").read_text())
    shown = "".join(f"  {line}\n" for line in of(kind, "entry.yaml").splitlines())
    next(s for s in memory["sources"] if s["id"] == "contracts")["items"]["tool"] = of(kind, "contract.md") + "\n" + shown
    (builder / "memory.yaml").write_text(yaml.safe_dump(memory, sort_keys=False))
    request = json.dumps(small["request"])
    (desk / "cases.yaml").write_text(yaml.safe_dump([
        {"id": "a-file-is-not-there", "payload": {"state": "a-file-is-not-there"}, "world": {"request.json": request},
         "expect": {"status": "accepted", "artifact": {"status": "missing"}}},
        {"id": "a-small-question", "payload": {"state": "a-small-question"}, "world": {"request.json": request, **small["files"]},
         "expect": {"status": "accepted", "artifact": {"state": "a-small-question"}}}], sort_keys=False))


def played(state, args, printed, right, tool) -> list:
    """What the desk's model says in a replay: it reads the request; if its prompt knows the tool, it calls it; the right
    answer is only given once the tool has printed PRINTED. Otherwise it says that it has no tool for this."""
    call = lambda name, **args: {"call": {"tool": name, "args": args}}  # noqa: E731
    return [call("state.read", path="request.json"), {"when": tool, "reply": call(tool, **args)},
            {"when": json.dumps(printed)[1:-1], "reply": {"artifact": {"state": state, "status": "ok", "answer": right}}},
            {"artifact": {"state": state, "status": "not_computed", "answer": None}}]


def replies(kind, kept) -> tuple:
    """The replies of the task, and those of each case the tool is tried on."""
    task, tool = of(kind, "task.json"), entry(kind)["name"]
    small = task["small"]
    asked = {"desk": played("task", kept["call"]["args"], kept["call"]["printed"], task["right"], tool)}
    gone = {"artifact": {"state": "a-file-is-not-there", "status": "missing", "answer": None}}
    return asked, {"wrong-desk-0001": asked, "a-file-is-not-there": {"desk": [gone]},
                   "a-small-question": {"desk": played("a-small-question", small["args"], json.dumps(small["right"]), small["right"], tool)}}


def loop(kind, folder: Path, record: dict, kept=None, wrote=None) -> dict:
    """One run, with models, or with KEPT, the record of one, and WROTE, the files its builder wrote. What it finds
    out goes into RECORD as it goes, so that a run that breaks off leaves what there was."""
    assemble(kind, folder)
    desk, state, world, right = folder / "packages/question-desk", folder / "state", folder / "task", of(kind, "task.json")["right"]
    tool, script = entry(kind)["name"], entry(kind)["script"]
    names, live, cost_at = (script, "tooluse.yaml", "agents/desk.yaml"), kept is None, 0
    task, cases = (None, None) if live else replies(kind, kept)

    def start(said, answers=None):
        return build_agentic_system.build(desk, state, world=world, answers=answers, recorded=cases,
                                          replies=None if live else json.loads(json.dumps(said)))

    def cost(step):
        nonlocal cost_at
        calls, cost_at = spent[cost_at:], len(spent)
        record.setdefault("money_usd", {})[step] = None if None in calls else sum(calls)

    system = start(None if live else {**task, "toolsmith": {"builder": [
        {"files": {f"tree/target/{name}": wrote[name] for name in names}}]}}, answers={})
    first = system.run({"state": "task"})
    record["first"] = first.artifact
    cost("first answer")
    must(first.status == "accepted", f"the first run ended {first.status}: {first.detail}")
    must(tool not in [t["name"] for t in first.probe.tool_calls], "the tool was there from the start")
    must(first.artifact["answer"] != right, "the first answer was already right, without a tool")
    system.wrong(first.run_id, "The question is not answered right.",
                 {"artifact": {"state": "task", "status": "ok", "answer": right}})

    proposal, *_ = system.fix()
    cost("the tool, and trying it")
    builds = sorted(state.glob("builds/*/world/tree/target"), key=lambda p: p.stat().st_mtime)
    record["wrote"] = {name: (builds[-1] / name).read_text() for name in names if builds and (builds[-1] / name).is_file()}
    must(proposal.get("question") and not proposal["adopted"], f"no tool to ask about: {proposal['why']}")
    seen = json.loads((state / "human" / f"{proposal['question']}.question.json").read_text())["evidence"]
    record["trial"] = {k: seen[k] for k in ("cases", "candidate_passed", "baseline_passed", "passes_with_the_tools_emptied")}
    must(not seen["regressions"] and seen["fixed"], "the tool did not fix the task, or broke a case")
    must(seen["passes_with_the_tools_emptied"] is False, "the task passes without what the tool says")
    must(not (desk / script).exists(), "the tool was put in before anyone approved it")

    (state / "human" / f"{proposal['question']}.answer.json").write_text('{"choice": "approve"}\n')
    settled, *_ = start({}).fix()
    must(settled["adopted"] and (desk / script).is_file(), f"approved, and not put in: {settled['why']}")

    system, heard = start(None if live else task, answers={}), []
    held = system.hurm.tooluse.get(tool)
    function = held.function

    def overheard(ctx, **args):
        result = function(ctx, **args)
        heard.append({"args": args, "exit": result["exit"], "printed": result["stdout"]})
        return result
    held.function = overheard
    second = system.run({"state": "task"})
    record.update(second=second.artifact, calls=heard)
    cost("second answer")
    must(second.status == "accepted", f"the second run ended {second.status}: {second.detail}")
    must(second.artifact["status"] == "ok" and second.artifact["answer"] == right, "the second answer is not right")
    gave = [c for c in heard if c["exit"] == 0 and same(c["printed"], right)]
    must(gave, f"the right answer did not come from a call of {tool}")
    record["call"] = {"args": gave[-1]["args"], "printed": gave[-1]["printed"]}
    return record


def same(text, right) -> bool:
    try:
        return json.loads(text) == right
    except ValueError:
        return False


def holds(kind, record):
    """The rule again, on what was recorded of the two answers and the calls: a replay gives the desk's words by itself."""
    right, second = of(kind, "task.json")["right"], record.get("second") or {}
    must((record.get("first") or {}).get("answer") != right, "the recorded first answer was already right")
    must(second.get("status") == "ok" and second.get("answer") == right, "the recorded second answer is not right")
    must(any(c["exit"] == 0 and same(c["printed"], right) for c in record.get("calls", [])),
         "no recorded call of the tool printed the right answer")


def one(kind, number) -> bool:
    """One live run, on the record however it ends."""
    record, folder = {"kind": kind, "run": number, "counts": False, "why": None}, Path(tempfile.mkdtemp(prefix=f"{kind}-{number}-"))
    try:
        loop(kind, folder.resolve(), record)
        record["counts"] = True
    except Exception as problem:                           # whatever it was, the run failed
        record["why"] = f"{'' if isinstance(problem, Unexpected) else type(problem).__name__ + ': '}{problem}".replace(str(folder.resolve()), "")
    record["model_calls"], record["spent_usd"] = len(spent), sum(c or 0 for c in spent)
    record["without_a_price"] = spent.count(None)
    at = RESULTS / f"{kind}-{number}"
    for name, text in record.pop("wrote", {}).items():     # as the builder wrote it
        (at / name).parent.mkdir(parents=True, exist_ok=True)
        (at / name).write_text(text)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{kind}-{number}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    print(f"{kind} {number}: {'counts' if record['counts'] else 'failed: ' + record['why']}  ({record['spent_usd']:.4f} USD; left in {folder})", flush=True)
    return record["counts"]


def records() -> list:
    return [json.loads(f.read_text()) for kind in KINDS for n in range(1, RUNS + 1) if (f := RESULTS / f"{kind}-{n}.json").is_file()]


def live():
    if RESULTS.exists():
        sys.exit("results/ is there already: one round is run once")

    def start(job):
        if sum(r["spent_usd"] for r in records()) >= MOST_USD:
            return print(*job, "not started: the money for the round is spent")
        return subprocess.run([sys.executable, __file__, "--one", job[0], str(job[1])])
    with ThreadPoolExecutor(4) as side_by_side:
        list(side_by_side.map(start, [(kind, n) for n in range(1, RUNS + 1) for kind in KINDS]))


def replay() -> int:
    """Every recorded run that counted, through the engine again; the others as they were recorded."""
    odd, wide = [], max(map(len, KINDS)) + 2
    print(f"{'kind of tool':<{wide}}hidden tests  " + "".join(f"{f'run {n}':<10}" for n in range(1, RUNS + 1)))
    kept = {(r["kind"], r["run"]): r for r in records()}
    for kind in KINDS:
        line = f"{kind:<{wide}}{len(of(kind, 'tests.json')):<14}"
        for n in range(1, RUNS + 1):
            r, at = kept.get((kind, n)), RESULTS / f"{kind}-{n}"
            if not r or not r["counts"]:
                line += f"{'failed' if r else 'not run':<10}"
                continue
            with tempfile.TemporaryDirectory(prefix="tool-by-request-") as tmp:
                try:
                    holds(kind, r)
                    loop(kind, Path(tmp).resolve(), {}, r, {str(f.relative_to(at)): f.read_text() for f in at.rglob("*") if f.is_file()})
                    line += f"{'right':<10}"
                except Unexpected as problem:
                    line += f"{'NOT AGAIN':<10}"
                    odd.append(f"{kind} {n}: {problem}")
        print(line.rstrip(), flush=True)
    counts, cost = sum(r["counts"] for r in kept.values()), sum(r["spent_usd"] for r in kept.values())
    for r in kept.values():
        if not r["counts"]:
            print(f"failed when it was run: {r['kind']} {r['run']}: {r['why']}")
    total = len(KINDS) * RUNS
    print(f"\n{counts} of {total} runs got their tool and then answered right; the bar was {BAR}. "
          f"No model was called now. The recorded runs cost {cost:.4f} USD, {cost / counts if counts else 0:.4f} for each one that counted.")
    if odd:
        print("\nNot as recorded:", *odd, sep="\n  ")
    return int(bool(odd) or len(kept) < total)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="call the models, and record what they say")
    parser.add_argument("--one", nargs=2, metavar=("KIND", "N"), help="one live run; --live starts these")
    args = parser.parse_args()
    os.environ["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", "")))   # the packages' python3
    count_the_cost()
    if args.one:                                           # the tests and the reference are here: no command may read them
        os.environ["SATEC_SANDBOX_HIDE"] = str(HERE.parent)
        one(args.one[0], int(args.one[1]))
        return 0
    if args.live:
        live()
    return replay()


if __name__ == "__main__":
    sys.exit(main())
