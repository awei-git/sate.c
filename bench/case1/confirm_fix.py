"""Confirm that a pending case 1 repair can count on the development scoreboard."""

import argparse
import json
from pathlib import Path

if __package__:
    from . import judge
else:
    import judge


def pending_report(state_dir):
    reports = []
    for path in (state_dir / "human").glob("*.question.json"):
        stem = path.name.removesuffix(".question.json")
        if path.with_name(f"{stem}.answer.json").exists():
            continue
        question = json.loads(path.read_bytes(), parse_constant=judge.reject_constant)
        if "report" in question:
            reports.append(question["report"])
    judge.require(len(reports) == 1, "expected one unanswered repair question")
    return reports[0]


def confirm(state_dir, world_dir, answer_path):
    counts = dict.fromkeys(judge.CATEGORIES, 0)
    counts["missing_artifacts"] = 0
    counts["invalid_artifacts"] = 0
    try:
        report = pending_report(state_dir)
        retries = [case_id for case_id, passed in report["must_fix"].items() if passed is True]
        judge.require(retries, "no passing must_fix retries to confirm")
        artifacts = {row["id"]: row.get("artifact") for row in report["regression"]}
        recorded = judge.read_answer(answer_path, "recorded answer", recorded=True)
        state = judge.baseline.State(world_dir)
        for case_id in retries:
            artifact = artifacts.get(case_id)
            if artifact is None:
                counts["missing_artifacts"] += 1
                continue
            try:
                judge.validate_answer(artifact, "retry artifact")
                judge.require(artifact["state"] == state.root.name, "retry state does not match input")
            except ValueError:
                counts["invalid_artifacts"] += 1
                continue
            for category, findings in judge.score(state, recorded, artifact).items():
                counts[category] += len(findings)
    except ValueError as error:
        return {"counted": False, **counts, "error": str(error)}
    except (OSError, KeyError, TypeError, AttributeError):
        return {"counted": False, **counts, "error": "could not read the repair report or frozen state"}
    return {"counted": not any(counts.values()), **counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path, help="system state directory")
    parser.add_argument("world", type=Path, help="frozen world directory used for the retries")
    parser.add_argument("answer", type=Path, help="recorded answer JSON file")
    args = parser.parse_args()
    result = confirm(args.state, args.world, args.answer)
    print(json.dumps(result))
    return int(not result["counted"])


if __name__ == "__main__":
    raise SystemExit(main())
