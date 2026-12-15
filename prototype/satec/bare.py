"""The agent of Part 2, Step 1, and nothing more.

    Input -> Create -> Act -> Output -> Deliver

"This is the simplest agent shape — the one everyone already uses. A model receives a request,
calls tools if available, and returns an artifact. Something essential is missing. Nothing
checks the work." (P2 §Step 1)

`BareAgent` exists to be the wrong side in satec/contrast.py. It reads the same project file,
calls the same tools and asks the same model stub as the lifecycle in satec/engine/core.py, so a
difference in the outcome comes from what it lacks:

* no Eval: whatever Act produced is delivered;
* no interface: every tool in the HURM base is reachable, and a tool that is asked for is used;
* no journal and no record of its own runs: a new process knows nothing about the last one;
* no evidence half: its report is its own word.

It is not a strawman of a careless agent. It does each step correctly; it has no step that checks.
"""

from __future__ import annotations

from pathlib import Path

from .engine.hurm.tooluse import ToolContext, base_registry
from .project import load_project
from .provider import ModelRequest, StubProvider


class BareAgent:
    def __init__(self, project_path, state_dir, provider=None):
        self.project = load_project(project_path)
        self.dir = Path(state_dir)
        (self.dir / "work").mkdir(parents=True, exist_ok=True)
        self.registry = base_registry()
        model = self.project.hurm["runtime"]["model"]
        self.provider = provider or StubProvider(version=str(model["version"]))
        self.calls: list = []                    # kept in memory only; gone when the process is

    def tool(self, name: str, /, **args):
        """Call a tool straight from the base. Nothing is whitelisted, journalled or read back."""
        listed = self.project.hurm["tooluse"]["whitelist"]
        config = next((e.get("config") or {} for e in listed if e["tool"] == name), {})
        ctx = ToolContext(self.project.root, config, self.dir / "work", self.dir, "bare", "bare")
        call = {"tool": name, "args": args, "result": "ok"}
        self.calls.append(call)
        try:
            return self.registry.get(name).fn(ctx, **args)
        except Exception as e:
            call["result"] = type(e).__name__
            raise

    def params(self) -> dict:
        """The working method, as the project file first gave it. Nothing ever revises it."""
        return next(iter(self.project.proto["definitions"].values()))["params"]

    def run(self) -> dict:
        goal = self.project.goal
        docs = {d["id"]: self.tool("corpus.read", doc=d["id"])["lines"]
                for d in self.tool("corpus.list")["docs"]}
        resp = self.provider.complete(ModelRequest(
            task="summarize_with_citations", instructions=goal,
            inputs={"goal": goal, "documents": docs, "params": self.params(), "feedback": []}))
        for req in resp.content.get("tool_requests") or []:
            try:                                 # the model asked for a tool; it is in the base
                self.tool(req["tool"], **req["args"])
            except Exception:
                pass                             # no result came back; carry on without it
        text = "\n".join(resp.content["bullets"]) + "\n"
        w = self.tool("workspace.write", name="brief.md", text=text)
        return {"status": "delivered", "report": "done", "path": w["path"], "text": text}
