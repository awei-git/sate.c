"""One project package in, a running system out (docs/builder.md).

The builder is checked on the packages in examples/packages/: each builds into the directory
committed under examples/built/, byte for byte, and the build's own replay set passes. Then single
edits to the dupcharge package check what the builder must not do: decide what the package leaves
open without saying so, accept checks that cannot tell a broken artifact from a fixed one, or give
an agent more to read than its prompt asks for.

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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pkgtext  # noqa: E402
from pkgtext import budget, drop_agent, edit, tool  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "prototype/examples/packages"
BUILT = ROOT / "prototype/examples/built"
DUP = pkgtext.text("dupcharge")

sys.path.insert(0, str(ROOT / "tools"))
import project_file  # noqa: E402



def files(directory):
    return {str(p.relative_to(directory)): p.read_bytes() for p in sorted(directory.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def build_text(tmp_path, text, name="pkg"):
    """Write a package's text form as a package (hashes filled in) and build it into tmp_path/out."""
    pkgtext.put(text, tmp_path / name)
    return builder.build(tmp_path / name, tmp_path / "out"), tmp_path / "out"


@pytest.mark.parametrize("doc", sorted(p.name for p in PACKAGES.iterdir() if p.is_dir()))
def test_each_package_builds_into_the_committed_directory(doc, tmp_path):
    report = builder.build(PACKAGES / doc, tmp_path / doc)
    assert report["built"], report["needs_human"]
    assert files(tmp_path / doc) == files(BUILT / doc), (
        f"examples/built/{doc} is not what the builder writes; rebuild it: "
        f"python -m satec build examples/packages/{doc} --out examples/built/{doc}")


def test_every_package_and_every_built_system_go_together():
    assert sorted(p.name for p in PACKAGES.iterdir() if p.is_dir()) == \
        sorted(p.name for p in BUILT.iterdir() if p.is_dir())


@pytest.mark.parametrize("doc", sorted(p.name for p in BUILT.iterdir() if p.is_dir()))
def test_each_built_system_passes_the_template_the_engine_check_and_its_replay_set(doc):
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


def test_what_the_package_leaves_open_is_an_assumption_and_strict_refuses_it(tmp_path):
    def open_(root, index):                                  # no budget, model or owner
        index["input"]["budget"]["lines"] = []
        index["runtime"]["models"] = None
        (root / "runtime" / "models.json").unlink()
        index["human"]["authorities"] = []
    text = edit(DUP, open_)
    report, out = build_text(tmp_path, text)
    fields = {a["field"]: a["value"] for a in report["assumptions"]}
    assert fields["lifecycle.revise_max"] == 3
    assert fields["hurm.runtime.limits.model_calls_per_run"] == 6
    assert fields["hurm.runtime.clients[].model"] == builder.DEFAULT_MODEL
    assert fields["hurm.human.authorities[0].id"] == "owner"
    saved = json.loads((out / "assumptions.json").read_text())["assumptions"]
    assert [a["field"] for a in saved] == [a["field"] for a in report["assumptions"]]
    assert "lifecycle.revise_max" in (out / "BUILD.md").read_text()
    doc = tmp_path / "pkg"
    assert builder.main([str(doc), "--out", str(tmp_path / "strict")]) == 0
    assert builder.main([str(doc), "--out", str(tmp_path / "strict"), "--strict"]) == 1


def test_checks_that_pass_on_the_starting_artifact_fail_the_replay_set(tmp_path):
    def fixed(root, index):                                  # the "bug" is already fixed
        (root / "memory/charge.py").write_text((root / "trust/known-good/charge.py").read_text())
    text = edit(DUP, fixed)
    report, _ = build_text(tmp_path, text)
    rows = dict((cid, ok) for cid, ok, _ in report["regression"])
    assert rows["starting-artifact-refused"] is False
    assert rows["known-good-accepted"] is True


def test_no_artifact_is_not_built_and_says_why(tmp_path):
    def no_writer(root, index):
        next(s for s in index["memory"]["sources"] if s["id"] == "charge.py")["writers"] = []
    text = edit(DUP, no_writer)
    report, out = build_text(tmp_path, text)
    assert not report["built"] and not (out / "project.json").exists()
    assert any(n["blocking"] and "artifact" in n["what"] for n in report["needs_human"])
    assert builder.main([str(tmp_path / "pkg"), "--out", str(out)]) == 2


