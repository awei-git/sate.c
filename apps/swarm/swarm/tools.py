"""U · toolUse: what a Worker of a swarm may call.

A tool is a Python function of the Agent. `declared` is what the model is told of it, and
`dispatch` carries out the calls of one message. What a function returns is three things at once
upstream: the tool's result, the Agent that takes over, and new values for the context. `dispatch`
takes them apart: the result goes to the conversation, the Agent to a handoff (C), the values to
the context (M).
"""
import json

from .types import Response, Result
from .util import debug_print, function_to_json

CONTEXT = "context_variables"


def declared(functions) -> list:
    """The functions as the model is told of them. The context is not the model's to fill in, so it is not told."""
    tools = [function_to_json(f) for f in functions]
    for tool in tools:
        params = tool["function"]["parameters"]
        params["properties"].pop(CONTEXT, None)
        if CONTEXT in params["required"]:
            params["required"].remove(CONTEXT)
    return tools


def invoke(func, arguments, context_variables):
    """FUNC with the model's ARGUMENTS, and the context if FUNC has a name for it. Upstream looks for
    the name among all of FUNC's local variables, not only its parameters; so does this."""
    if CONTEXT in func.__code__.co_varnames:
        arguments[CONTEXT] = context_variables
    return func(**arguments)


def answer(tool_call, content) -> dict:
    """What the model is told came of TOOL_CALL."""
    return {"role": "tool", "tool_call_id": tool_call.id, "tool_name": tool_call.function.name, "content": content}


class Calls:
    """How the calls of one message are carried out when no run is around them: one after the other,
    with nothing kept."""

    def kept(self, place) -> Result | None:
        """What call number PLACE came to before, if it was made."""
        return None

    def read(self, place, text) -> dict:
        """The arguments of call number PLACE, from the TEXT the model wrote."""
        return json.loads(text)

    def make(self, place, name, func, arguments, context_variables, cast) -> Result:
        return cast(invoke(func, arguments, context_variables))

    def note(self, place, result):
        """Call number PLACE came to RESULT."""


def dispatch(tool_calls, functions, context_variables, debug, cast, calls) -> Response:
    """Every call of one message, in order. A tool nobody has is answered with an error and the rest
    go on. The new context values and the Agent that takes over (the last one named) are returned,
    not applied: a call sees only what an earlier one changed in place."""
    function_map = {f.__name__: f for f in functions}
    partial = Response(messages=[], agent=None, context_variables={})
    for place, tool_call in enumerate(tool_calls):
        name, result = tool_call.function.name, calls.kept(place)
        if result is None and name not in function_map:
            debug_print(debug, f"Tool {name} not found in function map.")
            result = Result(value=f"Error: Tool {name} not found.")
        elif result is None:
            arguments = calls.read(place, tool_call.function.arguments)
            debug_print(debug, f"Processing tool call: {name} with arguments {arguments}")
            result = calls.make(place, name, function_map[name], arguments, context_variables, cast)
        calls.note(place, result)
        partial.messages.append(answer(tool_call, result.value))
        partial.context_variables.update(result.context_variables)
        if result.agent:
            partial.agent = result.agent
    return partial
