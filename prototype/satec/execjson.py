"""Read, check and run a JSON project file (format json/1, framework/project.template.json).

The file says everything the run needs: which agents exist, the text of each prompt, what each
prompt reads and where from, the model each agent prefers, what each agent may read and write,
which tools may be called and with which arguments, and the order of the steps. This module
reads and checks it, holds its model clients and its command line (`python -m satec exec`). The
run itself is the role engine's (satec/flow.py): Runtime carries the flow out and every agent
step is an assignment to that agent's lifecycle. Nothing here knows any one project.

    doc = load("project.json")                    # parse and check; raises ProjectError
    out = run(doc, clients={...}, data={...}, variables={...})

Two agent runtimes:
  model_call  the prompt goes to a model client: an object with `name` and
              `async generate(prompt, system=..., temperature=...)`. `ReplayClient` answers from
              a fixed table; hurm.runtime.clients_factory names the project's own factory.
  cli         the agent is a command line. The prompt and the variables fill runtime.argv; the
              run returns the command and starts it only with execute=True.

hurm.runtime.limits.model_calls_per_run, when the file sets it, is a hard cap: the run stops
before the call that would exceed it.

hurm.runtime.call, when the file names one, is the function every model call goes through:
`await call(client, prompt, system=..., temperature=..., deadline=...)`. `deadline` is a
time.monotonic() value, the start of the run plus hurm.runtime.timeouts.run_s, or None when the
file sets no such limit. An exception the function raises with `started` set to False means the
call never began.

`data` maps a memory source id to its value. `variables` are the values of one run (as_of, the
issue a worker is given, ...). Every read and write goes through the agent's memory rights.
A memory source whose locator is a file with a `ref` is read from that file at every read, so
an agent sees what a tool wrote a step earlier. One whose locator is an argument holds what the
caller passed in `data`, and its default when the caller passed nothing.

What the run keeps about its own model calls, for the file to refer to:
  $failures          one entry per failed call, in order, as the step's on_error.record says
  $assigned          agent id -> identity of the client assign_models gave it
  $chain.AGENT       the names of the clients that agent tries, in order
  $attempts.AGENT    every call made for that agent: identity, outcome (ok, failed, skipped)
                     and error_class
  $answered.AGENT    identity of the client whose reply was accepted in that agent's latest step,
                     or null
  $deadline.seconds  hurm.runtime.timeouts.run_s when it is above zero, else null
An identity is {client, provider, model}: the client's name, the provider the file gives for
that name (the name itself when the file lists no such client) and the client object's model.

Flow steps:
  assign_models  give each listed agent a model client by its policy
  agent_step     run one step of the listed agents
  tool           call a whitelisted Python tool with `args`; `store` names the run.* source
                 that keeps what it returned. Argument values: "$as_of", "$known_at", a value
                 (below), or a text with {as_of} / {known_at} in it
  repeat         go back to step args.to while the value at args.while equals args.equals, for
                 at most lifecycle.revise_max passes; `store` keeps the number of passes
  branch         skip ahead to the later step args.to when the value at args.when equals
                 args.equals; otherwise go on to the next step. Only forward: going back is
                 repeat's, with its limit

An agent_step with mode "parallel" and more than one model_call agent is a fan-out: the agents'
calls run at the same time and each reply is kept under its agent's id in the step's `writes`
source (the collect). interactions.fan_out_max, when set, is the most agents one such step may
list. Every other agent_step runs its agents one after another.

A value, in a tool's `args` and in output.payload, is one of:
  "$run.NAME" or "$run.NAME.key", "$var.NAME", "$memory.ID", "$payload" or "$payload.KEY",
  "$clients.stats", "$agent.returncode", "$budget" (the lines of input.budget, every scope),
  and the names of the run's own record above
  {"bool": value}                    whether the value is non-empty
  {"sha256_json": value}             SHA-256 of the value as JSON with sorted keys; null when
                                     the value is empty
  {"any": value, "where": {k: v}}    whether some entry of the list has those keys with those values
  an object or a list                the same, with every value inside it worked out
  anything else                      as written
"""
from __future__ import annotations

import hashlib
import importlib
import json
import re
import string
import sys
import threading
from datetime import date
from pathlib import Path


class ProjectError(Exception):
    pass


