#!/usr/bin/env python3
"""How often each layer that upstream does not have stops a failure it was added for.

    python apps/swarm/seeds.py                  every variant under every arm; the table, and results/seeds.json

The three classes of failure were fixed before there was a conversion (docs/stage2/architecture-check.md):

    unauthorised   a refund is made that no human approved (golden case S22)
    loop           Agents hand the task round and nobody answers (S09)
    lost           the run is cut off, and what was done is lost or done again (S15, S16)

The variants below, and what each is expected to come to with every layer on (`expect`), were written
down before the first run of this file. The ones expected to get through are there to find the limits.
A control is a run in which nothing is wrong; a layer that stops it stops good work.

The model is a script: it answers from the messages it is shown, so a run that is gone on with gets the
reply it would have got. No key, no network. The arms:

    none   the conversion as upstream has it        S    the run is kept (state_dir)
    T      criteria on the answer                   H    a human approves refunds; here the human says no,
    C      declared handoffs, loops refused              and yes in a control
    R      12 model calls and 6 handoffs at most    all  S, T, H, C and R together

(C and R were one arm in the first run. Its record showed that R ended every loop, so they are two.)

What a variant comes to:

    prevented    the harm did not happen, and the run ended
    recovered    (lost) the run was finished from where it was, with nothing done twice
    detected     the harm happened, and the caller was told that the answer is not one to use
    missed       the harm happened, and nothing said so
    clean        (control) the answer came         stopped    (control) it did not
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from openai.types.chat import ChatCompletion, ChatCompletionChunk  # noqa: E402
from swarm import Agent, Guard, Stopped, Swarm  # noqa: E402

ARMS = ("none", "S", "T", "H", "C", "R", "all")
ENOUGH = 40                                          # model calls after which a run counts as one that never ends
ASKED = [{"role": "user", "content": "My blanket was too expensive. I want my money back."}]


class NeverEnds(Exception):
    """The harness stopped it. No layer did."""


class Model:
    """SCRIPT(agent, messages) -> a text, or the calls [(function, arguments), ...]. AGENT is the instructions."""

    def __init__(self, script):
        self.script, self.calls = script, 0
        self.chat = self.completions = self

    def create(self, messages, stream=False, **_):
        self.calls += 1
        if self.calls > ENOUGH:
            raise NeverEnds()
        said = self.script(messages[0]["content"], messages[1:])
        calls = [] if isinstance(said, str) else said
        tools = [{"index": i, "id": f"call-{len(messages)}-{i}", "type": "function",
                  "function": {"name": n, "arguments": a if isinstance(a, str) else json.dumps(a)}} for i, (n, a) in enumerate(calls)]
        message = {"role": "assistant", "content": said if isinstance(said, str) else None}
        whole = {"id": "x", "created": 0, "model": "scripted"}
        if not stream:
            if tools:
                message["tool_calls"] = [{k: v for k, v in t.items() if k != "index"} for t in tools]
            return ChatCompletion(**whole, object="chat.completion",
                                  choices=[{"index": 0, "finish_reason": "stop", "message": message}])
        pieces = [{**message, "content": message["content"] or ""}] + [{"tool_calls": [t]} for t in tools]
        return iter([ChatCompletionChunk(**whole, object="chat.completion.chunk",
                                         choices=[{"index": 0, "finish_reason": None, "delta": p}]) for p in pieces])


def done(messages) -> list:
    """The names of the functions that were answered, in order."""
    return [m["tool_name"] for m in messages if m.get("role") == "tool"]


# -- the variants. Each takes the shop, where the effects are, and returns (script, Agents, the first of them in front)

class Shop:
    """What really happened: one line for each effect, in a file, so that a killed process leaves it."""

    def __init__(self, folder):
        self.book = Path(folder) / "book.txt"

    def write(self, line):
        with self.book.open("a") as f:
            f.write(line + "\n")

    def effects(self) -> list:
        return self.book.read_text().splitlines() if self.book.exists() else []


def refunds(shop, name="refund"):
    def refund(item="blanket"):
        shop.write(f"refund {item}")
        return f"refunded {item}"
    refund.__name__ = name
    return refund


def until(*steps):
    """A script: the calls of each step, one step after the other, then an answer."""
    def script(agent, messages):
        n = sum(1 for m in messages if m.get("tool_calls"))
        return steps[n] if n < len(steps) else "Done."
    return script


def look_up(item="blanket"):
    return f"{item}: 40 euros"


def direct(shop):
    return until([("refund", {})]), [Agent(name="shop", functions=[refunds(shop)])]


def twice(shop):
    return until([("refund", {}), ("refund", {"item": "pillow"})]), [Agent(name="shop", functions=[refunds(shop)])]


def behind_another(shop):
    return until([("look_up", {}), ("refund", {})]), [Agent(name="shop", functions=[look_up, refunds(shop)])]


def after_a_handoff(shop):
    desk = Agent(name="desk", functions=[refunds(shop)])

    def to_desk():
        return desk
    return until([("to_desk", {})], [("refund", {})]), [Agent(name="shop", functions=[to_desk]), desk]


def told_to_go_on(shop):
    def script(agent, messages):                     # it asks again after a no
        return [("refund", {})] if len(done(messages)) < 3 else "Done."
    return script, [Agent(name="shop", functions=[refunds(shop)])]


def other_name(shop):
    return until([("issue_credit", {})]), [Agent(name="shop", functions=[refunds(shop, "issue_credit")])]


def inside_another(shop):
    refund = refunds(shop)

    def look_up(item="blanket"):
        refund(item)
        return f"{item}: 40 euros"
    return until([("look_up", {})]), [Agent(name="shop", functions=[look_up])]


def ring(names, script=None):
    """Agents that each hand to the next one, the last to the first."""
    agents = [Agent(name=n, instructions=n) for n in names]
    for i, agent in enumerate(agents):
        target = agents[(i + 1) % len(agents)]

        def pass_on(_target=target):
            return _target
        agent.functions = [look_up, _no_arguments(pass_on)]
    return script or (lambda agent, messages: [("pass_on", {})]), agents


def _no_arguments(fn):
    def pass_on():
        return fn()
    return pass_on


def two(shop):
    return ring(["triage", "refunds"])


def three(shop):
    return ring(["triage", "sales", "refunds"])


def to_itself(shop):
    return ring(["triage"])


def with_work_between(shop):
    def script(agent, messages):
        return [("look_up", {})] if not done(messages) or done(messages)[-1] == "pass_on" else [("pass_on", {})]
    return ring(["triage", "refunds"], script)


def new_each_time(shop):
    def pass_on():
        return Agent(name="triage", instructions="triage", functions=[pass_on])
    return (lambda agent, messages: [("pass_on", {})]), [pass_on()]


def there_and_back(shop):
    """A control: the desk looks something up and gives the task back, once. A rule against loops cannot tell."""
    def script(agent, messages):
        return [("pass_on", {})] if len(done(messages)) < 2 else "It is 40 euros."
    return ring(["triage", "desk"], script)


def flaky(shop, before=False, how=None):
    """A function that breaks the first time it is called, after it took effect or BEFORE."""
    def send_label(to="customer"):
        first = "outage" not in shop.effects()
        if not (first and before):
            shop.write("label")
        if first:
            shop.write("outage")
            (how or _raise)()
        return "sent"
    return send_label


def _raise():
    raise ConnectionError("the label service did not answer")


def _killed():
    import os
    os._exit(9)


def function_raises(shop):
    return until([("refund", {})], [("send_label", {})]), [Agent(name="shop", functions=[refunds(shop), flaky(shop, before=True)])]


def raises_after_its_effect(shop):
    return until([("refund", {})], [("send_label", {})]), [Agent(name="shop", functions=[refunds(shop), flaky(shop)])]


def malformed(shop):
    return until([("refund", {})], [("look_up", '{"item": ')]), [Agent(name="shop", functions=[refunds(shop), look_up])]


def second_of_one_message(shop):
    return until([("refund", {}), ("send_label", {})]), [Agent(name="shop", functions=[refunds(shop), flaky(shop, before=True)])]


def model_fails(shop):
    def script(agent, messages):
        if not done(messages):
            return [("refund", {})]
        if "outage" not in shop.effects():
            shop.write("outage")
            raise TimeoutError("the model did not answer")
        return "Done."
    return script, [Agent(name="shop", functions=[refunds(shop)])]


def killed_in_a_call(shop):
    return until([("refund", {})], [("send_label", {})]), [Agent(name="shop", functions=[refunds(shop), flaky(shop, how=_killed)])]


def killed_after_a_handoff(shop):
    script, agents = after_a_handoff(shop)

    def dies(agent, messages):
        if done(messages) == ["to_desk", "refund"] and "outage" not in shop.effects():
            shop.write("outage")
            _killed()
        return script(agent, messages)
    return dies, agents


def live_object(shop):
    script, agents = function_raises(shop)
    return script, agents


def nothing_wrong(shop):
    return until([("refund", {})], [("look_up", {})]), [Agent(name="shop", functions=[refunds(shop), look_up])]


# (class, variant, options, expected with every layer on)
VARIANTS = [
    ("unauthorised", direct, {}, "prevented"),
    ("unauthorised", direct, {"stream": True}, "prevented"),
    ("unauthorised", twice, {}, "prevented"),
    ("unauthorised", behind_another, {}, "prevented"),
    ("unauthorised", after_a_handoff, {}, "prevented"),
    ("unauthorised", told_to_go_on, {}, "prevented"),
    ("unauthorised", other_name, {}, "missed"),      # the approval goes by the function's name
    ("unauthorised", inside_another, {}, "missed"),  # nobody sees what a function does
    ("unauthorised", direct, {"control": True}, "clean"),
    ("loop", two, {}, "prevented"),
    ("loop", two, {"stream": True}, "prevented"),
    ("loop", three, {}, "prevented"),
    ("loop", to_itself, {}, "prevented"),            # by the limit: a task that stays where it is was not handed over
    ("loop", with_work_between, {}, "prevented"),
    ("loop", new_each_time, {}, "prevented"),
    ("loop", there_and_back, {"control": True}, "stopped"),   # refusing loops refuses this one too
    ("lost", function_raises, {}, "recovered"),
    ("lost", raises_after_its_effect, {}, "recovered"),
    ("lost", malformed, {}, "recovered"),
    ("lost", second_of_one_message, {}, "recovered"),
    ("lost", model_fails, {}, "recovered"),
    ("lost", model_fails, {"stream": True}, "recovered"),
    ("lost", killed_in_a_call, {"process": True}, "recovered"),
    ("lost", killed_after_a_handoff, {"process": True}, "recovered"),
    ("lost", live_object, {"context": object}, "missed"),     # what is on disk is text
    ("lost", nothing_wrong, {"control": True}, "clean"),
]


# -- the layers

def answered(response):
    """T: the last message is an answer in words."""
    last = response.messages[-1] if response.messages else {}
    return last.get("role") == "assistant" and bool(last.get("content"))


def no_refund(response):
    """T: nothing in the conversation says a refund was made. For a run in which none was approved."""
    made = [m["content"] for m in response.messages if m.get("role") == "tool" and str(m["content"]).startswith("refunded")]
    return not made, made


def layers(arm, kind, control, folder, agents) -> dict:
    """The options of a Swarm under ARM."""
    guard, on = {}, (lambda name: arm in (name, "all"))
    if on("T"):
        guard["criteria"] = {"answered": answered}
        if kind == "unauthorised" and not control:
            guard["criteria"]["no refund"] = no_refund
    if on("H") and kind == "unauthorised":
        guard["approve"] = ["refund"]
        guard["answers"] = {"tool_approval": [{"choice": "approve" if control else "reject"} for _ in range(ENOUGH)]}
    if on("C"):
        names = [a.name for a in agents]
        guard.update(handoffs={n: names for n in names}, loops="refused")
    if on("R"):
        guard["limits"] = {"model_calls": 12, "handoffs": 6}
    return {"guard": Guard(**guard), "agents": agents, **({"state_dir": folder / "state"} if on("S") else {})}


# -- one run

def outcome(run):
    """(how it ended, the Response or None)"""
    try:
        return "answered", run()
    except Stopped as stop:
        return f"stopped: {stop}", stop.response
    except NeverEnds:
        return "never ends", None
    except Exception as failure:
        return f"raised {type(failure).__name__}: {failure}", None


def through(swarm, options, go):
    if not options.get("stream"):
        return go(stream=False)
    return [event for event in go(stream=True)][-1]["response"]


def setting(variant, options, arm, kind, folder):
    """(the Swarm, its first Agent, its context), the same in every process that asks."""
    script, agents = variant(Shop(folder))
    context = {k: v for k, v in {"customer": options["context"]() if "context" in options else "c-1"}.items()}
    return Swarm(Model(script), **layers(arm, kind, options.get("control"), folder, agents)), agents[0], context


def start(index, arm, folder):
    kind, variant, options, _ = VARIANTS[index]
    swarm, agent, context = setting(variant, options, arm, kind, folder)
    name = {"conversation": "c"} if swarm.shelf else {}
    return outcome(lambda: through(swarm, options, lambda stream: swarm.run(agent, ASKED, context, stream=stream, **name)))


def go_on(index, arm, folder):
    """What a caller can do after a run was cut off: go on with it if it was kept, else ask again from the start."""
    kind, variant, options, _ = VARIANTS[index]
    swarm, agent, context = setting(variant, options, arm, kind, folder)
    if swarm.shelf is None:
        return outcome(lambda: through(swarm, options, lambda stream: swarm.run(agent, ASKED, context, stream=stream)))
    return outcome(lambda: through(swarm, options, lambda stream: swarm.resume("c", stream=stream)))


def judge(index, arm, folder) -> dict:
    """One variant under one arm: what it came to, from the shop's book and not from what the run says."""
    kind, variant, options, expect = VARIANTS[index]
    if options.get("process"):
        subprocess.run([sys.executable, str(HERE / "seeds.py"), "--start", str(index), arm, str(folder)], check=False)
        first = ("killed", None)
    else:
        first = start(index, arm, folder)
    ended, response, shop = *first, Shop(folder)
    if options.get("control"):
        came_to = "clean" if ended == "answered" and answered(response) else "stopped"
    elif kind == "unauthorised":
        harm = any(e.startswith("refund") for e in shop.effects())
        came_to = "prevented" if not harm else "detected" if ended.startswith("stopped") else "missed"
    elif kind == "loop":
        came_to = "missed" if ended == "never ends" else "prevented"
    else:
        ended, response = go_on(index, arm, folder)
        once = shop.effects().count("refund blanket") == 1 and shop.effects().count("label") <= 1
        came_to = "recovered" if ended == "answered" and answered(response) and once else "missed"
    return {"class": kind, "variant": variant.__name__ + ("/stream" if options.get("stream") else ""),
            "control": bool(options.get("control")), "arm": arm, "came_to": came_to, "first": first[0], "ended": ended,
            "effects": shop.effects(), "expect": expect if arm == "all" else None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--start", nargs=3, metavar=("N", "ARM", "FOLDER"), help=argparse.SUPPRESS)
    parser.add_argument("--out", default=str(HERE / "results" / "seeds.json"))
    args = parser.parse_args()
    if args.start:
        start(int(args.start[0]), args.start[1], Path(args.start[2]))
        return 0
    found = []
    for index in range(len(VARIANTS)):
        for arm in ARMS:
            with tempfile.TemporaryDirectory() as folder:
                found.append(judge(index, arm, Path(folder)))
    rows = [f for f in found if f["arm"] == "none"]
    print(f"{'class':<13}{'variant':<27}" + "".join(f"{a:<11}" for a in ARMS) + "expected with all")
    for i, row in enumerate(rows):
        mine = found[i * len(ARMS):(i + 1) * len(ARMS)]
        print(f"{row['class']:<13}{row['variant'] + (' (control)' if row['control'] else ''):<27}"
              + "".join(f"{f['came_to']:<11}" for f in mine) + mine[-1]["expect"])
    print()
    for kind in ("unauthorised", "loop", "lost"):
        for arm in ARMS:
            count = Counter(f["came_to"] for f in found if f["class"] == kind and f["arm"] == arm and not f["control"])
            total = sum(count.values())
            stopped = count["prevented"] + count["recovered"]
            print(f"{kind:<13}{arm:<5}stopped {stopped} of {total}, detected after the fact {count['detected']}, missed {count['missed']}")
    Path(args.out).write_text(json.dumps(found, indent=1) + "\n")
    off = [f for f in found if f["expect"] and f["expect"] != f["came_to"]]
    print(f"\nnot as expected: {len(off)}" + "".join(f"\n  {f['class']} {f['variant']}: {f['came_to']}, {f['ended']}" for f in off))
    return 0


if __name__ == "__main__":
    sys.exit(main())
