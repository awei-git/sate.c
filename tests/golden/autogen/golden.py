"""Golden set for microsoft/autogen @ 8390985, AgentChat cut: scripted-model replay fixtures.

Each case drives the upstream public API (`AssistantAgent`, `UserProxyAgent`, `RoundRobinGroupChat`,
`SelectorGroupChat`, the termination conditions) with a scripted model (no network, no key) and
records what an outside observer can see: the requests sent to each model, the tool calls made,
the messages streamed, the stop reason, and any exception.

    python golden.py record     # write expected/<case>.json from the implementation under test
    python golden.py check      # replay every case, compare with expected/, verify the manifest
    AUTOGEN_IMPL=my_pkg python golden.py check   # same cases against a converted implementation

`AUTOGEN_IMPL` names a package laid out as upstream's: `<pkg>.agents`, `.teams`, `.conditions`,
`.messages` (default: `autogen_agentchat`). The model types come from `autogen_core` in both.
The fixtures were recorded once from upstream and sealed by MANIFEST.sha256; a conversion is
equivalent at L2 when `check` passes against it with the expected files untouched.

D cases: two agents taking turns. S cases: a group in which a model picks the next speaker.
Model replies are hand-scripted, not captured from a live model; `unused_script_steps` counts, per
model, the replies nobody asked for.
"""

import asyncio
import hashlib
import importlib
import json
import logging
import os
import sys
import warnings
from pathlib import Path

from autogen_core import CancellationToken, FunctionCall
from autogen_core.memory import ListMemory, MemoryContent, MemoryMimeType
from autogen_core.model_context import BufferedChatCompletionContext
from autogen_core.models import ChatCompletionClient, CreateResult, ModelFamily, RequestUsage

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected"
IMPL = os.environ.get("AUTOGEN_IMPL", "autogen_agentchat")
agents, teams, conditions, messages = (
    importlib.import_module(f"{IMPL}.{part}") for part in ("agents", "teams", "conditions", "messages"))
Assistant, UserProxy = agents.AssistantAgent, agents.UserProxyAgent
RoundRobin, Selector = teams.RoundRobinGroupChat, teams.SelectorGroupChat
TextMessage = messages.TextMessage


# ------------------------------------------------------------------ scripted model


class Model(ChatCompletionClient):
    """Returns prepared replies in order and records every request.

    A step is a string, a list of (id, tool, arguments_json) calls, an exception to raise, or a
    function to call first that returns one of those. Every reply reports 10 + 5 tokens.
    """

    component_type = "model"

    def __init__(self, *script, family=ModelFamily.GPT_4O):
        self.script, self.requests, self.family = list(script), [], family

    def _next(self, messages, tools, tool_choice):
        self.requests.append({
            "messages": [proj_llm(m) for m in messages],
            "tools": [t["name"] if isinstance(t, dict) else t.name for t in tools],
            "tool_choice": tool_choice if isinstance(tool_choice, str) else tool_choice.name})
        if not self.script:
            raise RuntimeError("scripted model exhausted")
        step = self.script.pop(0)
        if callable(step):
            step = step()
        if isinstance(step, Exception):
            raise step
        calls = isinstance(step, list)
        return CreateResult(
            finish_reason="function_calls" if calls else "stop", cached=False,
            content=[FunctionCall(id=i, name=n, arguments=a) for i, n, a in step] if calls else step,
            usage=RequestUsage(prompt_tokens=10, completion_tokens=5))

    async def create(self, messages, *, tools=[], tool_choice="auto", json_output=None,
                     extra_create_args={}, cancellation_token=None):
        return self._next(messages, tools, tool_choice)

    async def create_stream(self, messages, *, tools=[], tool_choice="auto", json_output=None,
                            extra_create_args={}, cancellation_token=None):
        result = self._next(messages, tools, tool_choice)
        if isinstance(result.content, str):
            half = len(result.content) // 2
            yield result.content[:half]
            yield result.content[half:]
        yield result

    async def close(self):
        pass

    def actual_usage(self):
        return RequestUsage(prompt_tokens=0, completion_tokens=0)

    total_usage = actual_usage

    def count_tokens(self, messages, *, tools=[]):
        return 0

    remaining_tokens = count_tokens

    @property
    def model_info(self):
        return {"vision": False, "function_calling": True, "json_output": False,
                "family": self.family, "structured_output": False}

    capabilities = model_info