class NotRecorded(Exception):
    """A replay reached a model call its recording has no reply left for: the recording does not
    cover this path. In a run it is a failed model call, as any failed call; the client keeps it
    (`not_covered`), so a trial can say the path needs a live run instead of a failed one."""


class AccessDenied(ProjectError):
    pass


NAME = r"[A-Za-z_][A-Za-z0-9_]*"


# --- templates --------------------------------------------------------------------------------


def expand_shell(template: str, values: dict) -> str:
    """Shell parameter expansion as it happens inside double quotes, for the three forms the
    project files use: $name, ${name} and ${name:+word}. A name with no value is an error."""
    out, i = [], 0
    while i < len(template):
        if template[i] != "$":
            out.append(template[i])
            i += 1
            continue
        if template.startswith("${", i):
            depth, j = 1, i + 2
            while j < len(template) and depth:
                if template.startswith("${", j):
                    depth += 1
                    j += 1
                elif template[j] == "}":
                    depth -= 1
                j += 1
            if depth:
                raise ProjectError("unclosed ${ in a shell template")
            name, alt, word = template[i + 2:j - 1].partition(":+")
            if not re.fullmatch(NAME, name):
                raise ProjectError(f"shell template form ${{{template[i + 2:j - 1][:30]}}} is not supported")
            if name not in values:
                raise ProjectError(f"no value for ${name}")
            out.append((expand_shell(word, values) if values[name] else "") if alt else str(values[name]))
            i = j
            continue
        m = re.match(NAME, template[i + 1:])
        if not m:
            out.append("$")
            i += 1
            continue
        if m.group(0) not in values:
            raise ProjectError(f"no value for ${m.group(0)}")
        out.append(str(values[m.group(0)]))
        i += 1 + len(m.group(0))
    return "".join(out)


def placeholders(template: str, syntax: str) -> set:
    if syntax == "python-format":
        return {name for _, name, _, _ in string.Formatter().parse(template) if name}
    return set(re.findall(r"\$\{?(" + NAME + ")", template))


# --- load and check ---------------------------------------------------------------------------


def load(path) -> dict:
    doc = json.loads(Path(path).read_text())
    problems = check(doc)
    if problems:
        raise ProjectError(f"{path}: " + "; ".join(problems))
    return doc


def single_agent(doc: dict) -> bool:
    """A file whose one agent calls every tool of its flow itself runs as that agent's single
    lifecycle (docs/architect.md §4): the flow is the plan of its Act, every tool step is its
    own call through its interface, and its Eval runs the criteria's instruments."""
    agents, tools = doc["agents"], {t["tool"]: t for t in doc["hurm"]["tooluse"]["whitelist"]}
    steps = [s for s in doc["flow"] if s["op"] == "tool"]
    return (len(agents) == 1 and (agents[0]["pool"] or 1) == 1 and bool(steps)
            and all(s["tool"] in tools and "runtime" not in tools[s["tool"]]["callers"]
                    and agents[0]["id"] in tools[s["tool"]]["callers"] for s in steps))


FILE_TOOLS = {"Read", "Write", "Edit", "Glob", "Grep"}


def in_copy(agent: dict) -> bool:
    """A worker that is one whole agent run: a command line the engine gives the money left
    (`$spend_usd`). It runs in a copy of the files it may read and write, and only the files of
    its write scope come back (flow.Flow.agent_run). Any other cli agent runs as before, only
    when the run is told to execute it."""
    return agent["runtime"]["kind"] == "cli" and "spend_usd" in agent["runtime"]["variables"]


def _needs(spec: dict):
    kind, _, sid = spec["from"].partition(":")
    return sid if kind == "memory" else "run." + sid if kind == "run" else None


def delivers(verdict) -> bool:
    """The one rule: a verdict delivers only when its route is "accept"."""
    return isinstance(verdict, dict) and verdict.get("route") == "accept"


def eval_at(doc: dict) -> int | None:
    """The index of the file's Eval: the last flow step that writes the verdict, or None."""
    agents = {a["id"]: a for a in doc["agents"]}

    def writes(s):
        if s["op"] == "tool":
            return s.get("store") == "run.verdict"
        return s["op"] == "agent_step" and any(
            ((agents.get(a) or {}).get("steps") or {}).get(s.get("step"), {}).get("writes") == "run.verdict"
            for a in s.get("agents") or [])
    at = [i for i, s in enumerate(doc["flow"]) if writes(s)]
    return at[-1] if at else None


