"""Two flow features of a JSON project file: a fan-out (an agent_step in parallel mode) and a branch.

A fan-out runs several agents' model calls at the same time and keeps each reply under its
agent's id; interactions.fan_out_max bounds it. A branch skips ahead to a later step when a stored
value equals what the file says, and can only go forward.
"""
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path

import pytest

from satec import execjson

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import project_file as pf  # noqa: E402


def agent(aid, step="say"):
    return pf.item("agents", id=aid, role="worker", pool=1, in_extract=True,
                   runtime={"kind": "model_call", "argv": [], "variables": [], "timeout_s": None,
                            "permission_mode": None},
                   model={"policy": "fallback_chain_first_valid_reply", "prefer": [f"m-{aid}"], "entrypoint": None},
                   steps={step: pf.item("agents.steps", prompt="say", inputs={},
                                        response={"format": "text", "strip_code_fence": False},
                                        writes="run.out", on_error={"store": "", "record": None})},
                   memory={"read": [], "write": ["run.out"]})


def project(flow, agents, fan_out_max=None):
    doc = json.loads((ROOT / "prototype/examples/built/dupcharge/project.json").read_text())
    doc["name"] = "flow-ops"
    doc["hurm"]["tooluse"]["whitelist"] = []
    doc["hurm"]["runtime"]["limits"] = {}
    doc["prompts"] = {"syntax": "python-format",
                      "texts": {"say": {"text": "say something", "file": None,
                                        "sha256": hashlib.sha256(b"say something").hexdigest(), "in_extract": True}}}
    doc["agents"] = agents
    doc["hurm"]["memory"]["sources"] = [pf.item("hurm.memory.sources", id="run.out", form="workspace",
                                                locator={"kind": "run", "ref": None, "env": None, "default": None},
                                                write="direct", readers=[], writers=[a["id"] for a in agents])]
    doc["flow"] = [pf.item("flow", optional=False, on_error="raise", **s) for s in flow]
    doc["lifecycle"] = {"revise_max": 2, "improve_n": None}
    doc["interactions"] = {"assembly": "manager-led", "fan_out_max": fan_out_max, "wait_max_s": None,
                           "failed_assignment": "report"}
    doc["output"]["payload"] = {"out": "$run.out"}
    assert pf.conforms(pf.template(), doc) == []
    return doc


class Slow:
    """Answers after a pause and records when it was busy."""

    def __init__(self, name, reply, spans):
        self.name, self.model, self.reply, self.spans = name, "slow", reply, spans

    async def generate(self, prompt, system=None, temperature=None):
        start = time.monotonic()
        await asyncio.sleep(0.2)
        self.spans.append((self.name, start, time.monotonic()))
        return self.reply

    def get_stats(self):
        return {}


def fan(mode):
    return {"id": "fan", "op": "agent_step", "agents": ["a", "b", "c"], "step": "say", "mode": mode}


def test_a_parallel_step_runs_the_calls_at_once_and_keeps_each_reply_under_its_agent():
    doc = project([fan("parallel")], [agent("a"), agent("b"), agent("c")])
    spans = []
    clients = {f"m-{x}": Slow(f"m-{x}", f"from {x}", spans) for x in "abc"}
    started = time.monotonic()
    out = execjson.run(doc, clients=clients)
    assert time.monotonic() - started < 0.5, "three 0.2 s calls one after another take 0.6 s"
    assert out["payload"]["out"] == {"a": "from a", "b": "from b", "c": "from c"}
    assert [c["agent"] for c in out["calls"]] == ["a", "b", "c"]


def test_a_sequential_step_still_runs_one_call_after_another():
    doc = project([fan("sequential")], [agent("a"), agent("b"), agent("c")])
    spans = []
    clients = {f"m-{x}": Slow(f"m-{x}", x, spans) for x in "abc"}
    execjson.run(doc, clients=clients)
    assert all(spans[i][2] <= spans[i + 1][1] for i in range(2))


def test_a_fan_out_wider_than_fan_out_max_is_refused():
    doc = project([fan("parallel")], [agent("a"), agent("b"), agent("c")], fan_out_max=2)
    assert any("fan_out_max" in p for p in execjson.check(doc))


def test_the_call_cap_holds_inside_a_fan_out():
    doc = project([fan("parallel")], [agent("a"), agent("b"), agent("c")])
    doc["hurm"]["runtime"]["limits"] = {"model_calls_per_run": 2}
    clients = {f"m-{x}": execjson.ReplayClient(f"m-{x}", {f"{x}.say": x}) for x in "abc"}
    out = execjson.run(doc, clients=clients)
    assert out["output"]["error_class"] == "run.stopped" and "model call limit reached: 2" in out["output"]["reason"]
    assert len(out["calls"]) == 2


def branch_flow():
    return [{"id": "first", "op": "agent_step", "agents": ["a"], "step": "say", "mode": "sequential"},
            {"id": "skip", "op": "branch", "args": {"when": "$run.out", "equals": "done", "to": "last"}},
            {"id": "middle", "op": "agent_step", "agents": ["b"], "step": "say", "mode": "sequential"},
            {"id": "last", "op": "agent_step", "agents": ["c"], "step": "say", "mode": "sequential"}]


@pytest.mark.parametrize("first, ran", [("done", ["a", "c"]), ("not yet", ["a", "b", "c"])])
def test_a_branch_skips_ahead_only_when_the_value_matches(first, ran):
    doc = project(branch_flow(), [agent("a"), agent("b"), agent("c")])
    clients = {f"m-{x}": execjson.ReplayClient(f"m-{x}", {f"{x}.say": first if x == "a" else x}) for x in "abc"}
    out = execjson.run(doc, clients=clients)
    assert [c["agent"] for c in out["calls"]] == ran


def test_a_branch_back_to_an_earlier_step_is_refused():
    flow = branch_flow()
    flow[1]["args"]["to"] = "first"
    doc = project(flow, [agent("a"), agent("b"), agent("c")])
    assert any("not a later step" in p for p in execjson.check(doc))
