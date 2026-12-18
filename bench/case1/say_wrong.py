"""Translate case 1 findings for --wrong. Development batch only: expectations become package cases."""

import argparse
import json

if __package__:
    from . import judge
else:
    import judge


def report(state, answer, output):
    results = judge.judge(state, answer, output)
    if "error" in results:
        raise ValueError(results["error"])
    if not any(results.values()):
        return None

    supplied = judge.read_answer(output, "output")
    reported = judge.indexed_conflicts(supplied["conflicts"])
    missed = {(tuple(row["between"]), row["path"]) for row in results["conflicts_missed"]}
    false = {(tuple(row["between"]), row["path"]) for row in results["conflicts_false"]}
    region_errors = missed & false
    conflicts = {
        "has": [row for row in results["conflicts_missed"]
                if (key := (tuple(row["between"]), row["path"])) not in reported or key in region_errors],
        "has_no": [row for row in results["conflicts_false"]
                   if (tuple(row["between"]), row["path"]) not in missed],
    }
    # Use the submitted rows so each forbidden regions list matches an actual output entry.
    conflicts["has_no"].extend(
        {name: row[name] for name in ("between", "path", "regions")}
        for row in supplied["conflicts"] if (tuple(row["between"]), row["path"]) in region_errors
    )
    wrong_advice = set().union(*(results[category] for category in
                                 ("wrong_release", "missed_release", "wrong_other", "missing")))
    supplied_advice = {(row["issue"], row["advice"]) for row in supplied["advice"]}
    recorded = judge.read_answer(answer, "recorded answer", recorded=True)
    advice = [{"issue": row["issue"], "advice": row["advice"]} for row in recorded["advice"]
              if row["issue"] in wrong_advice and (row["issue"], row["advice"]) not in supplied_advice]

    artifact = {}
    if any(conflicts.values()):
        artifact["conflicts"] = {key: parts for key, parts in conflicts.items() if parts}
    if advice:
        artifact["advice"] = {"has": advice}
    counts = ", ".join(f"{category.replace('_', ' ')}: {len(rows)}"
                       for category, rows in results.items() if rows)
    return {"why": f"Case 1 judge findings ({counts}).",
            "expect": {"artifact": artifact} if artifact else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state")
    parser.add_argument("answer")
    parser.add_argument("output")
    args = parser.parse_args()
    try:
        finding = report(args.state, args.answer, args.output)
    except ValueError as error:
        parser.exit(1, f"case 1 say_wrong: {error}\n")
    if finding is not None:
        print(json.dumps(finding))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
