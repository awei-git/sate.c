#!/usr/bin/env python3
"""An agent that lacks a tool gets one: written to a contract, tested, approved by a person, and used.

    python3 apps/tool-by-request/run.py                    the whole loop, replayed: no model, no account, no cost
    python3 apps/tool-by-request/run.py --answer reject    the same, with the person turning the tool down
    python3 apps/tool-by-request/run.py --live             the same with models, recorded in results/ (costs money)

The task is to total three columns of a table file. The desk may not add numbers up itself and has no
tool that does. Real in a replay: the engine, every tool call, the hidden tests, the trial of the tool, the
sandbox and the comparison with the right totals. Played back: what the models said. The two answers and the
files the builder wrote are the ones of the recorded live run; the tool calls between them, and the
answers to the package's two small cases, are written here. The desk's right answer is only given once
the tool has returned the right total for each column.

Exit 0 if every step came out as it should, 1 if one did not.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

if sys.version_info < (3, 12):
    sys.exit(f"run.py needs Python 3.12 or later, and this is {sys.version.split()[0]}")
try:
    import yaml
except ModuleNotFoundError:
    sys.exit("run.py needs PyYAML. Install it in a virtual environment, as the README shows")

import build_agentic_system  # noqa: E402
from hurm.runtime import Runtime  # noqa: E402

TOOL, SCRIPT = "table.sum", "tools/table_sum.py"
WROTE = (SCRIPT, "tooluse.yaml", "agents/desk.yaml")
RESULTS = HERE / "results"
RIGHT = json.loads((HERE / "expected.json").read_text())
spent = []                              # what every call of a model cost, in the order they were made; None: nobody knows


class Unexpected(Exception):
    """A step did not come out as it should."""


def must(held, what):
    if not held:
        raise Unexpected(what)


def count_the_cost():
    priced = Runtime.priced

    def kept(self, price):
        unknown = self.unpriced
        cost = priced(self, price)
        spent.append(None if self.unpriced > unknown else cost)
        return cost
    Runtime.priced = kept


def wrong_rows(artifact) -> list:
    """The columns whose entry is not the one in expected.json, worked out apart from any agent."""
    given = {row.get("column"): row for row in artifact["totals"]}
    return [row["column"] for row in RIGHT["totals"] if given.get(row["column"]) != row]


def shown(artifact) -> str:
    return ", ".join(f"{row['column']} {row.get('total') or row['status']}" for row in artifact["totals"])


def overheard(system) -> list:
    """What TOOL is asked and what it answers from now on, as the agent gets it: (arguments, result)."""
    if TOOL not in system.hurm.tooluse.tools:
        return []
    tool, heard = system.hurm.tooluse.get(TOOL), []
    function = tool.function

    def kept(ctx, **args):
        heard.append((args, function(ctx, **args)))
        return heard[-1][1]
    tool.function = kept
    return heard


def not_from_the_tool(artifact, heard: list) -> list:
    """The columns reported with a total that no answer of the tool in HEARD gives for that column."""
    table = json.loads((HERE / "task/request.json").read_text())["table"]

    def total(printed):
        try:
            return json.loads(printed)["sum"]
        except (ValueError, KeyError, TypeError):      # it said it went well and printed something else: it gave no total
            return None
    gave = {(args["column"], total(result["stdout"])) for args, result in heard if args.get("path") == table and result["exit"] == 0}
    return [row["column"] for row in artifact["totals"] if row["status"] == "ok" and (row["column"], row["total"]) not in gave]


def played(table: str, columns: list, right: dict, without: dict) -> list:
    """What the desk's model says: it reads the request and the table; if its prompt knows the tool, it asks
    for one column after the other, each time only once the result before came back; then it gives the answer
    RIGHT. Where a result is not the one expected, it gives the answer WITHOUT the tool."""
    call = lambda tool, **args: {"call": {"tool": tool, "args": args}}  # noqa: E731
    seen = [f'\\"sum\\": \\"{row["total"]}\\"' if row["status"] == "ok" else '\\"error\\": \\"no column\\"'
            for row in right["totals"]]
    then = [*(call(TOOL, path=table, column=column) for column in columns), {"artifact": right}]
    return [call("state.read", path="request.json"), call("state.read", path=table),
            *({"when": when, "reply": reply} for when, reply in zip((TOOL, *seen), then, strict=True)),
            {"artifact": without}]


def recorded(before: dict) -> tuple:
    """The replies of the task, and those of each case the tool is tried on."""
    task = {"desk": played("tables/spend.csv", [row["column"] for row in RIGHT["totals"]], RIGHT, before)}
    cases = {"wrong-desk-0001": task}
    for name, columns in (("a-column-is-missing", ["amount", "tax"]), ("every-column-is-there", ["amount"])):
        ok = {"amount": {"column": "amount", "status": "ok", "total": "6.50"}, "tax": {"column": "tax", "status": "missing"}}
        none = {**ok, "amount": {"column": "amount", "status": "not_computed"}}
        cases[name] = {"desk": played("tables/small.csv", columns, *(
            {"state": name, "totals": [rows[c] for c in columns]} for rows in (ok, none)))}
    return task, cases


def loop(folder: Path, answer: str, live: bool) -> dict:
    packages, world, state = folder / "packages", folder / "task", folder / "state"
    shutil.copytree(HERE / "packages", packages, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(HERE / "task", world)
    desk, record, cost_at = packages / "totals-desk", {}, 0

    def start(replies, answers=None):                    # None: an answer is a file in state/human; {}: nobody is there
        return build_agentic_system.build(desk, state, world=world, answers=answers, recorded=None if live else cases,
                                          replies=None if live else json.loads(json.dumps(replies)))

    def cost() -> str:
        nonlocal cost_at
        calls, cost_at = spent[cost_at:], len(spent)
        must(None not in calls, "a model call gave no price, so what this run cost is not known")
        new = sum(calls)
        record.setdefault("money_usd", []).append(new)
        return f" ({new:.4f} USD)" if live else ""

    def step(number, text):
        print(f"{number}  {text}", flush=True)

    build = {}
    if not live:
        kept = json.loads((RESULTS / "live.json").read_text())
        task, cases = recorded(kept["first"])
        build = {"toolsmith": {"builder": [{"files": {f"tree/target/{name}": (RESULTS / "built" / name).read_text() for name in WROTE}}]}}
        task = {**task, **build}

    system = start(None if live else task, answers={})
    first = system.run({"state": "task"})
    must(first.status == "accepted", f"the first run ended {first.status}: {first.detail}")
    bad = wrong_rows(first.artifact)
    record["first"] = first.artifact
    step(1, f"The desk answers: {shown(first.artifact)}{cost()}")
    must(bad, "the first answer was already right, so there is nothing to build")
    must(TOOL not in [t["name"] for t in first.probe.tool_calls], "the tool was there from the start")
    expect = {"artifact": {"state": RIGHT["state"], "totals": {"has": RIGHT["totals"], "has_no": [{"status": "not_computed"}]}}}
    system.wrong(first.run_id, f"{len(bad)} of {len(RIGHT['totals'])} columns are not reported right: {', '.join(bad)}.", expect)
    step(2, f"It is told that this is wrong for {', '.join(bad)}")

    proposal, = system.fix()
    price = cost()
    wrote = {name: file.read_text() for name in WROTE for file in state.glob(f"builds/*/world/tree/target/{name}")}
    must(proposal.get("question") and not proposal["adopted"], f"no tool to ask about{price}: {proposal['why']}")
    seen = json.loads((state / "human" / f"{proposal['question']}.question.json").read_text())["evidence"]
    step(3, f"A builder writes {TOOL}, and it passes {hidden_cases(packages)} hidden tests{price}")
    must(not seen["regressions"] and seen["fixed"], "the tool did not fix the task, or broke a case")
    must(seen["passes_with_the_tools_emptied"] is False, "the task passes without what the tool says")
    record["trial"] = {k: seen[k] for k in ("cases", "candidate_passed", "baseline_passed", "passes_with_the_tools_emptied")}
    step(4, f"Tried on a copy: {seen['candidate_passed']} of {len(seen['cases'])} cases pass with it, "
            f"{seen['baseline_passed']} without, and the task fails again when the tool is made to say nothing")
    must(not (desk / SCRIPT).exists(), "the tool was put in before anyone approved it")

    (state / "human" / f"{proposal['question']}.answer.json").write_text(json.dumps({"choice": answer}) + "\n")
    system = start({})
    settled, *_ = system.fix()
    adopted = (desk / SCRIPT).exists()
    must(settled["adopted"] == adopted == (answer == "approve"), f"the answer was not followed: {settled['why']}")
    step(5, f"The owner is asked, and says {answer} (given by this script; otherwise a person writes that file)")

    system = start(None if live else task, answers={})
    heard = overheard(system)
    second = system.run({"state": "task"})
    must(second.status == "accepted", f"the second run ended {second.status}: {second.detail}")
    record["second"], left = second.artifact, wrong_rows(second.artifact)
    step(6, f"The same task again: {shown(second.artifact)}{cost()}")
    must(bool(left) != adopted, f"after {answer}, wrong: {', '.join(left) or 'nothing'}")
    if own := not_from_the_tool(second.artifact, heard):
        raise Unexpected(f"a total was given that {TOOL} did not work out: {', '.join(own)}")
    record["used"] = [call["name"] for call in second.probe.tool_calls].count(TOOL)
    if live:                                              # only now, so what is kept is all of one run
        for name in WROTE:                                # as the builder wrote it
            (RESULTS / "built" / name).parent.mkdir(parents=True, exist_ok=True)
            (RESULTS / "built" / name).write_text(wrote[name])
    print("\nRight in every column, with a tool nobody wrote by hand." if adopted else "\nWrong as before: no tool gets in without a yes.")
    return record


def hidden_cases(packages: Path) -> int:
    sys.dont_write_bytecode = True                  # a package holds no file it does not name
    sys.path.insert(0, str(packages / "table-tool-builder/oracles"))
    import contract
    return len(contract.CASES)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--answer", choices=("approve", "reject"), default="approve", help="what the owner says to the tool")
    parser.add_argument("--live", action="store_true", help="call the models, and record what they say")
    args = parser.parse_args()
    if args.live and args.answer == "reject":
        parser.error("a live run records the loop to its end, so it goes with approve")
    # The package's scripts are started as `python3`: this one, with the PyYAML that was found above.
    os.environ["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", "")))
    count_the_cost()
    print("The task: total the columns amount, shipping and tax of a table file.\n")
    with tempfile.TemporaryDirectory(prefix="tool-by-request-", delete=not args.live) as tmp:
        try:
            record = loop(Path(tmp).resolve(), args.answer, args.live)
        except Unexpected as problem:
            print(f"\nrun.py: {problem}", file=sys.stderr)
            if args.live:                                 # a run that broke off is on the record too, with what it cost
                broke = RESULTS / "broke-off.json"
                kept = json.loads(broke.read_text()) if broke.is_file() else []
                broke.write_text(json.dumps([*kept, {"why": str(problem), "money_usd": spent}], indent=1) + "\n")
            return 1
        finally:
            if args.live:
                print(f"\nspent: {sum(c or 0 for c in spent):.4f} USD, and {spent.count(None)} without a price, in {len(spent)} model calls; everything it left is in {tmp}")
    if args.live:
        (RESULTS / "live.json").write_text(json.dumps(record, indent=1) + "\n")
    else:
        kept = json.loads((RESULTS / "live.json").read_text())
        print(f"No model was called. The recorded run cost {sum(kept['money_usd']):.4f} USD.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
