#!/usr/bin/env python3
"""The desk of the first case, told who builds for it.

    python3 bench/case1/wire.py <folder> [--money <hard cap in USD>] [--evolver]

projects/queue-desk is the desk as first built: it has no tool that merges files and nobody to
ask for one, and a run of it that is blocked stays blocked. That is the column `satec-v0` of the
scoreboard, and it stays as it is. This script makes the other thing, in a folder of its own:
a copy of the desk and of projects/tool-builder beside it, with four lines of the desk's package
changed. The tool builder becomes its child system, a delegate tool reaches it, the desk's
errors go to that tool, and the budget gets a line for the delegation. With `--evolver`, a
change the engine rejects for bringing no tool sends the same error on to a prompt Evolver.

A run of the copy that is blocked for want of a tool is then handed to the builder, and what the
builder writes is fenced, bound, tried on the task that failed, sealed and put to a human
(src/sate/tree.py). On a model that costs: the builder's run, and the desk run again on every
case, twice. The package's own cap on money stays unless `--money` gives another.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

TUNER = """role: evolver
recreate:
  model: strong
  config_version: "1"
  seed: 11
  temperature: 0
  requires: [target]
  reads: [prompts]
  writes: [prompts, log]
  tools: [prompt.read]
act:
  kind: model
  max_steps: 3
  prompt: |
    Propose a change to the desk's prompt that fixes the error below.
    Read its current prompt with prompt.read, name "desk". Keep its placeholders.
    If a prompt change cannot fix the error, explain why in a blocker.

    Error and task: {payload}
    Available tools: {tools}
    Observations: {observations}

    Reply with one JSON object of one of these forms:
    {"call": {"tool": "prompt.read", "args": {"name": "desk"}}}
    {"artifact": {"source": "prompts", "name": "desk", "text": "<full prompt>", "reason": "<why this fixes the error>"}}
    {"blocker": "<why a prompt change cannot fix the error>"}

    If the error is from a run without a regression case, include "case" in the artifact.
    Give it an id, the failing payload and world, and an expect field with the required status.
evaluate:
  max_attempts: 1
  criteria: []
improve: {n: 1}
"""


def wire(folder, money=None, *, evolver=False) -> Path:
    """Copy the two packages into FOLDER and wire the desk to the builder. Returns the desk."""
    folder = Path(folder)
    for name in ("queue-desk", "tool-builder"):
        shutil.copytree(ROOT / "projects" / name, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
    desk = folder / "queue-desk"

    def change(name, old, new):
        text = (desk / name).read_text()
        if text.count(old) != 1:
            raise SystemExit(f"{name}: expected one {old!r}, found {text.count(old)}; the desk's package has moved on")
        (desk / name).write_text(text.replace(old, new))
    change("system.yaml", "systems: {}", "systems: {toolsmith: ../tool-builder}")
    (desk / "tooluse.yaml").write_text(
        (desk / "tooluse.yaml").read_text().rstrip("\n") +
        "\n  # The tool builder, a child system: Improve hands it an error and a copy of this package.\n"
        "  - {name: ask.toolsmith, kind: delegate, system: toolsmith, timeout_s: 1200}\n")
    change("agents/desk.yaml", "files.same, answer.reads-back]", "files.same, answer.reads-back, ask.toolsmith]")
    change("agents/desk.yaml", "improve: {n: 1}", "improve: {n: 2, by: ask.toolsmith}")
    if evolver:
        (desk / "agents" / "tuner.yaml").write_text(TUNER)
        with (desk / "tooluse.yaml").open("a") as tools:
            tools.write("  - {name: prompt.read, kind: memory_read, source: prompts, timeout_s: 5}\n"
                        "  - {name: ask.tuner, kind: delegate, agent: tuner, timeout_s: 900}\n")
        change("agents/desk.yaml", "ask.toolsmith]", "ask.toolsmith, ask.tuner]")
        change("agents/desk.yaml", "improve: {n: 2, by: ask.toolsmith}",
               "improve: {n: 2, by: ask.toolsmith, then: ask.tuner}")
    change("runtime.yaml", "regression: {select: 10}",
           "  - {dimension: delegations, warning: 2, hard_cap: 3}\nregression: {select: 10}")
    if money is not None:
        change("runtime.yaml", "{dimension: money_usd, warning: 1.0, hard_cap: 2.0}",
               f"{{dimension: money_usd, warning: {money * 0.8:g}, hard_cap: {money:g}}}")
    return desk


def main(argv) -> int:
    money = None
    if "--money" in argv:
        at = argv.index("--money")
        try:
            money = float(argv[at + 1])
        except (IndexError, ValueError):
            print(__doc__.strip(), file=sys.stderr)
            return 2
        argv = argv[:at] + argv[at + 2:]
    evolver = "--evolver" in argv
    if evolver:
        at = argv.index("--evolver")
        argv = argv[:at] + argv[at + 1:]
    if len(argv) != 1 or Path(argv[0]).exists():
        print(__doc__.strip() + "\n\nThe folder must not exist yet.", file=sys.stderr)
        return 2
    print(wire(argv[0], money, evolver=evolver))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
