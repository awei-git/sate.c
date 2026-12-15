"""A JSON project file run by the role engine: Runtime schedules the file's `flow`.

There is one engine (docs/architect.md §1). A JSON project file (framework/project.template.json)
is bound like any other project (satec/project.py `from_template`), and its `flow` is the plan
Runtime carries out with no model call of its own:

| flow step                    | part                                                          |
|------------------------------|---------------------------------------------------------------|
| assign_models                | Runtime: model access; each agent's Create pins what it got   |
| agent_step                   | an assignment to each listed agent, through Contact; the      |
|                              | agent runs its whole lifecycle and its Act is the prompt step |
| agent_step, mode parallel    | C: bounded fan-out, the agents' lifecycles run at once        |
| tool                         | toolUse: Runtime's call through the interface, under the      |
|                              | whitelist, act tools read back (I-13)                         |
| repeat                       | Trust: the route revise, at most lifecycle.revise_max passes  |
| branch                       | a step of the plan: skip ahead (or to `end`) when a stored value says so |

An agent may also call tools by its own choice inside a prompt step: the observe tools in its
`tools` list, at most N times in one step, where N is the Budget line of scope
TOOL_CALLS ("tool calls in one agent step"); without that line it calls none. A reply that is
exactly {"call": NAME, "args": {...}} is such a call (the prompt shows it filled in for the agent's
first tool; a call refused before a tool is sent back with its form, CALL_RETRIES times a step, and
does not count): it goes through the agent's own interface
(whitelist, mode, log), parameters named like a run variable (workdir) take the run's value,
and the result goes into the step's next prompt. Any other reply is the step's answer. Each turn
is one model call, recorded under the step's key like any other, and the tool results are
computed again on replay, so a run with agent tool calls still replays offline.

A file whose one agent calls every tool of its flow itself (execjson.single_agent) runs as that
agent's single lifecycle (docs/architect.md §4): one assignment, whose Act is the whole flow
(prompt steps are model calls, tool steps the agent's own calls through its interface, a
judgment point a builtin `human:POINT` tool) and whose Eval runs the criteria's instruments. A
revise route sends the failures back to Act, where a prompt reads them as `run:feedback`.

`Run` is the run's record: what a value, a reference or a prompt input means, and each agent's
memory rights (the vocabulary satec/execjson.py documents). `Flow` is Runtime carrying the plan
out over it. Reading and checking the file stays in satec/execjson.py.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from .execjson import (admission, deliver, delivers, in_copy, AccessDenied, ProjectError, ReplayClient, command, expand_shell, placeholders,
                       resolve, single_agent)
from .engine.hurm.tooluse import Tool
from .engine.interface import ADMITS, ApplicationInterface
from .provider import ModelResponse
from .engine import methods
from .engine.methods import feedback_from, route_for, run_criteria, _show
from .engine.records import Assignment, BindingError, Candidate, CheckResult, HardCapReached, Verdict
from .engine.system import System

RUNTIME = SimpleNamespace(name="runtime", act_tools=True)
TOOL_CALLS = "tool calls in one agent step"     # the Budget line's scope (dimension attempts)


CALL_RETRIES = 1     # a call refused before it reached a tool may be sent again this many times a step


def placeholder(name):
    """What an argument's value is in the call form the prompt shows: a value of exactly this text
    is the form copied, not a value, and the call is refused like any malformed one."""
    return f"<the whole text of {name}>" if "." in name else f"<the value of {name}>"


def tool_turns(tool_calls):
    """The most model calls one agent step with tools adds to its first. Each call it makes is a
    turn: a call that reaches a tool uses one of TOOL_CALLS calls, a refused one is sent back
    CALL_RETRIES times, and the calls end when either runs out. So a step makes at most
    TOOL_CALLS + CALL_RETRIES calls (the refused call that ends them included), each followed by
    one more turn. 0 for an agent with no tool calls."""
    return tool_calls + CALL_RETRIES if tool_calls else 0


def _tool_call(raw):
    """A reply that asks for a tool: exactly {"call": name, "args": {...}} (args optional), as
    JSON, possibly in one code fence. None for any other reply."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    if not text.startswith("{"):
        return None
    try:
        value = json.loads(text)
    except ValueError as exc:                # an attempted call that is not JSON is sent back, not taken as the answer
        return {"call": "", "args": {}, "malformed": f"not JSON: {exc}"} if '"call"' in text[:200] else None
    if isinstance(value, dict) and set(value) <= {"call", "args"} and isinstance(value.get("call"), str) \
            and isinstance(value.get("args", {}), dict):
        return {"call": value["call"], "args": value.get("args") or {}}
    if isinstance(value, dict) and "call" in value:
        return {"call": str(value.get("call") or ""), "args": {}, "malformed":
                "a call is exactly {\"call\": NAME, \"args\": {...}}, with no other key and args an object"}
    return None


# ---------------------------------------------------------------------- the run's record
#
# What the file's references, prompt inputs and memory rights mean during one run. `Flow` below
# is Runtime carrying the plan out over it.

def _fill(value, **names):
    if isinstance(value, str):
        return value.format(**names)
    if isinstance(value, dict):
        return {k: _fill(v, **names) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, **names) for v in value]
    return value


def review(value):
    """A reviewer's reply (the step that writes run.verdict) is a review only when it is an object
    whose route is "accept" or "revise", and one that accepts marks no criterion "fail". Anything
    else (no route, another word or case, a list, a string, a number, an empty object, an accept
    that fails its own criterion) is a failed review: it raises, and the step stores what its
    on_error says (route revise). So only "accept" from the reviewer lets an act run or the run
    count as accepted."""
    if not isinstance(value, dict) or value.get("route") not in ("accept", "revise"):
        raise ValueError('not a review: an object whose "route" is "accept" or "revise"')
    marks = value.get("criteria")
    if value["route"] == "accept" and isinstance(marks, dict) and "fail" in marks.values():
        raise ValueError("a review that accepts while it marks a criterion fail: "
                         + ", ".join(c for c, m in marks.items() if m == "fail"))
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
            # a run variable not given takes the input's `missing` value when it has one
            value = spec["missing"] if sid not in self.vars and spec["missing"] is not None else self.variable(sid)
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
            return json.dumps(value, indent=spec["indent"], ensure_ascii=False,
                              default=str if spec["default"] == "str" else None)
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

    def payload(self):
        return {key: self.value(spec, strict=False) for key, spec in self.doc["output"]["payload"].items()}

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
        if ref == "$budget":
            return [dict(line) for line in self.doc["input"]["budget"]["lines"]]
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



CHANGE_SET_MAX = 2_000_000      # characters: a larger change set fails closed
LIMIT_CHARGED = "no report from the command; the spend limit it was given"
NOT_READ = "a symlink or not a regular file"


def launch(argv, cwd, timeout_s):
    """The one place an agent run starts: (its stdout, what went wrong or None). Run in a
    container later, it changes here. A run past its timeout is killed with every process it
    started (I-15)."""
    from .clients import subscription_env
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True, env=subscription_env())
    try:
        out, err = proc.communicate(timeout=timeout_s)
        return out, f"exit {proc.returncode}: {err.decode(errors='replace').strip()[:300]}" if proc.returncode else None
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        return proc.communicate()[0], f"no end within {timeout_s} s"


def files_in(folder: Path) -> dict:
    """Each file under FOLDER: its bytes, or NOT_READ for a symlink (to a file or a folder) or
    anything else that is not a regular file. Those are never followed or read."""
    found = {}
    for top, dirs, names in os.walk(folder):
        for name in dirs + names:
            path = Path(top) / name
            if path.is_symlink() or (name in names and not path.is_file()):
                found[path.relative_to(folder).as_posix()] = NOT_READ
            elif name in names:
                found[path.relative_to(folder).as_posix()] = path.read_bytes()
    return found


def python_tool(entry: dict, repo) -> Tool:
    """A whitelisted Python tool of a JSON file, as the interface calls it: `fn(ctx, **args)`."""
    params = entry["parameters"]

    def fn(ctx, **args):
        target = resolve(entry["entrypoint"]["ref"], repo)
        # by position only up to the first parameter the call leaves out; the rest by name (a
        # positional list that skipped one would bind each later value to the wrong parameter)
        positional = []
        for p in params:
            if p["keyword_only"] or p["name"] not in args:
                break
            positional.append(args.pop(p["name"]))
        try:
            return target(*positional, **args)
        except Exception as exc:     # the tool's own code broke while it ran (not a refusal around it)
            exc.raised_by_tool = True
            raise

    return Tool(entry["tool"], entry["mode"], fn, readback=readback(entry, repo),
                doc=entry["contract"] or "")


def readback(entry: dict, repo):
    """The read-back the file declares for a tool (I-13), or None.

    `readback.ref` names the function the tool's own code runs after its write: the Tetra
    ledger's `_read_back`, a built tool's read-back from its doc. It raises when the state it
    reads disagrees with the write, so the call fails there; a call that returns has been read
    back. The interface records which function did it."""
    rb = entry["readback"]
    if rb["when"] == "none" or rb["ref"] is None:
        return None
    note = f"{rb['ref']} ({rb['when']}), run by the tool; it raises when the state disagrees"
    return lambda ctx, args, result: {"matches": True, "by": note}


# What a judgment point that authorizes an act answers in a trial run, without asking anyone: an
# authorization is the owner's (Human), and a trial cannot make one, nor reuse one given for another run.
TRIAL_HOLD = {"choice": "reject", "by": "trial", "trial": True,
              "note": "not carried out: a trial carries out no act; acts are authorized by the owner, not by a trial"}


OWN_FILES = ("restore", "apply_patch", "write_outcome")   # act tools on the run's own working files only


def _shown(got: dict) -> dict:
    """A call's result as the calling model reads it: each file it returned by name, size and
    sha256, not its text. The text reaches the caller by code: the artifact the calling tool
    writes (`carry`), which a model reads through its declared inputs, and the tool log line."""
    files = {name: {"bytes": len(text.encode()), "sha256": hashlib.sha256(text.encode()).hexdigest()}
             for name, text in (got.get("files") or {}).items()}
    return {**got, "files": files}


def _output(got: dict) -> dict:
    """The Output part of a call's result: what a caller's tool log and record keep of it."""
    return {k: got[k] for k in ("status", "error_class", "verdict", "reason", "answers", "acts") if k in got}


