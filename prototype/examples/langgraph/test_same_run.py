"""The LangGraph example: the same project file, the same run.

    pip install langgraph pytest
    python -m pytest prototype/examples/langgraph

Not part of the prototype's own tests. Every built example's own regression set is run twice,
once by the engine's executor and once with LangGraph deciding which step runs next; the two give
the same row for every case, and LangGraph did walk the steps.
"""
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("langgraph")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                      # prototype/
sys.path[:0] = [str(HERE), str(ROOT)]

import satec_langgraph as lg  # noqa: E402
from satec import build, core, flow  # noqa: E402

BUILT = sorted(p.name for p in (ROOT / "examples" / "built").iterdir() if (p / "regression" / "cases.json").is_file())


@pytest.fixture
def langgraph():
    """The adapter, with the executor that was in place put back afterwards."""
    was = lg.installed()
    yield lg
    (lg.install if was else lg.uninstall)()


@pytest.mark.parametrize("name", BUILT)
def test_every_regression_case_ends_the_same_on_both_executors(name, langgraph):
    langgraph.uninstall()
    own = build.regress(ROOT / "examples" / "built" / name)
    langgraph.install()
    before = dict(langgraph.STATS)
    theirs = build.regress(ROOT / "examples" / "built" / name)
    assert [tuple(r) for r in theirs] == [tuple(r) for r in own]
    assert all(r[1] for r in theirs), [r for r in theirs if not r[1]]
    assert langgraph.STATS["nodes"] > before["nodes"], "LangGraph ran no node: the executor was not swapped in"


def test_install_swaps_three_functions_and_uninstall_puts_them_back(langgraph):
    langgraph.uninstall()
    own = (flow.Flow.go, flow.Flow.plan, core.Agent.task_loop)
    assert lg.go not in own and lg.plan not in own and lg.task_loop not in own
    langgraph.install()
    assert langgraph.installed()
    assert (flow.Flow.go, flow.Flow.plan, core.Agent.task_loop) == (lg.go, lg.plan, lg.task_loop)
    langgraph.install()                       # a second install changes nothing
    langgraph.uninstall()
    assert not langgraph.installed()
    assert (flow.Flow.go, flow.Flow.plan, core.Agent.task_loop) == own


def test_the_graph_is_drawn_from_the_file():
    doc = json.loads((ROOT / "examples" / "built" / "refund-desk" / "project.json").read_text())
    text = lg.mermaid(doc)
    for step in doc["flow"]:
        assert step["id"] in text
    jumps = [s for s in doc["flow"] if s["op"] in ("branch", "repeat")]
    assert jumps and all(s["args"]["to"] in text or s["args"]["to"] == "end" for s in jumps)
