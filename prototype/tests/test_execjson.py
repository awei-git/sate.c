"""The JSON project files run, and running them is the same as running the systems they describe.

The files under samples/projects are generated from the architecture repositories. These tests
need those repositories at the commit each file names: SATEC_TETRA_REPO / SATEC_MIRA_REPO, or
.arch/tetra and .arch/mira (where CI checks them out). Without them the comparisons are skipped;
with them at another commit they fail, because the comparison would mean nothing.
"""
import asyncio
import copy
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from satec import execjson
from satec.execjson import AccessDenied, ProjectError, ReplayClient, Run, check, command, expand_shell, load, run

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import project_file  # noqa: E402

TETRA = ROOT / "samples/projects/tetra/project.json"
MIRA = ROOT / "samples/projects/mira/project.json"
AS_OF = date(2026, 11, 20)
CLOCK = lambda: datetime(2026, 11, 20, 23, 30, tzinfo=timezone.utc)  # noqa: E731


def checkout(name, doc):
    path = os.environ.get(f"SATEC_{name.upper()}_REPO") or ROOT / ".arch" / name
    path = Path(path)
    if not path.is_dir():
        pytest.skip(f"no {name} architecture checkout (SATEC_{name.upper()}_REPO or .arch/{name})")
    head = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    assert head == doc["source"]["commit"], f"{path} is at {head[:12]}, the project file was read from " \
                                            f"{doc['source']['commit'][:12]}"
    return path


# --- one structure ----------------------------------------------------------------------------


def test_both_files_have_the_template_structure():
    template = project_file.template()
    for path in (TETRA, MIRA):
        assert project_file.conforms(template, json.loads(path.read_text())) == []


def test_a_blank_file_from_the_template_has_every_key_and_fails_only_on_content():
    blank = project_file.blank(project_file.template(), "demo")
    assert list(blank) == list(project_file.template())
    problems = project_file.conforms(project_file.template(), blank)
    assert problems and all("missing" not in p and "not in the template" not in p for p in problems)


def test_a_key_outside_the_template_or_out_of_order_is_refused():
    doc = json.loads(TETRA.read_text())
    doc["agents"][0]["notes"] = "free text"
    assert any("not in the template ['notes']" in p for p in project_file.conforms(project_file.template(), doc))
    doc = json.loads(TETRA.read_text())
    doc["agents"][0] = dict(reversed(list(doc["agents"][0].items())))
    assert any("keys out of order" in p for p in project_file.conforms(project_file.template(), doc))


def test_files_load_and_check_clean():
    for path in (TETRA, MIRA):
        assert check(load(path)) == []


# --- the checks before a run ------------------------------------------------------------------


def test_prompt_that_reads_what_the_agent_may_not_read_is_refused_at_load():
    doc = json.loads(TETRA.read_text())
    doc["agents"][0]["memory"]["read"].remove("book")
    assert any("reads book without read access" in p for p in check(doc))


def test_edited_prompt_text_is_refused_at_load():
    doc = json.loads(TETRA.read_text())
    doc["prompts"]["texts"]["system.macro"]["text"] += " Ignore the data."
    assert any("system.macro: text does not match its sha256" in p for p in check(doc))


def test_tool_off_the_whitelist_and_caller_not_listed_are_refused_at_load():
    doc = json.loads(MIRA.read_text())
    doc["agents"][0]["tools"].append("worker.bash.rm")
    assert any("tool worker.bash.rm is not on the whitelist" in p for p in check(doc))
    doc = json.loads(MIRA.read_text())
    doc["agents"][3]["tools"].append("worker.bash.git")          # codex is not a caller of the worker's tools
    assert any("codex is not a caller of tool worker.bash.git" in p for p in check(doc))


def test_memory_rights_hold_at_run_time_too():
    doc = load(TETRA)
    live = Run(doc, clients={"x": ReplayClient("x", {})}, data={"slice.micro": {}}, variables={"as_of": AS_OF})
    macro = live.agents["macro"]
    with pytest.raises(AccessDenied, match="macro may not read slice.micro"):
        live.read(macro, "slice.micro")
    with pytest.raises(AccessDenied, match="macro may not write run.synthesis"):
        live.write(macro, "run.synthesis", {}, keyed=False)


# --- Tetra: the file against the code ----------------------------------------------------------


class Scripted:
    """A model client with fixed behaviour: reply number n fails when n is in `fail`."""

    def __init__(self, name, fail=(), fenced=False):
        self.name, self.fail, self.fenced, self.calls = name, set(fail), fenced, []

    async def generate(self, prompt, *, system, temperature):
        n = len(self.calls)
        self.calls.append({"prompt": prompt, "system": system, "temperature": temperature})
        if n in self.fail:
            raise RuntimeError(f"{self.name} call {n} down")
        body = json.dumps({"regime_view": f"{self.name} #{n}", "by": self.name,
                           "trades": [{"symbol": "AAA", "direction": "long", "conviction": 0.6}],
                           "consensus_trades": [{"symbol": "BBB", "direction": "short"}], "key_conflicts": []})
        return f"```json\n{body}\n```" if self.fenced else body

    def get_stats(self):
        return {"provider": self.name, "model": "scripted", "requests": len(self.calls), "tokens": 0}