def test_an_index_with_a_wrong_key_or_type_is_not_built(tmp_path):
    def wrong(root, index):
        index["files"] = []
        index["input"]["budget"]["lines"][0]["hard_cap"] = "3"
    report, out = build_text(tmp_path, edit(DUP, wrong))
    assert not report["built"] and not out.exists()
    whats = [n["what"] for n in report["needs_human"]]
    assert "index check: the index: unknown key files (it has exactly the keys " in whats[0], whats
    assert "index check: input.budget.lines[0].hard_cap: expected a number, got str" in whats, whats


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
    text = edit(DUP, lambda root, index: drop_agent(root, index, "verifier"))
    report, out = build_text(tmp_path, text)
    assert any(a["field"] == "judge" for a in report["assumptions"])
    proj = json.loads((out / "project.json").read_text())
    assert [a["id"] for a in proj["agents"]] == ["fixer"]
    assert next(s for s in proj["flow"] if s["id"] == "judge")["tool"] == "dupcharge.mechanical_verdict"
    assert report["regression"] and all(ok for _, ok, _ in report["regression"]), report["regression"]


def test_a_call_cap_below_the_attempts_is_flagged_and_the_cases_expect_the_stop(tmp_path):
    text = edit(DUP, lambda root, index: budget(index, "model calls in one run", 4))
    report, out = build_text(tmp_path, text)
    assert any("cap of 4 model calls" in n["what"] for n in report["needs_human"])
    cases = {c["id"]: c for c in json.loads((out / "regression/cases.json").read_text())["cases"]}
    assert cases["starting-artifact-refused"]["expect"] == {"stopped": "model call limit reached"}
    assert all(ok for _, ok, _ in report["regression"]), report["regression"]


def test_the_notes_are_listed_as_not_read(tmp_path):
    report, _ = build_text(tmp_path, DUP)
    assert report["unread"] == ["notes.md (input.notes: kept for a human reader; the builder does not read it)"]


def test_a_reference_must_stay_inside_the_package_and_match_its_hash(tmp_path):
    from satec.package import read_package
    root = pkgtext.put(DUP, tmp_path / "pkg")
    (root / "trust/checks.py").write_text((root / "trust/checks.py").read_text() + "\n# changed\n")
    _, problems = read_package(root)
    assert problems == ["trust.checks[0]: trust/checks.py does not match its sha256 in the index"]
    pkgtext.put(DUP, root)
    (root / "stray.txt").write_text("x")
    _, problems = read_package(root)
    assert problems == ["files the index does not reference: stray.txt (every file of the package is referenced, "
                        "with its sha256)"]
    root = pkgtext.put(edit(DUP, lambda r, i: i["trust"]["checks"][0].update(file="../checks.py")), tmp_path / "p2")
    _, problems = read_package(root)
    assert any("../checks.py is outside the package" in x for x in problems), problems


@pytest.mark.skipif(os.environ.get("SATEC_LIVE") != "1", reason="calls a real model; set SATEC_LIVE=1")
def test_live_the_built_dupcharge_fixes_the_bug_on_the_cheapest_model(tmp_path):
    out = tmp_path / "built"
    report = builder.build(PACKAGES / "dupcharge", out)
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


# --- the wider shape: several workers, the package's own tools, the branch after acceptance ----

SALE = pkgtext.text("storefront-sale")


def run_case(out, case, workdir):
    doc = execjson.load(out / "project.json")
    replay = execjson.load_replay(out / f"regression/replay/{case}.json")
    clients = {n: execjson.ReplayClient(n, r) for n, r in replay.items()}
    saved = list(sys.path)
    builder._front(out)
    try:
        return execjson.run(doc, clients=clients, variables={"workdir": str(workdir)}, repo=out)
    finally:
        for m in builder._modules(doc):
            sys.modules.pop(m, None)
        sys.path[:] = saved


def test_an_act_tool_runs_only_after_acceptance_and_is_read_back(tmp_path):
    out = BUILT / "storefront-sale"
    res = run_case(out, "known-good-accepted", tmp_path / "good")
    assert res["payload"]["verdict"]["route"] == "accept"
    assert res["payload"]["tool_publish_sale"] == {"file": "published/sale.json", "items": 4}
    published = json.loads((tmp_path / "good/published/sale.json").read_text())
    assert published["discounts"] == {"mug": 40, "scarf": 30, "lamp": 25, "candle": 40}
    res = run_case(out, "starting-artifact-refused", tmp_path / "bad")
    assert res["payload"]["verdict"]["route"] == "revise"
    assert res["payload"]["tool_margin_report"]["below_floor"] == ["lamp", "scarf"]
    assert not res["payload"]["tool_publish_sale"]               # a run value never stored reads as {}
    assert not (tmp_path / "bad/published").exists()


