"""One engine (docs/architect.md §1): a JSON project file runs on the role engine.

Runtime schedules the file's flow. Each agent step is an assignment to that agent's own
lifecycle, and each tool step is Runtime's call through the interface. Before the executor's
interpreter was removed, every replay case of every built system gave the same run on both
engines; what each run must give is in the systems' own regression sets and in the other tests.
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

import pytest

from satec import execjson, flow
from satec.engine.records import ReadbackMismatch, ToolBlocked

ROOT = Path(__file__).resolve().parents[1]
BUILT = ROOT / "examples" / "built"


def replay_cases(name):
    table = json.loads((BUILT / name / "regression" / "cases.json").read_text())
    return [c for c in table["cases"] if c["kind"] == "replay"]


def clients_for(out, case):
    replay = execjson.load_replay(out / "regression" / case["replay"])
    return {n: execjson.ReplayClient(n, r) for n, r in replay.items()}


def fresh_modules(doc):
    for t in doc["hurm"]["tooluse"]["whitelist"]:
        sys.modules.pop(t["entrypoint"]["ref"].split(":")[0], None)


def test_execjson_run_is_the_role_engine(monkeypatch):
    seen = []
    monkeypatch.setattr(flow, "run", lambda doc, **kw: seen.append(doc["name"]) or {})
    execjson.run({"name": "x"})
    assert seen == ["x"]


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
    """I-13. The executor this engine replaced ran such a tool; the role engine refuses it."""
    def no_readback(doc):
        next(t for t in doc["hurm"]["tooluse"]["whitelist"]
             if t["tool"] == "storefront-sale.apply_patch")["readback"] = {"when": "none", "ref": None}
    with pytest.raises(ReadbackMismatch, match="apply_patch"):
        edited(no_readback)


def test_satec_run_takes_a_json_project_file(capsys):
    from satec.__main__ import main
    path = str(BUILT / "storefront-sale" / "project.json")
    assert main(["exec", path, "--plan"]) == 0
    planned = capsys.readouterr().out
    assert main(["run", path, "--plan"]) == 0
    assert capsys.readouterr().out == planned and "access" in planned
