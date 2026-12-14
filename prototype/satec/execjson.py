"""Run a JSON project file (format json/1, framework/project.template.json) as written.

The file says everything the run needs: which agents exist, the text of each prompt, what each
prompt reads and where from, the model each agent prefers, what each agent may read and write,
which tools may be called and with which arguments, and the order of the steps. This module
does what the file says and nothing else. It holds no knowledge of any one project.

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
  "$clients.stats", "$agent.returncode", and the names of the run's own record above
  {"bool": value}                    whether the value is non-empty
  {"sha256_json": value}             SHA-256 of the value as JSON with sorted keys; null when
                                     the value is empty
  {"any": value, "where": {k: v}}    whether some entry of the list has those keys with those values
  an object or a list                the same, with every value inside it worked out
  anything else                      as written
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib
import json
import os
import re
import string
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path


class ProjectError(Exception):
    pass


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


def _needs(spec: dict):
    kind, _, sid = spec["from"].partition(":")
    return sid if kind == "memory" else "run." + sid if kind == "run" else None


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
            if step["tool"] not in tools:
                bad.append(f"flow {step['id']}: tool {step['tool']} is not on the whitelist")
            elif "runtime" not in tools[step["tool"]]["callers"]:
                bad.append(f"flow {step['id']}: the runtime is not a caller of {step['tool']}")
            elif step["store"] is not None and step["store"] not in tools[step["tool"]]["writes"]:
                bad.append(f"flow {step['id']}: {step['tool']} does not write {step['store']}")
        elif step["op"] == "branch":
            later = [s["id"] for s in doc["flow"][doc["flow"].index(step) + 1:]]
            if set(step["args"]) != {"to", "when", "equals"}:
                bad.append(f"flow {step['id']}: branch takes args to, when and equals")
            elif step["args"]["to"] not in later:
                bad.append(f"flow {step['id']}: branch goes to {step['args']['to']}, which is not a later step")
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
        self.calls, self.requests = [], 0
        self._local = threading.local()        # the key being answered, per calling thread

    @property
    def current(self):
        return getattr(self._local, "current", None)

    @current.setter
    def current(self, key):
        self._local.current = key

    async def generate(self, prompt, system=None, temperature=None):
        self.calls.append({"key": self.current, "prompt": prompt, "system": system, "temperature": temperature})
        if self.current not in self.replies:
            raise ProjectError(f"client {self.name}: the replay table has no reply for {self.current}")
        reply = self.replies[self.current]
        if isinstance(reply, list):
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


def _fill(value, **names):
    if isinstance(value, str):
        return value.format(**names)
    if isinstance(value, dict):
        return {k: _fill(v, **names) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, **names) for v in value]
    return value


def _parse(raw: str, response: dict):
    if response["format"] != "json":
        return raw
    raw = raw.strip()
    if response["strip_code_fence"] and raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0]
    return json.loads(raw)


class Run:
    def __init__(self, doc, clients=None, data=None, variables=None, repo=None, clock=None, execute=False):
        self.doc, self.clients, self.repo, self.execute = doc, clients or {}, repo, execute
        self.agents = {a["id"]: a for a in doc["agents"]}
        self.sources = {m["id"]: m for m in doc["hurm"]["memory"]["sources"]}
        self.tools = {t["tool"]: t for t in doc["hurm"]["tooluse"]["whitelist"]}
        self.syntax = doc["prompts"]["syntax"]
        self.texts = {k: t["text"] for k, t in doc["prompts"]["texts"].items()}
        self.data = dict(data or {})
        self.vars = dict(variables or {})
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.run = {}                      # step outputs: run["round1"]["macro"] = {...}
        self.assignment = {}               # agent id -> client id
        self.calls = []                    # every model call, in order
        self.commands = []                 # every command line built for a cli agent
        self.events = []                   # failures and skipped steps
        self.tool_results = {}
        self.passes = {}                   # repeat step id -> passes through its loop so far
        self.returncode = None
        self.failures = []                 # what each failed call's on_error.record says, in order
        self.attempts = {}                 # agent id -> every call made for it, with its outcome
        self.answered = {}                 # agent id -> identity of the client whose reply was kept
        self.providers = {c["id"]: c["provider"] for c in doc["hurm"]["runtime"]["clients"]}
        run_s = doc["hurm"]["runtime"]["timeouts"].get("run_s")
        self.deadline_s = float(run_s) if run_s is not None and run_s > 0 else None
        self.deadline = None               # set when the run starts

    # memory, behind each agent's rights
    def read(self, agent, sid):
        if sid not in agent["memory"]["read"]:
            raise AccessDenied(f"{agent['id']} may not read {sid}")
        if sid.startswith("run."):
            return self.run.get(sid[4:], {})
        if sid in self.data:
            return self.data[sid]
        locator = self.sources[sid]["locator"]
        if locator["kind"] in ("constant", "argument"):
            return locator["default"]
        if locator["kind"] == "file" and locator["ref"] is not None:
            return Path(expand_shell(locator["ref"], self.vars)).read_text()
        raise ProjectError(f"no value supplied for memory source {sid}")

    def write(self, agent, sid, value, keyed):
        if sid not in agent["memory"]["write"]:
            raise AccessDenied(f"{agent['id']} may not write {sid}")
        if not sid.startswith("run."):
            raise ProjectError(f"a step can only store its reply in a run.* source, not {sid}")
        if keyed:
            self.run.setdefault(sid[4:], {})[agent["id"]] = value
        else:
            self.run[sid[4:]] = value

    def variable(self, name):
        if name not in self.vars:
            raise ProjectError(f"no value for run variable {name}")
        return self.vars[name]

    def render(self, agent, spec):
        kind, _, sid = spec["from"].partition(":")
        if kind == "var":
            value = self.variable(sid)
        elif kind == "run":
            value = self.read(agent, "run." + sid)
            if spec["select"] == "self":
                value = value[agent["id"]]
            elif spec["select"] == "others":
                value = {k: v for k, v in value.items() if k != agent["id"]}
            elif spec["select"] is not None:
                value = value.get(spec["select"], spec["missing"]) if isinstance(value, dict) else spec["missing"]
        elif kind == "memory":
            value = self.read(agent, sid)
            if spec["select"] == "own_entry":      # a mapping gives each agent its own entry
                value = value.get(agent["id"], spec["missing"]) if isinstance(value, dict) else value
            elif spec["select"] is not None:
                raise ProjectError(f"unknown select {spec['select']} for a memory source")
        else:
            raise ProjectError(f"unknown input source {spec['from']}")
        how = spec["render"]
        if how == "text":
            return str(value)
        if how == "isoformat":
            return value.isoformat()
        if how == "json":
            return json.dumps(value, indent=spec["indent"], default=str if spec["default"] == "str" else None)
        if how == "newline_prefixed_or_empty":
            return ("\n" + value) if value else ""
        if how == "call":
            return resolve(spec["call"], self.repo)(value)
        raise ProjectError(f"unknown render {how}")

    # steps
    def assign(self, step):
        if not self.clients:
            raise ProjectError("no model clients")
        used = set()
        for aid in step["agents"]:
            model = self.agents[aid]["model"]
            if model["policy"] != "preferred_unused_else_first_available":
                raise ProjectError(f"agent {aid}: assign_models cannot apply policy {model['policy']}")
            pick = next((p for p in model["prefer"] if p in self.clients and p not in used), None)
            if pick is None:
                pick = next(iter(self.clients))
            else:
                used.add(pick)
            self.assignment[aid] = pick

    def chain(self, agent):
        model = agent["model"]
        if model["policy"] == "fallback_chain_first_valid_reply":
            names = [n for n in model["prefer"] if n in self.clients] or [next(iter(self.clients))]
            return [self.clients[n] for n in names]
        if agent["id"] not in self.assignment:
            raise ProjectError(f"agent {agent['id']} has no model; the flow has not assigned one")
        return [self.clients[self.assignment[agent["id"]]]]

    def prompt(self, agent, spec):
        inputs = {name: self.render(agent, s) for name, s in spec["inputs"].items()}
        text = self.texts[spec["prompt"]]
        return text.format(**inputs) if self.syntax == "python-format" else expand_shell(text, inputs)

    def identity(self, client):
        return {"client": client.name, "provider": self.providers.get(client.name, client.name),
                "model": getattr(client, "model", None)}

    async def ask(self, client, prompt, system, temperature):
        call = self.doc["hurm"]["runtime"]["call"]
        if call is None:
            return await client.generate(prompt, system=system, temperature=temperature)
        return await resolve(call, self.repo)(client, prompt, system=system, temperature=temperature,
                                              deadline=self.deadline)

    async def model_step(self, step, agent, spec, keyed):
        prompt = self.prompt(agent, spec)
        system = self.texts[agent["system_prompt"]] if agent["system_prompt"] else None
        value, last = None, None
        limit = self.doc["hurm"]["runtime"]["limits"].get("model_calls_per_run")
        attempts = self.attempts.setdefault(agent["id"], [])
        self.answered[agent["id"]] = None
        for client in self.chain(agent):
            if limit is not None and len(self.calls) >= limit:
                raise ProjectError(f"model call limit reached: {limit} calls in this run")
            if isinstance(client, ReplayClient):
                client.current = f"{agent['id']}.{step['step']}"
            self.calls.append({"agent": agent["id"], "step": step["step"], "client": client.name,
                               "system": system, "prompt": prompt, "temperature": spec["temperature"]})
            try:
                value = _parse(await self.ask(client, prompt, system, spec["temperature"]), spec["response"])
                attempts.append({**self.identity(client), "outcome": "ok", "error_class": None})
                self.answered[agent["id"]] = self.identity(client)
                break
            except ProjectError:
                raise
            except Exception as exc:  # noqa: BLE001 - the file says what a failed call stores
                last = exc
                skipped = getattr(exc, "started", True) is False
                if skipped:
                    self.calls.pop()               # the call never began
                attempts.append({**self.identity(client), "outcome": "skipped" if skipped else "failed",
                                 "error_class": type(exc).__name__})
                if spec["on_error"]["record"] is not None:
                    self.failures.append(_fill(spec["on_error"]["record"], client=client.name,
                                               error_class=type(exc).__name__, error=str(exc)))
                self.events.append({"step": step["id"], "agent": agent["id"], "client": client.name,
                                    "error": type(exc).__name__, "message": str(exc)[:300]})
        if value is None:
            value = _fill(spec["on_error"]["store"], error=str(last))
        if spec["writes"] is not None:
            self.write(agent, spec["writes"], value, keyed)

    def cli_step(self, step, agent, spec):
        argv = command(agent, {**self.vars, "prompt": self.prompt(agent, spec)})
        self.commands.append({"agent": agent["id"], "step": step["step"], "argv": argv,
                              "timeout_s": agent["runtime"]["timeout_s"]})
        if self.execute:
            done = subprocess.run(argv, stdin=subprocess.DEVNULL, timeout=agent["runtime"]["timeout_s"])
            self.returncode = done.returncode
            if done.returncode != 0:
                self.events.append({"step": step["id"], "agent": agent["id"], "returncode": done.returncode})
                if step["on_error"] == "raise":
                    raise ProjectError(f"{agent['id']} exited {done.returncode}")

    async def agent_step(self, step):
        keyed = len(step["agents"]) > 1
        agents = [self.agents[aid] for aid in step["agents"]]
        if step["mode"] == "parallel" and keyed and all(a["runtime"]["kind"] == "model_call" for a in agents):
            await asyncio.gather(*(self.model_step(step, a, a["steps"][step["step"]], keyed) for a in agents))
            return
        for aid in step["agents"]:
            agent = self.agents[aid]
            spec = agent["steps"][step["step"]]
            if agent["runtime"]["kind"] == "model_call":
                await self.model_step(step, agent, spec, keyed)
            elif agent["runtime"]["kind"] == "cli":
                self.cli_step(step, agent, spec)
            else:
                raise ProjectError(f"agent {aid} runs outside this file; it cannot be stepped from here")

    def payload(self):
        return {key: self.value(spec, strict=False) for key, spec in self.doc["output"]["payload"].items()}

    def tool(self, step, extra):
        tool = self.tools[step["tool"]]
        if tool["entrypoint"]["kind"] != "python":
            raise ProjectError(f"flow {step['id']}: only python tools run inside a flow")
        names = {}                         # as_of and known_at, read once for the whole call

        def name(key):
            if key not in names:
                names[key] = self.variable("as_of") if key == "as_of" else self.clock().isoformat()
            return names[key]

        args = {}
        for key, ref in step["args"].items():
            if not isinstance(ref, str):
                args[key] = self.value(ref)
            elif ref in ("$as_of", "$known_at"):
                args[key] = name(ref[1:])
            elif ref.startswith("$"):
                args[key] = self.value(ref)
            else:
                args[key] = ref.format(**{n: name(n) for n in placeholders(ref, "python-format")})
        args.update(extra or {})
        unknown = set(args) - {p["name"] for p in tool["parameters"]}
        if unknown:
            raise ProjectError(f"tool {step['tool']}: unknown arguments {sorted(unknown)}")
        fn = resolve(tool["entrypoint"]["ref"], self.repo)
        positional = [args.pop(p["name"]) for p in tool["parameters"]
                      if not p["keyword_only"] and p["name"] in args]
        try:
            self.tool_results[step["id"]] = fn(*positional, **args)
        except Exception as exc:  # noqa: BLE001
            if step["on_error"] != "log_and_continue":
                raise
            self.events.append({"step": step["id"], "tool": step["tool"],
                                "error": type(exc).__name__, "message": str(exc)[:300]})
            return
        if step["store"] is not None:
            self.run[step["store"][4:]] = self.tool_results[step["id"]]

    def value(self, ref, strict=True):
        """What a value in a tool's args or in output.payload stands for (the module text lists
        the forms). `strict`: a run variable that was not given is an error, not null."""
        if isinstance(ref, list):
            return [self.value(v, strict) for v in ref]
        if isinstance(ref, dict):
            if set(ref) == {"bool"}:
                return bool(self.value(ref["bool"], strict))
            if set(ref) == {"sha256_json"}:
                value = self.value(ref["sha256_json"], strict)
                return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False)
                                      .encode("utf-8")).hexdigest() if value else None
            if set(ref) == {"any", "where"}:
                return any(isinstance(entry, dict) and all(entry.get(k) == v for k, v in ref["where"].items())
                           for entry in self.value(ref["any"], strict))
            return {k: self.value(v, strict) for k, v in ref.items()}
        if not isinstance(ref, str) or not ref.startswith("$"):
            return ref
        head, _, rest = ref[1:].partition(".")
        if head == "payload":
            spec = self.doc["output"]["payload"]
            if rest and rest not in spec:
                raise ProjectError(f"{ref}: output.payload has no key {rest}")
            return self.value(spec[rest], strict=False) if rest else self.payload()
        if head == "var" and rest:
            return self.variable(rest) if strict else self.vars.get(rest)
        if head == "run" and rest:
            source, _, key = rest.partition(".")
            value = self.run.get(source, {})
            if not key:
                return value
            return value.get(key) if isinstance(value, dict) else None
        if head == "memory" and rest in self.sources:
            return self.data[rest] if rest in self.data else self.sources[rest]["locator"]["default"]
        if ref == "$clients.stats":
            return {n: c.get_stats() for n, c in self.clients.items()}
        if ref == "$agent.returncode":
            return self.returncode
        if ref == "$failures":
            return list(self.failures)
        if ref == "$assigned":
            return {aid: self.identity(self.clients[cid]) for aid, cid in self.assignment.items()}
        if ref == "$deadline.seconds":
            return self.deadline_s
        if head in ("chain", "attempts", "answered") and rest in self.agents:
            if head == "chain":
                return [c.name for c in self.chain(self.agents[rest])]
            return list(self.attempts.get(rest, [])) if head == "attempts" else self.answered.get(rest)
        raise ProjectError(f"unknown reference {ref}")

    def repeat(self, step):
        """True when the flow goes back: the condition holds and a pass is left."""
        done = self.passes.get(step["id"], 1)
        if step["store"] is not None:
            self.run[step["store"][4:]] = done
        again = (self.value(step["args"]["while"]) == step["args"]["equals"]
                 and done < self.doc["lifecycle"]["revise_max"])
        if again:
            self.passes[step["id"]] = done + 1
        return again

    async def go(self, enable=(), tool_args=None):
        flow, i = self.doc["flow"], 0
        self.deadline = time.monotonic() + self.deadline_s if self.deadline_s is not None else None
        while i < len(flow):
            step = flow[i]
            i += 1
            if step["optional"] and step["id"] not in enable:
                self.events.append({"step": step["id"], "skipped": "optional step not enabled"})
            elif step["op"] == "assign_models":
                self.assign(step)
            elif step["op"] == "agent_step":
                await self.agent_step(step)
            elif step["op"] == "tool":
                self.tool(step, (tool_args or {}).get(step["id"]))
            elif step["op"] == "repeat" and self.repeat(step):
                i = next(k for k, s in enumerate(flow) if s["id"] == step["args"]["to"])
            elif step["op"] == "branch" and self.value(step["args"]["when"]) == step["args"]["equals"]:
                self.events.append({"step": step["id"], "branch": step["args"]["to"]})
                i = next(k for k, s in enumerate(flow) if s["id"] == step["args"]["to"])
        return {"assignment": dict(self.assignment), "run": self.run, "payload": self.payload(),
                "calls": self.calls, "commands": self.commands, "events": self.events,
                "tool_results": self.tool_results}


def run(doc, *, clients=None, data=None, variables=None, repo=None, clock=None, enable=(), tool_args=None,
        execute=False):
    if os.environ.get("SATEC_ENGINE") == "role":
        from .flow import run as role_run
        return role_run(doc, clients=clients, data=data, variables=variables, repo=repo, clock=clock,
                        enable=enable, tool_args=tool_args, execute=execute)
    return asyncio.run(Run(doc, clients, data, variables, repo, clock, execute).go(enable, tool_args))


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
        out = run(doc, clients=clients, data=json.loads(a.data.read_text()) if a.data else {},
                  variables=variables, repo=a.repo, enable=a.enable, tool_args=tool_args, execute=a.execute)
    except ProjectError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    out.pop("calls")
    text = json.dumps(out, indent=2, default=str)
    if a.out:
        a.out.write_text(text + "\n")
    else:
        print(text)
    return 0
