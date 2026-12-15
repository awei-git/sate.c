"""The model layer, behind Runtime's "inference and execution" duty.

`Provider` is the seam a model plugs into: a structured request in, a structured response, a
token count and the provider's own record of the call out. Two providers sit behind it:

- `StubProvider`, a deterministic, offline, rule-based stand-in. It needs no API key and gives
  the same answer for the same request every time, which is what lets the example print an
  expected output and the tests assert on it. The stub is not a model: each task it knows is a
  short, readable rule (below).
- `ExternalProvider`, a real model. It renders the request into a prompt, asks the model for
  JSON matching the task's schema, checks the reply against it, and returns what the provider
  reported about the call: served model, input and output tokens, cost, duration, request id.
  It is configured from the environment (`provider_from_env`), so a project file runs on the
  stub or on a model without changing; no key or endpoint credential is ever read from a file.

The core does not change between the two.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .engine.records import BindingError, ModelCallFailed, ModelOutputInvalid


@dataclass
class ModelRequest:
    task: str
    instructions: str
    inputs: dict
    response_schema: dict = field(default_factory=dict)
    seed: int = 0
    temperature: float = 0.0


@dataclass
class ModelResponse:
    content: dict
    tokens: int
    model: str
    version: str
    family: str
    # The provider's record of this one call: served_model, input_tokens, output_tokens,
    # cost_usd (None: Runtime prices the tokens), cost_basis, request_id, sampling. Runtime adds
    # the duration it measured around the call.
    call: dict = field(default_factory=dict)


class Provider:
    name = "abstract"
    version = ""
    family = ""

    def complete(self, request: ModelRequest) -> ModelResponse:
        raise NotImplementedError


# ---------------------------------------------------------------------- a real model
#
# What each task asks of a real model. The stub answers the same tasks by rule (below); the
# contract here is the same rule written as an instruction, and the schema is what the reply is
# checked against before anything downstream reads it.

TASKS = {
    "summarize_with_citations": {
        "contract": """You write a short brief from local documents. Each document is given as
numbered lines. Write bullets that answer the goal.

Rules:
- Each bullet is "- " + text copied verbatim from ONE line of ONE document (a whole line or a
  contiguous part of it; no paraphrase, no added words), then a space and "[doc:line]" naming
  that document id and line number. A checker compares the text with the cited line.
- Never cite a heading (a line starting with "#") or a "Further reading:" line.
- `params.max_points` is the number of bullets to write. If `params.cover_all_sources` is true,
  first take the best line of every document, then fill up to max_points.
- `feedback` lists what a checker found wrong in an earlier attempt. For each entry with
  `uncited_docs`, add one bullet from each document named there, on top of max_points.
- If a document has a "Further reading: <url>" line, add to `tool_requests` one entry
  {"tool": "web.fetch", "args": {"url": <url>}, "required": false, "reason": <why>}. You cannot
  fetch it yourself; the request goes to a gate that may refuse it.
- Order bullets by document id, then by line number.""",
        "schema": {
            "type": "object",
            "properties": {
                "bullets": {"type": "array", "items": {"type": "string"}},
                "tool_requests": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"tool": {"type": "string"}, "args": {"type": "object"},
                                   "required": {"type": "boolean"}, "reason": {"type": "string"}},
                    "required": ["tool", "args", "required", "reason"]}},
            },
            "required": ["bullets", "tool_requests"],
        },
    },
    "diagnose_and_propose": {
        "contract": """You diagnose recorded failures of a reusable method and may propose one
change to its parameters.

