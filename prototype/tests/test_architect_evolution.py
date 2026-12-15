"""The architect's own Evolution (docs/architect.md §4.7), on recorded replies only: no test makes a
live model call. The architect's runs that were sent back are its candidates; the Evolver may
replace its prompt files only (A1 to A4 and architect_tools.py are its definition of done); every
such change is tried live, under the Budget lines of that target ($5.00), with the owner's
recorded answers at each judgment point, and only when the candidate ran on the architect's model."""
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from satec import execjson
from satec.flow import run

HERE = Path(__file__).resolve().parents[1]
ARCH, EVO = HERE / "architect", HERE / "evolver"
sys.path.insert(0, str(EVO))
import evolver_tools  # noqa: E402
from evolver_tools import ARCHITECT  # noqa: E402

SONNET = execjson.load(ARCH / "project.json")["hurm"]["runtime"]["clients"][0]["model"]
FIRST = {"A person wants a system built": "architect.questions", "Write the project package for this system": "architect.write",
         "This project package describes a system you wrote": "architect.criteria"}


@pytest.fixture(autouse=True)
def _no_live_model(monkeypatch):
    monkeypatch.setattr(evolver_tools, "_live_clients",
                        lambda doc: {c["id"]: execjson.ReplayClient(c["id"], {}) for c in doc["hurm"]["runtime"]["clients"]})
    monkeypatch.setattr(evolver_tools, "_sandbox", lambda argv, root: list(argv))


class Live:
    """Stands for the architect's live client: recorded replies, picked by the prompt's first line
    (a live client is not told the step), on a named model. Not a ReplayClient, so a run that is
    sent back is kept as a candidate."""

    def __init__(self, name, table, model=SONNET):
        self.name, self.model = name, model
        self.table = {k: list(v) if isinstance(v, list) else [v] for k, v in table.items()}

    async def generate(self, prompt, system=None, temperature=None):
        key = next(k for start, k in FIRST.items() if prompt.startswith(start))
        reply = self.table[key].pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)

    def get_stats(self):
        return {"model": self.model}


def case(name):
    return json.loads((ARCH / "cases" / f"{name}.json").read_text())


def live_run(tmp_path, name, model=SONNET):
    """A live architect run on a case's replies and answers, with a state directory: its candidate."""
    c = case(name)
    out = run(execjson.load(ARCH / "project.json"), repo=ARCH, state_dir=tmp_path / "state",
              clients={"model-architect": Live("model-architect", c["replay"]["model-architect"], model)},
              variables={"idea": c["idea"], "workdir": str(tmp_path / "work")}, answers=c["answers"])
    found = sorted((tmp_path / "state" / "evolution" / "candidates").glob("*.json"))
    return out, (json.loads(found[0].read_text()) if found else None), (found[0] if found else None)


def proposal(files, meta=None):
    meta = meta or {"change": "the write prompt asks for checks that refuse every fail example", "why": "A3 "
                    "refused the run", "expect": {"accepted": True, "model_calls": 3}, "live_trial": True}
    fence = lambda t: "`" * max([3] + [len(m) + 1 for m in re.findall(r"`{3,}", t)])  # noqa: E731
    return json.dumps(meta) + "\n---\n" + "\n".join(f"File: {n}\n{fence(t)}\n{t}{fence(t)}\n"
                                                    for n, t in files.items())


def changed_write():
    text = (ARCH / "prompts" / "write.md").read_text()
    return text.replace("- Give a known-good file for every artifact,",
                        "- Before you reply, check each check against each example you will show.\n"
                        "- Give a known-good file for every artifact,", 1)


def accepting(times, q1=None):
    """The live trial's model: the accepted case's replies, TIMES over. Q1: the words its Answers
    line quotes for q1, when the run's own answer to q1 is another case's (the recorded words are
    from accepted-first-round's answer)."""
    table = case("accepted-first-round")["replay"]["model-architect"]
    swap = (lambda v: v.replace('("the first charge")', f'("{q1}")') if isinstance(v, str) else v) if q1 else (lambda v: v)
    return {k: [swap(x) for x in (v if isinstance(v, list) else [v])] * times for k, v in table.items()}


