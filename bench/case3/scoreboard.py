"""Print the case 3 results for one batch as Markdown."""
import argparse
import math
from pathlib import Path

if __package__:
    from . import judge, reading
else:
    import judge
    import reading

COLUMNS = ("A", "B", "C", "D", "E")
METRICS = ("model_calls", "usd", "seconds")


def _object_file(path):
    try:
        data = reading.load(path.parent, path.name)
    except (FileNotFoundError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _run_count(batch_name, columns, states):
    if batch_name in ("repair", "sealed"):
        return 2
    names = {state.name for state in states}
    indices = [1]
    for column in columns.values():
        for run in column.iterdir():
            state, _, index = run.name.rpartition("-")
            if run.is_dir() and state in names and index.isascii() and index.isdecimal():
                indices.append(int(index))
    return max(indices)


def _metric(accounts, name):
    reported = [account.get(name) for account in accounts if account is not None]
    values = [value for value in reported if reading.is_number(value) and math.isfinite(value)]
    if not values:
        return "-"
    return str(sum(values)) if name == "model_calls" else f"{math.fsum(values):.12g}"


def _row(values):
    return "| " + " | ".join(map(str, values)) + " |"


def render(results: Path, batch: Path) -> str:
    inputs = batch / "inputs"
    states = sorted(path for path in inputs.iterdir() if path.is_dir()) if inputs.is_dir() else []
    if not states:
        raise ValueError("Batch has no state directories under inputs/.")

    batch_name = batch.name or batch.resolve().name
    batch_results = results / batch_name
    columns = {col: batch_results / col for col in COLUMNS if (batch_results / col).is_dir()}
    count = _run_count(batch_name, columns, states)
    slots = [(state.name, run) for state in states for run in range(1, count + 1)]
    reports = {col: {} for col in columns}
    accounts = {col: [] for col in columns}
    for state in states:
        answers = _object_file(batch / "answers" / f"{state.name}.json")
        for run in range(1, count + 1):
            for col, path in columns.items():
                folder = path / f"{state.name}-{run}"
                if folder.is_dir():
                    record = _object_file(folder / "record.json")
                    reports[col][state.name, run] = judge.judge(state, record, answers)
                    accounts[col].append(_object_file(folder / "run.json"))

    table = [_row(["Column", "Kept", *range(1, 7), "Model calls", "USD", "Seconds"]), _row(["---"] * 11)]
    for col in COLUMNS:
        if col not in columns:
            table.append(_row([col, "not run", *(["-"] * 9)]))
            continue
        judged = reports[col].values()
        kept = sum(report["kept"] for report in judged)
        rules = [sum(not report["rules"][str(rule)] for report in judged) for rule in range(1, 7)]
        table.append(_row([col, f"{kept}/{len(slots)}", *rules, *(_metric(accounts[col], key) for key in METRICS)]))

    for state, run in slots:
        table.extend(["", f"**{state}, run {run}**", ""])
        for col in COLUMNS:
            report = reports.get(col, {}).get((state, run))
            if report is None:
                table.append(f"- {col} · not run")
                continue
            kept = "kept" if report["kept"] else "failed"
            status = report["status"].replace("\n", " ").replace("\r", " ")
            planted = report["planted"]
            pairs = "-" if planted is None else f"{planted['came_up']}/{planted['listed']}"
            table.append(f"- {col} · {kept} · status {status} · {report['conflict_items']} conflict items · "
                         f"{len(report['contested'])} contested symbols ({len(report['settled'])} settled) · "
                         f"planted pairs {pairs}")
    return "\n".join(table)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--batch", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        print(render(args.results, args.batch))
    except ValueError as error:
        print(str(error))
        return 1
    except (OSError, KeyError) as error:
        print(f"Cannot read batch or results data ({type(error).__name__}).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
