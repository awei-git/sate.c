# Standard library imports
import json
from collections import defaultdict
from typing import List, Callable, Union

# Package/library imports
from openai import OpenAI


# Local imports
from . import kept
from .conversation import Conversation
from .engine import CALLS, OWNER, Asked, Exchange, Here, case_id_problem, plain_name, write_atomic
from .guard import Guard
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
    def __init__(self, client=None, guard: Guard = None, state_dir=None, agents=()):
        """GUARD: what a run is held to beyond upstream (guard.py). STATE_DIR: the folder runs are kept
        in, one folder for each conversation. AGENTS: the Agents a kept run may be with, for another
        process than the one that started it. With none of them this is upstream's Swarm."""
        if not client:
            client = OpenAI()
        self.client = client
        self.guard = guard or Guard()
        self.shelf = kept.Shelf(state_dir, agents, plain_name, case_id_problem, write_atomic) if state_dir is not None else None
        if self.guard.approve and self.shelf is None and self.guard.answers is None:
            raise ValueError("a call a human has to approve needs a state_dir: the question and the answer are files there")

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
        agent: Agent = None,
        messages: List = (),
        context_variables: dict = {},
        model_override: str = None,
        debug: bool = False,
        max_turns: int = float("inf"),
        execute_tools: bool = True,
        conversation: str = None,
    ):
        asked = Asked(model_override, debug, max_turns, execute_tools)
        if agent is None and conversation is None:   # upstream looks for a sender's name before it asks anybody, where `run`
            if max_turns > 0:                        # does not
                raise AttributeError("'NoneType' object has no attribute 'name'")
            yield {"response": nobody(messages, context_variables)}
            return
        link = Lockstep()
        yield from self._events(link, self._exchange(link, asked, agent, messages, context_variables, conversation))

    def run(
        self,
        agent: Agent = None,
        messages: List = (),
        context_variables: dict = {},
        model_override: str = None,
        stream: bool = False,
        debug: bool = False,
        max_turns: int = float("inf"),
        execute_tools: bool = True,
        conversation: str = None,
    ) -> Response:
        """Upstream's `run`. With a `state_dir`, CONVERSATION is the name the run is kept under, and
        without an AGENT it starts at the one that finished the conversation's last run."""
        if stream:
            return self.run_and_stream(
                agent=agent,
                messages=messages,
                context_variables=context_variables,
                model_override=model_override,
                debug=debug,
                max_turns=max_turns,
                execute_tools=execute_tools,
                conversation=conversation,
            )
        if agent is None and conversation is None:
            return nobody(messages, context_variables)
        asked = Asked(model_override, debug, max_turns, execute_tools)
        return self._exchange(Here(), asked, agent, messages, context_variables, conversation).go()

    # -- what upstream does not have: a run that was cut off, or that waits for a human

    def resume(self, conversation: str, stream: bool = False, model_override: str = None, debug: bool = False,
               max_turns: int = float("inf"), execute_tools: bool = True):
        """Go on with a run where it stopped, with the options it was started with. A call that was made
        is not made again. It takes the guard the run was started under: with another it is refused. A run that
        is finished is answered as it was."""
        asked = Asked(model_override, debug, max_turns, execute_tools)
        if not stream:
            return self._again(Here(), asked, conversation).go()
        link = Lockstep()
        return self._events(link, self._again(link, asked, conversation))

    def saved(self, conversation: str) -> Conversation:
        """The conversation as it is on disk, to be looked at: a change to it goes nowhere."""
        return self._shelf().read(conversation)[0]

    def unfinished(self) -> dict:
        """The conversations whose run is not finished, each with the question a human has not answered, or None."""
        return self._shelf().unfinished()

    def answer(self, conversation: str, choice: str, note: str = ""):
        """The human's answer to the question CONVERSATION waits for: approve or reject. Then `resume` it."""
        self._shelf().answer(conversation, {"choice": choice, "by": OWNER, "note": note})

    def close(self, conversation: str):
        """Leave a run that is not finished as it is, so that the conversation can have another."""
        self._shelf().close(conversation)

    def _shelf(self) -> kept.Shelf:
        if self.shelf is None:
            raise ValueError("nothing is kept: this Swarm has no state_dir")
        return self.shelf

    @staticmethod
    def _events(link, exchange):
        response = yield from link.events(exchange.go)
        yield {"response": response}

    # -- one run, and where its conversation comes from

    def _exchange(self, link, asked, agent, messages, context_variables, conversation) -> Exchange:
        if self.shelf is None and conversation is None:
            return Exchange(self, link, lambda run: Conversation(messages, context_variables), asked, self.guard, agent)
        home = self._shelf().home(conversation)

        def opens(run):
            talk, last = self.shelf.new(home, messages, context_variables)
            talk.guard = self.guard.words()
            if run.first is None:
                if last is None:
                    raise ValueError(f"conversation {conversation}: nobody has it yet; name the Agent it starts with")
                run.first = run.agent(last.holder)
            return talk
        return Exchange(self, link, opens, asked, self.guard, agent, home, self.shelf.known(home))

    def _again(self, link, asked, conversation) -> Exchange:
        self._shelf().read(conversation)             # one there is
        home = self.shelf.home(conversation)
        return Exchange(self, link, lambda run: self.shelf.cut_off(conversation, self.guard.words()), asked, self.guard, None, home, self.shelf.known(home))
