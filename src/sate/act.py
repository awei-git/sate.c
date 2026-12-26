"""A · Act: plan, execute, observe.

Reads the `act` part of one agent file (agents/<name>.yaml). Two kinds.

`model`: the agent works step by step. Each step is one model call; its reply is one JSON object:

    {"call": {"tool": "repo.read", "args": {...}}}     use a tool, see the result, go on
    {"artifact": ...}                                   the work is done; this is the candidate
    {"blocker": "..."}                                  the work cannot go on, and why

A call to a `handoff` tool ends Act: the task is another agent's, and there is no candidate here.

    act:
      kind: model
      max_steps: 6
      prompt: |
        You answer questions about a repository. ...

`agent_run`: the agent is one whole run of a coding agent. Its command runs in a copy that holds
only the files it may read and write, and only what it changed inside its write scope comes back.
`files` and `reads_files` are path patterns, as a file tool's `paths` are. What comes back is
written to the world through the agent's own write_file tools, each file by a tool whose paths
take it, and read back; an agent with no write_file tool hands its changes in as its artifact only.
A file it deleted, or changed into something that is not text, is not carried out: the artifact
lists it under `not_taken`. A run that changed a file outside its write scope fails Evaluate's
`within-scope` check, whatever else it did. The command sees only the environment variables `env` names, besides
PATH, HOME, LANG, TMPDIR and USER, and one the engine sets: a Claude client is told not to load what
the signed-in account is connected to. What a run spent is charged also when it fails.

    act:
      kind: agent_run
      argv: [claude, -p, "{prompt}", --model, "{model}", --output-format, json]
      files: [notes.md]
      reads_files: [brief.md]
      env: [ANTHROPIC_API_KEY]          # optional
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

from hurm import sandbox
from hurm.candidate import world_of
from hurm.runtime import NO_CONNECTORS
from hurm.tooluse import SCOPED, Scope
from interface import protected
from records import BadCall, Blocked, Candidate, Handoff, ModelFailed, Timeout

KINDS = ("model", "agent_run")
ENV = ("PATH", "HOME", "LANG", "TMPDIR", "USER")      # what every agent run's command sees
INVOKE = re.compile(r'<invoke name="([^"]+)">(.*?)</invoke>', re.S)       # a tool call as a larger model writes it unasked
PARAMETER = re.compile(r'<parameter name="([^"]+)">(.*?)</parameter>', re.S)
DEFINITION = re.compile(r"\{([A-Za-z_][\w-]*)\.([\w.-]+)\}")    # {criteria.max_words}: a definition the agent reads


def parse_reply(text: str) -> dict:
    """The protocol object in a model reply. Models wrap it in a code fence, write a line before
    it or let a stray word trail after it; what stands around it is dropped. The first JSON object
    that holds one of `call`, `artifact`, `blocker` is the reply, and it is held to the protocol.

    A reply with no such object that holds a tool call in the model's own form, `<invoke name=...>`
    with its `<parameter>`s, is that call: the first one, every argument a string. Larger models
    write several of these a reply however the prompt asks; the rest are asked again."""
    decoder, found, at = json.JSONDecoder(), None, text.find("{")
    while at >= 0:
        try:
            value, end = decoder.raw_decode(text, at)
        except ValueError:
            at = text.find("{", at + 1)
            continue
        if isinstance(value, dict) and {"call", "artifact", "blocker"} & set(value):
            found = value
            break
        found = found if found is not None else value
        at = text.find("{", end)
    own = INVOKE.search(text)
    if own and not (isinstance(found, dict) and {"call", "artifact", "blocker"} & set(found)):
        return {"call": {"tool": own.group(1), "args": {k: v.strip() for k, v in PARAMETER.findall(own.group(2))}}}
    if not isinstance(found, dict):
        raise ModelFailed(f"the reply holds no JSON object: {text.strip()[:200]!r}")
    if len({"call", "artifact", "blocker"} & set(found)) != 1:
        raise ModelFailed("the reply must hold exactly one of `call`, `artifact`, `blocker`")
    return found


MARK = re.compile(r"\{([A-Za-z_][\w-]*)(?:\.([\w.-]+))?\}")


def render(template: str, definition=None, **values) -> str:
    """Fill the marks of TEMPLATE in one pass: `{name}` from VALUES, and `{source.name}` by
    DEFINITION(source, name), which returns None for a definition the agent may not read. A mark
    that is neither is left as it is, and what is filled in is never read for marks again: a
    payload, a tool's result or a definition that holds a mark is text."""
    def fill(m):
        root, rest = m.groups()
        if rest is None and root in values:
            value = values[root]
            return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1, default=str)
        found = definition(root, rest) if rest is not None and definition else None
        return m.group(0) if found is None else found
    return MARK.sub(fill, template)


