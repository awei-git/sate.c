"""The bare coding agent: one Claude Code run on a copy of a state, with nothing around it.

    python3 bench/case1/bare_agent.py <inputs/state> --out <results>/bare-agent/<state> \
        --model claude-haiku-5-5 --max-usd 0.75

It costs money, and is never run by the tests. The agent gets the contract's rules and the shape of
an answer in its prompt, the state's folder to read (Read, Glob, Grep; no shell, no web tools),
one run and one budget. What it prints last is taken as its answer: `output.json` holds the JSON
object found there, or `{}` when there is none, and `run.json` what the run cost.

`--shell` is the other arm, the column `bare-agent-shell`: the same run with a shell and with
Write and Edit, as a coding agent ordinarily has. It can run `git merge-file` or write itself a
script, in its copy of the state. No web tools; but the operating system cannot let the model's
client reach the network and keep the shell from it, so every command the run gave is kept in
`commands.json`, to be read afterwards.

The run is held by the operating system where the machine can (src/hurm/sandbox.py): it writes
only to its copy and a scratch folder, and this repository, which holds the recorded answers,
is hidden from it, with whatever SATEC_SANDBOX_HIDE names. With a shell that list matters: hide
every other copy of this repository and whatever else on the machine is nobody's business.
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
SHELL = "Read,Glob,Grep,Bash,Write,Edit"
CANNOT = "You can read the folder; you cannot run anything."
CAN = ("You can read the folder and run commands in it: python3 and git are on the machine, and you may write "
       "files there. You have no web tools; work from the folder alone.")
PROMPT = """You are given one frozen state of a work queue, in the current folder: state.json (the tasks, the
pull requests, the issues a human has confirmed), diffs/<number>.diff (each pull request against its
merge base) and files/<commit>/<path> (the files those diffs touch, at main, at each merge base and at
each commit checks ran on). Say what should happen next to every task, with the facts each answer rests
on, and report every conflict. {hands}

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


def events(printed: str) -> list:
    """What a run printed as `stream-json`: one JSON object a line."""
    found = []
    for line in printed.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            found.append(value)
    return found


def calls(seen: list) -> list:
    """Every tool call of the run, in order: the tool, and the command where it is the shell's."""
    made = []
    for event in seen:
        content = (event.get("message") or {}).get("content") if event.get("type") == "assistant" else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                given = block.get("input") if isinstance(block.get("input"), dict) else {}
                made.append({"tool": block.get("name"), **({"command": given.get("command")} if "command" in given else {})})
    return made


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("state")
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--max-usd", type=float, default=0.75)
    parser.add_argument("--timeout", type=float, default=1200)
    parser.add_argument("--shell", action="store_true", help="give the agent a shell, Write and Edit")
    parser.add_argument("--in-place", action="store_true", help="work directly in the provided state directory")
    parser.add_argument("--name", help="state name in the answer (defaults to the directory name)")
    args = parser.parse_args()
    tools = SHELL if args.shell else TOOLS
    state, out = Path(args.state).resolve(), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="case1-bare-") as tmp, tempfile.TemporaryDirectory(prefix="case1-scratch-") as scratch:
        work = state if args.in_place else Path(tmp) / "state"
        if not args.in_place:
            shutil.copytree(state, work)
        prompt = PROMPT.format(contract=contract(), state=args.name or state.name, hands=CAN if args.shell else CANNOT)
        argv = ["claude", "-p", prompt, "--model", args.model, "--output-format", "stream-json", "--verbose",
                "--tools", tools, "--allowedTools", tools, "--permission-mode", "acceptEdits",
                "--setting-sources", "", "--strict-mcp-config", "--max-budget-usd", f"{args.max_usd:.2f}"]
        env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "USER") if k in os.environ}
        env.update(TMPDIR=scratch, CLAUDE_CODE_TMPDIR=scratch,      # the client's own files too: the machine's temp folder may be hidden
                   GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")   # git as on any machine: nobody's settings
        limits = sandbox.Limits(write=(work, Path(scratch), *sandbox.listed("SATEC_SANDBOX_WRITE")),
                                hide=(ROOT, *sandbox.credentials()), network=True)
        started = time.time()
        try:
            done = subprocess.run(sandbox.wrap(argv, limits), cwd=work, env=env, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=args.timeout)
            printed, problem = done.stdout, done.stderr.strip()[:500] if done.returncode else None
        except subprocess.TimeoutExpired:
            printed, problem = "", f"no end within {args.timeout:g} s"
        seconds = round(time.time() - started, 1)
    seen = events(printed)
    reply = next((e for e in reversed(seen) if e.get("type") == "result"), {})
    made = calls(seen)
    answer = last_object(str(reply.get("result", "")))
    (out / "output.json").write_text(json.dumps(answer or {}, indent=1) + "\n")
    run = {"seconds": seconds, "usd": float(reply.get("total_cost_usd") or 0.0), "human_minutes": 0,
           "hand_changed_lines": 0, "model": args.model, "max_usd": args.max_usd, "tools": tools,
           "turns": reply.get("num_turns"), "tool_calls": len(made), "held_by": sandbox.backend(),
           "answered": answer is not None,
           "network_mode": ("no web tools; the shell is not kept from the network, its commands are in commands.json"
                            if args.shell else "the model's own client only; no web tools, no shell"),
           "problem": problem}
    (out / "run.json").write_text(json.dumps(run, indent=1) + "\n")
    if args.shell:
        (out / "commands.json").write_text(json.dumps([c["command"] for c in made if "command" in c], indent=1) + "\n")
    (out / "reply.txt").write_text(str(reply.get("result", printed)))
    print(json.dumps(run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
