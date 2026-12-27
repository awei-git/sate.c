#!/usr/bin/env python3
"""The conversion beside upstream, on runs nobody wrote by hand.

    python apps/swarm/differential.py --upstream DIR [--runs 2000] [--seed 1]

DIR is a checkout of openai/swarm at 6af0b4c. Each run is drawn from a seed: some Agents, some
functions that answer, set or change the context, hand over or raise, a script for the model, and
the options of `run`. The same seeds go through both packages, each in a process of its own, and
everything an outside observer can see is compared: every request to the model, every call of a
function and the thread it was on, every event of a stream, the messages whole, the Agent, the context,
and the exception.

This is evidence beside the gates, not one of them. Exit 0: no run differs.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import random
import subprocess
import sys
import threading
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHILD = f"import sys; sys.path[:0] = [sys.argv.pop(1)]; import runpy; runpy.run_path({__file__!r}, run_name='__main__')"
GOLDEN = HERE.parents[1] / "tests" / "golden" / "swarm"


def one(seed: int) -> dict:
    """What one drawn run shows, on the package `swarm` this process has."""
    import golden
    from swarm import Agent
    from swarm.types import Result
    r, seen = random.Random(seed), []
    caller = threading.get_ident()
    size = r.randint(1, 4)
    agents = [Agent(name=r.choice(["desk", "desk", "Flight cancel", "../x", "", "b"]), model=f"m{n}") for n in range(size)]

    def note(what, *more):
        seen.append(["call", what, threading.get_ident() == caller, copy.deepcopy(list(more))])

    def look(q, context_variables):
        """Looks something up."""
        note("look", q, dict(context_variables))
        return f"found {q}"

    def change(key, context_variables):
        note("change", key)
        context_variables[key] = context_variables.get(key, 0) + 1
        return "changed"

    def tell(key):
        note("tell", key)
        return Result(value="told", context_variables={key: "told", "n": len(seen)})

    def nothing():
        note("nothing")

    def boom():
        note("boom")
        raise r_error("boom")

    def hop(to: int):
        note("hop", to)
        return agents[to % size]

    def hop_and_tell(to: int, context_variables):
        note("hop_and_tell", to)
        return Result(value=f"to {to}", agent=agents[to % size], context_variables={"to": to})
    r_error = r.choice([KeyError, ValueError, RuntimeError])
    functions = [look, change, tell, nothing, boom, hop, hop_and_tell]

    for n, agent in enumerate(agents):
        agent.functions = r.sample(functions, r.randint(0, len(functions)))
        agent.parallel_tool_calls = r.random() < 0.5
        agent.tool_choice = r.choice([None, "auto"])
        if r.random() < 0.4:
            agent.instructions = lambda context_variables, n=n: f"{n}: {context_variables['user']} {sorted(map(str, context_variables))}"

    def call(n):
        name = r.choice([f.__name__ for f in functions if f is not boom] + (["boom", "nobody_has_it"] if r.random() < 0.3 else []))
        arguments = {"look": {"q": "x"}, "change": {"key": r.choice("ab")}, "tell": {"key": r.choice("ab")}, "hop": {"to": r.randint(0, 3)},
                     "hop_and_tell": {"to": r.randint(0, 3)}}.get(name, {})
        text = json.dumps(arguments) if r.random() < 0.95 else r.choice(["{", "[]", '{"no": 1}', "3"])
        return f"c{n}", name, text

    streamed, script = r.random() < 0.5, []
    for turn in range(r.randint(1, 6)):
        calls = [call(10 * turn + n) for n in range(r.choice([0, 1, 1, 2, 3]))]
        if streamed:
            script.append(golden.stream([r.choice(["he", "llo", ""]) for _ in range(r.randint(0, 3))], calls))
        else:
            script.append(golden.reply(r.choice(["", "said"]), calls))
    client = golden.ScriptedClient(script)
    options = {"stream": streamed, "execute_tools": r.random() < 0.9}
    if r.random() < 0.4:
        options["max_turns"] = r.randint(0, 6)
    if r.random() < 0.2:
        options["model_override"] = "other"
    messages = [{"role": "user", "content": str(n)} for n in range(r.randint(0, 3))]
    context = r.choice([{}, {"user": "ann"}, {"a": 1, "deep": {"b": [1, 2]}}])
    given, start = copy.deepcopy((messages, context)), r.choice(agents) if r.random() < 0.97 else None
    stop_after = r.randint(1, 12) if streamed and r.random() < 0.2 else None

    def shown(response):
        at = next((n for n, a in enumerate(agents) if a is response.agent), None)
        return {"messages": response.messages, "agent": at, "context": response.context_variables}
    try:
        from swarm import Swarm
        back = Swarm(client).run(start, messages, context, **options)
        if streamed:
            for n, event in enumerate(back):
                seen.append(["event", shown(event["response"]) if "response" in event else copy.deepcopy(event)])
                if n == stop_after:
                    back.close()
                    break
        else:
            seen.append(["response", shown(back)])
    except Exception as failure:
        seen.append(["raised", type(failure).__name__, str(failure)])
    seen.append(["left", threading.active_count(), given == (messages, context)])
    return {"seen": seen, "requests": client.requests}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--upstream", metavar="DIR")
    parser.add_argument("--runs", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--child", metavar="DIR", help=argparse.SUPPRESS)
    args = parser.parse_args()
    seeds = range(args.seed, args.seed + args.runs)
    if args.child:
        import swarm
        if Path(swarm.__file__).resolve().parents[1] != Path(args.child):
            sys.exit(f"the package under test is {swarm.__file__}, not the one in {args.child}")
        for seed in seeds:
            print(json.dumps(one(seed), sort_keys=True, default=str))
        return 0
    if not args.upstream:
        parser.error("--upstream DIR: a checkout of openai/swarm at 6af0b4c")
    shown = []
    for package in (Path(args.upstream).resolve(), HERE):
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(package), str(GOLDEN)]), "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("SWARM_IMPL", None)
        done = subprocess.run([sys.executable, "-c", CHILD, str(package), "--child", str(package), "--runs", str(args.runs), "--seed", str(args.seed)], env=env,
                              capture_output=True, text=True)
        if done.returncode:
            print(done.stderr)
            return 2
        shown.append([json.loads(line) for line in done.stdout.splitlines()])
    differ = [seed for seed, a, b in zip(seeds, *shown, strict=True) if a != b]
    kinds = Counter(kind for run in shown[0] for kind in {e[0] for e in run["seen"]})
    hops = sum(1 for run in shown[0] if any(e[0] == "call" and e[1].startswith("hop") for e in run["seen"]))
    print(f"{args.runs} runs from seed {args.seed}: {kinds['event']} streamed, {hops} with a handoff, {kinds['raised']} that raised")
    print(f"differ: {len(differ)}{' ' + str(differ[:20]) if differ else ''}")
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
