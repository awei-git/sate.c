# Standard library imports
import json
from collections import defaultdict
from typing import List, Callable, Union

# Package/library imports
from openai import OpenAI


# Local imports
from .conversation import Conversation
from .engine import CALLS, Asked, Exchange, Here
from .lockstep import Lockstep
from .tools import Calls, declared, dispatch
from .util import debug_print
from .types import (
    Agent,
    AgentFunction,
    ChatCompletionMessage,
    ChatCompletionMessageToolCall,
    Function,
    Response,
    Result,
)


def nobody(messages, context_variables) -> Response:
    """A run with no Agent, as upstream answers it: nobody is asked."""
    return Response(messages=[], agent=None, context_variables=Conversation(messages, context_variables).context)


class Swarm:
    def __init__(self, client=None):
        if not client:
            client = OpenAI()
        self.client = client

    def get_chat_completion(
        self,
        agent: Agent,
        history: List,
        context_variables: dict,
        model_override: str,
        stream: bool,
        debug: bool,
    ) -> ChatCompletionMessage:
        context_variables = defaultdict(str, context_variables)
        instructions = (
            agent.instructions(context_variables)
            if callable(agent.instructions)
            else agent.instructions
        )
        messages = [{"role": "system", "content": instructions}] + history
        debug_print(debug, "Getting chat completion for...:", messages)

        tools = declared(agent.functions)
        create_params = {
            "model": model_override or agent.model,
            "messages": messages,
            "tools": tools or None,
            "tool_choice": agent.tool_choice,
            "stream": stream,
        }

        if tools:
            create_params["parallel_tool_calls"] = agent.parallel_tool_calls

        return self.client.chat.completions.create(**create_params)

    def handle_function_result(self, result, debug) -> Result:
        match result:
            case Result() as result:
                return result

            case Agent() as agent:
                return Result(
                    value=json.dumps({"assistant": agent.name}),
                    agent=agent,
                )
            case _:
                try:
                    return Result(value=str(result))
                except Exception as e:
                    error_message = f"Failed to cast response to string: {result}. Make sure agent functions return a string or Result object. Error: {str(e)}"
                    debug_print(debug, error_message)
                    raise TypeError(error_message)

    def handle_tool_calls(
        self,
        tool_calls: List[ChatCompletionMessageToolCall],
        functions: List[AgentFunction],
        context_variables: dict,
        debug: bool,
    ) -> Response:
        return dispatch(tool_calls, functions, context_variables, debug,
                        lambda raw: self.handle_function_result(raw, debug), CALLS.get() or Calls())

    def run_and_stream(
        self,
        agent: Agent,
        messages: List,
        context_variables: dict = {},
        model_override: str = None,
        debug: bool = False,
        max_turns: int = float("inf"),
        execute_tools: bool = True,
    ):
        asked = Asked(model_override, debug, max_turns, execute_tools)
        if agent is None:                            # upstream looks for a sender's name before it asks anybody, where `run`
            if max_turns > 0:                        # does not
                raise AttributeError("'NoneType' object has no attribute 'name'")
            yield {"response": nobody(messages, context_variables)}
            return
        link = Lockstep()
        exchange = Exchange(self, link, agent, messages, context_variables, asked)
        response = yield from link.events(exchange.go)
        yield {"response": response}

    def run(
        self,
        agent: Agent,
        messages: List,
        context_variables: dict = {},
        model_override: str = None,
        stream: bool = False,
        debug: bool = False,
        max_turns: int = float("inf"),
        execute_tools: bool = True,
    ) -> Response:
        if stream:
            return self.run_and_stream(
                agent=agent,
                messages=messages,
                context_variables=context_variables,
                model_override=model_override,
                debug=debug,
                max_turns=max_turns,
                execute_tools=execute_tools,
            )
        if agent is None:
            return nobody(messages, context_variables)
        asked = Asked(model_override, debug, max_turns, execute_tools)
        return Exchange(self, Here(), agent, messages, context_variables, asked).go()
