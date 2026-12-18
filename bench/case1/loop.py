#!/usr/bin/env python3
"""Run, check, and repair a case 1 desk through the public commands."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1] / "src" / "build_agentic_system.py"


def call(script, *args):
    return subprocess.run(["python3", str(script), *map(str, args)], capture_output=True, text=True)


def fail(result):
    lines = result.stderr.splitlines(keepends=True)
    if lines:
        sys.stderr.writelines(lines[-8:])
    elif result.stdout.strip():
        sys.stderr.writelines(result.stdout.splitlines(keepends=True)[-3:])
    raise SystemExit(result.returncode if result.returncode >= 0 else 128 - result.returncode)


def checked(result):
    if result.returncode:
        fail(result)
    return result.stdout


def engine(args, *options):
    return call(ENGINE, args.desk, "--state", args.state, "--world", args.world, *options)


def read_record(path):
    try:
        record = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def run(args):
    name = args.world.resolve().name
    folder = args.out / name
    output, metadata = folder / "output.json", folder / "run.json"
    if any(path.resolve().is_relative_to(args.state.resolve()) for path in (output, metadata)):
        raise ValueError("result files must be outside the engine state directory")
    result = json.loads(checked(engine(args, "--run", json.dumps({"state": name}))))
    run_id = result["run_id"]
    probe = read_record(args.state / "runs" / f"{run_id}.json").get("probe") or {}
    cost = {"usd": (probe.get("cost") or {}).get("money_usd"), "seconds": probe.get("elapsed")}
    folder.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result["artifact"]) + "\n")
    metadata.write_text(json.dumps(cost) + "\n")
    judged = call(HERE / "judge.py", args.world, args.answer, output)
    try:
        report = json.loads(judged.stdout)
    except ValueError:
        if judged.returncode:
            fail(judged)
        raise
    # The judge uses 1 both for findings and for an error that prevented scoring.
    if judged.returncode not in (0, 1) or "error" in report:
        fail(judged)
    print(json.dumps({"run_id": run_id, "state": name, "status": result["status"],
                      "counts": {key: len(rows) for key, rows in report.items()}, "cost": cost}))


def repair_question(state, error_id):
    fixes = state / "runtime" / "fixes.jsonl"
    if not fixes.is_file():
        return None, {}
    for line in reversed(fixes.read_text().splitlines()):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if record.get("error") == error_id:
            stem = record.get("question")
            if stem and Path(stem).name == stem:
                path = state / "human" / f"{stem}.question.json"
                report = read_record(path).get("report")
                if report is not None and not path.with_name(f"{stem}.answer.json").exists():
                    return path, report
            break
    return None, {}


def fix(args):
    said = checked(call(HERE / "say_wrong.py", args.world, args.answer, args.output))
    if not said.strip():
        print(json.dumps({"status": "correct", "cost": None}))
        return
    finding = json.loads(said)
    if not finding.get("expect"):
        print(json.dumps({"status": "nothing_expected", "why": finding["why"],
                          "reason": "The builder needs a check for the expected answer.", "cost": None}))
        return
    wrong = checked(engine(args, "--wrong", args.run, "--why", finding["why"],
                           "--expect", json.dumps(finding["expect"])))
    match = re.search(r"^\s*(e\d+): .* said wrong,", wrong, re.MULTILINE)
    if match is None:
        raise ValueError("--wrong did not report an error id")
    error_id = match[1]
    previous_question, _ = repair_question(args.state, error_id)
    repaired = engine(args, "--fix")
    if repaired.returncode not in (0, 1):
        fail(repaired)
    question, report = repair_question(args.state, error_id)
    # A repair waiting for approval leaves one open error, so --fix exits 1.
    waiting = repaired.returncode == 1 and repaired.stdout.rstrip().endswith(
        ": 1 errors open, 1 of them waiting for a human")
    if repaired.returncode and (not waiting or question is None):
        fail(repaired)
    if question is None:
        raise ValueError(f"no unanswered repair question for {error_id}")
    budget = (report.get("budget") or {}) if question != previous_question else {}
    cost = {"usd": (budget.get("money_usd") or {}).get("spent"), "seconds": None}
    confirmed = call(HERE / "confirm_fix.py", args.state, args.world, args.answer)
    try:
        confirmation = json.loads(confirmed.stdout)
    except ValueError:
        if confirmed.returncode:
            fail(confirmed)
        raise
    print(json.dumps({"error_id": error_id, "question": str(question),
                      "confirm_fix": confirmation, "cost": cost}), flush=True)
    if confirmed.returncode:
        fail(confirmed)


def adopt(args):
    result = engine(args, "--fix")
    adopted = re.findall(r"^\s*fixed\s+(e\d+):", result.stdout, re.MULTILINE)
    print(json.dumps({"adopted": adopted, "cost": None}), flush=True)
    if result.returncode:
        fail(result)


def main():
    try:
        yaml_available = subprocess.run(["python3", "-c", "import yaml"], capture_output=True).returncode == 0
    except OSError:
        yaml_available = False
    if not yaml_available:
        print("loop.py requires PyYAML in the python3 on PATH.", file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in (run, fix, adopt):
        sub = commands.add_parser(command.__name__)
        sub.set_defaults(action=command)
        sub.add_argument("desk", type=Path)
        sub.add_argument("--state", type=Path, required=True)
        sub.add_argument("--world", type=Path, required=True)
        if command in (run, fix):
            sub.add_argument("--answer", type=Path, required=True)
        if command is run:
            sub.add_argument("--out", type=Path, required=True)
        if command is fix:
            sub.add_argument("--run", required=True)
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        args.action(args)
    except (OSError, ValueError, KeyError) as error:
        print(f"loop.py: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
