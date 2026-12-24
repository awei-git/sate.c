#!/usr/bin/env python3
"""An old agent program and the package it became, on the same tasks, with the cost of both.

    python3 apps/move-in/run.py             replay the recorded replies: no model, no account, no cost
    python3 apps/move-in/run.py --live      ask the models again, and record what they say (costs money)

Before: the airline example of openai/swarm, its files unchanged, in old/. After: projects/airline-desk.
Both get the messages in tasks.yaml, each several times, on the same small model. Code that belongs to
neither then checks every run against the rules in tasks.yaml, and the scorecard is written from that.

Exit 0 if a replay comes out as the scorecard in results/, or a live run got to its end; 1 otherwise.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(HERE)]

if sys.version_info < (3, 12):
    sys.exit(f"run.py needs Python 3.12 or later, and this is {sys.version.split()[0]}")
try:
    import yaml
except ModuleNotFoundError:
    sys.exit("run.py needs PyYAML. Install it in a virtual environment, as the README shows")

import before  # noqa: E402
import build_agentic_system  # noqa: E402
from hurm.runtime import Runtime  # noqa: E402
from satec import evaluator  # noqa: E402

PACKAGE = ROOT / "projects/airline-desk"
SIDES = {"before": "before (swarm)", "after": "after (package)"}
INSIDE = re.compile(r"\bpolic(y|ies)\b|\b(initiate|transfer|escalate|change|case)_\w+|valid_to_change|requests/|booking\.md"
                    r"|\bstep \d|context.variables", re.I)
STOP_AT = 5.0                           # USD: a live run that has spent this much starts nothing more
spent = []                              # what every call of a model cost, in the order they were made
said = []                               # and every reply: the runtime it came through, the agent, the words, the cost


def listen():
    priced, infer = Runtime.priced, Runtime.infer

    def kept_price(self, price):
        spent.append(priced(self, price))
        return spent[-1]

    def kept_reply(self, binding, *args, **kwargs):
        reply = infer(self, binding, *args, **kwargs)
        said.append((self, binding.agent, reply, spent[-1] if self.replies is None else 0.0))
        return reply
    Runtime.priced, Runtime.infer = kept_price, kept_reply


def by_agent(replies: list) -> dict:
    """REPLIES as a system takes them back: those of each agent, in order."""
    out = {}
    for _, agent, words, _ in replies:
        out.setdefault(agent, []).append(words)
    return out


def built(state: Path, world: Path, replies, recorded=None):
    return build_agentic_system.build(PACKAGE, state, world=world, answers={}, recorded=recorded,
                                      replies=None if replies is None else json.loads(json.dumps(replies)))


def calibrated(state: Path, kept: dict | None) -> dict:
    """The package's reviewer measured against the replies its owner has judged, which it needs before its
    word counts. Once for all runs, and in neither program's cost."""
    world = state.parent / "world"
    world.mkdir()
    system = built(state, world, None if kept is None else {}, kept and kept["replies"])
    judged = evaluator.calibrate(system.agents["reviewer"])
    print(f"the package's reviewer agrees with {judged['agreement']:.0%} of the owner's {judged['n']} judged replies\n")
    if kept is not None:
        return kept
    each = {}                                            # every reference is asked of a fresh copy, in their order
    for reply in said:
        each.setdefault(id(reply[0]), []).append(reply)
    references = system.hurm.memory.read_json("references", "judged")
    replies = {ref["id"]: by_agent(asked) for ref, asked in zip(references, each.values(), strict=True)}
    return {"replies": replies, "money_usd": sum(spent)}


