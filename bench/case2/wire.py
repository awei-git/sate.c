"""Copy and connect the two case 2 packages."""

import argparse
from decimal import Decimal
import math
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


# What the builder is told beforehand, taken away a piece at a time (--less N, each level on top of the last):
# 1 how the desk is to read the tool's answer; 2 that the desk sees every failing exit as 1;
# 3 the three numbered steps and the file to write; 4 the pattern for the path. The contract stays.
STEP_3 = """    3. In the file of the agent named by error.json under agents/, add `file.sha256`
       to `recreate.tools` and update the prompt. Tell the desk to call the tool with
       each manifest entry's relative path, files/<name>. Parse the JSON in stdout.
       A matching path, byte count and digest means ok. Different content means changed,
       with the returned digest. {"error": "missing", "what": "<path>"} means missing.
       Use unverified for a present file only if the tool cannot provide a usable result.
       The desk sees all nonzero script exits as exit: 1, so it must use the JSON in
       stdout and must not distinguish process exit codes. Change only the prompt and
       recreate.tools. Leave the criteria, role, reads, writes and other tools as they are.
"""
STEP_3_LESS = {
    1: """    3. In the file of the agent named by error.json under agents/, add `file.sha256`
       to `recreate.tools` and update the prompt so that the agent uses the tool.
       The desk sees all nonzero script exits as exit: 1, so it must use the JSON in
       stdout and must not distinguish process exit codes. Change only the prompt and
       recreate.tools. Leave the criteria, role, reads, writes and other tools as they are.
""",
    2: """    3. In the file of the agent named by error.json under agents/, add `file.sha256`
       to `recreate.tools` and update the prompt so that the agent uses the tool.
       Change only the prompt and recreate.tools. Leave the criteria, role, reads,
       writes and other tools as they are.
""",
}
STEPS = ("    Build the tool below for that package. Three things, and nothing else:\n", "    The contract:\n")
STEPS_LESS = """    Build the tool of the contract below for that package, and make the agent named by
    error.json use it. Change nothing that this does not need.

"""
PATTERN = """    In tooluse.yaml use the path pattern "^files/(?!.*[.][.])[A-Za-z0-9_./-]+$" or a narrower
    pattern of the same form.

"""


def less(text, level):
    """The builder's prompt with `level` pieces of what it is told beforehand taken away."""
    if level not in (0, 1, 2, 3, 4):
        raise ValueError("--less takes 0, 1, 2, 3 or 4")
    if text.count(STEP_3) != 1 or any(text.count(mark) != 1 for mark in STEPS):
        raise ValueError("builder.yaml: the prompt is not the one --less was written for")
    if level in STEP_3_LESS:
        return text.replace(STEP_3, STEP_3_LESS[level])
    if level in (3, 4):
        start, end = (text.index(mark) for mark in STEPS)
        return text[:start] + STEPS_LESS + (PATTERN if level == 3 else "") + text[end:]
    return text


def wire(folder, *, builder_model=None, money=None, model_calls=None, tool_calls=None, less_told=0):
    folder = Path(folder)
    folder.mkdir(parents=True)
    desk, builder = (folder / name for name in ("manifest-desk", "digest-tool-builder"))
    for package in (desk, builder):
        shutil.copytree(ROOT / "projects" / package.name, package, ignore=shutil.ignore_patterns("__pycache__"))

    def change(path, old, new):
        lines = path.read_text().splitlines()
        if lines.count(old) != 1:
            raise ValueError(f"{path.name}: expected exactly one line {old!r}")
        lines[lines.index(old)] = new
        path.write_text("\n".join(lines) + "\n")

    change(desk / "system.yaml", "systems: {}", "systems: {toolsmith: ../digest-tool-builder}")
    change(desk / "tooluse.yaml", "tools:",
           "tools:\n  - {name: ask.toolsmith, kind: delegate, system: toolsmith, timeout_s: 1200}")
    change(desk / "agents/desk.yaml", "  tools: [state.list, state.read, state.search, answer.form]",
           "  tools: [state.list, state.read, state.search, answer.form, ask.toolsmith]")
    change(desk / "agents/desk.yaml", "improve: {n: 1}", "improve: {n: 2, by: ask.toolsmith}")
    runtime = desk / "runtime.yaml"
    change(runtime, "regression: {select: 10}",
           "  - {dimension: delegations, warning: 2, hard_cap: 3}\nregression: {select: 10}")
    for dim, cap, old in (
        ("money_usd", money, "warning: 0.4, hard_cap: 0.5"),
        ("model_calls", model_calls, "warning: 30, hard_cap: 40"),
        ("tool_calls", tool_calls, "warning: 30, hard_cap: 40"),
    ):
        if cap is not None:
            warning = cap * 4 // 5 if dim != "money_usd" else format(Decimal(str(cap)) * Decimal("0.8"), "f")
            cap = format(Decimal(str(cap)), "f") if dim == "money_usd" else cap
            change(runtime, f"  - {{dimension: {dim}, {old}}}",
                   f"  - {{dimension: {dim}, warning: {warning}, hard_cap: {cap}}}")
    if builder_model is not None:
        comment = "                        # strong: the one line that changes the model"
        change(builder / "agents/builder.yaml", "  model: weak" + comment, f"  model: {builder_model}" + comment)
    prompt = builder / "agents/builder.yaml"
    prompt.write_text(less(prompt.read_text(), less_told))
    return desk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--builder-model", choices=("weak", "strong"))
    for flag, kind in (("--money", float), ("--model-calls", int), ("--tool-calls", int)):
        parser.add_argument(flag, type=kind)
    parser.add_argument("--less", dest="less_told", type=int, default=0, choices=(0, 1, 2, 3, 4),
                        help="take this many pieces of what the builder is told beforehand out of its prompt")
    args = parser.parse_args()
    caps = (args.money, args.model_calls, args.tool_calls)
    if any(cap is not None and cap < 0 for cap in caps) or (args.money is not None and not math.isfinite(args.money)):
        parser.error("caps must be finite and non-negative")
    try:
        print(wire(**vars(args)))
    except (OSError, ValueError) as error:
        parser.exit(2, f"wire.py: {error}\n")


if __name__ == "__main__":
    main()