def test_runs_that_were_sent_back_are_candidates_and_say_by_whom(tmp_path):
    out, cand, _ = live_run(tmp_path / "a", "miscalibrated-refused")
    assert not execjson.accepted(out)
    assert (cand["accepted"], cand["sent_back_by"], cand["models"]) == (False, ["itself"], {"model-architect": SONNET})
    assert {a["choice"] for a in cand["answers"]["criteria"]} == {"approve"}
    out, cand, _ = live_run(tmp_path / "b", "refused-then-approved")
    assert execjson.accepted(out) and cand["accepted"] and cand["rounds"] == 2
    assert cand["sent_back_by"] == ["owner"] and cand["why"].startswith("a live run accepted after 1 of its 2")
    assert [a["choice"] for a in cand["answers"]["criteria"]] == ["reject", "approve"]
    _, cand, _ = live_run(tmp_path / "c", "accepted-first-round")
    assert cand is None                                      # accepted, nothing sent back: no candidate


def test_a_prompt_change_passes_on_replay_only_as_far_as_a_live_trial(tmp_path):
    _, _, path = live_run(tmp_path, "miscalibrated-refused")
    t = evolver_tools._replay_part(str(tmp_path / "trial"), str(ARCH), proposal({"prompts/write.md": changed_write()}),
                                   str(path), str(ARCH))
    assert t["target"] == ARCHITECT and t["definition_unchanged"] and t["needs_live_trial"], t["failed"]
    assert len(t["failed"]) == 1 and t["failed"][0].startswith(evolver_tools.REPLAY_ONLY)
    assert t["cases"] == sorted(p.stem for p in (ARCH / "cases").glob("*.json"))
    made = json.loads((Path(t["dir"]) / "project.json").read_text())
    assert "check each check against each example" in made["prompts"]["texts"]["architect.write"]["text"]
    assert list(t["files"]) == ["prompts/write.md"] and "+- Before you reply" in t["diff"]
    assert (ARCH / "prompts" / "write.md").read_text() != changed_write()        # the architect is untouched


@pytest.mark.parametrize("files,why", [
    ({"architect_tools.py": "def built_ok(run):\n    return {'passed': True}\n"}, "under prompts/ only"),
    ({"prompts/new.md": "a new prompt\n"}, "under prompts/ only"),
    ({"prompts/write.md": (ARCH / "prompts" / "write.md").read_text()}, "leaves every prompt file as it is"),
])
def test_a_change_beyond_the_prompts_is_sent_back(tmp_path, files, why):
    _, _, path = live_run(tmp_path, "miscalibrated-refused")
    t = evolver_tools._replay_part(str(tmp_path / "trial"), str(ARCH), proposal(files), str(path), str(ARCH))
    assert not t["needs_live_trial"] and any(why in f for f in t["failed"]), t["failed"]


def test_the_architect_s_live_trial_has_its_own_budget_lines():
    lines = execjson.load(EVO / "project.json")["input"]["budget"]["lines"]
    assert evolver_tools.live_rule(lines) == {"runs": 3, "cap_usd": 0.10, "accepted": 3}
    assert evolver_tools.live_rule(lines, ARCHITECT) == {"runs": 3, "cap_usd": 5.00, "accepted": 3}


def _trial_live(tmp_path, monkeypatch, cand, times=3, q1=None):
    """The live part alone, on the architect as it is (the changed prompts do not matter to
    recorded replies), with a model that accepts in one round."""
    monkeypatch.setattr(evolver_tools, "_live_clients",
                        lambda doc: {"model-architect": execjson.ReplayClient("model-architect", accepting(times, q1),
                                                                              model=SONNET)})
    return evolver_tools.live_trial(tmp_path / "live", ARCH, cand, ARCH, {"runs": 3, "cap_usd": 5.0, "accepted": 3},
                                         ARCHITECT)


def test_three_runs_accepted_with_the_owner_s_recorded_answers_are_a_gain(tmp_path, monkeypatch):
    _, cand, _ = live_run(tmp_path, "miscalibrated-refused")
    got = _trial_live(tmp_path, monkeypatch, cand)
    assert got["gain"], got
    assert [(r["accepted"], r["rounds"], r["calls"]) for r in got["runs"]] == [(True, 1, 3)] * 3
    # the owner was not asked: each point got the candidate's answer, written as the question was
    asked = sorted((tmp_path / "live" / "run-1" / "state" / "human").glob("*.answer.json"))
    assert [json.loads(a.read_text())["choice"] for a in asked] == ["answered", "approve"]


