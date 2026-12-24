"""apps/quote-checked: the replay comes out as recorded, and a quote that is not in the file is caught in both columns."""
import json
import shutil
import subprocess
import sys

from conftest import ROOT

APP = ROOT / "apps/quote-checked"


def ran(*args):
    return subprocess.run([sys.executable, str(APP / "run.py"), *args], capture_output=True, text=True, timeout=300)


def test_the_replay_makes_the_page_that_is_in_the_repository():
    done = ran()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "with the check: 7 of 7 right, 3 of 3 refused, 0 of 22 citations wrong" in done.stdout
    assert "the page this makes is the one" in done.stdout


def test_a_quote_that_is_not_in_the_file_is_sent_back_with_the_check_and_counted_without_it(tmp_path):
    results = shutil.copytree(APP / "results", tmp_path / "results")
    runs = json.loads((results / "runs.json").read_text())
    made_up = json.dumps({"artifact": {"answer": "The last key.", "sources": [
        {"path": "src/itsdangerous/signer.py", "line": 236, "quote": "keys are never rotated"}]}})
    for check in ("on", "off"):
        runs[f"which-key-signs/{check}"]["replies"] = [made_up]
    (results / "runs.json").write_text(json.dumps(runs))
    done = ran("--results", str(results))
    row = next(line for line in done.stdout.splitlines() if line.startswith("which-key-signs"))
    assert done.returncode == 1
    assert "WRONG, no answer given" in row and "WRONG, 1 cited, 1 wrong" in row, done.stdout
    assert "1 of 22 citations wrong" in done.stdout


def test_the_vendored_code_is_the_pinned_commit():
    code = APP / "repos/itsdangerous"
    assert (code / "LICENSE.txt").is_file()
    assert "The newest (last) key is used for signing" in (code / "src/itsdangerous/signer.py").read_text()
