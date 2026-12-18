"""Print the case 1 benchmark totals as a Markdown table."""

import argparse
import json
import math
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bench.case1 import baseline, judge  # noqa: E402

COLUMNS = ("script", "bare-agent", "bare-agent-shell", "satec-v0", "satec-v1")
COSTS = ("hand_changed_lines", "human_minutes", "seconds", "usd")
ROWS = (*judge.CATEGORIES, *COSTS)
COVERAGE = ("states_attempted", "states_scored", "states_correct")


def read_run(path):
    try:
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def is_amount(value):
    return (type(value) is int or (type(value) is float and math.isfinite(value))) and value >= 0


def run_column(results, batch, answers, column):
    folder = results / column
    auto = column == "script" and not folder.is_dir()
    totals = dict.fromkeys(ROWS, 0)
    available = dict.fromkeys(ROWS, 0)
    issues = []
    runs = scored = correct = 0
    for answer_path in answers:
        name = answer_path.stem
        run = folder / name
        state_path = batch / "inputs" / name
        output_path = run / "output.json"
        run_path = run / "run.json"
        if not auto and not (output_path.is_file() or run_path.is_file()):
            continue
        runs += 1
        if auto:
            try:
                state = baseline.State(state_path)
                started = time.perf_counter()
                output = baseline.answer(state)
                costs = dict.fromkeys(COSTS, 0) | {"seconds": time.perf_counter() - started}
                recorded = judge.read_answer(answer_path, "recorded answer", recorded=True)
                report = judge.score(state, recorded, output)
            except (OSError, ValueError, KeyError, TypeError):
                issues.append(f"{column}/{name}: could not run or score the script.")
                continue
        else:
            metadata = read_run(run_path)
            costs = {key: metadata[key] for key in COSTS if is_amount(metadata.get(key))}
            limit = metadata.get("max_usd")
            if is_amount(limit) and "usd" in costs and costs["usd"] > limit:
                issues.append(f"{column}/{name}: usd {costs['usd']:.6g} exceeds max_usd {limit:.6g}.")
            if not output_path.is_file():
                report = {"error": "no output.json"}
            else:
                report = judge.judge(state_path, answer_path, output_path)
        if "error" in report:
            issues.append(f"{column}/{name}: {report['error']}.")
        else:
            scored += 1
            if not any(report[key] for key in judge.CATEGORIES):
                correct += 1
            for key in judge.CATEGORIES:
                totals[key] += len(report[key])
                available[key] += 1
        for key, value in costs.items():
            totals[key] += value
            available[key] += 1

    values = {key: f"{count}/{len(answers)}" if runs else "not run"
              for key, count in zip(COVERAGE, (runs, scored, correct))}
    for key in ROWS:
        if not runs:
            values[key] = "not run"
        elif not available[key]:
            values[key] = "unscored" if key in judge.CATEGORIES else "not recorded"
        else:
            values[key] = format(totals[key], ".6g") if isinstance(totals[key], float) else str(totals[key])
            if available[key] < runs:
                values[key] += f" ({available[key]}/{runs} recorded)"
    if 0 < runs < len(answers):
        issues.append(f"{column}: {runs}/{len(answers)} states run.")
    return values, issues


def render(results, batch):
    answers = sorted((batch / "answers").glob("*.json"))
    if not answers:
        return "No answers to compare."
    columns = [run_column(results, batch, answers, column) for column in COLUMNS]
    table = ["| Metric | " + " | ".join(COLUMNS) + " |",
             "| --- | " + " | ".join("---" for _ in COLUMNS) + " |"]
    for row in (*COVERAGE, *ROWS):
        table.append("| " + " | ".join([row, *(values[row] for values, _ in columns)]) + " |")
    notes = [note for _, issues in columns for note in issues]
    if notes:
        table.extend(("", *(f"- {note}" for note in notes)))
    return "\n".join(table)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, type=Path)
    args = parser.parse_args()
    print(render(args.results, ROOT / "bench" / "case1" / "batch1"))


if __name__ == "__main__":
    main()
