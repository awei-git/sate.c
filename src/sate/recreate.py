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

A lock is declared here; it is enforced only as far as the provider can hold it. The binding
says which locks are held (`enforced`), and Runtime adds what each model call was actually
answered by (`served`), so a record never claims more than happened.
"""
from __future__ import annotations

from hurm.runtime import enforced
from records import Binding, Blocked, fingerprint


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
            requested={"id": model["id"], "model": model["model"], "version": model["version"],
                       "family": model["family"]},
            config_version=spec["config_version"], seed=spec["seed"], temperature=spec["temperature"],
            definitions=definitions, budget=bound["budget"], reads=bound["reads"], writes=bound["writes"],
            tools=bound["tools"], authorities=bound["authorities"], owed=owed, enforced=enforced(model))
        hurm.memory.set_restore_point(agent.name, a.task_id, {**(owed or {}), "run_id": run.run_id, "stage": "created"})
        hurm.runtime.beat(agent.name, run.run_id, "create")
        return binding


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
