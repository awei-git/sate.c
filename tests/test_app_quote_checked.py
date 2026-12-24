"""apps/quote-checked: the replay comes out as recorded, and a quote that is not in the file is caught in both columns."""
import json
import shutil
import subprocess
import sys

import yaml
from conftest import ROOT

APP = ROOT / "apps/quote-checked"


def ran(*args):
    return subprocess.run([sys.executable, str(APP / "run.py"), *args], capture_output=True, text=True, timeout=300)


def test_the_replay_makes_the_page_that_is_in_the_repository():
    done = ran()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "with the check: 7 of 7 right, 3 of 3 refused, 0 of 22 citations wrong" in done.stdout
    assert "with the check: 29 of 36 right, 9 of 12 refused (3 ran out of steps), 0 of 142 citations wrong" in done.stdout
    assert "without it:     28 of 36 right, 6 of 12 refused (4 ran out of steps), 0 of 139 citations wrong" in done.stdout
    assert "this is no gain" in done.stdout
    assert done.stdout.count("the page this makes is the one") == 2


def test_a_quote_that_is_not_in_the_file_is_sent_back_with_the_check_and_counted_without_it(tmp_path):
    results = shutil.copytree(APP / "results", tmp_path / "results")
    runs = json.loads((results / "runs.json").read_text())
    made_up = json.dumps({"artifact": {"answer": "The last key.", "sources": [
        {"path": "src/itsdangerous/signer.py", "line": 236, "quote": "keys are never rotated"}]}})
    for check in ("on", "off"):
        runs[f"which-key-signs/{check}"]["replies"] = [made_up]
    (results / "runs.json").write_text(json.dumps(runs))
    done = ran("--round", "1", "--results", str(results))
    row = next(line for line in done.stdout.splitlines() if line.startswith("which-key-signs"))
    assert done.returncode == 1
    assert "WRONG, no answer given" in row and "WRONG, 1 cited, 1 wrong" in row, done.stdout
    assert "1 of 22 citations wrong" in done.stdout


def test_the_vendored_code_is_the_pinned_commit():
    code = APP / "repos/itsdangerous"
    assert (code / "LICENSE.txt").is_file()
    assert "The newest (last) key is used for signing" in (code / "src/itsdangerous/signer.py").read_text()


def test_what_the_second_round_rests_on_is_in_the_files():
    spec = yaml.safe_load((APP / "questions-2.yaml").read_text())
    repo = APP / spec["folder"]
    assert len(spec["questions"]) == 24 and sum(bool(q.get("unanswerable")) for q in spec["questions"]) == 6
    for q in spec["questions"]:
        if not q.get("unanswerable"):
            texts = [" ".join((repo / path).read_text().split()) for path in q["rests_on"]["path"]]
            assert any(" ".join(q["rests_on"]["words"].split()) in text for text in texts), q["id"]


def test_a_gain_needs_fewer_misquoting_answers_and_no_loss_of_right_ones():
    code = ("import run; rule = {'fewer_answers_with_a_wrong_citation': 5, 'right_answers_lost_under': 2}; "
            "side = lambda misquoting, right: {'misquoting': misquoting, 'right': right, 'refused': 10}; "
            "print([run.gain(rule, {'on': side(0, on), 'off': side(off, 30)})[0] for off, on in ((5, 29), (4, 30), (5, 28))])")
    done = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[True, False, False]", done.stderr


def test_a_line_that_is_no_line_is_a_wrong_citation_and_silence_is_no_refusal():
    code = ("import run; repo = run.HERE / 'repos/click'; "
            "cite = lambda line: run.look_up({'path': 'src/click/core.py', 'line': line, 'quote': 'sys.exit(1)'}, repo)['found']; "
            "said = lambda detail: run.judge({'unanswerable': True}, {'status': 'blocked', 'artifact': None, 'detail': detail}, repo)['right']; "
            "print([cite(n) for n in (-3, 0, True)], said('no artifact within 10 steps'), said('I searched and it is not there'))")
    done = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[None, None, None] False True", done.stderr
