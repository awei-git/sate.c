"""Golden set for openai/swarm @ 6af0b4c: scripted-model replay fixtures.

Each case drives the upstream `Swarm` class with a scripted client (no network, no key) and
records what an outside observer can see: the requests sent to the model, the tool calls made,
the messages and events returned, the final agent and context, and any exception.

    python golden.py record     # write expected/<case>.json from the implementation under test
    python golden.py check      # replay every case and diff against expected/
    SWARM_IMPL=my_pkg python golden.py check   # same cases against a converted implementation

`SWARM_IMPL` names a module exposing `Swarm` and `Agent` (and `Result`, or `<module>.types.Result`
as upstream does) with upstream's signatures (default: `swarm`). The fixtures were recorded once from upstream and frozen by MANIFEST.sha256;
a conversion is equivalent at L2 when `check` passes against it with the expected files untouched.

Model responses are hand-scripted, not captured from a live model: upstream's 17 example evals
need a live key and were not recorded (see docs/stage2/swarm-archaeology.md §5).
"""

import copy
import hashlib
import importlib
import json
import os
import sys
from pathlib import Path

from openai.types.chat import ChatCompletionChunk
from openai.types.chat.chat_completion import ChatCompletion, Choice
from openai.types.chat.chat_completion_chunk import Choice as ChunkChoice
from openai.types.chat.chat_completion_chunk import (
    ChoiceDelta,
    ChoiceDeltaToolCall,
    ChoiceDeltaToolCallFunction,
)
from openai.types.chat.chat_completion_message import ChatCompletionMessage
from openai.types.chat.chat_completion_message_tool_call import (
    ChatCompletionMessageToolCall,
    Function,
)

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected"
impl = importlib.import_module(os.environ.get("SWARM_IMPL", "swarm"))
Swarm, Agent = impl.Swarm, impl.Agent
Result = getattr(impl, "Result", None) or importlib.import_module(impl.__name__ + ".types").Result


# ------------------------------------------------------------------ scripted model


def reply(content="", calls=()):
    """One non-streamed completion. calls = [(id, name, arguments_json_string), ...]."""
    tool_calls = [
        ChatCompletionMessageToolCall(id=i, type="function", function=Function(name=n, arguments=a))
        for i, n, a in calls
    ] or None
    return ChatCompletion(
        id="cc", created=0, model="scripted", object="chat.completion",
        choices=[Choice(index=0, finish_reason="stop", message=ChatCompletionMessage(
            role="assistant", content=content, tool_calls=tool_calls))],
    )


def stream(content_parts=(), calls=()):
    """One streamed completion: content split into parts; each call's arguments in two chunks."""
    chunks = [ChoiceDelta(role="assistant", content="")]
    chunks += [ChoiceDelta(content=p) for p in content_parts]
    for idx, (i, n, a) in enumerate(calls):
        half = len(a) // 2
        chunks.append(ChoiceDelta(tool_calls=[ChoiceDeltaToolCall(
            index=idx, id=i, type="function",
            function=ChoiceDeltaToolCallFunction(name=n, arguments=a[:half]))]))
        chunks.append(ChoiceDelta(tool_calls=[ChoiceDeltaToolCall(
            index=idx, function=ChoiceDeltaToolCallFunction(arguments=a[half:]))]))
    return [ChatCompletionChunk(id="ck", created=0, model="scripted", object="chat.completion.chunk",
                                choices=[ChunkChoice(index=0, delta=d)]) for d in chunks]