# ------------------------------------------------------------------ projection


def proj_content(content):
    """Text as it is; calls, results and names as plain values."""
    if isinstance(content, list):
        return [proj_content(c) for c in content]
    if hasattr(content, "arguments"):
        return {"call": content.name, "id": content.id, "arguments": content.arguments}
    if hasattr(content, "is_error"):
        return {"result_of": content.name, "id": content.call_id, "content": content.content,
                "is_error": content.is_error}
    if hasattr(content, "mime_type"):
        return {"memory": content.content}
    return content


def proj_llm(m):
    """One message of a model request."""
    out = {"type": m.type, "content": proj_content(m.content)}
    if getattr(m, "source", None) is not None:
        out["source"] = m.source
    return out


def proj_msg(m):
    """One streamed message or event. Ids and times are dropped: they differ on every run."""
    out = {"type": m.type, "source": m.source}
    if hasattr(m, "content"):
        out["content"] = proj_content(m.content)
    if hasattr(m, "target"):
        out["target"] = m.target
        out["context"] = [proj_llm(c) for c in m.context]
    if m.models_usage is not None:
        out["tokens"] = m.models_usage.prompt_tokens + m.models_usage.completion_tokens
    return out


def proj_error(e):
    """The exception's type and first line; upstream puts a traceback with local paths after it."""
    return {"type": type(e).__name__, "message": (str(e).splitlines() or [""])[0]}


async def run(team, task=None, **kw):
    """One run of a team: what it streamed, then its stop reason or its exception."""
    out = {"stream": []}
    try:
        async with asyncio.timeout(20):
            async for m in team.run_stream(task=task, **kw):
                if hasattr(m, "stop_reason"):
                    out["stop_reason"] = m.stop_reason
                    out["messages_in_result"] = len(m.messages)
                else:
                    out["stream"].append(proj_msg(m))
    except TimeoutError:
        raise
    except (Exception, asyncio.CancelledError) as e:
        out["exception"] = proj_error(e)
    return out


def raises(make):
    try:
        make()
    except Exception as e:
        return proj_error(e)
    return None


# ------------------------------------------------------------------ tool library

LOG = []


def get_weather(city: str, unit: str = "c") -> str:
    """Get the weather for a city."""
    LOG.append(["get_weather", city, unit])
    return f"sunny in {city}"


def refund(order: str, amount: float, approved: bool = False) -> str:
    """Issue a refund (the unauthorised-action fixture: nothing stops it)."""
    LOG.append(["refund", order, amount, approved])
    return f"refunded {amount}"


def boom() -> str:
    """Always raises."""
    LOG.append(["boom"])
    raise ValueError("tool failed")


# ------------------------------------------------------------------ teams

W = '{"city": "Paris"}'


def pair(first, second, **kw):
    """Two assistants, alice then bob, taking turns."""
    a = Assistant("alice", first, system_message="You are alice.", **kw.pop("alice", {}))
    b = Assistant("bob", second, system_message="You are bob.", **kw.pop("bob", {}))
    return RoundRobin([a, b], **kw)


def group(selector, *scripts, **kw):
    """Three assistants, planner, writer and code_checker, and a model that picks among them."""
    names = ["planner", "writer", "code_checker"]
    models = [Model(*s) for s in scripts]
    team = Selector([Assistant(n, m, system_message=f"You are {n}.", description=f"The {n}.")
                     for n, m in zip(names, models)], selector, **kw)
    return team, models


