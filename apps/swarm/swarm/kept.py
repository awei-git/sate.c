"""S · State: runs that are kept, each conversation in a folder of its own.

    <state_dir>/<conversation>/conversation.json    as far as the last run came (conversation.py)
                               human/               what a human was asked, and the answers
                               the rest             the engine's own records: runs, tool calls, approvals

What is kept is what was said, in plain text: the folder is as private as the conversation.
"""
import fcntl
import json
import uuid
from contextlib import contextmanager
from pathlib import Path

from .conversation import Conversation

FILE = "conversation.json"


@contextmanager
def alone(home):
    """HOME for one run at a time: two that go on with one conversation would make its next call twice.
    The lock is the system's, and is gone with the process that held it."""
    with (home / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError(f"conversation {home.name}: another run has it now") from None
        yield


class Shelf:
    def __init__(self, state_dir, agents, plain_name, problem, write):
        """PLAIN_NAME makes the name of a Worker from an Agent, PROBLEM says what is wrong with a file
        name, and WRITE writes a file whole or not at all: the engine's, handed in."""
        self.dir, self.problem, self.write = Path(state_dir), problem, write
        self.agents, self.met = {}, {}               # met: the Agents each conversation was with, in this process
        for agent in agents:
            if self.agents.setdefault(plain_name(agent), agent) is not agent:
                raise ValueError(f"agents: two are named {agent.name!r}; a kept run knows an Agent by its name")

    def home(self, conversation: str | None) -> Path:
        """The folder of CONVERSATION, or of one nobody named."""
        name = uuid.uuid4().hex if conversation is None else conversation
        if self.problem(name):
            raise ValueError(f"the conversation {name!r} is not a plain word: letters, digits, `.`, `_` and `-`")
        home = self.dir / name
        home.mkdir(parents=True, exist_ok=True)
        return home

    def known(self, home) -> dict:
        """The Agents a name in HOME may mean: those met there, then those this Swarm was given."""
        return self.met.setdefault(home.name, dict(self.agents))

    # -- what is on disk

    def read(self, conversation: str):
        """(the conversation, whether the file says all of it). To be looked at: nothing done to it is written down."""
        path = self.dir / conversation / FILE
        if self.problem(conversation) or not path.exists():
            raise KeyError(f"no conversation {conversation!r} is kept here")
        return Conversation.read(path.read_text())

    def new(self, home, messages, context_variables):
        """(a new run's conversation in HOME, the last run's, or None)"""
        last = self.read(home.name)[0] if (home / FILE).exists() else None
        if last is not None and not last.over:
            raise ValueError(f"conversation {home.name}: its last run is not finished; resume it, or close it")
        return Conversation(messages, context_variables, lambda text: self.write(home / FILE, text)), last

    def cut_off(self, conversation: str, guard: dict) -> Conversation:
        """The conversation to go on with, for the run that has its folder. GUARD: what that run is held to."""
        talk, exact = self.read(conversation)
        if not exact:
            raise ValueError(f"conversation {conversation}: it holds values JSON cannot keep, so what is on disk is for "
                             "reading only; what is to be gone on with holds text, numbers, lists, and dicts with text keys")
        if not talk.over and talk.guard != guard:
            other = [k for k in guard if (talk.guard or {}).get(k) != guard[k]]
            raise ValueError(f"conversation {conversation}: it was started under another guard ({', '.join(other)}), and what a "
                             "run is held to does not change on the way; resume it with that one, or close it")
        talk.keep = lambda text: self.write(self.dir / conversation / FILE, text)
        return talk

    def unfinished(self) -> dict:
        found = {}
        for path in sorted(self.dir.glob(f"*/{FILE}")):
            if not self.read(path.parent.name)[0].over:
                question = self._open(path.parent)
                found[path.parent.name] = json.loads(question.read_text()) if question else None
        return found

    def _open(self, home) -> Path | None:
        """The question the run in HOME waits for, if no answer is there."""
        batch = self.read(home.name)[0].batch
        for place, stem in (batch["asked"] if isinstance(batch, dict) else {}).items():
            if place not in batch["results"] and not any((home / "human" / f"{stem}.{end}.json").exists()
                                                         for end in ("answer", "invalid")):
                return home / "human" / f"{stem}.question.json"
        return None

    def answer(self, conversation: str, answer: dict):
        self.read(conversation)
        question = self._open(self.dir / conversation)
        if question is None:
            raise ValueError(f"conversation {conversation} waits for no answer")
        choices = json.loads(question.read_text())["choices"]
        if answer["choice"] not in choices:
            raise ValueError(f"{answer['choice']!r} is none of {', '.join(choices)}")
        self.write(question.with_name(question.name.replace(".question.", ".answer.")), json.dumps(answer))

    def close(self, conversation: str):
        self.read(conversation)
        with alone(self.dir / conversation):
            head, _, body = (self.dir / conversation / FILE).read_text().partition("\n")
            self.write(self.dir / conversation / FILE, head + "\n" + json.dumps({**json.loads(body), "over": True, "closed": True}))
