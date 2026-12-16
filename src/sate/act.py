"""A · Act: plan, execute, observe.

Reads the `act` part of one agent file (agents/<name>.yaml). Two kinds.

`model`: the agent works step by step. Each step is one model call; its reply is one JSON object:

    {"call": {"tool": "repo.read", "args": {...}}}     use a tool, see the result, go on
    {"artifact": ...}                                   the work is done; this is the candidate
    {"blocker": "..."}                                  the work cannot go on, and why

    act:
      kind: model
      max_steps: 6
      prompt: |
        You answer questions about a repository. ...

`agent_run`: the agent is one whole run of a coding agent. Its command runs in a copy that holds
only the files it may read and write, and only what it changed inside its write scope comes back.

    act:
      kind: agent_run
      argv: [claude, -p, "{prompt}", --model, "{model}", --output-format, json]
      files: [notes.md]
      reads_files: [brief.md]
      timeout_s: 900
      prompt: |
        ...

A prompt may name a definition the agent reads, as {source.name}; it is filled in from memory.
The prompt written here is where the agent starts. It is kept in memory, in the source that holds
the agents' prompts, under the agent's name; what a run reads is the version standing there now,
so an adopted change to it takes effect at the next Create.

Either way the agent changes the world only through its tools, delegating to another agent is a
tool call like any other, and a tool it may not use ends the step with a blocker.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from records import BadCall, Blocked, Candidate, ModelFailed

KINDS = ("model", "agent_run")
DEFINITION = re.compile(r"\{([A-Za-z_][\w-]*)\.([\w.-]+)\}")    # {criteria.max_words}: a definition the agent reads


def parse_reply(text: str) -> dict:
    """The JSON object a model reply opens with. Models wrap it in a code fence or let a stray
    word trail after it; what stands around the object is dropped, the object itself is held to
    the protocol."""
    start = text.find("{")
    try:
        reply, _ = json.JSONDecoder().raw_decode(text[start:]) if start >= 0 else (None, 0)
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        raise ModelFailed(f"the reply holds no JSON object: {text.strip()[:200]!r}")
    if len({"call", "artifact", "blocker"} & set(reply)) != 1:
        raise ModelFailed("the reply must hold exactly one of `call`, `artifact`, `blocker`")
    return reply


def render(template: str, **values) -> str:
    """Fill `{name}` marks in a prompt. Braces that are not a known mark are left as they are."""
    for name, value in values.items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1, default=str)
        template = template.replace("{" + name + "}", text)
    return template


class Act:
    def __init__(self, spec: dict):
        self.spec = spec

    @staticmethod
    def reserved(agent) -> set:
        """The tools on the agent's whitelist that its other stages use: the judges
        Evaluate reads its criteria by, and the Evolver that Improve hands a run to. Act is not
        offered them and does not call them."""
        by = [c.get("by") for c in agent.evaluate.spec["criteria"]] + [agent.improve.by]
        return {name for b in by if b for name in (b if isinstance(b, list) else [b])}

    def prompt(self, agent, run, feedback, observations) -> str:
        iface, mine = agent.interface, self.reserved(agent)
        tools = [{"name": n, "mode": iface.hurm.tooluse.get(n).mode, "args": iface.hurm.tooluse.takes(n)}
                 for n in iface.tools if n not in mine]
        text = render(iface.read(iface.hurm.memory.prompts(), agent.name), payload=run.assignment.payload,
                      criteria=run.assignment.criteria, feedback=feedback, observations=observations, tools=tools)
        return DEFINITION.sub(lambda m: iface.read(*m.groups()) if m.group(1) in iface.reads else m.group(0), text)

    def run(self, agent, run, feedback: list) -> Candidate:
        agent.interface.hurm.runtime.beat(agent.name, run.run_id, "act")
        if self.spec["kind"] == "agent_run":
            return self._agent_run(agent, run, feedback)
        return self._steps(agent, run, feedback)

    # -- kind `model`

    def _steps(self, agent, run, feedback) -> Candidate:
        iface, observations = agent.interface, []
        for _ in range(self.spec["max_steps"]):
            iface.hurm.human.check_stop(f"{agent.name}.act")
            reply = parse_reply(iface.hurm.runtime.infer(run.binding, self.prompt(agent, run, feedback, observations)))
            if "artifact" in reply:
                return Candidate(artifact=reply["artifact"])
            if "blocker" in reply:
                return Candidate(blockers=[str(reply["blocker"])])
            call = reply["call"]
            if not isinstance(call, dict) or not isinstance(call.get("tool"), str) or not isinstance(call.get("args", {}), dict):
                raise ModelFailed("a `call` names a tool and gives its args as an object")
            try:
                if call["tool"] in self.reserved(agent):
                    raise BadCall(f"{call['tool']} is used when the work is checked; it is not one of your tools")
                result = iface.call(run, call["tool"], **call.get("args", {}))
            except BadCall as bad:                   # nothing ran: the agent is told, and goes on
                observations.append({"tool": call["tool"], "args": call.get("args", {}), "refused": str(bad)})
                continue
            except Blocked as blocked:               # a missing tool: Act stops, the request is held
                return Candidate(blockers=[str(blocked)])
            observations.append({"tool": call["tool"], "args": call.get("args", {}), "result": result})
        return Candidate(partial=True, blockers=[f"no artifact within {self.spec['max_steps']} steps"])

    # -- kind `agent_run`

    def _agent_run(self, agent, run, feedback) -> Candidate:
        iface, spec, runtime = agent.interface, self.spec, agent.interface.hurm.runtime
        world, scope, reads = iface.hurm.world, spec["files"], spec.get("reads_files", [])
        prompt = self.prompt(agent, run, feedback, [])
        runtime.budget.charge("model_calls", 1, f"{agent.name}.agent_run")
        if runtime.replies is not None:              # a recorded change set stands in for the command
            queue = runtime.replies.get(agent.name) or []
            if not queue:
                raise ModelFailed(f"{agent.name}: no recorded change set left for this run")
            changed, cost = dict(queue.pop(0).get("files", {})), 0.0
        else:
            with tempfile.TemporaryDirectory(prefix="satec-agent-") as tmp:
                copy = Path(tmp)
                for name in scope + reads:
                    if (world / name).is_file():
                        (copy / name).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(world / name, copy / name)
                before = _files(copy)
                argv = [render(a, prompt=prompt, model=run.binding.model["model"],
                               spend_usd=f"{max(runtime.budget.left('money_usd'), 0):.4f}") for a in spec["argv"]]
                out, problem = runtime.launch(argv, copy, spec["timeout_s"], dict(os.environ))
                if problem:
                    raise ModelFailed(f"{agent.name}: the agent run failed: {problem}")
                after = _files(copy)
                changed = {n: after.get(n) for n in sorted(set(before) | set(after)) if before.get(n) != after.get(n)}
                try:
                    cost = float(json.loads(out).get("total_cost_usd") or 0.0)
                except (ValueError, AttributeError, TypeError):
                    cost = 0.0
        runtime.budget.charge("money_usd", cost, f"{agent.name}.agent_run")
        outside = sorted(n for n in changed if n not in scope)
        files = {n: t for n, t in changed.items() if n in scope and isinstance(t, str)}
        if outside:                                  # nothing outside the write scope comes back
            runtime.log("blocked", {"agent": agent.name, "run": run.run_id, "outside_write_scope": outside})
        if not files:
            return Candidate(blockers=["the agent run changed nothing inside its write scope"] +
                             [f"{n}: outside the write scope, not taken" for n in outside])
        return Candidate(artifact={"files": files, "not_taken": outside})


def _files(folder: Path) -> dict:
    """Every file under FOLDER with its text. A link, or a file that is not text, reads as None
    and so can never come back as a change."""
    found = {}
    for path in sorted(folder.rglob("*")):
        if path.is_dir() and not path.is_symlink():
            continue
        try:
            found[path.relative_to(folder).as_posix()] = None if path.is_symlink() else path.read_text()
        except (UnicodeDecodeError, OSError):
            found[path.relative_to(folder).as_posix()] = None
    return found


def check(spec: dict, agent: str, reads=(), sources=None) -> list:
    """What is wrong with this agent's `act` part. Empty: nothing. SOURCES: the memory sources."""
    errors = []
    if spec.get("kind") not in KINDS:
        return [f"{agent}.act: kind must be one of {', '.join(KINDS)}"]
    keys = {"kind", "prompt", "max_steps"} if spec["kind"] == "model" else \
           {"kind", "prompt", "argv", "files", "reads_files", "timeout_s"}
    if set(spec) - keys:
        errors.append(f"{agent}.act: a {spec['kind']} act has no {', '.join(sorted(set(spec) - keys))}")
    home = next((sid for sid, s in (sources or {}).items() if s.get("from") == "agents"), None)
    if not isinstance(spec.get("prompt"), str) or not spec["prompt"].strip():
        errors.append(f"{agent}.act: `prompt` is the text the agent starts from")
    elif home is None:
        errors.append(f"{agent}.act: no memory source holds the agents' prompts (`from: agents` in memory.yaml)")
    elif home not in reads:
        errors.append(f"{agent}.act: its prompt is kept in {home!r}, which is not in its reads")
    if isinstance(spec.get("prompt"), str):
        for sid, name in DEFINITION.findall(spec["prompt"]):
            if sid in (sources or {}) and sid not in reads:
                errors.append(f"{agent}.act: the prompt reads {{{sid}.{name}}}, and {sid!r} is not in its reads")
    if spec["kind"] == "model" and (not isinstance(spec.get("max_steps"), int) or spec["max_steps"] < 1):
        errors.append(f"{agent}.act: max_steps bounds the steps of one attempt")
    if spec["kind"] == "agent_run":
        if not spec.get("argv") or not spec.get("files"):
            errors.append(f"{agent}.act: an agent run needs `argv` (its command) and `files` (its write scope)")
        if not isinstance(spec.get("timeout_s"), (int, float)) or spec.get("timeout_s", 0) <= 0:
            errors.append(f"{agent}.act: an agent run carries a timeout (`timeout_s`)")
    return errors


def build(spec: dict) -> Act:
    return Act(spec)
