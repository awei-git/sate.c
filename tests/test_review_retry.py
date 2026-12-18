import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path.cwd() / "tests"))
from conftest import build, projects, recorded  # noqa: F401
from test_tree import TASK, TELLER, NOTE, OTHER_NAME, answer, change, case_world, run


ORIGINAL = {"long.txt": "one\ntwo\n"}


def assert_open_or_replays(system, error_id, case_id, package, tmp_path, replies):
    if system.hurm.runtime.logged("promoted"):
        answer(system)
        system.fix()
    open_ids = {error["id"] for error in system.hurm.runtime.open_errors()}
    if error_id not in open_ids:
        original_world = case_world(tmp_path / "replay", None, {"world": ORIGINAL})
        fresh = build(package, tmp_path / "replay-state", replies={}, world=original_world,
                      recorded_replies=replies)
        case = fresh.hurm.runtime.known_case(case_id)
        assert case
        replay = fresh.hurm.runtime.run_cases([case])[0]
        assert replay["passed"], replay


def test_deferred_fix_retries_the_failed_input(projects, tmp_path):
    """A tool that works only on the second version must not close the first error."""
    package = projects / "tree-target"
    world = case_world(tmp_path / "original", None, {"world": ORIGINAL})
    constant = change(projects, {"tree/target/tools/count.py": "print('counted 5')\n"})
    replies = {"teller": json.loads(json.dumps(TELLER)),
               "smith": {"smith": [{"files": change(projects, OTHER_NAME)}, {"files": constant}]}}
    system = build(package, tmp_path / "s", replies=replies, answers={}, world=world)
    out = system.run(dict(TASK))
    assert out.status == "blocked" and not system.hurm.runtime.logged("promoted")
    error_id = system.hurm.runtime.open_errors()[0]["id"]
    (world / "long.txt").write_text(NOTE["long.txt"])
    system.fix()
    assert_open_or_replays(system, error_id, "retry-" + error_id, package, tmp_path, recorded(package))


def test_said_wrong_retries_the_accepted_runs_input(projects, tmp_path):
    package = projects / "tree-target"
    world = case_world(tmp_path / "original", None, {"world": ORIGINAL})
    system = build(package, tmp_path / "s", replies={"teller": [{"artifact": {"lines": 2}}]}, world=world)
    out = system.run(dict(TASK))
    assert out.status == "accepted"
    case_id = "wrong-" + out.run_id
    replies = {**recorded(package), case_id: {"teller": [
        TELLER[0], {"when": "counted 5", "reply": {"artifact": {"lines": 5, "verified": True}}}]}}
    constant = change(projects, {"tree/target/tools/count.py": "print('counted 5')\n"})
    changed_world = case_world(tmp_path / "changed", None, {"world": NOTE})
    system = build(package, tmp_path / "s", replies={"smith": {"smith": [{"files": constant}]}},
                   world=changed_world, recorded_replies=replies)
    error = system.wrong(out.run_id, "The answer should identify a verified count.",
                         expect={"artifact": {"verified": True}})
    system.fix()
    assert_open_or_replays(system, error["id"], case_id, package, tmp_path, replies)


def test_retry_uses_saved_files_without_copying_current_files(projects, tmp_path):
    package = projects / "tree-target"
    world = case_world(tmp_path / "original", None, {"world": NOTE})
    count = change(projects, {"tree/target/tools/count.py": (
        "import sys\nfrom pathlib import Path\n"
        "assert not Path('extra.txt').exists()\n"
        "print('counted', len(Path(sys.argv[1]).read_text().splitlines()))\n"
    )})
    replies = {"teller": json.loads(json.dumps(TELLER)),
               "smith": {"smith": [{"files": change(projects, OTHER_NAME)}, {"files": count}]}}
    system = build(package, tmp_path / "s", replies=replies, world=world)
    assert system.run(dict(TASK)).status == "blocked"
    (world / "long.txt").write_text(ORIGINAL["long.txt"])
    (world / "extra.txt").write_text("added after the run")
    system.fix()
    assert system.hurm.runtime.logged("promoted")
    answer(system)
    assert system.fix()[0]["adopted"]
    assert not system.hurm.runtime.open_errors()
    fresh = build(package, tmp_path / "replay-state", replies={}, world=world)
    case = fresh.hurm.runtime.known_case("retry-e0001")
    assert case["world"] == NOTE
    assert fresh.hurm.runtime.run_cases([case])[0]["passed"]


@pytest.mark.parametrize("extra", ["executable", "oversized", "missing"])
def test_fix_without_saved_input_uses_current_world(projects, tmp_path, extra):
    world = case_world(tmp_path / "original", None, {"world": ORIGINAL})
    if extra == "executable":
        script = world / "extra.sh"
        script.write_text("#!/bin/sh\n")
        script.chmod(0o755)
    elif extra == "oversized":
        for name in ("extra-a", "extra-b"):
            (world / name).write_bytes(b"x" * (600 * 1024))
    replies = {"teller": json.loads(json.dumps(TELLER)),
               "smith": {"smith": [{"files": change(projects, OTHER_NAME)}, {"files": change(projects)}]}}
    system = build(projects / "tree-target", tmp_path / "s", replies=replies, world=world)
    out = system.run(dict(TASK))
    assert out.status == "blocked"
    runtime = system.hurm.runtime
    snapshot = runtime.dir / "inputs" / f"{out.run_id}.json"
    if extra == "missing":
        snapshot.unlink()
        snapshot.parent.rmdir()
    assert not list(snapshot.parent.glob(f"*{out.run_id}*"))
    (world / "long.txt").write_text(NOTE["long.txt"])
    calls = len(runtime.logged("builds"))
    decision, = system.fix()
    assert len(runtime.logged("builds")) == calls + 1
    assert runtime.logged("fixes")[-1]["original_input"] is False
    assert decision["original_input"] is False
    question = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert question["original_input"] is False
    answer(system)
    settled, = system.fix()
    assert settled["adopted"] and settled["original_input"] is False


def test_said_wrong_without_saved_input_uses_current_world(projects, tmp_path):
    world = case_world(tmp_path / "original", None, {"world": ORIGINAL})
    package = projects / "tree-target"
    system = build(package, tmp_path / "s", replies={"teller": [{"artifact": {"lines": 2}}]}, world=world)
    out = system.run(dict(TASK))
    assert out.status == "accepted"
    runtime = system.hurm.runtime
    (runtime.dir / "inputs" / f"{out.run_id}.json").unlink()
    (world / "long.txt").write_text(NOTE["long.txt"])
    replies = {**recorded(package), "wrong-" + out.run_id: recorded(package)["retry-e0001"]}
    system = build(package, tmp_path / "s", world=world, recorded_replies=replies,
                   replies={"smith": {"smith": [{"files": change(projects)}]}})
    error = system.wrong(out.run_id, "The answer should identify a verified count.",
                         expect={"artifact": {"lines": 5}})
    decision, = system.fix()
    assert decision["error"] == error["id"] and decision["original_input"] is False
    answer(system)
    assert system.fix()[0]["adopted"]
