"""The real-model seam: ExternalProvider, its transports, and switching by environment.

Everything here runs offline: the HTTP transports talk to a local server, the command-line
transport to a stand-in script. The one test that calls a real model is skipped unless the shell
that runs pytest names one (SATEC_PROVIDER and SATEC_MODEL, plus a key for the HTTP providers).
"""

from __future__ import annotations

import io
import json
import re
import sys
import threading
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from conftest import LIVE_ENV
from satec.__main__ import main as cli
from satec.provider import (AnthropicTransport, ClaudeCliTransport, ExternalProvider, ModelRequest,
                            OpenAITransport, TASKS, provider_from_env, render)
from satec.engine.records import BindingError, ModelCallFailed, ModelOutputInvalid
from satec.project import open_system

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "examples" / "research-assistant"

BRIEF = {"bullets": [
    "- A retried request with the same key returns the stored result instead of charging again. [idempotency-keys:4]",
    "- The fix sent the order id as the idempotency key on every charge request. [incident-0412:4]",
    "- Retrying a payment request after a timeout can charge the card twice when the server has no record of the first attempt. [retries:3]"],
    "tool_requests": []}
PROPOSAL = {"propose": False, "params": {}, "diagnosis": "nothing to change"}


def answer_for(system: str, prompt: str) -> dict:
    """What a compliant model would send: the first content line of every document, cited."""
    if "diagnose recorded failures" in system:
        return PROPOSAL
    bullets, doc = [], None
    for line in prompt.splitlines():
        m = re.match(r"^Document `(.+)`:$", line)
        if m:
            doc = m.group(1)
            continue
        m = re.match(r"^(\d+): (.+)$", line)
        if doc and m and not m.group(2).startswith(("#", "Further reading")):
            bullets.append(f"- {m.group(2)} [{doc}:{m.group(1)}]")
            doc = None
    return {"bullets": bullets, "tool_requests": []}


class Server:
    """A local endpoint that records each request and answers in the provider's wire format."""

    def __init__(self, kind, served=None, reply=None):
        self.kind, self.served, self.reply, self.seen = kind, served, reply, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.seen.append({"path": self.path, "body": body,
                                  "headers": {k.lower(): v for k, v in self.headers.items()}})
                data = json.dumps(outer.answer(body)).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def answer(self, body):
        if self.kind == "anthropic":
            content = self.reply if self.reply is not None else answer_for(
                body["system"], body["messages"][0]["content"])
            return {"id": f"msg_{len(self.seen)}", "model": self.served or body["model"],
                    "stop_reason": "tool_use",
                    "content": [{"type": "tool_use", "name": "answer", "input": content}],
                    "usage": {"input_tokens": 1000, "output_tokens": 100}}
        msgs = body["messages"]
        content = self.reply if self.reply is not None else answer_for(msgs[0]["content"],
                                                                       msgs[1]["content"])
        return {"id": f"chatcmpl-{len(self.seen)}", "model": self.served or body["model"],
                "choices": [{"message": {"content": json.dumps(content)}}],
                "usage": {"prompt_tokens": 800, "completion_tokens": 80}}

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def anthropic_server():
    s = Server("anthropic")
    yield s
    s.close()


def env_for(server, **extra):
    return {"SATEC_PROVIDER": server.kind, "SATEC_MODEL": "model-x", "SATEC_API_KEY": "test-key",
            "SATEC_BASE_URL": server.url, "SATEC_PRICE_INPUT_PER_MTOK": "3",
            "SATEC_PRICE_OUTPUT_PER_MTOK": "15", **extra}


def summarize_request(**params):
    goal = "Explain why a retried payment can charge twice."
    return ModelRequest("summarize_with_citations", goal,
                        {"goal": goal, "documents": {"retries": ["# Retries", "line two"]},
                         "params": {"max_points": 2, **params}, "feedback": []})


# ---------------------------------------------------------------- configuration


def test_no_provider_in_the_environment_means_the_stub():
    assert provider_from_env({}) is None
    assert provider_from_env({"SATEC_PROVIDER": "stub"}) is None


@pytest.mark.parametrize("env, says", [
    ({"SATEC_PROVIDER": "gemini"}, "not one of"),
    ({"SATEC_PROVIDER": "anthropic"}, "SATEC_MODEL"),
    ({"SATEC_PROVIDER": "anthropic", "SATEC_MODEL": "m"}, "ANTHROPIC_API_KEY"),
    ({"SATEC_PROVIDER": "openai", "SATEC_MODEL": "m", "OPENAI_API_KEY": "k"}, "SATEC_PRICE_"),
])
def test_an_incomplete_configuration_is_refused_before_any_call(env, says):
    with pytest.raises(BindingError, match=says):
        provider_from_env(env)