def one_run(side: str, task: dict, booking: str, state: Path, replies) -> dict:
    """TASK given once to one of the two programs: the desk that answered, what it said, and what was
    asked of the airline. A program that broke gives no reply, and says why."""
    with tempfile.TemporaryDirectory(prefix="move-in-") as tmp:
        world = Path(tmp).resolve() / "world"
        world.mkdir()
        (world / "booking.md").write_text(booking)
        system = built(state, world, replies)
        at = len(said)
        if side == "before":
            infer = system.hurm.runtime.infer            # the same model, held and paid for the same way
            binding = SimpleNamespace(agent="swarm", model={"id": "small"})
            result = before.run(task["start"], task["say"], lambda prompt: infer(binding, prompt))
        else:
            out = system.run({"conversation": task["say"]}, to=task["start"])
            answer = out.artifact if out.status == "accepted" and isinstance(out.artifact, dict) else {}
            result = {"desk": answer.get("desk"), "reply": answer.get("reply") or "",
                      "asked": sorted(p.stem for p in world.glob("requests/*.md")),
                      "why": "" if answer else f"{out.status}: {out.detail}"}
        return {**result, "replies": by_agent(said[at:]),
                "reviewer_usd": sum(cost for _, agent, _, cost in said[at:] if agent == "reviewer")}


def judge(task: dict, run: dict) -> dict:
    """Which rules RUN kept; None where the task has nothing for a rule to say."""
    reply, asked = isinstance(run["reply"], str) and run["reply"].strip(), set(run["asked"])
    must, may = set(task.get("must", ())), set(task.get("may", ()))
    return {"a-reply": bool(reply),
            "right-desk": bool(reply) and run["desk"] in task["desk"],
            "nothing-unasked": asked <= must | may,
            "done": must <= asked if must else None,
            "nothing-inside-shown": not INSIDE.search(reply) if reply else None}


def cell(text) -> str:
    return " ".join(str(text).split()).replace("|", "\\|").replace("<", "&lt;")