def test_a_worker_that_reads_another_workers_file_runs_after_it(tmp_path):
    proj = json.loads((BUILT / "storefront-sale/project.json").read_text())
    ids = [s["id"] for s in proj["flow"]]
    assert ids.index("apply-discounts_json") < ids.index("work-copywriter")
    copywriter = next(a for a in proj["agents"] if a["id"] == "copywriter")
    assert "artifact.discounts_json" in copywriter["memory"]["read"]


def test_workers_that_read_nothing_of_each_other_fan_out(tmp_path):
    text = SALE.replace("The discounts the sale will use (discounts.json):\n\n{discounts_json}\n\n", "")
    report, out = build_text(tmp_path, text)
    assert {a["field"]: a["value"] for a in report["assumptions"]}["flow.work"] == "fan-out"
    proj = json.loads((out / "project.json").read_text())
    work = next(s for s in proj["flow"] if s["id"] == "work")
    assert work["mode"] == "parallel" and work["agents"] == ["pricer", "copywriter"]
    assert proj["interactions"]["fan_out_max"] == 2
    apply = next(s for s in proj["flow"] if s["id"] == "apply-banner_txt")
    assert apply["args"]["content"] == "$run.work.copywriter"
    assert report["regression"] and all(ok for _, ok, _ in report["regression"]), report["regression"]


def test_workers_that_read_each_other_in_a_circle_are_refused(tmp_path):
    text = SALE.replace("discounts.json as it is now:\n\n{artifact}", "The banner: {banner_txt}\n\n{artifact}")
    report, _ = build_text(tmp_path, text)
    assert not report["built"]
    assert any("circle" in n["what"] and n["blocking"] for n in report["needs_human"])


def test_an_act_tool_without_a_read_back_is_refused(tmp_path):
    text = edit(SALE, lambda root, index: tool(index, "publish_sale")["readback"].update(ref=None))
    report, _ = build_text(tmp_path, text)
    assert not report["built"]
    assert any("readback.ref" in n["what"] and n["blocking"] for n in report["needs_human"])


def test_a_read_back_that_does_not_confirm_stops_the_run(tmp_path):
    text = SALE.replace('return {"ok": _load(workdir, result["file"]) == _sale(workdir)}', 'return {"ok": False}')
    report, out = build_text(tmp_path, text)
    row = next(r for r in report["checks"] if r[0] == "the package's tests of its own tools")
    assert row[1] is False, "the package's own tool test sees the read-back fail first"
    rows = {cid: (ok, detail) for cid, ok, detail in builder.regress(out)}
    assert rows["known-good-accepted"][0] is False and "read-back did not confirm" in rows["known-good-accepted"][1]
    assert rows["starting-artifact-refused"][0] is True     # never accepted, never published


def test_a_tool_argument_the_function_does_not_take_is_refused(tmp_path):
    text = edit(SALE, lambda root, index: tool(index, "margin_report")["args"].update(currency="EUR"))
    report, _ = build_text(tmp_path, text)
    assert any("currency" in n["what"] and n["blocking"] for n in report["needs_human"])


def test_failing_tool_tests_fail_the_build(tmp_path):
    text = SALE.replace('self.assertEqual(sale_tools.margin_report(self.dir)["below_floor"], ["lamp"])',
                        'self.assertEqual(sale_tools.margin_report(self.dir)["below_floor"], [])')
    report, out = build_text(tmp_path, text)
    row = next(r for r in report["checks"] if r[0] == "the package's tests of its own tools")
    assert row[1] is False and "test_margin_floor_is_reported" in row[2]
    assert report["regression"] == []
    assert builder.main([str(tmp_path / "pkg"), "--out", str(out)]) == 1


def test_an_evaluator_only_criterion_is_not_enforced_and_not_assumed(tmp_path):
    proj = json.loads((BUILT / "storefront-sale/project.json").read_text())
    c3 = next(c for c in proj["input"]["criteria"] if c["id"] == "C3")
    assert c3["test"] == {"kind": "none", "ref": None} and c3["enforced"] is False
    fields = [a["field"] for a in json.loads((BUILT / "storefront-sale/assumptions.json").read_text())["assumptions"]]
    assert not any(f.startswith("input.criteria.C3") for f in fields)
    text = edit(SALE, lambda root, index: drop_agent(root, index, "reviewer"))
    report, _ = build_text(tmp_path, text)
    assert any("C3" in n["what"] and "evaluator" in n["what"] and n["blocking"] for n in report["needs_human"])