def assigned(doc: dict, task_id: str, variables: dict | None) -> Assignment:
    """The Assignment a run of a file starts from: the file's goal and criteria ids, and as payload
    the input files by name and sha256 (None when absent), nothing else. Input files are the files
    of the working directory no agent of the file writes."""
    agents = {a["id"] for a in doc["agents"]}
    work = Path((variables or {}).get("workdir") or ".")
    inputs = {}
    for m in doc["hurm"]["memory"]["sources"]:
        ref = (m.get("locator") or {}).get("ref") or ""
        if m["locator"]["kind"] == "file" and ref.startswith("$workdir/") and not agents & set(m.get("writers") or []):
            f = work / ref[len("$workdir/"):]
            inputs[ref[len("$workdir/"):]] = hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None
    inp = doc.get("input") or {}
    return Assignment(task_id, "runtime", doc.get("name") or "system", "task", inp.get("goal") or "",
                      [c["id"] for c in inp.get("criteria") or []], payload={"inputs": inputs})


def answers_at_points(out: dict, doc: dict | None = None) -> dict:
    """The last answer at each judgment point of a run: {point: {"choice", "authority"}}, from the
    questions it asked (`human`) and a built system's points (`point_*` in its payload). The
    authority is the point's own, as the file names it (`trial` for a point a trial held), a fact
    the engine holds; what the answerer typed (`by`, the note) stays with the system's record."""
    gates = {re.sub(r"[^A-Za-z0-9]+", "_", g["id"]).strip("_").lower(): g
             for g in ((doc or {}).get("hurm") or {}).get("human", {}).get("gates") or []}
    last = {}
    for h in out.get("human") or []:
        if isinstance(h.get("answer"), dict):
            last[h["point"]] = {"choice": h["answer"].get("choice"),
                                "authority": "trial" if h["answer"].get("trial") else h.get("authority")}
    for key, answer in (out.get("payload") or {}).items():
        if key.startswith("point_") and isinstance(answer, dict) and answer:
            point = key[len("point_"):]
            authority = "trial" if answer.get("trial") else (gates.get(point) or {}).get("authority")
            last.setdefault(point, {"choice": answer.get("choice"), "authority": authority})
    return last


def acts_done(doc, work, since, child) -> list:
    """The acts a called system carried out in one call: each line its tool log gained during the call
    (from line SINCE) for an act tool of its own package, then those of the systems it called in turn,
    as `system:NAME/ACT`. The engine's tools on the run's own working files are not acts on the world."""
    modes = {t["tool"].split(".", 1)[-1]: t["mode"] for t in doc["hurm"]["tooluse"]["whitelist"]}
    log = Path(work) / "tool-log.jsonl"
    lines = log.read_text().splitlines()[since:] if log.exists() else []
    acts = [e["tool"] for e in map(json.loads, lines)       # a call refused before the tool is no act
            if modes.get(e["tool"]) == "act" and e["tool"] not in OWN_FILES
            and not (isinstance(e.get("result"), dict) and ({"refused", "raised"} & set(e["result"])))]
    for c in (child.systems if child is not None else []):
        acts += [f"system:{c['system']}/{a}" for a in c.get("acts") or []]
    return acts


def guarded_act(flow, args) -> str | None:
    """The act tool a judgment point's call authorizes: the flow step its `proposal.before` names,
    when that step calls an act tool (the form `satec build` writes); else None."""
    proposal = args.get("proposal")
    before = proposal.get("before") if isinstance(proposal, dict) else None
    if not before or flow is None:
        return None
    step = next((s for s in flow.doc["flow"] if s["id"] == before and s["op"] == "tool"), None)
    tool = flow.tools.get(step["tool"]) if step else None
    return step["tool"] if tool and tool["mode"] == "act" else None


def human_tool(entry: dict, system) -> Tool:
    """A judgment point as the agent reaches it: a whitelisted tool whose entrypoint is
    `builtin` `human:POINT`. The call asks the system's Human at that point (hurm.human.gates)
    and returns the answer; the point's own timeout, cap and timeout action apply. In a trial run
    (the Evolver's), a point that authorizes an act is not asked: it answers TRIAL_HOLD, the act is
    not carried out, and the run records it (`held_in_trial`)."""
    point = entry["entrypoint"]["ref"][len("human:"):]

    def fn(ctx, **args):
        flow = system.flow
        if flow is not None and flow.trial:
            act = guarded_act(flow, args)
            if act:
                flow.held_in_trial.append({"point": point, "act": act})
                return dict(TRIAL_HOLD)
        human = system.human
        if hasattr(human, "ask"):
            return human.ask(point, args)
        d = human.decide(point, args, next(iter(human.authorities), "human"))
        return {"choice": d.choice, "note": d.note, **(d.modified or {})}

    return Tool(entry["tool"], entry["mode"], fn, doc=entry["contract"] or f"ask the human at {point}")


def system_tool(entry: dict, system) -> Tool:
    """A system this one calls as a tool (toolUse; framework/bindings.md §5): a whitelisted
    `delegate` tool whose entrypoint is `builtin` `system:NAME`, `file` the called system's built
    project file. The call runs that system on its own file and its own Human, within the smaller of
    its own Budget lines and what this system grants it (`Flow.call_system`)."""
    name = entry["entrypoint"]["ref"][len("system:"):]

    def fn(ctx, **args):
        return system.flow.call_system(entry, args)

    return Tool(entry["tool"], "delegate", fn, doc=entry["contract"] or f"call the system {name}")


GRANT_SEP = ": "                 # a caller's Budget line for a called system: scope "TOOL: SCOPE"


def granted(doc: dict, caller: dict, tool: str) -> tuple[dict, list]:
    """(the called system's file DOC with each of its Budget lines lowered to what CALLER grants the
    call through TOOL, where that is less; the lines granted). A line the called system does not
    have is added. The engine reads a line where it applies: the model calls in one run, the
    attempts (revise rounds), a model call's time, a check's time, the tool calls of a step."""
    doc = json.loads(json.dumps(doc))
    prefix = tool + GRANT_SEP
    lines = [ln for ln in caller["input"]["budget"]["lines"] if ln["scope"].startswith(prefix)]
    own = doc["input"]["budget"]["lines"]
    applied = []
    for ln in lines:
        scope, cap = ln["scope"][len(prefix):], ln["hard_cap"]
        if cap is None:
            continue
        mine = next((x for x in own if x["scope"] == scope and x["dimension"] == ln["dimension"]), None)
        if mine is None:
            own.append({**ln, "scope": scope})
        elif mine["hard_cap"] is None or cap < mine["hard_cap"]:
            mine["hard_cap"] = cap
        cap = next(x["hard_cap"] for x in own if x["scope"] == scope and x["dimension"] == ln["dimension"])
        applied.append({"dimension": ln["dimension"], "scope": scope, "hard_cap": cap, "unit": ln["unit"]})
        if scope == "model calls in one run":
            limits = doc["hurm"]["runtime"]["limits"]
            have = limits.get("model_calls_per_run")
            limits["model_calls_per_run"] = cap if have is None else min(have, cap)
        elif scope == "attempts in one run":
            doc["lifecycle"]["revise_max"] = min(doc["lifecycle"].get("revise_max") or cap, cap)
        elif scope == "one model call":
            for c in doc["hurm"]["runtime"]["clients"]:
                c["timeout_s"] = cap if c.get("timeout_s") is None else min(c["timeout_s"], cap)
        elif scope == "one check or probe run":
            for t in doc["hurm"]["tooluse"]["whitelist"]:
                if t.get("timeout_s") is not None:
                    t["timeout_s"] = min(t["timeout_s"], cap)
    return doc, applied


def runtime_interface(system) -> ApplicationInterface:
    """The interface Runtime calls the flow's tools through: the tools whose callers the file
    lists as `runtime`, nothing else."""
    doc = system.project.doc
    allow = [t["tool"] for t in doc["hurm"]["tooluse"]["whitelist"] if "runtime" in t["callers"]]
    return ApplicationInterface("runtime", RUNTIME, system.project,
                                {"hurm": {"tooluse": {"allow": allow}}}, system.registry,
                                system.runtime, system.memory, system.human, system, system.emit)


# ====================================================================== the agents' stage methods
# Act and Eval for an agent of a JSON project file, added to the engine's method tables. They
# read the flow that drives the system (`ctx.sys.flow`), so they live here, not in the engine.


def prompt_step(ctx) -> Candidate:
    """Act for an agent of a JSON project file (satec/flow.py): the prompt step its assignment
    names, through the clients Create pinned; the reply is stored where the file says."""
    art = ctx.sys.flow.act(ctx)
    ctx.emit("A", f"step {art['step']}: reply "
                  + (f"stored in {art['writes']}" if art["writes"] else "not stored"))
    return Candidate(art)


def check_reply(ctx, cand: Candidate) -> Verdict:
    """Eval for a prompt step: the stored reply reads back as the reply Act received (I-13).
    What the reply is worth is judged where the file judges it: by an Evaluator's step and the
    flow's repeat, against the criteria."""
    art = cand.artifact
    if art["writes"] is None:
        ctx.emit("T", "nothing stored -> accept")
        return Verdict("accept", [])
    held = ctx.sys.flow.stored(art["writes"], ctx.agent.id, art["keyed"])
    ok = held == art["value"]
    check = CheckResult("STORED", "process", ok,
                        f"{art['writes']} read back {'matches' if ok else 'differs from'} the reply")
    ctx.emit("T", f"read-back {_show([check])} -> {'accept' if ok else 'stop'}")
    return Verdict("accept" if ok else "stop", [check], reason="" if ok else check.observation)


def run_plan(ctx) -> Candidate:
    """Act for the one agent of a JSON project file (satec/flow.py `plan`): the whole flow, its
    prompt steps as model calls and its tool steps as its own calls through its interface."""
    art = ctx.sys.flow.plan_act(ctx)
    ctx.emit("A", f"plan done (attempt {ctx.attempt}): stored {', '.join(sorted(art['value'])) or 'nothing'}")
    return Candidate(art)


