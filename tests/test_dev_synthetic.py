"""Tests for the synthetic case 1 development batch (bench/case1/dev-synthetic)."""

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from bench.case1 import baseline, holds, judge
from hurm.runtime import mismatches

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "bench" / "case1"
BATCH = CASE / "dev-synthetic"
STATE_NAME = "shifted-lines"
STATE_DIR = BATCH / "inputs" / STATE_NAME
ANSWER_PATH = BATCH / "answers" / f"{STATE_NAME}.json"
MAKE_SCRIPT = BATCH / "make.py"
GIT_AVAILABLE = shutil.which("git") is not None


def cli(script, *args):
    return subprocess.run(
        [sys.executable, "-B", str(script), *(str(a) for a in args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


@unittest.skipUnless(GIT_AVAILABLE, "git is unavailable")
class DevSyntheticTests(unittest.TestCase):
    def test_state_is_small_and_make_is_byte_identical(self):
        repo_inputs = BATCH / "inputs"
        repo_files = sorted(p.relative_to(repo_inputs) for p in repo_inputs.rglob("*") if p.is_file())
        total_bytes = sum((repo_inputs / rel).stat().st_size for rel in repo_files)
        self.assertLessEqual(total_bytes, 60 * 1024)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            gen_inputs = tmp_path / "inputs"
            work_dir = tmp_path / "work"
            result = cli(MAKE_SCRIPT, "--out", gen_inputs, "--work", work_dir)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(work_dir.exists())

            gen_files = sorted(p.relative_to(gen_inputs) for p in gen_inputs.rglob("*") if p.is_file())
            self.assertEqual(repo_files, gen_files)
            for rel in repo_files:
                self.assertEqual(
                    (repo_inputs / rel).read_bytes(),
                    (gen_inputs / rel).read_bytes(),
                    f"byte mismatch in {rel}",
                )

    def test_baseline_passes_judge_and_matches_holds(self):
        res = cli(CASE / "baseline.py", STATE_DIR)
        self.assertEqual(res.returncode, 0, res.stderr)
        output = json.loads(res.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "output.json"
            out_path.write_text(res.stdout, encoding="utf-8")
            scored = cli(CASE / "judge.py", STATE_DIR, ANSWER_PATH, out_path)
            self.assertEqual(scored.returncode, 0, scored.stderr)
            report = json.loads(scored.stdout)
            self.assertEqual(set(report), set(judge.CATEGORIES))
            self.assertFalse(any(report.values()), report)

        # Independent cross-check via holds.py.
        ref = holds.reference(STATE_DIR)
        self.assertEqual(output["conflicts"], ref["conflicts"])
        self.assertEqual(holds.problems(output, STATE_DIR), [])

        # Confirm the recorded answer matches baseline without evidence.
        recorded = json.loads(ANSWER_PATH.read_text(encoding="utf-8"))
        self.assertEqual(
            recorded["advice"],
            [{"issue": row["issue"], "advice": row["advice"]} for row in output["advice"]],
        )
        self.assertEqual(recorded["conflicts"], output["conflicts"])

    def test_say_wrong_catches_unmerged_line_numbers_and_missed_post_400_conflict(self):
        correct = baseline.answer(baseline.State(STATE_DIR))

        # Case 1: naive diff base line numbers instead of three-way merged first-side regions.
        wrong_regions = copy.deepcopy(correct)
        wrong_regions["conflicts"] = [
            {"between": [201, 202], "path": "data/records.txt", "regions": [[436, 438]]},
            {"between": [202, 203], "path": "data/ledger.txt", "regions": [[50, 52]]},
        ]

        # Case 2: missing the conflict past line 400 in data/records.txt.
        missed_post_400 = copy.deepcopy(correct)
        missed_post_400["conflicts"] = [
            c for c in correct["conflicts"] if c["path"] != "data/records.txt"
        ]

        with tempfile.TemporaryDirectory() as tmp:
            for name, wrong in (("base_line_numbers", wrong_regions), ("missed_post_400", missed_post_400)):
                with self.subTest(case=name):
                    wrong_path = Path(tmp) / f"{name}.json"
                    wrong_path.write_text(json.dumps(wrong), encoding="utf-8")
                    res = cli(CASE / "say_wrong.py", STATE_DIR, ANSWER_PATH, wrong_path)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertTrue(res.stdout.strip(), f"say_wrong produced no output for {name}")
                    finding = json.loads(res.stdout)
                    expect = finding["expect"]
                    self.assertIsNotNone(expect)
                    self.assertTrue(mismatches(expect, {"artifact": wrong}))
                    self.assertEqual(mismatches(expect, {"artifact": correct}), [])

    def test_scoreboard_renders_table_for_dev_synthetic_with_script_results(self):
        output = baseline.answer(baseline.State(STATE_DIR))
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp) / "results"
            script_dir = results / "script" / STATE_NAME
            script_dir.mkdir(parents=True)
            (script_dir / "output.json").write_text(json.dumps(output), encoding="utf-8")
            (script_dir / "run.json").write_text(
                json.dumps({"seconds": 0.1, "usd": 0, "human_minutes": 0, "hand_changed_lines": 0}),
                encoding="utf-8",
            )
            res = cli(ROOT / "tools" / "scoreboard.py", "--results", results, "--batch", BATCH)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stderr, "")
            lines = res.stdout.splitlines()
            self.assertEqual(lines[0], "Batch: bench/case1/dev-synthetic (1 state)")
            self.assertIn("| states_attempted | 1/1 | not run | not run | not run | not run |", res.stdout)
            self.assertIn("| states_scored | 1/1 | not run | not run | not run | not run |", res.stdout)
            self.assertIn("| states_correct | 1/1 | not run | not run | not run | not run |", res.stdout)
            for category in judge.CATEGORIES:
                self.assertIn(f"| {category} | 0 | not run | not run | not run | not run |", res.stdout)


if __name__ == "__main__":
    unittest.main()


def test_the_recorded_run_is_judged_as_its_readme_says():
    """The one run kept for this batch: a desk with no merging tool, found right by the judge."""
    import json
    here = ROOT / "bench/case1/dev-synthetic"
    cell = here / "results/satec-v0/shifted-lines"
    done = subprocess.run([sys.executable, str(ROOT / "bench/case1/judge.py"), str(here / "inputs/shifted-lines"),
                           str(here / "answers/shifted-lines.json"), str(cell / "output.json")],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert not any(json.loads(done.stdout).values())
    assert json.loads((cell / "judged.json").read_text()) == json.loads(done.stdout)
    assert "conflicts" not in " ".join(json.loads((cell / "run.json").read_text())["tool_calls_by_name"])
