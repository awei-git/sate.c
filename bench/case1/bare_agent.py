"""The bare coding agent: one Claude Code run on a copy of a state, with nothing around it.

    python3 bench/case1/bare_agent.py <inputs/state> --out <results>/bare-agent/<state> \
        --model claude-haiku-5-5 --max-usd 0.75

It costs money, and is never run by the tests. The agent gets the contract's rules and the shape of
an answer in its prompt, the state's folder to read (Read, Glob, Grep; no shell, no web tools),
one run and one budget. What it prints last is taken as its answer: `output.json` holds the JSON
object found there, or `{}` when there is none, and `run.json` what the run cost.

The run is held by the operating system where the machine can (src/hurm/sandbox.py): it writes
only to its copy and a scratch folder, and this repository, which holds the recorded answers,
is hidden from it.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "src"))
from hurm import sandbox  # noqa: E402

TOOLS = "Read,Glob,Grep"
PROMPT = """You are given one frozen state of a work queue, in the current folder: state.json (the tasks, the
pull requests, the issues a human has confirmed), diffs/<number>.diff (each pull request against its
merge base) and files/<commit>/<path> (the files those diffs touch, at main, at each merge base and at
each commit checks ran on). Say what should happen next to every task, with the facts each answer rests
on, and report every conflict. You can read the folder; you cannot run anything.

{contract}

Reply with the one JSON object described under "An output", for the state named "{state}", and nothing
after it.
"""


def contract() -> str:
    text = (HERE / "README.md").read_text()
    return text[text.index("## The rules"):text.index("## The judge")]


def last_object(text: str):
    """The last JSON object in TEXT whose `advice` is a list (an entry of that list has an
    `advice` of its own, which is a word), or None."""
    decoder, found = json.JSONDecoder(), None
    for i, ch in enumerate(text):
        if ch == "{":
            try:
                value, _ = decoder.raw_decode(text[i:])
            except ValueError:
                continue
            if isinstance(value, dict) and isinstance(value.get("advice"), list):
                found = value
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("state")
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--max-usd", type=float, default=0.75)
    parser.add_argument("--timeout", type=float, default=1200)
    args = parser.parse_args()
    state, out = Path(args.state).resolve(), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="case1-bare-") as tmp, tempfile.TemporaryDirectory(prefix="case1-scratch-") as scratch:
        copy = Path(tmp) / "state"
        shutil.copytree(state, copy)
        argv = ["claude", "-p", PROMPT.format(contract=contract(), state=state.name), "--model", args.model,
                "--output-format", "json", "--tools", TOOLS, "--permission-mode", "acceptEdits",
                "--setting-sources", "", "--strict-mcp-config", "--max-budget-usd", f"{args.max_usd:.2f}"]
        env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "USER") if k in os.environ}
        env["TMPDIR"] = scratch
        limits = sandbox.Limits(write=(copy, Path(scratch), *sandbox.listed("SATEC_SANDBOX_WRITE")),
                                hide=(ROOT, *sandbox.credentials()), network=True)
        started = time.time()
        try:
            done = subprocess.run(sandbox.wrap(argv, limits), cwd=copy, env=env, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=args.timeout)
            printed, problem = done.stdout, done.stderr.strip()[:500] if done.returncode else None
        except subprocess.TimeoutExpired:
            printed, problem = "", f"no end within {args.timeout:g} s"
        seconds = round(time.time() - started, 1)
    try:
        reply = json.loads(printed)
    except ValueError:
        reply = {}
    answer = last_object(str(reply.get("result", "")))
    (out / "output.json").write_text(json.dumps(answer or {}, indent=1) + "\n")
    run = {"seconds": seconds, "usd": float(reply.get("total_cost_usd") or 0.0), "human_minutes": 0,
           "hand_changed_lines": 0, "model": args.model, "max_usd": args.max_usd, "tools": TOOLS,
           "turns": reply.get("num_turns"), "held_by": sandbox.backend(), "answered": answer is not None,
           "network_mode": "the model's own client only; no web tools, no shell", "problem": problem}
    (out / "run.json").write_text(json.dumps(run, indent=1) + "\n")
    (out / "reply.txt").write_text(str(reply.get("result", printed)))
    print(json.dumps(run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