def check_plan(ctx, cand: Candidate) -> Verdict:
    """Eval for the one agent: each criterion's instrument, run through its own interface on
    what its Act stored (`$run`). A failure sends the failures back to Act (route revise)."""
    flow = ctx.sys.flow
    subs = {"run": dict(flow.run), "tool_calls": [c.__dict__ for c in ctx.iface.calls_for(ctx.run_id)],
            "whitelist": ctx.record.whitelist}
    if "workdir" in flow.vars:
        subs["workspace"] = flow.vars["workdir"]
    results = run_criteria(ctx, ctx.record.criteria, subs)
    route = route_for(results)
    flow.rounds.append({"attempt": ctx.attempt, "route": route,
                        "checks": {r.criterion: {True: "pass", False: "fail", None: "abstain"}[r.passed]
                                   for r in results},
                        "why": {r.criterion: r.observation for r in results if r.passed is not True}})
    failing = [r for r in results if r.passed is False]
    by_human = route == "revise" and bool(failing) and all(
        (r.evidence.get("result") or {}).get("refused_by_human") for r in failing)
    flow.rounds[-1]["by_human"] = by_human
    # An instrument may say no revision of this run can pass it (`stop`: its reason), as an
    # Evolver's trial does when only a live trial could show a gain: the run stops in this round.
    stop = next(((r.evidence.get("result") or {}).get("stop") for r in failing
                 if (r.evidence.get("result") or {}).get("stop")), None)
    if stop:
        flow.rounds[-1]["route"] = "stop"
        ctx.emit("T", f"self-check {_show(results)} -> stop: {stop}")
        return Verdict("stop", results, feedback_from(results), reason=stop)
    ctx.emit("T", f"self-check {_show(results)} -> {route}" + (" (a human refused)" if by_human else ""))
    return Verdict(route, results, feedback_from(results), by_human=by_human)


methods.ACT.update(prompt_step=prompt_step, run_plan=run_plan)
methods.EVAL.update(check_reply=check_reply, check_plan=check_plan)


class FileSystem(System):
    """The engine's System for a JSON project file: the file's Python, human and system tools
    are registered and called through interfaces, and Create pins, per agent, the clients the
    flow gave it."""

    def __init__(self, project, state_dir, human=None, emit=print):
        super().__init__(project, state_dir, human=human, emit=emit)
        self.flow = None                     # the flow that drives this system, while it runs
        for entry in project.doc["hurm"]["tooluse"]["whitelist"]:
            kind, ref = entry["entrypoint"]["kind"], entry["entrypoint"]["ref"] or ""
            if kind == "python":
                self.registry.register(python_tool(entry, project.root))
            elif kind == "builtin" and ref.startswith("human:"):
                self.registry.register(human_tool(entry, self))
            elif kind == "builtin" and ref.startswith("system:"):
                self.registry.register(system_tool(entry, self))
        self.runtime_iface = runtime_interface(self)

    def bound_model(self, agent) -> dict:
        if self.flow is None:
            raise BindingError("a JSON project file runs through its flow (satec/flow.py)")
        return self.flow.bound(self.flow.entry(agent.id))


