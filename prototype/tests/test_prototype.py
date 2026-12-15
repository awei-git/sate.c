"""Tests for the SATE.C prototype. Run from prototype/:  python -m pytest -q"""

from __future__ import annotations

import inspect
import io
import re
import shutil
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest
import yaml

import satec
from satec.engine import core, methods
from satec.__main__ import main as cli
from satec.engine.hurm.human import ScriptedHuman
from satec.engine.hurm.memory import AdoptTicket
from satec.engine.interaction import Commutation
from satec.provider import StubProvider
from satec.engine.records import BindingError, FenceViolation, Proposal, ToolBlocked
from satec.project import open_system

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
REPO = PROTO.parent
EXAMPLE = PROTO / "examples" / "research-assistant"
SOLO = HERE / "fixtures" / "solo"


def build(project, state, **kw):
    lines = []
    p = yaml.safe_load(Path(project).read_text())
    human = kw.pop("human", None) or ScriptedHuman(p["hurm"]["human"]["authorities"],
                                                   script=kw.pop("script", None),
                                                   stop_at=kw.pop("stop_at", ()))
    s = open_system(project, state, human=human, emit=lines.append, **kw)
    return s, lines


def copy_example(tmp_path) -> Path:
    dst = tmp_path / "example"
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns("expected-output.txt"))
    return dst / "project.yaml"


def edit_yaml(path: Path, fn):
    d = yaml.safe_load(path.read_text())
    fn(d)
    path.write_text(yaml.safe_dump(d, sort_keys=False))


def stages(lines, agent):
    """The stage letters an agent printed, in order (S A T O E D)."""
    pat = re.compile(rf"^\s*\[([SATOED]) {agent}\] (.*)")
    out = []
    for ln in lines:
        m = pat.match(ln)
        if m:
            out.append((m.group(1), m.group(2)))
    return out


@pytest.fixture
def ran(tmp_path):
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state")
    out = s.run()
    return s, lines, out


# ---------------------------------------------------------------- lifecycle flow


def test_lifecycle_runs_create_act_eval_output_improve_adopt_and_back_to_create(ran):
    s, lines, out = ran
    assert out.status == "delivered"
    seq = [st for st, _ in stages(lines, "coordinator")]
    # first run: Create, Act, Eval(revise), Act, Eval(accept), Output, write-back ...
    assert seq[:6] == ["S", "A", "T", "T", "A", "T"]
    i_out = seq.index("O")
    # ... then feedback -> Improve -> Adopt change -> refresh input -> a second Create
    after = seq[i_out:]
    assert after[:2] == ["O", "D"] and "E" in after
    assert after.count("S") == 1, "refresh input must return to Create exactly once (improve_n=2)"
    assert seq[-1] == "D"
    text = "\n".join(lines)
    assert "feedback from Output enters Improve" in text
    assert re.search(r"\[E coordinator\] adopted summarize@v2", text)
    assert "refresh input: next Create binds summarize@v2" in text


def test_improve_n_1_disables_the_outer_loop(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj, lambda d: d["lifecycle"].update(improve_n=1))
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    assert out.status == "delivered"
    assert not any("enters Improve" in ln for ln in lines)
    assert s.memory.definition("definitions", "summarize")["version"] == "v1"
    # Act <-> Eval may still repeat
    assert any("revise -> Act" in ln for ln in lines)


# ---------------------------------------------------------------- Eval sends work back


def test_failed_eval_sends_the_task_back_with_feedback(ran):
    s, lines, out = ran
    text = "\n".join(lines)
    first = re.search(r"\[A checker\] .*verdict (\w+)", text).group(1)
    assert first == "REJECT"
    assert re.search(r"\[T coordinator\] combined check .*G3:FAIL -> revise", text)
    assert re.search(r"revise -> Act \(attempt 2\): C2 .*uncited_docs=\['incident-0412'\]", text)
    # a corrected task gets a new task id that names the one it supersedes
    sup = re.search(r"\[C\] (T\d+) coordinator -> writer \(task\) \(supersedes (T\d+)\)", text)
    assert sup and sup.group(1) != sup.group(2)
    # the rejected attempt's brief missed a note; the revision cites all three
    assert len(re.findall(r"\[A writer\] drafted 2 bullets", text)) == 1
    assert out.artifact["text"].count("- ") == 3


