"""What may be asked of a run beyond upstream. All of it is off unless BABYAGI_GUARD names a YAML file:

    check: true          # T: a reply is looked at before the loop goes on with it (the checks below)
    attempts: 2          #    how often a request is made before its reply is given up on
    keep: state          # M: the list and the task in hand are kept in this folder, and a new start goes on
    own_results: true    #    a result has an id of its own, and a run is shown only what it did itself
    model_calls: 200     # R: the most requests to the model, over all starts of a kept run
    tries: 5             #    how often one request is sent while the service answers with an error

A task without a usable result is set aside: no result is stored and no task made from it. A run that
set one aside, or was stopped by a limit, ends with exit code 3.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, fields
from pathlib import Path

UNFINISHED = 3                                       # the exit code
REFUSAL = re.compile(
    r"^\W*(?:i(?: a|['’]?)m (?:(?:very|so|really) )?sorry\b|sorry\b|as an? (?:ai|(?:large )?language model)\b"
    r"|(?:unfortunately,? )?i (?:can['’]?t|can ?not|am unable|am not able|won['’]t)\b|i['’]m (?:unable|not able)\b"
    r"|(?:很|非常|十分)?抱歉|对不起|作为(?:一个|一名|一款)?(?:AI|人工智能|语言模型)|我(?:无法|不能|没办法))", re.I)
SHORT = 400                                          # characters. A longer reply that starts so mostly goes on to do the task
NOTHING = r"there (?:are|is) no (?:\w+ ){0,3}tasks?\b|no (?:new|further|more|additional) tasks?\b|nothing (?:more |else )?to add"
NUMBERED, BULLET = (re.compile(r"^\W*" + mark + r"\s*(\S.*)$") for mark in (r"\d+\s*[.)](?!\d)", r"(?<!\w)[-*•]\s"))


@dataclass(frozen=True)
class Guard:
    check: bool = False
    attempts: int = 1
    keep: str | None = None
    own_results: bool = False
    model_calls: int | None = None
    tries: int | None = None

    def __post_init__(self):
        for name, kind in (("check", bool), ("own_results", bool), ("keep", str)):
            if not isinstance(getattr(self, name), kind) and not (name == "keep" and self.keep is None):
                raise ValueError(f"guard: {name} is {'a folder' if kind is str else 'true or false'}")
        for name in ("attempts", "model_calls", "tries"):
            most = getattr(self, name)
            if most is not None and (isinstance(most, bool) or not isinstance(most, int) or most < 1):
                raise ValueError(f"guard: {name} is a whole number from 1")
        if self.attempts > 1 and not self.check:
            raise ValueError("guard: attempts says how often a checked request is made; it needs check: true")


def load() -> Guard:
    path = os.getenv("BABYAGI_GUARD")
    if not path:
        return Guard()
    import yaml                                      # only a guarded run needs it: upstream does not
    asked, known = yaml.safe_load(Path(path).read_text()) or {}, {f.name for f in fields(Guard)}
    if not isinstance(asked, dict) or set(asked) - known:
        raise ValueError(f"guard: {path} may set {', '.join(sorted(known))}, and nothing else")
    return Guard(**asked)


# -- how a reply is read when it is checked

def listed(reply: str) -> list:
    """The names of the list in REPLY, as written: its numbered lines or, with none, its bullets."""
    for mark in (NUMBERED, BULLET):
        names = [m[1].strip().strip("*").strip() for m in map(mark.match, reply.split("\n")) if m]
        if names:
            return names
    return []


def new_tasks(reply: str) -> list | None:
    """The tasks REPLY asks for. None: it holds no list, and does not say that there are none."""
    names = listed(reply)
    if len(names) == 1 and re.match(NOTHING, names[0], re.I):
        return []
    return names or ([] if re.search(NOTHING, reply, re.I) else None)


def plain(name) -> str:
    """NAME, for telling whether two are one: a model writes the same words with other marks."""
    return re.sub(r"[\W_]+", " ", str(name)).strip().casefold()


# -- the checks: (what was asked, what was read in the reply) -> what is wrong with it, or None

def result(asked: dict, text: str) -> str | None:
    if not text.strip():
        return "it was empty"
    return "it declined the task" if len(text) <= SHORT and REFUSAL.match(text) else None


def tasks(asked: dict, names) -> str | None:
    return "it held no numbered list, and did not say that there are no tasks to add" if names is None else None


def order(asked: dict, names: list) -> str | None:
    had, got = Counter(map(plain, asked["waiting"])), Counter(map(plain, names))
    gone, new = sorted((had - got).elements()), sorted((got - had).elements())
    said = [f"left out {gone}"] * bool(gone) + [f"added {new}"] * bool(new)
    return "the list must hold the same tasks, each one once; it " + " and ".join(said) if said else None


CHECKS = {"execute": result, "create": tasks, "rank": order}


def in_order(waiting: list, names: list) -> list:
    """The tasks WAITING in the order of NAMES: the tasks themselves, so nothing of them is changed."""
    left = list(waiting)
    return [left.pop(next(i for i, t in enumerate(left) if plain(t["task_name"]) == plain(name))) for name in names]
