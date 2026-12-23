"""The command that stands in for `claude` when the engine works for case 3, 4 or 6: every call goes through the
ledger and its cap, and what the model said is passed on as it came. No model is called."""
import json
import os
import subprocess
import sys

from conftest import ROOT

from bench.case3 import call_model, run_package

CASE3 = ROOT / "bench" / "case3"


def fake_claude(folder, reply: dict, exit_code=0):
    """A file that stands in for `claude`: it prints REPLY and writes down nothing."""
    folder.mkdir()
    (folder / "reply.json").write_text(json.dumps(reply) + "\n")
    (folder / "claude").write_text(f'#!/bin/sh\necho "to the error stream" >&2\ncat "$(dirname "$0")/reply.json"\n'
                                   f"exit {exit_code}\n")
    (folder / "claude").chmod(0o755)
    return folder / "claude"


USAGE = {"input_tokens": 3, "output_tokens": 5, "cache_read_input_tokens": 7, "cache_creation_input_tokens": 11,
         "server_tool_use": {"n": 1}}


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def as_claude(keeper, fake, *argv):
    env = {**os.environ, "CASE3_KEEPER": keeper.address, "CASE3_REAL_CLAUDE": str(fake)}
    return subprocess.run([sys.executable, str(CASE3 / "run_package.py"), "--as-claude", *argv], env=env,
                          capture_output=True)


def test_the_command_in_place_of_claude_writes_the_ledger_and_passes_the_reply_on(tmp_path):
    ledger, transcript = tmp_path / "ledger.jsonl", tmp_path / "transcript.jsonl"
    fake = fake_claude(tmp_path / "fake", {"result": "the reply", "total_cost_usd": 0.0123, "usage": USAGE}, exit_code=0)
    keeper = run_package.Keeper(ledger, "C/d1-1", transcript)
    try:
        done = as_claude(keeper, fake, "-p", "the prompt", "--model", "m", "--tools", "")
        assert done.returncode == 0 and done.stdout == (tmp_path / "fake" / "reply.json").read_bytes()
        assert done.stderr == b"to the error stream\n"
        failing = fake_claude(tmp_path / "failing", {"is_error": True, "result": "no", "total_cost_usd": 0.5}, exit_code=3)
        done = as_claude(keeper, failing, "-p", "another")
        assert done.returncode == 3 and done.stdout == (tmp_path / "failing" / "reply.json").read_bytes()
    finally:
        keeper.close()
    first, second = lines(ledger)
    assert sorted(first) == ["at", "model", "ok", "seconds", "tokens", "usd", "who"]
    assert (first["who"], first["model"], first["usd"], first["ok"]) == ("C/d1-1/call1", call_model.MODEL, 0.0123, True)
    assert first["tokens"] == {key: USAGE[key] for key in call_model.TOKENS}
    assert (second["who"], second["usd"], second["ok"]) == ("C/d1-1/call2", 0.5, False)
    assert call_model.spent(ledger) == 0.5123 and keeper.usd == 0.5123
    assert [(t["who"], t["prompt"], t["text"]) for t in lines(transcript)] == [
        ("C/d1-1/call1", "the prompt", "the reply"), ("C/d1-1/call2", "another", None)]


def test_at_the_cap_the_command_in_place_of_claude_calls_nothing(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    call_model.note(ledger, {"who": "before", "usd": call_model.CAP_USD})
    fake = fake_claude(tmp_path / "fake", {"result": "the reply", "total_cost_usd": 0.0123})
    keeper = run_package.Keeper(ledger, "C/d1-1")
    try:
        done = as_claude(keeper, fake, "-p", "the prompt")
    finally:
        keeper.close()
    said = json.loads(done.stdout)
    assert done.returncode == 1 and said["is_error"] and "has reached" in said["result"] and done.stderr == b""
    assert len(lines(ledger)) == 1 and keeper.stopped and keeper.calls == 0


def test_a_call_that_never_reported_is_written_down_without_a_price(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    keeper = run_package.Keeper(ledger, "C/d1-1")
    assert keeper.answer({"op": "begin"}) == {"go": True, "n": 1}
    keeper.close()
    assert [(e["who"], e["usd"], e["ok"]) for e in lines(ledger)] == [("C/d1-1/call1", 0.0, False)]
