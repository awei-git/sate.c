"""`python -m satec eval`: every recorded case in one offline run.

The command must find every case file the repository holds, report each one, and fail when a
recorded expectation is not met."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from satec import evals

HERE = Path(__file__).resolve().parents[1]


def _recorded():
    """What the repository holds, counted from the files, not from the runner."""
    n = {f"built/{d.name}": len(json.loads((d / "regression" / "cases.json").read_text())["cases"])
         for d in sorted((HERE / "examples" / "built").iterdir()) if (d / "regression").is_dir()}
    n["dupcharge"] = len(list((HERE / "examples" / "dupcharge" / "replay").glob("*.json")))
    n["architect"] = len(list((HERE / "architect" / "cases").glob("*.json")))
    return n


def test_every_case_runs_and_passes_from_the_command_line(tmp_path):
    report = tmp_path / "report.json"
    done = subprocess.run([sys.executable, "-m", "satec", "eval", "--json", str(report)], cwd=HERE,
                          capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    got = json.loads(report.read_text())
    assert got["passed"] == got["total"] == len(got["cases"])
    counts = {}
    for row in got["cases"]:
        counts[row["suite"]] = counts.get(row["suite"], 0) + 1
    for suite, n in _recorded().items():
        assert counts.get(suite) == n, (suite, counts.get(suite), n)
    assert counts["lifecycle"] >= 2
    assert done.stdout.count("PASS  ") == got["total"]
    assert done.stdout.rstrip().splitlines()[-1].split() == ["total", f"{got['total']}/{got['total']}", "ok"]


def test_a_recorded_run_that_no_longer_matches_fails(tmp_path, monkeypatch):
    dup = tmp_path / "dupcharge"
    shutil.copytree(evals.DUP, dup, ignore=shutil.ignore_patterns("__pycache__"))
    record = dup / "expected" / "first-time.json"
    rec = json.loads(record.read_text())
    rec["result"]["rounds"] = 2
    record.write_text(json.dumps(rec))
    monkeypatch.setattr(evals, "DUP", dup)
    rows = {r["case"]: r for r in evals.run_all(["dupcharge"], emit=lambda m: None)}
    assert not rows["first-time"]["passed"]
    assert "result differs from expected/first-time.json" in rows["first-time"]["detail"]
    assert all(r["passed"] for c, r in rows.items() if c != "first-time")
    assert evals.main(["--suite", "dupcharge"]) == 1


def test_an_unknown_suite_is_refused(capsys):
    with pytest.raises(SystemExit) as e:
        evals.main(["--suite", "nope"])
    assert e.value.code == 2
    assert "no suite nope" in capsys.readouterr().err