def deliver(doc: dict) -> tuple | None:
    """The file's Deliver, (first, end) flow indices: the steps after its Eval (and the repeat that
    goes back from it) and before write_outcome, which is the Output and is not held. None when the
    file has no Eval, or nothing stands between it and write_outcome. The walker runs them only when
    the Output is delivered."""
    flow, v = doc["flow"], eval_at(doc)
    if v is None:
        return None
    first = v + 1
    while first < len(flow) and flow[first]["op"] == "repeat":
        first += 1
    end = next((i for i in range(first, len(flow)) if flow[i]["op"] == "tool"
                and flow[i]["tool"].rsplit(".", 1)[-1] == "write_outcome"), len(flow))
    return (first, end) if first < end else None


def admission(doc: dict) -> set:
    """The ids of the file's input checks: the observe tool steps placed before its first agent
    step. A result of one that says `ok: false` refuses the run's input."""
    modes = {t["tool"]: t["mode"] for t in doc["hurm"]["tooluse"]["whitelist"]}
    ids = set()
    for s in doc["flow"]:
        if s["op"] == "agent_step":
            break
        if s["op"] == "tool" and modes.get(s["tool"]) == "observe":
            ids.add(s["id"])
    return ids


def check(doc: dict) -> list:
    """Everything the run relies on, checked before anything runs. Returns the problems found."""
    if doc.get("sate_c") != 1 or doc.get("kind") != "project" or doc.get("format") != "json/1":
        return ["not a SATE.C v1 project file in format json/1"]
    bad = []
    syntax, texts = doc["prompts"]["syntax"], doc["prompts"]["texts"]
    for key, t in texts.items():
        if t["text"] is not None and hashlib.sha256(t["text"].encode()).hexdigest() != t["sha256"]:
            bad.append(f"prompt {key}: text does not match its sha256")
    sources = {m["id"]: m for m in doc["hurm"]["memory"]["sources"]}
    tools = {t["tool"]: t for t in doc["hurm"]["tooluse"]["whitelist"]}
    agents = {a["id"]: a for a in doc["agents"]}
    single = single_agent(doc)
    gates = {g["id"] for g in doc["hurm"]["human"]["gates"]}
    v, held = eval_at(doc), deliver(doc)
    at = {s["id"]: i for i, s in enumerate(doc["flow"])}
    for s in doc["flow"]:               # an act behind a judgment point is held by its place: after Eval
        proposal = (s.get("args") or {}).get("proposal") if s["op"] == "tool" else None
        before = proposal.get("before") if isinstance(proposal, dict) else None
        act = doc["flow"][at[before]] if before in at else None
        if (v is not None and act is not None and act["op"] == "tool"
                and (tools.get(act["tool"]) or {}).get("mode") == "act"
                and not (held and held[0] <= at[before] < held[1])):
            bad.append(f"flow step {s['id']}: the judgment point guards {before}, which is not in Deliver (after "
                       f"the step that writes the verdict, {doc['flow'][v]['id']}, and before write_outcome): an "
                       "act behind a judgment point runs only once the Output is delivered")
    for t in tools.values():
        ep = t["entrypoint"]
        if ep["kind"] == "builtin" and (ep["ref"] or "").startswith("human:") and ep["ref"][6:] not in gates:
            bad.append(f"tool {t['tool']}: asks at judgment point {ep['ref'][6:]}, which hurm.human.gates does not declare")
        if ep["kind"] == "builtin" and (ep["ref"] or "").startswith("system:") and (
                t["mode"] != "delegate" or not ep["file"] or not ep["file"].endswith("/project.json")):
            bad.append(f"tool {t['tool']}: calls {ep['ref']}: a delegate tool whose entrypoint.file is that "
                       "system's built project file")
    if len(agents) != len(doc["agents"]):
        bad.append("agent ids are not unique")
    for a in doc["agents"]:
        aid = a["id"]
        for side, who in (("read", "readers"), ("write", "writers")):
            for sid in a["memory"][side]:
                if sid not in sources:
                    bad.append(f"agent {aid}: memory source {sid} is not declared")
                elif aid not in sources[sid][who]:
                    bad.append(f"agent {aid} may {side} {sid} but is not among its {who}")
        for tid in a["tools"]:
            if tid not in tools:
                bad.append(f"agent {aid}: tool {tid} is not on the whitelist")
            elif aid not in tools[tid]["callers"]:
                bad.append(f"agent {aid} is not a caller of tool {tid}")
        if a["system_prompt"] is not None and (texts.get(a["system_prompt"]) or {}).get("text") is None:
            bad.append(f"agent {aid}: no prompt text {a['system_prompt']}")
        if a["runtime"]["kind"] == "cli":
            unknown = {n for part in a["runtime"]["argv"] for n in placeholders(part, "shell-template")}
            unknown -= set(a["runtime"]["variables"])
            if unknown:
                bad.append(f"agent {aid}: command line reads {sorted(unknown)}, not among its variables")
            argv = a["runtime"]["argv"]
            after = {flag: argv[i + 1] for i, flag in enumerate(argv[:-1]) if flag.startswith("--")}
            if in_copy(a) and (set(after.get("--tools", "every tool").split(",")) - FILE_TOOLS
                               or after.get("--max-budget-usd") != "$spend_usd"
                               or {"--allowedTools", "--dangerously-skip-permissions", "bypassPermissions"} & set(argv)
                               or not any(ln["dimension"] == "money" and ln["scope"] == "run" and ln["hard_cap"] is not None
                                          for ln in doc["input"]["budget"]["lines"])):
                bad.append(f"agent {aid}: an agent run that writes files is given file tools only "
                           f"({', '.join(sorted(FILE_TOOLS))}) and the money left as --max-budget-usd $spend_usd, "
                           "from the file's money line")
        for name, step in a["steps"].items():
            text = (texts.get(step["prompt"]) or {}).get("text")
            if text is None:
                bad.append(f"agent {aid} step {name}: no prompt text {step['prompt']}")
                continue
            want, have = placeholders(text, syntax), set(step["inputs"])
            if want != have:
                bad.append(f"agent {aid} step {name}: template reads {sorted(want)}, inputs give {sorted(have)}")
            for iname, spec in step["inputs"].items():
                if _needs(spec) and _needs(spec) not in a["memory"]["read"]:
                    bad.append(f"agent {aid} step {name}: input {iname} reads {_needs(spec)} without read access")
            if step["writes"] is not None and step["writes"] not in a["memory"]["write"]:
                bad.append(f"agent {aid} step {name}: writes {step['writes']} without write access")
    for sid, m in sources.items():
        for who in m["readers"] + m["writers"]:
            if who not in agents and who not in tools:
                bad.append(f"memory {sid}: {who} is neither an agent nor a tool")
    for t in tools.values():
        for sid in t["writes"]:
            if sid not in sources:
                bad.append(f"tool {t['tool']}: memory source {sid} is not declared")
    for step in doc["flow"]:
        if step["op"] in ("assign_models", "agent_step"):
            for aid in step["agents"]:
                if aid not in agents:
                    bad.append(f"flow {step['id']}: no agent {aid}")
                elif step["op"] == "agent_step" and step["step"] not in agents[aid]["steps"]:
                    bad.append(f"flow {step['id']}: agent {aid} has no step {step['step']}")
        elif step["op"] == "tool":
            caller = doc["agents"][0]["id"] if single else "runtime"
            if step["tool"] not in tools:
                bad.append(f"flow {step['id']}: tool {step['tool']} is not on the whitelist")
            elif caller not in tools[step["tool"]]["callers"]:
                bad.append(f"flow {step['id']}: {'the runtime' if caller == 'runtime' else caller} "
                           f"is not a caller of {step['tool']}")
            elif step["store"] is not None and step["store"] not in tools[step["tool"]]["writes"]:
                bad.append(f"flow {step['id']}: {step['tool']} does not write {step['store']}")
        elif step["op"] == "branch":
            later = [s["id"] for s in doc["flow"][doc["flow"].index(step) + 1:]]
            if set(step["args"]) != {"to", "when", "equals"}:
                bad.append(f"flow {step['id']}: branch takes args to, when and equals")
            elif step["args"]["to"] not in later + ["end"]:
                bad.append(f"flow {step['id']}: branch goes to {step['args']['to']}, which is not a later step")
        elif step["op"] == "repeat" and single:
            bad.append(f"flow {step['id']}: one agent revises through its Eval route, not a repeat")
        elif step["op"] == "repeat":
            earlier = [s["id"] for s in doc["flow"][:doc["flow"].index(step)]]
            if set(step["args"]) != {"to", "while", "equals"}:
                bad.append(f"flow {step['id']}: repeat takes args to, while and equals")
            elif step["args"]["to"] not in earlier:
                bad.append(f"flow {step['id']}: repeat goes back to {step['args']['to']}, which is not an earlier step")
            limit = doc["lifecycle"]["revise_max"]
            if not isinstance(limit, int) or limit < 1:
                bad.append(f"flow {step['id']}: repeat needs lifecycle.revise_max, a whole number of passes")
        else:
            bad.append(f"flow {step['id']}: unknown op {step['op']}")
        if step["op"] == "agent_step" and step["mode"] == "parallel":
            cap = doc["interactions"]["fan_out_max"]
            if cap is not None and len(step["agents"]) > cap:
                bad.append(f"flow {step['id']}: fans out to {len(step['agents'])} agents, more than "
                           f"interactions.fan_out_max ({cap})")
        if step["store"] is not None:
            if step["op"] not in ("tool", "repeat"):
                bad.append(f"flow {step['id']}: only a tool or a repeat step stores a value")
            elif not step["store"].startswith("run.") or step["store"] not in sources:
                bad.append(f"flow {step['id']}: {step['store']} is not a declared run.* memory source")
    if len({s["id"] for s in doc["flow"]}) != len(doc["flow"]):
        bad.append("flow step ids are not unique")
    runtime = doc["hurm"]["runtime"]
    if runtime["timeouts"].get("run_s") is not None and runtime["call"] is None:
        bad.append("hurm.runtime.timeouts.run_s is set and hurm.runtime.call names no function to hold a call to it")
    return bad