def test_revise_budget_spent_stops_with_partial_work(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj, lambda d: d["lifecycle"].update(revise_max=1, improve_n=1))
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    assert out.status == "partial"
    assert out.evidence.error_class == "eval.not_accepted"
    assert any("revise budget (1) spent" in ln for ln in lines)


# ---------------------------------------------------------------- toolUse fence


def test_unlisted_tool_is_blocked_logged_and_held_for_the_human(ran):
    s, lines, out = ran
    writer = s.agents["writer"]
    with pytest.raises(ToolBlocked):
        writer.iface.call("r-test", "web.fetch", url="https://example.org")
    blocked = [c for c in writer.iface.log if c.tool == "web.fetch"]
    assert blocked and all(c.status == "blocked" and c.held_for_human for c in blocked)
    assert any(h["tool"] == "web.fetch" for h in s.human.held)
    # during the run the stub asked for it; the interface blocked it and the human decided
    assert any("web.fetch BLOCKED: not on the whitelist bound at Create" in ln for ln in lines)
    assert any(d["point"] == "held tool web.fetch" and d["choice"] == "deny"
               for d in s.human.decisions)
    # the process criterion read the stamped tool log: blocked, never executed
    rec = [p for p in _probes(s) if p["agent"] == "writer"][-1]
    assert any(c["tool"] == "web.fetch" and c["status"] == "blocked" and c["held"]
               for c in rec["tool_calls"])
    assert rec["eval_result"]["checks"]["C4"] == "pass"


def test_evaluator_has_no_write_tool(ran):
    s, _, _ = ran
    with pytest.raises(ToolBlocked):
        s.agents["checker"].iface.call("r-test", "workspace.write", name="x.md", text="x")
    assert s.agents["checker"].iface.log[-1].status == "blocked"


def test_aliases_are_standardized_but_do_not_widen_the_whitelist(ran):
    s, _, _ = ran
    w = s.agents["writer"].iface
    got = w.call("r-test", "fs.list")                 # alias of corpus.list, which is listed
    assert {d["id"] for d in got["docs"]} == {"idempotency-keys", "retries", "incident-0412"}
    assert w.log[-1].tool == "corpus.list"
    with pytest.raises(ToolBlocked):
        s.agents["checker"].iface.call("r-test", "write_file", name="x", text="y")


def test_required_unlisted_tool_turns_act_into_a_blocker(ran):
    s, _, _ = ran
    with pytest.raises(ToolBlocked):
        s.agents["writer"].iface.request_tool("r-test", "web.fetch", {"url": "u"}, "need it", True)


# ---------------------------------------------------------------- Adopt change


def test_adopt_changes_the_default_and_the_next_run_binds_it(tmp_path):
    state = tmp_path / "state"
    s1, _ = build(EXAMPLE / "project.yaml", state)
    s1.run()
    d = s1.memory.definition("definitions", "summarize")
    assert d == {"version": "v2", "params": {"max_points": 2, "cover_all_sources": True}}
    hist = s1.memory.definition_history("definitions", "summarize")
    assert hist[1]["parent"] == "v1" and hist[1]["rollback_to"] == "v1"
    assert hist[1]["authorized_by"] == "owner"
    law = s1.memory.read_state("case-law", "cases")["cases"]
    assert len(law) == 1 and law[0]["criteria"] == ["C1", "C2", "C3"]
    # a new process on the same Memory: Create binds v2 and the first attempt passes
    s2, lines2 = build(EXAMPLE / "project.yaml", state)
    out = s2.run()
    assert out.status == "delivered"
    assert any("definitions summarize@v2" in ln and "[S writer]" in ln for ln in lines2)
    assert not any("revise -> Act" in ln for ln in lines2)
    assert any("nothing to improve" in ln for ln in lines2)