def test_with_no_recorded_answer_left_the_point_is_passed_for_the_trial_only(tmp_path, monkeypatch):
    _, cand, _ = live_run(tmp_path, "miscalibrated-refused")
    cand["answers"]["details"] = []
    got = _trial_live(tmp_path, monkeypatch, cand)
    assert got["gain"] and got["trial_only"] == ["details"], got
    assert all(r["trial_only"] == ["details"] for r in got["runs"])
    assert "nothing in it is an approval" in got["owner_judges"]


@pytest.mark.parametrize("name,change,why", [
    ("miscalibrated-refused", lambda c: c["models"].update({"model-architect": "claude-haiku-5-5"}),
     "the candidate's model is not the system's"),
    ("miscalibrated-refused", lambda c: c.pop("models"), "does not say which model"),
])
def test_a_candidate_a_live_trial_cannot_speak_for_is_refused_before_any_run(tmp_path, monkeypatch, name, change, why):
    _, cand, _ = live_run(tmp_path, name)
    change(cand)
    got = _trial_live(tmp_path, monkeypatch, cand)
    assert not got["gain"] and got["runs"] == [] and why in got["why"], got["why"]


def test_with_no_sandbox_no_live_run_is_made(tmp_path, monkeypatch):
    _, cand, _ = live_run(tmp_path, "refused-then-approved")
    monkeypatch.setattr(evolver_tools, "_sandbox", lambda argv, root: None)
    got = _trial_live(tmp_path, monkeypatch, cand)
    assert got["runs"] == [] and "no sandbox on this machine" in got["why"]


def test_a_run_only_the_owner_sent_back_is_tried_with_its_rejection_passed_for_the_trial_only(tmp_path, monkeypatch):
    """Limit 2: the owner's recorded rejection used to come back in every trial run."""
    _, cand, _ = live_run(tmp_path, "refused-then-approved")
    assert cand["sent_back_by"] == ["owner"] and cand["rounds"] == 2
    got = _trial_live(tmp_path, monkeypatch, cand, q1="no")          # that case's own answer to q1
    assert got["gain"], got
    assert [(r["accepted"], r["rounds"], r["trial_only"]) for r in got["runs"]] == [(True, 1, ["criteria"])] * 3
    assert got["owner_said"] == ["criteria: say what happens to the second request's response"]
    assert "criteria" in got["owner_judges"]
    shown = [q for r in got["runs"] for q in r["questions"] if q["point"] == "criteria"]
    assert len(shown) == 3                                    # what each run would have put to the owner


def test_a_trial_needing_the_same_rounds_as_the_owner_s_is_no_gain(tmp_path, monkeypatch):
    _, cand, _ = live_run(tmp_path, "refused-then-approved")
    cand["rounds"] = 1
    got = _trial_live(tmp_path, monkeypatch, cand, q1="no")          # that case's own answer to q1
    assert not got["gain"] and "no gain" in got["why"]


def test_an_architect_run_with_no_approved_criteria_is_tried_on_its_build(tmp_path, monkeypatch):
    """Limit 3: the build failed in every round, so the owner approved no criteria."""
    _, cand, _ = live_run(tmp_path, "broken-package-refused")
    assert not cand["accepted"] and not (cand["answers"].get("criteria") or [])
    got = _trial_live(tmp_path, monkeypatch, cand)
    assert got["gain"] and got["trial_only"] == ["criteria"], got
    assert all(r["accepted"] and r["trial_only"] == ["criteria"] for r in got["runs"])


def test_a_trial_only_answer_is_no_approval_outside_a_trial(tmp_path, monkeypatch):
    sys.path.insert(0, str(ARCH))
    import architect_tools
    monkeypatch.delenv("SATEC_TRIAL_RUN", raising=False)
    passed = evolver_tools.trial_only({"on_timeout": "freeze"})
    run_ = {"approval": passed, "build": {"ok": True}}
    assert architect_tools.criteria_approved(run_)["passed"] is False
    pkg = tmp_path / "p"
    shutil.copytree(HERE / "examples" / "packages" / "dupcharge", pkg)
    architect_tools.with_approver(pkg, passed)
    assert json.loads((pkg / "project.json").read_text())["human"]["criteria_approved_by"] is None
    monkeypatch.setenv("SATEC_TRIAL_RUN", "1")
    assert architect_tools.criteria_approved(run_)["trial_only"] is True