def access_table(doc: dict) -> list:
    """One row per agent and memory source it can touch: (agent, source, 'r' | 'w' | 'rw')."""
    rows = []
    for a in doc["agents"]:
        for m in doc["hurm"]["memory"]["sources"]:
            r, w = m["id"] in a["memory"]["read"], m["id"] in a["memory"]["write"]
            if r or w:
                rows.append((a["id"], m["id"], ("r" if r else "") + ("w" if w else "")))
    return rows


# --- clients ----------------------------------------------------------------------------------


class ReplayClient:
    """Answers from a table: 'agent.step' -> reply, or a list of replies used in order.
    A reply {"raise": "message"} raises instead, to replay a failed call."""

    def __init__(self, name: str, replies: dict, model: str = "replay"):
        self.name, self.model = name, model
        self.replies = {k: list(v) if isinstance(v, list) else v for k, v in replies.items()}
        self.calls, self.requests, self.not_covered = [], 0, None
        self._local = threading.local()        # the key being answered, per calling thread

    @property
    def current(self):
        return getattr(self._local, "current", None)

    @current.setter
    def current(self, key):
        self._local.current = key

    async def generate(self, prompt, system=None, temperature=None):
        self.calls.append({"key": self.current, "prompt": prompt, "system": system, "temperature": temperature})
        if self.current not in self.replies:       # the recording never reached this client: the same fact
            self.not_covered = (f"the recording does not cover this path: client {self.name} has no reply "
                                f"for {self.current}")
            raise ProjectError(f"client {self.name}: the replay table has no reply for {self.current}")
        reply = self.replies[self.current]
        if isinstance(reply, list):
            if not reply:
                self.not_covered = (f"the recording does not cover this path: client {self.name} has no reply "
                                    f"left for {self.current}")
                raise NotRecorded(self.not_covered)
            reply = reply.pop(0)
        if isinstance(reply, dict) and set(reply) == {"raise"}:
            raise RuntimeError(reply["raise"])
        self.requests += 1
        return reply if isinstance(reply, str) else json.dumps(reply)

    def get_stats(self):
        return {"provider": self.name, "model": self.model, "requests": self.requests, "tokens": 0}


