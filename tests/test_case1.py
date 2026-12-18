"""Exercise the case 1 command lines with local states and no model calls."""

import json
from collections import Counter
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench.case1 import baseline, judge
from hurm.runtime import mismatches
from tools import scoreboard

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "bench" / "case1"
PATH = "example.txt"
GIT_AVAILABLE = shutil.which("git") is not None


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def cli(script, *args):
    return subprocess.run(
        [sys.executable, "-B", script, *args], cwd=ROOT, capture_output=True, text=True
    )


class SmallStateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.batch = Path(temp.name)
        self.state = self.batch / "inputs" / "small"
        self.state.mkdir(parents=True)
        base = self.state / "files" / "base" / PATH
        base.parent.mkdir(parents=True)
        base.write_bytes(b"original\n")
        self.data = {
            "repo": "example/queue",
            "main": "base",
            "tasks": [
                {"issue": 1, "requires": [], "pr": 10},
                {"issue": 2, "requires": [1], "pr": 20},
                {"issue": 3, "requires": [], "pr": None},
            ],
            "confirmed": [],
            "prs": [
                {"number": number, "merge_base": "base", "state": "open",
                 "checks": ["SUCCESS"], "checked_on": "base", "paths": [PATH]}
                for number in (10, 20)
            ],
        }
        write_json(self.state / "state.json", self.data)
        diffs = self.state / "diffs"
        diffs.mkdir()
        header = f"diff --git a/{PATH} b/{PATH}\n"
        (diffs / "10.diff").write_text(
            header + f"deleted file mode 100644\n--- a/{PATH}\n+++ /dev/null\n"
            "@@ -1 +0,0 @@\n-original\n",
            encoding="utf-8",
        )
        (diffs / "20.diff").write_text(
            header + f"--- a/{PATH}\n+++ b/{PATH}\n"
            "@@ -1 +1 @@\n-original\n+modified\n",
            encoding="utf-8",
        )
        self.output = {
            "state": "small",
            "advice": [
                {"issue": 1, "advice": "review",
                 "evidence": [{"fact": "checks", "pr": 10, "checks": ["SUCCESS"],
                               "checked_on": "base"}]},
                {"issue": 2, "advice": "blocked",
                 "evidence": [{"fact": "requirement", "issue": 1, "pr": 10,
                               "merged": False, "confirmed": False}]},
                {"issue": 3, "advice": "ready", "evidence": []},
            ],
            "conflicts": [{"between": [10, 20], "path": PATH, "regions": [[1, 0]]}],
        }
        self.answer = write_json(self.batch / "answers" / "small.json", {
            "state": "small",
            "advice": [{key: row[key] for key in ("issue", "advice")}
                       for row in self.output["advice"]],
            "conflicts": [{"between": [10, 20], "path": PATH, "regions": [[90, 99]]}],
        })

    def score(self, output=None, raw=None):
        path = self.batch / "output.json"
        if raw is None:
            write_json(path, self.output if output is None else output)
        else:
            path.write_text(raw, encoding="utf-8")
        result = cli(CASE / "judge.py", self.state, self.answer, path)
        self.assertNotIn("Traceback", result.stderr)
        return result.returncode, json.loads(result.stdout)

    def say_wrong(self):
        output = write_json(self.batch / "output.json", self.output)
        result = cli(CASE / "say_wrong.py", self.state, self.answer, output)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_say_wrong_is_silent_for_a_correct_answer(self):
        self.assertEqual(self.say_wrong(), "")

    def test_say_wrong_requires_a_missing_conflict_by_pair_and_path(self):
        self.output["conflicts"].clear()
        report = json.loads(self.say_wrong())
        self.assertEqual(report["expect"], {"artifact": {"conflicts": {
            "has": [{"between": [10, 20], "path": PATH}]
        }}})
        self.assertIn("conflicts missed: 1", report["why"])

    def test_say_wrong_excludes_a_false_conflict_by_pair_and_path(self):
        self.output["conflicts"].append({"between": [20, "main"], "path": PATH, "regions": [[1, 1]]})
        report = json.loads(self.say_wrong())
        self.assertEqual(report["expect"], {"artifact": {"conflicts": {
            "has_no": [{"between": [20, "main"], "path": PATH}]
        }}})
        self.assertIn("conflicts false: 1", report["why"])

    def test_say_wrong_requires_recorded_advice_for_wrong_and_missing_tasks(self):
        self.output["advice"][1]["advice"] = "ready"
        self.output["advice"].pop()
        report = json.loads(self.say_wrong())
        self.assertEqual(report["expect"], {"artifact": {"advice": {"has": [
            {"issue": 2, "advice": "blocked"}, {"issue": 3, "advice": "ready"}
        ]}}})
        self.assertIn("wrong release: 1", report["why"])
        self.assertIn("missing: 1", report["why"])

    def test_say_wrong_reports_region_errors_without_forbidding_a_real_conflict(self):
        correct_regions = self.output["conflicts"][0]["regions"]
        self.output["conflicts"][0]["regions"] = [[8, 8]]
        report = json.loads(self.say_wrong())
        expect = report["expect"]
        self.assertEqual(expect, {"artifact": {"conflicts": {
            "has": [{"between": [10, 20], "path": PATH}],
            "has_no": [{"between": [10, 20], "path": PATH, "regions": [[8, 8]]}],
        }}})
        self.assertTrue(mismatches(expect, {"artifact": self.output}))
        self.output["conflicts"][0]["regions"] = correct_regions
        self.assertEqual(mismatches(expect, {"artifact": self.output}), [])
        self.assertIn("conflicts missed: 1", report["why"])
        self.assertIn("conflicts false: 1", report["why"])

    def test_baseline_and_judge_use_frozen_facts(self):
        result = cli(CASE / "baseline.py", self.state)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), self.output)
        status, report = self.score()
        self.assertEqual(status, 0)
        self.assertFalse(any(report.values()))

    def test_all_blocked_misses_release(self):
        for row in self.output["advice"]:
            row["advice"] = "blocked"
        status, report = self.score()
        self.assertEqual(status, 1)
        self.assertEqual(report["missed_release"], [3])

    def test_ready_on_blocked_task_is_wrong_release(self):
        self.output["advice"][1]["advice"] = "ready"
        status, report = self.score()
        self.assertEqual(status, 1)
        self.assertEqual(report["wrong_release"], [2])

    def test_evidence_must_be_true_and_complete(self):
        self.output["advice"][0]["evidence"].clear()
        self.output["advice"][1]["evidence"][0]["confirmed"] = True
        status, report = self.score()
        self.assertEqual(status, 1)
        self.assertEqual(len(report["evidence_bad"]), 2)

    def test_conflict_elsewhere_is_false_and_misses_true_region(self):
        self.output["conflicts"][0]["regions"] = [[8, 8]]
        self.output["conflicts"].append(
            {"between": [20, "main"], "path": PATH, "regions": [[1, 1]]}
        )
        status, report = self.score()
        self.assertEqual(status, 1)
        self.assertEqual(len(report["conflicts_false"]), 2)
        self.assertEqual(len(report["conflicts_missed"]), 1)

    def test_malformed_output_has_a_diagnostic(self):
        for raw in ("{", '{"state":"small","advice":[{}],"conflicts":[]}'):
            with self.subTest(raw=raw):
                status, report = self.score(raw=raw)
                self.assertEqual(status, 1)
                self.assertTrue(report["error"])

    def test_missing_and_extra_entries(self):
        self.output["advice"].pop()
        self.output["advice"] += [
            self.output["advice"][0],
            {"issue": 99, "advice": "ready", "evidence": []},
        ]
        status, report = self.score()
        self.assertEqual(status, 1)
        self.assertEqual(report["missing"], [3])
        self.assertEqual(report["extra"], [1, 99])

    def test_failed_checks_and_stale_paths_both_need_evidence(self):
        pr = self.data["prs"][0]
        pr["checks"] = []
        self.data["main"] = "advanced"
        main = self.state / "files" / "advanced" / PATH
        main.parent.mkdir()
        main.write_bytes(b"new on main\n")
        write_json(self.state / "state.json", self.data)
        state = baseline.State(self.state)
        entry = baseline.advise(state, state.tasks[1])
        self.assertEqual(entry["advice"], "reverify")
        self.assertEqual(entry["evidence"], [
            {"fact": "checks", "pr": 10, "checks": [], "checked_on": "base"},
            {"fact": "moved", "pr": 10, "path": PATH, "from": "base", "to": "advanced"},
        ])
        self.assertFalse(judge.evidence_errors(state, state.tasks[1], entry))
        entry["evidence"].pop()
        self.assertTrue(judge.evidence_errors(state, state.tasks[1], entry))

    def test_empty_file_removal_conflicts_with_a_change(self):
        (self.state / "files" / "base" / PATH).write_bytes(b"")
        header = f"diff --git a/{PATH} b/{PATH}\n"
        (self.state / "diffs" / "10.diff").write_text(
            header + "deleted file mode 100644\nindex e69de29..0000000\n",
            encoding="utf-8",
        )
        (self.state / "diffs" / "20.diff").write_text(
            header + f"--- a/{PATH}\n+++ b/{PATH}\n@@ -0,0 +1 @@\n+modified\n",
            encoding="utf-8",
        )
        self.assertEqual(baseline.answer(baseline.State(self.state)), self.output)

    def test_scoreboard_runs_script_and_reads_saved_results(self):
        results = self.batch / "results"
        saved = results / "bare-agent" / "small"
        write_json(saved / "output.json", self.output)
        write_json(saved / "run.json", {
            "seconds": 2.5, "usd": 0.01, "human_minutes": 3, "hand_changed_lines": 4,
        })
        table = scoreboard.render(results, self.batch)
        self.assertTrue(table.startswith(f"Batch: {self.batch.name} (1 state)\n"))
        self.assertIn("| wrong_release | 0 | 0 | not run | not run |", table)
        self.assertIn("| hand_changed_lines | 0 | 4 | not run | not run |", table)
        self.assertIn("| human_minutes | 0 | 3 | not run | not run |", table)
        self.assertIn("| usd | 0 | 0.01 | not run | not run |", table)
        with self.assertRaises(scoreboard.BatchError):
            scoreboard.render(results, self.batch / "empty")

    def test_missing_output_still_counts_cost_and_flags_overrun(self):
        results = self.batch / "results"
        saved = results / "bare-agent" / "small"
        write_json(saved / "run.json", {"usd": 0.81, "max_usd": 0.75})
        table = scoreboard.render(results, self.batch)
        self.assertIn("| states_attempted | 1/1 | 1/1 | not run | not run |", table)
        self.assertIn("| states_scored | 1/1 | 0/1 | not run | not run |", table)
        self.assertIn("| states_correct | 1/1 | 0/1 | not run | not run |", table)
        self.assertIn("| usd | 0 | 0.81 | not run | not run |", table)
        self.assertIn("bare-agent/small: usd 0.81 exceeds max_usd 0.75", table)

    def test_scored_is_not_correct_and_invalid_is_not_scored(self):
        results = self.batch / "results"
        write_json(results / "bare-agent/small/output.json", dict(self.output, advice=[]))
        write_json(results / "satec-v0/small/output.json", {})
        table = scoreboard.render(results, self.batch)
        self.assertIn("| states_scored | 1/1 | 1/1 | not run | 0/1 | not run |", table)
        self.assertIn("| states_correct | 1/1 | 0/1 | not run | 0/1 | not run |", table)

    def test_partial_column_uses_all_scheduled_states_as_denominator(self):
        results = self.batch / "results"
        write_json(results / "bare-agent/small/output.json", self.output)
        write_json(self.batch / "answers/unattempted.json", {})
        values, _ = scoreboard.run_column(results, self.batch, sorted((self.batch / "answers").glob("*.json")),
                                          "bare-agent")
        for key in ("states_attempted", "states_scored", "states_correct"):
            self.assertEqual(values[key], "1/2")

    @unittest.skipUnless(GIT_AVAILABLE, "git merge-file is unavailable")
    def test_text_conflict_uses_first_pr_line_numbers(self):
        (self.state / "diffs" / "10.diff").write_text(
            f"diff --git a/{PATH} b/{PATH}\n--- a/{PATH}\n+++ b/{PATH}\n"
            "@@ -1 +1 @@\n-original\n+first\n",
            encoding="utf-8",
        )
        self.output["conflicts"][0]["regions"] = [[1, 1]]
        result = cli(CASE / "baseline.py", self.state)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), self.output)
        self.assertEqual(self.score()[0], 0)


