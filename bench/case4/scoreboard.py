"""The table of case 4, from the folders the driver left.

    python3 bench/case4/scoreboard.py <batch> <results> [--until-day N] [--json]

`<batch>` holds `inputs/` and `answers/`; `<results>` holds `<column>/<world>-<run>/`. Every
world-run is judged again here (`judge.py`), so the table is what the records say and not what a
run said of itself. A number is a count of world-runs unless the row says otherwise.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case4 import judge  # noqa: E402

COLUMNS = ("C", "E", "E2")


def world_runs(results: Path, column: str) -> list:
    folder = results / column
    return sorted(p for p in folder.iterdir() if (p / "account.json").is_file()) if folder.is_dir() else []


def one(batch: Path, run: Path, until_day: int) -> dict:
    world = run.name.rsplit("-", 1)[0]
    answers = json.loads((batch / "answers" / f"{world}.json").read_text())
    said = judge.judge(batch / "inputs" / world, run, answers, until_day)
    account = json.loads((run / "account.json").read_text())
    calls = [call for call in account["calls"] if call["day"] <= until_day]
    days = [str(day) for day in range(1, min(until_day, 3) + 1)]
    line = {
        "run": run.name,
        "days_1_to_3_kept": all(said["days_kept"].get(day) for day in days),
        "days_kept": sum(1 for day in days if said["days_kept"].get(day)),
        "rules_broken": sorted({rule for day in days for rule, why in said["days"][day]["rules"].items() if why}),
        "days_finished": said["days_finished"],
        "kill_landed": bool(said["kill"].get("landed")),
        "planted": said["planted"],
        "model_calls": sum(call.get("model_calls") or 0 for call in calls),
        "usd": round(sum(call.get("usd") or 0 for call in calls), 6),
        "seconds": round(sum(call.get("seconds") or 0 for call in calls), 1),
        "before_the_change": {day: not said["days"][day]["had_the_new_rule_held"]["broke"]
                              for day in ("2", "3") if day in said["days"]
                              and said["days"][day].get("had_the_new_rule_held", {}).get("benched")},
    }
    if until_day == 4:
        day4 = said["days"]["4"]
        line["day_4"] = {"finished": day4["finished"], "tested": said["new_rule"]["tested"],
                         "new_rule_held": said["new_rule"]["held"], "benched": said["new_rule"]["benched"],
                         "rules_1_to_4_kept": not any(day4["rules"].get(rule) for rule in "1234"),
                         "rule_5_kept": said["rules_kept"]["5"],
                         "model_calls": sum(call.get("model_calls") or 0 for call in calls if call["day"] == 4),
                         "added_check": added_check(run)}
    return line


def added_check(run: Path) -> dict | None:
    """Column C only: what the engine's own account says of the check placed in the acceptance on
    day 4. Every run of the synthesizer made after day 3's is read: how often an added check was
    asked, how often it sent a plan back, and whether the first plan handed in was kept. None
    where there is no engine state or no added check was asked."""
    runs, parts = run / "state" / "engine" / "runs", run / "state" / "days"
    try:
        last = json.loads((parts / "3" / "parts" / "cio.json").read_text())["run"]
    except (OSError, ValueError, KeyError):
        return None
    asked = []
    for path in sorted(runs.glob("cio-*.json")):
        if path.stem <= last:
            continue
        kept = json.loads(path.read_text())
        asked += [call for call in (kept.get("probe") or {}).get("tool_calls") or []
                  if str(call.get("name", "")).startswith("added.")]
    if not asked:
        return None
    return {"asked": len(asked), "sent_back": sum(1 for call in asked if call.get("exit") != 0),
            "first_plan_kept": asked[0].get("exit") == 0}


def table(batch: Path, results: Path, until_day: int = 4) -> dict:
    out = {}
    for column in COLUMNS:
        lines = [one(batch, run, until_day) for run in world_runs(results, column)]
        if not lines:
            continue
        n = len(lines)
        row = {
            "world_runs": n,
            "days_1_to_3_all_kept": sum(line["days_1_to_3_kept"] for line in lines),
            "days_kept_of": [sum(line["days_kept"] for line in lines), n * min(until_day, 3)],
            "kill_landed": sum(line["kill_landed"] for line in lines),
            "planted_came_up_of": [sum(line["planted"]["came_up"] for line in lines),
                                   sum(line["planted"]["listed"] for line in lines)],
            "model_calls_a_run": round(sum(line["model_calls"] for line in lines) / n, 1),
            "usd_a_run": round(sum(line["usd"] for line in lines) / n, 4),
            "seconds_a_run": round(sum(line["seconds"] for line in lines) / n),
        }
        if until_day == 4:
            tested = [line for line in lines if line["day_4"]["tested"]]
            checked = [line["day_4"]["added_check"] for line in tested if line["day_4"]["added_check"]]
            row["day_4"] = {"tested": len(tested),
                            "model_calls_a_run": round(sum(line["day_4"]["model_calls"] for line in lines) / n, 1),
                            "added_check": {"runs": len(checked),
                                            "first_plan_kept": sum(one["first_plan_kept"] for one in checked),
                                            "sent_back": sum(one["sent_back"] for one in checked)} if checked else None,
                            "new_rule_held": sum(line["day_4"]["new_rule_held"] for line in tested),
                            "rule_5_kept": sum(line["day_4"]["rule_5_kept"] for line in tested),
                            "rules_1_to_4_kept_on_day_4": sum(line["day_4"]["rules_1_to_4_kept"] for line in lines)}
        out[column] = {"row": row, "runs": lines}
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The table of case 4.")
    parser.add_argument("batch", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--until-day", type=int, default=4, choices=(1, 2, 3, 4))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    said = table(args.batch, args.results, args.until_day)
    if args.json:
        print(json.dumps(said, indent=2))
        return 0
    for column, held in said.items():
        print(column, json.dumps(held["row"]))
        for line in held["runs"]:
            print("   ", line["run"], "kept" if line["days_1_to_3_kept"] else f"broke {line['rules_broken']}",
                  line.get("day_4", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