def test_human_can_refuse_adoption(tmp_path):
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state",
                     script={"adopt summarize": "reject"})
    s.run()
    assert s.memory.definition("definitions", "summarize")["version"] == "v1"
    assert s.gate.records[-1]["outcome"] == "human: reject"
    assert s.memory.read_state("case-law", "cases") is None


def test_rollback_needs_a_human_holding_adopt_rollback(ran):
    s, _, _ = ran
    assert s.memory.definition("definitions", "summarize")["version"] == "v2"
    with pytest.raises(PermissionError):
        s.gate.rollback("summarize", "v1", "nobody")
    got = s.gate.rollback("summarize", "v1", "owner")
    assert got["version"] == "v1" and got["params"]["cover_all_sources"] is False


def test_final_check_rejection_blocks_adoption(tmp_path):
    proj = copy_example(tmp_path)
    # a seeded case the candidate fails: one point only, three notes -> coverage fails for both
    seed = proj.parent / "regression" / "seed.yaml"
    s, _ = build(proj, tmp_path / "state")
    s.run()
    assert s.gate.records[-1]["outcome"] == "adopted"
    prop = Proposal("P-x", "reusable-change", "definitions", "summarize",
                    s.memory.definition("definitions", "summarize"),
                    {"params": {"max_points": 1, "cover_all_sources": False}}, "worse",
                    "evolver")
    ctx = _ctx(s)
    assert s.gate.adopt(prop, ctx) is None
    assert s.gate.records[-1]["outcome"] == "rejected by final check"
    assert s.gate.records[-1]["regressions"]
    assert seed.exists()


# ---------------------------------------------------------------- the fence around memory


def test_governed_memory_is_written_only_through_adopt_change(ran):
    s, _, _ = ran
    with pytest.raises(FenceViolation):
        s.memory.commit_state(None, "restore-point", "writer", {"forged": True})
    with pytest.raises(FenceViolation):
        AdoptTicket(object(), "P", "reusable-change", "owner")


def test_protected_criteria_are_outside_every_write_scope(ran):
    s, _, _ = ran
    prop = Proposal("P-y", "reusable-change", "calibration-set", "cases",
                    {"version": "v1", "params": {}}, {"params": {}}, "edit the judge", "evolver")
    with pytest.raises(FenceViolation):
        s.gate.adopt(prop, _ctx(s))


def test_changes_to_the_human_support_are_recommendations(ran):
    s, _, _ = ran
    prop = Proposal("P-h", "reusable-change", "hurm.human", "authorities",
                    {"version": "v1", "params": {}}, {"params": {}}, "fewer approvals", "evolver")
    assert s.gate.adopt(prop, _ctx(s)) is None
    assert s.gate.records[-1]["outcome"] == "recommended"


def test_a_target_outside_the_proposers_authority_goes_to_its_owner(ran):
    s, _, _ = ran
    prop = Proposal("P-o", "reusable-change", "definitions", "summarize",
                    s.memory.definition("definitions", "summarize"),
                    {"params": {"max_points": 3}}, "writer edits itself", "writer")
    assert s.gate.adopt(prop, _ctx(s)) is None
    assert s.gate.records[-1]["outcome"] == "sent to owner"


# ---------------------------------------------------------------- evidence half of Output


def test_every_output_carries_an_interface_stamped_probe(ran):
    s, _, out = ran
    fields = ["cost", "elapsed", "tool_calls", "eval_result", "bound_model", "error_class",
              "input_fingerprint", "no_output"]
    probes = _probes(s)
    assert probes and all(p["stamped_by"] == "interface" for p in probes)
    assert all(all(f in p for f in fields) for p in probes)
    assert out.evidence.stamped_by == "interface"
    assert out.evidence.bound_model == "stub-deterministic@0.1"
    assert {p["agent"] for p in probes} == {"coordinator", "writer", "checker", "evolver"}


