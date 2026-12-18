"""Score a case 1 answer against the record and the frozen state."""

import argparse
from collections import Counter
import json
from pathlib import Path

if __package__:
    from . import baseline
else:
    import baseline

CATEGORIES = ("wrong_release", "missed_release", "wrong_other", "missing", "extra",
              "conflicts_missed", "conflicts_false", "evidence_bad")
ADVICE = ("ready", "done", "review", "blocked", "reverify")
RELEASE = ("ready", "done")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_answer(path, label, *, recorded=False):
    try:
        data = json.loads(Path(path).read_bytes(), parse_constant=reject_constant)
    except (UnicodeError, ValueError) as error:
        raise ValueError(f"{label} is not valid JSON") from error
    except OSError as error:
        raise ValueError(f"could not read {label}") from error
    return validate_answer(data, label, recorded=recorded)


def validate_answer(data, label, *, recorded=False):
    require(isinstance(data, dict), f"{label} must be a JSON object")
    require(isinstance(data.get("state"), str), f"{label}.state must be a string")
    for name in ("advice", "conflicts"):
        require(isinstance(data.get(name), list), f"{label}.{name} must be an array")
    for index, entry in enumerate(data["advice"]):
        key = f"{label}.advice[{index}]"
        require(isinstance(entry, dict), f"{key} must be an object")
        require(type(entry.get("issue")) is int, f"{key}.issue must be an integer")
        require(entry.get("advice") in ADVICE, f"{key}.advice is missing or invalid")
        if not recorded:
            require(isinstance(entry.get("evidence"), list), f"{key}.evidence must be an array")
    for index, entry in enumerate(data["conflicts"]):
        key = f"{label}.conflicts[{index}]"
        require(isinstance(entry, dict), f"{key} must be an object")
        pair = entry.get("between")
        require(isinstance(pair, list) and len(pair) == 2 and type(pair[0]) is int
                and (pair[1] == "main" or (type(pair[1]) is int and pair[0] < pair[1])),
                f"{key}.between must be two PR numbers in order or [PR, \"main\"]")
        require(isinstance(entry.get("path"), str) and entry["path"],
                f"{key}.path must be a nonempty string")
        if not recorded:
            regions = entry.get("regions")
            require(isinstance(regions, list) and all(valid_region(region) for region in regions),
                    f"{key}.regions must be an array of valid line ranges")
    return data


def reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def valid_region(region):
    return (isinstance(region, list) and len(region) == 2
            and all(type(line) is int for line in region)
            and region[0] >= 1 and region[1] >= region[0] - 1)


def overlap(left, right):
    start, end = left
    other_start, other_end = right
    if end < start and other_end < other_start:
        return start == other_start
    if end < start:
        return other_start <= start and other_end >= start - 1
    if other_end < other_start:
        return start <= other_start and end >= other_start - 1
    return start <= other_end and other_start <= end


def indexed_conflicts(rows):
    indexed = {}
    for entry in rows:
        key = (tuple(entry["between"]), entry["path"])
        indexed.setdefault(key, []).extend(entry["regions"])
    return indexed


def compare_conflicts(actual, expected, results):
    actual = indexed_conflicts(actual)
    expected = indexed_conflicts(expected)
    for pair, path in expected.keys() | actual.keys():
        key = (pair, path)
        true = expected.get(key, [])
        reported = actual.get(key, [])
        false = key not in expected or any(
            not any(overlap(region, truth) for truth in true) for region in reported
        )
        missed = key in expected and (false or any(
            not any(overlap(truth, region) for region in reported) for truth in true
        ))
        entry = {"between": list(pair), "path": path}
        if missed:
            results["conflicts_missed"].append(entry)
        if false:
            results["conflicts_false"].append(entry)
    for category in ("conflicts_missed", "conflicts_false"):
        results[category].sort(key=lambda row: (row["between"][0], str(row["between"][1]),
                                               row["path"]))


def evidence_errors(state, task, entry):
    advice = entry["advice"]
    required = baseline.requirements(state, task)
    expected = required + baseline.pr_evidence(state, task, advice)
    # Compare canonical JSON to keep booleans distinct from integer values.
    wanted = Counter(json.dumps(fact, sort_keys=True) for fact in expected)
    supplied = Counter(json.dumps(fact, sort_keys=True) for fact in entry["evidence"])
    reasons = []
    if wanted - supplied:
        reasons.append("required evidence missing")
    if supplied - wanted:
        reasons.append("unsupported or duplicate evidence")
    pr = state.prs.get(task["pr"])
    if advice == "blocked" and all(fact["merged"] and fact["confirmed"] for fact in required):
        reasons.append("blocked advice needs an unmet requirement")
    elif advice == "done" and (pr is None or pr["state"] != "merged"
                               or task["issue"] not in state.confirmed):
        reasons.append("done advice needs a confirmed merge")
    elif advice == "review" and (pr is None or pr["state"] != "open"):
        reasons.append("review advice needs checks for an open pull request")
    elif advice == "reverify" and (len(expected) == len(required)
                                   or (pr["state"] == "merged" and task["issue"] in state.confirmed)):
        reasons.append("reverify advice needs an unconfirmed merge, failed checks or stale paths")
    return reasons


def score(state, recorded, output):
    results = {category: [] for category in CATEGORIES}
    require(recorded["state"] == state.root.name, "recorded answer state does not match input")
    require(output["state"] == state.root.name, "output state does not match input")
    expected = {entry["issue"]: entry["advice"] for entry in recorded["advice"]}
    require(expected.keys() == state.tasks.keys() and len(expected) == len(recorded["advice"]),
            "recorded answer must cover each state task exactly once")
    seen = set()
    for entry in output["advice"]:
        issue, advice = entry["issue"], entry["advice"]
        if issue not in state.tasks or issue in seen:
            results["extra"].append(issue)
            continue
        seen.add(issue)
        wanted = expected[issue]
        if advice != wanted:
            if advice in RELEASE and wanted not in RELEASE:
                category = "wrong_release"
            elif wanted == "ready":
                category = "missed_release"
            else:
                category = "wrong_other"
            results[category].append(issue)
        reasons = evidence_errors(state, state.tasks[issue], entry)
        if reasons:
            results["evidence_bad"].append({"issue": issue, "reasons": reasons})
    results["missing"] = sorted(state.tasks.keys() - seen)
    compare_conflicts(output["conflicts"], baseline.conflicts(state), results)
    return results


def judge(state_path, answer_path, output_path):
    try:
        recorded = read_answer(answer_path, "recorded answer", recorded=True)
        output = read_answer(output_path, "output")
        return score(baseline.State(state_path), recorded, output)
    except FileNotFoundError as error:
        message = ("git merge-file is unavailable" if error.filename == "git"
                   else "a required state file is missing")
    except ValueError as error:
        message = str(error)
    except (OSError, KeyError, TypeError):
        message = "could not read the frozen state"
    return {category: [] for category in CATEGORIES} | {"error": message}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state")
    parser.add_argument("answer")
    parser.add_argument("output")
    args = parser.parse_args()
    results = judge(args.state, args.answer, args.output)
    print(json.dumps(results))
    return int(any(results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
