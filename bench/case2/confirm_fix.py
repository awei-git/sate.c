"""Score the passing must-fix retries in an unanswered approval question."""

import argparse
import json
from pathlib import Path

if __package__:
    from . import judge
else:
    import judge

SUFFIX = ".question.json"


def confirm(state, world, answer, question=None):
    try:
        reports = []
        for path in (state / "human").glob(f"*{SUFFIX}"):
            if question is not None and path.name != question:
                continue
            if path.with_name(path.name.removesuffix(SUFFIX) + ".answer.json").exists():
                continue
            report = judge.read_json(path).get("report")
            if report is not None:
                reports.append(report)
        if len(reports) != 1:
            raise ValueError("expected one unanswered repair question")
        report = reports[0]
        passed = {key for key, ok in report["must_fix"].items() if ok is True}
        rows = [row for row in report["regression"] if row["id"] in passed]
        if not rows or {row["id"] for row in rows} != passed:
            raise ValueError("no complete set of passing must_fix retries")
        scores = [judge.score(world, answer, row["artifact"]) for row in rows]
        counts = {key: sum(len(score[key]) for score in scores) for key in judge.CATEGORIES}
        used_tool = all("file.sha256" in row.get("called", []) for row in rows)
        return {"counted": used_tool and not any(counts.values()), "used_tool": used_tool, "counts": counts}
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as error:
        return {"counted": False, "error": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("state", "world", "answer"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--question", help="file name of the approval question to check")
    result = confirm(**vars(parser.parse_args()))
    print(json.dumps(result))
    return int("error" in result)


if __name__ == "__main__":
    raise SystemExit(main())