class Flow(Run):
    def __init__(self, system, clients=None, data=None, variables=None, repo=None, clock=None,
                 execute=False):
        super().__init__(system.project.doc, clients, data, variables, repo, clock, execute)
        self.sys = system
        self.lock = threading.Lock()
        self.raised: dict = {}          # task id -> the error that stops the flow
        self.outputs: list = []         # (assignment, Output) for every agent step, in order
        self.run_id = None
        self.failed_by: list = []       # the agent of each entry of self.failures
        self.steps = {s["id"]: s for s in self.doc["flow"]}
        self.single = single_agent(self.doc)
        self.rounds: list = []          # one agent's Eval, round by round: route and checks
        self.spent_before: dict = {}    # client -> its cost figure before the call in flight
        self.spent_usd = self.delegated_usd = 0.0   # what this run's own calls cost; what the systems it called did
        self.enable, self.tool_args = (), {}
        self.systems: list = []         # each call of a system this one calls, as `call_system` records it
        self.answers, self.never_wait, self.trial = None, False, False
        self.held_in_trial = []           # in a trial run: each act a judgment point did not authorize
        self.acts_failed = []             # each act tool that raised while it ran: it may have partly happened
        self.system_results = {}          # a called system's result by (tool, input content): one call, one result
        self.delegated = 0                # model calls made inside called systems (every level), on this run's line
        self.versions = {}                # an agent run's command: its version, asked once at Create
        self.limit_charged = 0            # agent runs (every level) that gave no report: charged their spend limit
        system.flow = self

    async def go(self, enable=(), tool_args=None):
        flow = self.doc["flow"]
        self.run_id = self.sys.runtime.new_run_id("runtime")
        self.started = time.monotonic()
        log = Path(self.vars["workdir"]) / "tool-log.jsonl" if self.vars.get("workdir") else None
        self.log_from = len(log.read_text().splitlines()) if log and log.exists() else 0   # this run's lines
        self.deadline = self.started + self.deadline_s if self.deadline_s is not None else None
        self.enable, self.tool_args = enable, tool_args or {}
        self.ran, self.refused = set(), None
        if self.single:
            for step in flow:
                if step["op"] == "assign_models":
                    self.assign(step)
            aid = self.doc["agents"][0]["id"]
            await asyncio.to_thread(self.dispatch, aid, {"plan": True, "step": None, "keyed": False},
                                    "the whole flow, as its Act")
        else:
            await asyncio.to_thread(self.walk)
        return self.result()

    def walk(self, ctx=None):
        """The one walker, for a file of several agents (Runtime steps it) and for one agent's Act
        (CTX: the agent's own calls, through its interface). Admission and Deliver are held by
        place; a branch skips ahead; a repeat goes back while its condition holds and a pass is left."""
        flow, i = self.doc["flow"], 0
        agent = self.entry(ctx.agent.id) if ctx else None
        held, checks = deliver(self.doc), admission(self.doc)
        while i < len(flow):
            if held and i == held[0] and not delivers(self.verdict()):
                self.events.append({"step": flow[i]["id"], "held": "the Output is not delivered: Deliver does not run"})
                i = held[1]
                continue
            step = flow[i]
            self.ran.add(step["id"])
            i += 1
            if step["op"] == "assign_models":
                if ctx is None:                     # one agent's models were bound before its Create
                    self.assign(step)
            elif step["optional"] and step["id"] not in self.enable:
                self.events.append({"step": step["id"], "skipped": "optional step not enabled"})
            elif step["op"] == "agent_step":
                asyncio.run(self.agent_step(step) if ctx is None else
                            self.model_step(step, agent, agent["steps"][step["step"]], False, ctx))
            elif step["op"] == "tool":
                self.tool(step, self.tool_args.get(step["id"]), ctx)
                got = self.tool_results.get(step["id"])
                if step["id"] in checks and isinstance(got, dict) and got.get("ok") is False:
                    self.refused = got.get("summary") or json.dumps(got, sort_keys=True, default=str)[:300]
                    self.events.append({"step": step["id"], "refused": self.refused})
                    i = next((k for k, s in enumerate(flow) if s["op"] == "tool"       # the Output is not held
                              and s["tool"].rsplit(".", 1)[-1] == "write_outcome"), len(flow))
            elif step["op"] == "repeat" and self.repeat(step):
                i = next(k for k, s in enumerate(flow) if s["id"] == step["args"]["to"])
            elif step["op"] == "branch" and self.value(step["args"]["when"]) == step["args"]["equals"]:
                self.events.append({"step": step["id"], "branch": step["args"]["to"]})
                i = len(flow) if step["args"]["to"] == "end" else next(
                    k for k, s in enumerate(flow) if s["id"] == step["args"]["to"])

    def result(self) -> dict:
        task = getattr(self, "task", None)
        out = {"assignment": dict(self.assignment), "run": self.run, "payload": self.payload(),
               **({"task": dataclasses.asdict(task)} if task else {}),
               "calls": self.calls, "commands": self.commands, "events": self.events,
               "tool_results": self.tool_results}
        if self.systems:
            out["systems"] = list(self.systems)
        mine = self.doc["hurm"]["runtime"]["limits"].get("model_calls_per_run")
        if self.systems:                  # the run's line, with what it spent itself and each system it called
            by = {}
            for c in self.systems:
                by[c["system"]] = by.get(c["system"], 0) + (c.get("model_calls") or 0)
            out["budget"] = [{"scope": "model calls in one run", "hard_cap": mine, "itself": self.made(),
                              "systems": by, "total": self.made() + self.delegated}]
        by_usd = {}                       # what the run cost: its own calls and each system's, every level down
        for c in self.systems:
            by_usd[c["system"]] = round(by_usd.get(c["system"], 0.0) + c.get("cost_usd_in_all", 0.0), 6)
        out["cost_usd"] = {"itself": round(self.spent_usd, 6), "systems": by_usd,
                           "total": round(self.spent_usd + self.delegated_usd, 6)}
        held = list(self.held_in_trial) + [{**h, "point": f"system:{c['system']}/{h['point']}"}
                                           for c in self.systems for h in c.get("held_in_trial") or []]
        if held:
            out["held_in_trial"] = held
        if self.single and self.outputs:
            a, o = self.outputs[-1]
            out["lifecycle"] = {"task": a.task_id, "status": o.status, "error": o.error_class,
                                "rounds": list(self.rounds)}
            human = self.sys.human
            out["human"] = list(getattr(human, "asked", []))
        out["output"] = self.output(out)
        return out

    def output(self, out) -> dict:
        """The run's Output, in an agent's words, built once at the end (stamped by the engine, never
        from a model). One agent: that agent's own Output. Several: delivered only when the verdict's
        route is accept (the rule of Agent.output), otherwise partial; the evidence holds what the run
        holds: cost, elapsed time, model and tool calls, the owner's answer at each judgment point and
        the acts carried out. Every reader of whether a run was accepted reads this status."""
        payload = out["payload"]
        if getattr(self, "stopped", None) is not None:          # stopped during the run: a cap, a frozen point
            work, since = self.vars.get("workdir"), getattr(self, "log_from", 0)
            log = Path(work) / "tool-log.jsonl" if work else None
            return {"status": "no_output", "error_class": "run.stopped", "reason": self.stopped, "verdict": None,
                    "evidence": {"stamped_by": "engine", "run_id": self.run_id, "status": "no_output",
                                 "cost": out["cost_usd"]["total"], "elapsed": round(time.monotonic() - self.started, 4),
                                 "model_calls": self.made() + self.delegated,
                                 "tool_calls": len(log.read_text().splitlines()[since:]) if log and log.exists() else 0,
                                 "answers": self.answers_below(out),
                                 "acts": acts_done(self.doc, work, since, self) if work else [],
                                 **({"acts_failed": failed} if (failed := self.failed_acts()) else {}), **self.cost_note()}}
        if self.single:
            _, o = self.outputs[-1]
            return {"status": o.status, "error_class": o.error_class,
                    "verdict": o.verdict.summary() if o.verdict else None,
                    "evidence": {**(o.evidence.as_dict() if o.evidence else {}), "answers": self.answers_below(out)}}
        verdict = payload.get("verdict")
        if getattr(self, "refused", None) is not None:          # its input check refused: admission
            return {"status": "no_output", "error_class": "input.refused", "reason": self.refused, "verdict": None,
                    "evidence": {"stamped_by": "engine", "run_id": self.run_id, "status": "no_output",
                                 "cost": out["cost_usd"]["total"], "model_calls": self.made() + self.delegated,
                                 "elapsed": round(time.monotonic() - self.started, 4)}}
        # a file that declares no Eval at its own level: by finishing, for now
        ok = True if "verdict" not in payload else delivers(verdict)
        work, since = self.vars.get("workdir"), getattr(self, "log_from", 0)
        log = Path(work) / "tool-log.jsonl" if work else None
        return {"status": "delivered" if ok else "partial", "error_class": None if ok else "eval.not_accepted",
                "verdict": {"route": verdict.get("route"), "checks": verdict.get("criteria") or {}}
                           if isinstance(verdict, dict) else None,
                "evidence": {"stamped_by": "engine", "run_id": self.run_id, "status": "delivered" if ok else "partial",
                             "cost": out["cost_usd"]["total"], "elapsed": round(time.monotonic() - self.started, 4),
                             "model_calls": self.made() + self.delegated,
                             "tool_calls": len(log.read_text().splitlines()[since:]) if log and log.exists() else 0,
                             "answers": self.answers_below(out),
                             "acts": acts_done(self.doc, work, since, self) if work else [],
                             **({"acts_failed": failed} if (failed := self.failed_acts()) else {}), **self.cost_note(),
                             **({"not_carried_out": missed} if (missed := self.not_carried_out(ok, out)) else {})}}

    def cost_note(self) -> dict:
        return {"cost_note": f"the cost includes the whole spend limit of {self.limit_charged} agent run(s) that gave no "
                             "report: that figure is the limit, not a measurement"} if self.limit_charged else {}

    def failed_acts(self) -> list:
        """Each act that raised while it ran, its own and each called system's (`system:NAME/ACT`)."""
        return self.acts_failed + [f"system:{c['system']}/{a}" for c in self.systems for a in c.get("acts_failed") or []]

    def answers_below(self, out) -> dict:
        """The owner's answers in this run's Output: its own points', then each called system's as its
        Output carries them, under the path acts take (`system:NAME/POINT`), so they cross every door."""
        got = answers_at_points(out, self.doc)
        for c in self.systems:
            got.update({f"system:{c['system']}/{p}": a for p, a in (c.get("answers") or {}).items()})
        return got

    def verdict(self):
        """The verdict as the Output will read it: the payload's, else the run's."""
        spec = self.doc["output"]["payload"].get("verdict")
        return self.value(spec, strict=False) if spec is not None else self.run.get("verdict")

    def not_carried_out(self, ok, out) -> list:
        """Each act tool step of Deliver that did not run in this run, and why."""
        held = deliver(self.doc)
        if not held:
            return []
        refused = [p for p, a in answers_at_points(out, self.doc).items() if a.get("choice") != "approve"]
        why = ("the Output is not delivered" if not ok else
               "the owner did not approve at " + ", ".join(refused) if refused else "a judgment point held it")
        return [{"step": s["id"], "act": s["tool"].rsplit(".", 1)[-1], "why": why}
                for s in self.doc["flow"][held[0]:held[1]]
                if s["op"] == "tool" and (self.tools.get(s["tool"]) or {}).get("mode") == "act"
                and s["id"] not in getattr(self, "ran", set())]

    def plan(self, ctx) -> dict:
        """The one agent's Act: the whole flow, in order. Prompt steps are its model calls; tool
        steps are its own calls through its interface; a branch skips ahead. On a revise round
        the Eval's failures are in run:feedback before the first step."""
        agent = self.entry(ctx.agent.id)
        if self.bound(agent)["name"] != ctx.record.model["name"]:
            raise ProjectError(f"{agent['id']}: the clients changed after Create (I-4)")
        self.run["feedback"] = [{"criterion": f["criterion"], "why": f["why"]} for f in ctx.feedback]
        self.run["attempt"] = ctx.attempt
        self.walk(ctx)
        return {"step": "plan", "writes": None, "keyed": False, "value": dict(self.run)}

    # ------------------------------------------------------------------ agent steps (C)

    async def agent_step(self, step):
        keyed = len(step["agents"]) > 1
        agents = [self.agents[aid] for aid in step["agents"]]
        if step["mode"] == "parallel" and keyed and all(a["runtime"]["kind"] == "model_call" for a in agents):
            marks = len(self.calls), len(self.failures), len(self.events)
            await asyncio.gather(*(asyncio.to_thread(self.assign_step, step, a["id"], keyed) for a in agents))
            self._in_order(marks, step["agents"])
            return
        for a in agents:
            if a["runtime"]["kind"] not in ("model_call", "cli"):
                raise ProjectError(f"agent {a['id']} runs outside this file; it cannot be stepped from here")
            await asyncio.to_thread(self.assign_step, step, a["id"], keyed)

    def assign_step(self, step, aid, keyed):
        """One agent step is one assignment: admitted by the agent's interface, run through
        Create, Act ⇄ Eval, Output and Deliver, returned with its evidence stamped."""
        self.dispatch(aid, {"flow_step": step["id"], "step": step["step"], "keyed": keyed},
                      f"flow {step['id']}", f" (step {step['step']})")

    def dispatch(self, aid, payload, label, what=""):
        member = self.sys.contact.pick(aid)            # a pool's next member, or the agent
        agent = self.sys.agents[member]
        a = Assignment(self.sys.contact.new_task_id(), "runtime", member, ADMITS[agent.role.name],
                       self.sys.project.goal, [c["id"] for c in self.sys.project.criteria], payload)
        self.sys.emit(f"[R] {label}: {a.task_id} to {member}{what}")
        res = self.sys.dispatch(a, 0)
        with self.lock:
            self.outputs.append((a, res["output"]))
        err = self.raised.pop(a.task_id, None)
        if err is not None:
            raise err
        out = res["output"]
        if out is None:
            raise ProjectError(f"{member} did not admit {a.task_id}: {res['receipt'].note}")
        if out.status == "no_output":
            raise ProjectError(f"{member} returned no output for {a.task_id}: {out.error_class}")

    def _in_order(self, marks, order):
        """A fan-out's records in the order the file lists its agents, whichever ran first."""
        rank = {aid: i for i, aid in enumerate(order)}
        c, f, e = marks
        self.calls[c:] = sorted(self.calls[c:], key=lambda x: rank.get(x["agent"], len(rank)))
        pairs = sorted(zip(self.failed_by[f:], self.failures[f:]), key=lambda x: rank.get(x[0], len(rank)))
        self.failed_by[f:] = [x[0] for x in pairs]
        self.failures[f:] = [x[1] for x in pairs]
        self.events[e:] = sorted(self.events[e:], key=lambda x: rank.get(x.get("agent"), len(rank)))

    # ------------------------------------------------------------------ an agent's Act

    def entry(self, agent_id: str) -> dict:
        """The file's entry for an agent; a pool's members share their pool's entry."""
        return self.agents[agent_id if agent_id in self.agents else agent_id.rsplit(".", 1)[0]]

    def bound(self, agent: dict) -> dict:
        """What Create pins for an agent (I-4): the clients it will try, in order, or its
        command line."""
        kind = agent["runtime"]["kind"]
        if kind != "model_call":
            argv = agent["runtime"]["argv"][:1]
            if in_copy(agent) and argv and self.here() is None and argv[0] not in self.versions:   # I-4: what ran
                done = subprocess.run(argv + ["--version"], capture_output=True, text=True, timeout=30)
                self.versions[argv[0]] = f"{argv[0]} {(done.stdout or done.stderr).strip()[:80]}"
            return {"name": kind, "version": self.versions.get(argv[0] if argv else None) or " ".join(argv) or "-",
                    "family": ""}
        chain = self.chain(agent)
        first = self.identity(chain[0])
        return {"name": ",".join(c.name for c in chain), "version": str(first["model"]),
                "family": first["provider"]}

    def act(self, ctx) -> dict:
        """The prompt step of the assignment, as the agent's Act. The flow stops on what the
        file says stops it; the agent's run still ends in an Output that records it."""
        p = ctx.assignment.payload
        agent = self.entry(ctx.agent.id)
        spec = agent["steps"][p["step"]]
        step = self.steps[p["flow_step"]]
        try:
            if agent["runtime"]["kind"] == "model_call":
                if self.bound(agent)["name"] != ctx.record.model["name"]:
                    raise ProjectError(f"{agent['id']}: the clients changed after Create (I-4)")
                value = asyncio.run(self.model_step(step, agent, spec, p["keyed"], ctx))
            elif in_copy(agent):
                value = self.agent_run(ctx, step, agent, spec)
            else:
                value = self.cli_step(step, agent, spec)
        except Exception as e:  # noqa: BLE001 - handed to the flow, which stops on it
            self.raised[ctx.assignment.task_id] = e
            raise
        return {"step": p["step"], "writes": spec["writes"], "keyed": p["keyed"], "value": value}

    def plan_act(self, ctx) -> dict:
        try:
            return self.plan(ctx)
        except Exception as e:  # noqa: BLE001 - handed to the run, which stops on it
            self.raised[ctx.assignment.task_id] = e
            raise

    def stored(self, sid: str, agent_id: str, keyed: bool):
        held = self.run.get(sid[4:], {})
        return held.get(self.entry(agent_id)["id"]) if keyed else held

    def agent_tools(self, agent):
        """The tools an agent may call by its own choice, and how many calls one step may make: its
        observe tools, and the systems it calls (delegate)."""
        n = next((ln["hard_cap"] for ln in self.doc["input"]["budget"]["lines"]
                  if ln["scope"] == TOOL_CALLS and ln["dimension"] == "attempts" and ln["hard_cap"] is not None), 0)
        tools = [t for t in agent["tools"] if (self.tools.get(t) or {}).get("mode") in ("observe", "delegate")]
        return (tools, int(n)) if tools and n else ([], 0)

    def agent_tool(self, ctx, agent, call, allowed):
        """One tool call the agent asked for, through its own interface. The result, or what went
        wrong, is what the agent reads next."""
        name = call["call"]
        if name not in allowed:                      # a tool's short name, as the prompt lists it
            name = next((t for t in allowed if t.rsplit(".", 1)[-1] == name), name)
        if name not in allowed:
            why = call.get("malformed") or (f"{call['call']} is not a tool you may call; yours: "
                                            + ", ".join(t.rsplit('.', 1)[-1] for t in allowed))
            return {"error": why, "form": [self.call_form(t) for t in allowed]}
        copied = sorted(k for k, v in call["args"].items() if isinstance(v, str)
                        and v.strip() == placeholder(k))
        params = {p["name"] for p in self.tools[name]["parameters"]}
        fixed = {k: self.vars[k] for k in params if k in self.vars}
        held = {p["name"] for p in self.tools[name]["parameters"] if p.get("default_source")}   # the call passes it
        given = call["args"]
        why = call.get("malformed") or (
            "set by the run, not by you: " + ", ".join(sorted(set(given) & (set(fixed) | held)))
            if set(given) & (set(fixed) | held)
            else "not parameters of " + call["call"] + ": " + ", ".join(sorted(set(given) - params))
            if set(given) - params else "the example's placeholder, not a value: " + ", ".join(copied)
            if copied else None)
        if why:
            if self.tools[name]["mode"] == "delegate":     # the last call shows, even one refused before the tool
                self.not_called(name, self.tools[name]["entrypoint"]["ref"][len("system:"):], why)
            return {"error": why, "form": [self.call_form(name)]}
        if ctx is None:
            return {"error": "no interface to call through outside an assignment"}
        try:
            return ctx.iface.call(ctx.run_id, name, **given, **fixed)
        except Exception as exc:  # noqa: BLE001 - the agent reads what went wrong
            return {"error": f"{type(exc).__name__}: {str(exc)[:500]}"}

    def log_refused(self, agent, made):
        """A call refused before it reached a tool, in the tool log beside the calls that ran: the
        call as sent, why, and whether the agent may send it again in this step."""
        if "workdir" not in self.vars:
            return
        with open(Path(self.vars["workdir"]) / "tool-log.jsonl", "a") as f:
            f.write(json.dumps({"tool": made["call"] or "(no tool named)", "result": {
                "refused": made["result"]["error"], "retry": made["retry"], "agent": agent["id"],
                "args": made["args"]}}, sort_keys=True, ensure_ascii=False, default=str) + "\n")

    def call_form(self, name):
        """The exact form of a call of tool NAME, filled in with its own arguments: what a call
        refused before it reached the tool is shown, so the agent can send it again."""
        args = {p["name"]: placeholder(p["name"]) for p in self.tools[name]["parameters"]
                if not p.get("default_source") and p["name"] not in self.vars}
        return {"call": name.rsplit(".", 1)[-1], "args": args}

    @staticmethod
    def follow_up(prompt, made, left):
        """The step's prompt again, with the tool calls made so far and their results."""
        lines = [prompt, "", "Your tool calls in this step, with their results:"]
        for i, c in enumerate(made, 1):
            result = json.dumps(c["result"], ensure_ascii=False, default=str)
            lines += [f"{i}. {json.dumps({'call': c['call'], 'args': c['args']}, ensure_ascii=False)}",
                      "   result: " + (result if len(result) <= 20000 else result[:20000] + " ...")]
            if c.get("retry"):
                lines.append("   This call was refused before it reached a tool, so it does not count. Send it "
                             "again in the form shown, with each <...> replaced by its value.")
            elif c.get("retry") is False:
                lines.append("   This call was refused before it reached a tool, again: no more calls in this step.")
        lines += ["", f"You may make {left} more tool call(s) the same way, or reply with your final answer."
                  if left else "No tool calls are left in this step: reply with your final answer."]
        return "\n".join(lines)

    async def model_step(self, step, agent, spec, keyed, ctx=None):
        prompt = self.prompt(agent, spec)
        allowed, per_step = self.agent_tools(agent)
        system = self.texts[agent["system_prompt"]] if agent["system_prompt"] else None
        value, last = None, None
        limit = self.doc["hurm"]["runtime"]["limits"].get("model_calls_per_run")
        attempts = self.attempts.setdefault(agent["id"], [])
        self.answered[agent["id"]] = None
        for client in self.chain(agent):
            made, turn, used, refused = [], prompt, 0, 0
            try:
                while True:                          # one model call a turn; a tool call adds a turn
                    with self.lock:
                        self.capped(limit)
                        self.calls.append({"agent": agent["id"], "step": step["step"], "client": client.name,
                                           "system": system, "prompt": turn, "temperature": spec["temperature"]})
                        mine = self.calls[-1]
                    if isinstance(client, ReplayClient):
                        client.current = f"{agent['id']}.{step['step']}"
                    t0 = time.monotonic()
                    self.spent_before[id(client)] = getattr(client, "cost_usd", None)
                    raw = await self.ask(client, turn, system, spec["temperature"])
                    mine["reply"] = raw
                    call = _tool_call(raw) if allowed and used < per_step and refused <= CALL_RETRIES else None
                    if call is None:
                        break
                    self._charge(ctx, client, step, "ok", t0)
                    result = await asyncio.to_thread(self.agent_tool, ctx, agent, call, allowed)
                    made.append({k: v for k, v in call.items() if k != "malformed"} | {"result": result})
                    if isinstance(result, dict) and "form" in result:
                        refused += 1                 # refused before a tool: not the step's call; one retry
                        made[-1]["retry"] = refused <= CALL_RETRIES
                        self.log_refused(agent, made[-1])
                    else:
                        used += 1
                    mine["tool_call"] = made[-1]
                    # the prompt again, rendered now: a file a call just carried is read through the
                    # agent's own declared inputs, not out of the call's result
                    turn = self.follow_up(self.prompt(agent, spec), made,
                                          per_step - used if refused <= CALL_RETRIES else 0)
                parsed = _parse(raw, spec["response"])
                value = review(parsed) if spec["writes"] == "run.verdict" else parsed
                attempts.append({**self.identity(client), "outcome": "ok", "error_class": None})
                self.answered[agent["id"]] = self.identity(client)
                self._charge(ctx, client, step, "ok", t0)
                break
            except ProjectError:
                raise
            except Exception as exc:  # noqa: BLE001 - the file says what a failed call stores
                last = exc
                skipped = getattr(exc, "started", True) is False
                if skipped:
                    with self.lock:
                        self.calls.remove(mine)        # the call never began
                else:
                    self._charge(ctx, client, step, type(exc).__name__, t0)
                attempts.append({**self.identity(client), "outcome": "skipped" if skipped else "failed",
                                 "error_class": type(exc).__name__})
                if spec["on_error"]["record"] is not None:
                    with self.lock:
                        self.failed_by.append(agent["id"])
                        self.failures.append(_fill(spec["on_error"]["record"], client=client.name,
                                                   error_class=type(exc).__name__, error=str(exc)))
                self.events.append({"step": step["id"], "agent": agent["id"], "client": client.name,
                                    "error": type(exc).__name__, "message": str(exc)[:300]})
        if value is None:
            value = _fill(spec["on_error"]["store"], error=str(last))
        if spec["writes"] is not None:
            self.write(agent, spec["writes"], value, keyed)
        return value

    def made(self) -> int:
        """This run's own model calls: each call, and each turn of an agent run its command reported."""
        return sum(c.get("turns", 1) for c in self.calls)

    def capped(self, limit):
        if limit is not None and self.made() + self.delegated >= limit:
            stop = ProjectError(f"model call limit reached: {limit} calls in this run" + (
                f" ({self.delegated} of them in the systems it called)" if self.delegated else ""))
            stop.stops_the_run = True        # a stop during the run, not a refusal of the file
            raise stop

    def agent_run(self, ctx, step, agent, spec):
        """A worker that is one whole agent run. Its command runs in a copy of the files it may read
        and write; only what changed in its write scope comes back, written and read back here (I-1,
        I-13); every other change, and each call its command line refused, is logged as refused
        (I-10). Its reported cost and turns are charged (I-3, I-5). A replay answers with what the
        run left, and the same boundary runs over it again."""
        work, key, t0 = Path(self.vars["workdir"]), f"{agent['id']}.{step['step']}", time.monotonic()
        with self.lock:
            self.capped(self.doc["hurm"]["runtime"]["limits"].get("model_calls_per_run"))
        client = self.clients.get(agent["id"]) or (ReplayClient(f"{self.here()}{agent['id']}", {})
                                                   if self.here() is not None else None)  # a replay never goes live
        prompt = self.prompt(agent, spec)
        if client is not None:
            client.current = key
            got = json.loads(asyncio.run(client.generate(prompt)))
        else:
            got = self.run_copy(agent, prompt, work)
        self.calls.append({"agent": agent["id"], "step": step["step"], "client": agent["id"], "system": None,
                           "prompt": prompt, "temperature": None, "reply": json.dumps(got), "turns": got["turns"]})
        log = []
        for rel, text in got["files"].items():
            path = work / rel
            if text is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            if (path.read_text() if path.exists() else None) != text:
                raise ProjectError(f"{rel}: the copy of {agent['id']}'s work did not read back")
        log.append({"tool": agent["id"], "result": {**({"failed": got["error"] + "; nothing taken back"} if got["error"] else {}),
                                                    **({"reported": got["reported"]} if got.get("reported") else {}), "files": {
            rel: hashlib.sha256(t.encode()).hexdigest() if t is not None else None for rel, t in got["files"].items()}}})
        log += [{"tool": agent["id"], "result": {"refused": f"{why}; not taken back"}} for why in got["refused"]]
        log += [{"tool": f"{agent['id']}/{d}", "result": {"refused": "blocked by its command line"}} for d in got["denied"]]
        with open(work / "tool-log.jsonl", "a") as f:
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in log)
        if got["error"]:
            self.events.append({"step": step["id"], "agent": agent["id"], "error": got["error"]})
        self.spent_usd += got["cost_usd"]
        self.limit_charged += got.get("basis") == LIMIT_CHARGED
        resp = ModelResponse(content={}, tokens=0, model=agent["id"], version=self.bound(agent)["version"], family="",
                             call={"served_model": ",".join(got["models"]) or None, "outcome": got["error"] or got.get("reported") or "ok",
                                   "cost_usd": got["cost_usd"], "cost_basis": got.get("basis")})
        self.sys.runtime.charge_model(ctx.run_id, resp, key, time.monotonic() - t0)
        return None

    def run_copy(self, agent, prompt, work):
        """Run AGENT's command in a copy: its readable and writable files, nothing else. A directory
        it was given (a `directory` source it reads) is copied in without .git, and its one artifact
        is then the change set of that directory, written here from the comparison, never by it."""
        rel = lambda s: Path(expand_shell(self.sources[s]["locator"]["ref"], self.vars)).relative_to(work).as_posix()  # noqa: E731
        kind = lambda s: (self.sources.get(s) or {}).get("locator", {}).get("kind")  # noqa: E731
        scope = [rel(s) for s in agent["memory"]["write"] if not s.startswith("run.")]
        folder = next((s for s in agent["memory"]["read"] if kind(s) == "directory"), None)
        budget = self.sys.runtime.budget           # the file has a money line (execjson.check)
        left = max(budget.lines["money"].hard_cap - budget.spent["money"], 0.0)
        with tempfile.TemporaryDirectory(prefix="satec-agent-") as tmp:
            copy, base = Path(tmp), {}
            for name in scope + [rel(s) for s in agent["memory"]["read"] if kind(s) == "file"]:
                if (work / name).is_file():
                    (copy / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(work / name, copy / name)
            if folder:
                shutil.copytree(expand_shell(self.sources[folder]["locator"]["ref"], self.vars), copy / folder,
                                ignore=shutil.ignore_patterns(".git"))
                base = files_in(copy / folder)
                try:                                 # a revise round goes on from the change set it left
                    left_by_it = json.loads((work / scope[0]).read_text())["files"].items()
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    left_by_it = []                  # the starting artifact: no change set yet
                for name, text in left_by_it:
                    target = copy / folder / name
                    if text is None:
                        target.unlink(missing_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(text)
            given = files_in(copy)
            out, error = launch(command(agent, {**self.vars, "prompt": prompt,
                                                "spend_usd": f"{left:.4f}"}), copy, agent["runtime"]["timeout_s"])
            try:
                report = json.loads(out)
            except ValueError:
                report = None
            report = report if isinstance(report, dict) else {}
            cost, turns = report.get("total_cost_usd"), report.get("num_turns")
            if not isinstance(cost, (int, float)) or isinstance(cost, bool) or not math.isfinite(cost) or cost < 0:
                cost, basis = left, LIMIT_CHARGED    # no report, or no cost in it: charged the limit it had
            else:
                basis = "the command's own report"
            now = files_in(copy)
            changed = sorted(r for r in set(given) | set(now) if given.get(r) != now.get(r))
            mine = (lambda r: r.startswith(folder + "/")) if folder else \
                (lambda r: r in scope and isinstance(now.get(r), bytes))  # noqa: E731
            files = {r: now.get(r) for r in changed if mine(r)}
            if folder:
                after = files_in(copy / folder)
                files = {f"{folder}/{r}": after.get(r) for r in sorted(set(base) | set(after)) if base.get(r) != after.get(r)}
                bad = [r for r, b in files.items() if b == NOT_READ   # .git as a file system that ignores case reads it
                       or any(part.lower().rstrip(". ") == ".git" for part in r.split("/"))]
                if bad:                              # it would come back as a link out, or as a git hook
                    error = error or f"{bad[0]}: {NOT_READ}, or under .git"
            try:
                files = {} if error else {r: b.decode() if b is not None else None for r, b in files.items()}
            except UnicodeDecodeError:
                error = "a changed file is not text"
            if folder and not error:
                text = json.dumps({"directory": folder, "files": {r[len(folder) + 1:]: t for r, t in files.items()}},
                                  ensure_ascii=False, indent=1, sort_keys=True) + "\n"
                error = f"its change set is {len(text)} characters, over {CHANGE_SET_MAX}" \
                    if len(text) > CHANGE_SET_MAX else None
                files = {scope[0]: text}
            return {"files": {} if error else files,
                    "refused": [f"{r}: " + (f"outside {agent['id']}'s write scope" if folder or r not in scope else
                                            "removed, but this system reads it" if r not in now else f"{NOT_READ}; never read")
                                for r in changed if not mine(r)],
                    "denied": [f"{d.get('tool_name')} {json.dumps(d.get('tool_input'), ensure_ascii=False)[:200]}"
                               for d in report.get("permission_denials") or [] if isinstance(d, dict)],
                    "cost_usd": float(cost), "turns": turns if isinstance(turns, int) and turns > 0 else 1, "basis": basis,
                    "models": sorted(m) if isinstance(m := report.get("modelUsage"), dict) else [], "error": error,
                    "reported": "the command reported an error" if report.get("is_error") is True else None}

    def _charge(self, ctx, client, step, outcome, t0):
        """Runtime keeps every model call against the run that made it."""
        if ctx is None:
            return
        who = self.identity(client)
        before, after = self.spent_before.get(id(client)), getattr(client, "cost_usd", None)
        cost = (after - before) if isinstance(before, (int, float)) and isinstance(after, (int, float)) else None
        self.spent_usd += cost or 0.0
        resp = ModelResponse(content={}, tokens=0, model=client.name, version=str(who["model"]),
                             family=who["provider"], call={"served_model": who["model"], "outcome": outcome,
                                                           "cost_usd": round(cost, 6) if cost is not None else 0.0,
                                                           "cost_basis": "the client's own figure" if cost is not None
                                                           else "not reported"})
        self.sys.runtime.charge_model(ctx.run_id, resp, f"{ctx.agent.id}.{step['step']}",
                                      time.monotonic() - t0)

    # ------------------------------------------------------------------ a system called as a tool

    def child_clients(self, name, doc, built):
        """The called system's model clients: the ones this run was given for it (`system:NAME/ID`),
        else its own, as its file names them. A replay never goes live: a client it was not given
        is a replay client with no replies."""
        from .execjson import ReplayClient, live_clients
        prefix = f"system:{name}/"
        given = {k[len(prefix):]: c for k, c in self.clients.items() if k.startswith(prefix)}
        need = [c["id"] for c in doc["hurm"]["runtime"]["clients"]]
        runs = [a["id"] for a in doc["agents"] if in_copy(a)]          # its agent runs: replayed, never live
        deeper = {k: c for k, c in given.items() if k.startswith("system:") or k in runs}
        if all(n in given for n in need):
            return {**{n: given[n] for n in need}, **deeper}
        here = self.here()
        if here is not None:          # named by its whole path, so a short recording names its level
            return {**{n: given.get(n) or ReplayClient(f"{here}{prefix}{n}", {}) for n in need + runs}, **deeper}
        return live_clients(doc, built)

    def here(self):
        """In a replay, this run's place from the top ("" at the top, "system:A/" below it): what
        its own replay clients' names carry before their ids. None when the run is not a replay."""
        from .execjson import ReplayClient
        if not any(isinstance(c, ReplayClient) for c in self.clients.values()):
            return None
        return next((c.name[:-len(k)] for k, c in self.clients.items()
                     if isinstance(c, ReplayClient) and c.name.endswith(k)), "")

    def carry(self, tool, got):
        """A fact travels by code: each artifact of this run whose writer is TOOL (a Memory source
        written by the tool that calls a system) gets the file of the same name the call returned,
        as returned; empty when the call was not delivered. Then each file of facts is built again
        (`record`): this happens after every call, made or not."""
        for s in self.doc["hurm"]["memory"]["sources"]:
            ref = (s.get("locator") or {}).get("ref") or ""
            if tool in (s.get("writers") or []) and s["id"].startswith("artifact.") and ref.startswith("$workdir/"):
                name = ref[len("$workdir/"):]
                (Path(self.vars["workdir"]) / name).write_text((got.get("files") or {}).get(name, ""))
        self.record()

    def code_written(self):
        """{file: observe tool} for each file of this run that an observe tool of this system builds
        by code (its one writer, a Memory source): an input of a system it calls, or a file of facts."""
        out = {}
        for s in self.doc["hurm"]["memory"]["sources"]:
            ref = (s.get("locator") or {}).get("ref") or ""
            ws = s.get("writers") or []
            t = next((w for w in ws if (self.tools.get(w) or {}).get("mode") == "observe"), None)
            if t and s["id"].startswith("artifact.") and ref.startswith("$workdir/"):
                out[ref[len("$workdir/"):]] = t
        return out

    def record(self):
        """The files of facts: each file an observe tool builds by code that no system this one calls
        takes as input, built again from what the run holds (the tool log, this system's own files),
        through Runtime's interface like `derive`. A tool that fails leaves its file empty."""
        takes = {str(p.get("default_source") or "")[len("$workdir/"):] for t in self.tools.values()
                 if t.get("mode") == "delegate" for p in t.get("parameters") or []}
        work = Path(self.vars["workdir"])
        by_tool = {}
        for name, t in self.code_written().items():
            if name not in takes:
                by_tool.setdefault(t, []).append(name)
        for t, names in by_tool.items():
            try:
                got = self.sys.runtime_iface.call(self.run_id, t, workdir=str(work))
            except Exception as exc:  # noqa: BLE001 - a tool that raises records nothing
                got = {"ok": False, "summary": f"{type(exc).__name__}: {str(exc)[:200]}"}
            store = next((w for w in self.tools[t].get("writes") or [] if w.startswith("run.")), None)
            if store:                                # the run record keeps what it returned (run.tool_KEY)
                self.run[store[4:]] = got
            files = (got.get("files") if isinstance(got, dict) else None) or {}
            ok = isinstance(got, dict) and got.get("ok") is not False
            for k in names:
                (work / k).write_text(files.get(k, "") if ok and isinstance(files.get(k), str) else "")

    def derive(self, held):
        """Each input a call passes that an observe tool of this system derives (its Memory source's
        writer): the tool runs on this system's files, the flow's own call through Runtime's
        interface under its time line (so it is in the tool log and the run record), and the file it
        returns is written. None, or why an input could not be derived; its files are then empty."""
        by_tool = {}
        for k in held:
            for s in self.doc["hurm"]["memory"]["sources"]:
                if ((s.get("locator") or {}).get("ref") or "") == f"$workdir/{k}":
                    t = next((w for w in s.get("writers") or [] if (self.tools.get(w) or {}).get("mode") == "observe"),
                             None)
                    if t:
                        by_tool.setdefault(t, []).append(k)
        work = Path(self.vars["workdir"])
        for t, names in by_tool.items():
            try:
                got = self.sys.runtime_iface.call(self.run_id, t, workdir=str(work))
            except Exception as exc:  # noqa: BLE001 - a tool that raises derives nothing
                got = {"ok": False, "summary": f"{type(exc).__name__}: {str(exc)[:200]}"}
            store = next((w for w in self.tools[t].get("writes") or [] if w.startswith("run.")), None)
            if store:                                # the run record keeps what it returned (run.tool_KEY)
                self.run[store[4:]] = got
            files = (got.get("files") if isinstance(got, dict) else None) or {}
            missing = [k for k in names if not isinstance(files.get(k), str)]
            if not isinstance(got, dict) or got.get("ok") is False or missing:
                for k in names:
                    (work / k).write_text("")
                why = got.get("summary") if isinstance(got, dict) else None
                return (f"{', '.join(missing or names)} could not be derived by {t.rsplit('.', 1)[-1]}"
                        + (f": {why}" if why else ""))
            for k in names:
                (work / k).write_text(files[k])
        return None

    def not_called(self, tool, name, why):
        """A call of TOOL that never reached the system NAME: an Output with nothing delivered
        (no_output, `input.refused`, and why), its carried artifact emptied, and the tool log
        saying so, as for any call (the last call shows, even this one)."""
        got = {"system": name, "status": "no_output", "error_class": "input.refused", "reason": why}
        log = Path(self.vars["workdir"]) / "tool-log.jsonl"
        with open(log, "a") as f:
            f.write(json.dumps({"tool": f"system:{name}", "result": {**got, "files": {}}}, sort_keys=True,
                               ensure_ascii=False) + "\n")
        self.carry(tool, got)
        return got

    def call_system(self, entry, args):
        """One call of a system this one calls (C, recursion). Its input files are the call's
        arguments, and each file this system holds by the same name (`default_source`); it runs in
        WORKDIR/systems/NAME on its own built file, with its own Human (its judgment points go to
        the authority its own file names, its act tools keep their gates) and its own state
        (STATE/systems/NAME: its kept runs and candidates, for an Evolver of its own), within the
        smaller of its Budget lines and the grant. What comes back is its Output, as its own run
        stamped it (Flow.output): status (delivered only when its own checks accepted it),
        error_class, verdict, the owner's answer at each of its judgment points, the acts it
        carried out, and its files when delivered.
        One call, one result within a run: a call of the same tool with the same input files (by
        content) returns the result already obtained, and the system is not run again; the record
        says which call answered it (`answered_from`). A caller sent back to revise thus gets the
        earlier outcome: no second act, no second question to the owner."""
        from .build import _front, _modules, _put_back, _set_aside
        from .execjson import load
        name = entry["entrypoint"]["ref"][len("system:"):]
        repo = Path(self.repo or ".").resolve()
        project = repo / entry["entrypoint"]["file"]
        built = project.parent
        held = {p["name"]: p["default_source"] for p in entry["parameters"] if p["default_source"]}
        missing = [p["name"] for p in entry["parameters"] if p["required"] and p["name"] not in args]
        if set(args) & set(held) or missing:
            why = ("held by this system, not given: " + ", ".join(sorted(set(args) & set(held)))
                   if set(args) & set(held) else "give each input file's whole text: " + ", ".join(missing))
            return self.not_called(entry["tool"], name, why)
        why = self.derive(held)
        if why:                       # an input code could not build: an ordinary outcome, no system runs
            return self.not_called(entry["tool"], name, why)
        inputs = {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2) for k, v in args.items()}
        for k, src in held.items():
            source = Path(str(src).replace("$workdir", self.vars["workdir"], 1))
            inputs[k] = source.read_text() if source.is_file() else None
        key = hashlib.sha256(json.dumps([entry["tool"], inputs], sort_keys=True).encode()).hexdigest()
        with self.lock:
            earlier = self.system_results.get(key)
            if earlier is not None:
                n = sum(1 for c in self.systems if c["system"] == name) + 1
                first = earlier["stamp"]["call"]
        if earlier is not None:
            return self.returned(entry, {"tool": entry["tool"], "system": name, "call": n, "answered_from": first,
                                         **_output(earlier), "acts": [], "calls": [], "cost_usd": {}},
                                 {**earlier, "answered_from": first},
                                 f"the same input as call {first}; its result, not run again")
        doc, grant = granted(load(project), self.doc, entry["tool"])
        # The run's own line covers what it delegates: the grant is the most one call may take out of
        # it, never extra. The called system runs within what is left of it (and so on, every level).
        mine = self.doc["hurm"]["runtime"]["limits"].get("model_calls_per_run")
        if mine is not None:
            with self.lock:
                left = max(mine - self.made() - self.delegated, 0)
            limits = doc["hurm"]["runtime"]["limits"]
            limits["model_calls_per_run"] = left if limits.get("model_calls_per_run") is None else min(
                limits["model_calls_per_run"], left)
        work = Path(self.vars["workdir"]) / "systems" / name
        work.mkdir(parents=True, exist_ok=True)
        since = len((work / "tool-log.jsonl").read_text().splitlines()) if (work / "tool-log.jsonl").exists() else 0
        for k, v in args.items():
            (work / k).write_text(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2))
        for k, src in held.items():
            source = Path(str(src).replace("$workdir", self.vars["workdir"], 1))
            shutil.copyfile(source, work / k)
        clients = self.child_clients(name, doc, built)
        before = {k: getattr(c, "cost_usd", None) for k, c in clients.items()}
        with self.lock:
            n = sum(1 for c in self.systems if c["system"] == name) + 1
        state = Path(self.sys.memory.dir) / "systems" / name
        holder, out, stopped = {}, None, None
        given, here = (self.answers or {}).get(f"system:{name}"), self.here()
        # a replay whose answers for this system are not a table of point to answers (a record made
        # before every level was kept) does not cover it, as a client with no reply does not
        unread = (f"the recording does not cover this path: the answers recorded for {here}system:{name} are not "
                  "a table of judgment point to answers") if here is not None and given is not None \
            and not isinstance(given, dict) else None
        names, saved = _modules(doc) | {x.stem for x in built.glob("*.py")}, list(sys.path)   # all of its own
        aside = _set_aside(names)
        try:
            _front(built)
            out = run(doc, clients=clients, repo=built, variables={"workdir": str(work)}, state_dir=state,
                      answers=given, never_wait=self.never_wait,
                      trial=self.trial,
                      emit=lambda m: self.sys.emit(f"  | {name}: {m}"), keep=holder)
        except Exception as exc:  # noqa: BLE001 - a called system that stops is a call not accepted
            stopped = f"{type(exc).__name__}: {str(exc)[:300]}"
        finally:
            _put_back(names, aside)
            sys.path[:] = saved
        child = holder.get("flow")
        calls = list(child.calls) if child is not None else []
        spent = (child.made() + child.delegated) if child is not None else 0
        usd = child.spent_usd + child.delegated_usd if child is not None else 0.0
        with self.lock:
            self.delegated += spent
            self.limit_charged += child.limit_charged if child is not None else 0
            self.delegated_usd += usd
        o = (out or {}).get("output") or {"status": "no_output", "error_class": "run.stopped",
                                           "reason": stopped or "the run gave no Output"}
        ok = o["status"] == "delivered"
        held = list((out or {}).get("held_in_trial") or [])
        acts = acts_done(doc, work, since, child)     # named whatever the status: they already happened
        output = {"status": o["status"], "error_class": o.get("error_class"), "verdict": o.get("verdict"),
                  **({"reason": o["reason"]} if o.get("reason") else {}),
                  "answers": dict((o.get("evidence") or {}).get("answers") or {}), "acts": acts,
                  **({"acts_failed": f} if (f := (o.get("evidence") or {}).get("acts_failed")) else {})}
        cost = {k: round(getattr(c, "cost_usd") - before[k], 6) for k, c in clients.items()
                if isinstance(before.get(k), (int, float)) and isinstance(getattr(c, "cost_usd", None), (int, float))}
        # its replies and answers with every level below it (its own record), and where a replay
        # had no reply left, at whatever depth
        rec = _record(out, child) if out is not None and child is not None else {"replay": {}, "answers": {}}
        short = unread or next((c.not_covered for c in clients.values() if getattr(c, "not_covered", None)), None) or next(
            (s["not_covered"] for s in (child.systems if child is not None else []) if s.get("not_covered")), None)
        record = {"tool": entry["tool"], "system": name, "call": n, **output,
                  "held_in_trial": held, "granted": grant, "state": str(state),
                  "model_calls": spent, "model_call_cap": doc["hurm"]["runtime"]["limits"].get("model_calls_per_run"),
                  "calls": [{"agent": c["agent"], "step": c["step"], "client": c["client"],
                             "model": getattr(clients.get(c["client"].rsplit("/", 1)[-1]), "model", None)} for c in calls],
                  "cost_usd": cost, "cost_usd_in_all": round(usd, 6), "project_sha256": hashlib.sha256(project.read_bytes()).hexdigest(),
                  "replay": rec["replay"], "replay_answers": rec["answers"],
                  "outcomes": outcomes({"systems": child.systems if child is not None else []}), **({"not_covered": short} if short else {})}
        got = {"system": name, **output, "files": _artifacts(doc, work) if ok else {},
               "model_calls": len(calls), "stamp": {"project_sha256": record["project_sha256"], "call": n}}
        with self.lock:
            self.system_results[key] = got
        return self.returned(entry, record, got, o["status"] + (f" ({o['error_class']})" if not ok else "")
                             + f"; {len(calls)} model call(s)" + (f"; acts carried out: {', '.join(acts)}" if acts else ""))

    def returned(self, entry, record, got, said):
        """A call's end, run or answered from an earlier one: its record, its line in the tool log,
        the files code carries, and what the calling model sees."""
        with self.lock:
            self.systems.append(record)
        line = {"call": record["call"], **({"answered_from": record["answered_from"]} if "answered_from" in record else {}),
                **_output(got), "files": got.get("files") or {}}
        with open(Path(self.vars["workdir"]) / "tool-log.jsonl", "a") as f:
            f.write(json.dumps({"tool": f"system:{record['system']}", "result": line},
                               sort_keys=True, ensure_ascii=False) + "\n")
        self.sys.emit(f"[U] system:{record['system']} call {record['call']}: {said}")
        self.carry(entry["tool"], got)
        return _shown(got)

    # ------------------------------------------------------------------ Runtime's tool calls

    def tool(self, step, extra, ctx=None):
        """A tool step: Runtime's call through its interface, or, when one agent runs the whole
        flow (`ctx`), that agent's own call through its interface."""
        tool = self.tools[step["tool"]]
        ep = tool["entrypoint"]
        if ep["kind"] != "python" and not (ep["kind"] == "builtin" and (ep["ref"] or "").startswith("human:")):
            raise ProjectError(f"flow {step['id']}: only python tools and judgment points run inside a flow")
        names = {}                         # as_of and known_at, read once for the whole call

        def name(key):
            if key not in names:
                names[key] = self.variable("as_of") if key == "as_of" else self.clock().isoformat()
            return names[key]

        args = {}
        optional = {p["name"] for p in tool["parameters"] if not p["required"]}
        for key, ref in step["args"].items():
            if isinstance(ref, str) and ref.startswith("$var.") and key in optional and ref[5:] not in self.vars:
                continue                   # a run variable not given leaves an optional parameter at its default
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
        iface, run_id = (ctx.iface, ctx.run_id) if ctx is not None else (self.sys.runtime_iface, self.run_id)
        try:
            self.tool_results[step["id"]] = iface.call(run_id, step["tool"], **args)
        except Exception as exc:  # noqa: BLE001
            if step["on_error"] != "log_and_continue" and getattr(exc, "raised_by_tool", False):
                # a tool that breaks while it runs stops the run, which ends with an Output; an act
                # that broke is named apart, as it may have partly happened
                short, why = step["tool"].rsplit(".", 1)[-1], f"{type(exc).__name__}: {str(exc)[:300]}"
                if tool["mode"] == "act":
                    self.acts_failed.append(short)
                if self.vars.get("workdir"):
                    with open(Path(self.vars["workdir"]) / "tool-log.jsonl", "a") as f:
                        f.write(json.dumps({"tool": short, "result": {"raised": why}}, ensure_ascii=False) + "\n")
                stop = ProjectError(f"tool {short} raised {why}")
                stop.stops_the_run = True
                raise stop from exc
            if step["on_error"] != "log_and_continue":
                raise
            self.events.append({"step": step["id"], "tool": step["tool"],
                                "error": type(exc).__name__, "message": str(exc)[:300]})
            return
        if step["store"] is not None:
            self.run[step["store"][4:]] = self.tool_results[step["id"]]


