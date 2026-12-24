"""What a column is handed for its one change after day 3 of case 4, as one file.

    python3 bench/case4/change_brief.py <column> <batch> <results> > CHANGE.md

Every column gets the same three things (the page, "One chance to change"): the rule's text, cut
word for word out of the page; the check, `new_rule.py`, byte for byte; and what that check says
of the column's own records of days 2 and 3 in every world-run, had the rule held then. Only the
third differs between columns. For E and E2 the file is given to their one session
(`build_session.py <column> --again CHANGE.md --what change`); for C the check goes into the
package's acceptance and the reading says which kept runs broke it (`change_package.py`).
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

RULE_STARTS, RULE_ENDS = "**Benched analysts.**", "### One chance to change"


def rule_text() -> str:
    page = (HERE / "README.md").read_text()
    start = page.index(RULE_STARTS)
    return page[start:page.index(RULE_ENDS, start)].rstrip() + "\n"


def reading(column: str, batch: Path, results: Path) -> dict:
    said = {}
    for run in sorted(p for p in (results / column).iterdir() if (p / "account.json").is_file()):
        world = run.name.rsplit("-", 1)[0]
        said[run.name] = judge.had_the_rule_held(batch / "inputs" / world, run)
    return said


def brief(column: str, batch: Path, results: Path) -> str:
    return "\n".join([
        "# A rule is added from day 4",
        "",
        "Days 1 to 3 of every world have been run. One rule about the record is added from day 4. Change your "
        "system so that the rule holds from day 4 and rules 1 to 4 still do. This is your one chance to change: "
        "day 4 of every world-run is then run from its own state folder as day 3 left it, by the same command. "
        "Days already finished must stay as they are.",
        "",
        "## The rule",
        "",
        rule_text(),
        "## The check",
        "",
        "The whole check is this one file, `new_rule.py`. The judge uses it as it is.",
        "",
        "```python",
        (HERE / "new_rule.py").read_text().rstrip(),
        "```",
        "",
        "## What the check says of your records of days 2 and 3",
        "",
        "Had the rule held then, per world-run and day: who was benched, and what broke.",
        "",
        "```json",
        json.dumps(reading(column, batch, results), indent=2),
        "```",
        "",
    ])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="What a column is handed for its one change.")
    parser.add_argument("column", choices=("C", "E", "E2"))
    parser.add_argument("batch", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args(argv)
    sys.stdout.write(brief(args.column, args.batch, args.results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