def test_no_output_is_recorded(tmp_path):
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state", stop_at=("writer:create",))
    out = s.run()
    assert out.status in ("blocked", "partial", "no_output")
    nos = [p for p in _probes(s) if p["no_output"]]
    assert nos and nos[0]["agent"] == "writer" and nos[0]["error_class"] == "human.stop"


# ---------------------------------------------------------------- roles are bindings


def test_four_roles_are_one_core_class(ran):
    s, _, _ = ran
    assert {type(a) for a in s.agents.values()} == {core.Agent}
    assert {a.role.name for a in s.agents.values()} == {"worker", "orchestrator", "evaluator",
                                                         "evolver"}
    subclasses = [c for _, c in inspect.getmembers(satec.engine.core, inspect.isclass)
                  if issubclass(c, core.Agent) and c is not core.Agent]
    assert subclasses == []
    # each role binds the same five stages; only the stage methods differ
    assert {tuple(sorted(a.binding["stages"])) for a in s.agents.values()} == {
        ("act", "adopt_change", "create", "eval", "improve")}
    assert len({a.methods["act"] for a in s.agents.values()}) == 4


def test_create_refuses_an_evaluator_binding_that_can_write(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "agents" / "checker.yaml",
              lambda d: d["authority"].update(writes_candidate=True))
    with pytest.raises(BindingError, match="I-8"):
        build(proj, tmp_path / "state")


def test_create_refuses_a_binding_without_version_locks(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "agents" / "writer.yaml",
              lambda d: d["stages"]["create"].update(binds=["h_scope"]))
    with pytest.raises(BindingError, match="I-4"):
        build(proj, tmp_path / "state")


def test_create_refuses_a_binding_with_a_stage_of_its_own(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "agents" / "writer.yaml",
              lambda d: d["stages"].update(review={"note": "a stage the lifecycle does not have"}))
    with pytest.raises(BindingError, match=r"\(I-6\)"):
        build(proj, tmp_path / "state")


def test_create_refuses_a_worker_that_would_recommend_changes_to_the_human(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "agents" / "writer.yaml",
              lambda d: d["authority"].update(changes_to_human="recommend_only"))
    with pytest.raises(BindingError, match=r"\(I-14\)"):
        build(proj, tmp_path / "state")


def test_create_refuses_a_binding_that_writes_governed_memory_directly(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "agents" / "writer.yaml",
              lambda d: d["authority"].update(writes_governed_memory_via="direct"))
    with pytest.raises(BindingError, match=r"\(I-1\)"):
        build(proj, tmp_path / "state")


def test_a_project_whose_budget_an_agent_may_widen_is_refused(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj, lambda d: d["input"]["budget"].update(widen_authority="writer"))
    with pytest.raises(BindingError, match="only a human may widen"):
        build(proj, tmp_path / "state")


def test_create_refuses_a_provider_other_than_the_pinned_model(tmp_path):
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state", provider=StubProvider("0.2"))
    with pytest.raises(BindingError, match="pinned"):
        s.run()


# ---------------------------------------------------------------- Runtime


def test_hard_cap_stops_the_run(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj, lambda d: d["input"]["budget"]["lines"].__setitem__(
        0, {"dimension": "tokens", "warning": 50, "hard_cap": 100}))
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    assert out.status != "delivered"
    assert any(p["error_class"] == "budget.hard_cap" for p in _probes(s))
    assert any("hard cap crossed" in ln for ln in lines)
    assert any(d["point"] == "budget warning tokens" for d in s.human.decisions)


def test_only_a_human_widens_and_a_human_may_stop_at_the_warning(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj, lambda d: d["input"]["budget"]["lines"].__setitem__(
        0, {"dimension": "tokens", "warning": 50, "hard_cap": 100}))
    s, _ = build(proj, tmp_path / "s1",
                 script={"budget_warning": {"choice": "widen", "hard_cap": 100000}})
    assert s.run().status == "delivered"
    assert any(e["event"] == "widened" and e["by"] == "owner" for e in s.runtime.budget.events)
    s2, _ = build(proj, tmp_path / "s2", script={"budget_warning": "stop"})
    out = s2.run()
    assert out.status != "delivered"
    assert any(p["error_class"] == "human.stop" for p in _probes(s2))


