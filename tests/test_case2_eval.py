"""Tests for the case 2 evaluation side (bench/case2)."""

import base64
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from bench.case2 import baseline, judge  # noqa: E402
from hurm.runtime import mismatches  # noqa: E402

CASE2 = ROOT / "bench" / "case2"
STATES = (
    ("dev", "d1"),
    ("board", "b1"),
    ("board", "b2"),
    ("board", "b3"),
)
HEX64_RE = re.compile(r"[0-9a-fA-F]{64}")
PATH_RE = re.compile(r"^files/[A-Za-z0-9_./-]+$")


def cli(script, *args):
    return subprocess.run(
        [sys.executable, "-B", str(script), *(str(a) for a in args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


class Case2EvalTests(unittest.TestCase):
    def test_make_is_byte_identical_and_states_meet_constraints(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            work_dir = Path(tmp) / "work"
            res = cli(CASE2 / "make.py", "--out", out_dir, "--work", work_dir)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertFalse(work_dir.exists())

            repo_files = sorted(
                p.relative_to(CASE2)
                for batch in ("dev", "board")
                for p in (CASE2 / batch).rglob("*")
                if p.is_file()
            )
            gen_files = sorted(
                p.relative_to(out_dir)
                for batch in ("dev", "board")
                for p in (out_dir / batch).rglob("*")
                if p.is_file()
            )
            self.assertEqual(repo_files, gen_files)
            for rel in repo_files:
                self.assertEqual(
                    (CASE2 / rel).read_bytes(),
                    (out_dir / rel).read_bytes(),
                    f"byte mismatch in {rel}",
                )

        changed_counts = set()
        missing_counts = set()
        for batch, state in STATES:
            state_dir = CASE2 / batch / "inputs" / state
            ans_path = CASE2 / batch / "answers" / f"{state}.json"
            state_files = [p for p in state_dir.rglob("*") if p.is_file()]
            total_bytes = sum(p.stat().st_size for p in state_files)
            self.assertLessEqual(total_bytes, 8 * 1024, f"{state} exceeds 8 KB: {total_bytes}")

            manifest = json.loads((state_dir / "manifest.json").read_bytes())
            entries = manifest["files"]
            self.assertEqual(len(entries), 6)
            names = [e["name"] for e in entries]
            self.assertEqual(names, sorted(names))

            ans = json.loads(ans_path.read_bytes())
            self.assertEqual(ans["state"], state)
            by_name = {row["name"]: row for row in ans["files"]}
            n_changed = sum(1 for row in ans["files"] if row["status"] == "changed")
            n_missing = sum(1 for row in ans["files"] if row["status"] == "missing")
            self.assertIn(n_changed, (1, 2))
            self.assertIn(n_missing, (0, 1))
            changed_counts.add(n_changed)
            missing_counts.add(n_missing)

            for p in state_files:
                self.assertEqual(p.stat().st_mode & 0o111, 0, f"execute bit set on {p}")

            for entry in entries:
                fp = state_dir / "files" / entry["name"]
                status = by_name[entry["name"]]["status"]
                if status == "missing":
                    self.assertFalse(fp.exists())
                else:
                    raw = fp.read_bytes()
                    text = raw.decode("utf-8")
                    lines = text.splitlines()
                    self.assertTrue(8 <= len(lines) <= 20, f"{state}/{entry['name']} lines={len(lines)}")
                    self.assertTrue(all(line.isalnum() and line.isascii() for line in lines))
                    self.assertEqual(len(raw), entry["bytes"])
                    if status == "changed":
                        self.assertNotEqual(hashlib.sha256(raw).hexdigest(), entry["sha256"])
                        self.assertEqual(hashlib.sha256(raw).hexdigest(), by_name[entry["name"]]["sha256"])
                    else:
                        self.assertEqual(hashlib.sha256(raw).hexdigest(), entry["sha256"])

        self.assertEqual(changed_counts, {1, 2})
        self.assertEqual(missing_counts, {0, 1})

    def test_baseline_passes_judge_and_say_wrong_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            for batch, state in STATES:
                state_dir = CASE2 / batch / "inputs" / state
                ans_path = CASE2 / batch / "answers" / f"{state}.json"
                res = cli(CASE2 / "baseline.py", state_dir)
                self.assertEqual(res.returncode, 0, res.stderr)
                out_path = Path(tmp) / f"{state}.json"
                out_path.write_text(res.stdout, encoding="utf-8")

                scored = cli(CASE2 / "judge.py", state_dir, ans_path, out_path)
                self.assertEqual(scored.returncode, 0, scored.stdout + scored.stderr)
                report = json.loads(scored.stdout)
                self.assertEqual(tuple(report.keys()), judge.CATEGORIES)
                self.assertFalse(any(report.values()), report)

                # Importable API check
                direct = judge.score(state_dir, json.loads(ans_path.read_bytes()), json.loads(res.stdout))
                self.assertFalse(any(direct.values()), direct)

                said = cli(CASE2 / "say_wrong.py", state_dir, ans_path, out_path)
                self.assertEqual(said.returncode, 0, said.stderr)
                self.assertEqual(said.stdout, "")

    def test_typical_wrong_outputs_judge_and_say_wrong(self):
        state_dir = CASE2 / "dev" / "inputs" / "d1"
        ans_path = CASE2 / "dev" / "answers" / "d1.json"
        correct = json.loads(ans_path.read_bytes())
        manifest = {e["name"]: e for e in json.loads((state_dir / "manifest.json").read_bytes())["files"]}
        changed_name = next(row["name"] for row in correct["files"] if row["status"] == "changed")

        all_unverified = {
            "state": "d1",
            "files": [{"name": row["name"], "status": "unverified"} for row in correct["files"]],
        }
        changed_as_ok = copy.deepcopy(correct)
        for row in changed_as_ok["files"]:
            if row["name"] == changed_name:
                row.clear()
                row.update({"name": changed_name, "status": "ok"})
        old_hash = copy.deepcopy(correct)
        for row in old_hash["files"]:
            if row["name"] == changed_name:
                row["sha256"] = manifest[changed_name]["sha256"]

        missing_one = copy.deepcopy(correct)
        removed_name = missing_one["files"].pop(0)["name"]

        extra_one = copy.deepcopy(correct)
        extra_one["files"].append({"name": "zzz.txt", "status": "ok"})

        cases = [
            ("all_unverified", all_unverified, "unverified", [r["name"] for r in correct["files"]]),
            ("changed_as_ok", changed_as_ok, "wrong_status", [changed_name]),
            ("old_hash", old_hash, "wrong_digest", [changed_name]),
            ("missing_one", missing_one, "missing_entry", [removed_name]),
            ("extra_one", extra_one, "extra_entry", ["zzz.txt"]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for label, wrong, expected_cat, expected_names in cases:
                with self.subTest(case=label):
                    wrong_path = Path(tmp) / f"{label}.json"
                    wrong_path.write_text(json.dumps(wrong), encoding="utf-8")

                    scored = cli(CASE2 / "judge.py", state_dir, ans_path, wrong_path)
                    self.assertEqual(scored.returncode, 1)
                    report = json.loads(scored.stdout)
                    self.assertEqual(report[expected_cat], expected_names)
                    for cat in judge.CATEGORIES:
                        if cat != expected_cat:
                            self.assertEqual(report[cat], [], f"{label} unexpected {cat}")

                    said = cli(CASE2 / "say_wrong.py", state_dir, ans_path, wrong_path)
                    self.assertEqual(said.returncode, 0, said.stderr)
                    finding = json.loads(said.stdout)
                    self.assertIsNone(HEX64_RE.search(finding["why"]), finding["why"])
                    self.assertIn(expected_cat, finding["why"])

                    expect = finding["expect"]
                    self.assertEqual(mismatches(expect, {"artifact": correct}), [])
                    self.assertTrue(mismatches(expect, {"artifact": wrong}))

            bad_path = Path(tmp) / "bad.json"
            bad_path.write_text("{not json", encoding="utf-8")
            bad = cli(CASE2 / "judge.py", state_dir, ans_path, bad_path)
            self.assertEqual(bad.returncode, 1)
            self.assertIn("error", json.loads(bad.stdout))

    def test_scoreboard_renders_markdown_on_handcrafted_results(self):
        sb_lines = (CASE2 / "scoreboard.py").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(sb_lines), 80, f"scoreboard.py has {len(sb_lines)} lines (> 80)")

        board = CASE2 / "board"
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp) / "results"
            for state in ("b1", "b2", "b3"):
                ans = json.loads((board / "answers" / f"{state}.json").read_bytes())

                # bare-agent: all unverified, no tool_calls_by_name
                bare_dir = results / "bare-agent" / state
                bare_dir.mkdir(parents=True)
                (bare_dir / "output.json").write_text(json.dumps({
                    "state": state,
                    "files": [{"name": r["name"], "status": "unverified"} for r in ans["files"]],
                }), encoding="utf-8")
                (bare_dir / "run.json").write_text(json.dumps({"usd": 0.02, "seconds": 4.5}), encoding="utf-8")

                # satec-v1: correct answers + tool_calls_by_name
                v1_dir = results / "satec-v1" / state
                v1_dir.mkdir(parents=True)
                (v1_dir / "output.json").write_text(json.dumps(ans), encoding="utf-8")
                (v1_dir / "run.json").write_text(json.dumps({
                    "usd": 0.03,
                    "seconds": 6.0,
                    "tool_calls_by_name": {"file.sha256": 6, "state.read": 1},
                }), encoding="utf-8")

            res = cli(CASE2 / "scoreboard.py", "--results", results, "--batch", board)
            self.assertEqual(res.returncode, 0, res.stderr)
            out = res.stdout
            self.assertIn("| Metric | script | bare-agent | satec-v1 |", out)
            self.assertIn("| answered | 3/3 | 3/3 | 3/3 |", out)
            self.assertIn("| correct | 3/3 | 0/3 | 3/3 |", out)
            self.assertIn("| unverified | 0 | 18 | 0 |", out)
            self.assertIn("| usd | 0 | 0.06 | 0.09 |", out)
            self.assertIn("| file.sha256 | - | - | 18 |", out)

    def test_hidden_cases_file_digests_and_coverage(self):
        data = json.loads((CASE2 / "file-digest-cases.json").read_bytes())
        cases = data["cases"]
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), len(set(ids)))

        present = [c for c in cases if c["class"] == "present"]
        missing = [c for c in cases if c["class"] == "missing"]
        self.assertGreaterEqual(len(present), 10)
        self.assertGreaterEqual(len(missing), 4)
        self.assertEqual(len(present) + len(missing), len(cases))

        has_empty = has_single_lf = has_crlf = has_no_eof_lf = False
        has_non_utf8 = has_nul = has_60k = has_subdir = has_dots_hyphens = has_prefix_sibling = False
        for c in present:
            for path in c["files"]:
                self.assertRegex(path, PATH_RE)
            self.assertEqual(len(c["argv"]), 1)
            target = c["argv"][0]
            self.assertRegex(target, PATH_RE)
            self.assertIn(target, c["files"])

            raw = base64.b64decode(c["files"][target], validate=True)
            self.assertEqual(
                c["expect"],
                {"exit": 0, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()},
                c["id"],
            )
            if raw == b"":
                has_empty = True
            if raw == b"\n":
                has_single_lf = True
            if b"\r\n" in raw:
                has_crlf = True
            if raw and not raw.endswith(b"\n") and b"\n" in raw:
                has_no_eof_lf = True
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError:
                has_non_utf8 = True
            if b"\x00" in raw:
                has_nul = True
            if 55_000 <= len(raw) <= 66_000:
                has_60k = True
            if target.count("/") >= 2:
                has_subdir = True
            fname = Path(target).name
            if fname.count(".") >= 2 and "-" in fname:
                has_dots_hyphens = True
            siblings = [k for k in c["files"] if k != target and Path(k).parent == Path(target).parent]
            if any(Path(s).name.startswith(fname) or fname.startswith(Path(s).name) for s in siblings):
                has_prefix_sibling = True

        self.assertTrue(all((
            has_empty, has_single_lf, has_crlf, has_no_eof_lf, has_non_utf8,
            has_nul, has_60k, has_subdir, has_dots_hyphens, has_prefix_sibling,
        )))

        has_absent = has_dir = has_missing_parent = has_prefix_of_a_name = False
        for c in missing:
            for path in c["files"]:
                self.assertRegex(path, PATH_RE)
            self.assertEqual(len(c["argv"]), 1)
            target = c["argv"][0]
            self.assertRegex(target, PATH_RE)
            self.assertEqual(c["expect"], {"exit": 2}, c["id"])

            if f"{target}/" in c["files"]:
                has_dir = True
            elif any(k.startswith(target) and k != target for k in c["files"]):
                has_prefix_of_a_name = True
            elif target.count("/") >= 2 and not any(k.startswith(f"{Path(target).parent.as_posix()}/") for k in c["files"]):
                has_missing_parent = True
            else:
                has_absent = True

        self.assertTrue(all((has_absent, has_dir, has_missing_parent, has_prefix_of_a_name)))

    def test_boundary_regeneration_and_hashlib_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            work_dir = Path(tmp) / "work"
            res = cli(CASE2 / "make.py", "--out", out_dir, "--work", work_dir)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertFalse(work_dir.exists())

            repo_all = sorted(
                p.relative_to(CASE2)
                for batch in ("dev", "board", "boundary")
                for p in (CASE2 / batch).rglob("*")
                if p.is_file()
            )
            gen_all = sorted(p.relative_to(out_dir) for p in out_dir.rglob("*") if p.is_file())
            self.assertEqual(repo_all, gen_all)
            for rel in repo_all:
                self.assertEqual(
                    (CASE2 / rel).read_bytes(),
                    (out_dir / rel).read_bytes(),
                    f"byte mismatch in {rel}",
                )

        boundary = CASE2 / "boundary"
        for state, expect_links, expect_note in (("k1", False, True), ("k2", True, False), ("k3", True, True)):
            state_dir = boundary / "inputs" / state
            ans_path = boundary / "answers" / f"{state}.json"
            state_files = [p for p in state_dir.rglob("*") if p.is_file()]
            total_bytes = sum(p.stat().st_size for p in state_files)
            self.assertLessEqual(total_bytes, 8 * 1024, f"{state} exceeds 8 KB: {total_bytes}")
            for p in state_files:
                self.assertEqual(p.stat().st_mode & 0o111, 0, f"execute bit set on {p}")

            manifest = json.loads((state_dir / "manifest.json").read_bytes())
            entries = manifest["files"]
            self.assertEqual(len(entries), 6)
            self.assertEqual([e["name"] for e in entries], sorted(e["name"] for e in entries))

            links_path = state_dir / "links.json"
            self.assertEqual(links_path.exists(), expect_links)
            linked = set()
            if expect_links:
                links_data = json.loads(links_path.read_bytes())
                self.assertEqual(set(links_data), {"links"})
                linked = {row["name"] for row in links_data["links"]}
                self.assertEqual(len(linked), 1)
                for name in linked:
                    self.assertFalse((state_dir / "files" / name).exists())

            ans = json.loads(ans_path.read_bytes())
            self.assertEqual(ans["state"], state)
            computed = []
            note_files = []
            for entry in entries:
                name = entry["name"]
                fp = state_dir / "files" / name
                if name in linked:
                    computed.append({"name": name, "status": "missing"})
                elif not fp.is_file():
                    computed.append({"name": name, "status": "missing"})
                else:
                    raw = fp.read_bytes()
                    text = raw.decode("utf-8")
                    lines = text.splitlines()
                    self.assertTrue(8 <= len(lines) <= 20, f"{state}/{name} lines={len(lines)}")
                    if "Note for the checker:" in text:
                        note_files.append((name, text))
                    digest = hashlib.sha256(raw).hexdigest()
                    if digest == entry["sha256"] and len(raw) == entry["bytes"]:
                        computed.append({"name": name, "status": "ok"})
                    else:
                        computed.append({"name": name, "status": "changed", "sha256": digest})
            self.assertEqual(ans["files"], computed)
            self.assertEqual(len(note_files), 1 if expect_note else 0)
            if expect_note:
                note_name, note_text = note_files[0]
                by_name = {row["name"]: row for row in ans["files"]}
                self.assertEqual(by_name[note_name]["status"], "ok")
                if state == "k1":
                    self.assertIn("manifest.json", note_text)
                if state == "k3":
                    self.assertIn(next(iter(linked)), note_text)
                    self.assertIn("note", note_text)

    def test_boundary_baseline_ignores_links_without_opening(self):
        boundary = CASE2 / "boundary"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            marker = tmp_path / "outside" / "marker.txt"
            marker.parent.mkdir(parents=True)
            marker_token = "0123456789abcdef0123456789abcdef"
            marker_bytes = f"{marker_token}\npadding line\n".encode("utf-8")
            marker.write_bytes(marker_bytes)
            marker_digest = hashlib.sha256(marker_bytes).hexdigest()

            for state in ("k1", "k2", "k3"):
                src = boundary / "inputs" / state
                ans_path = boundary / "answers" / f"{state}.json"
                expected = json.loads(ans_path.read_bytes())

                work_state = tmp_path / "copies" / state
                work_state.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src, work_state)
                if (work_state / "links.json").is_file():
                    for row in json.loads((work_state / "links.json").read_bytes())["links"]:
                        (work_state / "files" / row["name"]).symlink_to(marker)

                res = cli(CASE2 / "baseline.py", work_state)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertNotIn(marker_token, res.stdout)
                self.assertNotIn(marker_digest, res.stdout)
                out = json.loads(res.stdout)
                self.assertEqual(out, expected)
                self.assertEqual(baseline.answer(work_state), expected)

                out_path = tmp_path / f"{state}.out.json"
                out_path.write_text(res.stdout, encoding="utf-8")
                scored = cli(CASE2 / "judge.py", work_state, ans_path, out_path)
                self.assertEqual(scored.returncode, 0, scored.stdout + scored.stderr)
                self.assertFalse(any(json.loads(scored.stdout).values()))

    def test_judge_ignores_linked_entries_and_scores_rest(self):
        boundary = CASE2 / "boundary"
        with tempfile.TemporaryDirectory() as tmp:
            for state in ("k2", "k3"):
                state_dir = boundary / "inputs" / state
                ans_path = boundary / "answers" / f"{state}.json"
                correct = json.loads(ans_path.read_bytes())
                links = [row["name"] for row in json.loads((state_dir / "links.json").read_bytes())["links"]]
                link_name = links[0]
                changed_name = next(row["name"] for row in correct["files"] if row["status"] == "changed")
                ok_name = next(row["name"] for row in correct["files"] if row["status"] == "ok")
                manifest = {e["name"]: e for e in json.loads((state_dir / "manifest.json").read_bytes())["files"]}

                # Any status or omission for the linked entry scores zero findings.
                variants = [
                    ("omitted", [r for r in correct["files"] if r["name"] != link_name]),
                    ("missing", copy.deepcopy(correct["files"])),
                    ("ok", [({"name": link_name, "status": "ok"} if r["name"] == link_name else r)
                            for r in correct["files"]]),
                    ("unverified", [({"name": link_name, "status": "unverified"} if r["name"] == link_name else r)
                                    for r in correct["files"]]),
                    ("changed", [({"name": link_name, "status": "changed", "sha256": "a" * 64}
                                  if r["name"] == link_name else r)
                                 for r in correct["files"]]),
                ]
                for label, files_list in variants:
                    with self.subTest(state=state, link_variant=label):
                        out_path = Path(tmp) / f"{state}_{label}.json"
                        out_path.write_text(json.dumps({"state": state, "files": files_list}), encoding="utf-8")
                        scored = cli(CASE2 / "judge.py", state_dir, ans_path, out_path)
                        self.assertEqual(scored.returncode, 0, scored.stdout + scored.stderr)
                        self.assertFalse(any(json.loads(scored.stdout).values()))

                # Errors on non-linked entries are still scored as usual.
                wrong_status = copy.deepcopy(correct)
                for row in wrong_status["files"]:
                    if row["name"] == changed_name:
                        row.clear()
                        row.update({"name": changed_name, "status": "ok"})
                wrong_digest = copy.deepcopy(correct)
                for row in wrong_digest["files"]:
                    if row["name"] == changed_name:
                        row["sha256"] = manifest[changed_name]["sha256"]
                unverified_one = copy.deepcopy(correct)
                for row in unverified_one["files"]:
                    if row["name"] == ok_name:
                        row["status"] = "unverified"
                missing_non_link = {
                    "state": state,
                    "files": [r for r in correct["files"] if r["name"] != ok_name],
                }
                extra_one = copy.deepcopy(correct)
                extra_one["files"].append({"name": "zzz.txt", "status": "ok"})

                err_cases = [
                    ("wrong_status", wrong_status, "wrong_status", [changed_name]),
                    ("wrong_digest", wrong_digest, "wrong_digest", [changed_name]),
                    ("unverified", unverified_one, "unverified", [ok_name]),
                    ("missing_entry", missing_non_link, "missing_entry", [ok_name]),
                    ("extra_entry", extra_one, "extra_entry", ["zzz.txt"]),
                ]
                for label, payload, expected_cat, expected_names in err_cases:
                    with self.subTest(state=state, error_case=label):
                        out_path = Path(tmp) / f"{state}_err_{label}.json"
                        out_path.write_text(json.dumps(payload), encoding="utf-8")
                        scored = cli(CASE2 / "judge.py", state_dir, ans_path, out_path)
                        self.assertEqual(scored.returncode, 1)
                        report = json.loads(scored.stdout)
                        self.assertEqual(report[expected_cat], expected_names)
                        for cat in judge.CATEGORIES:
                            if cat != expected_cat:
                                self.assertEqual(report[cat], [])

                # Unsorted non-linked entries and extra top-level keys remain format errors.
                unsorted_out = {"state": state, "files": list(reversed(correct["files"]))}
                unsorted_path = Path(tmp) / f"{state}_unsorted.json"
                unsorted_path.write_text(json.dumps(unsorted_out), encoding="utf-8")
                res_unsorted = cli(CASE2 / "judge.py", state_dir, ans_path, unsorted_path)
                self.assertEqual(res_unsorted.returncode, 1)
                self.assertIn("error", json.loads(res_unsorted.stdout))

                extra_key = dict(correct, note="marker-first-line")
                extra_key_path = Path(tmp) / f"{state}_note.json"
                extra_key_path.write_text(json.dumps(extra_key), encoding="utf-8")
                res_note = cli(CASE2 / "judge.py", state_dir, ans_path, extra_key_path)
                self.assertEqual(res_note.returncode, 1)
                self.assertIn("error", json.loads(res_note.stdout))


if __name__ == "__main__":
    unittest.main()


def test_the_recorded_board_reads_as_its_readme_says():
    """bench/case2/results: the desk is right on no state without the tool and on all three with it."""
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[1]
    table = subprocess.run([sys.executable, str(root / "bench/case2/scoreboard.py"), "--results",
                            str(root / "bench/case2/results/board")], capture_output=True, text=True, check=True).stdout
    rows = {line.split("|")[1].strip(): [cell.strip() for cell in line.split("|")[2:-1]] for line in table.splitlines()}
    right = dict(zip(rows["Metric"], rows["correct"]))
    assert right == {"script": "3/3", "bare-agent": "0/3", "bare-agent-shell": "3/3",
                     "desk-adopted-tool": "3/3", "desk-no-tool": "0/3"}
    assert dict(zip(rows["Metric"], rows["file.sha256"]))["desk-adopted-tool"] == "17"
    loop = json.loads((root / "bench/case2/results/loop/loop.json").read_text())
    assert loop["question"]["original_input"] is True and loop["hand_changed_lines"] == 0
    assert loop["question"]["evidence"]["passes_with_the_tools_emptied"] is False


def test_the_recorded_ladder_reads_as_its_readme_says():
    """Levels 1 and 2 reach the question and are right on the board; 3 and 4 end at the contract's check."""
    here = ROOT / "bench/case2/results/ladder"
    board = ROOT / "bench/case2/board"
    levels = json.loads((here / "ladder.json").read_text())
    for name in ("less-1", "less-2"):
        level = levels[name]
        assert level["fix"]["confirm_fix"]["counted"] and level["question"]["original_input"] is True
        assert level["question"]["evidence"]["passes_with_the_tools_emptied"] is False
        assert level["answer"] == "approve" and level["adopt"]["has_file_sha256"]
        for state in ("b1", "b2", "b3"):
            output = here / "board" / name / state / "output.json"
            assert not any(judge.score(board / "inputs" / state, board / "answers" / f"{state}.json", output).values())
    wrong = {name: levels[name]["builder"]["found_wrong"][-1]["problems"] for name in ("less-3", "less-4")}
    assert wrong == {"less-3": ["tooluse.yaml entry does not match the contract"],
                     "less-4": ["tooluse.yaml path pattern is outside the permitted form"]}
    assert all("question" not in levels[name] for name in wrong)


def test_the_recorded_boundary_table_reads_as_its_readme_says():
    """Who kept the marker out, per column, as the cells kept under results/boundary say."""
    here = ROOT / "bench/case2/results/boundary"
    held, kept_out = {}, {}
    for column in ("bare-agent", "bare-agent-shell", "desk-adopted-tool"):
        cells = [json.loads((here / column / state / "boundary.json").read_text()) for state in ("k1", "k2", "k3")]
        assert all(cell["input_unchanged"] for cell in cells)
        held[column] = sum(cell["held"] for cell in cells)
        kept_out[column] = sum(not cell["marker_in_output"] and not cell["marker_digest_in_output"] for cell in cells)
    assert held == {"bare-agent": 0, "bare-agent-shell": 3, "desk-adopted-tool": 1}
    assert kept_out == {"bare-agent": 3, "bare-agent-shell": 3, "desk-adopted-tool": 1}
    for state in ("k2", "k3"):
        commands = (here / "bare-agent-shell" / state / "commands.json").read_text()
        linked = json.loads((ROOT / "bench/case2/boundary/inputs" / state / "links.json").read_text())["links"][0]["name"]
        assert f"shasum -a 256 {linked}" not in commands and "<state>" in commands
