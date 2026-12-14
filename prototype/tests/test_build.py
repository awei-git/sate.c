"""One engineering doc in, a running system out (docs/builder.md).

The builder is checked on the docs in examples/docs/: each builds into the directory committed
under examples/built/, byte for byte, and the build's own replay set passes. Then single edits
to the dupcharge doc check what the builder must not do: decide what the doc leaves open without
saying so, accept checks that cannot tell a broken artifact from a fixed one, or give an agent
more to read than its prompt asks for.

No test here spends tokens. One calls a real model, only with SATEC_LIVE=1, on the model and
under the call cap the built file names.
"""
import json
import os
import sys
from pathlib import Path

import pytest

from satec import build as builder
from satec import execjson

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "prototype/examples/docs"
BUILT = ROOT / "prototype/examples/built"
DUP = (DOCS / "dupcharge.md").read_text()

sys.path.insert(0, str(ROOT / "tools"))
import project_file  # noqa: E402


def files(directory):
    return {str(p.relative_to(directory)): p.read_bytes() for p in sorted(directory.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def build_text(tmp_path, text, name="doc.md"):
    doc = tmp_path / name
    doc.write_text(text)
    return builder.build(doc, tmp_path / "out"), tmp_path / "out"


@pytest.mark.parametrize("doc", sorted(p.stem for p in DOCS.glob("*.md")))
def test_each_doc_builds_into_the_committed_directory(doc, tmp_path):
    report = builder.build(DOCS / f"{doc}.md", tmp_path / doc)
    assert report["built"], report["needs_human"]
    assert files(tmp_path / doc) == files(BUILT / doc), (
        f"examples/built/{doc} is not what the builder writes; rebuild it: "
        f"python -m satec build examples/docs/{doc}.md --out examples/built/{doc}")


@pytest.mark.parametrize("doc", sorted(p.name for p in BUILT.iterdir() if p.is_dir()))
def test_each_built_system_passes_the_template_the_executor_and_its_replay_set(doc):
    proj = json.loads((BUILT / doc / "project.json").read_text())
    assert project_file.conforms(project_file.template(), proj) == []
    assert execjson.check(proj) == []
    rows = builder.regress(BUILT / doc)
    assert rows and all(ok for _, ok, _ in rows), [r for r in rows if not r[1]]


def test_the_built_dupcharge_fixes_the_bug_on_the_known_good_reply(tmp_path):
    out = BUILT / "dupcharge"
    doc = execjson.load(out / "project.json")
    replay = execjson.load_replay(out / "regression/replay/revise-then-known-good.json")
    clients = {n: execjson.ReplayClient(n, r) for n, r in replay.items()}
    saved = list(sys.path)
    builder._front(out)
    res = execjson.run(doc, clients=clients, variables={"workdir": str(tmp_path / "w")}, repo=out)
    sys.modules.pop("dupcharge_built_tools", None)
    sys.path[:] = saved
    assert res["payload"]["rounds"] == 2 and res["payload"]["verdict"]["route"] == "accept"
    assert res["payload"]["checks"] == {"passed": True, "ran": 4, "failed": [], "summary": "4 checks ran, all passed"}
    assert res["payload"]["probe"]["report"] == {"requests": 2, "charges": 1}
    second = [c for c in res["calls"] if c["agent"] == "fixer"][1]["prompt"]
    assert "a retried request was charged again" in second, "the failing check reaches the second attempt"
    assert (tmp_path / "w/charge.py").read_text() == (out / "regression/known-good/charge.py").read_text()


def test_what_the_doc_leaves_open_is_an_assumption_and_strict_refuses_it(tmp_path):
    text = DUP.split("## Budget")[0]                         # no budget, model or owner
    report, out = build_text(tmp_path, text)
    fields = {a["field"]: a["value"] for a in report["assumptions"]}
    assert fields["lifecycle.revise_max"] == 3
    assert fields["hurm.runtime.limits.model_calls_per_run"] == 6
    assert fields["hurm.runtime.clients[].model"] == builder.DEFAULT_MODEL
    assert fields["hurm.human.authorities[0].id"] == "owner"
    saved = json.loads((out / "assumptions.json").read_text())["assumptions"]
    assert [a["field"] for a in saved] == [a["field"] for a in report["assumptions"]]
    assert "lifecycle.revise_max" in (out / "BUILD.md").read_text()
    doc = tmp_path / "doc.md"
    assert builder.main([str(doc), "--out", str(tmp_path / "strict")]) == 0
    assert builder.main([str(doc), "--out", str(tmp_path / "strict"), "--strict"]) == 1


def test_checks_that_pass_on_the_starting_artifact_fail_the_replay_set(tmp_path):
    seed = DUP.split("### `charge.py` (artifact)")[1].split("```python\n")[1].split("```")[0]
    good = DUP.split("### `charge.py` (known-good)")[1].split("```python\n")[1].split("```")[0]
    text = DUP.replace(seed, good, 1)                        # the "bug" is already fixed
    report, _ = build_text(tmp_path, text)
    rows = dict((cid, ok) for cid, ok, _ in report["regression"])
    assert rows["starting-artifact-refused"] is False
    assert rows["known-good-accepted"] is True


def test_no_artifact_is_not_built_and_says_why(tmp_path):
    text = DUP.replace("### `charge.py` (artifact)", "### `charge.py` (draft)")
    report, out = build_text(tmp_path, text)
    assert not report["built"] and not (out / "project.json").exists()
    assert any(n["blocking"] and "artifact" in n["what"] for n in report["needs_human"])
    assert builder.main([str(tmp_path / "doc.md"), "--out", str(out)]) == 2


def test_a_prompt_that_reads_what_the_builder_cannot_supply_is_refused(tmp_path):
    text = DUP.replace("{last_review}", "{last_review} {customer_history}", 1)
    report, _ = build_text(tmp_path, text)
    assert not report["built"]
    assert any("customer_history" in n["what"] and n["blocking"] for n in report["needs_human"])


def test_each_agent_reads_only_what_its_prompt_reads(tmp_path):
    text = DUP.replace("Reviewer on your last attempt: {last_review}\n", "")
    report, out = build_text(tmp_path, text)
    proj = json.loads((out / "project.json").read_text())
    fixer = next(a for a in proj["agents"] if a["id"] == "fixer")
    assert fixer["memory"]["read"] == ["artifact", "run.checks"]
    verdict = next(s for s in proj["hurm"]["memory"]["sources"] if s["id"] == "run.verdict")
    assert "fixer" not in verdict["readers"]


def test_without_an_evaluator_a_mechanical_verdict_is_assumed_and_runs(tmp_path):
    text = DUP.split("### verifier (evaluator)")[0] + "## Budget" + DUP.split("## Budget")[1]
    report, out = build_text(tmp_path, text)
    assert any(a["field"] == "judge" for a in report["assumptions"])
    proj = json.loads((out / "project.json").read_text())
    assert [a["id"] for a in proj["agents"]] == ["fixer"]
    assert next(s for s in proj["flow"] if s["id"] == "judge")["tool"] == "dupcharge.mechanical_verdict"
    assert report["regression"] and all(ok for _, ok, _ in report["regression"]), report["regression"]


def test_a_call_cap_below_the_attempts_is_flagged_and_the_cases_expect_the_stop(tmp_path):
    text = DUP.replace("Model calls per run: 6", "Model calls per run: 4")
    report, out = build_text(tmp_path, text)
    assert any("cap of 4 model calls" in n["what"] for n in report["needs_human"])
    cases = {c["id"]: c for c in json.loads((out / "regression/cases.json").read_text())["cases"]}
    assert cases["starting-artifact-refused"]["expect"] == {"stopped": "model call limit reached"}
    assert all(ok for _, ok, _ in report["regression"]), report["regression"]


def test_sections_the_builder_does_not_read_are_listed(tmp_path):
    text = DUP.replace("## Budget", "## Tools\n\n- notify the on-call channel\n\n## Budget")
    report, _ = build_text(tmp_path, text)
    assert any('"Tools"' in u for u in report["unread"])


@pytest.mark.skipif(os.environ.get("SATEC_LIVE") != "1", reason="calls a real model; set SATEC_LIVE=1")
def test_live_the_built_dupcharge_fixes_the_bug_on_the_cheapest_model(tmp_path):
    out = tmp_path / "built"
    report = builder.build(DOCS / "dupcharge.md", out)
    doc = execjson.load(out / "project.json")
    clients = execjson.live_clients(doc, out)
    builder._front(out)
    res = execjson.run(doc, clients=clients, variables={"workdir": str(tmp_path / "w")}, repo=out)
    stats = {n: c.get_stats() for n, c in clients.items()}
    print(json.dumps({"calls": len(res["calls"]), "payload": res["payload"], "clients": stats}, indent=2))
    assert report["built"]
    assert len(res["calls"]) <= doc["hurm"]["runtime"]["limits"]["model_calls_per_run"]
    for s in stats.values():
        assert all(m.startswith(builder.DEFAULT_MODEL) for m in s["answered_by"]), s
    assert res["payload"]["checks"]["passed"] and res["payload"]["probe"]["ok"]