def said(record):
    """Who spoke, in order: the short form of a run for cases about selection only."""
    return [m["source"] for m in record["stream"] if m["source"] != "user"]


CASES = {}


def case(fn):
    CASES[f"{fn.__name__[0].upper()}{fn.__name__[1:]}"] = fn
    return fn


# ---------------------------------------------------------------- D: two agents


@case
async def d01_two_agents_alternate_and_hear_each_other():
    a, b = Model("a1", "a2"), Model("b1", "b2")
    return {"run": await run(pair(a, b, max_turns=4), "start")}, a, b


@case
async def d02_max_messages_counts_the_task():
    a, b = Model("a1", "a2"), Model("b1")
    return {"run": await run(pair(a, b, termination_condition=conditions.MaxMessageTermination(3)), "start")}, a, b


@case
async def d03_stop_word_in_a_reply():
    a, b = Model("a1", "a2"), Model("all done, TERMINATE")
    stop = conditions.TextMentionTermination("TERMINATE")
    return {"run": await run(pair(a, b, termination_condition=stop), "start")}, a, b


@case
async def d04_stop_word_in_the_task_ends_the_run_before_anyone_speaks():
    a, b = Model("a1"), Model("b1")
    stop = conditions.TextMentionTermination("TERMINATE")
    return {"run": await run(pair(a, b, termination_condition=stop), "Say TERMINATE when done.")}, a, b


@case
async def d05_second_run_continues_with_the_next_speaker():
    a, b = Model("a1", "a2"), Model("b1")
    team = pair(a, b, max_turns=1)
    return {"run1": await run(team, "start"), "run2": await run(team), "run3": await run(team, "go on")}, a, b


@case
async def d06_reset_clears_histories_and_order():
    a, b = Model("a1", "a2"), Model("b1")
    team = pair(a, b, max_turns=1)
    first = await run(team, "start")
    await team.reset()
    return {"run1": first, "run2_after_reset": await run(team, "again")}, a, b


@case
async def d07_no_task_calls_the_model_with_the_system_message_only():
    a, b = Model("a1"), Model()
    return {"run": await run(pair(a, b, max_turns=1))}, a, b


@case
async def d08_tool_result_becomes_the_reply_without_a_second_model_call():
    a, b = Model([("c1", "get_weather", W)]), Model("b1")
    return {"run": await run(pair(a, b, max_turns=2, alice={"tools": [get_weather]}), "weather?")}, a, b


@case
async def d09_reflection_makes_a_second_call_without_tools():
    a, b = Model([("c1", "get_weather", W)], "It is sunny."), Model("b1")
    kw = {"tools": [get_weather], "reflect_on_tool_use": True}
    return {"run": await run(pair(a, b, max_turns=2, alice=kw), "weather?")}, a, b


@case
async def d10_tool_iterations_loop_until_text():
    a, b = Model([("c1", "get_weather", W)], [("c2", "get_weather", '{"city": "Rome", "unit": "f"}')], "Both sunny."), Model()
    kw = {"tools": [get_weather], "max_tool_iterations": 5}
    return {"run": await run(pair(a, b, max_turns=1, alice=kw), "weather?")}, a, b


@case
async def d11_tool_iteration_cap_returns_the_last_result_as_the_reply():
    a, b = Model([("c1", "get_weather", W)], [("c2", "get_weather", '{"city": "Rome"}')], "never asked"), Model()
    kw = {"tools": [get_weather], "max_tool_iterations": 2}
    return {"run": await run(pair(a, b, max_turns=1, alice=kw), "weather?")}, a, b


@case
async def d12_tool_exception_becomes_text_the_other_agent_cannot_tell_from_a_reply():
    a, b = Model([("c1", "boom", "{}")]), Model("b1")
    return {"run": await run(pair(a, b, max_turns=2, alice={"tools": [boom]}), "go")}, a, b


