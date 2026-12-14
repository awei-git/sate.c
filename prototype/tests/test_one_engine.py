"""One engine (docs/architect.md §1): a JSON project file runs on the role engine.

Runtime schedules the file's flow. Each agent step is an assignment to that agent's own
lifecycle, and each tool step is Runtime's call through the interface. The results are the ones
satec/execjson.py gives for the same file and the same replies. The whole test suite also runs
with SATEC_ENGINE=role, which sends every `execjson.run` here.
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

import pytest

from satec import execjson, flow
from satec.records import ReadbackMismatch, ToolBlocked

ROOT = Path(__file__).resolve().parents[1]
BUILT = ROOT / "examples" / "built"
SYSTEMS = sorted(p.name for p in BUILT.iterdir() if (p / "project.json").is_file())
KEYS = ("assignment", "run", "payload", "calls", "commands", "events", "tool_results")


def replay_cases(name):
    table = json.loads((BUILT / name / "regression" / "cases.json").read_text())
    return [c for c in table["cases"] if c["kind"] == "replay"]


def clients_for(out, case):
    replay = execjson.load_replay(out / "regression" / case["replay"])
    return {n: execjson.ReplayClient(n, r) for n, r in replay.items()}


def fresh_modules(doc):
    for t in doc["hurm"]["tooluse"]["whitelist"]:
        sys.modules.pop(t["entrypoint"]["ref"].split(":")[0], None)


def both(out, case, workdir):
    """The same case on both engines, in the same working directory (restore resets it)."""
    doc = execjson.load(out / "project.json")
    got = {}
    for engine, run in (("exec", execjson.Run), ("role", None)):
        fresh_modules(doc)
        clients = clients_for(out, case)
        try:
            if run is not None:
                import asyncio
                res = asyncio.run(run(doc, clients, None, {"workdir": str(workdir)}, out).go())
            else:
                res = flow.run(doc, clients=clients, variables={"workdir": str(workdir)}, repo=out)
            got[engine] = json.loads(json.dumps({k: res[k] for k in KEYS}, default=str))
        except Exception as exc:  # noqa: BLE001 - a stopped run must stop the same way
            got[engine] = {"stopped": type(exc).__name__, "message": str(exc)}
    return got


@pytest.mark.parametrize("name,case", [(n, c["id"]) for n in SYSTEMS for c in replay_cases(n)])
def test_every_built_system_gives_the_same_run_on_the_role_engine(name, case, tmp_path):
    out = (BUILT / name).resolve()
    got = both(out, next(c for c in replay_cases(name) if c["id"] == case), tmp_path / "work")
    assert got["role"] == got["exec"]


def known_good(keep):
    out = (BUILT / "storefront-sale").resolve()
    doc = execjson.load(out / "project.json")
    fresh_modules(doc)
    case = next(c for c in replay_cases("storefront-sale") if c["id"] == "known-good-accepted")
    with tempfile.TemporaryDirectory() as tmp:
        res = flow.run(doc, clients=clients_for(out, case), variables={"workdir": str(Path(tmp) / "w")},
                       repo=out, keep=keep, state_dir=Path(tmp) / "state")
    return doc, res


def test_each_agent_step_is_an_assignment_through_the_agents_lifecycle():
    keep = {}
    doc, res = known_good(keep)
    system, fl = keep["system"], keep["flow"]
    steps = [s for s in doc["flow"] if s["op"] == "agent_step"]
    ran = [(a.to_agent, a.payload["step"]) for a, _ in fl.outputs]
    assert [x for x in ran] == [(c["agent"], c["step"]) for c in res["calls"]]   # one call, one assignment
    assert {a for a, _ in ran} == {aid for s in steps for aid in s["agents"]}
    for a, out in fl.outputs:
        assert out.status == "delivered" and out.evidence.stamped_by == "interface"
        assert out.evidence.eval_result["checks"] == {"STORED": "pass"}     # Eval read the store back
        assert out.evidence.agent == a.to_agent and out.evidence.role == system.agents[a.to_agent].role.name
    receipts = [r for r in system.contact.receipts if r.admission_confirmed]
    assert len(receipts) == len(fl.outputs)
    assert len(system.runtime.model_log) == len(res["calls"])                # every call charged by Runtime


def test_create_pins_the_clients_the_flow_gave_each_agent():
    keep = {}
    doc, res = known_good(keep)
    for a, out in keep["flow"].outputs:
        entry = next(x for x in doc["agents"] if x["id"] == a.to_agent)
        assert out.evidence.bound_model.split("@")[0] == ",".join(entry["model"]["prefer"])


def test_runtimes_tool_calls_go_through_the_interface_and_act_tools_are_read_back():
    keep = {}
    doc, res = known_good(keep)
    log = keep["system"].runtime_iface.log
    called = [c.tool for c in log]
    assert called == [s["tool"] for s in doc["flow"] if s["op"] == "tool" and s["id"] in res["tool_results"]]
    acts = [c for c in log if c.mode == "act"]
    assert {c.tool for c in acts} >= {"storefront-sale.restore", "storefront-sale.apply_patch",
                                      "storefront-sale.publish_sale"}
    assert all(c.status == "ok" and c.readback["matches"] for c in acts)


def edited(change):
    out = (BUILT / "storefront-sale").resolve()
    doc = copy.deepcopy(execjson.load(out / "project.json"))
    change(doc)
    fresh_modules(doc)
    case = next(c for c in replay_cases("storefront-sale") if c["id"] == "known-good-accepted")
    with tempfile.TemporaryDirectory() as tmp:
        return flow.run(doc, clients=clients_for(out, case), variables={"workdir": str(Path(tmp) / "w")}, repo=out)


def test_a_tool_the_file_does_not_give_to_runtime_is_blocked_at_the_call():
    def no_caller(doc):
        next(t for t in doc["hurm"]["tooluse"]["whitelist"] if t["tool"] == "storefront-sale.run_checks")["callers"] = []
    with pytest.raises(ToolBlocked, match="run_checks"):
        edited(no_caller)


def test_an_act_tool_with_no_read_back_is_refused_at_the_call():
    """I-13. The executor ran such a tool; the role engine does not."""
    def no_readback(doc):
        next(t for t in doc["hurm"]["tooluse"]["whitelist"]
             if t["tool"] == "storefront-sale.apply_patch")["readback"] = {"when": "none", "ref": None}
    with pytest.raises(ReadbackMismatch, match="apply_patch"):
        edited(no_readback)


def test_satec_engine_role_sends_execjson_run_to_the_role_engine(monkeypatch):
    seen = []
    monkeypatch.setattr(flow, "run", lambda doc, **kw: seen.append(doc["name"]) or {})
    monkeypatch.setenv("SATEC_ENGINE", "role")
    execjson.run({"name": "x"})
    assert seen == ["x"]