def test_the_key_comes_from_the_vendor_variable_and_never_from_a_file():
    p = provider_from_env({"SATEC_PROVIDER": "anthropic", "SATEC_MODEL": "m",
                           "ANTHROPIC_API_KEY": "from-env", "SATEC_PRICE_INPUT_PER_MTOK": "1",
                           "SATEC_PRICE_OUTPUT_PER_MTOK": "2"})
    assert p.transport.key == "from-env" and (p.name, p.version, p.family) == ("m", "anthropic", "anthropic")
    assert provider_from_env({"SATEC_PROVIDER": "claude-cli", "SATEC_MODEL": "m"}).transport.name == "claude-cli"


def test_every_task_the_stub_answers_has_a_contract_for_a_real_model():
    from satec.provider import StubProvider
    stub_tasks = {n[1:] for n in vars(StubProvider) if n.startswith("_") and not n.startswith("__")}
    assert stub_tasks == set(TASKS)
    system, prompt, schema = render(summarize_request())
    assert "1: # Retries" in prompt and "2: line two" in prompt          # cited by line number
    assert schema == TASKS["summarize_with_citations"]["schema"] and "verbatim" in system


# ---------------------------------------------------------------- the transports


def test_anthropic_call_sends_the_key_as_a_header_and_forces_the_schema(anthropic_server):
    p = provider_from_env(env_for(anthropic_server))
    r = p.complete(summarize_request())
    sent = anthropic_server.seen[0]
    assert sent["path"] == "/v1/messages" and sent["headers"]["x-api-key"] == "test-key"
    assert sent["body"]["tool_choice"] == {"type": "tool", "name": "answer"}
    assert sent["body"]["tools"][0]["input_schema"] == TASKS["summarize_with_citations"]["schema"]
    assert sent["body"]["temperature"] == 0
    assert r.content == {"bullets": ["- line two [retries:2]"], "tool_requests": []}
    assert (r.model, r.version) == ("model-x", "anthropic")
    assert r.tokens == 1100
    assert r.call["cost_usd"] == pytest.approx((1000 * 3 + 100 * 15) / 1e6)
    assert r.call["request_id"] == "msg_1" and r.call["served_model"] == "model-x"


def test_openai_compatible_call_uses_json_mode_and_checks_the_reply():
    s = Server("openai")
    try:
        r = provider_from_env(env_for(s)).complete(summarize_request())
    finally:
        s.close()
    sent = s.seen[0]
    assert sent["path"] == "/chat/completions"
    assert sent["headers"]["authorization"] == "Bearer test-key"
    assert sent["body"]["response_format"] == {"type": "json_object"}
    assert r.content["bullets"] == ["- line two [retries:2]"]
    assert r.tokens == 880 and r.call["request_id"] == "chatcmpl-1"


def test_a_reply_outside_the_schema_is_a_model_output_error():
    s = Server("anthropic", reply={"bullets": "not a list"})
    try:
        with pytest.raises(ModelOutputInvalid, match="bullets"):
            provider_from_env(env_for(s)).complete(summarize_request())
    finally:
        s.close()


def test_a_snapshot_of_the_pinned_id_counts_as_the_pinned_model_and_another_model_does_not():
    s = Server("anthropic", served="model-x-20260101")
    t = Server("anthropic", served="model-y")
    try:
        assert provider_from_env(env_for(s)).complete(summarize_request()).model == "model-x"
        assert provider_from_env(env_for(t)).complete(summarize_request()).model == "model-y"
    finally:
        s.close()
        t.close()


def test_http_errors_are_model_call_failures(tmp_path):
    t = AnthropicTransport("m", "k", base_url="http://127.0.0.1:9", timeout_s=2)
    with pytest.raises(ModelCallFailed):
        ExternalProvider(t, 1, 1).complete(summarize_request())


def fake_claude(tmp_path, reply: dict) -> str:
    """A stand-in for the command line: prints `reply` and records its own argv."""
    script = tmp_path / "claude"
    script.write_text(f"#!{sys.executable}\nimport json, sys\n"
                      f"open({str(tmp_path / 'argv.json')!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
                      f"print(json.dumps({reply!r}))\n")
    script.chmod(0o755)
    return str(script)


def test_command_line_call_records_the_cost_and_tokens_it_reports(tmp_path):
    reply = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2,
             "result": json.dumps(BRIEF), "structured_output": BRIEF, "session_id": "s-1",
             "total_cost_usd": 0.0123,
             "modelUsage": {"m-20260101": {"inputTokens": 500, "outputTokens": 50,
                                           "cacheReadInputTokens": 100, "costUSD": 0.0123,
                                           "costBasis": "list"}}}
    t = ClaudeCliTransport("m", binary=fake_claude(tmp_path, reply), effort="low")
    r = ExternalProvider(t).complete(summarize_request())
    argv = json.loads((tmp_path / "argv.json").read_text())
    assert argv[argv.index("--model") + 1] == "m" and argv[argv.index("--tools") + 1] == ""
    assert json.loads(argv[argv.index("--json-schema") + 1]) == TASKS["summarize_with_citations"]["schema"]
    assert argv[argv.index("--effort") + 1] == "low"
    assert r.content == BRIEF and r.model == "m" and r.tokens == 650
    assert r.call["cost_usd"] == 0.0123 and "list price" in r.call["cost_basis"]
    assert r.call["turns"] == 2 and r.call["request_id"] == "s-1"