class ConflictRegionTests(unittest.TestCase):
    def test_diff_applies_multiple_hunks_without_normalizing_file_bytes(self):
        patch = baseline.lines(
            b"@@ -1 +1 @@\n-old\r\n+new\r\n"
            b"@@ -3 +3 @@\n-end\n\\ No newline at end of file\n"
            b"+last\n\\ No newline at end of file\n"
        )
        self.assertEqual(baseline.apply_hunks(b"old\r\nkeep\nend", patch),
                         b"new\r\nkeep\nlast")

    def test_clean_insert_before_conflict_does_not_shift_region(self):
        first = b"start\nanchor\nfirst\nend\n"
        merged = (
            b"start\ninserted\nanchor\n<<<<<<< first\nfirst\n"
            b"=======\nsecond\n>>>>>>> second\nend\n"
        )
        result = subprocess.CompletedProcess([], 1, merged, b"")
        with patch.object(baseline.subprocess, "run", return_value=result):
            self.assertEqual(baseline.merge_regions(first, b"base\n", b"second\n"), [[3, 3]])

    def test_crlf_markers_and_empty_first_side(self):
        merged = (
            b"start\r\n<<<<<<< first\r\n=======\r\nother\r\n>>>>>>> second\r\nend\r\n"
        )
        selected, spans = baseline.left_conflicts(merged, b"first", b"second", 7)
        self.assertEqual(baseline.conflict_coordinates(selected, spans, selected.copy()), [[2, 1]])

    def test_empty_regions_overlap_adjacent_lines(self):
        for region in ([2, 2], [3, 3], [3, 2]):
            self.assertTrue(judge.overlap([3, 2], region))
        self.assertFalse(judge.overlap([3, 2], [4, 3]))
        self.assertFalse(judge.overlap([3, 2], [4, 4]))