KEEP_DELIVERED = 30          # delivered runs kept for a later correction (STATE/evolution/runs/), unless
                             # the project file's Memory has the constant delivered-runs.keep


def keep_delivered(doc) -> int:
    """How many delivered runs the system keeps for a later correction: the project file's Memory
    constant delivered-runs.keep, else KEEP_DELIVERED."""
    for s in ((doc or {}).get("hurm") or {}).get("memory", {}).get("sources") or []:
        if s.get("id") == "delivered-runs.keep" and isinstance(s["locator"].get("default"), int):
            return s["locator"]["default"]
    return KEEP_DELIVERED


def _artifacts(doc, work) -> dict:
    """The files a run's workers wrote (the Memory sources artifact and artifact.*), as the run left them."""
    out = {}
    for s in ((doc or {}).get("hurm") or {}).get("memory", {}).get("sources") or []:
        ref = (s.get("locator") or {}).get("ref") or ""
        if ref.startswith("$workdir/") and (s["id"] == "artifact" or s["id"].startswith("artifact.")):
            path = Path(work) / ref[len("$workdir/"):]
            if path.is_file():
                out[ref[len("$workdir/"):]] = path.read_text(errors="replace")
    return out


def _record(out: dict, flow) -> dict:
    """What a live run leaves for Evolution: every model reply it got, the model each client ran on,
    the owner's answers at each judgment point in order, its variables, the files its restore
    recorded that are still as they were (the run's inputs and protected files), each state file as
    the run started it (the copy restore kept), and the files its workers wrote."""
    replay = {}
    for call in out["calls"]:                   # its own clients: the id is the last part of the name
        if "reply" in call:
            replay.setdefault(call["client"].rsplit("/", 1)[-1], {}).setdefault(
                f"{call['agent']}.{call['step']}", []).append(call["reply"])
    files = {}
    work = flow.vars.get("workdir")
    log = Path(work) / "tool-log.jsonl" if work else None
    if log is not None and log.is_file():
        for line in log.read_text().splitlines():
            entry = json.loads(line)
            if entry["tool"] == "restore":
                from .engine.boundary import RUN_START
                for name, sha in (entry["result"].get("files") or {}).items():
                    path = Path(work) / name
                    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
                        files[name] = path.read_text(errors="replace")
                # each state file as the run started it (restore kept a copy), not as the run left it
                for name, sha in (entry["result"].get("state") or {}).items():
                    path = Path(work) / RUN_START / name
                    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
                        files[name] = path.read_text(errors="replace")
                break
    answers = {}
    for h in out.get("human") or []:
        if h.get("answer") is not None:
            answers.setdefault(h["point"], []).append(h["answer"])
        elif h.get("on_timeout") == "apply_rule":           # the point's rule answered, as it would again
            rule = next((g.get("rule") for g in flow.doc["hurm"]["human"]["gates"] if g["id"] == h["point"]), None)
            answers.setdefault(h["point"], []).append({"choice": "rule", "rule": rule, "timed_out": True})
    if not out.get("human"):                    # a built system: each judgment point's answer is in its payload
        gates = {re.sub(r"[^A-Za-z0-9]+", "_", g["id"]).strip("_").lower(): g["id"]
                 for g in ((getattr(flow, "doc", None) or {}).get("hurm") or {}).get("human", {}).get("gates") or []}
        for key, answer in (out.get("payload") or {}).items():
            if key.startswith("point_") and isinstance(answer, dict) and answer:
                answers.setdefault(gates.get(key[len("point_"):], key[len("point_"):]), []).append(answer)
    for s in out.get("systems") or []:     # each called system's, with every level below it, under system:NAME
        _merge(replay, {f"system:{s['system']}/{c}": t for c, t in (s.get("replay") or {}).items()})
        _merge(answers, {f"system:{s['system']}": s.get("replay_answers") or {}})
    rounds = (out.get("lifecycle") or {}).get("rounds") or []
    back = [r for r in rounds if r.get("route") == "revise"]
    return {"accepted": accepted_out(out), "rounds": len(rounds),
            "sent_back_by": sorted({"owner" if r.get("by_human") else "itself" for r in back}),
            "models": {n: getattr(c, "model", None) for n, c in flow.clients.items()},
            "answers": answers,
            "verdict": (out.get("payload") or {}).get("verdict"), "lifecycle": out.get("lifecycle"),
            "variables": {k: v for k, v in flow.vars.items() if k != "workdir"},
            "files": files, "outputs": _artifacts(getattr(flow, "doc", None), work) if work else {},
            "payload": {k: v for k, v in (out.get("payload") or {}).items() if k != "verdict"},
            "replay": replay, "outcomes": outcomes(out),
            **({"systems": [{k: v for k, v in s.items() if k not in ("replay", "replay_answers", "outcomes")}
                            for s in out["systems"]]} if out.get("systems") else {})}


