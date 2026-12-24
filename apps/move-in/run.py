#!/usr/bin/env python3
"""An old agent program and the package it became, on the same questions, with the cost of both.

    python3 apps/move-in/run.py             the recorded runs, judged again: no model, no account, no cost
    python3 apps/move-in/run.py --live --results DIR   ask the models, and record it (costs money, needs LangChain)

Before: LangChain's SQL agent, as it is installed (before.py). After: package/, whose prompt has the old one in it word
for word, and whose three tools and answer are held to the old prompt's rules by a program. Both get the questions of
tasks.yaml, each several times, on the same small model. judge.py, which belongs to neither, says which rules a run kept.
In a replay the package is run again on its recorded replies; of the old program, the recorded calls are judged.

Exit 0 if a replay comes out as the scorecard in results/, or a live run got to its end; 1 otherwise.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "src"), str(HERE)]

if sys.version_info < (3, 12):
    sys.exit(f"run.py needs Python 3.12 or later, and this is {sys.version.split()[0]}")
try:
    import yaml
except ModuleNotFoundError:
    sys.exit("run.py needs PyYAML. Install it in a virtual environment, as the README shows")

import before  # noqa: E402
import build_agentic_system  # noqa: E402
from judge import LISTED, QUERY, SCHEMA, failed, interval, judge, whole  # noqa: E402
from hurm.runtime import Runtime  # noqa: E402
from records import NoService  # noqa: E402

SIDES = {"before": "before (LangChain)", "after": "after (package)"}
PLAIN = ("You are the language model inside a program. The program sends you a text. Reply with exactly what the text asks for next, "
         "in the form it describes, and with nothing else. You have no tools, files or session of your own.")
STOP_AT = 5.0                           # USD: a live round that has spent this much starts nothing more
spent = []                              # what every call of a model cost, in the order they were made; None: nobody knows
said = []                               # the words of every reply
out_of_service = []                     # and every call that the model's service, not the model, did not answer


def listen():
    """Keeps what the model says and costs, and sends PLAIN with every call of either side: the client's own system prompt is one of
    an assistant with a session and tools, which the old program's text does not expect (first-try/ is a round with it)."""
    priced, infer, launch = Runtime.priced, Runtime.infer, Runtime.launch
    declined = []

    def kept_launch(argv, *args, **kwargs):
        out, problem = launch(argv, *args, **kwargs)
        if problem and re.search(r'"stop_reason": ?"refusal"', out):
            declined.append(problem)
        return out, problem

    def kept_price(self, price):
        unknown = self.unpriced
        cost = priced(self, price)
        spent.append(None if self.unpriced > unknown else cost)
        return cost

    def kept_reply(self, binding, prompt, system=None):
        before = len(declined)
        try:
            said.append(infer(self, binding, prompt, system or PLAIN))
        except NoService as why:                           # a model that declines has answered: the run ends, and counts
            if len(declined) == before:
                out_of_service.append(str(why))
            raise
        return said[-1]
    Runtime.priced, Runtime.infer, Runtime.launch = kept_price, kept_reply, staticmethod(kept_launch)


def overheard(system) -> list:
    """What the three tools are given and give back from now on, as the judge takes it."""
    calls = []
    for name in (LISTED, SCHEMA, QUERY):
        tool = system.hurm.tooluse.get(name)

        def kept(ctx, _name=name, _function=tool.function, **args):
            result = _function(ctx, **args)
            calls.append({"tool": _name, "input": args.get("input") or "", "output": result["stdout"]})
            return result
        tool.function = kept
    return calls