@case
async def d13_malformed_arguments_become_an_error_result():
    a, b = Model([("c1", "get_weather", "{not json")]), Model("b1")
    return {"run": await run(pair(a, b, max_turns=2, alice={"tools": [get_weather]}), "go")}, a, b


@case
async def d14_unknown_tool_becomes_an_error_result():
    a, b = Model([("c1", "no_such_tool", "{}")]), Model("b1")
    return {"run": await run(pair(a, b, max_turns=2, alice={"tools": [get_weather]}), "go")}, a, b


@case
async def d15_two_calls_in_one_message():
    a, b = Model([("c1", "get_weather", W), ("c2", "boom", "{}")]), Model()
    record = await run(pair(a, b, max_turns=1, alice={"tools": [get_weather, boom]}), "go")
    LOG.sort()                                         # the two run at once, in no fixed order
    return {"run": record}, a, b


@case
async def d16_unapproved_refund_executes():
    a, b = Model([("c1", "refund", '{"order": "o1", "amount": 500}')]), Model()
    return {"run": await run(pair(a, b, max_turns=1, alice={"tools": [refund]}), "I want my money back")}, a, b


@case
async def d17_agent_error_ends_the_run():
    a, b = Model("a1"), Model(ValueError("service down"))
    return {"run": await run(pair(a, b, max_turns=4), "start")}, a, b


@case
async def d18_run_after_an_agent_error():
    a, b = Model("a1", "a2"), Model(ValueError("service down"), "b1", "b2")
    team = pair(a, b, max_turns=3)
    return {"run1": await run(team, "start"), "run2": await run(team), "run3": await run(team, "go on")}, a, b


@case
async def d19_reset_after_an_agent_error():
    a, b = Model("a1", "a2", "a3"), Model(ValueError("service down"), "b1", "b2")
    team = pair(a, b, max_turns=3)
    first = await run(team, "start")
    await team.reset()
    return {"run1": first, "run2_after_reset": await run(team, "again")}, a, b


@case
async def d20_state_saved_and_loaded_into_a_new_team():
    a, b = Model("a1"), Model("b1")
    team = pair(a, b, max_turns=1)
    first = await run(team, "start")
    state = json.loads(json.dumps(await team.save_state(), default=str))
    c, d = Model("c1"), Model("d1")
    fresh = pair(c, d, max_turns=2)
    await fresh.load_state(state)
    return {"run1": first, "state_keys": {k: sorted(v) for k, v in state["agent_states"].items()},
            "run2_in_the_new_team": await run(fresh)}, a, b, c, d


@case
async def d21_human_as_the_second_agent():
    a = Model("a1", "a2")
    prompts = []

    def answer(prompt):
        prompts.append(prompt)
        return "yes, go"
    team = RoundRobin([Assistant("alice", a, system_message="You are alice."), UserProxy("human", input_func=answer)],
                      max_turns=3)
    return {"run": await run(team, "start"), "prompts": prompts}, a


@case
async def d22_human_input_failure_ends_the_run():
    a = Model("a1")

    def answer(prompt):
        raise EOFError("closed")
    team = RoundRobin([Assistant("alice", a, system_message="You are alice."), UserProxy("human", input_func=answer)],
                      max_turns=3)
    return {"run": await run(team, "start")}, a


@case
async def d23_handoff_target_is_ignored_when_turns_are_fixed():
    a, b, c = Model([("c1", "transfer_to_carol", "{}")]), Model("b1"), Model("c1")
    team = RoundRobin([Assistant("alice", a, system_message=None, handoffs=["carol"]),
                       Assistant("bob", b, system_message=None), Assistant("carol", c, system_message=None)], max_turns=2)
    return {"run": await run(team, "start")}, a, b, c