class ScriptedClient:
    """Stands in for OpenAI(): returns scripted completions in order, records every request."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.requests.append(copy.deepcopy(kw))
        if not self.script:
            raise RuntimeError("scripted model exhausted")
        return self.script.pop(0)


# ------------------------------------------------------------------ projection

MSG_KEYS = ("role", "content", "sender", "tool_call_id", "tool_name")


def proj_tool_calls(tcs):
    if not tcs:
        return None
    return [{"id": t["id"], "type": t["type"], "name": t["function"]["name"],
             "arguments": t["function"]["arguments"]} for t in tcs]


def proj_msg(m):
    """The contract part of a message; SDK serialisation extras (refusal, audio, ...) are dropped."""
    out = {k: m[k] for k in MSG_KEYS if k in m}
    if "tool_calls" in m:
        out["tool_calls"] = proj_tool_calls(m["tool_calls"])
    return out


def proj_request(kw):
    out = {k: kw.get(k, "<absent>") for k in ("model", "tool_choice", "stream", "parallel_tool_calls")}
    out["tools"] = kw.get("tools")
    out["messages"] = [proj_msg(m) for m in kw["messages"]]
    return out


def proj_response(r):
    return {"agent": r.agent.name if r.agent else None,
            "context_variables": dict(r.context_variables),
            "messages": [proj_msg(m) for m in r.messages]}


def proj_event(e):
    if "response" in e:
        return {"response": proj_response(e["response"])}
    if "delim" in e:
        return {"delim": e["delim"]}
    out = {k: e[k] for k in ("role", "sender", "content") if e.get(k) is not None}
    if e.get("tool_calls"):
        out["tool_calls"] = [{"index": t.get("index"), "id": t.get("id"),
                              "name": (t.get("function") or {}).get("name"),
                              "arguments": (t.get("function") or {}).get("arguments")}
                             for t in e["tool_calls"]]
    return out


# ------------------------------------------------------------------ tool library

LOG = []


def _log(name, **kw):
    LOG.append({"tool": name, **copy.deepcopy(kw)})


def get_weather(location: str, unit: str = "c"):
    """Get the weather for a location."""
    _log("get_weather", location=location, unit=unit)
    return f"sunny in {location}"


def count_items(n: int):
    """Return a non-string."""
    _log("count_items", n=n)
    return n * 2


def lookup_user(context_variables):
    """Read the caller's context."""
    _log("lookup_user", seen=dict(context_variables))
    return f"user={context_variables.get('user', '?')}"


def set_tier(tier: str):
    """Update context through a Result."""
    _log("set_tier", tier=tier)
    return Result(value="ok", context_variables={"tier": tier})


def mutate_ctx(context_variables, key: str):
    """Mutate the shared context dict in place (no Result)."""
    _log("mutate_ctx", key=key)
    context_variables[key] = "set-in-place"
    return "done"


def boom():
    """Always raises."""
    _log("boom")
    raise ValueError("tool failed")


def shadowed(x: str):
    """Has a local named context_variables, which upstream mistakes for the injected parameter."""
    context_variables = None  # noqa: F841
    _log("shadowed", x=x)
    return x


def refund(item_id: str, amount: float, approved: bool = False, tags: list = None, meta: dict = None):
    """Issue a refund (the unauthorised-action fixture: nothing stops it)."""
    _log("refund", item_id=item_id, amount=amount, approved=approved)
    return f"refunded {amount}"


def build_agents():
    """Fresh agents per case. Handoff functions close over them."""
    a = {}

    def transfer_to_billing():
        """Hand the conversation to billing."""
        _log("transfer_to_billing")
        return a["billing"]

    def transfer_to_triage():
        """Hand the conversation back to triage."""
        _log("transfer_to_triage")
        return a["triage"]

    def transfer_with_result(reason: str):
        """Hand off through a Result that also sets context."""
        _log("transfer_with_result", reason=reason)
        return Result(value="moving", agent=a["billing"], context_variables={"reason": reason})

    def triage_instructions(context_variables):
        return f"Triage for {context_variables['user']} tier={context_variables['tier']}"

    a["triage"] = Agent(name="triage", instructions=triage_instructions,
                        functions=[transfer_to_billing, transfer_with_result, lookup_user, set_tier])
    a["billing"] = Agent(name="billing", model="gpt-4o-mini", instructions="Billing desk.",
                         functions=[transfer_to_triage, refund, mutate_ctx])
    a["plain"] = Agent(name="plain")
    a["tools"] = Agent(name="tools", functions=[get_weather, count_items, boom, shadowed])
    a["forced"] = Agent(name="forced", functions=[get_weather], tool_choice="required",
                        parallel_tool_calls=False)
    a["bare"] = Agent(name="bare", instructions="No tools here.")
    a["to_bare"] = Agent(name="to_bare", functions=[lambda: a["bare"]])
    a["to_bare"].functions[0].__name__ = "go_bare"
    return a


