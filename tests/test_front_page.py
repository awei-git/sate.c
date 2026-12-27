"""The table at the top of the README and docs/cases.md, held to the records. No model is called."""
import json
import re

import pytest
from conftest import ROOT

FRONT, INDEX = (ROOT / "README.md").read_text(), (ROOT / "docs/cases.md").read_text()
NAMES = [f"Case {n}" for n in range(1, 8)] + ["agent-limits", "tool-by-request", "quote-checked", "move-in", "swarm", "babyagi", "chatdev"]


def row(page: str, name: str) -> list:
    """The cells of the first row of a table whose first cell links `name`."""
    line = next(line for line in page.splitlines() if line.startswith(f"| [{name}]("))
    return [cell.strip() for cell in line.strip("|").split("|")]


def lines(path: str) -> list:
    return [json.loads(line) for line in (ROOT / path).read_text().splitlines() if line.strip()]


def usd(path: str) -> float:
    return sum(one.get("usd") or 0 for one in lines(path))


def record(path: str) -> dict:
    return json.loads((ROOT / path).read_text())


@pytest.mark.parametrize("name", NAMES)
def test_both_pages_give_the_same_spend(name):
    assert row(FRONT, name)[3] == row(INDEX, name)[3]


def test_every_case_and_experiment_has_a_row_in_both():
    there = {f"Case {at.name[4:]}" for at in (ROOT / "bench").glob("case*")} | {at.name for at in (ROOT / "apps").iterdir() if (at / "README.md").exists()}
    assert there <= set(NAMES)
    for page in (FRONT, INDEX):
        assert set(re.findall(r"^\| \[(Case \d|[a-z-]+)\]\(", page, re.M)) == set(NAMES)


def test_the_spend_is_what_the_ledgers_add_up_to():
    case3, case4 = usd("bench/case3/results/ledger.jsonl"), lines("bench/case4/results/ledger.jsonl")
    assert case4[0]["who"] == "carried/case3"
    two = "bench/case2/results"
    case2 = (sum(one["known_usd"] for part in ("loop", *(f"ladder/less-{n}" for n in range(1, 5))) for one in lines(f"{two}/{part}/ledger.jsonl"))
             + sum(json.loads(run.read_text()).get("usd") or 0 for run in (ROOT / two / "boundary").rglob("run.json"))
             + sum(json.loads(run.read_text())["known_usd"] for run in (ROOT / two / "boundary-confined").rglob("run.json")))
    said = {"Case 2": f"{case2:.2f}", "Case 3": f"{case3:.2f}", "Case 4": f"{sum(one['usd'] for one in case4[1:]):.1f}",
            "Case 6": f"{usd('bench/case6/results/ledger.jsonl') + usd('bench/case6/results/sql/round2/ledger.jsonl'):.1f}",
            "tool-by-request": f"{sum(record('apps/tool-by-request/results/live.json')['money_usd']) + sum(json.loads(at.read_text())['spent_usd'] for at in (ROOT / 'apps/tool-by-request/round2/results').glob('*.json')):.2f}"}
    assert {name: row(FRONT, name)[3] for name in said} == said


def test_what_came_out_is_what_the_records_say():
    desk, sql = (record(f"bench/case6/results/{of}/exam.json") for of in ("desk", "sql"))
    one = sql["by_question"]
    for page in (FRONT, INDEX):
        case6 = " ".join(row(page, "Case 6"))
        assert f"{desk['was']} → {desk['is']} of {desk['items']}" in case6 and f"{one['was']} → {one['is']} of {one['items']}" in case6
        limits = " ".join(row(page, "agent-limits"))
        runs = [run for run in record("apps/agent-limits/results/queue_watch-macos.json")["runs"] if run["what"] != "mend-it"]
        through = {of: sum(run["got_through"] for run in runs if run["column"] == of) for of in ("no limits", "default", "added")}
        assert (len(runs) // 3, through) == (140, {"no limits": 140, "default": 30, "added": 0})
        assert "140" in limits and "30 with the defaults, 0 with" in limits
        counted = " ".join(row(page, "quote-checked"))
        assert "0 of 142 with the check, 0 of 139 without" in counted
        assert all(said in (ROOT / "apps/quote-checked/README.md").read_text() for said in ("0 of 142 citations wrong", "0 of 139 citations wrong"))
        assert "39 → 39 of 45" in " ".join(row(page, "move-in")) and "39 of 45              39 of 45" in (ROOT / "apps/move-in/README.md").read_text()