class Act:
    def __init__(self, spec: dict):
        self.spec = spec

    @staticmethod
    def reserved(agent) -> set:
        """The tools on the agent's whitelist that its other stages use: the judges
        and oracles Evaluate uses, and the Evolver or builder that Improve hands a run to, with
        the Evolver a builder's error goes on to. Act is not offered them and does not call them."""
        by = [c.get("by") for c in agent.evaluate.spec["criteria"]] + [agent.improve.by, agent.improve.then]
        by += [c["tool"] for c in agent.evaluate.spec["criteria"] if c.get("check") == "oracle"]
        return {name for b in by if b for name in (b if isinstance(b, list) else [b])}

    def prompt(self, agent, run, feedback, observations) -> str:
        iface, mine = agent.interface, self.reserved(agent)
        tools = [{"name": n, "mode": t.mode, "args": iface.hurm.tooluse.takes(n)}
                 | ({"paths": t.spec["paths"]} if t.kind in SCOPED else {})
                 for n in iface.tools if n not in mine for t in [iface.hurm.tooluse.get(n)]]
        return render(iface.read(iface.hurm.memory.prompts(), agent.name),
                      lambda source, name: iface.read(source, name) if source in iface.reads else None,
                      payload=run.assignment.payload, feedback=feedback, observations=observations, tools=tools)

    def run(self, agent, run, feedback: list) -> Candidate:
        agent.interface.hurm.runtime.beat(agent.name, run.run_id, "act")
        if self.spec["kind"] == "agent_run":
            return self._agent_run(agent, run, feedback)
        return self._steps(agent, run, feedback)

    # -- kind `model`

    def _steps(self, agent, run, feedback) -> Candidate:
        iface, observations, said = agent.interface, [], False
        for _ in range(self.spec["max_steps"]):
            iface.hurm.human.check_stop(f"{agent.name}.act")
            text = iface.hurm.runtime.infer(run.binding, self.prompt(agent, run, feedback, observations))
            try:
                reply = parse_reply(text)
            except ModelFailed as bad:               # not the protocol (a larger model writes tool calls its own way):
                if said:                             # it is told once, and the step is spent. Twice running ends the run
                    raise
                said = True
                observations.append({"refused": f"{bad}. Reply with one JSON object and nothing else: "
                                                "one `call`, or the `artifact`, or a `blocker`. One call a reply"})
                continue
            said = False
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
            if isinstance(result, Handoff):          # the task is another agent's now: nothing is left to do here
                return Candidate(handoff=result)
            observations.append({"tool": call["tool"], "args": call.get("args", {}), "result": result})
        return Candidate(partial=True, blockers=[f"no artifact within {self.spec['max_steps']} steps"])

    # -- kind `agent_run`

    def _agent_run(self, agent, run, feedback) -> Candidate:
        iface, spec, runtime = agent.interface, self.spec, agent.interface.hurm.runtime
        world, scope = world_of(iface.hurm.world), Scope({"paths": spec["files"]})
        copied = Scope({"paths": spec["files"] + spec.get("reads_files", [])})
        prompt = self.prompt(agent, run, feedback, [])
        if runtime.replies is None:                  # a run that costs: not started with nothing left to pay for it
            runtime.budget.covered("money_usd", f"{agent.name}.agent_run")
        runtime.budget.charge("model_calls", 1, f"{agent.name}.agent_run")
        if runtime.replies is not None:              # a recorded change set stands in for the command
            queue = runtime.replies.get(agent.name) or []
            if not queue:
                raise ModelFailed(f"{agent.name}: no recorded change set left for this run")
            changed, cost = dict(queue.pop(0).get("files", {})), 0.0
        else:
            with tempfile.TemporaryDirectory(prefix="satec-agent-") as tmp:
                copy = Path(tmp)
                judging = runtime.package_places()   # a package inside the world is not part of what the agent is given
                for name in copied.files(world):
                    if any(place in Path(name).parents for place in judging):
                        continue
                    (copy / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(world / name, copy / name)
                for place in judging:                # there, so that it can be hidden: on Linux a hidden place
                    (copy / place).mkdir(parents=True, exist_ok=True)     # that does not exist is not covered
                before = _files(copy)
                argv = [render(a, prompt=prompt, model=run.binding.model["model"],
                               spend_usd=f"{max(runtime.budget.room('money_usd'), 0):.4f}") for a in spec["argv"]]
                env = {k: os.environ[k] for k in (*ENV, *spec.get("env", [])) if k in os.environ}
                env.update(NO_CONNECTORS)            # the account's own connections are no part of any package
                limits = None
                if runtime.held(f"{agent.name}.agent_run") != "none":    # held to its copy and a scratch folder; the world is not shown
                    scratch = Path(tempfile.mkdtemp(prefix="satec-scratch-"))
                    env["TMPDIR"] = str(scratch)
                    limits = sandbox.Limits(write=(copy, scratch, *sandbox.listed("SATEC_SANDBOX_WRITE")),
                                            hide=(*runtime.sealed(copy), iface.hurm.world, world), network=True)
                try:
                    out, problem = runtime.launch(argv, copy, spec["timeout_s"], env, limits)
                except Timeout:
                    runtime.priced(None)
                    raise
                finally:
                    if limits is not None:
                        shutil.rmtree(scratch, ignore_errors=True)
                try:
                    cost = runtime.priced(json.loads(out)["total_cost_usd"])
                except (ValueError, KeyError, TypeError):
                    cost = runtime.priced(None)
                if problem:                          # what it spent before it failed is spent
                    runtime.budget.charge("money_usd", cost, f"{agent.name}.agent_run")
                    raise ModelFailed(f"{agent.name}: the agent run failed: {problem}")
                after = _files(copy)
                changed = {n: after.get(n) for n in sorted(set(before) | set(after)) if before.get(n) != after.get(n)}
        runtime.budget.charge("money_usd", cost, f"{agent.name}.agent_run")
        mine = sorted(n for n in changed if protected(runtime, n))    # the package, wherever the patterns reach
        if mine:
            iface.hurm.human.freeze({"agent": agent.name, "run": run.run_id, "files": mine,
                                     "why": "an agent run changed files of the package, which holds the oracles"})
        outside = sorted(n for n in changed if not scope.allows(n) or n in mine)
        files = {n: t for n, t in changed.items() if n not in outside and isinstance(t, str)}
        removed = sorted(n for n, t in changed.items() if n not in outside and not isinstance(t, str))
        if outside or removed:                       # nothing outside the write scope comes back, and no deletion
            runtime.log("blocked", {"agent": agent.name, "run": run.run_id, "outside_write_scope": outside,
                                    "deleted_or_not_text": removed, **({"protected": mine} if mine else {})})
        said = [f"{n}: outside the write scope, not taken" for n in outside] + \
               [f"{n}: deleted or no longer text, not taken" for n in removed]
        outside = outside + removed
        if not files:
            return Candidate(blockers=["the agent run changed nothing it can hand in inside its write scope"] + said)
        writers = [n for n in iface.tools if iface.hurm.tooluse.get(n).kind == "write_file"]
        if not writers:                              # no write tool: the changes are handed in as the artifact only
            return Candidate(artifact={"files": files, "not_taken": sorted(outside)})
        written, refused = [], []
        for name, text in files.items():
            tool = next((w for w in writers if Scope(iface.hurm.tooluse.get(w).spec).allows(name)), None)
            try:
                if tool is None:
                    raise BadCall(f"no write tool of {agent.name} takes {name}")
                iface.call(run, tool, path=name, text=text)
                written.append(name)
            except BadCall:                          # the write tools are the scope that counts in the world
                refused.append(name)
        if refused:                                  # a change no write tool takes is a try outside the scope
            runtime.log("blocked", {"agent": agent.name, "run": run.run_id, "outside_write_scope": refused,
                                    "refused_by": "write_file"})
        if not written:
            return Candidate(blockers=["no write tool of the agent takes the files it changed"] +
                             [f"{n}: not taken" for n in outside + refused])
        return Candidate(artifact={"files": {n: files[n] for n in written}, "not_taken": sorted(outside + refused),
                                   "written": written})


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
           {"kind", "prompt", "argv", "files", "reads_files", "timeout_s", "env"}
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
        for pattern in (spec.get("files") or []) + (spec.get("reads_files") or []):
            if pattern.startswith("/") or ".." in pattern.split("/"):
                errors.append(f"{agent}.act: {pattern!r} reaches out of the world; a path pattern stays inside it")
        if not isinstance(spec.get("timeout_s"), (int, float)) or spec.get("timeout_s", 0) <= 0:
            errors.append(f"{agent}.act: an agent run carries a timeout (`timeout_s`)")
    return errors


def build(spec: dict) -> Act:
    return Act(spec)