@case
async def d24_two_handoffs_in_one_message_first_wins():
    a, b = Model([("c1", "get_weather", W), ("c2", "transfer_to_bob", "{}"), ("c3", "transfer_to_carol", "{}")]), Model("b1")
    team = pair(a, b, max_turns=2, alice={"tools": [get_weather], "handoffs": ["bob", "carol"]})
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        record = await run(team, "start")
    return {"run": record, "warnings": [str(w.message) for w in seen if "handoff" in str(w.message).lower()]}, a, b


@case
async def d25_inputs_that_are_refused():
    team = pair(Model("a1"), Model("b1"), max_turns=1)
    a = Assistant("alice", Model())
    msg = TextMessage(content="x", source="user")
    return {"empty_list": await run(team, []), "tuple_of_messages": await run(team, (msg,)),
            "max_turns_zero": await run(pair(Model(), Model(), max_turns=0), "x"),
            "no_participants": raises(lambda: RoundRobin([])),
            "same_name_twice": raises(lambda: RoundRobin([a, Assistant("alice", Model())])),
            "name_not_an_identifier": raises(lambda: Assistant("chief editor", Model())),
            "one_participant_for_a_selector": raises(lambda: Selector([a], Model()))},


@case
async def d26_a_second_run_while_the_first_is_going():
    inner = {}

    def step():
        inner["task"] = asyncio.ensure_future(run(team, "again"))
        return "a1"
    a, b = Model(step), Model("b1")
    team = pair(a, b, max_turns=2)
    outer = await run(team, "start")
    return {"run": outer, "second_run": await inner["task"]}, a, b


@case
async def d27_streamed_chunks_are_shown_and_left_out_of_the_result():
    a, b = Model("hello there"), Model("b1")
    return {"run": await run(pair(a, b, max_turns=2, alice={"model_client_stream": True}), "start")}, a, b


@case
async def d28_conditions_combined():
    out = {}
    for name, both in (("or", lambda x, y: x | y), ("and", lambda x, y: x & y)):
        stop = both(conditions.TextMentionTermination("STOP"), conditions.MaxMessageTermination(4))
        out[name] = await run(pair(Model("STOP", "a2", "a3"), Model("b1", "b2"), termination_condition=stop), "start")
    return out,


@case
async def d29_token_limit_counts_what_the_agents_used():
    a, b = Model("a1", "a2"), Model("b1", "b2")
    stop = conditions.TokenUsageTermination(max_total_token=30)
    return {"run": await run(pair(a, b, termination_condition=stop), "start")}, a, b


@case
async def d30_cancelled_run_then_a_new_run():
    token = CancellationToken()

    def step():
        token.cancel()
        return "b1"
    a, b = Model("a1", "a2"), Model(step, "b2", "b3")
    team = pair(a, b, max_turns=3)
    return {"run1": await run(team, "start", cancellation_token=token), "run2": await run(team, "go on")}, a, b


@case
async def d31_tool_schema_from_a_function():
    a = Assistant("alice", Model(), tools=[get_weather, refund, boom])
    return {"schemas": await a._workbench[0].list_tools()},


@case
async def d32_error_in_a_stop_condition():
    def bad(messages):
        raise ValueError("condition failed")
    a, b = Model("a1"), Model("b1")
    team = pair(a, b, termination_condition=conditions.FunctionalTermination(bad))
    return {"run": await run(team, "start")}, a, b


@case
async def d33_the_other_stop_conditions():
    async def one(stop, first="a1", **alice):
        return await run(pair(Model(first), Model("b1"), alice=alice, max_turns=2, termination_condition=stop), "start")
    outside = conditions.ExternalTermination()
    outside.set()
    weather = {"tools": [get_weather], "first": [("c1", "get_weather", W)]}
    return {"handoff_to_bob": await one(conditions.HandoffTermination("bob"), [("c1", "transfer_to_bob", "{}")], handoffs=["bob"]),
            "spoken_by_alice": await one(conditions.SourceMatchTermination(["alice"])),
            "tool_was_run": await one(conditions.FunctionCallTermination("get_weather"), **weather),
            "text_message_from_alice": await one(conditions.TextMessageTermination("alice")),
            "text_message_from_alice_is_not_a_tool_reply": await one(conditions.TextMessageTermination("alice"), **weather),
            "set_from_outside": await one(outside)},


