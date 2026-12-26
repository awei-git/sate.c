"""The recorded baseline of noahshinn/reflexion: its seal, and the tape that stops at the first difference.

A replay needs the upstream checkout (docs/stage2/reflexion-archaeology.md, section 8). These need nothing.
"""
import importlib.util
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SET = Path(__file__).resolve().parent / "golden" / "reflexion"
spec = importlib.util.spec_from_file_location("reflexion_baseline", SET / "baseline.py")
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)

FIRST, SECOND = {"model": "m", "messages": [{"role": "user", "content": "one"}]}, {"model": "m", "messages": [{"role": "user", "content": "two"}]}


def model(body):
    return {"reply": "re: " + body["messages"][0]["content"], "in": 1, "out": 1, "end": "stop"}


@pytest.fixture
def recorded(tmp_path):
    tape = baseline.Tape([], {"chat": model, "search": lambda term: {"page": "A page."}}, tmp_path / "tape.jsonl")
    for kind, body in (("chat", FIRST), ("search", "x"), ("chat", SECOND), ("search", "y")):
        assert tape.answer(kind, body)
    return [json.loads(line) for line in (tmp_path / "tape.jsonl").read_text().splitlines()]


def test_every_file_of_the_baseline_matches_its_manifest():
    assert baseline.MANIFEST.read_text() == baseline.seal()
    assert {p.name for p in baseline.STORE.iterdir()} == {
        "MANIFEST.sha256", *(f"{arm}{end}" for arm in baseline.ARMS for end in (".json", ".tape.jsonl.gz"))}


def test_no_recorded_result_or_reply_names_a_path_of_a_home_folder():
    for path in baseline.STORE.iterdir():
        text = json.dumps(baseline.load(path)) if path.suffix == ".gz" else path.read_text()
        assert not re.search(r"/Users/|/home/\w+/|/private/", text), path.name


def test_the_same_requests_get_the_recorded_replies(recorded):
    tape = baseline.Tape(recorded)
    assert [tape.answer("chat", FIRST)["reply"], tape.answer("search", "x")["page"], tape.answer("chat", SECOND)["reply"]] == [
        "re: one", "A page.", "re: two"]
    assert tape.pages[tape.answer("search", "y")["same_page"]] == "A page."      # a page is kept once
    assert tape.problem is None


@pytest.mark.parametrize("asked", [
    [("chat", SECOND)],                                             # another text, or another order
    [("chat", {**FIRST, "temperature": 0.2})],                      # another setting
    [("chat", FIRST), ("search", "z")],                             # another search
    [("chat", FIRST), ("search", "x"), ("chat", SECOND), ("search", "y"), ("chat", FIRST)]])     # one too many
def test_the_first_request_that_was_not_recorded_gets_no_reply(recorded, asked):
    tape = baseline.Tape(recorded)
    assert [bool(tape.answer(*one)) for one in asked] == [True] * (len(asked) - 1) + [False]
    assert tape.problem.startswith(f"request {len(asked)} ")


def test_a_stopped_recording_continues_where_it_was(recorded, tmp_path):
    asked = []
    tape = baseline.Tape(recorded[:3], {"search": lambda term: asked.append(term) or {"page": "A page."}}, tmp_path / "more.jsonl")
    for one in (("chat", FIRST), ("search", "x"), ("chat", SECOND), ("search", "y")):
        assert tape.answer(*one)
    assert asked == ["y"] and tape.entries == recorded


def test_an_address_in_a_printed_object_is_not_a_difference(recorded):
    said = [{"model": "m", "messages": [{"role": "user", "content": f"<object at {where}>"}]} for where in ("0x10ab", "0x20cd")]
    tape = baseline.Tape([{"kind": "chat", "request": None, **model(FIRST)}])
    live = baseline.Tape([], {"chat": model}, "/dev/null")
    tape.entries[0]["request"] = live.answer("chat", said[0])["request"]
    assert tape.answer("chat", said[1])


def test_the_server_refuses_what_the_tape_refuses(recorded):
    server = baseline.serve(baseline.Tape(recorded))
    try:
        def ask(body):
            url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
            with urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode())) as reply:
                return json.load(reply)["choices"][0]["message"]["content"]
        assert ask(FIRST) == "re: one"
        with pytest.raises(urllib.error.HTTPError):
            ask(SECOND)                                             # a search was recorded here
    finally:
        server.shutdown()
        server.server_close()