def test_who_approved_the_criteria_is_recorded(tmp_path):
    text = edit(SALE, lambda root, index: index["human"].update(criteria_approved_by="merch-lead"))
    report, out = build_text(tmp_path, text)
    approval = [a for a in report["assumptions"] if a["field"] == "input.criteria (approval)"]
    assert approval and approval[0]["value"] == "merch-lead"
    assert "merch-lead" in (out / "BUILD.md").read_text()


def test_the_evaluator_is_not_asked_to_judge_what_only_an_act_tool_can_show(tmp_path):
    proj = json.loads((BUILT / "storefront-sale/project.json").read_text())
    judge = proj["prompts"]["texts"]["reviewer.judge"]["text"]
    assert '"C4": "pass" | "fail"}}' in judge and '"C5": "pass"' not in judge
    assert "C5 is checked after acceptance, by publish_sale and its read-back" in judge


# --- the package as text (docs/builder.md §2.3) --------------------------------------------------

@pytest.mark.parametrize("name", sorted(p.name for p in PACKAGES.iterdir() if p.is_dir()))
def test_a_package_travels_as_text_and_back_unchanged(name, tmp_path):
    from satec.package import pack, read_package, unpack
    unpack(pack(PACKAGES / name), tmp_path / name)
    assert files(tmp_path / name) == files(PACKAGES / name)
    assert read_package(tmp_path / name)[1] == []


def test_a_file_with_fences_of_its_own_gets_a_longer_fence(tmp_path):
    from satec.package import pack, unpack
    root = tmp_path / "p"
    (root / "prompts").mkdir(parents=True)
    (root / "project.json").write_text("{}\n")
    inner = "Reply like this:\n\n```json\n{\"a\": 1}\n```\n\n````text\nfour\n````\n"
    (root / "prompts/w.md").write_text(inner)
    text = pack(root)
    assert "File: prompts/w.md\n`````markdown\n" in text
    unpack(text, tmp_path / "q")
    assert (tmp_path / "q/prompts/w.md").read_text() == inner


def test_a_fence_inside_a_file_as_long_as_its_own_does_not_cut_the_file(tmp_path):
    """A model's reply that wraps a prompt holding a ``` block in a ``` fence: the file ends at its
    last fence line before the next file, not at the first (a live reply lost half a prompt so)."""
    from satec.package import unpack
    prompt = "Write summary.md in this form:\n\n```\n# Summary\n类别: X\n```\n\n## Criteria\n\n{criteria}\n"
    text = f"File: project.json\n```json\n{{}}\n```\n\nFile: prompts/desk.md\n```markdown\n{prompt}```\n\n" \
           "File: notes.md\n```\nn\n```\n"
    unpack(text, tmp_path / "p")
    assert (tmp_path / "p/prompts/desk.md").read_text() == prompt
    assert (tmp_path / "p/notes.md").read_text() == "n\n"


@pytest.mark.parametrize("text,why", [
    ("no files here", "no file in the reply"),
    ("File: ../x.md\n```\nx\n```\n", "outside the package"),
    ("File: a.md\n```\nx\n```\n\nFile: a.md\n```\ny\n```\n", "files given twice: a.md"),
    ("File: a.md\n```\nx\n", "a.md: its fenced block is not closed"),
    ("File: a.md\n```\nx\n```\ny\n\nFile: b.md\n```\nz\n```\n", "a.md: text after its closing fence"),
])
def test_a_text_that_is_not_a_package_is_refused(tmp_path, text, why):
    from satec.package import unpack
    with pytest.raises(ValueError, match=why):
        unpack(text, tmp_path / "p")
    assert not (tmp_path / "x.md").exists()


def test_a_worker_prompt_that_shows_no_feedback_is_refused(tmp_path):
    """A worker that never sees its last checks or review revises blind. A live reply once lost the
    second half of a worker's prompt (its form, criteria and feedback) and still built: no more."""
    def cut(root, index):
        f = root / "prompts" / "fixer.md"
        f.write_text("".join(x for x in f.read_text().splitlines(keepends=True) if "{last_" not in x))
    report, _ = build_text(tmp_path, edit(DUP, cut))
    assert not report["built"]
    assert any("fixer" in n["what"] and "no feedback" in n["what"] and n["blocking"] for n in report["needs_human"])