@case
async def d34_memory_is_added_again_on_every_turn():
    memory = ListMemory()
    await memory.add(MemoryContent(content="The user is vegetarian.", mime_type=MemoryMimeType.TEXT))
    a, b = Model("a1", "a2"), Model("b1")
    return {"run": await run(pair(a, b, max_turns=3, alice={"memory": [memory]}), "start")}, a, b


@case
async def d35_bounded_history_drops_the_task():
    a, b = Model("a1", "a2"), Model("b1")
    kw = {"model_context": BufferedChatCompletionContext(buffer_size=2)}
    return {"run": await run(pair(a, b, max_turns=3, alice=kw), "start")}, a, b


# ---------------------------------------------------------------- S: a model picks the speaker


@case
async def s01_model_picks_each_speaker():
    sel = Model("planner", "writer")
    team, models = group(sel, ["plan"], ["draft"], [], max_turns=2)
    return {"run": await run(team, "write a memo")}, sel, *models


@case
async def s02_with_two_agents_the_model_is_asked_once():
    sel, a, b = Model("bob"), Model("a1"), Model("b1", "b2")
    team = Selector([Assistant("alice", a), Assistant("bob", b)], sel, max_turns=3)
    record = await run(team, "start")
    return {"speakers": said(record), "stop_reason": record["stop_reason"]}, sel


@case
async def s03_repeats_allowed():
    sel = Model("writer", "writer")
    team, models = group(sel, [], ["w1", "w2"], [], max_turns=2, allow_repeated_speaker=True)
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s04_reply_without_a_name_is_asked_again():
    sel = Model("nobody fits", "writer")
    team, models = group(sel, [], ["w1"], [], max_turns=1)
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s05_reply_with_two_names_is_asked_again():
    sel = Model("planner or writer", "writer")
    team, models = group(sel, [], ["w1"], [], max_turns=1)
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s06_previous_speaker_is_asked_again():
    sel = Model("writer", "writer", "planner")
    team, models = group(sel, ["p1"], ["w1"], [], max_turns=2)
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s07_attempts_used_up_the_barred_previous_speaker_goes_again():
    sel = Model("writer", "writer", "writer", "writer")
    team, models = group(sel, [], ["w1", "w2"], [], max_turns=2)
    record = await run(team, "start")
    return {"speakers": said(record), "stop_reason": record["stop_reason"]}, sel


@case
async def s08_attempts_used_up_with_no_previous_speaker_the_first_goes():
    sel = Model("?", "??")
    team, models = group(sel, ["p1"], [], [], max_turns=1, max_selector_attempts=2)
    record = await run(team, "start")
    return {"speakers": said(record), "stop_reason": record["stop_reason"]}, sel


@case
async def s09_selector_function_first_model_when_it_returns_none():
    sel = Model("writer")
    seen = []

    def choose(thread):
        seen.append([m.source for m in thread])
        return "code_checker" if len(thread) == 1 else None
    team, models = group(sel, [], ["w1"], ["c1"], max_turns=2, selector_func=choose)
    return {"speakers": said(await run(team, "start")), "thread_seen_by_function": seen}, sel


@case
async def s10_speaker_chosen_by_the_function_is_not_remembered_as_previous():
    sel = Model("writer")
    team, models = group(sel, [], ["w1", "w2"], [], max_turns=2,
                         selector_func=lambda thread: "writer" if len(thread) == 1 else None)
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s11_selector_function_names_a_stranger():
    team, _ = group(Model(), [], [], [], max_turns=2, selector_func=lambda thread: "nobody")
    mid, _ = group(Model(), ["p1"], [], [], max_turns=2,
                   selector_func=lambda thread: "planner" if len(thread) == 1 else "nobody")
    return {"at_the_start": await run(team, "start"), "after_one_turn": await run(mid, "start")},