def outcomes(out) -> dict:
    """Each called system's call outcomes in order, at every level, under its path ("system:A",
    "system:A/system:B"): status, error_class and reason. A replay is compared on them with the
    live run's record (the Evolver's `same_path`)."""
    got = {}
    for s in out.get("systems") or []:
        _merge(got, {f"system:{s['system']}": [{k: s.get(k) for k in ("status", "error_class", "reason")}]})
        _merge(got, {f"system:{s['system']}/{p}": v for p, v in (s.get("outcomes") or {}).items()})
    return got


def _merge(into: dict, add: dict):
    """ADD merged into INTO, level by level: a table into a table, replies after replies."""
    for k, v in add.items():
        if isinstance(v, dict):
            _merge(into.setdefault(k, {}), v)
        else:
            into.setdefault(k, []).extend(v)


def accepted_out(out):
    from .execjson import accepted
    return accepted(out)


def _write(folder: Path, record: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    numbers = [int(p.stem) for p in folder.glob("*.json") if p.stem.isdigit()]
    target = folder / f"{max(numbers, default=0) + 1:03d}.json"
    target.write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str) + "\n")
    return target


def candidate(out: dict, flow, state_dir: Path):
    """Evolution's input: a live run that was sent back is kept as a candidate replay case, in
    STATE/evolution/candidates/: one that was not accepted, or one accepted after a round was sent
    back (by the owner at a judgment point, or by the system's own checks: `sent_back_by`). It
    holds what `_record` keeps. Replayed, it reproduces the run offline; a change is adopted only
    if the replay set, with this case added, stays green and the owner approves.

    A live run accepted with no round sent back is delivered: its record is kept in
    STATE/evolution/runs/ (the last `keep_delivered(doc)` of them), so the owner can still correct it
    later (`python -m satec correct`); a corrected run becomes a candidate then. Replay runs keep
    nothing."""
    from .execjson import ReplayClient
    live = [c for c in flow.clients.values() if not isinstance(c, ReplayClient)]
    if not live or not out.get("calls"):
        return None
    rec = _record(out, flow)
    if rec["accepted"] and not rec["sent_back_by"]:
        folder = state_dir / "evolution" / "runs"
        target = _write(folder, {"why": "a delivered run", "corrected": None, **rec})
        kept = sorted((p for p in folder.glob("*.json") if p.stem.isdigit()), key=lambda p: int(p.stem))
        for old in kept[:-keep_delivered(getattr(flow, "doc", None))]:
            old.unlink()
        flow.sys.emit(f"[E] delivered: kept for a later correction, {target}")
        return None
    target = _write(state_dir / "evolution" / "candidates", {
        "why": "a live run that was not accepted" if not rec["accepted"] else
               f"a live run accepted after {sum(r.get('route') == 'revise' for r in (rec['lifecycle'] or {}).get('rounds') or [])} "
               f"of its {rec['rounds']} rounds were sent back", **rec})
    flow.sys.emit(f"[E] {'sent back' if rec['accepted'] else 'not accepted'}: kept as a candidate replay case, {target}")
    return target