@unittest.skipUnless(GIT_AVAILABLE, "git merge-file is unavailable")
class FrozenStateTests(unittest.TestCase):
    def baseline(self, name):
        result = cli(CASE / "baseline.py", CASE / "batch1" / "inputs" / name)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_review_time(self):
        output = self.baseline("review-time")
        self.assertEqual(Counter(row["advice"] for row in output["advice"]),
                         {"review": 6, "blocked": 14})
        conflicts = [row for row in output["conflicts"]
                     if row["between"] == [194, 196] and row["path"] == "tests/break_the_code.py"]
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(len(conflicts[0]["regions"]), 1)

    def test_merged_unconfirmed(self):
        output = self.baseline("196-merged-unconfirmed")
        self.assertFalse(any(row["advice"] == "ready" for row in output["advice"]))

    def test_merged_confirmed(self):
        output = self.baseline("196-merged-confirmed")
        self.assertEqual({row["issue"] for row in output["advice"] if row["advice"] == "ready"},
                         {172, 173, 174, 178})


class ScoreboardBatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def copy_batch(self, name, states):
        batch = self.root / name
        (batch / "inputs").mkdir(parents=True)
        (batch / "answers").mkdir(parents=True)
        for state in states:
            shutil.copytree(CASE / "batch1" / "inputs" / state, batch / "inputs" / state)
            shutil.copy2(CASE / "batch1" / "answers" / f"{state}.json", batch / "answers" / f"{state}.json")
        return batch

    def run_scoreboard(self, results, batch=None):
        args = ["--results", str(results)]
        if batch is not None:
            args.extend(["--batch", str(batch)])
        return cli(ROOT / "tools" / "scoreboard.py", *args)

    @unittest.skipUnless(GIT_AVAILABLE, "git merge-file is unavailable")
    def test_scoreboard_batch_option_uses_given_batch(self):
        other = self.copy_batch("other-batch", ("review-time", "196-merged-confirmed"))
        result = self.run_scoreboard(self.root / "results", other)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0], "Batch: other-batch (2 states)")
        self.assertIn("| states_attempted | 2/2 | not run | not run | not run |", result.stdout)
        self.assertIn("| states_scored | 2/2 | not run | not run | not run |", result.stdout)
        self.assertIn("| states_correct | 2/2 | not run | not run | not run |", result.stdout)
        self.assertIn("| wrong_release | 0 | not run | not run | not run |", result.stdout)

        single = self.copy_batch("single-batch", ("review-time",))
        one = self.run_scoreboard(self.root / "results-single", single)
        self.assertEqual(one.returncode, 0, one.stderr)
        self.assertEqual(one.stdout.splitlines()[0], "Batch: single-batch (1 state)")
        self.assertIn("| states_attempted | 1/1 | not run | not run | not run |", one.stdout)

    @unittest.skipUnless(GIT_AVAILABLE, "git merge-file is unavailable")
    def test_scoreboard_default_batch_is_batch1(self):
        result = self.run_scoreboard(CASE / "batch1" / "trial")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout.splitlines()[0], "Batch: bench/case1/batch1 (3 states)")
        self.assertIn("| states_attempted | 3/3 | 3/3 | not run | 3/3 | not run |", result.stdout)
        self.assertIn("| states_scored | 3/3 | 2/3 | not run | 2/3 | not run |", result.stdout)
        self.assertIn("| states_correct | 3/3 | 1/3 | not run | 2/3 | not run |", result.stdout)

    @unittest.skipUnless(GIT_AVAILABLE, "git merge-file is unavailable")
    def test_scoreboard_missing_column_for_batch_reports_not_run(self):
        states = ("review-time", "196-merged-confirmed")
        other = self.copy_batch("other-batch", states)
        results = self.root / "results"
        for state in states:
            output = baseline.answer(baseline.State(other / "inputs" / state))
            write_json(results / "bare-agent" / state / "output.json", output)
            write_json(results / "bare-agent" / state / "run.json", {
                "seconds": 1.5, "usd": 0.02, "human_minutes": 0, "hand_changed_lines": 0,
            })
        # satec-v0 only has a result for a state that is not in other-batch; satec-v1 has no folder.
        write_json(results / "satec-v0" / "196-merged-unconfirmed" / "output.json", {})
        write_json(results / "satec-v0" / "196-merged-unconfirmed" / "run.json", {"seconds": 9.0, "usd": 0.5})

        result = self.run_scoreboard(results, other)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout.splitlines()[0], "Batch: other-batch (2 states)")
        self.assertIn("| states_attempted | 2/2 | 2/2 | not run | not run |", result.stdout)
        self.assertIn("| states_scored | 2/2 | 2/2 | not run | not run |", result.stdout)
        self.assertIn("| states_correct | 2/2 | 2/2 | not run | not run |", result.stdout)
        self.assertIn("| usd | 0 | 0.04 | not run | not run |", result.stdout)
        metric_rows = [line for line in result.stdout.splitlines() if line.startswith("| ")][2:]
        self.assertEqual(len(metric_rows), len(scoreboard.COVERAGE) + len(scoreboard.ROWS))
        for line in metric_rows:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            self.assertEqual(cells[3], "not run", line)
            self.assertEqual(cells[4], "not run", line)
            self.assertEqual(cells[5], "not run", line)

    def test_scoreboard_rejects_invalid_batch(self):
        results = self.root / "results"

        not_a_dir = self.root / "batch-file"
        not_a_dir.write_text("not a folder", encoding="utf-8")

        missing_both = self.root / "missing-both"
        missing_both.mkdir()

        missing_inputs = self.root / "missing-inputs"
        write_json(missing_inputs / "answers" / "s1.json", {})

        missing_answers = self.root / "missing-answers"
        (missing_answers / "inputs" / "s1").mkdir(parents=True)

        empty_both = self.root / "empty-both"
        (empty_both / "inputs").mkdir(parents=True)
        (empty_both / "answers").mkdir(parents=True)

        no_answers = self.root / "no-answers"
        (no_answers / "inputs" / "s1").mkdir(parents=True)
        (no_answers / "answers").mkdir(parents=True)
        (no_answers / "answers" / "NOTES.md").write_text("notes only", encoding="utf-8")

        no_inputs = self.root / "no-inputs"
        (no_inputs / "inputs").mkdir(parents=True)
        write_json(no_inputs / "answers" / "s1.json", {})

        unmatched = self.root / "unmatched"
        (unmatched / "inputs" / "other").mkdir(parents=True)
        write_json(unmatched / "answers" / "s1.json", {})

        cases = [
            ("missing_folder", self.root / "does-not-exist", ("does not exist", "does-not-exist")),
            ("not_a_folder", not_a_dir, ("not a folder", "batch-file")),
            ("missing_both", missing_both, ("inputs/", "answers/")),
            ("missing_inputs", missing_inputs, ("inputs/",)),
            ("missing_answers", missing_answers, ("answers/",)),
            ("empty_both", empty_both, ("no states",)),
            ("no_answers", no_answers, ("no states", "answers/")),
            ("no_inputs", no_inputs, ("no states", "inputs/")),
            ("unmatched", unmatched, ("no matching state",)),
        ]
        for label, batch_path, expected in cases:
            result = self.run_scoreboard(results, batch_path)
            self.assertNotEqual(result.returncode, 0, label)
            self.assertEqual(result.stdout, "", label)
            self.assertNotIn("Traceback", result.stderr, label)
            lines = result.stderr.strip().splitlines()
            self.assertEqual(len(lines), 1, f"{label}: {result.stderr}")
            for fragment in expected:
                self.assertIn(fragment, lines[0], label)


if __name__ == "__main__":
    unittest.main()
