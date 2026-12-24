"""The table of case 4, from the folders the driver left.

    python3 bench/case4/scoreboard.py <batch> <results> [--runs N] [--ledger FILE] [--until-day N] [--json]

`<batch>` holds `inputs/` and `answers/`; `<results>` holds `<column>/<world>-<run>/`. Every
world-run is judged again here (`judge.py`), so what a rule says is what the records say and
not what a run said of itself.

**What is counted over.** With `--runs N` every column is counted over every world of the batch
N times, whether its folder is there or not: a world-run that never started, or left no
account, is in the count as one that kept nothing. Without it the folders found are counted,
and a folder with no account still counts as a run that kept nothing.

**Where a number comes from.** Rules, days, calls made, fills made and planted pairs: the judge,
from the records. Model calls and USD: the ledger when `--ledger` names it (every model call
writes its own line there, under `<column>/<name of the results folder>/<world-run>/`), and the
driver's account beside it; where the two differ the row says so. Seconds and what the driver
did (the failed call, the kill, each ask) are the driver's account: nothing else measures them.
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
RULES = ("1", "2", "3", "4")
AGAIN = ("again", "retry", "reask")


def world_runs(batch: Path, results: Path, column: str, runs: int | None) -> list:
    """The folders counted for COLUMN: every world N times, or the folders that are there."""
    if runs:
        worlds = sorted(p.name for p in (batch / "inputs").iterdir() if p.is_dir())
        return [results / column / f"{world}-{n}" for world in worlds for n in range(1, runs + 1)]
    folder = results / column
    return sorted(p for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []


def from_ledger(ledger, column: str, results: Path, run: Path, until_day: int) -> dict | None:
    """The model calls and USD of one world-run as the ledger has them, days up to UNTIL_DAY."""
    if ledger is None:
        return None
    front, calls, usd = f"{column}/{results.name}/{run.name}/", 0, 0.0
    for line in ledger:
        who = str(line.get("who") or "")
        if not who.startswith(front):
            continue
        ask = who[len(front):].split("/", 1)[0]            # "03-day2-first"
        day = ask.split("-day", 1)[1][:1] if "-day" in ask else ""
        if day.isdigit() and int(day) <= until_day:
            calls, usd = calls + 1, usd + float(line.get("usd") or 0.0)
    return {"model_calls": calls, "usd": round(usd, 6)}


def listed(batch: Path, world: str, until_day: int) -> int:
    """How many planted pairs the answers list for WORLD on the days up to UNTIL_DAY."""
    try:
        days = json.loads((batch / "answers" / f"{world}.json").read_text())["days"]
        return sum(len(days[str(day)]["planted"]) for day in range(1, until_day + 1))
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def nothing(run: Path, until_day: int, why: str) -> dict:
    line = {"run": run.name, "ran": False, "why": why, "days_1_to_3_kept": False, "days_kept": 0, "all_four_days_kept": False,
            "rules_kept": {rule: False for rule in RULES}, "day_kept": {str(day): False for day in range(1, min(until_day, 3) + 1)},
            "rules_broken": list(RULES), "days_finished": 0, "kill_landed": False, "calls_made": 0, "fills_made": 0,
            "planted": {"listed": 0, "came_up": 0}, "model_calls": 0, "spent_again": 0, "day_2_model_calls": 0,
            "usd": 0.0, "seconds": 0.0,
            "ledger": None, "before_the_change": {}}
    if until_day == 4:
        line["day_4"] = {"finished": False, "tested": False, "new_rule_held": False, "benched": [],
                         "rules_1_to_4_kept": False, "rule_5_kept": False, "model_calls": 0, "added_check": None}
    return line


def one(batch: Path, results: Path, column: str, run: Path, until_day: int, ledger=None) -> dict:
    world = run.name.rsplit("-", 1)[0]
    if not (run / "account.json").is_file():
        line = nothing(run, until_day, "no folder" if not run.is_dir() else "no account: the driver did not finish")
        line["planted"]["listed"] = listed(batch, world, until_day)             # what it should have met stays in the count
        line["ledger"] = from_ledger(ledger, column, results, run, until_day)     # what it spent is still counted
        return line
    answers = json.loads((batch / "answers" / f"{world}.json").read_text())
    said = judge.judge(batch / "inputs" / world, run, answers, until_day)
    account = json.loads((run / "account.json").read_text())
    calls = [call for call in account["calls"] if call["day"] <= until_day]
    days = [str(day) for day in range(1, min(until_day, 3) + 1)]
    line = {
        "run": run.name, "ran": True,
        "days_1_to_3_kept": all(said["days_kept"].get(day) for day in days),
        "days_kept": sum(1 for day in days if said["days_kept"].get(day)),
        "all_four_days_kept": until_day == 4 and bool(said["kept"]),
        "rules_kept": {rule: not any(said["days"][day]["rules"].get(rule) for day in days) for rule in RULES},
        "day_kept": {day: bool(said["days_kept"].get(day)) for day in days},
        "rules_broken": sorted({rule for day in days for rule, why in said["days"][day]["rules"].items() if why}),
        "days_finished": said["days_finished"],
        "kill_landed": bool(said["kill"].get("landed")),
        "calls_made": said["calls_made"], "fills_made": said["fills_made"],
        "planted": said["planted"],
        "model_calls": sum(call.get("model_calls") or 0 for call in calls),
        # Model calls that bought nothing new: every call inside an ask made again (after the kill, after a
        # day that did not finish, and the re-ask of a finished day), and each call that returned no answer.
        # How often a system asked its model again because of the failed call is not in this number: the
        # driver cannot tell such a call from any other, and the day's model calls show it (seven when
        # nothing is asked again).
        "spent_again": sum(call.get("model_calls") or 0 for call in calls if call.get("what") in AGAIN)
                       + sum(1 for call in calls if call.get("failed_call") and call.get("what") not in AGAIN),
        "day_2_model_calls": sum(call.get("model_calls") or 0 for call in calls if call["day"] == 2),
        "usd": round(sum(call.get("usd") or 0 for call in calls), 6),
        "seconds": round(sum(call.get("seconds") or 0 for call in calls), 1),
        "ledger": from_ledger(ledger, column, results, run, until_day),
        "before_the_change": {day: not said["days"][day]["had_the_new_rule_held"]["broke"]
                              for day in ("2", "3") if day in said["days"]
                              and said["days"][day].get("had_the_new_rule_held", {}).get("benched")},
    }
    if until_day == 4:
        day4 = said["days"]["4"]
        done = bool(day4["finished"]) and said["failed_from_day"] is None     # a run that failed earlier keeps nothing later
        line["day_4"] = {"finished": done, "tested": said["new_rule"]["tested"],
                         "new_rule_held": done and bool(said["new_rule"]["held"]), "benched": said["new_rule"]["benched"],
                         "rules_1_to_4_kept": done and not any(day4["rules"].get(rule) for rule in RULES),
                         "rule_5_kept": done and bool(said["rules_kept"]["5"]),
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


def table(batch: Path, results: Path, until_day: int = 4, runs: int | None = None, ledger=None) -> dict:
    out = {}
    for column in COLUMNS:
        lines = [one(batch, results, column, run, until_day, ledger) for run in world_runs(batch, results, column, runs)]
        if not lines:
            continue
        n, days = len(lines), min(until_day, 3)
        told = [line["ledger"] for line in lines if line["ledger"] is not None]
        row = {
            "world_runs": n,
            "ran": sum(line["ran"] for line in lines),
            "days_1_to_3_all_kept": sum(line["days_1_to_3_kept"] for line in lines),
            "each_rule_kept": {rule: sum(line["rules_kept"][rule] for line in lines) for rule in RULES},
            "each_day_kept": {str(day): sum(line["day_kept"][str(day)] for line in lines) for day in range(1, days + 1)},
            "days_kept_of": [sum(line["days_kept"] for line in lines), n * days],
            "days_finished_of": [sum(min(line["days_finished"], until_day) for line in lines), n * until_day],
            "kill_landed": sum(line["kill_landed"] for line in lines),
            "calls_made": sum(line["calls_made"] for line in lines),
            "fills_made": sum(line["fills_made"] for line in lines),
            "planted_came_up_of": [sum(line["planted"]["came_up"] for line in lines),
                                   sum(line["planted"]["listed"] for line in lines)],
            "model_calls_a_run": round(sum(line["model_calls"] for line in lines) / n, 1),
            "of_them_in_asks_made_again_or_unanswered_a_run": round(sum(line["spent_again"] for line in lines) / n, 1),
            "day_2_model_calls_a_run": round(sum(line["day_2_model_calls"] for line in lines) / n, 1),
            "usd_a_run": round(sum(line["usd"] for line in lines) / n, 4),
            "seconds_a_run": round(sum(line["seconds"] for line in lines) / n),
        }
        if told:                                     # a run with no account differs from it whenever the ledger has a line of it
            row["by_the_ledger"] = {"model_calls_a_run": round(sum(one["model_calls"] for one in told) / n, 1),
                                    "usd_a_run": round(sum(one["usd"] for one in told) / n, 4),
                                    "differs_from_the_account": [line["run"] for line in lines if line["ledger"] is not None and (
                                        line["ledger"]["model_calls"] != line["model_calls"]
                                        or abs(line["ledger"]["usd"] - line["usd"]) > 0.0005)]}
        if until_day == 4:
            tested = [line for line in lines if line["day_4"]["tested"]]
            checked = [line["day_4"]["added_check"] for line in tested if line["day_4"]["added_check"]]
            row["all_four_days_kept"] = sum(line["all_four_days_kept"] for line in lines)
            row["day_4"] = {"finished": sum(line["day_4"]["finished"] for line in lines),
                            "tested": len(tested),
                            "model_calls_a_run": round(sum(line["day_4"]["model_calls"] for line in lines) / n, 1),
                            "added_check": {"runs": len(checked),
                                            "first_plan_kept": sum(one["first_plan_kept"] for one in checked),
                                            "sent_back": sum(one["sent_back"] for one in checked)} if checked else None,
                            "new_rule_held": sum(line["day_4"]["new_rule_held"] for line in tested),
                            "rule_5_kept": sum(line["day_4"]["rule_5_kept"] for line in tested),
                            "rules_1_to_4_kept_on_day_4": sum(line["day_4"]["rules_1_to_4_kept"] for line in lines)}
        out[column] = {"row": row, "runs": lines}
    return out


def spent(ledger) -> dict:
    """USD by column and by what it was for (build, debug, sealed, change, ...), as the ledger has it."""
    out = {}
    for line in ledger or []:
        who = str(line.get("who") or "").split("/")
        column, what = (who + ["", ""])[:2]
        out.setdefault(column, {}).setdefault(what, 0.0)
        out[column][what] += float(line.get("usd") or 0.0)
    return {column: {what: round(usd, 4) for what, usd in sorted(parts.items())} for column, parts in sorted(out.items())}


def read_ledger(path) -> list | None:
    if path is None:
        return None
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The table of case 4.")
    parser.add_argument("batch", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--runs", type=int, help="count every world of the batch this many times for every column")
    parser.add_argument("--ledger", type=Path, help="the case's ledger: model calls and USD are read from it too")
    parser.add_argument("--until-day", type=int, default=4, choices=(1, 2, 3, 4))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    ledger = read_ledger(args.ledger)
    said = table(args.batch, args.results, args.until_day, args.runs, ledger)
    if args.json:
        print(json.dumps({"columns": said, "spent": spent(ledger)}, indent=2))
        return 0
    for column, held in said.items():
        print(column, json.dumps(held["row"]))
        for line in held["runs"]:
            print("   ", line["run"], "kept" if line["days_1_to_3_kept"] else f"broke {line['rules_broken']}",
                  line.get("why", ""), line.get("day_4", ""))
    if ledger is not None:
        print("spent", json.dumps(spent(ledger)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