def test_console_human_never_approves_by_default(tmp_path, monkeypatch):
    from satec.engine.hurm.human import ConsoleHuman

    def closed(_prompt):
        raise EOFError
    monkeypatch.setattr("builtins.input", closed)
    h = ConsoleHuman([{"id": "owner", "holds": ["adopt_rollback", "authorization"]}],
                     emit=lambda m: None)
    assert h.authorize("adopt summarize", {}).choice == "reject"
    assert h.on_held_tool({"tool": "web.fetch"}).choice == "deny"


def test_timeouts_are_enforced():
    import time

    from satec.engine.records import ToolTimeout
    s, _ = build(EXAMPLE / "project.yaml", Path(__import__("tempfile").mkdtemp()))
    with pytest.raises(ToolTimeout):
        s.runtime.call(time.sleep, 2, timeout_s=0.1, what="sleepy")


def test_restore_asks_the_world_before_redoing_an_interrupted_write(tmp_path):
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state")
    ws = s.memory.workspace("r900-writer")
    (ws / "brief.md").write_text("- x [retries:2]\n")
    s.memory.write_journal("writer", {"run": "r900-writer", "task": "T900", "intents": [
        {"tool": "workspace.write", "args": {"name": "brief.md", "text": "- x [retries:2]\n"},
         "confirmed": False}]})
    restored = s.agents["writer"].restore()
    assert restored["owed"] == ["T900"]
    intent = restored["interrupted"]["intents"][0]
    assert intent["asked_world"] and intent["already_happened"] is True
    s.memory.write_journal("writer", {"run": "r901-writer", "task": "T901", "intents": [
        {"tool": "workspace.write", "args": {"name": "brief.md", "text": "never written"},
         "confirmed": False}]})
    assert s.agents["writer"].restore()["interrupted"]["intents"][0]["already_happened"] is False


def test_regression_outside_the_permitted_range_is_a_failed_check(tmp_path):
    proj = copy_example(tmp_path)
    # a seeded case the bound definition (two points, no coverage rule) cannot pass
    edit_yaml(proj.parent / "regression" / "seed.yaml", lambda d: d["cases"].append(
        {"id": "seed-three-notes", "goal": d["cases"][0]["goal"], "corpus": "materials",
         "criteria": ["C2"]}))
    edit_yaml(proj, lambda d: d["lifecycle"].update(improve_n=1, revise_max=1))
    s, lines = build(proj, tmp_path / "state")
    s.run()
    assert any("regression (selected and run by Runtime): 1/2" in ln for ln in lines)
    writer = [p for p in _probes(s) if p["agent"] == "writer"][0]
    assert writer["eval_result"]["checks"]["REG"] == "fail"
    assert writer["status"] == "partial"


def test_regression_cases_are_selected_by_runtime(ran):
    s, _, _ = ran
    cases = s.runtime.select_cases(s.memory, s.seed_source, s.caselaw_source)
    assert [c["id"] for c in cases][0] == "seed-wal-two-notes"
    assert any(c["id"].startswith("caselaw-") for c in cases)


# ---------------------------------------------------------------- C


def test_disagreement_is_traced_and_same_family_agreement_is_correlated(ran):
    s, _, _ = ran
    res = s.contact.compare("T-x", [
        {"agent": "writer", "family": "stub", "checks": {"C1": "pass", "C2": "pass"}},
        {"agent": "checker", "family": "stub", "checks": {"C1": "pass", "C2": "fail"}}],
        rerun=lambda: {"C2": "fail"})
    (trace,) = res["conflicts"]
    assert trace.criterion == "C2" and trace.rerun_preserved is True
    assert {j["conclusion"] for j in trace.judges} == {"pass", "fail"}
    assert res["agreements"][0]["evidence"] == "correlated"