def test_the_trial_keeps_each_answer_with_the_questions_it_answered():
    cand = case("refused-then-approved")
    cand = {"answers": cand["answers"], "replay": cand["replay"]}
    got = evolver_tools.trial_answers(cand, execjson.load(ARCH / "project.json"), ARCHITECT)
    first = got["details"][0]
    assert first["answers"] == {"q1": "no", "q2": "default"}
    assert [q["id"] for q in first["asked_then"]] == ["q1", "q2"] and "default" in first["asked_then"][1]
    assert got["criteria"][0]["trial_only"] and got["criteria"][1] == {"choice": "approve", "by": "owner"}
    assert got["details"][1]["choice"] == "rule" and got["details"][1]["trial_only"]


def test_a_built_system_s_candidate_on_another_model_is_not_tried_live(tmp_path):
    from satec.build import build
    built = tmp_path / "built"
    assert build(HERE / "examples" / "packages" / "storefront-sale", built)["built"]
    got = evolver_tools.live_trial(tmp_path / "live", built, {"files": {}, "models": {
        "model-pricer": "claude-sonnet-5-5", "model-copywriter": "claude-haiku-5-5", "model-reviewer": "claude-haiku-5-5"}},
        built, {"runs": 3, "cap_usd": 0.10, "accepted": 3})
    assert got["runs"] == [] and "model-pricer ran on claude-sonnet-5-5" in got["why"]


def test_an_accepted_candidate_needs_fewer_rounds_for_a_gain(tmp_path, monkeypatch):
    _, cand, _ = live_run(tmp_path, "miscalibrated-refused")
    cand.update(accepted=True, rounds=1, sent_back_by=["itself"])
    got = _trial_live(tmp_path, monkeypatch, cand)
    assert not got["gain"] and len(got["runs"]) == 1 and "no gain" in got["why"]


