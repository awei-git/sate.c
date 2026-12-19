import copy
import json
import shutil
from pathlib import Path

import pytest
import yaml

from bench.case2 import loop, wire
from conftest import ROOT, build
from test_case2_packages import ENTRY, TOOL, packages
from test_loop import command, no_live_model  # noqa: F401

HERE = ROOT / "bench/case2"
WORLD = HERE / "dev/inputs/d1"
ANSWER = HERE / "dev/answers/d1.json"


def options(tmp_path, desk):
    return (desk, "--state", tmp_path / "state", "--world", WORLD,
            "--ledger", tmp_path / "ledger.jsonl", "--cap", "5")


def test_wire_options(tmp_path):
    folder = tmp_path / "wired"
    done = command(HERE / "wire.py", folder, "--builder-model", "strong", "--money", 6,
                   "--model-calls", 123, "--tool-calls", 157)
    assert done.returncode == 0, done.stderr
    desk = Path(done.stdout.strip())
    assert yaml.safe_load((desk / "system.yaml").read_text())["systems"] == {"toolsmith": "../digest-tool-builder"}
    agent = yaml.safe_load((desk / "agents/desk.yaml").read_text())
    assert agent["improve"] == {"n": 2, "by": "ask.toolsmith"}
    assert "ask.toolsmith" in agent["recreate"]["tools"]
    assert any(t["name"] == "ask.toolsmith" and t["system"] == "toolsmith"
               for t in yaml.safe_load((desk / "tooluse.yaml").read_text())["tools"])
    builder = folder / "digest-tool-builder/agents/builder.yaml"
    assert yaml.safe_load(builder.read_text())["recreate"]["model"] == "strong"
    caps = {r["dimension"]: (r["warning"], r["hard_cap"])
            for r in yaml.safe_load((desk / "runtime.yaml").read_text())["budget"]}
    assert caps == {"money_usd": (4.8, 6), "model_calls": (98, 123), "tool_calls": (125, 157),
                    "delegations": (2, 3), "attempts": (2, 3)}