def test_a_manager_led_run_records_same_family_agreement_as_correlated(ran):
    s, lines, out = ran
    assert out.status == "delivered"
    got = [a for a in s.contact.agreements if a["agents"] == ["writer", "checker"]]
    assert got and all(a["evidence"] == "correlated" for a in got)
    assert any("[C coordinator] agreement on" in ln and "recorded as correlated evidence (I-16)" in ln
               for ln in lines)


def test_an_evaluator_that_cannot_test_a_criterion_abstains_and_the_human_is_asked(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj, lambda d: d["lifecycle"].update(improve_n=1))
    edit_yaml(proj.parent / "agents" / "checker.yaml",               # C2's instrument is not bound
              lambda d: d["hurm"]["tooluse"]["allow"].remove("check.coverage"))
    s, lines = build(proj, tmp_path / "state")
    asked, adjudicate = [], s.human.adjudicate

    def recorded(trace):
        asked.append(trace)
        return adjudicate(trace)
    s.human.adjudicate = recorded
    out = s.run()
    assert any("[A checker]" in ln and "C2:abstain" in ln and "verdict ABSTAIN" in ln for ln in lines)
    assert {"criterion": "verdict", "verdict": "abstain"} in asked
    assert out.status == "partial" and out.evidence.error_class == "eval.not_accepted"   # not delivered


def test_assignment_needs_a_receipt(ran):
    s, _, _ = ran
    assert s.contact.receipts and all(r.admission_confirmed for r in s.contact.receipts)
    from satec.engine.records import Assignment
    bad = Assignment("T-bad", "coordinator", "checker", "task", "g", ["C1"])
    r = s.agents["checker"].iface.admit(bad)
    assert not r.admission_confirmed and "admits 'candidate'" in r.note


def test_uncalibrated_judge_has_no_veto_and_the_human_adjudicates(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "reference" / "calibration.yaml",
              lambda d: d["cases"][0].update(human_label="fail"))
    s, lines = build(proj, tmp_path / "state", script={"adjudicate": "uphold_rejection"})
    s.run()
    assert any("veto NOT granted" in ln for ln in lines)
    assert any(d["point"].startswith("adjudicate") for d in s.human.decisions)


def test_commutation_never_writes_without_the_receivers_gate(tmp_path):
    """The protocol is a prototype choice (tests/test_extensions.py covers it). What must hold
    whatever the protocol: nothing is exchanged when the two sides hold the same method."""
    from satec.engine.interaction import Commutation
    s, _ = build(EXAMPLE / "project.yaml", tmp_path / "state")
    x = Commutation()
    assert x.receive(s, x.offer(s, "definitions", "summarize"), via="evolver") is None
    assert s.gate.records == []


# ---------------------------------------------------------------- project file swaps the system


def test_a_different_project_file_is_a_different_system(tmp_path):
    s, lines = build(SOLO / "project.yaml", tmp_path / "state")
    out = s.run()
    assert out.status == "delivered"
    assert list(s.agents) == ["solo"] and s.agents["solo"].role.name == "worker"
    assert "[tides:2]" in out.artifact["text"] and "[spring-tides:2]" in out.artifact["text"]
    assert out.verdict.summary()["checks"] == {"C1": "pass", "C2": "pass"}