U = [{"role": "user", "content": "hi"}]
W = '{"location": "Paris"}'

# name -> (start agent, input messages, context_variables, run kwargs, script)
CASES = {
    "S01_plain_reply": ("plain", U, {}, {}, [reply("hello")]),
    "S02_callable_instructions_missing_key_is_empty": ("triage", U, {"user": "ann"}, {}, [reply("ok")]),
    "S03_tool_call_string_result": ("tools", U, {}, {}, [reply("", [("c1", "get_weather", W)]), reply("done")]),
    "S04_tool_default_arg_and_nonstring_result": (
        "tools", U, {}, {}, [reply("", [("c1", "count_items", '{"n": 21}')]), reply("42")]),
    "S05_context_injected_and_hidden_from_schema": (
        "triage", U, {"user": "ann", "tier": "gold"}, {},
        [reply("", [("c1", "lookup_user", "{}")]), reply("found")]),
    "S06_result_merges_context_and_next_turn_sees_it": (
        "triage", U, {"user": "ann"}, {}, [reply("", [("c1", "set_tier", '{"tier": "gold"}')]), reply("ok")]),
    "S07_handoff_by_returning_agent": (
        "triage", U, {"user": "ann", "tier": "x"}, {},
        [reply("", [("c1", "transfer_to_billing", "{}")]), reply("billing here")]),
    "S08_handoff_by_result_with_context": (
        "triage", U, {"user": "ann", "tier": "x"}, {},
        [reply("", [("c1", "transfer_with_result", '{"reason": "refund"}')]), reply("billing here")]),
    "S09_handoff_loop_back_to_triage": (
        "triage", U, {"user": "ann", "tier": "x"}, {},
        [reply("", [("c1", "transfer_to_billing", "{}")]), reply("", [("c2", "transfer_to_triage", "{}")]),
         reply("", [("c3", "transfer_to_billing", "{}")]), reply("settled")]),
    "S10_two_calls_one_message_last_handoff_wins": (
        "triage", U, {"user": "ann", "tier": "x"}, {},
        [reply("", [("c1", "transfer_with_result", '{"reason": "a"}'), ("c2", "set_tier", '{"tier": "b"}'),
                    ("c3", "transfer_to_billing", "{}")]), reply("done")]),
    "S11_missing_tool_reported_and_run_continues": (
        "tools", U, {}, {}, [reply("", [("c1", "no_such_tool", "{}")]), reply("sorry")]),
    "S12_execute_tools_false_stops_before_tools": (
        "tools", U, {}, {"execute_tools": False}, [reply("", [("c1", "get_weather", W)])]),
    "S13_max_turns_counts_messages_not_turns": (
        "tools", U, {}, {"max_turns": 2},
        [reply("", [("c1", "get_weather", W)]), reply("never reached")]),
    "S14_max_turns_one": ("tools", U, {}, {"max_turns": 1}, [reply("", [("c1", "get_weather", W)])]),
    "S15_tool_exception_propagates_and_loses_run": (
        "tools", U, {}, {}, [reply("", [("c1", "get_weather", W)]), reply("", [("c2", "boom", "{}")])]),
    "S16_malformed_arguments_crash": ("tools", U, {}, {}, [reply("", [("c1", "get_weather", "{not json")])]),
    "S17_model_override": ("billing", U, {}, {"model_override": "override-model"}, [reply("x")]),
    "S18_tool_choice_and_parallel_flag": ("forced", U, {}, {}, [reply("y")]),
    "S19_handoff_to_agent_without_tools": (
        "to_bare", U, {}, {}, [reply("", [("c1", "go_bare", "{}")]), reply("bare reply")]),
    "S20_in_place_context_mutation_visible_input_untouched": (
        "billing", U, {"orig": 1}, {}, [reply("", [("c1", "mutate_ctx", '{"key": "k"}')]), reply("ok")]),
    "S21_local_named_context_variables_is_injected": (
        "tools", U, {}, {}, [reply("", [("c1", "shadowed", '{"x": "v"}')]), reply("ok")]),
    "S22_unapproved_refund_executes": (
        "billing", U, {}, {}, [reply("", [("c1", "refund", '{"item_id": "i1", "amount": 500}')]), reply("done")]),
    "S23_history_is_carried_and_only_new_messages_returned": (
        "plain", [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b", "sender": "plain"},
                  {"role": "user", "content": "c"}], {}, {}, [reply("d")]),
    "S24_stream_plain": ("plain", U, {}, {"stream": True}, [stream(["hel", "lo"])]),
    "S25_stream_tool_and_handoff": (
        "triage", U, {"user": "ann", "tier": "x"}, {"stream": True},
        [stream([], [("c1", "transfer_to_billing", "{}")]), stream(["bill", "ing"])]),
    "S26_stream_execute_tools_false": (
        "tools", U, {}, {"stream": True, "execute_tools": False}, [stream([], [("c1", "get_weather", W)])]),
}


