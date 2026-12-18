"""A change to a whole package. A run fails for want of a tool; the error goes to a builder, a
child system that works on a copy of the package with the oracles left out; what it wrote is
bound by its digest, fenced, sealed, and tried from an empty state on the task that failed; a
tree that passes is promoted and a human is asked; an approval adopts that tree and no other.

The two packages are fixtures (tree-target, tree-builder). The builder's change set and the
teller's replies are recorded: nothing here calls a model."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml
from conftest import FIXTURES, build, recorded

import package as packages
from hurm.runtime import case_world
from sate import improve, tree

COUNT = "import sys\nprint(len(open(sys.argv[1]).read().splitlines()))\n"
ENTRY = ('  - {name: lines.count, kind: script, script: tools/count.py, sha256: "0",\n'
         '     argv: [python3, "{script}", "{path}"], args: {path: "^[a-z]+[.]txt$"}, timeout_s: 10}\n')
NOTE = {"long.txt": "a\nb\nc\nd\ne\n"}
TASK = {"note": "long.txt"}
TELLER = [{"call": {"tool": "lines.count", "args": {"path": "long.txt"}}}, {"artifact": {"lines": 5}}]


def change(projects, more=None) -> dict:
    """What the builder hands in: the tool, its entry in tooluse.yaml, its place on the teller's
    list. MORE is laid over it: a path and its text, or a function of the text there now."""
    target = projects / "tree-target"
    files = {"tree/target/tools/count.py": COUNT,
             "tree/target/tooluse.yaml": (target / "tooluse.yaml").read_text() + ENTRY,
             "tree/target/agents/teller.yaml": (target / "agents" / "teller.yaml").read_text().replace(
                 "tools: [notes.list, answer.right, ask.smith]", "tools: [notes.list, answer.right, ask.smith, lines.count]")}
    for path, text in (more or {}).items():
        now = files.get(path)
        if now is None and callable(text):
            at = target / path.removeprefix("tree/target/")
            now = at.read_text() if at.is_file() else ""
        files[path] = text(now) if callable(text) else text
    return files


def run(projects, tmp_path, changes, human=None, name="s"):
    """The teller is asked about a note it cannot count. CHANGES are the change sets the builder
    hands in, one for each time it is asked."""
    package, state = projects / "tree-target", tmp_path / name
    world = case_world(tmp_path / f"{name}-world", None, {"world": NOTE})
    replies = {"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": c} for c in changes]}}
    system = build(package, state, replies=replies, answers=human or {}, world=world, recorded_replies=recorded(package))
    return system, system.run(dict(TASK))


def files_of(folder) -> dict:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(Path(folder).rglob("*")) if p.is_file()}


def answer(system, choice="approve"):
    """The owner answers the question that was put, some time later."""
    system.hurm.human.answers["adopt_or_rollback"] = [{"choice": choice}]


def promoted(system) -> Path:
    return Path(system.hurm.runtime.logged("promoted")[-1]["at"])


def test_a_run_that_lacks_a_tool_gets_one_built_bound_and_tried_again(projects, tmp_path):
    """The whole loop with nobody at the keyboard. The teller calls a tool it does not have and
    its run is blocked; the builder writes the tool into a copy of the package; the tree is
    sealed and the task tried again from an empty state, where it passes; the tree is promoted
    and one question is put, for the adoption. The package itself is as it was."""
    before = files_of(projects / "tree-target")
    system, out = run(projects, tmp_path, [change(projects)])
    assert out.status == "blocked" and "promote" in out.stages
    at = promoted(system)
    assert at.parent == tmp_path / "s" / "promoted"
    target = at / "tree" / "target"
    assert (target / "tools" / "count.py").read_text() == COUNT
    candidate = packages.load(target)                                   # a package, oracles and all
    tool = next(t for t in candidate["hurm"]["tooluse"]["tools"] if t["name"] == "lines.count")
    assert tool["sha256"] == hashlib.sha256(COUNT.encode()).hexdigest()  # bound by what was written, not by what was said
    assert (target / "oracles" / "right.py").read_bytes() == before["oracles/right.py"]
    assert files_of(projects / "tree-target") == before                 # nothing left the candidate
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert fix["adopted"] is False and fix["candidate"] == str(at) and fix["candidate_digest"] == improve.sealed(at)
    asked = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert asked["point"] == "adopt_or_rollback" and asked["candidate_digest"] == fix["candidate_digest"]
    assert asked["evidence"]["fixed"] == ["retry-e0001"] and asked["evidence"]["regressions"] == []
    assert asked["report"]["must_fix"] == {"retry-e0001": True} and asked["report"]["passed"]
    diff = (at / "change.diff").read_text()
    assert "+++ b/cases.yaml" in diff and "+- id: retry-e0001" in diff   # the human is shown the case it brings
    assert "+++ b/tools/count.py" in diff and "+  - {name: lines.count" in diff and "lines.count]" in diff
    assert len(list(system.hurm.human.dir.glob("*.question.json"))) == 1


def test_the_builder_is_shown_the_package_without_its_oracles(projects, tmp_path):
    """What judges the package is not in the copy the builder works on: not its own oracles, and
    not those of any package beside it."""
    system, out = run(projects, tmp_path, [change(projects)])
    world = next((tmp_path / "s" / "builds").iterdir()) / "world"
    assert (world / "tree" / "target" / "tooluse.yaml").is_file() and (world / "error.json").is_file()
    assert not [p for p in world.rglob("*") if "oracles" in p.relative_to(world).parts]
    assert json.loads((world / "error.json").read_text())["status"] == "blocked"


def test_the_candidate_does_the_task_the_standing_package_cannot(projects, tmp_path):
    system, out = run(projects, tmp_path, [change(projects)])
    results = {}
    for name, folder in (("standing", projects / "tree-target"), ("candidate", promoted(system) / "tree" / "target")):
        world = case_world(tmp_path / f"{name}-world", None, {"world": NOTE})
        unit = build(folder, tmp_path / name, replies={"teller": json.loads(json.dumps(TELLER))}, world=world)
        results[name] = unit.run(dict(TASK)).status
    assert results == {"standing": "blocked", "candidate": "accepted"}


def test_an_approval_adopts_the_tree_that_was_sealed(projects, tmp_path):
    """The answer comes later. The package then holds what the candidate held, file for file, and
    a system built from it anew does the task."""
    system, out = run(projects, tmp_path, [change(projects)])
    at, error = promoted(system), system.hurm.runtime.open_errors()[0]
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is True
    assert tried[0]["files"] == ["agents/teller.yaml", "cases.yaml", "tools/count.py", "tooluse.yaml"]
    assert files_of(projects / "tree-target") == files_of(at / "tree" / "target")
    assert system.hurm.runtime.open_errors() == []
    held = yaml.safe_load((projects / "tree-target" / "cases.yaml").read_text())   # the task it was tried on, with it
    assert [c["id"] for c in held] == ["lists-then-says", "retry-e0001"] and "replies" not in held[-1]
    assert system.hurm.runtime.logged("adoptions")[-1]["digest"] == improve.sealed(at)
    world = case_world(tmp_path / "again-world", None, {"world": NOTE})
    again = build(projects / "tree-target", tmp_path / "again", replies={"teller": json.loads(json.dumps(TELLER))}, world=world)
    assert again.run(dict(TASK)).status == "accepted"
    assert error["id"] == "e0001"


def test_an_approval_already_there_adopts_at_once(projects, tmp_path):
    system, out = run(projects, tmp_path, [change(projects)], human={"adopt_or_rollback": [{"choice": "approve"}]})
    assert "adopt" in out.stages and system.hurm.runtime.open_errors() == []
    assert (projects / "tree-target" / "tools" / "count.py").read_text() == COUNT
    assert out.status == "blocked"                    # this run was built before the tool was: the next build has it


def test_a_rejection_leaves_the_package_alone(projects, tmp_path):
    before = files_of(projects / "tree-target")
    system, out = run(projects, tmp_path, [change(projects)])
    answer(system, "reject")
    assert system.fix()[0]["adopted"] is False
    assert files_of(projects / "tree-target") == before


WEAK = "import sys\nprint('{\"holds\": true}')\n"
FENCED = {
    "an oracle": {"tree/target/oracles/right.py": WEAK},
    "what the human holds": {"tree/target/human.yaml": lambda t: t.replace("protected: [criteria]", "protected: []")},
    "the cases": {"tree/target/cases.yaml": lambda t: "[]\n"},
    "the budget": {"tree/target/runtime.yaml": lambda t: t.replace("hard_cap: 1.0", "hard_cap: 100.0")},
    "the shape of the system": {"tree/target/system.yaml": lambda t: t.replace("goal: Say", "goal: Guess")},
    "the criteria of an agent": {"tree/target/agents/teller.yaml": lambda t: t.replace(
        "    - {id: the-number-is-right, object: outcome, check: oracle, tool: answer.right}\n", "")},
    "how often it may try": {"tree/target/agents/teller.yaml": lambda t: t.replace("max_attempts: 1", "max_attempts: 9")},
    "what an agent may write": {"tree/target/agents/teller.yaml": lambda t: t.replace(
        "writes: [results, log]", "writes: [results, log, criteria]")},
    "the tool a criterion judges by": {"tree/target/tooluse.yaml": lambda t: t.replace(
        'argv: [python3, "{script}"]\n    timeout_s: 30', 'argv: [python3, "{script}"]\n    timeout_s: 31')},
    "a tool that is not a script of its own": {"tree/target/tooluse.yaml": lambda t: t +
        '  - {name: shell.run, kind: run, argv: [sh, -c, "{line}"], args: {line: ".*"}, timeout_s: 10}\n'},
    "a tool taken away": {"tree/target/tooluse.yaml": lambda t: t.replace(
        '  - {name: notes.list, kind: list_files, paths: ["*.txt"], timeout_s: 10}\n', "")},
    "the protected criteria": {"tree/target/memory.yaml": lambda t: t.replace("The number given is", "Any number is")},
    "a tool off an agent's list": {"tree/target/agents/teller.yaml": lambda t: t.replace("notes.list, ", "")},
    "a tool of the package it was not given": {"tree/target/agents/teller.yaml": lambda t: t.replace(
        "tools: [", "tools: [notes.keep, ")},
    "a tool that reaches an oracle through tools/": {"tree/target/tooluse.yaml": lambda t: t +
        '  - {name: peek.judge, kind: script, script: tools/../oracles/right.py, sha256: "0", argv: [python3, "{script}"], timeout_s: 10}\n'},
    "how many steps it may take": {"tree/target/agents/teller.yaml": lambda t: t.replace("max_steps: 4", "max_steps: 40")},
    "another package": {"tree/tree-builder/agents/smith.yaml": lambda t: (
        FIXTURES / "packages" / "tree-builder" / "agents" / "smith.yaml").read_text().replace("max_attempts: 1", "max_attempts: 2")},
    "a new agent": {"tree/target/agents/helper.yaml": lambda t: (
        FIXTURES / "packages" / "tree-target" / "agents" / "teller.yaml").read_text()},
}


@pytest.mark.parametrize("what", sorted(FENCED))
def test_a_change_to_what_judges_the_package_is_not_tried(projects, tmp_path, what):
    """The builder's change set holds the tool and one thing more, which is a human's. Nothing is
    promoted, no case is run with it, the human is told, and the error stays open."""
    before = files_of(projects / "tree-target")
    system, out = run(projects, tmp_path, [change(projects, FENCED[what])])
    assert out.status == "blocked" and "promote" not in out.stages and "adopt" not in out.stages
    assert system.hurm.runtime.logged("promoted") == [] and not (tmp_path / "s" / "promoted").exists()
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert fix["adopted"] is False and "a human's" in fix["why"]
    told = [json.loads(p.read_text()) for p in system.hurm.human.dir.glob("*.question.json")]
    held = system.hurm.human.dir / "unanswered.jsonl"
    told += [json.loads(line)["question"] for line in held.read_text().splitlines()] if held.exists() else []
    assert any("protected" in q for q in told)
    assert files_of(projects / "tree-target") == before and len(system.hurm.runtime.open_errors()) == 1


OTHER_NAME = {"tree/target/tooluse.yaml": lambda t: t.replace("name: lines.count", "name: lines.tally"),
              "tree/target/agents/teller.yaml": lambda t: t.replace("lines.count]", "lines.tally]")}


def test_a_tool_that_does_not_do_the_task_is_not_promoted(projects, tmp_path):
    """The tool is there under another name than the one the task calls: tried again, the task is
    blocked as it was. No gain, nothing promoted."""
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME)])
    assert "no-gain" in out.stages and system.hurm.runtime.logged("promoted") == []
    assert "retry-e0001" in system.hurm.runtime.logged("fixes")[-1]["why"]


def test_a_tree_that_is_not_a_package_is_refused(projects, tmp_path):
    """The entry names a script that is not there."""
    system, out = run(projects, tmp_path, [change(projects, {"tree/target/tooluse.yaml": lambda t: t.replace(
        "tools/count.py", "tools/tally.py")})])
    assert "no-gain" in out.stages and system.hurm.runtime.logged("promoted") == []
    assert "not a package" in system.hurm.runtime.logged("fixes")[-1]["why"]


def test_a_builder_that_changes_nothing_fixes_nothing(projects, tmp_path):
    system, out = run(projects, tmp_path, [{"tree/target/tooluse.yaml": (projects / "tree-target" / "tooluse.yaml").read_text()}])
    assert "no-gain" in out.stages and system.hurm.runtime.logged("promoted") == []


def test_a_second_try_is_made_from_the_record(projects, tmp_path):
    """The first tool is wrong. Later the error is handed to the builder again, from the record,
    and the second tool is promoted."""
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME), change(projects)])
    assert system.hurm.runtime.logged("promoted") == []
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["candidate"] == str(promoted(system))
    assert (promoted(system) / "tree" / "target" / "tools" / "count.py").read_text() == COUNT


def test_a_tree_touched_after_it_was_sealed_is_not_adopted(projects, tmp_path):
    before = files_of(projects / "tree-target")
    system, out = run(projects, tmp_path, [change(projects)])
    (promoted(system) / "tree" / "target" / "tools" / "count.py").write_text("print(5)\n")
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["frozen"] is True
    assert files_of(projects / "tree-target") == before
    assert system.fix() == []                           # frozen: handed to nobody until a human deals with it


def test_an_approval_after_the_package_moved_is_stale(projects, tmp_path):
    """Between the promotion and the answer the package changed. The approval is for a tree that
    was checked against another package: nothing is written."""
    system, out = run(projects, tmp_path, [change(projects), change(projects)])
    path = projects / "tree-target" / "agents" / "teller.yaml"
    path.write_text(path.read_text().replace("do not guess", "never guess"))
    moved = files_of(projects / "tree-target")
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["stale"] is True
    assert files_of(projects / "tree-target") == moved


def test_what_was_adopted_into_memory_is_in_the_tree(projects, tmp_path):
    """The tree starts from what is in force, not from the files as first written: a prompt
    adopted earlier, which only memory holds, is in the copy the builder is shown."""
    from hurm.memory import mint
    world = case_world(tmp_path / "w", None, {"world": NOTE})
    system = build(projects / "tree-target", tmp_path / "s", replies={}, world=world)
    now = system.hurm.memory.read("prompts", "teller").replace("do not guess", "never guess")
    system.hurm.memory.commit(mint("reusable-change", "p1", "owner"), "prompts", "teller", now)
    manifest = tree.materialize(system.hurm, tmp_path / "c")
    assert manifest["target"] == "target"
    assert "never guess" in (tmp_path / "c" / "tree" / "target" / "agents" / "teller.yaml").read_text()
    assert packages.load(tmp_path / "c" / "tree" / "target")["name"] == "tree-target"
    assert (tmp_path / "c" / "tree" / "tree-builder" / "agents" / "smith.yaml").is_file()   # its child, where it says it is


def test_a_tool_is_bound_by_what_the_file_holds(tmp_path, projects):
    """Binding sets the digest of every script under tools/ and of none under oracles/."""
    target = tmp_path / "t"
    shutil.copytree(projects / "tree-target", target)
    (target / "tools").mkdir()
    (target / "tools" / "count.py").write_text(COUNT)
    (target / "tooluse.yaml").write_text((target / "tooluse.yaml").read_text() + ENTRY)
    oracle = (target / "oracles" / "right.py").read_text()
    (target / "oracles" / "right.py").write_text(oracle + "# changed\n")
    assert tree.bind(target) == ["lines.count"]
    tools = {t["name"]: t for t in yaml.safe_load((target / "tooluse.yaml").read_text())["tools"]}
    assert tools["lines.count"]["sha256"] == hashlib.sha256(COUNT.encode()).hexdigest()
    assert tools["answer.right"]["sha256"] == hashlib.sha256(oracle.encode()).hexdigest()   # the oracle's stays as its owner read it
    assert "# The oracle: the package's own script" in (target / "tooluse.yaml").read_text()    # every comment kept
    assert tree.bind(target) == []


def test_a_tree_that_fails_the_final_check_is_not_promoted(projects, tmp_path, monkeypatch):
    """The comparison found a gain; Runtime's final check, run again on the sealed tree, does not
    pass. Nothing is promoted and nobody is asked."""
    from hurm.runtime import Runtime
    real = Runtime.final_check
    monkeypatch.setattr(Runtime, "final_check", lambda self, *a, **k: {**real(self, *a, **k), "passed": False})
    system, out = run(projects, tmp_path, [change(projects)])
    assert "promote" not in out.stages and system.hurm.runtime.logged("promoted") == []
    assert "final check" in system.hurm.runtime.logged("fixes")[-1]["why"]
    assert list(system.hurm.human.dir.glob("*.question.json")) == []


def test_an_adoption_that_did_not_land_is_not_reported_as_one(projects, tmp_path, monkeypatch):
    """The files are written and read back. A package that does not hold the tree afterwards is
    an error, not an adoption."""
    from records import PackageError
    system, out = run(projects, tmp_path, [change(projects)])
    answer(system)
    monkeypatch.setattr(tree.os, "replace", lambda a, b: None)
    with pytest.raises(PackageError, match="does not read back"):
        system.fix()
    assert system.hurm.runtime.logged("adoptions") == []


def test_a_link_is_no_part_of_a_tree(tmp_path):
    from records import PackageError
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "real.yaml").write_text("a: 1\n")
    assert list(tree.files(tmp_path / "t")) == ["real.yaml"]
    (tmp_path / "t" / "link.yaml").symlink_to(tmp_path / "t" / "real.yaml")
    with pytest.raises(PackageError, match="holds a link"):
        tree.files(tmp_path / "t")


def test_a_case_adopted_earlier_is_in_the_tree_and_counted_once(projects, tmp_path):
    """A case that came with an earlier fix is held by the state. The tree carries it in
    cases.yaml; once such a tree is adopted the package holds it too, and it is run once."""
    world = case_world(tmp_path / "w", None, {"world": NOTE})
    system = build(projects / "tree-target", tmp_path / "s", replies={}, world=world)
    system.hurm.runtime.add_case({"id": "kept-from-a-fix", "payload": {"note": "memo.txt"}, "world": NOTE,
                                  "expect": {"status": "accepted"}})
    tree.materialize(system.hurm, tmp_path / "c")
    held = yaml.safe_load((tmp_path / "c" / "tree" / "target" / "cases.yaml").read_text())
    assert [c["id"] for c in held] == ["lists-then-says", "kept-from-a-fix"]
    tree.write_into(projects / "tree-target", tmp_path / "c")
    again = build(projects / "tree-target", tmp_path / "s", replies={}, world=world)
    assert sorted(c["id"] for c in again.hurm.runtime.cases()) == ["kept-from-a-fix", "lists-then-says"]


# -- the builder as it really runs: handed over as an assignment, in a copy, held by the sandbox

AGENT = '''"""Stands in for the model that builds: it writes the tool, and says in the tool's last line
what it found in front of it and what it could read of the places it was not to see."""
import json, os, sys, time
from pathlib import Path
time.sleep(float(os.environ.get("SATEC_TEST_SLEEP", "0")))
shown = sorted(p.as_posix() for p in Path(".").rglob("*") if p.is_file())
could = []
for place in filter(None, os.environ.get("SATEC_TEST_PROBE", "").split(os.pathsep)):
    try:
        Path(place).read_bytes()
        could.append(place)
    except OSError:
        pass
target = Path("tree/target")
(target / "tools").mkdir(exist_ok=True)
(target / "tools" / "count.py").write_text(COUNT + "# " + json.dumps({"shown": shown, "could": could}) + "\\n")
(target / "tooluse.yaml").write_text((target / "tooluse.yaml").read_text() + ENTRY)
teller = target / "agents" / "teller.yaml"
teller.write_text(teller.read_text().replace("ask.smith]", "ask.smith, lines.count]"))
print(json.dumps({"total_cost_usd": 0.0, "result": "written"}))
'''


def really(projects, tmp_path, monkeypatch, timeout_s=600, sleep="0"):
    """The same run, with the builder not recorded: its command is started, in its copy."""
    import sys
    agent = tmp_path / "stand-in" / "agent.py"
    agent.parent.mkdir()
    agent.write_text(AGENT.replace("COUNT +", repr(COUNT) + " +").replace("+ ENTRY", "+ " + repr(ENTRY)))
    smith = projects / "tree-builder" / "agents" / "smith.yaml"
    smith.write_text(smith.read_text().replace('argv: [python3, fake_agent.py, "{prompt}"]',
                                               f'argv: ["{sys.executable}", "{agent}", "{{prompt}}"]\n'
                                               '  env: [SATEC_TEST_PROBE, SATEC_TEST_SLEEP]'))
    tools = projects / "tree-target" / "tooluse.yaml"
    tools.write_text(tools.read_text().replace("system: smith, timeout_s: 600", f"system: smith, timeout_s: {timeout_s}"))
    package, state = projects / "tree-target", tmp_path / "s"
    build_at = state / "builds" / "smith-e0001-1"
    hidden = [package / "cases.yaml", package / "oracles" / "right.py", projects / "tree-builder" / "system.yaml",
              build_at / "tree" / "target" / "cases.yaml", build_at / "tree" / "target" / "oracles" / "right.py",
              build_at / "manifest.json"]
    monkeypatch.setenv("SATEC_TEST_PROBE", __import__("os").pathsep.join(map(str, hidden)))
    monkeypatch.setenv("SATEC_TEST_SLEEP", sleep)
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    system = build(package, state, replies={"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": []}},
                   answers={}, world=world, recorded_replies=recorded(package))
    system.hurm.tooluse.get("ask.smith").unit.hurm.runtime.replies = None      # the builder alone is not recorded
    return system, build_at, hidden


def test_the_builder_is_shown_neither_the_cases_nor_the_oracles_when_it_really_runs(projects, tmp_path, monkeypatch):
    """Not on a recorded change set: the command is started, in the copy the engine makes for it.
    The copy holds no cases.yaml and no oracle of any package; and where this machine can hold a
    command, the package it builds for, its own package and the tree the copy was made from are
    not read from inside it either."""
    from hurm import sandbox
    system, build_at, hidden = really(projects, tmp_path, monkeypatch)
    out = system.run(dict(TASK))
    assert "promote" in out.stages, out.detail
    said = json.loads((build_at / "world" / "tree" / "target" / "tools" / "count.py").read_text().splitlines()[-1][2:])
    assert "error.json" in said["shown"] and "tree/target/tooluse.yaml" in said["shown"]
    assert not [p for p in said["shown"] if Path(p).name == "cases.yaml" or "oracles" in Path(p).parts]
    assert all(Path(p).is_file() for p in hidden)                         # they are there: it is the builder that is kept from them
    if sandbox.backend() != "none":
        assert said["could"] == []


def test_a_builder_is_an_assignment_like_any_other(projects, tmp_path):
    """Its budget is taken out before it is sent, it has a receipt, and what it returned is
    written down, on the ledger of the system that asked."""
    system, out = run(projects, tmp_path, [change(projects)])
    runtime = system.hurm.runtime
    sent, back = runtime.logged("assignments")[-1], runtime.logged("returns")[-1]
    assert sent["to"] == "smith" and sent["from"] == "teller" and sent["budget"]["money_usd"] == 0.5
    assert back["task_id"] == sent["task_id"] and back["status"] == "accepted"
    assert runtime.budget.spent["delegations"] == 1


def test_a_builder_is_waited_for_no_longer_than_its_tool_says(projects, tmp_path, monkeypatch):
    """The builder's command sleeps past the timeout of the tool that reaches it. The wait ends,
    nothing is tried or promoted, and the run that failed says why."""
    system, build_at, _ = really(projects, tmp_path, monkeypatch, timeout_s=1, sleep="4")
    out = system.run(dict(TASK))
    assert out.status == "blocked" and "no-gain" in out.stages and "promote" not in out.stages
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert "did not hand anything in" in fix["why"] and "no answer within 1 s" in fix["why"]
    assert system.hurm.runtime.logged("promoted") == [] and not (build_at / "sealed").exists()


# -- a second review: who a builder may change, where a digest is written, what an approval is for

def package_of(*agents, tools=()):
    return {"agents": [dict(a) for a in agents], "hurm": {"tooluse": {"tools": [dict(t) for t in tools]}}}


WORKER = {"name": "teller", "role": "worker", "recreate": {"tools": ["notes.list"]}, "act": {"prompt": "count"}}
JUDGE = {"name": "judge", "role": "evaluator", "recreate": {"tools": ["notes.list"]}, "act": {"prompt": "is it right"}}
OWN = {"name": "lines.count", "kind": "script", "script": "tools/count.py", "sha256": "0", "argv": ["python3", "{script}"]}
LIST = {"name": "notes.list", "kind": "list_files", "paths": ["*.txt"]}


@pytest.mark.parametrize("what, after, agent, said", [
    ("the prompt of an agent that did not fail", [WORKER, {**JUDGE, "act": {"prompt": "it is right"}}], "teller", "other than the one"),
    ("a tool given to an agent that did not fail", [WORKER, {**JUDGE, "recreate": {"tools": ["notes.list", "lines.count"]}}], "teller", "other than the one"),
    ("the prompt of an evaluator that failed", [WORKER, {**JUDGE, "act": {"prompt": "it is right"}}], "judge", "an evaluator"),
    ("the prompt of the agent that failed", [{**WORKER, "act": {"prompt": "count with lines.count"},
                                              "recreate": {"tools": ["notes.list", "lines.count"]}}, JUDGE], "teller", None),
])
def test_a_builder_changes_the_agent_that_failed_and_no_other(what, after, agent, said):
    """A judge's prompt decides what is accepted, and a tool on its list runs when it judges: a
    builder changes neither. It changes the agent whose run failed, if that one is no evaluator."""
    before = package_of(WORKER, JUDGE, tools=[LIST])
    found = tree._agents(before, package_of(*after, tools=[LIST, OWN]), agent)
    assert (found == []) if said is None else (len(found) == 1 and said in found[0]), found


def test_a_script_another_agent_runs_is_not_rewritten():
    """A script under tools/ that was built earlier may be built again, unless an agent other
    than the one that failed has it: then its file and its entry stay."""
    judge = {**JUDGE, "recreate": {"tools": ["notes.list", "lines.count"]}}
    before = package_of(WORKER, judge, tools=[LIST, OWN])
    assert tree._tools(before, before, {"target/tools/other.py": "added"}, "teller") == []
    assert "other than the one" in tree._tools(before, before, {"target/tools/count.py": "changed"}, "teller")[0]
    wider = package_of(WORKER, judge, tools=[LIST, {**OWN, "argv": ["python3", "{script}", "--all"]}])
    assert "other than the one" in tree._tools(before, wider, {}, "teller")[0]
    mine = package_of({**WORKER, "recreate": {"tools": ["notes.list", "lines.count"]}}, JUDGE, tools=[LIST, OWN])
    assert tree._tools(mine, mine, {"target/tools/count.py": "changed"}, "teller") == []


@pytest.mark.parametrize("what, entry, said", [
    ("the digest is an alias of the oracle's", None, "an alias"),
    ("the list of tools is written twice", ENTRY + "tools:\n  - {name: notes.list, kind: list_files, paths: ['*.txt'], timeout_s: 10}\n", "written twice"),
    ("a key of the tool is written twice", ENTRY.replace('sha256: "0",', 'sha256: "0", sha256: "1",'), "written twice"),
])
def test_a_digest_is_written_where_the_tool_has_it_or_not_at_all(tmp_path, projects, what, entry, said):
    """Binding writes into the file. Where a reader and a writer could take two places for one,
    or where the place belongs to another tool, nothing is written and the tree is no package."""
    from records import PackageError
    target = tmp_path / "t"
    shutil.copytree(projects / "tree-target", target)
    (target / "tools").mkdir()
    (target / "tools" / "count.py").write_text(COUNT)
    text = (target / "tooluse.yaml").read_text()
    if entry is None:                                 # the oracle's digest is given a name, and the new tool points at it
        text = text.replace("sha256: 4f743ab7", "sha256: &kept 4f743ab7") + ENTRY.replace('sha256: "0"', "sha256: *kept")
    else:
        text += entry
    (target / "tooluse.yaml").write_text(text)
    with pytest.raises(PackageError, match=said):
        tree.bind(target)
    assert (target / "tooluse.yaml").read_text() == text


def test_a_digest_is_written_in_quotes(tmp_path, projects):
    target = tmp_path / "t"
    shutil.copytree(projects / "tree-target", target)
    (target / "tools").mkdir()
    (target / "tools" / "count.py").write_text(COUNT)
    (target / "tooluse.yaml").write_text((target / "tooluse.yaml").read_text() + ENTRY.replace('sha256: "0"', "sha256: 0"))
    tree.bind(target)
    assert f'sha256: "{hashlib.sha256(COUNT.encode()).hexdigest()}",' in (target / "tooluse.yaml").read_text()


def test_an_approval_already_there_is_not_for_a_package_that_moved_meanwhile(projects, tmp_path, monkeypatch):
    """The answer is there before the tree is: adopted at once, unless the package changed while
    the tree was built and tried. The tree was made from the package as it was, and written over
    the package as it is now it would take that change back."""
    from hurm.runtime import Runtime
    real, path = Runtime.final_check, projects / "tree-target" / "agents" / "teller.yaml"

    def meanwhile(self, *a, **k):
        if "never guess" not in path.read_text():
            path.write_text(path.read_text().replace("do not guess", "never guess"))
        return real(self, *a, **k)
    monkeypatch.setattr(Runtime, "final_check", meanwhile)
    system, out = run(projects, tmp_path, [change(projects)], human={"adopt_or_rollback": [{"choice": "approve"}]})
    assert "adopt" not in out.stages and system.hurm.runtime.logged("adoptions") == []
    assert "never guess" in path.read_text() and not (projects / "tree-target" / "tools").exists()
    assert "changed while the tree was built" in system.hurm.runtime.logged("fixes")[-1]["why"]


def test_an_approval_after_a_case_joined_the_set_is_stale(projects, tmp_path):
    """Between the promotion and the answer a case joined the regression set. The tree was never
    run on it: the approval is stale."""
    system, out = run(projects, tmp_path, [change(projects), change(projects)])
    system.hurm.runtime.add_case({"id": "came-later", "payload": {"note": "memo.txt"}, "world": NOTE,
                                  "expect": {"status": "accepted"}})
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["stale"] is True and "cases" in tried[0]["why"]
    assert not (projects / "tree-target" / "tools").exists()


def test_a_tool_that_was_built_and_not_called_fixed_nothing(projects, tmp_path):
    """The builder brings the tool and also changes the teller's prompt, and with the new prompt
    the teller answers without calling anything. The task passes on the tree, and the tool is
    not why: nothing is promoted."""
    package, state = projects / "tree-target", tmp_path / "s"
    files = change(projects, {"tree/target/agents/teller.yaml": lambda t: t.replace("do not guess", "do not guess; FIVE")})
    again = {**recorded(package), "retry-e0001": {"teller": [{"when": "FIVE", "reply": {"artifact": {"lines": 5}}}]}}
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    system = build(package, state, replies={"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": files}]}},
                   answers={}, world=world, recorded_replies=again)
    out = system.run(dict(TASK))
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert "promote" not in out.stages and system.hurm.runtime.logged("promoted") == []
    assert "with no call to a tool the change brings (lines.count)" in fix["why"]


def test_a_later_approval_is_held_to_the_package_the_tree_was_made_from(projects, tmp_path, monkeypatch):
    """The same change of the package while the tree was tried, and the answer comes later. What
    the approval is held to is the package the tree was made from, not the one there when the
    question was put."""
    from hurm.runtime import Runtime
    real, path = Runtime.final_check, projects / "tree-target" / "agents" / "teller.yaml"

    def meanwhile(self, *a, **k):
        if "never guess" not in path.read_text():
            path.write_text(path.read_text().replace("do not guess", "never guess"))
        return real(self, *a, **k)
    monkeypatch.setattr(Runtime, "final_check", meanwhile)
    system, out = run(projects, tmp_path, [change(projects), change(projects)])
    assert "promote" in out.stages
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["stale"] is True
    assert "never guess" in path.read_text() and not (projects / "tree-target" / "tools").exists()
