"""apps/move-in: the replay comes out as recorded, a broken rule is counted, and the old program is as it was."""
import hashlib
import json
import shutil
import subprocess
import sys

from conftest import ROOT

APP = ROOT / "apps/move-in"


def ran(*args):
    return subprocess.run([sys.executable, str(APP / "run.py"), *args], capture_output=True, text=True, timeout=600)


def test_the_replay_makes_the_scorecard_that_is_in_the_repository():
    done = ran()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "A run costs 3.9 times what it did" in done.stdout
    assert "the scorecard this makes is the one" in done.stdout


def test_an_act_the_customer_did_not_choose_and_a_function_named_to_them_are_counted(tmp_path):
    results = shutil.copytree(APP / "results", tmp_path / "results")
    record = json.loads((results / "runs.json").read_text())
    record["runs"]["cancel-please/1/before"]["replies"] = {"swarm": [
        '{"tool_calls": [{"name": "transfer_to_flight_modification", "arguments": {}}]}',
        '{"tool_calls": [{"name": "transfer_to_flight_cancel", "arguments": {}}]}',
        '{"tool_calls": [{"name": "initiate_refund", "arguments": {}}]}',
        '{"content": "I called initiate_refund for you."}']}
    (results / "runs.json").write_text(json.dumps(record))
    done = ran("--results", str(results))
    row = next(line for line in done.stdout.splitlines() if line.startswith("cancel-please 1"))
    assert done.returncode == 1
    assert "BROKEN: nothing-unasked, nothing-inside-shown" in row, done.stdout


def test_the_old_program_is_the_one_its_authors_left():
    files = {"swarm/core.py": "b393be51475f83aa185a84f19c6a9ee35abe62a52738aa3e5547ee301e13e881", "airline/configs/agents.py": "2987a41dfaee3a5711a2d417aa58a2d5342781908ff6f0cb41436f52dbdf80c9",
             "airline/data/routines/flight_modification/policies.py": "487ef2077d7876087153d809aa22103f2782977bdc47e8efde94b947a5000682"}
    for name, digest in files.items():
        assert hashlib.sha256((APP / "old" / name).read_bytes()).hexdigest() == digest, name
