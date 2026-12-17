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

COLUMNS = ("script", "bare-agent", "satec-v0", "satec-v1")
COSTS = ("hand_changed_lines", "human_minutes", "seconds", "usd")
ROWS = (*judge.CATEGORIES, *COSTS)


def read_costs(path):
    try:
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: value for key, value in data.items() if key in COSTS
            and (type(value) is int or (type(value) is float and math.isfinite(value)))
            and value >= 0}


def run_column(results, batch, answers, column):
    folder = results / column
    auto = column == "script" and not folder.is_dir()
    totals = dict.fromkeys(ROWS, 0)
    available = dict.fromkeys(ROWS, 0)
    issues = []
    runs = 0
    for answer_path in answers:
        name = answer_path.stem
        run = folder / name
        state_path = batch / "inputs" / name
        if not auto and not (run / "output.json").is_file():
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
            costs = read_costs(run / "run.json")
            report = judge.judge(state_path, answer_path, run / "output.json")
        if "error" in report:
            issues.append(f"{column}/{name}: {report['error']}.")
        else:
            for key in judge.CATEGORIES:
                totals[key] += len(report[key])
                available[key] += 1
        for key, value in costs.items():
            totals[key] += value
            available[key] += 1

    values = {}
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
    for row in ROWS:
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
