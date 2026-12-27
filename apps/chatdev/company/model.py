"""One question to the model, as upstream asks it: its limits, its prices, its five attempts."""
from __future__ import annotations

import os
from dataclasses import dataclass

import openai
import tiktoken
from tenacity import retry, stop_after_attempt, wait_exponential

from .log import say

KEY, ADDRESS = os.environ["OPENAI_API_KEY"], os.environ.get("BASE_URL")
SETTINGS = {"temperature": 0.2, "top_p": 1.0, "n": 1, "stream": False, "stop": None, "max_tokens": None,
            "presence_penalty": 0.0, "frequency_penalty": 0.0, "logit_bias": {}, "user": ""}
TOO_LONG = {"id": None, "usage": None, "termination_reasons": ["max_tokens_exceeded_by_camel"]}


@dataclass(frozen=True)
class Model:
    name: str                                        # what upstream calls it, and what its log says
    id: str
    limit: int                                       # a talk longer than this ends the run
    room: int                                        # the prompt is taken off this, and the rest asked for as the reply
    price: tuple                                     # of 1,000 tokens, in and out
    summed: tuple                                    # the prices the closing summary uses

    def __str__(self):
        return f"ModelType.{self.name}"


MODELS = {
    "GPT_3_5_TURBO": Model("GPT_3_5_TURBO_NEW", "gpt-3.5-turbo-16k", 16384, 16384, (0.003, 0.004), (0.0005, 0.0015)),
    "GPT_4": Model("GPT_4", "gpt-4", 8192, 8192, (0.03, 0.06), (0.03, 0.06)),
    "GPT_4_TURBO": Model("GPT_4_TURBO", "gpt-4-turbo", 128000, 100000, (0.01, 0.03), (0.01, 0.03)),
    "GPT_4O": Model("GPT_4O", "gpt-4o", 128000, 4096, (0.005, 0.015), (0.005, 0.015)),
    "GPT_4O_MINI": Model("GPT_4O_MINI", "gpt-4o-mini", 128000, 16384, (0.00015, 0.0006), (0.00015, 0.0006)),
}


def _too_long(tokens: int) -> RuntimeError:
    """The talk is over the model's limit. Upstream ends the run on it, in these words."""
    return RuntimeError(f"error in ChatAgentResponse, info:{TOO_LONG | {'num_tokens': tokens}}")


def _count(text: str, model: Model) -> int:
    return len(tiktoken.encoding_for_model(model.id).encode(text))


def _ask(model: Model, messages: list) -> str:
    """One request."""
    prompt = _count("\n".join(m["content"] for m in messages), model) + 15 * len(messages)
    client = openai.OpenAI(api_key=KEY, **({"base_url": ADDRESS} if ADDRESS else {}))
    response = client.chat.completions.create(messages=messages, model=model.id, **{**SETTINGS, "max_tokens": model.room - prompt})
    used = response.usage
    say("**[OpenAI_Usage_Info Receive]**\nprompt_tokens: {}\ncompletion_tokens: {}\ntotal_tokens: {}\ncost: ${:.6f}\n".format(
        used.prompt_tokens, used.completion_tokens, used.total_tokens,
        used.prompt_tokens * model.price[0] / 1000 + used.completion_tokens * model.price[1] / 1000))
    return response.choices[0].message.content


def answer(model: Model, heard: list, said: dict, ask=_ask) -> str:
    """What the model says to SAID after what it HEARD, a list that grows by it. After a failure SAID is put
    there again: upstream's fifth attempt carries it five times."""

    @retry(wait=wait_exponential(min=5, max=60), stop=stop_after_attempt(5))
    def attempt():
        heard.append(said)
        messages = [{"role": m["role"], "content": m["content"]} for m in heard]
        tokens = 2 + sum(4 + _count(m["role"], model) + _count(m["content"], model) for m in messages)
        if tokens >= model.limit:
            return _too_long(tokens)                  # not a failure to try again
        reply = ask(model, messages)
        reply.split                                  # a reply that is no text counts as a failure
        return reply

    reply = attempt()
    if isinstance(reply, RuntimeError):
        raise reply
    return reply


def ends(reply: str) -> bool:
    """Whether REPLY closes the talk: its last line begins with the mark."""
    return reply.split("\n")[-1].startswith("<INFO>")
