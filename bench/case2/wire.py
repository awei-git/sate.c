"""Copy and connect the two case 2 packages."""

import argparse
from decimal import Decimal
import math
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def wire(folder, *, builder_model=None, money=None, model_calls=None, tool_calls=None):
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
    return desk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--builder-model", choices=("weak", "strong"))
    for flag, kind in (("--money", float), ("--model-calls", int), ("--tool-calls", int)):
        parser.add_argument(flag, type=kind)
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