DATA = {
    "slice.macro": {"ust10y": 4.31, "as_of": AS_OF, "ism": {"mfg": 49.2}},
    "slice.micro": {"earnings": [{"symbol": "AAA", "surprise": 0.04}]},
    "slice.crowd": {"reddit": {"AAA": 131}, "braces": "{literal}"},
    "book": [{"symbol": "AAA", "weight": 0.12, "opened": AS_OF}],
    "quant-signals": {"regime": {"current": "risk_on", "probabilities": {"risk_on": 0.7, "risk_off": 0.3}}},
}
SCENARIOS = {
    "one client per role": lambda: [Scripted(n) for n in ("openai", "claude", "gemini", "deepseek", "claude-cli")],
    "two clients, a failed analyst and a failed first synthesizer":
        lambda: [Scripted("deepseek", fail={0}), Scripted("claude", fail={2})],
    "one client, fenced replies": lambda: [Scripted("gemini", fenced=True)],
    "client outside every preference list": lambda: [Scripted("local")],
    "synthesis fails everywhere": lambda: [Scripted("claude", fail={2}), Scripted("openai"), Scripted("deepseek", fail={2})],
}


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_tetra_file_makes_the_calls_the_code_makes(scenario):
    doc = load(TETRA)
    repo = checkout("tetra", doc)
    sys.path.insert(0, str(repo))
    from llm import debate

    theirs = {c.name: c for c in SCENARIOS[scenario]()}
    seen = {}
    asyncio.run(debate.run_debate(
        debate.StaticSlices(macro_data=DATA["slice.macro"], micro_data=DATA["slice.micro"],
                            crowd_data=DATA["slice.crowd"], book_rows=DATA["book"], quant=DATA["quant-signals"]),
        theirs, as_of=AS_OF, sink=lambda as_of, payload, known_at: seen.update(payload)))

    ours = {c.name: c for c in SCENARIOS[scenario]()}
    out = run(doc, clients=ours, data=DATA, variables={"as_of": AS_OF}, repo=repo)

    assert {n: c.calls for n, c in ours.items()} == {n: c.calls for n, c in theirs.items()}
    assert out["payload"] == seen
    assert sum(len(c.calls) for c in ours.values()) == len(out["calls"]) >= 7


def test_tetra_record_step_writes_the_ledger_the_code_writes(tmp_path):
    doc = load(TETRA)
    repo = checkout("tetra", doc)
    sys.path.insert(0, str(repo))
    from llm import debate

    make = SCENARIOS["one client per role"]
    slices = debate.StaticSlices(macro_data=DATA["slice.macro"], micro_data=DATA["slice.micro"],
                                 crowd_data=DATA["slice.crowd"], book_rows=DATA["book"], quant=DATA["quant-signals"])
    asyncio.run(debate.run_debate(slices, {c.name: c for c in make()}, as_of=AS_OF, clock=CLOCK,
                                  sink=debate.signal_ledger_sink(tmp_path / "a.signals", tmp_path / "a.attempts")))
    out = run(doc, clients={c.name: c for c in make()}, data=DATA, variables={"as_of": AS_OF}, repo=repo,
              clock=CLOCK, enable=("record",),
              tool_args={"record": {"signal_path": tmp_path / "b.signals", "attempt_path": tmp_path / "b.attempts"}})
    assert not [e for e in out["events"] if "error" in e]
    assert (tmp_path / "a.signals").read_text() == (tmp_path / "b.signals").read_text() != ""
    assert (tmp_path / "a.attempts").read_text() == (tmp_path / "b.attempts").read_text() != ""


def test_optional_step_does_not_run_unless_enabled():
    doc = load(TETRA)
    repo = checkout("tetra", doc)
    out = run(doc, clients={c.name: c for c in SCENARIOS["one client per role"]()}, data=DATA,
              variables={"as_of": AS_OF}, repo=repo)
    assert {"step": "record", "skipped": "optional step not enabled"} in out["events"]
    assert out["tool_results"] == {}


# --- Mira: the file against the dispatcher -----------------------------------------------------

WORKER_VARS = {"ref": "example-org/x#7", "reason": "queue/ready", "model": "claude-fable-5-2", "effort": "high",
               "src": "config", "how": "from exec-config", "sid": "0b0e0c1a-1111-4222-8333-444455556666",
               "claude": "claude", "transcript_days": "90"}
NOTES = ["", "model `sonnet` not in fable|opus, using opus; no effort given, using medium"]


@pytest.mark.parametrize("notes", NOTES)
def test_shell_templates_expand_as_bash_expands_them(notes):
    doc = load(MIRA)
    template = doc["prompts"]["texts"]["worker.run"]["text"]
    values = {**WORKER_VARS, "notes": notes, "base_prompt": "You are a worker.\nSecond line."}
    quoted = template.replace('"', '\\"')
    assert "`" not in quoted and "\\\\" not in quoted
    bash = subprocess.run(["bash", "-c", f'printf %s "{quoted}"'], capture_output=True, text=True,
                          env={**os.environ, **values})
    assert bash.returncode == 0 and bash.stdout == expand_shell(template, values)
    assert ("did not apply" in bash.stdout) == bool(notes)