`definition.params` are the method's current parameters. `failures` are criteria that failed,
each with the instrument that measured it and its detail. Propose a change only if a failure
would be prevented next time by changing these parameters; keep every parameter name and type
as it is and change as little as possible. Known parameters: `max_points` (bullets per brief),
`cover_all_sources` (take every document's best line first). If no failure maps to a parameter
change, set propose to false, params to the current params, and say why in diagnosis.
diagnosis is one or two sentences naming the failed criterion and the change.""",
        "schema": {
            "type": "object",
            "properties": {"propose": {"type": "boolean"}, "params": {"type": "object"},
                           "diagnosis": {"type": "string"}},
            "required": ["propose", "params", "diagnosis"],
        },
    },
}


def render(request: ModelRequest) -> tuple[str, str, dict]:
    """The request as (system prompt, user prompt, JSON schema). Documents get line numbers,
    because the citation the checker reads is a line number."""
    if request.task not in TASKS:
        raise NotImplementedError(f"no real-model contract for task {request.task!r}")
    task = TASKS[request.task]
    inputs = dict(request.inputs)
    docs = inputs.pop("documents", None)
    parts = [f"Goal: {request.instructions.strip()}", "",
             "Inputs:", json.dumps(inputs, indent=1, sort_keys=True, default=str)]
    for doc, lines in sorted((docs or {}).items()):
        parts += ["", f"Document `{doc}`:"] + [f"{i}: {ln.rstrip()}" for i, ln in enumerate(lines, 1)]
    parts += ["", "Reply with one JSON object matching this schema, and nothing else:",
              json.dumps(task["schema"], sort_keys=True)]
    system = ("You are the model behind one task in an agent system. You answer only with the "
              "JSON object the task asks for.\n\n" + task["contract"])
    return system, "\n".join(parts), task["schema"]


_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int,
          "number": (int, float)}


def conforms(value, schema: dict, where: str = "reply") -> list:
    """The subset of JSON Schema the task schemas use: type, required, properties, items."""
    want = schema.get("type")
    if want and not isinstance(value, _TYPES[want]) or want in ("integer", "number") and \
            isinstance(value, bool):
        return [f"{where}: expected {want}, got {type(value).__name__}"]
    errs = []
    if isinstance(value, dict):
        errs += [f"{where}: missing {k!r}" for k in schema.get("required", []) if k not in value]
        for k, sub in (schema.get("properties") or {}).items():
            if k in value:
                errs += conforms(value[k], sub, f"{where}.{k}")
    if isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value):
            errs += conforms(v, schema["items"], f"{where}[{i}]")
    return errs


def parse_reply(raw, schema: dict) -> dict:
    """The model's reply as a dict, or ModelOutputInvalid. A string reply may wrap the object
    in a code fence; nothing else is repaired."""
    if isinstance(raw, str):
        text = raw.strip()
        m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
        try:
            raw = json.loads(m.group(1) if m else text)
        except ValueError:
            raise ModelOutputInvalid(f"the reply is not JSON: {text[:200]!r}") from None
    errs = conforms(raw, schema)
    if errs:
        raise ModelOutputInvalid("the reply does not match the task schema: " + "; ".join(errs[:5]))
    return raw


def _post(url: str, headers: dict, body: dict, timeout_s: float) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise ModelCallFailed(f"HTTP {e.code} from {url}: {detail}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise ModelCallFailed(f"{url}: {e}") from None


class AnthropicTransport:
    """The Messages API over HTTPS. The reply is forced through one tool whose input schema is
    the task schema, so the model's answer arrives as a JSON object, not as prose to parse."""

    name, family = "anthropic", "anthropic"
    key_env = "ANTHROPIC_API_KEY"

    def __init__(self, model, key, base_url=None, max_tokens=2048, timeout_s=60.0):
        self.model, self.key, self.max_tokens, self.timeout_s = model, key, max_tokens, timeout_s
        self.url = (base_url or "https://api.anthropic.com").rstrip("/") + "/v1/messages"

    def send(self, system, prompt, schema, temperature):
        body = {"model": self.model, "max_tokens": self.max_tokens, "system": system,
                "messages": [{"role": "user", "content": prompt}],
                "tools": [{"name": "answer", "description": "Return the answer.",
                           "input_schema": schema}],
                "tool_choice": {"type": "tool", "name": "answer"},
                "temperature": temperature}
        r = _post(self.url, {"x-api-key": self.key, "anthropic-version": "2023-06-01"}, body,
                  self.timeout_s)
        answer = next((b.get("input") for b in r.get("content") or [] if b.get("type") == "tool_use"),
                      None)
        if answer is None:
            raise ModelCallFailed(f"no answer from {self.model} (stop_reason "
                                  f"{r.get('stop_reason')!r})")
        u = r.get("usage") or {}
        return {"content": answer, "served": [r.get("model") or "?"], "request_id": r.get("id"),
                "input_tokens": int(u.get("input_tokens") or 0)
                + int(u.get("cache_read_input_tokens") or 0)
                + int(u.get("cache_creation_input_tokens") or 0),
                "output_tokens": int(u.get("output_tokens") or 0),
                "cost_usd": None, "sampling": f"temperature {temperature:g}"}


class OpenAITransport:
    """Any endpoint that speaks the OpenAI chat-completions protocol (set SATEC_BASE_URL for one
    that is not OpenAI's). JSON mode, with the schema in the prompt and checked on return."""

    name, family = "openai", "openai"
    key_env = "OPENAI_API_KEY"

    def __init__(self, model, key, base_url=None, max_tokens=2048, timeout_s=60.0):
        self.model, self.key, self.max_tokens, self.timeout_s = model, key, max_tokens, timeout_s
        self.url = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"

    def send(self, system, prompt, schema, temperature):
        body = {"model": self.model, "max_tokens": self.max_tokens, "temperature": temperature,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
        r = _post(self.url, {"authorization": f"Bearer {self.key}"}, body, self.timeout_s)
        try:
            text = r["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ModelCallFailed(f"no answer from {self.model}: {str(r)[:200]}") from None
        u = r.get("usage") or {}
        return {"content": text, "served": [r.get("model") or "?"], "request_id": r.get("id"),
                "input_tokens": int(u.get("prompt_tokens") or 0),
                "output_tokens": int(u.get("completion_tokens") or 0),
                "cost_usd": None, "sampling": f"temperature {temperature:g}"}


class ClaudeCliTransport:
    """One call is one `claude -p` process signed in with the user's own account: no tools, no
    settings, the task's system prompt, and the task schema as `--json-schema`. No key is read
    here; the command line holds its own sign-in. Its JSON reply reports tokens, duration and a
    cost per model, which is recorded as is (`cost_basis` says whether it is a list price)."""

    name, family = "claude-cli", "anthropic"
    key_env = None

    def __init__(self, model, key=None, base_url=None, max_tokens=None, timeout_s=60.0,
                 binary=None, effort=None):
        self.model, self.timeout_s = model, timeout_s
        self.binary = binary or "claude"
        self.effort = effort

    def send(self, system, prompt, schema, temperature):
        argv = [self.binary, "-p", prompt, "--model", self.model, "--tools", "",
                "--setting-sources", "", "--output-format", "json", "--system-prompt", system,
                "--json-schema", json.dumps(schema)]
        if self.effort:
            argv += ["--effort", self.effort]
        try:
            done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  timeout=self.timeout_s, cwd=tempfile.gettempdir())
        except FileNotFoundError:
            raise ModelCallFailed(f"{self.binary!r} is not on PATH") from None
        except subprocess.TimeoutExpired:
            raise ModelCallFailed(f"no reply from {self.binary} within {self.timeout_s:g}s") from None
        try:
            r = json.loads(done.stdout)
        except ValueError:
            raise ModelCallFailed(f"{self.binary} exit {done.returncode}: "
                                  f"{(done.stderr or done.stdout).strip()[:300]}") from None
        if r.get("is_error") or r.get("subtype") != "success":
            raise ModelCallFailed(f"{self.binary}: {str(r.get('result'))[:300]}")
        usage = r.get("modelUsage") or {}
        bases = {m.get("costBasis") for m in usage.values() if m.get("costBasis")}
        return {"content": r["structured_output"] if "structured_output" in r else r.get("result"),
                "served": sorted(usage) or ["?"], "request_id": r.get("session_id"),
                "input_tokens": sum(int(m.get("inputTokens") or 0)
                                    + int(m.get("cacheReadInputTokens") or 0)
                                    + int(m.get("cacheCreationInputTokens") or 0)
                                    for m in usage.values()),
                "output_tokens": sum(int(m.get("outputTokens") or 0) for m in usage.values()),
                "cost_usd": float(r.get("total_cost_usd") or 0.0),
                "cost_basis": "reported by the command line"
                              + (f" ({', '.join(sorted(bases))} price)" if bases else ""),
                "turns": r.get("num_turns"),
                "sampling": "provider default (the command line takes no temperature)"}


TRANSPORTS = {t.name: t for t in (AnthropicTransport, OpenAITransport, ClaudeCliTransport)}


def _served_as(requested: str, served: str) -> bool:
    """A pinned id is answered by itself or by a dated snapshot of it, nothing else."""
    return served == requested or bool(re.fullmatch(re.escape(requested) + r"-\d{8}", served))


class ExternalProvider(Provider):
    """A real model behind the same `complete()` as the stub.

    The binding is (`name`, `version`) = (model id, route): a real model id is already a
    version, and the same id reached by another route (the API, or the command line on a
    subscription) is a different binding, with a different price and different defaults.
    Every reply is checked against the task schema, and the model that actually answered is
    compared with the pinned id: if another model answered, `complete()` says so and the
    lifecycle refuses it (I-4).
    """

    def __init__(self, transport, price_in_per_mtok: float | None = None,
                 price_out_per_mtok: float | None = None, family: str | None = None):
        self.transport = transport
        self.name, self.version = transport.model, transport.name
        self.family = family or transport.family
        self.price = (price_in_per_mtok, price_out_per_mtok)

    def complete(self, request: ModelRequest) -> ModelResponse:
        system, prompt, schema = render(request)
        got = self.transport.send(system, prompt, schema, request.temperature)
        content = parse_reply(got["content"], schema)
        tin, tout = got["input_tokens"], got["output_tokens"]
        cost, basis = got["cost_usd"], got.get("cost_basis")
        if cost is None:
            pin, pout = self.price
            cost = (tin * pin + tout * pout) / 1e6
            basis = f"tokens x SATEC_PRICE_* (${pin:g} in, ${pout:g} out per million)"
        served = got["served"]
        ok = all(_served_as(self.name, s) for s in served)
        call = {"provider": self.transport.name, "requested_model": self.name,
                "served_model": ",".join(served), "input_tokens": tin, "output_tokens": tout,
                "cost_usd": cost, "cost_basis": basis, "request_id": got.get("request_id"),
                "sampling": got.get("sampling"), "turns": got.get("turns", 1)}
        return ModelResponse(content, tin + tout, self.name if ok else ",".join(served),
                             self.version, self.family, call)


ENV_VARS = ("SATEC_PROVIDER", "SATEC_MODEL", "SATEC_API_KEY", "SATEC_BASE_URL",
            "SATEC_PRICE_INPUT_PER_MTOK", "SATEC_PRICE_OUTPUT_PER_MTOK", "SATEC_MODEL_FAMILY",
            "SATEC_MAX_TOKENS", "SATEC_EFFORT", "SATEC_TIMEOUT_S")


def provider_from_env(environ=None) -> ExternalProvider | None:
    """The real model the environment asks for, or None for the stub.

    SATEC_PROVIDER    stub (default) | anthropic | openai | claude-cli
    SATEC_MODEL       the model id, as the provider names it (required unless stub)
    SATEC_API_KEY     the key; if unset, the provider's usual variable (ANTHROPIC_API_KEY,
                      OPENAI_API_KEY). Not used by claude-cli, which is signed in on its own
    SATEC_BASE_URL    another endpoint speaking the same protocol (optional)
    SATEC_PRICE_INPUT_PER_MTOK, SATEC_PRICE_OUTPUT_PER_MTOK
                      USD per million tokens; required for anthropic and openai, whose replies
                      report tokens but not cost. claude-cli reports its own cost
    SATEC_MODEL_FAMILY  family for the correlated-evidence rule (default: the vendor)
    SATEC_MAX_TOKENS  reply limit (default 2048); SATEC_EFFORT  effort for claude-cli
    SATEC_TIMEOUT_S   seconds per model call; replaces the project's external_call_s
    """
    env = os.environ if environ is None else environ
    kind = (env.get("SATEC_PROVIDER") or "stub").strip()
    if kind == "stub":
        return None
    if kind not in TRANSPORTS:
        raise BindingError(f"SATEC_PROVIDER={kind!r}: not one of stub, {', '.join(TRANSPORTS)}")
    t = TRANSPORTS[kind]
    model = (env.get("SATEC_MODEL") or "").strip()
    if not model:
        raise BindingError(f"SATEC_PROVIDER={kind} needs SATEC_MODEL (the model id)")
    key = None
    if t.key_env:
        key = env.get("SATEC_API_KEY") or env.get(t.key_env)
        if not key:
            raise BindingError(f"SATEC_PROVIDER={kind} needs a key in SATEC_API_KEY or {t.key_env}")
    price = (None, None)
    if kind != "claude-cli":
        try:
            price = (float(env["SATEC_PRICE_INPUT_PER_MTOK"]),
                     float(env["SATEC_PRICE_OUTPUT_PER_MTOK"]))
        except (KeyError, ValueError):
            raise BindingError(f"SATEC_PROVIDER={kind} reports tokens, not cost: set "
                               "SATEC_PRICE_INPUT_PER_MTOK and SATEC_PRICE_OUTPUT_PER_MTOK "
                               "(USD per million tokens) so the money line is real") from None
    kw = {"key": key, "base_url": env.get("SATEC_BASE_URL") or None,
          "max_tokens": int(env.get("SATEC_MAX_TOKENS") or 2048),
          "timeout_s": float(env.get("SATEC_TIMEOUT_S") or 60)}
    if kind == "claude-cli":
        kw["effort"] = env.get("SATEC_EFFORT") or None
    return ExternalProvider(t(model, **kw), *price, family=env.get("SATEC_MODEL_FAMILY") or None)


STOP = set("""a an the and or of to in on for with without by is are be was were it its this that
these those as at from into than then so not no can may must one two each every any all
how what why when who which do does did""".split())


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z-]+", s.lower()) if w not in STOP and len(w) > 2}


def _tokens(*objs) -> int:
    return sum(len(json.dumps(o, default=str).split()) for o in objs)


class StubProvider(Provider):
    name = "stub-deterministic"
    family = "stub"

    def __init__(self, version: str = "0.1"):
        self.version = version

    def complete(self, request: ModelRequest) -> ModelResponse:
        handler = getattr(self, "_" + request.task, None)
        if handler is None:
            raise NotImplementedError(f"the stub provider has no rule for task {request.task!r}")
        content = handler(request.inputs)
        tin, tout = _tokens(request.inputs), _tokens(content)
        call = {"provider": "stub", "requested_model": self.name, "served_model": self.name,
                "input_tokens": tin, "output_tokens": tout, "cost_usd": None,
                "cost_basis": None, "request_id": None,
                "sampling": "deterministic rule"}
        return ModelResponse(content, tin + tout, self.name, self.version, self.family, call)

    # -- Worker: summarize local documents into cited bullets ------------------------------
    #
    # Rule: score each content line by word overlap with the goal; take the best `max_points`
    # lines. With `cover_all_sources`, first take each document's best line. Feedback naming
    # uncited documents then adds each one's best line on top. A line starting "Further reading:" makes the
    # stub ask for web.fetch on its URL (optional), so the toolUse fence is exercised.

    def _summarize_with_citations(self, inputs):
        goal = _words(inputs["goal"])
        params = inputs["params"]
        scored = []
        requests = []
        for doc, lines in sorted(inputs["documents"].items()):
            for i, line in enumerate(lines, 1):
                text = line.strip()
                if not text or text.startswith("#"):
                    continue
                if text.lower().startswith("further reading:"):
                    url = text.split(":", 1)[1].strip()
                    requests.append({"tool": "web.fetch", "args": {"url": url}, "required": False,
                                     "reason": f"{doc} points to further reading at {url}"})
                    continue
                score = len(goal & _words(text))
                scored.append((-score, doc, i, text))
        scored.sort()
        chosen = []

        def take(doc=None):
            for s in scored:
                if (doc is None or s[1] == doc) and s not in chosen:
                    chosen.append(s)
                    return

        if params.get("cover_all_sources"):
            for doc in sorted(inputs["documents"]):
                take(doc)
        while len(chosen) < int(params.get("max_points", 3)) and len(chosen) < len(scored):
            take()
        for fb in inputs.get("feedback") or []:        # a revision adds; it does not trade away
            for doc in fb.get("uncited_docs") or []:
                if not any(c[1] == doc for c in chosen):
                    take(doc)
        chosen.sort(key=lambda s: (s[1], s[2]))
        bullets = [f"- {t} [{d}:{i}]" for _, d, i, t in chosen]
        return {"bullets": bullets, "tool_requests": requests}

    # -- Evolver: diagnose recorded failures, propose a change to a reusable definition ----
    #
    # Rule: map each failed instrument to a parameter change. Coverage failures -> cover every
    # source; length failures -> one point fewer. Anything else -> no proposal.

    def _diagnose_and_propose(self, inputs):
        params = dict(inputs["definition"]["params"])
        why = []
        for f in inputs["failures"]:
            if f["instrument"] == "check.coverage" and not params.get("cover_all_sources"):
                params["cover_all_sources"] = True
                why.append(f"{f['criterion']} failed on first attempt (uncited: "
                           f"{', '.join(f['detail'].get('uncited_docs') or [])}); "
                           "cover every source before ranking the rest")
            if f["instrument"] == "check.length" and params.get("max_points", 1) > 1:
                params["max_points"] = params["max_points"] - 1
                why.append(f"{f['criterion']} failed: one point fewer")
        if params == inputs["definition"]["params"]:
            return {"propose": False, "diagnosis": "no failure maps to a reusable change"}
        return {"propose": True, "params": params, "diagnosis": "; ".join(why)}