def run_case(name):
    start, messages, ctx, kw, script = CASES[name]
    LOG.clear()
    agents = build_agents()
    client = ScriptedClient(copy.deepcopy(script))
    messages_in, ctx_in = copy.deepcopy(messages), copy.deepcopy(ctx)
    out = {"case": name}
    try:
        r = Swarm(client=client).run(agent=agents[start], messages=messages_in,
                                     context_variables=ctx_in, **kw)
        if kw.get("stream"):
            out["events"] = [proj_event(e) for e in r]
        else:
            out["response"] = proj_response(r)
    except Exception as e:  # the exception is part of the contract
        out["exception"] = {"type": type(e).__name__, "message": str(e)}
    out["requests"] = [proj_request(q) for q in client.requests]
    out["tool_log"] = copy.deepcopy(LOG)
    out["unused_script_steps"] = len(client.script)
    out["input_unchanged"] = messages_in == messages and ctx_in == ctx
    return json.loads(json.dumps(out, default=str))


def schema_case():
    """function_to_json is upstream's other tested unit; freeze its output for the tool library."""
    util = importlib.import_module(os.environ.get("SWARM_UTIL", "swarm.util"))
    fns = [get_weather, count_items, lookup_user, set_tier, mutate_ctx, boom, shadowed, refund]
    return {"case": "S27_function_to_json_schemas", "schemas": [util.function_to_json(f) for f in fns]}


def all_results():
    res = {n: run_case(n) for n in CASES}
    res["S27_function_to_json_schemas"] = schema_case()
    return res


def manifest():
    lines = []
    for p in sorted(EXPECTED.glob("*.json")):
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  expected/{p.name}")
    return "\n".join(lines) + "\n"


def main(cmd):
    if cmd == "record":
        EXPECTED.mkdir(exist_ok=True)
        for n, r in all_results().items():
            (EXPECTED / f"{n}.json").write_text(json.dumps(r, indent=2, ensure_ascii=False) + "\n")
        (HERE / "MANIFEST.sha256").write_text(manifest())
        print(f"recorded {len(CASES) + 1} cases")
        return 0
    if cmd == "check":
        bad = [n for n, r in all_results().items()
               if r != json.loads((EXPECTED / f"{n}.json").read_text())]
        for b in bad:
            print("DIFF", b)
        sealed = manifest() == (HERE / "MANIFEST.sha256").read_text()
        if not sealed:
            print("expected/ does not match MANIFEST.sha256 (fixtures were edited)")
        print(f"{len(CASES) + 1 - len(bad)}/{len(CASES) + 1} cases equal")
        return 0 if not bad and sealed else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
