"""Build every project package in projects/ and run its regression cases.

    python tools/check_projects.py

A package is any folder under projects/ that holds a package.json, at any depth, so a child
system kept inside its parent is checked on its own too. Each is built with the smallest of the
three build files that takes it, and its cases run on their recorded replies: no model, no
network. Exits 1 if a package does not build or a case fails.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import build_agent  # noqa: E402
import build_agentic_system  # noqa: E402
import build_multi_agents  # noqa: E402
from hurm.runtime import mismatches  # noqa: E402
from records import Stop  # noqa: E402


def build_file(package: dict):
    """The smallest build file that takes this package."""
    if package.get("systems"):
        return build_agentic_system
    return build_agent if len(package.get("agents", [])) == 1 else build_multi_agents


def main() -> int:
    failed = 0
    for path in sorted((ROOT / "projects").rglob("package.json")):
        folder, package = path.parent, json.loads(path.read_text())
        builder = build_file(package)
        name = f"{folder.relative_to(ROOT).as_posix()} ({builder.__name__}.py)"
        try:
            results = builder.build(folder).regress()
        except Stop as stop:
            print(f"FAIL {name}: {stop}")
            failed += 1
            continue
        bad = [r for r in results if not r["passed"]]
        print(f"{'FAIL' if bad else 'ok  '} {name}: {len(results) - len(bad)} of {len(results)} cases pass")
        for r in bad:
            print(f"       {r['id']}: " + "; ".join(r["problems"]))
        failed += bool(bad)
        runs = sorted((folder / "runs").glob("*.json")) if (folder / "runs").is_dir() else []
        for extra in runs:                                   # a recorded run of the whole system, improvement loop on
            case = json.loads(extra.read_text())
            out = build_agent.replay(builder.build, folder, case)
            problems = mismatches(case.get("expect") or {}, out.as_dict())
            print(f"{'FAIL' if problems else 'ok  '}   run {extra.name}: {out.status}" + "".join(f"\n       {p}" for p in problems))
            failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