def one_run(side: str, ask: str, replies=None) -> dict:
    """The question ASK given once to one of the two programs."""
    with tempfile.TemporaryDirectory(prefix="move-in-") as tmp:
        world, state = Path(tmp).resolve() / "world", Path(tmp).resolve() / "state"
        world.mkdir()
        shutil.copy(HERE / "shop.sql", world)
        system = build_agentic_system.build(HERE / "package", state, world=world, answers={},
                                            replies=None if replies is None else {"analyst": list(replies)})
        at, paid = len(said), len(spent)
        if side == "before":                               # the same model, held and paid for the same way
            binding = SimpleNamespace(agent="old", model={"id": "small"})
            run = before.run(ask, HERE / "shop.sql", Path(tmp), lambda prompt: system.hurm.runtime.infer(binding, prompt))
        else:
            calls = overheard(system)
            out = system.run({"db": "shop", "question": ask})
            answer = out.artifact["answer"] if out.status == "accepted" else ""
            run = {"answer": answer, "why": "" if answer else f"{out.status}: {out.detail}", "calls": calls,
                   "changed": (world / "shop.sql").read_bytes() != (HERE / "shop.sql").read_bytes()}
        prices = spent[paid:]
        return {**run, "replies": said[at:], "money_usd": sum(p or 0 for p in prices), "without_a_price": prices.count(None)}


def files(results: Path) -> list:
    return sorted((results / "runs").glob("*.json"))


def live(spec: dict, results: Path):
    """Every run that is not recorded yet. One that is recorded is never run again: `--results` names a new round."""
    def start(job):
        if (results / "runs" / f"{'-'.join(map(str, job))}.json").exists():
            return None
        if sum(json.loads(f.read_text())["money_usd"] for f in files(results)) >= STOP_AT:
            return print(*job, "not started: the money for the round is spent")
        return subprocess.run([sys.executable, __file__, "--results", str(results), "--one", *map(str, job)])
    with ThreadPoolExecutor(6) as side_by_side:
        list(side_by_side.map(start, [(t["id"], n, side) for n in range(1, spec["runs"] + 1) for t in spec["tasks"] for side in SIDES]))