def load_replay(path) -> dict:
    """A replay file: client id -> {'agent.step': reply or list of replies}. A reply written as
    {"file": "relative/path"} is the text of that file, read from beside the replay file."""
    path = Path(path)

    def text(reply):
        if isinstance(reply, dict) and set(reply) == {"file"}:
            return (path.parent / reply["file"]).read_text()
        return reply

    return {client: {key: [text(r) for r in v] if isinstance(v, list) else text(v) for key, v in table.items()}
            for client, table in json.loads(path.read_text()).items()}


def live_clients(doc: dict, repo=None) -> dict:
    """Real model clients, as the file names them: the project's own factory when it has one,
    otherwise one object per entry of hurm.runtime.clients, built by that entry's entrypoint
    from the entry itself (model, effort, timeout: whatever the file says)."""
    runtime = doc["hurm"]["runtime"]
    if runtime["clients_factory"] is not None:
        return resolve(runtime["clients_factory"], repo)()
    missing = [c["id"] for c in runtime["clients"] if c["entrypoint"] is None]
    if missing or not runtime["clients"]:
        raise ProjectError(f"no entrypoint for model client(s) {', '.join(missing) or '(none declared)'}")
    return {c["id"]: resolve(c["entrypoint"], repo)(c) for c in runtime["clients"]}