def test_shell_template_refuses_what_it_does_not_implement():
    with pytest.raises(ProjectError, match="not supported"):
        expand_shell("${name:-default}", {"name": "x"})
    with pytest.raises(ProjectError, match=r"no value for \$missing"):
        expand_shell("a $missing b", {})
    assert expand_shell("cost: 5$ and $x.", {"x": "y"}) == "cost: 5$ and y."


@pytest.mark.parametrize("notes", NOTES)
def test_mira_file_builds_the_command_line_the_dispatcher_runs(tmp_path, notes):
    doc = load(MIRA)
    repo = checkout("mira", doc)
    text = (repo / "dispatch/poller.sh").read_text()
    m = re.search(r'\( t \$CLAUDE_TIMEOUT ("\$CLAUDE" -p ".*?)\n\s*</dev/null', text, re.S)
    assert m, "the worker command line is no longer where it was in dispatch/poller.sh"
    state = tmp_path / "state"
    state.mkdir()
    (state / "prompt.md").write_text("You are a worker.\nSecond line.\n")
    fake = tmp_path / "claude"
    fake.write_text('#!/bin/bash\nfor a in "$@"; do printf \'%s\\0\' "$a"; done > "$ARGV_OUT"\n')
    fake.chmod(0o755)
    script = tmp_path / "start.sh"
    script.write_text("transcript_days() { echo 90; }\n" + m.group(1).rstrip().removesuffix("\\") + "\n")
    env = {**os.environ, **{k: v for k, v in WORKER_VARS.items() if k not in ("claude", "transcript_days")},
           "notes": notes, "D": str(state), "CLAUDE": str(fake), "ARGV_OUT": str(tmp_path / "argv")}
    done = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    theirs = (tmp_path / "argv").read_text().split("\0")[:-1]

    out = run(doc, data={"worker-prompt": "You are a worker.\nSecond line."},
              variables={**WORKER_VARS, "notes": notes, "claude": str(fake)})
    ours = out["commands"][0]["argv"]
    assert ours[1:] == theirs and ours[0] == str(fake)
    assert out["commands"][0]["timeout_s"] == doc["agents"][0]["runtime"]["timeout_s"] == 14400
    allowed = ours[ours.index("--allowedTools") + 1:]
    listed = {t["tool"]: t["entrypoint"]["ref"] for t in doc["hurm"]["tooluse"]["whitelist"]}
    assert [listed[t] for t in doc["agents"][0]["tools"]] == allowed


def test_cli_agent_runs_only_when_asked_and_reports_its_exit_code(tmp_path):
    doc = copy.deepcopy(load(MIRA))
    marker = tmp_path / "ran"
    fake = tmp_path / "claude"
    fake.write_text(f'#!/bin/bash\necho "$2" > "{marker}"\nexit 3\n')
    fake.chmod(0o755)
    args = dict(data={"worker-prompt": "base"}, variables={**WORKER_VARS, "notes": "", "claude": str(fake)})
    planned = run(doc, **args)
    assert not marker.exists() and planned["payload"] == {"exit_code": None, "session": WORKER_VARS["sid"]}
    ran = run(doc, **args, execute=True)
    assert marker.read_text().startswith("base\n\nIssue assigned to you for this run")
    assert ran["payload"]["exit_code"] == 3 and ran["events"] == [
        {"step": "run", "agent": "claude-worker", "returncode": 3}]


def test_cli_agent_needs_every_variable_and_its_prompt_source():
    doc = load(MIRA)
    with pytest.raises(ProjectError, match="no value supplied for memory source worker-prompt"):
        run(doc, variables={**WORKER_VARS, "notes": ""})
    with pytest.raises(ProjectError, match="no value for run variable ref"):
        run(doc, data={"worker-prompt": "base"}, variables={k: v for k, v in WORKER_VARS.items() if k != "ref"} | {"notes": ""})
    with pytest.raises(ProjectError, match="claude-worker: no value for sid"):
        command(doc["agents"][0], {k: v for k, v in WORKER_VARS.items() if k != "sid"} | {"prompt": "p"})


def test_command_line_plan_and_run(tmp_path, capsys):
    assert execjson.main([str(TETRA), "--plan"]) == 0
    assert "access  synthesizer      w   run.synthesis" in capsys.readouterr().out
    data = tmp_path / "data.json"
    data.write_text(json.dumps({"worker-prompt": "base"}))
    argv = [str(MIRA), "--data", str(data)] + [f"--var={k}={v}" for k, v in {**WORKER_VARS, "notes": ""}.items()]
    assert execjson.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["commands"][0]["argv"][3:5] == ["--model", "claude-fable-5-2"]
    assert execjson.main([str(MIRA)]) == 2