def test_command_line_error_is_a_model_call_failure(tmp_path):
    reply = {"type": "result", "subtype": "error_during_execution", "is_error": True,
             "result": "not signed in"}
    with pytest.raises(ModelCallFailed, match="not signed in"):
        ExternalProvider(ClaudeCliTransport("m", binary=fake_claude(tmp_path, reply))).complete(
            summarize_request())


# ---------------------------------------------------------------- the example, switched


def run_example(tmp_path, env=None):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli(["run", str(EXAMPLE / "project.yaml"), "--state", str(tmp_path / "state")])
    return code, buf.getvalue()


def test_the_same_command_runs_the_example_on_a_model_named_by_the_environment(
        tmp_path, monkeypatch, anthropic_server):
    for k, v in env_for(anthropic_server).items():
        monkeypatch.setenv(k, v)
    code, out = run_example(tmp_path)
    assert code == 0, out
    assert "[U] model from the environment: model-x@anthropic" in out
    assert "model model-x@anthropic" in out and 'bound_model: "model-x@anthropic"' in out
    assert "stub-deterministic" not in out.split("=== Delivery ===")[1]
    calls = [json.loads(ln) for ln in (tmp_path / "state" / "runtime" / "model-calls.jsonl").open()]
    assert calls and len(calls) == len(anthropic_server.seen)
    assert {c["request_id"] for c in calls} == {f"msg_{i}" for i in range(1, len(calls) + 1)}
    assert all(c["cost_usd"] == pytest.approx(0.0045) and c["provider"] == "anthropic" for c in calls)
    probes = [json.loads(ln) for ln in (tmp_path / "state" / "runtime" / "probes.jsonl").open()]
    writer = [p for p in probes if p["agent"] == "writer"]
    assert writer and all(p["model_calls"] for p in writer)
    assert all(p["cost"] == pytest.approx(sum(c["cost_usd"] for c in p["model_calls"])) for p in writer)
    assert "price_per_1k_tokens" not in out                       # no made-up price in real mode


def test_a_reply_from_another_model_is_refused_and_still_charged(tmp_path, monkeypatch):
    s = Server("anthropic", served="model-y")
    try:
        for k, v in env_for(s).items():
            monkeypatch.setenv(k, v)
        code, out = run_example(tmp_path)
    finally:
        s.close()
    assert code != 0
    assert "answered with model-y@anthropic, not the model bound at Create (I-4)" in out
    calls = [json.loads(ln) for ln in (tmp_path / "state" / "runtime" / "model-calls.jsonl").open()]
    assert calls and calls[0]["served_model"] == "model-y" and calls[0]["cost_usd"] > 0


def test_stub_calls_are_recorded_with_the_project_price(tmp_path):
    lines = []
    s = open_system(EXAMPLE / "project.yaml", tmp_path / "state", emit=lines.append)
    s.run()
    calls = s.runtime.model_log
    assert calls and all(c["provider"] == "stub" and c["request_id"] is None for c in calls)
    assert sum(c["tokens"] for c in calls) == s.runtime.budget.snapshot()["tokens"]
    assert {c["cost_basis"] for c in calls} == {"tokens x price_per_1k_tokens 0.01"}


# ---------------------------------------------------------------- a real model (skipped offline)


@pytest.mark.skipif(LIVE_ENV.get("SATEC_PROVIDER", "stub") == "stub",
                    reason="calls a real model: set SATEC_PROVIDER, SATEC_MODEL and the provider's "
                           "key (docs/prototype.md §5); without them the example runs on the stub")
def test_live_the_example_runs_on_a_real_model_and_the_stamp_holds_its_call_record(
        tmp_path, monkeypatch):
    for k, v in LIVE_ENV.items():
        monkeypatch.setenv(k, v)
    code, out = run_example(tmp_path)
    print(out)
    model = LIVE_ENV["SATEC_MODEL"]
    assert "=== Delivery ===" in out, out
    calls = [json.loads(ln) for ln in (tmp_path / "state" / "runtime" / "model-calls.jsonl").open()]
    assert calls, "no model call was recorded"
    assert all(c["provider"] == LIVE_ENV["SATEC_PROVIDER"] and c["requested_model"] == model
               for c in calls)
    assert all(c["output_tokens"] > 0 and c["duration_s"] > 0 and c["cost_usd"] > 0 for c in calls)
    assert all(c["request_id"] for c in calls)
    probes = [json.loads(ln) for ln in (tmp_path / "state" / "runtime" / "probes.jsonl").open()]
    assert all(p["bound_model"] == f"{model}@{LIVE_ENV['SATEC_PROVIDER']}" for p in probes)
    assert code in (0, 1)