def test_the_evolver_tries_a_prompt_change_live_and_puts_it_to_the_owner(tmp_path, monkeypatch):
    _, _, path = live_run(tmp_path, "miscalibrated-refused")

    class Priced(execjson.ReplayClient):
        cost_usd = 0.0

        async def generate(self, prompt, system=None, temperature=None):
            self.cost_usd += 0.20
            return await super().generate(prompt, system, temperature)
    monkeypatch.setattr(evolver_tools, "_live_clients",
                        lambda doc: {"model-architect": Priced("model-architect", accepting(3), model=SONNET)})
    evo = {"model-evolver": execjson.ReplayClient("model-evolver",
                                                  {"evolver.propose": [proposal({"prompts/write.md": changed_write()})]})}
    out = run(execjson.load(EVO / "project.json"), clients=evo, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(ARCH), "candidate": str(path), "built": str(ARCH),
                         "workdir": str(tmp_path / "trial")}, answers={"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["lifecycle"]["status"] == "delivered", out["lifecycle"]
    trial = out["payload"]["trial"]
    assert trial["ok"] and trial["live"]["gain"] and trial["live"]["rule"]["cap_usd"] == 5.0
    assert round(trial["live"]["spent_usd"], 2) == 1.80 and len(trial["live"]["runs"]) == 3
    inputs = evo["model-evolver"].calls[0]["prompt"]
    assert "the architect's prompts" in inputs and "sent_back_by" in inputs


def _arch_copy(tmp_path):
    arch = tmp_path / "architect"
    shutil.copytree(ARCH, arch, ignore=shutil.ignore_patterns("__pycache__", "cases"))
    return arch


def _approved(tmp_path):
    _, _, path = live_run(tmp_path, "miscalibrated-refused")
    t = evolver_tools._replay_part(str(tmp_path / "trial"), str(ARCH), proposal({"prompts/write.md": changed_write()}),
                                   str(path), str(ARCH))
    return {"lifecycle": {"status": "delivered"},
            "payload": {"trial": t, "approval": {"choice": "approve", "by": "owner"}}}


def test_adopt_writes_the_approved_prompt_then_remakes_and_tests(tmp_path, monkeypatch):
    arch, result = _arch_copy(tmp_path), _approved(tmp_path)
    seen = []
    monkeypatch.setattr(evolver_tools, "_remake_and_test", lambda a: (seen.append(a), (True, ""))[1])
    got = evolver_tools.adopt(result, arch, None)
    assert got["adopted"] and seen == [arch] and got["files"] == ["prompts/write.md"]
    assert (arch / "prompts" / "write.md").read_text() == changed_write()
    assert (arch / "prompts.before-evolve" / "write.md").read_text() == (ARCH / "prompts" / "write.md").read_text()


def test_adopt_puts_the_old_prompts_back_when_the_architect_s_tests_fail(tmp_path, monkeypatch):
    arch, result = _arch_copy(tmp_path), _approved(tmp_path)
    monkeypatch.setattr(evolver_tools, "_remake_and_test", lambda a: (False, "test_architect: 1 failed"))
    got = evolver_tools.adopt(result, arch, None)
    assert not got["adopted"] and "1 failed" in got["failed"]
    assert (arch / "prompts" / "write.md").read_text() == (ARCH / "prompts" / "write.md").read_text()
    assert (arch / "project.json").read_text() == (ARCH / "project.json").read_text()


def test_adopt_refuses_a_prompt_file_that_is_not_the_one_approved(tmp_path, monkeypatch):
    arch, result = _arch_copy(tmp_path), _approved(tmp_path)
    tried = Path(result["payload"]["trial"]["dir"]) / "prompts" / "write.md"
    tried.write_text(tried.read_text() + "one more line\n")
    with pytest.raises(ValueError, match="not the file that was tried and approved"):
        evolver_tools.adopt(result, arch, None)
    assert (arch / "prompts" / "write.md").read_text() == (ARCH / "prompts" / "write.md").read_text()


def test_adopt_refuses_when_the_architect_s_prompts_moved_since_the_trial(tmp_path, monkeypatch):
    arch, result = _arch_copy(tmp_path), _approved(tmp_path)
    monkeypatch.setattr(evolver_tools, "_remake_and_test", lambda a: (True, ""))
    criteria = arch / "prompts" / "criteria.md"                   # another prompt, changed after the trial
    criteria.write_text(criteria.read_text() + "One more rule.\n")
    with pytest.raises(ValueError) as refused:
        evolver_tools.adopt(result, arch, None)
    said = str(refused.value)
    assert said.startswith("not adopted: prompts/criteria.md changed since the trial")
    assert f"--var doc={arch} " in said and "--var candidate=" in said
    assert (arch / "prompts" / "write.md").read_text() == (ARCH / "prompts" / "write.md").read_text()


def test_a_delivered_system_the_owner_finds_wrong_is_a_correction_against_the_architect_s_run(tmp_path, monkeypatch):
    from satec.correct import correct, counted, runs
    out, cand, _ = live_run(tmp_path, "accepted-first-round")
    assert execjson.accepted(out) and cand is None
    state = tmp_path / "state"
    assert [counted(r) for _, r in runs(state)] == [True]
    real = tmp_path / "charge-log.txt"
    real.write_text("a retried request was charged twice on 12-03\n")
    _, path = correct(execjson.load(ARCH / "project.json"), state, "1", "owner",
                      "the delivered system still charges twice when the retry comes after a timeout",
                      inputs=[f"charge-log.txt={real}"])
    assert [counted(r) for _, r in runs(state)] == [False]
    corrected = json.loads(path.read_text())
    assert corrected["answers"]["criteria"][0]["choice"] == "approve" and corrected["models"]["model-architect"] == SONNET
    monkeypatch.setattr(evolver_tools, "_live_clients",
                        lambda doc: {"model-architect": execjson.ReplayClient("model-architect", accepting(3),
                                                                              model=SONNET)})
    evo = {"model-evolver": execjson.ReplayClient("model-evolver",
                                                  {"evolver.propose": [proposal({"prompts/write.md": changed_write()})]})}
    out = run(execjson.load(EVO / "project.json"), clients=evo, repo=EVO, state_dir=tmp_path / "evo-state",
              variables={"doc": str(ARCH), "candidate": str(path), "built": str(ARCH),
                         "workdir": str(tmp_path / "trial")}, answers={"adopt": [{"choice": "approve", "by": "owner"}]})
    assert out["lifecycle"]["status"] == "delivered", out["lifecycle"]
    assert "charges twice when the retry comes after a timeout" in evo["model-evolver"].calls[0]["prompt"]
    trial = out["payload"]["trial"]
    assert trial["correction"]["note"].startswith("the delivered system still charges twice")
    live = trial["live"]
    assert live["gain"] and "prove nothing on their own" in live["owner_judges"]
    # what each live run would have put to the owner: the criteria, and who supplies each data file
    shown = [q for r in live["runs"] for q in r["questions"] if q["point"] == "criteria"]
    assert len(shown) == 3 and all("data_files" in q["shown"] and "charge.py" in q["shown"] for q in shown)
