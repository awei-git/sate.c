"""M · Memory: the one conversation every Worker of a swarm shares.

A swarm's Agents have no memory of their own: each reads the whole list of messages and the
context, and may change the context. Here that is one declared source with two parts, `messages` and
`context`, and what a Worker may do with each is a right it holds. Unless a `Guard` says otherwise
every Worker holds all of them, as upstream has it. Adding its own messages is not one of them:
without that there is no run.

A conversation that is kept is written down after every step, whole: the messages, the context, who
has the task, and, of a message whose calls are under way, which were made and what they came to.
The Python objects are what the run works on; the file is what is left when the run is cut off.
"""
import copy
import json

SOURCE = "conversation"
PARTS = (f"{SOURCE}.messages", f"{SOURCE}.context")
RIGHTS = ("read messages", "read context", "write context")
KEPT = ("guard", "task", "over", "first", "holder", "had", "handed", "at", "moved", "begins", "by", "batch", "messages", "context")


class Conversation:
    """The messages and the context of one run. BEGINS is how many of the messages were there before."""

    def __init__(self, messages, context_variables, keep=None):
        self.context = copy.deepcopy(context_variables)
        self.messages = copy.deepcopy(messages)
        self.begins = len(messages)
        self.keep = keep                             # what writes a text down; None: nothing is kept
        self.by = []                                 # the Worker behind each added message
        self.guard = None                            # what the run is held to, in words a file can hold (guard.py)
        self.task, self.over = None, False           # the task's number, and whether it is finished
        self.first = None                            # the Worker the run began with
        self.holder, self.had, self.handed = None, [], None     # the Worker that has it, those that had it, the last handoff
        self.at = None                               # the Worker that is to go on: not the holder, once it named another
        self.moved = None                            # the place of the message that named the other
        self.batch = None                            # the calls of the last message, until all are answered

    def added(self) -> list:
        return self.messages[self.begins:]

    def seen_by(self, worker: str) -> list:
        """The messages for a Worker with no right to the others' words: what the user said, and its own."""
        before = [m for m in self.messages[:self.begins] if m.get("role") == "user"]
        return before + [m for m, by in zip(self.added(), self.by) if by == worker]

    # -- the steps of a run. Each is on disk before the next one starts

    def held(self, worker: str, had: list, handed):
        """WORKER has the task now."""
        self.holder, self.had, self.handed = worker, list(had), handed
        self.save()

    def say(self, message: dict, calls: bool = False):
        """One message of the Worker that has the task. CALLS: the ones it asks for are now to be made."""
        self.messages.append(message)
        self.by.append(self.holder)
        self.batch = {"results": {}, "started": None, "asked": {}} if calls else None
        self.save()

    def asks(self, place: int, question: str):
        self.batch["asked"][str(place)] = question   # a place is text: it is a key in the file
        self.save()

    def starts(self, place: int):
        self.batch["started"] = place
        self.save()

    def came_to(self, place: int, value: str, context_variables: dict = {}, agent: str | None = None):
        self.batch["results"][str(place)] = {"value": value, "context_variables": context_variables, "agent": agent}
        self.batch["started"] = None
        self.save()

    def settle(self, partial, at: str | None = None, place: int | None = None):
        """What the calls of the last message came to: their answers, and the context values they set.
        AT is the Worker that call number PLACE named to go on, if one did."""
        self.moved = None if at is None else len(self.messages) + place
        self.messages.extend(partial.messages)
        self.by += [self.holder] * len(partial.messages)
        self.context.update(partial.context_variables)
        self.batch, self.at = None, at or self.holder
        self.save()

    def stays(self, why: str):
        """The Worker named to go on may not have the task. The one that has it keeps it, and is told."""
        self.messages[self.moved]["content"] = f"Error: {why}"
        self.moved, self.at = None, self.holder
        self.save()

    # -- the file: one line that says whether it is exact, and the conversation

    def save(self):
        if self.keep is None:
            return
        whole = {k: getattr(self, k) for k in KEPT}
        try:
            text = json.dumps(whole)
            exact = json.loads(text) == whole
        except (TypeError, ValueError, RecursionError):
            exact = False
        if not exact:                                # to be read by a person, and not gone on with
            text = json.dumps({**whole, **{k: repr(whole[k]) for k in ("batch", "messages", "context")}})
        self.keep(json.dumps({"exact": exact}) + "\n" + text)

    @classmethod
    def read(cls, text: str, keep=None):
        """(the conversation TEXT holds, whether it is exact)"""
        head, _, body = text.partition("\n")
        talk = cls([], {}, keep)
        for key, value in json.loads(body).items():
            setattr(talk, key, value)
        return talk, json.loads(head)["exact"]