def called_systems(doc: dict, built, prefix: str = "") -> list:
    """Each system DOC calls, every level down: (the prefix a run's clients for it carry, as
    `system:NAME/`, nested for deeper levels; its project file, loaded). A run is given a called
    system's clients under that prefix, so whoever holds the clients can hold them for every level."""
    out = []
    for t in doc["hurm"]["tooluse"]["whitelist"]:
        ep = t["entrypoint"]
        if t["mode"] == "delegate" and (ep["ref"] or "").startswith("system:"):
            project = Path(built) / ep["file"]
            child, mine = load(project), f"{prefix}{ep['ref']}/"
            out += [(mine, child)] + called_systems(child, project.parent, mine)
    return out


def resolve(ref: str, repo=None):
    """'package.module:name.attr' -> the object. `repo` is put on the import path first."""
    if repo is not None and str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    module, _, attr = ref.partition(":")
    obj = importlib.import_module(module)
    for part in attr.split("."):
        obj = getattr(obj, part)
    return obj


# --- run --------------------------------------------------------------------------------------


def run(doc, *, clients=None, data=None, variables=None, repo=None, clock=None, enable=(), tool_args=None,
        execute=False, answers=None, state_dir=None, never_wait=False, trial=False):
    """Run the file. There is one engine: the role engine runs it (satec/flow.py). `answers`:
    judgment point -> the answers a script gives there, in order (the replay front end of Human)."""
    from .flow import run as role_run
    return role_run(doc, clients=clients, data=data, variables=variables, repo=repo, clock=clock,
                    enable=enable, tool_args=tool_args, execute=execute, answers=answers, state_dir=state_dir,
                    never_wait=never_wait, trial=trial)


def command(agent: dict, values: dict) -> list:
    """The command line of a cli agent with its variables filled in."""
    rt = agent["runtime"]
    if rt["kind"] != "cli":
        raise ProjectError(f"{agent['id']} is not a command-line agent")
    missing = sorted(set(rt["variables"]) - set(values))
    if missing:
        raise ProjectError(f"{agent['id']}: no value for {', '.join(missing)}")
    return [expand_shell(part, values) for part in rt["argv"]]


# --- CLI --------------------------------------------------------------------------------------


