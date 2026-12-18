import json
import os
import subprocess
import sys
from argparse import Namespace

import pytest
import yaml

from bench.case1 import loop
from conftest import ROOT, case, world_for
from test_tool_builder import DESK_CASE, READ, said_wrong

CASE1 = ROOT / "bench" / "case1"
ENGINE = ROOT / "src" / "build_agentic_system.py"
MODEL_BLOCKED = "live model disabled for the recorded-reply test"


def command(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          capture_output=True, text=True, timeout=60)


@pytest.fixture
def no_live_model(tmp_path, monkeypatch):
    stub = tmp_path / "claude"
    stub.write_text(f"#!/bin/sh\necho '{MODEL_BLOCKED}' >&2\nexit 74\n")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")


def test_wire_sets_model_and_call_caps(tmp_path):
    folder = tmp_path / "wired"
    result = command(CASE1 / "wire.py", folder, "--builder-model", "strong",
                     "--model-calls", 123, "--tool-calls", 157, "--money", 6)
    assert result.returncode == 0, result.stderr
    builder = folder / "tool-builder" / "agents" / "builder.yaml"
    assert yaml.safe_load(builder.read_text())["recreate"]["model"] == "strong"
    runtime = folder / "queue-desk" / "runtime.yaml"
    caps = {row["dimension"]: (row["warning"], row["hard_cap"])
            for row in yaml.safe_load(runtime.read_text())["budget"]}
    assert caps["model_calls"] == (98, 123)
    assert caps["tool_calls"] == (125, 157)
    assert caps["money_usd"] == (4.8, 6)


def test_public_run_cannot_use_recorded_replies(tmp_path, no_live_model):
    folder = tmp_path / "wired"
    wired = command(CASE1 / "wire.py", folder)
    assert wired.returncode == 0, wired.stderr
    desk = folder / "queue-desk"
    original = case(desk, DESK_CASE)
    artifact = original["replies"]["desk"][-1]["artifact"]
    wrong = {"artifact": {**artifact, "conflicts": []}}
    world = world_for(desk, original, tmp_path / "w")
    world = world.rename(world.with_name(original["payload"]["state"]))
    state = tmp_path / "state"
    replay = tmp_path / "case.json"
    replies = {"desk": [READ, wrong]}
    replay.write_text(json.dumps({"payload": original["payload"], "replies": replies}))
    recorded_path = tmp_path / "replies.json"
    recorded_path.write_text(json.dumps({DESK_CASE: replies}))
    options = (desk, "--state", state, "--world", world, "--replies", recorded_path)

    run = command(ENGINE, *options, "--run", json.dumps(original["payload"]))
    assert run.returncode == 2, run.stderr
    assert MODEL_BLOCKED in json.loads(run.stdout)["detail"]

    replay_state = tmp_path / "replay-state"
    replayed = command(ENGINE, desk, "--state", replay_state, "--world", world,
                       "--replies", recorded_path, "--case", replay)
    assert replayed.returncode == 0, replayed.stderr
    output = json.loads(replayed.stdout)
    assert output["artifact"] == wrong["artifact"]
    assert output["probe"]["cost"]["money_usd"] == 0
    assert not (replay_state / "runs" / f"{output['run_id']}.json").exists()


def test_loop_confirms_and_adopts_a_recorded_repair(projects, tmp_path, no_live_model):
    # Prepare with the recorded-reply API because the public CLI cannot replay a persistent run
    # or the builder. All subsequent commands run against the same state through the public CLI.
    desk, system, error = said_wrong(projects, tmp_path, from_judge=True)
    proposal, = system.fix()
    assert proposal["question"]
    state, world = tmp_path / "s", system.hurm.world
    options = (desk, "--state", state, "--world", world)

    fixed = command(CASE1 / "loop.py", "fix", *options, "--run", error["run"],
                    "--answer", tmp_path / "answer.json", "--output", tmp_path / "output.json")
    assert fixed.returncode == 0, fixed.stderr
    assert len(fixed.stdout.splitlines()) == 1
    result = json.loads(fixed.stdout)
    question = state / "human" / f"{proposal['question']}.question.json"
    assert result["error_id"] == error["id"]
    assert result["question"] == str(question) and question.is_file()
    assert result["confirm_fix"]["counted"] is True
    assert result["cost"]["usd"] is None  # The candidate was prepared before this command.
    tool = desk / "tools" / "conflicts.py"
    assert not tool.exists()

    question.with_name(f"{proposal['question']}.answer.json").write_text('{"choice":"approve"}\n')
    adopted = command(CASE1 / "loop.py", "adopt", *options)
    assert adopted.returncode == 0, adopted.stderr
    assert json.loads(adopted.stdout)["adopted"] == [error["id"]]
    assert tool.is_file()


def test_run_saves_and_scores_a_recorded_engine_output(projects, tmp_path, monkeypatch, capsys):
    desk, system, error = said_wrong(projects, tmp_path, from_judge=True)
    state = tmp_path / "s"
    record = (state / "runs" / f"{error['run']}.json").read_text()

    def replayed(args, option, payload):
        assert option == "--run" and json.loads(payload) == {"state": args.world.name}
        return subprocess.CompletedProcess([], 0, record, "")

    monkeypatch.setattr(loop, "engine", replayed)
    out = tmp_path / "results"
    world = system.hurm.world
    loop.run(Namespace(desk=desk, state=state, world=world, answer=tmp_path / "answer.json", out=out))
    result = json.loads(capsys.readouterr().out)
    assert result["run_id"] == error["run"] and result["status"] == "accepted"
    assert result["counts"]["conflicts_missed"] == 1
    folder = out / world.name
    assert json.loads((folder / "output.json").read_text()) == json.loads(record)["artifact"]
    assert json.loads((folder / "run.json").read_text()) == result["cost"] == {
        "usd": 0, "seconds": json.loads(record)["probe"]["elapsed"],
    }