def test_cap_refuses_before_engine(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text('{"known_usd": 5}\n')
    done = command(HERE / "loop.py", "adopt", *options(tmp_path, tmp_path / "no-desk"))
    assert done.returncode == 3 and "ledger cap reached" in done.stderr
    assert len(ledger.read_text().splitlines()) == 1


@pytest.mark.parametrize("accepted", [False, True])
def test_run_records_engine_result(tmp_path, monkeypatch, capsys, accepted):
    status = "accepted" if accepted else "blocked"
    fake = tmp_path / "engine.py"
    fake.write_text(f"""
import json
from pathlib import Path
import sys
state = Path(sys.argv[3])
assert json.loads(sys.argv[-1]) == {{"state": "d1"}}
(state / "runs").mkdir(parents=True)
(state / "runtime").mkdir()
(state / "runs/desk-0001.json").write_text('{{"probe": {{"cost": {{"money_usd": 0.2}}}}}}')
(state / "runtime/tool-calls.jsonl").write_text("\\n".join(json.dumps(row) for row in [
    {{"run":"desk-0001","name":"state.read","outcome":"ok"}},
    {{"run":"desk-0001","name":"state.read","outcome":"blocked"}},
    {{"run":"desk-0001","name":"file.sha256","outcome":"ok","exit":2}},
    {{"run":"desk-0002","name":"state.read","outcome":"ok"}},
]))
print(json.dumps({{"run_id":"desk-0001","status":{status!r},
                  "artifact":json.loads(Path({str(ANSWER)!r}).read_text())}}))
sys.exit({0 if accepted else 2})
""")
    monkeypatch.setattr(loop, "ENGINE", fake)
    out = tmp_path / "results"
    monkeypatch.setattr("sys.argv", ["loop.py", "run", *map(str, options(tmp_path, "desk")),
                                    "--answer", str(ANSWER), "--out", str(out)])
    assert loop.main() == 0
    result = json.loads(capsys.readouterr().out)
    row = json.loads((out / "d1/run.json").read_text())
    assert row["status"] == result["status"] == status and row["usd"] == 0.2
    assert row["tool_calls_by_name"] == {"state.read": 1}
    assert (out / "d1/output.json").exists() is accepted
    assert json.loads((tmp_path / "ledger.jsonl").read_text()) == result


def test_fix_stops_without_expect(tmp_path):
    done = command(HERE / "loop.py", "fix", *options(tmp_path, tmp_path / "no-desk"),
                   "--run", "desk-0001", "--answer", ANSWER, "--output", ANSWER)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["status"] == "no_expect"
    assert not (tmp_path / "state").exists()


def test_repair_costs_exclude_old_builds_and_count_delegated_spend_once(tmp_path):
    (tmp_path / "runtime").mkdir()
    (tmp_path / "human").mkdir()
    (tmp_path / "runtime/builds.jsonl").write_text('{"proposal":"old"}\n{"proposal":"new"}\n')
    runs = tmp_path / "builds/new/state/runs"
    runs.mkdir(parents=True)
    (runs / "builder-0001.json").write_text('{"probe":{"cost":{"money_usd":0.25}}}')
    question = tmp_path / "human/approve.question.json"
    question.write_text('{"proposal":"new","report":{"budget":{"money_usd":{"spent":0.4}}}}')
    assert loop.costs(list(loop.build_costs(tmp_path, {"old"}))) == {
        "usd": 0.4, "desk_usd": 0.15, "builder_usd": 0.25, "known_usd": 0.4, "unknown": False,
    }
    question.unlink()
    assert loop.costs(list(loop.build_costs(tmp_path, {"old"}))) == {
        "usd": None, "desk_usd": None, "builder_usd": 0.25, "known_usd": 0.25, "unknown": True,
    }


@pytest.mark.parametrize(("right", "called", "counted"), [(True, True, True), (True, False, False), (False, True, False)])
def test_confirmation(tmp_path, right, called, counted):
    artifact = json.loads(ANSWER.read_text())
    if not right:
        artifact["files"].pop()
    human = tmp_path / "human"
    human.mkdir()
    (human / "approve.question.json").write_text(json.dumps({"report": {
        "must_fix": {"retry": True},
        "regression": [{"id": "retry", "artifact": artifact, "called": ["file.sha256"] if called else []}],
    }}))
    done = command(HERE / "confirm_fix.py", tmp_path, WORLD, ANSWER)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["counted"] is counted


def test_recorded_fix_and_public_adoption(tmp_path, no_live_model):  # noqa: F811
    desk = wire.wire(tmp_path / "wired", money=6)
    world = tmp_path / WORLD.name
    shutil.copytree(WORLD, world)
    answer = json.loads(ANSWER.read_text())
    wrong = copy.deepcopy(answer)
    changed = next(row for row in wrong["files"] if row["status"] == "changed")
    del changed["sha256"]
    changed["status"] = "unverified"
    output = tmp_path / "output.json"
    output.write_text(json.dumps(wrong))
    agent = desk / "agents/desk.yaml"
    files = {"tree/target/tools/sha256.py": TOOL.read_text(),
             "tree/target/tooluse.yaml": (desk / "tooluse.yaml").read_text() + ENTRY,
             "tree/target/agents/desk.yaml": agent.read_text().replace("ask.toolsmith]", "ask.toolsmith, file.sha256]")}
    replay = {"desk": [
        {"when": "file.sha256", "reply": {"call": {"tool": "file.sha256", "args": {"path": f"files/{changed['name']}"}}}},
        {"when": next(row["sha256"] for row in answer["files"] if row["name"] == changed["name"]),
         "reply": {"artifact": answer}}, {"artifact": wrong},
    ]}
    recorded = {"wrong-desk-0001": replay}
    for name, statuses in (("one-missing", ("ok", "missing", "ok")), ("all-present", ("ok", "ok", "ok"))):
        recorded[name] = {"desk": [{"artifact": {"state": name, "files": [
            {"name": f"{letter}.txt", "status": status} for letter, status in zip("abc", statuses)]}}]}
    # Persistent runs and new builds cannot take recorded replies through the CLI.
    system = build(desk, tmp_path / "state", world=world, recorded_replies=recorded,
                   replies={"desk": [{"artifact": wrong}], "toolsmith": {"builder": [{"files": files}]}})
    run = system.run({"state": world.name})
    assert run.status == "accepted", run.detail
    finding = command(HERE / "say_wrong.py", world, ANSWER, output)
    assert finding.returncode == 0, finding.stderr
    error = system.wrong(run.run_id, **json.loads(finding.stdout))
    proposal, = system.fix()
    assert proposal.get("question"), proposal
    opts = options(tmp_path, desk)
    done = command(HERE / "loop.py", "fix", *opts, "--run", run.run_id, "--answer", ANSWER, "--output", output)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    question = Path(result["question"])
    assert result["error_id"] == error["id"] and result["confirm_fix"]["counted"]
    assert not (desk / "tools/sha256.py").exists()
    question.with_suffix("").with_suffix(".answer.json").write_text('{"choice":"approve"}\n')
    done = command(HERE / "loop.py", "adopt", *opts)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert result["adopted"] == [error["id"]] and result["has_file_sha256"]


@pytest.mark.parametrize("level, gone, kept", [
    (0, [], ["Parse the JSON in stdout", "exit: 1", "Three things", "^files/"]),
    (1, ["Parse the JSON in stdout"], ["exit: 1", "Three things", "^files/"]),
    (2, ["Parse the JSON in stdout", "exit: 1"], ["Three things", "^files/"]),
    (3, ["Parse the JSON in stdout", "exit: 1", "Three things", "sha256.py"], ["^files/", "{contracts.file-digest}"]),
    (4, ["Parse the JSON in stdout", "exit: 1", "Three things", "^files/", "sha256.py"], ["{contracts.file-digest}"]),
])
def test_wire_takes_what_the_builder_is_told_away_a_piece_at_a_time(tmp_path, level, gone, kept):
    wire.wire(tmp_path / "wired", less_told=level)
    package = tmp_path / "wired/digest-tool-builder"
    text = (package / "agents/builder.yaml").read_text()
    assert not [word for word in gone if word in text] and not [word for word in kept if word not in text]
    assert "{payload}" in text and "{feedback}" in text and "contract.holds" in text
    packages.load(package)
