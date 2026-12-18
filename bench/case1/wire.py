#!/usr/bin/env python3
"""The desk of the first case, told who builds for it.

    python3 bench/case1/wire.py <folder> [--builder-model weak|strong]
        [--money USD] [--model-calls N] [--tool-calls N]

projects/queue-desk is the desk as first built: it has no tool that merges files and nobody to
ask for one, and a run of it that is blocked stays blocked. That is the column `satec-v0` of the
scoreboard, and it stays as it is. This script makes the other thing, in a folder of its own:
a copy of the desk and of projects/tool-builder beside it, with four lines of the desk's package
changed. The tool builder becomes its child system, a delegate tool reaches it, the desk's
errors go to that tool, and the budget gets a line for the delegation.

A run of the copy that is blocked for want of a tool is then handed to the builder, and what the
builder writes is fenced, bound, tried on the task that failed, sealed and put to a human
(src/sate/tree.py). The same caps apply to an ordinary run and to a repair with `--fix`.
Allow enough for the builder and the dozen or more desk runs a repair can need.
Omitted options keep the package defaults.
"""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def wire(folder, money=None, *, builder_model=None, model_calls=None, tool_calls=None) -> Path:
    """Copy the two packages into FOLDER and wire the desk to the builder. Returns the desk."""
    folder = Path(folder)
    for name in ("queue-desk", "tool-builder"):
        shutil.copytree(ROOT / "projects" / name, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
    desk = folder / "queue-desk"

    def change(name, old, new, package=desk):
        text = (package / name).read_text()
        if text.count(old) != 1:
            raise SystemExit(f"{package.name}/{name}: expected one {old!r}, found {text.count(old)}")
        (package / name).write_text(text.replace(old, new))
    change("system.yaml", "systems: {}", "systems: {toolsmith: ../tool-builder}")
    (desk / "tooluse.yaml").write_text(
        (desk / "tooluse.yaml").read_text().rstrip("\n") +
        "\n  # The tool builder, a child system: Improve hands it an error and a copy of this package.\n"
        "  - {name: ask.toolsmith, kind: delegate, system: toolsmith, timeout_s: 1200}\n")
    change("agents/desk.yaml", "files.same, answer.reads-back]", "files.same, answer.reads-back, ask.toolsmith]")
    change("agents/desk.yaml", "improve: {n: 1}", "improve: {n: 2, by: ask.toolsmith}")
    change("runtime.yaml", "regression: {select: 10}",
           "  - {dimension: delegations, warning: 2, hard_cap: 3}\nregression: {select: 10}")
    if money is not None:
        change("runtime.yaml", "{dimension: money_usd, warning: 1.0, hard_cap: 2.0}",
               f"{{dimension: money_usd, warning: {money * 0.8:g}, hard_cap: {money:g}}}")
    for dimension, cap in (("model_calls", model_calls), ("tool_calls", tool_calls)):
        if cap is not None:
            change("runtime.yaml", f"{{dimension: {dimension}, warning: 60, hard_cap: 90}}",
                   f"{{dimension: {dimension}, warning: {cap * 4 // 5}, hard_cap: {cap}}}")
    if builder_model is not None:
        change("agents/builder.yaml", "\n  model: weak ", f"\n  model: {builder_model} ",
               package=folder / "tool-builder")
    return desk


def main(argv) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--money", type=float)
    parser.add_argument("--builder-model", choices=("weak", "strong"))
    parser.add_argument("--model-calls", type=int)
    parser.add_argument("--tool-calls", type=int)
    args = parser.parse_args(argv)
    if args.folder.exists():
        parser.error("the folder must not exist yet")
    if any(cap is not None and cap < 0 for cap in (args.model_calls, args.tool_calls)):
        parser.error("call caps must be non-negative")
    print(wire(**vars(args)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