def run(doc, *, clients=None, data=None, variables=None, repo=None, clock=None, enable=(),
        tool_args=None, execute=False, state_dir=None, emit=None, keep=None, answers=None, never_wait=False,
        trial=False):
    """Run a JSON project file on the role engine. The result has the keys satec/execjson.py's
    `run` returns. `keep`, a dict, receives the system and the flow for inspection. `never_wait`:
    a judgment point with no answer in ANSWERS takes its on_timeout at once (a trial: nobody answers).
    `trial`: the Evolver's trial run; a judgment point that authorizes an act carries none out (TRIAL_HOLD)."""
    from .project import from_template
    project = from_template(doc, Path(repo or ".") / "project.json")
    scratch = None
    if state_dir is None:
        scratch = state_dir = tempfile.mkdtemp(prefix="satec-flow-")
    try:
        from .engine.hurm.human import FileHuman, HumanFrozen
        emit = emit or (lambda line: None)
        human = FileHuman(doc["hurm"]["human"]["authorities"], Path(state_dir) / "human",
                          doc["hurm"]["human"]["gates"], answers, emit, never_wait=never_wait)
        system = FileSystem(project, state_dir, human=human, emit=emit)
        flow = Flow(system, clients, data, variables, repo, clock, execute)
        flow.answers, flow.never_wait, flow.trial = answers, never_wait, trial
        flow.task = assigned(doc, system.contact.new_task_id(), variables)
        if keep is not None:
            keep.update(system=system, flow=flow)
        try:
            out = asyncio.run(flow.go(enable, tool_args))
        except (ProjectError, HumanFrozen, HardCapReached) as exc:
            # a stop during the run ends, as at every level, with an Output: what was spent and why
            if getattr(flow, "started", None) is None or not (isinstance(exc, (HumanFrozen, HardCapReached))
                                                               or getattr(exc, "stops_the_run", False)):
                raise
            flow.stopped = f"{type(exc).__name__}: {str(exc)[:300]}"
            return flow.result()
        if scratch is None:
            candidate(out, flow, Path(state_dir))
        return out
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)
