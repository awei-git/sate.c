"""S · (re)Create: restore, then bind scope and budget.

Reads the `recreate` part of one agent file (agents/<name>.yaml):

    recreate:
      model: small
      config_version: "1"
      seed: 7
      temperature: 0
      requires: [question]
      reads: [prompts, criteria]
      writes: [results, log]
      tools: [repo.list, repo.search, repo.read]

Create is where a run begins and where it begins again after an adopted change. It restores
what an earlier run left owed, refuses an input that does not fit, and fixes everything the run
works under: the model and its version, the configuration version, the seed, the temperature,
the versions of the definitions it reads, the budget lines, the scope and the whitelist. Nothing
fixed here changes before the next Create.

A conversation is several tasks one after another, and the agent that finished the last one has the
next. Memory keeps who that is, and `owner` restores it before the agent's Create.
"""
from __future__ import annotations

from records import Binding, Blocked, PackageError, case_id_problem, fingerprint


class Recreate:
    def __init__(self, spec: dict):
        self.spec = spec

    def run(self, agent, run) -> Binding:
        hurm, iface, spec, a = agent.interface.hurm, agent.interface, self.spec, run.assignment
        if not isinstance(a.payload, dict):
            raise Blocked(f"{agent.name}: the input is refused; it is not an object")
        missing = [k for k in spec["requires"] if k not in a.payload]
        if missing:
            raise Blocked(f"{agent.name}: the input is refused; it lacks {', '.join(missing)}")
        owed = hurm.memory.restore_point(agent.name, a.task_id)          # what an interrupted run left
        model = hurm.runtime.models[spec["model"]]
        bound = iface.bound()
        definitions = {s: hurm.memory.versions(s) for s in bound["reads"]
                       if hurm.memory.sources[s]["form"] == "definitions"}
        binding = Binding(
            run_id=run.run_id, agent=agent.name, role=agent.role.name, task_id=a.task_id,
            input_fingerprint=fingerprint([a.payload, a.criteria, definitions, spec]),
            model={"id": model["id"], "model": model["model"], "version": model["version"],
                   "family": model["family"],
                   "served": "recorded" if hurm.runtime.replies is not None else model["provider"]},
            config_version=spec["config_version"], seed=spec["seed"], temperature=spec["temperature"],
            definitions=definitions, budget=bound["budget"], reads=bound["reads"], writes=bound["writes"],
            tools=bound["tools"], authorities=bound["authorities"], owed=owed)
        hurm.memory.set_restore_point(agent.name, a.task_id, {**(owed or {}), "run_id": run.run_id, "stage": "created"})
        hurm.runtime.beat(agent.name, run.run_id, "create")
        return binding


def owner(hurm, conversation: str, task_id: str | None, agents, to: str | None = None) -> dict | None:
    """Who has CONVERSATION, as Memory kept it; None at its start. The handoff that brought the task
    there comes with it only when TASK_ID is the task that was cut off under way. An owner that is no
    agent of the system any more is refused: nobody is put in its place unasked. TO, an agent the
    caller names, has the conversation from here on, whoever had it."""
    if case_id_problem(conversation):                # it is a file name in the state, as a case's id is
        raise PackageError(f"the conversation {conversation!r} is not a plain word: letters, digits, `.`, `_` and `-`")
    kept = hurm.memory.owner(conversation) if to is None else None
    if kept is None:
        return None
    if task_id is not None and kept.get("task_id") == task_id:
        kept = caught_up(hurm, conversation, kept)
    if kept["agent"] not in agents:
        raise PackageError(f"conversation {conversation}: {kept['agent']!r} has it, which is no agent of this system any "
                           "more; name the agent it goes on with (`to`)")
    return kept if task_id is not None and kept.get("task_id") == task_id else {"agent": kept["agent"]}



def caught_up(hurm, conversation: str, kept: dict) -> dict:
    """KEPT, or, if the agent it names had already handed the task over when the task was cut off, the
    owner after that handoff. A handoff is made once the sender's Output says `handed_off`: from then
    on the sender is not run again for it, whether or not the new owner had been written."""
    made = hurm.runtime.handed_over(kept["task_id"])
    if "past" not in kept or len(made) <= kept["past"]:
        return kept
    last = made[-1]
    hurm.memory.set_restore_point(last["from"], kept["task_id"], None)       # it owes this task nothing any more
    kept = {"agent": last["to"], "task_id": kept["task_id"], "handoff": {"from": last["from"], "said": last["said"]},
            "had": [*kept["had"], last["from"]], "hops": kept["hops"] + 1, "past": len(made), "run": last["sender_run"]}
    hurm.memory.set_owner(conversation, kept)
    return kept


def check(spec: dict, agent: str, models=(), sources=(), tools=()) -> list:
    """What is wrong with this agent's `sate.recreate` part. Empty: nothing."""
    errors = []
    for key in ("model", "config_version", "seed", "temperature", "requires", "reads", "writes", "tools"):
        if key not in spec:
            errors.append(f"{agent}.recreate: `{key}` is missing; Create fixes it for the whole run")
    if spec.get("model") not in models:
        errors.append(f"{agent}.recreate: model {spec.get('model')!r} is not one of the runtime's models")
    if not isinstance(spec.get("seed"), int) or isinstance(spec.get("seed"), bool):
        errors.append(f"{agent}.recreate: seed must be a whole number")
    if not isinstance(spec.get("temperature"), (int, float)) or isinstance(spec.get("temperature"), bool):
        errors.append(f"{agent}.recreate: temperature must be a number")
    for key, known, what in (("reads", sources, "memory source"), ("writes", sources, "memory source"),
                             ("tools", tools, "tool")):
        for name in spec.get(key) or []:
            if name not in known:
                errors.append(f"{agent}.recreate.{key}: {name!r} is not a {what} of this package")
    return errors


def build(spec: dict) -> Recreate:
    return Recreate(spec)