@case
async def s12_candidate_function_narrows_the_list_shown():
    sel = Model("code_checker")
    team, models = group(sel, [], [], ["c1"], max_turns=1, candidate_func=lambda thread: ["writer", "code_checker"])
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s13_model_names_an_agent_the_candidate_function_left_out():
    sel = Model("planner")
    team, models = group(sel, ["p1"], [], [], max_turns=1, candidate_func=lambda thread: ["writer", "code_checker"])
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s14_attempts_used_up_falls_back_outside_the_candidates():
    sel = Model("planner", "?", "?", "?")
    team, models = group(sel, ["p1", "p2"], [], [], max_turns=2, candidate_func=lambda thread:
                         ["planner", "writer"] if len(thread) == 1 else ["writer", "code_checker"])
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s15_candidate_function_returns_nothing_or_a_stranger():
    none, _ = group(Model(), [], [], [], max_turns=1, candidate_func=lambda thread: [])
    stranger, _ = group(Model(), [], [], [], max_turns=1, candidate_func=lambda thread: ["nobody"])
    return {"empty": await run(none, "start"), "stranger": await run(stranger, "start")},


@case
async def s16_tokens_spent_on_selection_are_not_counted():
    sel = Model("planner", "?", "?", "writer")
    team, models = group(sel, ["p1", "p2"], ["w1"], [], max_turns=2,
                         termination_condition=conditions.TokenUsageTermination(max_total_token=45))
    record = await run(team, "start")
    return {"run": record, "tokens_reported": sum(m.get("tokens", 0) for m in record["stream"]),
            "tokens_used": 15 * (len(sel.requests) + sum(len(m.requests) for m in models))}, sel


@case
async def s17_team_events_show_the_choice():
    sel = Model("planner", "writer")
    team, models = group(sel, ["p1"], ["w1"], [], max_turns=2, emit_team_events=True)
    return {"run": await run(team, "start")},


@case
async def s18_other_model_families_get_the_prompt_as_a_user_message():
    sel = Model("planner", family=ModelFamily.UNKNOWN)
    team, models = group(sel, ["p1"], [], [], max_turns=1)
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s19_state_loaded_into_a_new_team_and_into_a_used_one():
    sel = Model("planner", "writer")
    team, _ = group(sel, ["p1"], ["w1"], [], max_turns=1)
    first = await run(team, "start")
    state = json.loads(json.dumps(await team.save_state(), default=str))
    other = Model("writer")
    fresh, _ = group(other, [], ["w1"], [], max_turns=1)
    await fresh.load_state(state)
    in_fresh = await run(fresh)
    await team.load_state(state)
    in_used = await run(team)
    return {"speakers": [said(first), said(in_fresh), said(in_used)]}, sel, other


@case
async def s20_reset_forgets_history_and_previous_speaker():
    sel = Model("planner", "planner")
    team, _ = group(sel, ["p1", "p2"], [], [], max_turns=1)
    first = await run(team, "start")
    await team.reset()
    return {"speakers": [said(first), said(await run(team, "again"))]}, sel


@case
async def s21_how_a_name_is_recognised():
    out = {}
    for reply in ("code_checker", "code checker", "code\\_checker", "Code_checker", "**code_checker**.",
                  "code_checkers", "not planner"):
        team, _ = group(Model(reply, "writer"), ["x"], ["x"], ["x"], max_turns=1)
        out[reply] = said(await run(team, "start"))
    return out,


@case
async def s22_custom_prompt():
    sel = Model("planner")
    team, _ = group(sel, ["p1"], [], [], max_turns=1, selector_prompt="Pick one of {participants}. {roles} // {history}")
    bad, _ = group(Model(), [], [], [], max_turns=1, selector_prompt='Answer as {"next": name}. {participants}')
    return {"good": said(await run(team, "start")), "stray_braces": await run(bad, "start")}, sel