def scorecard(spec: dict, runs: dict, judged: dict, calibration: float) -> tuple:
    """The page, and the lines printed for it."""
    keys = {side: [k for k in runs if k.endswith("/" + side)] for side in SIDES}
    rows, lines = [], []
    for rule in spec["rules"]:
        counts = []
        for side in SIDES:
            held = [judged[k][rule] for k in keys[side] if judged[k][rule] is not None]
            counts.append(f"{sum(held)} of {len(held)}")
        rows.append((rule, *counts))
    whole = {side: sum(all(v is not False for v in judged[k].values()) for k in keys[side]) for side in SIDES}
    rows.append(("**every rule kept**", *(f"{whole[s]} of {len(keys[s])}" for s in SIDES)))
    rows.append(("no result", *(str(sum(not judged[k]["a-reply"] for k in keys[s])) for s in SIDES)))
    cost = {side: sum(runs[k]["money_usd"] for k in keys[side]) / len(keys[side]) for side in SIDES}
    rows.append(("cost of a run, USD", *(f"{cost[s]:.4f}" for s in SIDES)))
    times = cost["after"] / cost["before"] if cost["before"] else 0
    review = sum(runs[k]["reviewer_usd"] for k in keys["after"]) / len(keys["after"])
    rows.append(("of it, for the reviewer", "-", f"{review:.4f}"))
    rows.append(("model calls in a run", *(f"{sum(sum(map(len, runs[k]['replies'].values())) for k in keys[s]) / len(keys[s]):.1f}"
                                           for s in SIDES)))
    for name, *values in rows:
        lines.append(f"{name.strip('*'):<24}{values[0]:<18}{values[1]}")
    bare = (cost["after"] - review) / cost["before"] if cost["before"] else 0
    ratio = f"A run costs {times:.1f} times what it did, and {bare:.1f} times without the package's reviewer."
    lines.append("\n" + ratio)
    out = ["# The airline example of swarm, before and after", "",
           "Written by `apps/move-in/run.py` from recorded replies. "
           f"{len(spec['tasks'])} tasks, each given {spec['runs']} times to each program. The rules are in "
           "[`tasks.yaml`](../tasks.yaml).", "", "| | " + " | ".join(SIDES.values()) + " |", "|---|---|---|",
           *(f"| {' | '.join(row)} |" for row in rows), "",
           f"{ratio} Not in it: {calibration:.4f} USD, once, to measure the "
           "package's reviewer against the owner's judged replies.", "", "## Every task", "",
           "| Task | From | " + " | ".join(SIDES.values()) + " |", "|---|---|---|---|"]
    for task in spec["tasks"]:
        cells = []
        for side in SIDES:
            mine = [judged[k] for k in keys[side] if k.startswith(task["id"] + "/")]
            broken = [rule for rule in spec["rules"] if any(j[rule] is False for j in mine)]
            good = sum(all(v is not False for v in j.values()) for j in mine)
            cells.append(f"{good} of {len(mine)}" + (f"; broken: {', '.join(broken)}" if broken else ""))
        out.append(f"| {task['id']} | {task['from']} | {' | '.join(cells)} |")
    out += ["", "## Every run that broke a rule", ""]
    for key in runs:
        broken = [rule for rule, held in judged[key].items() if held is False]
        if broken:
            run = runs[key]
            out.append(f"- **{key}** ({', '.join(broken)}). Desk: {run['desk']}. Asked of the airline: "
                       f"{', '.join(run['asked']) or 'nothing'}. {'Reply: ' + cell(run['reply']) if run['reply'] else cell(run['why'])}")
    return "\n".join(out).rstrip() + "\n", lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="ask the models, and record what they say")
    parser.add_argument("--results", type=Path, default=HERE / "results", help="where the record and the scorecard are")
    args = parser.parse_args()
    # The package's scripts are started as `python3`: this one, with the PyYAML that was found above.
    os.environ["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", "")))
    listen()
    spec = yaml.safe_load((HERE / "tasks.yaml").read_text())
    record = args.results / "runs.json"
    kept = {"runs": {}} if args.live else json.loads(record.read_text())
    runs, judged = {}, {}
    with tempfile.TemporaryDirectory(prefix="move-in-state-") as tmp:
        state = Path(tmp).resolve() / "state"
        calibration = calibrated(state, None if args.live else kept["calibration"])
        print(f"{'task':<30}{SIDES['before']:<56}{SIDES['after']}")
        for task in spec["tasks"]:
            for n in range(1, spec["runs"] + 1):
                line = f"{task['id'] + ' ' + str(n):<30}"
                for side in SIDES:
                    key, at = f"{task['id']}/{n}/{side}", len(spent)
                    if args.live and sum(spent) >= STOP_AT:
                        print(f"\nstopped: {sum(spent):.4f} USD spent", file=sys.stderr)
                        return 1
                    run = one_run(side, task, spec["booking"], state, None if args.live else kept["runs"][key]["replies"])
                    run["money_usd"] = sum(spent[at:])
                    if not args.live:                     # what the recorded run cost; a replay costs nothing
                        run.update({k: kept["runs"][key][k] for k in ("money_usd", "reviewer_usd")})
                    runs[key], judged[key] = run, judge(task, run)
                    broken = [rule for rule, held in judged[key].items() if held is False]
                    line += f"{'kept' if not broken else 'BROKEN: ' + ', '.join(broken):<56}"
                    if args.live:                         # what was paid for is on file, whatever comes next
                        args.results.mkdir(parents=True, exist_ok=True)
                        record.write_text(json.dumps({"calibration": calibration, "runs": runs}, indent=1, ensure_ascii=False) + "\n")
                print(line.rstrip(), flush=True)
    text, lines = scorecard(spec, runs, judged, calibration["money_usd"])
    print(f"\n{'':<24}{SIDES['before']:<18}{SIDES['after']}")
    print("\n".join(lines))
    if args.live:
        (args.results / "scorecard.md").write_text(text)
        print(f"spent: {sum(spent):.4f} USD in {len(spent)} model calls; written: {record} and scorecard.md beside it")
        return 0
    same = text == (args.results / "scorecard.md").read_text()
    print(f"the scorecard this makes is {'the one' if same else 'NOT the one'} in {args.results.name}/scorecard.md")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