def _pairs(items):
    return dict(i.split("=", 1) for i in items)


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(prog="python -m satec exec", description=__doc__.split("\n\n")[0])
    ap.add_argument("project", type=Path)
    ap.add_argument("--plan", action="store_true", help="check the file and print what it declares")
    ap.add_argument("--repo", type=Path, help="checkout that holds the project's entrypoints")
    ap.add_argument("--data", type=Path, help="JSON file: memory source id -> value")
    ap.add_argument("--replay", type=Path, help="JSON file: client id -> {'agent.step': reply}")
    ap.add_argument("--live", action="store_true", help="build real clients with the project's factory")
    ap.add_argument("--as-of", type=date.fromisoformat, help="run variable as_of")
    ap.add_argument("--var", action="append", default=[], metavar="NAME=VALUE", help="run variable")
    ap.add_argument("--enable", action="append", default=[], help="run this optional flow step")
    ap.add_argument("--tool-arg", action="append", default=[], metavar="STEP.NAME=VALUE")
    ap.add_argument("--execute", action="store_true", help="start the command of a cli agent")
    ap.add_argument("--state", type=Path, help="state directory; questions to the human go to STATE/human")
    ap.add_argument("--answers", type=Path, help="JSON file: judgment point -> list of answers, for replay")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    try:
        doc = load(a.project)
        if a.plan:
            print(f"{doc['name']}: {len(doc['agents'])} agents, {len(doc['hurm']['tooluse']['whitelist'])} tools, "
                  f"{len(doc['hurm']['memory']['sources'])} memory sources")
            for step in doc["flow"]:
                what = step["tool"] or f"{step['step'] or 'models'} <- {', '.join(step['agents'])}"
                if step["op"] == "repeat":
                    what = (f"back to {step['args']['to']} while {step['args']['while']} == "
                            f"{step['args']['equals']!r}, at most {doc['lifecycle']['revise_max']} passes")
                print(f"  flow    {step['id']:<10} {step['op']:<14} {what}")
            for agent in doc["agents"]:
                print(f"  agent   {agent['id']:<16} {agent['runtime']['kind']:<11} tools: "
                      f"{', '.join(agent['tools']) or '-'}")
            for agent, sid, access in access_table(doc):
                print(f"  access  {agent:<16} {access:<3} {sid}")
            return 0
        variables = _pairs(a.var)
        if a.as_of:
            variables["as_of"] = a.as_of
        clients = None
        if a.live:
            clients = live_clients(doc, a.repo)
        elif a.replay:
            clients = {n: ReplayClient(n, r) for n, r in load_replay(a.replay).items()}
        tool_args = {}
        for key, value in _pairs(a.tool_arg).items():
            step, name = key.split(".", 1)
            tool_args.setdefault(step, {})[name] = value
        from .flow import run as role_run
        out = role_run(doc, clients=clients, data=json.loads(a.data.read_text()) if a.data else {},
                       variables=variables, repo=a.repo, enable=a.enable, tool_args=tool_args,
                       execute=a.execute, state_dir=a.state, emit=print if a.state else None,
                       answers=json.loads(a.answers.read_text()) if a.answers else None)
    except ProjectError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    out.pop("calls")
    text = json.dumps(out, indent=2, default=str)
    if a.out:
        a.out.write_text(text + "\n")
    else:
        print(text)
    below = "; ".join(a for a in ((out.get("output") or {}).get("evidence") or {}).get("acts") or []
                      if a.startswith("system:"))
    if (out.get("output") or {}).get("error_class") == "run.stopped":     # stopped during the run: as before, 2
        print(f"stopped: {out['output']['reason']}" + (f"; acts already carried out in called systems: {below}"
                                                       if below else ""), file=sys.stderr)
        return 2
    if not accepted(out):
        if below:                    # the last line: what already happened in the systems it called
            print(f"not accepted; acts already carried out in called systems: {below}", file=sys.stderr)
        return 3
    refused = refused_points(out)
    if refused:
        # accepted, but the owner refused the act a judgment point guards: nothing was carried out
        # past that point. A caller tells this from "sent" by the exit status; the last line says it.
        print("accepted, not carried out: the owner refused at judgment point " + "; ".join(refused)
            + (f"; acts already carried out in called systems: {below}" if below else ""), file=sys.stderr)
        return 4
    return 0


def refused_points(out: dict) -> list:
    """The judgment points, at any level, whose last answer in the run was the owner's refusal, read
    from its Output (`system:NAME/POINT` below it). In a run that delivered, each guarded an act that
    therefore did not run (exit status 4). A point a trial held is no refusal of the owner's."""
    answers = ((out.get("output") or {}).get("evidence") or {}).get("answers") or {}
    return [p for p, a in answers.items() if a.get("choice") == "reject" and a.get("authority") != "trial"]


def accepted(out: dict) -> bool:
    """Whether a finished run delivered: its Output's status (flow.Flow.output builds it once, by
    one rule). Exit status 3 says it did not; 4 that it did, but the owner refused an act at a
    judgment point (`refused_points`)."""
    return (out.get("output") or {}).get("status") == "delivered"
