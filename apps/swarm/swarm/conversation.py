"""M · Memory: the one conversation every Worker of a swarm shares.

A swarm's Agents have no memory of their own: each reads the whole list of messages and the
context, and may change the context. Here that is one declared source with two parts, `messages` and
`context`, and what a Worker may do with each part is a right it is given (`engine.py`). A Worker's
right to add its own messages is not one of them: without it there is no run.
"""
import copy

PARTS = ("messages", "context")


class Conversation:
    """The messages and the context of one run. BEGINS is how many of the messages were there before."""

    def __init__(self, messages, context_variables):
        self.context = copy.deepcopy(context_variables)
        self.messages = copy.deepcopy(messages)
        self.begins = len(messages)

    def added(self) -> list:
        return self.messages[self.begins:]

    def say(self, message: dict):
        """One message of the Worker that has the task."""
        self.messages.append(message)

    def settle(self, partial):
        """What the calls of the last message came to: their answers, and the context values they set."""
        self.messages.extend(partial.messages)
        self.context.update(partial.context_variables)
