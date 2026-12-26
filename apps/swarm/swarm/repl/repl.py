import json

from swarm import Stopped, Swarm


def process_and_print_streaming_response(response):
    content = ""
    last_sender = ""

    for chunk in response:
        if "sender" in chunk:
            last_sender = chunk["sender"]

        if "content" in chunk and chunk["content"] is not None:
            if not content and last_sender:
                print(f"\033[94m{last_sender}:\033[0m", end=" ", flush=True)
                last_sender = ""
            print(chunk["content"], end="", flush=True)
            content += chunk["content"]

        if "tool_calls" in chunk and chunk["tool_calls"] is not None:
            for tool_call in chunk["tool_calls"]:
                f = tool_call["function"]
                name = f["name"]
                if not name:
                    continue
                print(f"\033[94m{last_sender}: \033[95m{name}\033[0m()")

        if "delim" in chunk and chunk["delim"] == "end" and content:
            print()  # End of response message
            content = ""

        if "response" in chunk:
            return chunk["response"]


def pretty_print_messages(messages) -> None:
    for message in messages:
        if message["role"] != "assistant":
            continue

        # print agent name in blue
        print(f"\033[94m{message['sender']}\033[0m:", end=" ")

        # print response, if any
        if message["content"]:
            print(message["content"])

        # print tool calls in purple, if any
        tool_calls = message.get("tool_calls") or []
        if len(tool_calls) > 1:
            print()
        for tool_call in tool_calls:
            f = tool_call["function"]
            name, args = f["name"], f["arguments"]
            arg_str = json.dumps(json.loads(args)).replace(":", "=")
            print(f"\033[95m{name}\033[0m({arg_str[1:-1]})")


def shown(run, stream):
    """The Response of RUN(), printed as it comes, or when it is there."""
    if stream:
        return process_and_print_streaming_response(run())
    response = run()
    pretty_print_messages(response.messages)
    return response


def ask_human(client, stop, stream, debug):
    """The Response of a run that waits for a human, once every question it puts is answered."""
    while stop.question and stop.conversation:
        asked = client.unfinished()[stop.conversation]
        choices = asked["choices"]
        choice = None
        while choice not in choices:
            choice = input(f"\033[90m{asked['agent']} wants {asked['function']}({asked['arguments']}): {' or '.join(choices)}?\033[0m ")
        client.answer(stop.conversation, choice, input("\033[90mWhy (may be empty)\033[0m: "))
        try:
            return shown(lambda: client.resume(stop.conversation, stream=stream, debug=debug), stream)
        except Stopped as again:
            stop = again
    raise stop


def run_demo_loop(
    starting_agent, context_variables=None, stream=False, debug=False, client=None
) -> None:
    """CLIENT: a Swarm of your own, with a guard. A call a human has to approve is asked about here."""
    client = client or Swarm()
    print("Starting Swarm CLI 🐝")

    messages = []
    agent = starting_agent

    while True:
        user_input = input("\033[90mUser\033[0m: ")
        messages.append({"role": "user", "content": user_input})

        try:
            response = shown(lambda: client.run(
                agent=agent,
                messages=messages,
                context_variables=context_variables or {},
                stream=stream,
                debug=debug,
            ), stream)
        except Stopped as stop:
            response = ask_human(client, stop, stream, debug)

        messages.extend(response.messages)
        agent = response.agent