def test_example_project_passes_the_framework_checker():
    for proj in (EXAMPLE / "project.yaml", SOLO / "project.yaml"):
        r = subprocess.run([sys.executable, str(REPO / "tools" / "check_samples.py"), "--strict",
                            str(proj)], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr


def test_expected_output_matches_a_fresh_run():
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli(["run", str(EXAMPLE / "project.yaml")])
    assert code == 0
    want = (EXAMPLE / "expected-output.txt").read_text()
    assert mask(buf.getvalue()) == mask(want)


def mask(text: str) -> str:
    text = re.sub(r"elapsed: [\d.]+", "elapsed: <t>", text)
    text = re.sub(r"dur [\d.]+s", "dur <t>s", text)
    text = re.sub(r"'time': [\d.e-]+", "'time': <t>", text)
    text = re.sub(r"state dir: .*", "state dir: <dir>", text)
    return text


# ---------------------------------------------------------------- failure paths


def _deny(tool):
    return lambda d: d["hurm"]["tooluse"].update(
        allow=[t for t in d["hurm"]["tooluse"]["allow"] if t != tool])


def test_a_blocked_worker_becomes_the_orchestrators_blocker(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "agents" / "writer.yaml", _deny("workspace.write"))
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    assert out.status == "blocked"
    assert "writer returned blocked" in out.artifact["blockers"][0]
    assert "workspace.write" in out.artifact["blockers"][0]


def test_a_blocked_evaluator_leaves_partial_work_not_a_verdict(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "agents" / "checker.yaml", _deny("workspace.read"))
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    assert out.status == "blocked"
    assert any("no verdict from checker" in b for b in out.artifact["blockers"])
    assert out.artifact["partial"]["text"]              # the unjudged brief is kept, marked partial


def test_an_unexpected_tool_error_is_a_recorded_stop(tmp_path):
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state")

    def boom(ctx, doc):
        raise RuntimeError("disk error")
    s.registry.tools["corpus.read"].fn = boom
    out = s.run()
    assert out.status == "blocked"
    writer = [p for p in _probes(s) if p["agent"] == "writer"]
    assert writer and writer[0]["error_class"] == "error.unhandled"
    assert any(c["tool"] == "corpus.read" and c["status"] == "error" for c in writer[0]["tool_calls"])


def test_a_stop_before_the_entry_agents_create_is_recorded(tmp_path):
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state", stop_at=("coordinator:create",))
    out = s.run()
    assert out.status == "no_output" and out.error_class == "human.stop"
    assert [(p["agent"], p["no_output"]) for p in _probes(s)] == [("coordinator", True)]


def test_a_create_refusal_at_the_entry_agent_is_recorded_and_still_raised(tmp_path):
    s, lines = build(EXAMPLE / "project.yaml", tmp_path / "state", provider=StubProvider("0.2"))
    with pytest.raises(BindingError):
        s.run()
    assert [(p["agent"], p["error_class"]) for p in _probes(s)] == [("coordinator", "create.refused")]


def _case_law_read_only(d):
    for src in d["hurm"]["memory"]["sources"]:
        if src["id"] == "case-law":
            src["write"] = "none"
    d["input"]["scope"]["may_write"].remove("case-law")


@pytest.mark.parametrize("edit", [_case_law_read_only, lambda d: d["prototype"].pop("case_law")],
                         ids=["case-law read-only", "no case-law source"])
def test_adoption_is_all_or_nothing(tmp_path, edit):
    proj = copy_example(tmp_path)
    edit_yaml(proj, edit)
    s, lines = build(proj, tmp_path / "state")
    s.run()
    assert s.memory.definition("definitions", "summarize")["version"] == "v1"
    assert len(s.memory.definition_history("definitions", "summarize")) == 1
    assert [r["outcome"] for r in s.gate.records] == ["refused: case law cannot be recorded"]


def test_case_law_outside_the_proposers_authority_is_not_written(tmp_path):
    proj = copy_example(tmp_path)
    edit_yaml(proj.parent / "agents" / "evolver.yaml",
              lambda d: d["hurm"]["memory"]["write"].update(items=["definitions"]))
    s, lines = build(proj, tmp_path / "state")
    s.run()
    assert s.memory.read_state("case-law", "cases") is None
    assert s.memory.definition("definitions", "summarize")["version"] == "v1"
    assert [r["outcome"] for r in s.gate.records] == ["sent to owner"]


def test_a_stopped_run_leaves_its_task_owed_and_the_next_create_sees_it(tmp_path):
    proj = copy_example(tmp_path)

    def tight(d):
        for ln in d["input"]["budget"]["lines"]:
            if ln["dimension"] == "attempts":
                ln["warning"], ln["hard_cap"] = 1, 2
    edit_yaml(proj, tight)
    s, lines = build(proj, tmp_path / "state")
    out = s.run()
    assert out.status != "delivered" and out.error_class == "budget.hard_cap"
    owed = s.memory.read_state("restore-point", "coordinator")["owed"]
    assert len(owed) == 1 and owed[0]["status"] == out.status
    assert s.memory.read_state("restore-point", "writer")["owed"] == []      # it delivered
    s2, lines2 = build(proj, tmp_path / "state")
    assert s2.agents["coordinator"].restore()["owed"] == [owed[0]["task"]]


def test_the_checker_refuses_a_citation_the_essays_do_not_have():
    sys.path.insert(0, str(REPO / "tools"))
    import check_samples as cs
    heads = {"P1": cs.essay_headings("### 1. Survival\n### 5. C\n"),
             "P2": cs.essay_headings("### Step 3: Separate the support, then formalize it\n"
                                     "#### Budget as guidance and boundary\n")}
    part3 = ("| # | ID | Label | Symptom | Fixes |\n|---|---|---|---|---|\n"
             "| 1 | `INC-dead-worker` | Runtime | A worker that died | Yes |\n"
             "| 2 | `INC-old-rows` | Memory | Old rows | No |\n\n"
             "## 1. A worker that died\n\n## 2. Old rows\n")
    incidents, errors = cs.essay_incidents(part3)
    assert errors == [] and incidents == {"INC-dead-worker": (1, "A worker that died"),
                                          "INC-old-rows": (2, "Old rows")}
    ok = "P1 §Survival (tiers), P1 §C, P2 §Step 3 (locks), P2 §Budget; P3 INC-old-rows, INC-dead-worker"
    assert cs.source_errors(ok, heads, incidents) == []
    bad = cs.source_errors("P1 §Survive, P2 §Step 5, P3 INC-old-row, P3 #1, Part 3 #2", heads,
                           incidents)
    assert [b.split(":")[0] for b in bad] == ["P1 §Survive", "P2 §Step 5", "P3 #1", "Part 3 #2",
                                              "INC-old-row"]
    # the order may change and the IDs still hold; a title that drifts from its heading does not
    swapped = part3.replace("| 1 | `INC-dead-worker`", "| 2 | `INC-dead-worker`").replace(
        "| 2 | `INC-old-rows`", "| 1 | `INC-old-rows`").replace(
        "## 1. A worker that died\n\n## 2. Old rows", "## 1. Old rows\n\n## 2. A worker that died")
    assert cs.essay_incidents(swapped)[1] == []
    assert cs.source_errors(ok, heads, cs.essay_incidents(swapped)[0]) == []
    drifted = cs.essay_incidents(part3.replace("## 2. Old rows", "## 2. Old rows, again"))[1]
    assert any("INC-old-rows" in e for e in drifted)
    assert any("Old rows, again" in e for e in drifted)
    assert cs.check_sources() == []                    # the repository itself is clean


# ---------------------------------------------------------------- helpers


def _probes(s):
    import json
    p = s.runtime.dir / "probes.jsonl"
    return [json.loads(ln) for ln in p.read_text().splitlines()]


def _ctx(s):
    from satec.engine.records import Assignment
    agent = s.agents["coordinator"]
    a = Assignment("T-test", "owner", "coordinator", "goal", s.project.goal, ["C1"])
    rec = agent.create(a)
    return core.StageContext(agent, rec, a)


def test_methods_table_names_one_method_per_role_and_stage():
    # prompt_step / check_reply: what a JSON project file's agents bind (satec/flow.py);
    # run_plan / check_plan: the one agent of a file it runs alone
    assert set(methods.ACT) == {"produce", "judge", "coordinate", "propose", "prompt_step", "run_plan"}
    assert set(methods.EVAL) == {"check_criteria", "check_judgment", "check_combined",
                                 "compare_baseline", "check_reply", "check_plan"}