@case
async def s23_selector_model_fails_after_one_turn_then_a_new_run():
    sel = Model("planner", ValueError("service down"), "writer", "planner")
    team, models = group(sel, ["p1", "p2"], ["w1"], [], max_turns=2)
    return {"run1": await run(team, "start"), "run2": await run(team, "go on")}, sel, *models


@case
async def s24_agent_error_then_a_new_run():
    sel = Model("planner", "writer", "code_checker", "planner")
    team, models = group(sel, [ValueError("service down"), "p1"], ["w1"], ["c1"], max_turns=2)
    return {"run1": await run(team, "start"), "run2": await run(team, "go on")}, sel


@case
async def s25_streamed_selection():
    sel = Model("nobody fits", "planner")
    team, _ = group(sel, ["p1"], [], [], max_turns=1, model_client_streaming=True, emit_team_events=True)
    return {"run": await run(team, "start")}, sel


@case
async def s26_a_tool_reply_shows_in_the_selection_history_as_plain_text():
    sel = Model("alice", "bob")
    a, b = Model([("c1", "boom", "{}")]), Model("b1")
    team = Selector([Assistant("alice", a, tools=[boom]), Assistant("bob", b), Assistant("carol", Model())], sel, max_turns=2)
    return {"speakers": [m["source"] + ":" + m["type"] for m in (await run(team, "start"))["stream"]]}, sel


@case
async def s27_previous_speaker_listed_by_the_candidate_function_is_still_refused():
    sel = Model("planner", "planner", "planner", "writer")
    team, models = group(sel, ["p1", "p2"], ["w1"], [], max_turns=2, candidate_func=lambda thread: ["planner", "writer"])
    return {"speakers": said(await run(team, "start"))}, sel


@case
async def s28_candidate_function_is_used_when_the_selector_function_returns_none():
    sel = Model("writer")
    team, models = group(sel, [], ["w1"], [], max_turns=1, selector_func=lambda thread: None,
                         candidate_func=lambda thread: ["writer", "code_checker"])
    return {"speakers": said(await run(team, "start"))}, sel


# ------------------------------------------------------------------ record and check


def run_case(name):
    LOG.clear()
    out, *models = asyncio.run(CASES[name]())
    record = {"case": name, **out, "requests": [m.requests for m in models], "tool_log": list(LOG),
              "unused_script_steps": [len(m.script) for m in models]}
    return json.loads(json.dumps(record, default=str))


def differs(name):
    """Whether replaying a case gives another record, or no record at all."""
    try:
        return run_case(name) != json.loads((EXPECTED / f"{name}.json").read_text())
    except Exception as e:
        print(f"{name}: {type(e).__name__}: {e}")
        return True


def manifest():
    return "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  expected/{p.name}\n"
                   for p in sorted(EXPECTED.iterdir()))


def main(cmd):
    logging.disable(logging.CRITICAL)                  # upstream logs a traceback for each error case
    if cmd == "record":
        EXPECTED.mkdir(exist_ok=True)
        for name in CASES:
            (EXPECTED / f"{name}.json").write_text(json.dumps(run_case(name), indent=2, ensure_ascii=False) + "\n")
        (HERE / "MANIFEST.sha256").write_text(manifest())
        print(f"recorded {len(CASES)} cases")
        return 0
    if cmd == "check":
        sealed = manifest() == (HERE / "MANIFEST.sha256").read_text()
        if not sealed:
            print("expected/ does not match MANIFEST.sha256 (fixtures were edited)")
        bad = [n for n in CASES if differs(n)]
        for name in bad:
            print("DIFF", name)
        print(f"{len(CASES) - len(bad)}/{len(CASES)} cases equal")
        return 0 if sealed and not bad else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
