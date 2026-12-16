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

`agent_run`: the agent is one whole run of a coding agent. Only a worker may have one. Its command
runs under Runtime's contained execution: in a copy that holds only the files it may read and
write, with an environment of PATH, the locale and a temporary folder and nothing else but the
names listed in `env` (HOME is the copy, unless listed), in a process group of its own that is
killed whole when it ends or times out. The network is not closed here. `files` and `reads_files`
are path patterns inside the world, as a file tool's `paths` are. What comes back is a change set:
the text files it changed inside its write scope (`files`), the ones it deleted (`deleted`), and
what it changed and could not hand back (`not_taken`: outside the scope, or not text). The changed
files are written to the world through the agent's own write_file tools, each file by a tool whose
paths take it, and read back; a deletion is handed back and not made, as no tool kind deletes. An
agent with no write_file tool hands its changes in as its artifact only. Its money is reserved up
to what is left before the command starts ({spend_usd} tells the command that bound); a run that
fails is charged what it reports, and one that times out is charged the whole bound.

    act:
      kind: agent_run
      argv: [claude, -p, "{prompt}", --model, "{model}", --output-format, json]
      files: [notes.md]
      reads_files: [brief.md]
      env: [HOME]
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

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from hurm.tooluse import SCOPED, Scope
from records import BadCall, Blocked, Candidate, ModelFailed, Timeout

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
        Evaluate reads its criteria by, and the Evolver that Improve hands a run to. Act is not
        offered them and does not call them."""
        by = [c.get("by") for c in agent.evaluate.spec["criteria"]] + [agent.improve.by]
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
        iface, observations = agent.interface, []
        for _ in range(self.spec["max_steps"]):
            iface.hurm.human.check_stop(f"{agent.name}.act")
            reply = parse_reply(iface.hurm.runtime.infer(run.binding, self.prompt(agent, run, feedback, observations), run=run))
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
        where = f"{agent.name}.agent_run"
        iface.hurm.human.check_stop(where)
        world, scope = iface.hurm.world, Scope({"paths": spec["files"]})
        copied = Scope({"paths": spec["files"] + spec.get("reads_files", [])})
        prompt = self.prompt(agent, run, feedback, [])
        runtime.budget.charge("model_calls", 1, where, run)
        if runtime.replies is not None:              # a recorded change set stands in for the command
            queue = runtime.replies.get(agent.name) or []
            if not queue:
                raise ModelFailed(f"{agent.name}: no recorded change set left for this run")
            recorded = queue.pop(0)
            changed = {n: t if isinstance(t, str) else OTHER for n, t in dict(recorded.get("files", {})).items()}
            changed.update({n: DELETED for n in recorded.get("deleted", [])})
            runtime.budget.charge("money_usd", 0.0, where, run)
        else:
            changed = self._contained(agent, run, spec, runtime, world, copied, prompt, where)
        return self._hand_back(agent, run, iface, runtime, scope, changed)

    def _contained(self, agent, run, spec, runtime, world, copied, prompt, where) -> dict:
        """Run the command under Runtime's contained execution and return what it changed:
        {path: its text, or a mark for what is not text, or DELETED}."""
        bound = max(runtime.budget.left("money_usd"), 0.0)
        held, cost = runtime.budget.reserve("money_usd", bound, where), 0.0
        try:
            with tempfile.TemporaryDirectory(prefix="satec-agent-") as tmp:
                copy = Path(tmp)
                for name in copied.files(world):
                    (copy / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(world / name, copy / name)
                before = _files(copy)
                argv = [render(a, prompt=prompt, model=run.binding.model["model"], spend_usd=f"{bound:.4f}")
                        for a in spec["argv"]]
                try:
                    out, problem = runtime.contained(argv, copy, spec["timeout_s"], spec.get("env") or [])
                except Timeout:                       # nothing says what it spent: the whole bound is charged
                    cost = bound
                    raise
                cost = _reported_cost(out)
                if problem:
                    raise ModelFailed(f"{agent.name}: the agent run failed: {problem}")
                after = _files(copy)
        finally:
            runtime.budget.settle("money_usd", held, cost, where, run)
        return {n: after.get(n, DELETED) for n in sorted(set(before) | set(after))
                if before.get(n, DELETED) != after.get(n, DELETED)}

    def _hand_back(self, agent, run, iface, runtime, scope, changed) -> Candidate:
        not_taken = sorted(n for n, t in changed.items()
                           if not _inside(n) or not scope.allows(n) or (t.startswith("\0") and t != DELETED))
        files = {n: t for n, t in changed.items() if n not in not_taken and t != DELETED}
        deleted = sorted(n for n, t in changed.items() if n not in not_taken and t == DELETED)
        if not_taken:                                # nothing outside the write scope comes back
            runtime.log("blocked", {"agent": agent.name, "run": run.run_id, "outside_write_scope": not_taken})
        if not files:
            return Candidate(blockers=["the agent run changed nothing inside its write scope"] +
                             [f"{n}: deleted; a deletion is handed back, not made" for n in deleted] +
                             [f"{n}: outside the write scope or not text, not taken" for n in not_taken])
        writers = [n for n in iface.tools if iface.hurm.tooluse.get(n).kind == "write_file"]
        written = []
        for name, text in files.items() if writers else ():
            tool = next((w for w in writers if Scope(iface.hurm.tooluse.get(w).spec).allows(name)), None)
            if tool is None:
                not_taken.append(name)
                continue
            iface.call(run, tool, path=name, text=text)
            written.append(name)
        if writers and not written:
            return Candidate(blockers=["no write tool of the agent takes the files it changed"] +
                             [f"{n}: not taken" for n in not_taken])
        return Candidate(artifact={"files": files, "deleted": deleted, "not_taken": sorted(not_taken)}
                         | ({"written": written} if writers else {}))


DELETED = "\0deleted"         # in a change set: the file was there before and is gone
OTHER = "\0not text"         # a link, or a file that is not text: it can never come back as a change


def _inside(name) -> bool:
    """A path that stays inside the folder it is read against: relative, no `..`, no backslash."""
    return isinstance(name, str) and bool(name) and not name.startswith("/") and "\\" not in name \
        and ".." not in Path(name).parts


def _reported_cost(out: str) -> float:
    try:
        return float(json.loads(out).get("total_cost_usd") or 0.0)
    except (ValueError, AttributeError, TypeError):
        return 0.0


def _files(folder: Path) -> dict:
    """Every file under FOLDER with its text. A link, or a file that is not text, reads as a mark
    that holds its fingerprint, so a change to it is seen and can never come back as text."""
    found = {}
    for path in sorted(folder.rglob("*")):
        if path.is_dir() and not path.is_symlink():
            continue
        rel = path.relative_to(folder).as_posix()
        try:
            found[rel] = f"{OTHER}:link:{os.readlink(path)}" if path.is_symlink() else path.read_text()
        except (UnicodeDecodeError, OSError):
            found[rel] = f"{OTHER}:{hashlib.sha256(path.read_bytes()).hexdigest()[:16]}" if path.is_file() else OTHER
    return found


SHAPE = {"kind": "str", "prompt": "str", "max_steps": "int", "argv": ["text"], "files": ["str"],
         "reads_files": ["str"], "env": ["str"], "timeout_s": "num"}


def check(spec: dict, agent: str, reads=(), sources=None) -> list:
    """What is wrong with this agent's `act` part. Empty: nothing. SOURCES: the memory sources."""
    errors = []
    if spec.get("kind") not in KINDS:
        return [f"{agent}.act: kind must be one of {', '.join(KINDS)}"]
    keys = {"kind", "prompt", "max_steps"} if spec["kind"] == "model" else \
           {"kind", "prompt", "argv", "files", "reads_files", "env", "timeout_s"}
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
    if spec["kind"] == "model" and (not _count(spec.get("max_steps")) or spec["max_steps"] < 1):
        errors.append(f"{agent}.act: max_steps bounds the steps of one attempt")
    if spec["kind"] == "agent_run":
        argv = spec.get("argv")
        if not (isinstance(argv, list) and argv and isinstance(argv[0], str) and argv[0]
                and all(isinstance(w, str) for w in argv)):
            errors.append(f"{agent}.act.argv: an agent run's command is a non-empty list of words")
        if not _words(spec.get("files")):
            errors.append(f"{agent}.act.files: an agent run's write scope is a non-empty list of path patterns")
        for key in ("reads_files", "env"):
            if key in spec and not _words(spec[key], empty=True):
                errors.append(f"{agent}.act.{key}: a list of words")
        for key in ("files", "reads_files"):
            for p in spec.get(key) or [] if isinstance(spec.get(key), list) else []:
                if isinstance(p, str) and not _inside(p):
                    errors.append(f"{agent}.act.{key}: {p!r} leads outside the world")
        t = spec.get("timeout_s")
        if not isinstance(t, (int, float)) or isinstance(t, bool) or t <= 0:
            errors.append(f"{agent}.act: an agent run carries a timeout (`timeout_s`)")
    return errors


def _count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _words(value, empty=False) -> bool:
    return isinstance(value, list) and (empty or bool(value)) and all(isinstance(w, str) and w for w in value)


def build(spec: dict) -> Act:
    return Act(spec)
