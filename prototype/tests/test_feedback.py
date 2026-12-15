"""Feedback a worker and an owner can act on: a failing check's message reaches the worker whole;
the "none yet" case tests the rendered feedback, not the prompt's own words; a tool's arguments
bind to the right parameters when a step leaves one out; a live trial run keeps why each round
was sent back; and `satec correct` exits non-zero when it files nothing."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from satec.build import build
from satec.engine.boundary import CHECK_CHARS

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pkgtext import edit, put, text  # noqa: E402


def _tools(built, name):
    spec = importlib.util.spec_from_file_location(f"feedback_{name}", built / f"{name}_built_tools.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _checks_failing_with(tmp_path, message):
    built = HERE / "examples" / "built" / "dupcharge"
    tools = _tools(built, "dupcharge")
    work = tmp_path / "work"
    work.mkdir()
    (work / tools.CHECKS).write_text(
        "import unittest\n\nclass T(unittest.TestCase):\n    def test_lines(self):\n"
        f"        self.assertTrue(False, {message!r})\n")
    return tools.run_checks(str(work))


def test_a_failing_check_s_message_reaches_the_worker_whole(tmp_path):
    lines = "reply.md must hold these lines, in order:\n- 订单 A1023 已于 12-03 发货\n- 可以退货，期限 7 天"
    got = _checks_failing_with(tmp_path, lines)
    error = got["failed"][0]["error"]
    assert error.startswith("AssertionError: ") and "- 订单 A1023 已于 12-03 发货" in error and "期限 7 天" in error
    assert "- 可以退货，期限 7 天" in got["summary"]


def test_a_long_message_is_clipped_at_the_stated_size(tmp_path):
    got = _checks_failing_with(tmp_path, "x" * (CHECK_CHARS * 2))
    error = got["failed"][0]["error"]
    assert error.endswith(f"(clipped at {CHECK_CHARS} characters)") and len(error) < CHECK_CHARS + 60


def test_none_yet_in_the_prompt_s_own_words_does_not_fail_the_feedback_case(tmp_path):
    def own_words(root, index):
        prompt = root / "prompts" / "fixer.md"
        prompt.write_text(prompt.read_text() + "\nIf the checks above say none yet, this is your first attempt.\n")
    pkg = put(edit(text("dupcharge"), own_words), tmp_path / "dupcharge")
    r = build(pkg, tmp_path / "built")
    row = next(x for x in r["regression"] if x[0] == "revise-then-known-good")
    assert row[1], row


def test_a_tool_s_arguments_bind_by_name_after_one_the_step_leaves_out():
    from satec.flow import python_tool
    entry = {"tool": "t", "mode": "observe", "contract": None, "readback": {"when": "none", "ref": None},
             "entrypoint": {"ref": "feedback_target:f"},
             "parameters": [{"name": n, "keyword_only": False} for n in ("workdir", "doc", "approval", "idea")]}
    module = type(sys)("feedback_target")
    module.f = lambda workdir, doc, approval=None, idea="": {"approval": approval, "idea": idea}
    sys.modules["feedback_target"] = module
    got = python_tool(entry, HERE).fn(None, workdir="w", doc="d", idea="我们的想法")
    assert got == {"approval": None, "idea": "我们的想法"}


def test_the_owner_reads_the_data_files_in_the_language_of_the_idea(tmp_path):
    from satec import execjson
    from satec.flow import run
    arch = HERE / "architect"
    c = json.loads((arch / "cases" / "accepted-first-round.json").read_text())
    run(execjson.load(arch / "project.json"), repo=arch, state_dir=tmp_path / "state",
        clients={n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()},
        variables={"idea": "我们的结账在重试时会重复扣款，修好它", "workdir": str(tmp_path / "work")}, answers=c["answers"])
    q = next(json.loads(p.read_text()) for p in (tmp_path / "state" / "human").glob("*-criteria.question.json"))
    assert q["question"]["data_files"][0].startswith("charge.py：系统的产出")


def test_a_refused_live_run_says_why_from_its_rounds():
    sys.path.insert(0, str(HERE / "evolver"))
    from evolver_tools import _why_refused
    run = {"verdict": None, "round_log": [
        {"route": "revise", "failed": {"A1": "regression case revise-then-known-good: worker call 2 shows ..."}},
        {"route": "stop", "failed": {"A1": "index check: the index: unknown key files"}}]}
    assert _why_refused(run) == "stop, round 2: A1: index check: the index: unknown key files"
    assert _why_refused({"verdict": {"route": "revise", "notes": "C1: too long"}}) == "revise: C1: too long"


def test_correct_exits_non_zero_when_it_files_nothing(tmp_path):
    done = subprocess.run([sys.executable, "-m", "satec", "correct", str(HERE / "architect" / "project.json"), "1",
                           "--state", str(tmp_path), "--by", "nobody", "--note", "x"],
                          cwd=HERE, capture_output=True, text=True)
    assert done.returncode == 2 and "not filed" in done.stdout


def test_the_owner_reads_each_question_whole_or_with_the_cut_marked(tmp_path):
    sys.path.insert(0, str(HERE / "evolver"))
    import trial_child
    assert trial_child._whole("x" * 5000, tmp_path / "q.json") == "x" * 5000
    cut = trial_child._whole("y" * (trial_child.SHOWN_CHARS + 10), tmp_path / "q.json")
    assert cut.startswith("y" * trial_child.SHOWN_CHARS)
    assert f"{trial_child.SHOWN_CHARS} of {trial_child.SHOWN_CHARS + 10} characters shown" in cut
    assert str(tmp_path / "q.json") in cut


def test_each_live_run_lists_the_agents_it_built_or_ran(tmp_path):
    sys.path.insert(0, str(HERE / "evolver"))
    import trial_child
    from satec import execjson
    refund = execjson.load(HERE / "examples" / "built" / "refund-desk" / "project.json")
    assert trial_child._agents(refund, tmp_path) == [
        "judge (worker): claude-sonnet-5-5, medium effort; tools: none",
        "replier (worker): claude-haiku-5-5, low effort; tools: none",
        "reviewer (evaluator): claude-haiku-5-5, low effort; tools: none"]
    (tmp_path / "built").mkdir()                       # an architect run: the system it built
    (tmp_path / "built" / "project.json").write_text(
        (HERE / "examples" / "built" / "order-reply" / "project.json").read_text())
    got = trial_child._agents(execjson.load(HERE / "architect" / "project.json"), tmp_path)
    assert got[0] == "replier (worker): claude-haiku-5-5, low effort; tools: order-reply.lookup_order"
