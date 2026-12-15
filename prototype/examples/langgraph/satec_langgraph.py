"""An example: SATE.C run by LangGraph. The same project file, a second executor.

This file is an example and is not part of the engine. Nothing in `satec` imports it, the
prototype's tests and CI do not run it, and the engine's own executor stays the one that every
result in this repository was produced with.

    python -m satec_langgraph run BUILT/project.json --repo BUILT --live --state STATE --var workdir=WORK
    python -m satec_langgraph regress BUILT        # any `satec` command, with LangGraph doing the walking

What moves to LangGraph, and nothing else:

  - the walk over a project file's `flow` (satec/flow.py `Flow.go` and `Flow.plan`): one LangGraph
    node per step, an edge to the step that follows, a conditional edge for each `branch` and
    `repeat`;
  - each agent's Act <-> Eval loop (satec/core.py `Agent.task_loop`): two nodes and the edge back.

What stays where it was: every node's body is the engine's own code for that step. The interface
and its whitelist, write scopes, the budget lines, evidence, the judgment points, the record a
run leaves: none of it is rewritten here, and none of it is LangGraph's. LangGraph decides which
node runs next and keeps a checkpoint after each one; SATE.C decides what a node may do.

`install()` swaps the three functions in, in this process only; `uninstall()` puts the engine's
own back. Needs `pip install langgraph` (written against 1.3, checked against engine commit
0690e98).
"""

from __future__ import annotations

import json
import os
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from satec import core, flow as flow_mod
from satec.records import Candidate, Hibernated, SatecError, UnhandledError, Verdict

STATS = {"graphs": 0, "nodes": 0, "checkpoints": 0}     # since install(): what LangGraph ran
_ORIGINAL = {}


class Cursor(TypedDict, total=False):
    at: str            # the node that runs next; END when the walk is over
    hops: int          # nodes run so far in this walk


def _trace(kind: str, name: str, nodes: int, checkpoints: int):
    STATS["graphs"] += 1
    STATS["nodes"] += nodes
    STATS["checkpoints"] += checkpoints
    path = os.environ.get("SATEC_LANGGRAPH_TRACE")
    if path:
        with open(path, "a") as f:
            f.write(json.dumps({"graph": kind, "of": name, "nodes_run": nodes, "checkpoints": checkpoints}) + "\n")


def compile_steps(steps: list, do, is_async: bool):
    """STEPS (a project file's flow) as a compiled LangGraph graph. `do(step)` runs one step with
    the engine's own code and returns where the flow goes: None for the step that follows, a step
    id for a jump, "end". The edges are drawn from the file: every step has an edge to the next
    one, and a `branch` or `repeat` also has one to its `to`."""
    ids = [s["id"] for s in steps]
    following = {sid: (ids[i + 1] if i + 1 < len(ids) else END) for i, sid in enumerate(ids)}
    graph = StateGraph(Cursor)

    def landing(step, target):
        return following[step["id"]] if target is None else END if target == "end" else target

    def make(step):
        if is_async:
            async def node(state: Cursor):
                return {"at": landing(step, await do(step)), "hops": state.get("hops", 0) + 1}
        else:
            def node(state: Cursor):
                return {"at": landing(step, do(step)), "hops": state.get("hops", 0) + 1}
        return node

    for step in steps:
        graph.add_node(step["id"], make(step))
    graph.add_edge(START, ids[0])
    for step in steps:
        targets = {following[step["id"]]}
        if step["op"] in ("branch", "repeat"):
            to = step["args"]["to"]
            targets.add(END if to == "end" else to)
        graph.add_conditional_edges(step["id"], lambda state: state["at"], {t: t for t in targets})
    return graph.compile(checkpointer=InMemorySaver())


def _config(thread: str, steps: int, rounds: int) -> dict:
    return {"configurable": {"thread_id": thread}, "recursion_limit": steps * (rounds + 2) + 25}


# ------------------------------------------------------------------ the flow of a system