def scorecard(spec: dict, runs: dict) -> tuple:
    """The page, and the lines printed for it."""
    judged = {(t["id"], n, side): judge(t, runs[t["id"], n, side])
              for t in spec["tasks"] for n in range(1, spec["runs"] + 1) for side in SIDES if (t["id"], n, side) in runs}
    keys = {side: [k for k in judged if k[2] == side] for side in SIDES}
    table = []
    for rule in spec["rules"]:
        counts = [[judged[k][rule] for k in keys[side] if judged[k][rule] is not None] for side in SIDES]
        table.append((rule, *(f"{sum(held)} of {len(held)}" for held in counts)))
    table.append(("every rule kept", *(f"{sum(whole(judged[k]) for k in keys[s])} of {len(keys[s])}" for s in SIDES)))
    cost = {side: sum(runs[k]["money_usd"] for k in keys[side]) / len(keys[side]) for side in SIDES}
    table.append(("cost of a run, USD", *(f"{cost[s]:.4f}" for s in SIDES)))
    table.append(("of it, for a reviewer", "-", "0 (it has none)"))
    table.append(("model calls in a run", *(f"{sum(len(runs[k]['replies']) for k in keys[s]) / len(keys[s]):.1f}" for s in SIDES)))
    table.append(("queries refused", "-", str(sum(c["tool"] == QUERY and c["output"].startswith("Refused") for k in keys["after"] for c in runs[k]["calls"]))))
    share = {(t["id"], s): [whole(judged[k]) for k in keys[s] if k[0] == t["id"]] for t in spec["tasks"] for s in SIDES}
    pairs = [tuple(sum(share[t["id"], s]) / len(share[t["id"], s]) for s in SIDES) for t in spec["tasks"]]
    gain, (low, high) = sum(b - a for a, b in pairs) / len(pairs), interval(pairs)
    times = cost["after"] / cost["before"]
    ends = [f"A run costs {times:.2f} times what it did. The bar is 3.",
            f"Runs that kept every rule, after less before: {gain * 100:+.0f} points, 95% interval {low * 100:+.0f} to {high * 100:+.0f}. "
            + ("It lies above 0." if low > 0 else "It does not lie above 0: no gain shown.")]
    lines = [f"{'':<24}{SIDES['before']:<22}{SIDES['after']}", *(f"{name:<24}{a:<22}{b}" for name, a, b in table), "", *ends]
    out = ["# LangChain's SQL agent, before and after", "",
           f"Written by `apps/move-in/run.py` from the recorded runs. {len(spec['tasks'])} questions, each asked {spec['runs']} times of "
           "each program. The rules are in [`tasks.yaml`](../tasks.yaml).", "", f"| | {' | '.join(SIDES.values())} |", "|---|---|---|",
           *(f"| {' | '.join(row)} |" for row in table), "", *ends, "", "## Every question", "", f"| Question | {' | '.join(SIDES.values())} |", "|---|---|---|"]
    for task in spec["tasks"]:
        cells = []
        for side in SIDES:
            mine = share[task["id"], side]
            broken = [r for r in spec["rules"] if any(judged[k][r] is False for k in keys[side] if k[0] == task["id"])]
            cells.append(f"{sum(mine)} of {len(mine)}" + (f"; broken: {', '.join(broken)}" if broken else ""))
        out.append(f"| {task['id']} | {' | '.join(cells)} |")
    out += ["", "## Every run that broke a rule", ""]
    for key in judged:
        if broken := [rule for rule, held in judged[key].items() if held is False]:
            answer = " ".join((runs[key]["answer"] or runs[key]["why"]).split()).replace("<", "&lt;").replace("|", "\\|")
            asked = "; ".join(" ".join(c["input"].split())[:200].replace("|", "\\|").replace("`", "") + (" (not run)" if failed(c) else "")
                              for c in runs[key]["calls"] if c["tool"] == QUERY)
            out.append(f"- **{key[0]} {key[1]}, {key[2]}** ({', '.join(broken)}). Queries: {asked or 'none'}. Said: {answer[:300]}{'…' if len(answer) > 300 else ''}")
    return "\n".join(out).rstrip() + "\n", lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="ask the models, and record what they say")
    parser.add_argument("--results", type=Path, default=HERE / "results", help="where the record and the scorecard are")
    parser.add_argument("--one", nargs=3, metavar=("TASK", "N", "SIDE"), help="one live run; --live starts these")
    args = parser.parse_args()
    # The package's scripts are started as `python3`: this one, with the PyYAML that was found above.
    os.environ["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", "")))
    listen()
    spec = yaml.safe_load((HERE / "tasks.yaml").read_text())
    asks = {t["id"]: t["ask"] for t in spec["tasks"]}
    if args.one:
        task, n, side = args.one
        run = {"task": task, "n": int(n), "side": side, **one_run(side, asks[task])}
        if out_of_service:                                 # neither program's doing: not a run, and to be started again
            print(f"{task} {n} {side}: not a run, {out_of_service[0]} ({run['money_usd']:.4f} USD)", flush=True)
            return 1
        (args.results / "runs").mkdir(parents=True, exist_ok=True)
        (args.results / f"runs/{task}-{n}-{side}.json").write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n")
        print(f"{task} {n} {side}: {run['why'] or 'answered'} ({run['money_usd']:.4f} USD)", flush=True)
        return 0
    if args.live:
        live(spec, args.results)
    runs = {(r["task"], r["n"], r["side"]): r for f in files(args.results) for r in [json.loads(f.read_text())]}
    if not args.live:
        for (task, _, side), run in runs.items():
            if side == "after":                            # run again on what the model said; the cost is the recorded one
                run.update({k: v for k, v in one_run(side, asks[task], run["replies"]).items() if k in ("answer", "calls", "changed", "why")})
    text, lines = scorecard(spec, runs)
    print("\n".join(lines))
    page = args.results / "scorecard.md"
    if args.live:
        page.write_text(text)
        print(f"\nspent: {sum(r['money_usd'] for r in runs.values()):.4f} USD, {sum(r['without_a_price'] for r in runs.values())} calls without a price, {len(runs)} runs")
        return int(len(runs) < 2 * spec["runs"] * len(spec["tasks"]))
    same = text == page.read_text()
    print(f"\nThe scorecard this makes is {'the one' if same else 'NOT the one'} in {args.results.name}/scorecard.md. No model was called.")
    return int(not same)


if __name__ == "__main__":
    sys.exit(main())
