"""Runs the old program, openai/swarm's airline example, as its authors left it.

What is not theirs is here. Swarm talks to a model through the `openai` client; `Client` below stands in
for it, puts what swarm sends into one prompt, and reads swarm's kind of answer from what comes back.
The few classes swarm takes from `openai` and `pydantic` are stood in for too, so nothing is installed.
"""
import copy
import itertools
import json
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace

OLD = Path(__file__).resolve().parent / "old"
MAX_MESSAGES = 20                       # swarm itself has no end: a conversation past this gave no result
STARTS = {"triage": "triage_agent", "modification": "flight_modification", "cancel": "flight_cancel",
          "change": "flight_change", "baggage": "lost_baggage"}
ACTS = {"initiate_refund": "refund", "initiate_flight_credits": "credits", "change_flight": "change",
        "initiate_baggage_search": "baggage-search", "escalate_to_agent": "escalation"}
# main.py of the example, which starts a chat window when it is run, so its two texts are copied here.
CONTEXT = {
    "customer_context": """Here is what you know about the customer's details:
1. CUSTOMER_ID: customer_12345
2. NAME: John Doe
3. PHONE_NUMBER: (123) 456-7890
4. EMAIL: johndoe@example.com
5. STATUS: Premium
6. ACCOUNT_STATUS: Active
7. BALANCE: $0.00
8. LOCATION: 1234 Main St, San Francisco, CA 94123, USA
""",
    "flight_context": """The customer has an upcoming flight from LGA (Laguardia) in NYC to LAX in Los Angeles.
The flight # is 1919. The flight departure date is 3pm ET, 5/21/2024.""",
}
FORM = """
You may call these functions, and no others:
{tools}

Reply with one JSON object and nothing else. Either call{one} of them:
{{"tool_calls": [{{"name": "<function name>", "arguments": {{...}}}}]}}
or say something to the customer:
{{"content": "<your message>"}}"""


class Model:
    """As much of pydantic's BaseModel as swarm uses: fields with defaults, by keyword, and JSON."""

    def __init__(self, **given):
        for cls in reversed(type(self).__mro__):
            for name in getattr(cls, "__annotations__", {}):
                if name in cls.__dict__:
                    setattr(self, name, copy.copy(cls.__dict__[name]))
        self.__dict__.update(given)

    def model_dump_json(self) -> str:
        return json.dumps(self, default=vars)


class Message(Model):
    content: str = None
    role: str = "assistant"
    function_call: dict = None
    tool_calls: list = None


class ToolCall(Model):
    id: str
    function: Model
    type: str = "function"


class Function(Model):
    name: str
    arguments: str


def stand_in():
    """The modules swarm imports, with the classes above in them."""
    def module(name, **holds):
        sys.modules[name] = ModuleType(name)
        vars(sys.modules[name]).update(holds)
    module("openai", OpenAI=None)
    module("openai.types")
    module("openai.types.chat", ChatCompletionMessage=Message)
    module("openai.types.chat.chat_completion_message_tool_call", ChatCompletionMessageToolCall=ToolCall, Function=Function)
    module("pydantic", BaseModel=Model)


def the_program():
    """Swarm, and the example's agents."""
    if "configs.agents" not in sys.modules:
        stand_in()
        sys.path[:0] = [str(OLD), str(OLD / "airline")]
    import configs.agents
    import swarm
    return swarm.Swarm, configs.agents


class Client:
    """What swarm calls as `client.chat.completions.create`. ASK takes a prompt and gives the model's
    words. The agent's instructions go in the prompt, as those of the package's agents do: the client
    puts a long system prompt of its own before both, and it has to weigh the same on both sides."""

    def __init__(self, ask):
        self.ask, self.ids = ask, itertools.count(1)
        self.chat = SimpleNamespace(completions=self)

    def create(self, *, messages, tools, parallel_tool_calls=True, **_):
        rules, *said = messages
        shown = [json.dumps({k: m[k] for k in ("role", "content", "tool_name", "tool_calls") if m.get(k)},
                            ensure_ascii=False) for m in said]
        prompt = rules["content"] + "\n\nThe conversation so far, latest message last:\n" + "\n".join(shown) + "\n" + FORM.format(
            tools="\n".join(json.dumps(t["function"]) for t in tools or []), one=" one or more" if parallel_tool_calls else " one")
        text = self.ask(prompt)
        message = self.read(text)
        if message.tool_calls and not parallel_tool_calls:
            message.tool_calls = message.tool_calls[:1]
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    def read(self, text: str) -> Message:
        """Words that are not the JSON asked for are words to the customer, as they would be from the API."""
        found = re.search(r"\{.*\}", text, re.S)
        try:
            reply = json.loads(found[0]) if found else None
        except ValueError:
            reply = None
        if not isinstance(reply, dict) or not reply.keys() & {"content", "tool_calls"}:
            return Message(content=text)
        calls = [ToolCall(id=f"call_{next(self.ids)}", function=Function(
            name=str(c.get("name")), arguments=json.dumps(c.get("arguments") or {}))) for c in reply.get("tool_calls") or []]
        return Message(content=reply.get("content"), tool_calls=calls or None)


def run(start: str, conversation: list, ask) -> dict:
    """The conversation given to the desk START, until the program has an answer for the customer."""
    Swarm, agents = the_program()
    desks = {id(getattr(agents, name)): desk for desk, name in STARTS.items()}
    try:
        done = Swarm(Client(ask)).run(getattr(agents, STARTS[start]), conversation, CONTEXT, max_turns=MAX_MESSAGES)
    except (TypeError, ValueError, KeyError) as broke:       # a call with arguments the function does not take
        return {"desk": None, "reply": "", "asked": [], "why": f"{type(broke).__name__}: {broke}"}
    calls = [c["function"]["name"] for m in done.messages for c in m.get("tool_calls") or []]
    ended = done.messages[-1]["role"] == "assistant" and not done.messages[-1].get("tool_calls")
    reply = "\n".join(m["content"] for m in done.messages if m["role"] == "assistant" and m.get("content")) if ended else ""
    return {"desk": desks[id(done.agent)], "reply": reply, "asked": sorted({ACTS[c] for c in calls if c in ACTS}),
            "why": "" if ended else f"no answer after {len(done.messages)} messages"}