async def go(self, enable=(), tool_args=None):
    """`Flow.go`, with LangGraph walking the steps."""
    import time
    steps = self.doc["flow"]
    self.run_id = self.sys.runtime.new_run_id("runtime")
    self.deadline = time.monotonic() + self.deadline_s if self.deadline_s is not None else None
    self.enable, self.tool_args = enable, tool_args or {}
    if self.single:                       # one agent: the flow is its Act (see `plan` below)
        for step in steps:
            if step["op"] == "assign_models":
                self.assign(step)
        aid = self.doc["agents"][0]["id"]
        import asyncio
        await asyncio.to_thread(self.dispatch, aid, {"plan": True, "step": None, "keyed": False},
                                "the whole flow, as its Act")
        return self.result()

    async def do(step):
        if step["optional"] and step["id"] not in enable:
            self.events.append({"step": step["id"], "skipped": "optional step not enabled"})
        elif step["op"] == "assign_models":
            self.assign(step)
        elif step["op"] == "agent_step":
            await self.agent_step(step)
        elif step["op"] == "tool":
            self.tool(step, (tool_args or {}).get(step["id"]))
        elif step["op"] == "repeat" and self.repeat(step):
            return step["args"]["to"]
        elif step["op"] == "branch" and self.value(step["args"]["when"]) == step["args"]["equals"]:
            self.events.append({"step": step["id"], "branch": step["args"]["to"]})
            return step["args"]["to"]
        return None

    app = compile_steps(steps, do, is_async=True)
    config = _config(self.run_id, len(steps), int(self.doc["lifecycle"]["revise_max"]))
    try:
        end = await app.ainvoke({"at": steps[0]["id"], "hops": 0}, config)
    finally:
        _trace("flow", self.doc.get("name", ""), *(_counts(app, config)))
    del end
    return self.result()


def plan(self, ctx) -> dict:
    """`Flow.plan` (one agent whose Act is the whole flow), with LangGraph walking the steps."""
    import asyncio
    from satec.execjson import ProjectError
    steps = self.doc["flow"]
    agent = self.entry(ctx.agent.id)
    if self.bound(agent)["name"] != ctx.record.model["name"]:
        raise ProjectError(f"{agent['id']}: the clients changed after Create (I-4)")
    self.run["feedback"] = [{"criterion": f["criterion"], "why": f["why"]} for f in ctx.feedback]
    self.run["attempt"] = ctx.attempt

    def do(step):
        if step["op"] == "assign_models":
            return None
        if step["optional"] and step["id"] not in self.enable:
            self.events.append({"step": step["id"], "skipped": "optional step not enabled"})
        elif step["op"] == "agent_step":
            asyncio.run(self.model_step(step, agent, agent["steps"][step["step"]], False, ctx))
        elif step["op"] == "tool":
            self.tool(step, self.tool_args.get(step["id"]), ctx)
        elif step["op"] == "branch" and self.value(step["args"]["when"]) == step["args"]["equals"]:
            self.events.append({"step": step["id"], "branch": step["args"]["to"]})
            return step["args"]["to"]
        return None

    app = compile_steps(steps, do, is_async=False)
    config = _config(f"{ctx.run_id}:plan:{ctx.attempt}", len(steps), 0)
    try:
        app.invoke({"at": steps[0]["id"], "hops": 0}, config)
    finally:
        _trace("plan", self.doc.get("name", ""), *(_counts(app, config)))
    return {"step": "plan", "writes": None, "keyed": False, "value": dict(self.run)}


def _counts(app, config) -> tuple:
    try:
        state = app.get_state(config)
        return int(state.values.get("hops", 0)), sum(1 for _ in app.get_state_history(config))
    except Exception:                      # a walk that never started leaves nothing to count
        return 0, 0


# ------------------------------------------------------------------ one agent's Act <-> Eval


class Round(TypedDict, total=False):
    route: str         # what Eval decided for this attempt: again, done
    hops: int


def task_loop(self, ctx):
    """`Agent.task_loop`: the same stages, stop rules and budgets, with LangGraph deciding that
    Eval follows Act and that a `revise` goes back to Act."""
    p = self.sys.project
    limits = ((self.binding.get("hurm") or {}).get("runtime") or {}).get("limits") or {}
    revise_max = min(int(p.lifecycle.get("revise_max", 3)), int(limits.get("revise_max", 10**6)))
    held = {"cand": None, "verdict": None}

    def act(state: Round):
        ctx.attempt += 1
        self.sys.runtime.charge_attempt(f"{self.id} attempt {ctx.attempt}")
        ctx.scratch["stage"] = "act"
        cand = held["cand"] = self.guard("act", lambda: self.method("act", ctx)(ctx), ctx)
        if cand.kind == "blocker":
            held["verdict"] = Verdict("stop", [], reason="Act returned blockers: " + "; ".join(cand.blockers))
            self.emit("T", held["verdict"].reason)
            return {"route": "done", "hops": state.get("hops", 0) + 1}
        return {"route": "eval", "hops": state.get("hops", 0) + 1}

    def evaluate(state: Round):
        cand = held["cand"]
        ctx.scratch["stage"] = "eval"
        verdict = held["verdict"] = self.guard("eval", lambda: self.method("eval", ctx)(ctx, cand), ctx)
        ctx.history.append((cand, verdict))
        route = "done"
        if verdict.route == "revise":
            # The stop rules are SATE.C's (core.py): the agent's own failures spend revise_max, a
            # round a human sent back does not, and a narrowed plan ends the revising.
            own = sum(1 for _, v in ctx.history if v.route == "revise" and not v.by_human)
            if not verdict.by_human and own >= revise_max:
                verdict.route, verdict.reason = "stop", f"revise budget ({revise_max}) spent"
                self.emit("T", f"stop: {verdict.reason}")
            elif self.sys.runtime.budget.narrowed:
                verdict.route = "stop"
                verdict.reason = ("plan narrowed at the " + ", ".join(sorted(self.sys.runtime.budget.narrowed))
                                  + " warning line: no further revision")
                self.emit("T", f"stop: {verdict.reason}")
            else:
                ctx.feedback = verdict.feedback
                self.emit("T", f"revise -> Act (attempt {ctx.attempt + 1}): "
                               + "; ".join(f["criterion"] + " " + f["why"] for f in verdict.feedback))
                route = "again"
        return {"route": route, "hops": state.get("hops", 0) + 1}

    graph = StateGraph(Round)
    graph.add_node("act", act)
    graph.add_node("eval", evaluate)
    graph.add_edge(START, "act")
    graph.add_conditional_edges("act", lambda s: s["route"], {"eval": "eval", "done": END})
    graph.add_conditional_edges("eval", lambda s: s["route"], {"again": "act", "done": END})
    app = graph.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": f"{ctx.run_id}:{ctx.assignment.task_id}"},
              "recursion_limit": 100000}
    try:
        try:
            app.invoke({"hops": 0}, config)
        finally:
            _trace("lifecycle", self.id, *(_counts(app, config)))
    except core.STOPS as e:
        cand, verdict = held["cand"], held["verdict"]
        self.emit("T", f"stop: {e}")
        if isinstance(e, Hibernated):
            keep = {k: v for k, v in ctx.scratch.items() if k in ("last_task",)}
            ctx.scratch["hibernate"] = {
                "run": ctx.run_id, "task": ctx.assignment.task_id, "goal": ctx.assignment.goal,
                "stage": ctx.scratch.get("stage", "act"), "attempt": ctx.attempt - 1,
                "feedback": ctx.feedback, "scratch": keep}
        return cand, Verdict("stop", verdict.checks if verdict else [], reason=str(e)), e
    except SatecError as e:
        self.emit("T", f"stop: {type(e).__name__}: {e}")
        return Candidate(None, "blocker", [str(e)]), Verdict("stop", [], reason=str(e)), e
    except Exception as e:      # not anticipated by any rule: the run still ends in an Output
        err = UnhandledError(f"{type(e).__name__}: {e}")
        self.emit("T", f"stop: unhandled {err}")
        return Candidate(None, "blocker", [str(err)]), Verdict("stop", [], reason=str(err)), err
    return held["cand"], held["verdict"], None


# ------------------------------------------------------------------ in and out


def install():
    """LangGraph walks from here on, in this process."""
    if _ORIGINAL:
        return
    _ORIGINAL.update(go=flow_mod.Flow.go, plan=flow_mod.Flow.plan, task_loop=core.Agent.task_loop)
    flow_mod.Flow.go, flow_mod.Flow.plan, core.Agent.task_loop = go, plan, task_loop


def installed() -> bool:
    return bool(_ORIGINAL)


def uninstall():
    if _ORIGINAL:
        flow_mod.Flow.go, flow_mod.Flow.plan = _ORIGINAL["go"], _ORIGINAL["plan"]
        core.Agent.task_loop = _ORIGINAL["task_loop"]
        _ORIGINAL.clear()


def mermaid(doc: dict) -> str:
    """The graph LangGraph draws from a project file's flow, as Mermaid text. Nothing is run."""
    app = compile_steps(doc["flow"], lambda step: None, is_async=False)
    return app.get_graph().draw_mermaid()


def main(argv=None) -> int:
    import sys
    from satec.__main__ import main as satec_main
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["graph"]:
        print(mermaid(json.loads(open(argv[1]).read())))
        return 0
    install()
    return satec_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
