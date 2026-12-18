"""A change to a whole package. A run fails for want of a tool; the error goes to a builder, a
child system that works on a copy of the package with the oracles left out; what it wrote is
bound by its digest, fenced, sealed, and tried from an empty state on the task that failed; a
tree that passes is promoted and a human is asked; an approval adopts that tree and no other.

The two packages are fixtures (tree-target, tree-builder). The builder's change set and the
teller's replies are recorded: nothing here calls a model."""
import hashlib
import json
import os
import shutil
import threading
from pathlib import Path

import pytest
import yaml
from conftest import FIXTURES, build, recorded

import package as packages
from hurm.runtime import case_world
from records import Proposal
from sate import improve, tree
from test_run import git, logged_by_gh, on_github  # noqa: F401 (a fixture)

COUNT = "import sys\nprint('counted', len(open(sys.argv[1]).read().splitlines()))\n"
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
    "an agent under another's name": {"tree/target/agents/teller.yaml": lambda t: "name: judge\n" + t},
    "an agent's file that no longer reads": {"tree/target/agents/teller.yaml": "role: [worker\n"},
    "a list of tools of a shape no package has": {"tree/target/tooluse.yaml": "tools: 5\n"},
    "a file that is none of the three it may write": {"tree/target/extra.yaml": "kept: for later\n"},
    "an item of memory that is not protected": {"tree/target/memory.yaml": lambda t: t + "\n# a note\n"},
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


def edit(projects):
    """A person's ordinary change to a file of the package that no builder touches."""
    path = projects / "tree-target" / "runtime.yaml"
    path.write_text(path.read_text() + "# changed by a person\n")


def test_a_file_changed_after_the_copy_is_not_written_back_as_it_was(projects, tmp_path, monkeypatch):
    """A person changes a file of the package after it was copied and before what is in force is
    written into the copy. The tree holds the file as it was. An approval does not write that
    back over the person's change: the tree was made from another package, and is stale."""
    def changed_then(place, hurm, was=tree._in_force):
        if place.name == "target" and "changed by a person" not in (projects / "tree-target" / "runtime.yaml").read_text():
            edit(projects)
        return was(place, hurm)
    monkeypatch.setattr(tree, "_in_force", changed_then)
    system, out = run(projects, tmp_path, [change(projects), change(projects)])
    assert "promote" in out.stages, system.hurm.runtime.logged("fixes")[-1]["why"]
    assert "changed by a person" not in (promoted(system) / "tree" / "target" / "runtime.yaml").read_text()
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["stale"] is True
    assert "changed by a person" in (projects / "tree-target" / "runtime.yaml").read_text()


@pytest.mark.parametrize("times", [1, tree.COPIES])
def test_a_copy_is_the_package_its_baseline_was_taken_from(projects, tmp_path, monkeypatch, times):
    """A person changes a file of the package after its baseline was taken and before it is
    copied. The copy is made again from what the package holds now, and the tree is adopted
    with the person's change in it; a package that changes at every copy ends the try."""
    made = []

    def taken_then(hurm, was=tree.baseline):
        held = was(hurm)
        if len(made) < times:
            made.append(held)
            path = projects / "tree-target" / "runtime.yaml"
            path.write_text(path.read_text() + f"# changed by a person {len(made)}\n")
        return held
    monkeypatch.setattr(tree, "baseline", taken_then)
    system, out = run(projects, tmp_path, [change(projects), change(projects)])
    if times == tree.COPIES:
        assert out.status == "blocked" and not system.hurm.runtime.logged("promoted")
        assert "changed while it was copied" in system.hurm.runtime.logged("not_promoted")[-1]["problem"]
        return
    assert "promote" in out.stages, system.hurm.runtime.logged("fixes")[-1]["why"]
    assert "changed by a person 1" in (promoted(system) / "tree" / "target" / "runtime.yaml").read_text()
    monkeypatch.undo()
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is True
    assert "changed by a person 1" in (projects / "tree-target" / "runtime.yaml").read_text()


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


def test_what_the_human_is_shown_is_what_an_approval_writes(projects, tmp_path):
    """A prompt adopted earlier lives only in memory, so the tree in force holds it and the package
    does not; so does an item of another definition, whose file the builder never touches. A tool is then built
    and approved. The adoption writes both into the package as well: the diff and the files the
    human is asked about name them, and name nothing the adoption does not write."""
    from hurm.memory import mint
    package, state = projects / "tree-target", tmp_path / "s"
    memory = package / "memory.yaml"
    memory.write_text(memory.read_text().replace("  - {id: results,", "  - id: style\n    form: definitions\n    items:\n      tone: Plain.\n  - {id: results,"))
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    shown = change(projects, {"tree/target/agents/teller.yaml": lambda t: t.replace("do not guess", "never guess")})
    replies = {"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": shown}]}}
    system = build(package, state, replies=replies, answers={}, world=world, recorded_replies=recorded(package))
    now = system.hurm.memory.read("prompts", "teller").replace("do not guess", "never guess")
    system.hurm.memory.commit(mint("reusable-change", "p1", "owner"), "prompts", "teller", now)
    system.hurm.memory.commit(mint("reusable-change", "p2", "owner"), "style", "tone", "Plain. Blank lines count.")
    assert "never guess" not in (package / "agents" / "teller.yaml").read_text()
    out = system.run(dict(TASK))
    assert "promote" in out.stages
    asked = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    text = asked["change"]["text"]
    shown = sorted(line[len("+++ b/"):] for line in text.splitlines() if line.startswith("+++ b/"))
    assert any(line.startswith("+") and "never guess" in line for line in text.splitlines())
    before = files_of(package)
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is True
    after = files_of(package)
    written = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    assert shown == written == tried[0]["files"] == system.hurm.runtime.logged("promoted")[-1]["files"]
    assert {"agents/teller.yaml", "memory.yaml"} <= set(written) and "never guess" in after["agents/teller.yaml"].decode()
    assert any(line.startswith("+") and "Blank lines count." in line for line in text.splitlines())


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
    no adoption: the write is taken back, the pass over the errors goes on, and a human is told."""
    system, out = run(projects, tmp_path, [change(projects)])
    before = files_of(projects / "tree-target")
    answer(system)
    monkeypatch.setattr(tree.os, "replace", lambda a, b: None)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["frozen"] is True and "does not read back" in tried[0]["why"]
    assert system.hurm.runtime.logged("adoptions") == [] and system.hurm.runtime.open_errors()
    assert system.hurm.runtime.logged("blocked")[-1]["problem"] == tried[0]["why"]
    monkeypatch.undo()
    assert files_of(projects / "tree-target") == before        # nothing of the tree, no file half written


def test_a_link_is_no_part_of_a_tree(tmp_path):
    from records import PackageError
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "real.yaml").write_text("a: 1\n")
    assert list(tree.files(tmp_path / "t")) == ["real.yaml"]
    (tmp_path / "t" / "link.yaml").symlink_to(tmp_path / "t" / "real.yaml")
    with pytest.raises(PackageError, match="holds a link"):
        tree.files(tmp_path / "t")


@pytest.mark.parametrize("materialize_again", [
    pytest.param(False, id="after-write"),
    pytest.param(True, id="after-rebuild"),
])
def test_a_case_adopted_earlier_is_in_the_tree_and_counted_once(projects, tmp_path, materialize_again):
    """A case that came with an earlier fix is held by the state. The tree carries it in
    cases.yaml; after adoption it appears once in the runtime case list and in the next tree."""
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
    if materialize_again:
        tree.materialize(again.hurm, tmp_path / "c2")
        held = yaml.safe_load((tmp_path / "c2" / "tree" / "target" / "cases.yaml").read_text())
        assert sorted(c["id"] for c in held) == ["kept-from-a-fix", "lists-then-says"]


def test_a_case_the_package_holds_is_the_one_a_tree_carries(projects, tmp_path):
    """A case came with a fix, reached the package, and its owner has since changed it there. The
    tree is the package as it is in force: it carries the case once, as the package has it, and
    an adoption of the tree does not write the older one back over the owner's."""
    world = case_world(tmp_path / "w", None, {"world": NOTE})
    system = build(projects / "tree-target", tmp_path / "s", replies={}, world=world)
    system.hurm.runtime.add_case({"id": "kept-from-a-fix", "payload": {"note": "memo.txt"}, "world": NOTE,
                                  "expect": {"status": "accepted"}})
    cases = projects / "tree-target" / "cases.yaml"
    cases.write_text(cases.read_text() + "- {id: kept-from-a-fix, payload: {note: long.txt}, expect: {status: accepted}}\n")
    tree.materialize(system.hurm, tmp_path / "c")
    held = yaml.safe_load((tmp_path / "c" / "tree" / "target" / "cases.yaml").read_text())
    assert [(c["id"], c["payload"]) for c in held if c["id"] == "kept-from-a-fix"] == [("kept-from-a-fix", {"note": "long.txt"})]
    assert (tmp_path / "c" / "tree" / "target" / "cases.yaml").read_text() == cases.read_text()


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
    checked = package_of({**WORKER, "recreate": {"tools": ["notes.list", "lines.count"]},
                          "evaluate": {"criteria": [{"id": "counted", "check": "runs", "tool": "lines.count"}]}}, tools=[LIST, OWN])
    assert "a check is made with" in tree._tools(checked, checked, {"target/tools/count.py": "changed"}, "teller")[0]
    assert "other than the one" in tree._tools(before, before, {"target/tools/count.py": "changed"}, "judge")[0]   # its own, and it judges
    fewer = package_of({**WORKER, "recreate": {"tools": ["notes.list"]}}, JUDGE, tools=[LIST])
    assert "the tool lines.count taken away" in tree._tools(before, fewer, {}, "teller")[0]
    second = package_of(WORKER, JUDGE, tools=[LIST, OWN, {**OWN, "name": "lines.again"}])
    assert "runs the script of a tool that was there" in tree._tools(before, second, {}, "teller")[0]


@pytest.mark.parametrize("what, entry, said", [
    ("the digest is an alias of the oracle's", None, "an alias"),
    ("the list of tools is written twice", ENTRY + "tools:\n  - {name: notes.list, kind: list_files, paths: ['*.txt'], timeout_s: 10}\n", "written twice"),
    ("a key of the tool is written twice", ENTRY.replace('sha256: "0",', 'sha256: "0", sha256: "1",'), "written twice"),
    ("a second tool takes its keys from the first", ENTRY.replace("- {name: lines.count", "- &first {name: lines.count")
     + "  - {<<: *first, name: lines.again}\n", "from another entry"),
    ("the digest is a block of lines", "  - name: lines.count\n    kind: script\n    script: tools/count.py\n    sha256: |\n      0\n"
     "    argv: [python3, \"{script}\", \"{path}\"]\n    args: {path: \"^[a-z]+[.]txt$\"}\n    timeout_s: 10\n", "block of lines"),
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
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert "changed while the tree was built" in fix["why"] and not fix.get("frozen")
    assert system.hurm.runtime.logged("blocked") == []  # stale: built again, nobody is told


def test_an_approval_already_there_is_not_for_a_tree_touched_meanwhile(projects, tmp_path, monkeypatch):
    """The answer is there before the tree is, and the tree is touched after it was promoted.
    That is no stale approval: what the human approved is not what is there. Nothing is
    adopted, the human is told, and the error is handed to nobody until they deal with it."""
    from hurm.human import Human
    real, before = Human.submit, files_of(projects / "tree-target")

    def touched(self, point, question, *a, **k):
        decision = real(self, point, question, *a, **k)
        (Path(question["candidate"]) / "tree" / "target" / "tools" / "count.py").write_text("print(5)\n")
        return decision
    monkeypatch.setattr(Human, "submit", touched)
    system, out = run(projects, tmp_path, [change(projects)], human={"adopt_or_rollback": [{"choice": "approve"}]})
    assert "adopt" not in out.stages and system.hurm.runtime.logged("adoptions") == []
    assert files_of(projects / "tree-target") == before
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert fix["frozen"] is True and "changed after it was promoted" in fix["why"]
    assert system.hurm.runtime.logged("stale_approvals") == []
    assert system.hurm.runtime.logged("blocked")[-1]["protected"] is True
    held = [json.loads(line) for line in (system.hurm.human.dir / "unanswered.jsonl").read_text().splitlines()]
    assert held[-1]["choice"] == "freeze" and held[-1]["question"]["protected"]["candidate"] == str(promoted(system))
    assert system.fix() == []                           # frozen: handed to nobody until a human deals with it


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


def test_a_change_that_brings_no_tool_is_not_a_builders_to_hand_in(projects, tmp_path):
    """The builder hands the list of tools back as it was and changes only the teller's prompt,
    and with the new prompt the task passes. A builder's change is a tool: this one is not tried,
    not promoted, and nothing is put to the human."""
    package, state = projects / "tree-target", tmp_path / "s"
    files = {"tree/target/tooluse.yaml": (package / "tooluse.yaml").read_text(),
             "tree/target/agents/teller.yaml": (package / "agents" / "teller.yaml").read_text().replace(
                 "do not guess", "do not guess; FIVE")}
    again = {**recorded(package), "retry-e0001": {"teller": [{"when": "FIVE", "reply": {"artifact": {"lines": 5}}}]}}
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    system = build(package, state, replies={"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": files}]}},
                   answers={}, world=world, recorded_replies=again)
    out = system.run(dict(TASK))
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert "promote" not in out.stages and system.hurm.runtime.logged("promoted") == []
    assert "brings no tool" in fix["why"]
    assert [p["problem"] for p in system.hurm.runtime.logged("not_promoted")] == ["the change brings no tool"]
    assert "FIVE" not in (package / "agents" / "teller.yaml").read_text()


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


# -- a third reading: what a failed command is, who may stop a builder, what an approval is held to

def loop(projects, tmp_path, files, again, human=None):
    package = projects / "tree-target"
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    system = build(package, tmp_path / "s", replies={"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": f} for f in files]}},
                   answers=human or {}, world=world, recorded_replies={**recorded(package), **again})
    return system, system.run(dict(TASK))


FIVE = {"tree/target/agents/teller.yaml": lambda t: t.replace("do not guess", "do not guess; FIVE")}
CALLS_THEN_SAYS = {"retry-e0001": {"teller": [{"when": "FIVE", "reply": TELLER[0]}, {"when": "FIVE", "reply": TELLER[1]}]}}


def test_a_tool_that_fails_when_called_fixed_nothing(projects, tmp_path):
    """The tool the builder brings ends with an error each time it is run. The teller, told the
    answer by its new prompt, calls it all the same and then answers. A command that failed was
    called, and not well: it is not what made the task pass."""
    broken = change(projects, {**FIVE, "tree/target/tools/count.py": "import sys\nsys.exit(1)\n"})
    system, out = loop(projects, tmp_path, [broken], CALLS_THEN_SAYS)
    assert "promote" not in out.stages and system.hurm.runtime.logged("promoted") == []
    assert "with no call to a tool the change brings (lines.count)" in system.hurm.runtime.logged("fixes")[-1]["why"]


def test_a_tool_whose_answer_is_not_used_fixed_nothing(projects, tmp_path):
    """The tool works. The new prompt gives the answer away, and the teller calls the tool and
    answers without what it printed. Tried once more with the tool emptied, the task passes just
    the same: nothing is gained. Where the answer is said for what the tool printed, it is."""
    system, out = loop(projects, tmp_path, [change(projects, FIVE)], CALLS_THEN_SAYS)
    assert "promote" not in out.stages and system.hurm.runtime.logged("promoted") == []
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert "passes as well with every tool the change brings emptied (lines.count)" in fix["why"]
    assert not (tmp_path / "s" / "promoted").exists()
    hangs = {"retry-e0001": {"teller": [TELLER[0], {"when": "counted 5", "reply": TELLER[1]}]}}
    system, out = loop(projects, tmp_path / "used", [change(projects, FIVE)], hangs)
    assert "promote" in out.stages
    held = json.loads((promoted(system) / "proposal.json").read_text())["proposal"]["evidence"]
    assert held["passes_with_the_tools_emptied"] is False and held["tools_called_on_the_task"] == ["lines.count"]


def test_the_final_check_holds_the_call_too(projects, tmp_path, monkeypatch):
    """The comparison saw the tool called. In Runtime's final check, on the sealed tree, the task
    passes without it: the tree is not promoted."""
    from hurm.runtime import Runtime
    real = Runtime.final_check
    monkeypatch.setattr(Runtime, "final_check", lambda self, *a, **k: (lambda r: {**r, "regression": [
        {**c, "called": []} for c in r["regression"]]})(real(self, *a, **k)))
    system, out = run(projects, tmp_path, [change(projects)])
    assert "promote" not in out.stages and system.hurm.runtime.logged("promoted") == []
    assert "final check" in system.hurm.runtime.logged("fixes")[-1]["why"]


def test_a_builder_is_not_started_after_a_stop(projects, tmp_path, monkeypatch):
    """A human says stop while the copy of the package is made. The builder is not sent the
    error: no assignment is written, and nothing is built."""
    real, said = tree.world, {}

    def stopped(at):
        said["system"].hurm.human.answers["stop"] = True
        return real(at)
    monkeypatch.setattr(tree, "world", stopped)
    package = projects / "tree-target"
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    system = said["system"] = build(package, tmp_path / "s", answers={}, world=world, recorded_replies=recorded(package),
                                    replies={"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": change(projects)}]}})
    try:
        system.run(dict(TASK))
    except Exception as stop:                         # however the run ends, it is by the stop
        assert "a human stopped the run" in str(stop)
    assert [a for a in system.hurm.runtime.logged("assignments") if a["to"] == "smith"] == []
    assert system.hurm.runtime.logged("promoted") == []


def test_a_tree_that_cannot_be_put_together_ends_the_try_and_not_the_run(projects, tmp_path, monkeypatch):
    """Putting the tree together fails on a file that is no file. The try ends as any other that
    left no package; the run goes on to its Output."""
    def no_file(folder):
        raise IsADirectoryError("tooluse.yaml is a folder")
    monkeypatch.setattr(tree, "bind", no_file)
    system, out = run(projects, tmp_path, [change(projects)])
    assert out.status == "blocked" and "no-gain" in out.stages
    assert "not a package" in system.hurm.runtime.logged("fixes")[-1]["why"]


def test_an_approval_after_a_case_changed_is_stale(projects, tmp_path):
    """A case added earlier is in the set when the tree is tried. Before the answer comes, what
    that case asks changes, under the same id. The tree was run on the case as it was."""
    package = projects / "tree-target"
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    kept = {"id": "kept-from-a-fix", "world": {"memo.txt": "one\ntwo\n"}, "payload": {"note": "memo.txt"}, "expect": {"status": "accepted"}}
    replies = {**recorded(package), "kept-from-a-fix": recorded(package)["lists-then-says"]}
    system = build(package, tmp_path / "s", answers={}, world=world, recorded_replies=replies,
                   replies={"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": change(projects)}]}})
    system.hurm.runtime.add_case(kept)
    out = system.run(dict(TASK))
    assert "promote" in out.stages
    at = system.hurm.runtime.dir / "cases" / "kept-from-a-fix.json"
    at.write_text(json.dumps({**kept, "world": {"memo.txt": "one\ntwo\nthree\n"}}))
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["stale"] is True and "cases" in tried[0]["why"]


def test_a_builder_asked_from_the_record_has_a_ledger_of_its_own(projects, tmp_path):
    """The run spent the one delegation its budget has, on the builder. Later the error is handed
    over again from the record: that is new work with its own ledger, as an Evolver's is, and is
    not refused for what the run before it spent."""
    path = projects / "tree-target" / "runtime.yaml"
    path.write_text(path.read_text().replace("{dimension: delegations, warning: 5, hard_cap: 8}",
                                             "{dimension: delegations, warning: 1, hard_cap: 1}"))
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME), change(projects)])
    assert system.hurm.runtime.logged("promoted") == []
    tried = system.fix()
    assert tried[0]["candidate"] == str(promoted(system))


# -- what a builder may leave that is no file of text, and a write that is all of it or none

def left(monkeypatch, spoil):
    """The builder's change set, and then SPOIL(the copy it wrote in) before the engine reads it."""
    real = tree.changes

    def changes(at):
        spoil(Path(at) / "world" / "tree" / "target")
        return real(at)
    monkeypatch.setattr(tree, "changes", changes)


def no_text(target):
    (target / "tooluse.yaml").write_bytes(b"tools:\n  - \xff\xfe\n")


def a_folder(target):
    (target / "tooluse.yaml").unlink()
    (target / "tooluse.yaml").mkdir()
    (target / "tooluse.yaml" / "tools.yaml").write_text("tools: []\n")


def no_script(target):
    (target / "tools" / "count.py").write_bytes(b"\xff\xfe\x00")


@pytest.mark.parametrize("spoil", [no_text, a_folder, no_script], ids=lambda f: f.__name__)
def test_what_a_builder_leaves_that_is_no_text_ends_the_try_and_not_the_run(projects, tmp_path, monkeypatch, spoil):
    """Bytes that are no text where the list of tools is, a folder where it was, a script that is
    no script. The run goes on to its Output; nothing is promoted; the package is as it was."""
    before = files_of(projects / "tree-target")
    left(monkeypatch, spoil)
    system, out = run(projects, tmp_path, [change(projects)])
    assert out.status == "blocked" and "promote" not in out.stages and system.hurm.runtime.logged("promoted") == []
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert fix["adopted"] is False and files_of(projects / "tree-target") == before
    if spoil is not no_script:                        # what cannot be read cannot be shown to stay inside the fence
        assert "a human's" in fix["why"] and system.hurm.runtime.logged("blocked")[-1]["protected"] is True


def test_an_error_no_agent_is_named_for_is_the_entry_agents(projects, tmp_path, monkeypatch):
    """The record of an error holds no agent, or none by name. Handed over from the record, it is
    the entry agent's: the builder is asked for it, and may change that agent and no other."""
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME), change(projects)])
    assert system.hurm.runtime.logged("promoted") == []
    real = system.hurm.runtime.open_errors
    monkeypatch.setattr(system.hurm.runtime, "open_errors", lambda: [{k: v for k, v in e.items() if k != "agent"} for e in real()])
    tried = system.fix()
    assert tried[0]["candidate"] == str(promoted(system))


@pytest.mark.parametrize("nameless", [{}, {"agent": None}, {"agent": ""}], ids=["no key", "None", "empty"])
def test_an_error_with_no_agent_is_handed_over_all_the_same(projects, tmp_path, monkeypatch, nameless):
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME), change(projects, OTHER_NAME)])
    real = system.hurm.runtime.open_errors
    monkeypatch.setattr(system.hurm.runtime, "open_errors", lambda: [
        {**{k: v for k, v in e.items() if k != "agent"}, **nameless} for e in real()])
    assert system.fix()[0]["adopted"] is False        # tried, and no KeyError on the way


def sealed_tree(projects, tmp_path):
    system, out = run(projects, tmp_path, [change(projects)])
    return system, promoted(system), projects / "tree-target"


def test_one_adoption_writes_a_package_at_a_time(projects, tmp_path, monkeypatch):
    """While one adoption holds the package, another is not made: it writes nothing."""
    import fcntl
    system, at, package = sealed_tree(projects, tmp_path)
    before, opened = files_of(package), []
    real = open

    def watched(path, *a, **k):
        f = real(path, *a, **k)
        if "satec-adopting-" in str(path):
            opened.append(str(path))
        return f
    monkeypatch.setattr("builtins.open", watched)
    with pytest.raises(tree.Moved):                   # finds the lock: nothing there moves
        tree.write_into(package, at, made_from="not this one")
    monkeypatch.undo()
    with real(opened[0], "w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        with pytest.raises(tree.Moved, match="another adoption"):
            tree.write_into(package, at)
        assert files_of(package) == before
    assert tree.write_into(package, at) and files_of(package) == files_of(at / "tree" / "target")


def test_a_copy_that_is_not_the_package_the_tree_was_made_from_is_not_written(projects, tmp_path):
    """A pull request is made in a fresh copy of the package. If that copy is not the package the
    tree was made from, the tree is not written into it."""
    system, at, package = sealed_tree(projects, tmp_path)
    made_from = json.loads((at / "proposal.json").read_text())["baseline"]["packages"]["."]
    copy = tmp_path / "copy"
    shutil.copytree(package, copy)
    (copy / "agents" / "teller.yaml").write_text((copy / "agents" / "teller.yaml").read_text() + "# moved on\n")
    before = files_of(copy)
    with pytest.raises(tree.Moved, match="not the one the tree was made from"):
        tree.write_into(copy, at, made_from=made_from)
    assert files_of(copy) == before
    same = tmp_path / "same"
    shutil.copytree(package, same)
    assert tree.write_into(same, at, made_from=made_from) and files_of(same) == files_of(at / "tree" / "target")


def test_what_moved_after_the_approval_was_checked_is_not_written_over(projects, tmp_path, monkeypatch):
    """The approval is checked against the package, and then, before the write, the package
    changes. The write looks once more when nobody else can write, and is not made."""
    system, at, package = sealed_tree(projects, tmp_path)
    real = tree.write_into

    def late(package_dir, sealed_dir, **k):
        note = Path(package_dir) / "system.yaml"
        note.write_text(note.read_text() + "# changed by someone else\n")
        return real(package_dir, sealed_dir, **k)
    monkeypatch.setattr(tree, "write_into", late)
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["stale"] is True
    assert not (package / "tools" / "count.py").exists() and system.hurm.runtime.logged("adoptions") == []
    assert (package / "system.yaml").read_text().endswith("# changed by someone else\n")


def test_a_write_that_fails_part_way_is_taken_back(projects, tmp_path, monkeypatch):
    """The second file of an adoption cannot be written. The package is as it was before the
    first: no file of the tree, no file half written, no folder made for one."""
    system, at, package = sealed_tree(projects, tmp_path)
    before, real, n = files_of(package), os.replace, []

    def fails(src, dst):
        n.append(dst)
        if len(n) == 2:
            raise OSError("no space left on device")
        return real(src, dst)
    monkeypatch.setattr(tree.os, "replace", fails)
    with pytest.raises(OSError):
        tree.write_into(package, at)
    monkeypatch.undo()
    assert files_of(package) == before and not (package / "tools").exists()
    assert tree.write_into(package, at) and files_of(package) == files_of(at / "tree" / "target")


def test_a_package_file_that_is_no_text_is_a_package_error(projects):
    """Read on its own, a package with such a file is refused as any other that is not one."""
    for spoil in (no_text, a_folder):
        folder = projects / f"spoiled-{spoil.__name__}"
        shutil.copytree(projects / "tree-target", folder)
        spoil(folder)
        with pytest.raises(packages.PackageError):
            packages.read(folder)


# -- a fourth reading: what crashes, what an emptied tool is, who writes while an adoption looks

def test_a_folder_where_a_file_was_is_laid_and_a_tree_that_cannot_be_laid_is_refused(projects, tmp_path, monkeypatch):
    """A script taken away and a folder of its name brought, and the other way round: the tree is
    laid, what goes first. Where it cannot be laid at all, the fence says so and raises nothing."""
    at = tmp_path / "at"
    for side in ("tree", "world/tree"):
        shutil.copytree(projects / "tree-target", at / side / "target")
    (at / "tree" / "target" / "tools").mkdir()
    (at / "tree" / "target" / "tools" / "x.py").write_text("print(1)\n")
    (at / "tree" / "target" / "tools" / "d").mkdir()
    (at / "tree" / "target" / "tools" / "d" / "y.py").write_text("print(2)\n")
    (at / "world" / "tree" / "target" / "tools" / "x.py").mkdir(parents=True)
    (at / "world" / "tree" / "target" / "tools" / "x.py" / "a.py").write_text("print(3)\n")
    (at / "world" / "tree" / "target" / "tools" / "d").write_text("print(4)\n")
    changed = {"target/tools/x.py": "removed", "target/tools/x.py/a.py": "added",
               "target/tools/d/y.py": "removed", "target/tools/d": "added"}
    made = tree._lay(at, changed, at / "laid")
    assert (made / "tree" / "target" / "tools" / "x.py" / "a.py").read_text() == "print(3)\n"
    assert (made / "tree" / "target" / "tools" / "d").read_text() == "print(4)\n"
    assert tree.fence(at, changed, "teller") == []    # laid and read: scripts no tool names are the load's to refuse

    def cannot(*a, **k):
        raise FileExistsError("a folder where a file is due")
    monkeypatch.setattr(tree, "_lay", cannot)
    said = tree.fence(at, {"target/tools/x.py": "changed"}, "teller")
    assert len(said) == 1 and "does not read as a package (FileExistsError)" in said[0]


def test_a_tool_with_keys_no_tool_has_ends_the_try_and_not_the_run(projects, tmp_path):
    """The entry of the new tool holds a key that is a number and one that is no key of a tool."""
    odd = change(projects, {"tree/target/tooluse.yaml": lambda t: t.replace("timeout_s: 10}", "timeout_s: 10, 7: x, more: y}")})
    system, out = run(projects, tmp_path, [odd])
    assert out.status == "blocked" and system.hurm.runtime.logged("promoted") == []
    assert system.hurm.runtime.logged("fixes")[-1]["adopted"] is False


def test_a_list_of_tools_that_comes_from_elsewhere_in_the_file_is_not_bound(projects, tmp_path):
    """`tools` is not written at the root: the root takes it from a mapping written above (<<).
    The loader reads the tools there; the binding finds none to write. What is read is checked
    after the write: a digest that is not the file's is no binding."""
    target = tmp_path / "t"
    shutil.copytree(projects / "tree-target", target)
    (target / "tools").mkdir()
    (target / "tools" / "count.py").write_text(COUNT)
    text = (target / "tooluse.yaml").read_text() + ENTRY
    assert text.count("\ntools:\n") == 1 or text.startswith("tools:\n")
    moved = "shared: &all\n" + "".join("  " + line + "\n" if line else "\n" for line in text.splitlines()) + "<<: *all\n"
    (target / "tooluse.yaml").write_text(moved)
    assert yaml.safe_load(moved)["tools"][-1]["name"] == "lines.count"
    with pytest.raises(packages.PackageError, match="cannot be written where it is read from"):
        tree.bind(target)


ANY_COMMAND = {"tree/target/tooluse.yaml": lambda t: t.replace(
    'argv: [python3, "{script}", "{path}"]', 'argv: [python3, "-c", "print(\'counted\', 5)", "{script}", "{path}"]')}


def test_an_emptied_tool_is_not_run_whatever_it_is_written_in(projects, tmp_path):
    """The entry of the tool starts a command that never reads the script. Emptying is done to the
    call and not to the file: the call is answered with nothing, so a task that needs what the
    tool prints does not pass, and the tree is promoted. Nothing is written into any script."""
    hangs = {"retry-e0001": {"teller": [TELLER[0], {"when": "counted 5", "reply": TELLER[1]}]}}
    system, out = loop(projects, tmp_path, [change(projects, ANY_COMMAND)], hangs)
    assert "promote" in out.stages
    held = json.loads((promoted(system) / "proposal.json").read_text())["proposal"]["evidence"]
    assert held["passes_with_the_tools_emptied"] is False
    assert (promoted(system) / "tree" / "target" / "tools" / "count.py").read_text() == COUNT
    system, out = loop(projects, tmp_path / "unused", [change(projects, {**ANY_COMMAND, **FIVE})], CALLS_THEN_SAYS)
    assert "promote" not in out.stages
    assert "passes as well with every tool the change brings emptied" in system.hurm.runtime.logged("fixes")[-1]["why"]


def test_a_tool_that_is_rewritten_is_one_the_change_brings(tmp_path):
    """A change may rewrite a script the agent that failed already had. That tool is held to the
    same as a new one: called on the task, and not passed without."""
    for side, sha in (("at", "0"), ("made", "1")):
        folder = tmp_path / side / "tree" / "target"
        folder.mkdir(parents=True)
        (folder / "tooluse.yaml").write_text(yaml.safe_dump({"tools": [LIST, {**OWN, "sha256": sha}]}))
    assert tree.brought(tmp_path / "at", tmp_path / "made") == ["lines.count"]
    assert tree.brought(tmp_path / "at", tmp_path / "at") == []


def test_a_rewritten_tool_that_the_task_does_not_call_is_refused(projects, tmp_path):
    package = projects / "tree-target"
    script = "tree/target/tools/count.py"
    for name, content in change(projects, {script: "print('counted 0')\n"}).items():
        path = package / name.removeprefix("tree/target/")
        path.parent.mkdir(exist_ok=True)
        path.write_text(content)
    assert tree.bind(package) == ["lines.count"]

    prompt = "tree/target/agents/teller.yaml"
    rewritten = {script: COUNT, prompt: FIVE[prompt]((package / "agents/teller.yaml").read_text())}
    wrong = {"when": "counted 0", "reply": {"artifact": {"lines": 0}}}
    retry = {"teller": [{"when": "FIVE", "reply": TELLER[1]}, TELLER[0], wrong]}
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    system = build(package, tmp_path / "s", world=world,
                   replies={"teller": [TELLER[0], wrong], "smith": {"smith": [{"files": rewritten}]}},
                   recorded_replies={**recorded(package), "retry-e0001": retry})

    out = system.run(dict(TASK))
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert out.status == "not_accepted" and "no-gain" in out.stages and "promote" not in out.stages
    assert "passes on the tree with no call to a tool the change brings (lines.count)" in fix["why"]
    assert system.hurm.runtime.logged("promoted") == []
    assert not list(system.hurm.human.dir.glob("*adopt*.question.json"))


def test_no_case_joins_the_set_while_an_adoption_looks_at_it(projects, tmp_path, monkeypatch):
    """From its last look at the cases until the package is written, an adoption holds the set of
    every system of the tree: a case added meanwhile waits, and is added after."""
    import fcntl
    import threading
    system, at, package = sealed_tree(projects, tmp_path)
    runtime, real, seen = system.hurm.runtime, tree.write_into, {}

    def watched(package_dir, sealed_dir, **k):
        with open(runtime.dir / ".cases.lock", "w") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                seen["held"] = False
            except OSError:
                seen["held"] = True
        late = threading.Thread(target=runtime.add_case, args=({"id": "late", "payload": {"note": "memo.txt"}, "expect": {"status": "accepted"}},))
        late.start()
        late.join(0.3)
        seen["waited"] = late.is_alive()
        seen["thread"] = late
        return real(package_dir, sealed_dir, **k)
    monkeypatch.setattr(tree, "write_into", watched)
    answer(system)
    assert system.fix()[0]["adopted"] is True
    seen["thread"].join(5)
    assert seen["held"] is True and seen["waited"] is True
    assert (runtime.dir / "cases" / "late.json").is_file()     # added, once the adoption was written


def test_what_cannot_be_taken_back_is_said(projects, tmp_path, monkeypatch):
    """The second file cannot be written, and the first cannot be put back either. Every other file
    is still put back, and the failure names the one that is not as it was."""
    system, at, package = sealed_tree(projects, tmp_path)
    (package / "agents" / "teller.yaml.adopting").write_text("somebody's own file\n")   # a name a write might have taken
    before, real, n = files_of(package), os.replace, []

    def fails(src, dst):                             # the second file going in, and the first coming back
        n.append(dst)
        if len(n) == 2 or len(n) > 2 and Path(dst).name == "teller.yaml":
            raise OSError("no space left on device")
        return real(src, dst)
    monkeypatch.setattr(tree.os, "replace", fails)
    with pytest.raises(packages.PackageError, match="could not be taken back whole; not as they were: agents/teller.yaml"):
        tree.write_into(package, at)
    monkeypatch.undo()
    now = files_of(package)
    assert {k: v for k, v in now.items() if k != "agents/teller.yaml"} == {k: v for k, v in before.items() if k != "agents/teller.yaml"}
    assert now["agents/teller.yaml.adopting"] == b"somebody's own file\n"
    assert not [name for name in now if name.endswith(".adopting") and name != "agents/teller.yaml.adopting"]


def test_the_builder_asked_is_in_the_log_of_tool_calls(projects, tmp_path):
    """Asked from a run or from the record, the assignment is a tool call like any other."""
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME), change(projects)])
    calls = [c for c in system.hurm.runtime.logged("tool-calls") if c["name"] == "ask.smith"]
    assert len(calls) == 1 and calls[0]["outcome"] == "ok"
    system.fix()
    assert len([c for c in system.hurm.runtime.logged("tool-calls") if c["name"] == "ask.smith"]) == 2


def test_a_file_of_the_package_is_not_taken_for_a_half_written_one(projects, tmp_path):
    """The package and the tree both hold a file named as a half-written file once was. The write
    takes no name that is somebody's: the file is there afterwards, as it was."""
    system, at, package = sealed_tree(projects, tmp_path)
    mine = tmp_path / "mine"
    shutil.copytree(at, mine)
    for folder in (mine / "tree" / "target", package):
        (folder / "agents" / "teller.yaml.adopting").write_text("somebody's own file\n")
    assert tree.write_into(package, mine) == ["agents/teller.yaml", "cases.yaml", "tools/count.py", "tooluse.yaml"]
    assert (package / "agents" / "teller.yaml.adopting").read_text() == "somebody's own file\n"
    assert files_of(package) == files_of(mine / "tree" / "target")


# -- a fifth reading: one system reached twice, a child nobody reaches, what a file is besides its text

def test_a_child_two_tools_reach_is_one_system(projects, tmp_path):
    """The builder is reached under two names. It is one system: copied once, in the baseline
    once, and held once when the tree is adopted (held twice, the adoption would wait for itself)."""
    path = projects / "tree-target" / "tooluse.yaml"
    text = path.read_text()
    entry = next(line for line in text.splitlines() if "name: ask.smith" in line)
    path.write_text(text.replace(entry, entry + "\n" + entry.replace("ask.smith", "ask.smith2")))
    system, out = run(projects, tmp_path, [change(projects, {"tree/target/tooluse.yaml": lambda t: path.read_text() + ENTRY})])
    assert "promote" in out.stages
    assert len(tree.units(system.hurm)) == 2
    answer(system)
    assert system.fix()[0]["adopted"] is True


def test_a_child_no_tool_reaches_is_still_in_the_copy(projects, tmp_path):
    """The package names a child that no tool of it reaches. The system is built all the same, and
    the copy a builder is given holds that child too: without it the copy would be no package."""
    shutil.copytree(projects / "tree-builder", projects / "idle")
    system_yaml = projects / "tree-target" / "system.yaml"
    system_yaml.write_text(system_yaml.read_text().replace("  smith: ../tree-builder", "  smith: ../tree-builder\n  idle: ../idle"))
    system, out = run(projects, tmp_path, [change(projects)])
    assert "promote" in out.stages, system.hurm.runtime.logged("fixes")[-1]["why"]
    assert (promoted(system) / "tree" / "idle" / "system.yaml").is_file()


def test_a_file_keeps_its_mode_through_a_write_and_through_one_taken_back(projects, tmp_path, monkeypatch):
    """A file of the package that may be run may still be run after an adoption rewrote it, and
    after one that failed and was taken back. A file the tree brings has the mode it has there."""
    system, at, package = sealed_tree(projects, tmp_path)
    (package / "tooluse.yaml").chmod(0o755)
    (package / "agents" / "teller.yaml").chmod(0o444)            # may not be written: put back all the same
    (at / "tree" / "target" / "tools" / "count.py").chmod(0o750)
    real, n, before = os.replace, [], files_of(package)

    def fails(src, dst):
        n.append(dst)
        if len(n) == 3:
            raise OSError("no space left on device")
        return real(src, dst)
    monkeypatch.setattr(tree.os, "replace", fails)
    with pytest.raises(OSError):
        tree.write_into(package, at)
    monkeypatch.undo()
    assert (package / "tooluse.yaml").stat().st_mode & 0o7777 == 0o755
    assert (package / "agents" / "teller.yaml").stat().st_mode & 0o7777 == 0o444
    assert files_of(package) == before and not [p for p in package.rglob("*.adopting")]
    tree.write_into(package, at)
    assert (package / "tooluse.yaml").stat().st_mode & 0o7777 == 0o755
    assert (package / "tools" / "count.py").stat().st_mode & 0o7777 == 0o750


def test_a_file_that_cannot_be_read_back_ends_the_try_and_not_the_run(projects, tmp_path, monkeypatch):
    """The builder handed its files in, and reading them back fails on the disk. The run goes on
    to its Output; what was tried is written down."""
    def unreadable(at):
        raise OSError("input/output error")
    monkeypatch.setattr(tree, "changes", unreadable)
    system, out = run(projects, tmp_path, [change(projects)])
    assert out.status == "blocked" and system.hurm.runtime.logged("promoted") == []
    assert "could not be taken through the gate (OSError" in system.hurm.runtime.logged("fixes")[-1]["why"]


def test_a_case_whose_system_cannot_be_built_has_failed(projects, tmp_path, monkeypatch):
    """Building the system for a case raises. The case has failed; the cases after it are run."""
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME)])
    runtime, real, n = system.hurm.runtime, system.hurm.runtime.rebuild, []

    def once(**k):
        n.append(1)
        if len(n) == 1:
            raise OSError("no such folder")
        return real(**k)
    monkeypatch.setattr(runtime, "rebuild", once)
    first, second = runtime.run_cases(runtime.cases() * 2)
    assert first["passed"] is False and first["status"] == "not run" and "OSError" in first["detail"] and first["called"] == []
    assert second["passed"] is True


def test_the_one_who_holds_the_cases_is_not_made_to_wait_for_itself(projects, tmp_path):
    """Whoever holds the cases of a system may add one, and may ask to hold them again. Held from
    two objects that stand for the same state, it is still one holding."""
    system, at, package = sealed_tree(projects, tmp_path)
    runtime = system.hurm.runtime
    done = []

    def inside():
        with runtime.holding_cases():
            with runtime.holding_cases():
                runtime.add_case({"id": "one-more", "payload": {"note": "memo.txt"}, "expect": {"status": "accepted"}})
                done.append(True)
    worker = threading.Thread(target=inside, daemon=True)
    worker.start()
    worker.join(10)
    assert done == [True] and (runtime.dir / "cases" / "one-more.json").is_file()


# -- a sixth reading: a case that was never asked, a program that forks, a file nobody reached

def test_a_case_that_cannot_be_laid_out_has_failed_and_fixed_nothing(projects, tmp_path, monkeypatch):
    """A case gives a file under a path that is a file of the world. It cannot be laid out: it has
    failed, apart from the cases that were asked, and the set goes on. And where the package as it
    stands could not be asked, a change is not said to have fixed anything: the try ends."""
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME)])
    runtime = system.hurm.runtime
    under = {"id": "under-a-file", "world": {"memo.txt": "one\n", "memo.txt/child.txt": "x"},
             "payload": {"note": "memo.txt"}, "expect": {"status": "accepted"}, "replies": {"teller": [{"artifact": {}}]}}
    first, second = runtime.run_cases([under] + runtime.cases()[:1])
    assert first["passed"] is False and first["began"] is False and second["began"] is True

    package, state = projects / "tree-target", tmp_path / "again"
    world = case_world(tmp_path / "again-world", None, {"world": NOTE})
    replies = {"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": change(projects)}]}}
    other = build(package, state, replies=replies, answers={}, world=world, recorded_replies=recorded(package))
    real, n = other.hurm.runtime.rebuild, []

    def once(**k):                                               # the package as it stands, asked the first time
        n.append(1)
        if len(n) == 1:
            raise OSError("input/output error")
        return real(**k)
    monkeypatch.setattr(other.hurm.runtime, "rebuild", once)
    out = other.run(dict(TASK))                                  # the same change is promoted when nothing fails
    assert out.status == "blocked" and other.hurm.runtime.logged("promoted") == []
    assert "could not be asked" in other.hurm.runtime.logged("fixes")[-1]["why"]


def test_a_child_of_the_program_that_holds_the_cases_waits(projects, tmp_path):
    """The program holds the cases and forks. Its child is another program: it holds nothing, and
    waits as any other would."""
    import signal
    system, at, package = sealed_tree(projects, tmp_path)
    runtime = system.hurm.runtime
    with runtime.holding_cases():
        child = os.fork()
        if child == 0:                                           # 0: it waited. 1: it went in
            signal.signal(signal.SIGALRM, lambda *a: os._exit(0))
            signal.alarm(1)
            try:
                with runtime.holding_cases():
                    os._exit(1)
            finally:
                os._exit(2)
        _, status = os.waitpid(child, 0)
    assert os.waitstatus_to_exitcode(status) == 0


def test_a_file_the_write_never_reached_is_not_touched_by_taking_it_back(projects, tmp_path, monkeypatch):
    """Nothing can be put in place, going or coming back. What the write never reached stays as
    it was; what it did reach and cannot be put back is named; no file of the package is gone."""
    system, at, package = sealed_tree(projects, tmp_path)
    before, real, n = files_of(package), os.replace, []
    monkeypatch.setattr(tree.os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("read-only file system")))
    with pytest.raises(OSError, match="read-only"):              # nothing was reached: nothing to take back
        tree.write_into(package, at)
    assert files_of(package) == before

    def after_two(src, dst):
        n.append(dst)
        if len(n) > 2:
            raise OSError("read-only file system")
        return real(src, dst)
    monkeypatch.setattr(tree.os, "replace", after_two)
    from records import PackageError
    with pytest.raises(PackageError, match="could not be taken back whole") as failed:
        tree.write_into(package, at)
    monkeypatch.undo()
    now = files_of(package)
    assert set(now) >= set(before) - {"tools/count.py"} and not [p for p in package.rglob("*.adopting")]
    assert all(now[path] == before[path] or path in str(failed.value) for path in before if path in now)


def test_a_child_named_by_a_child_that_came_with_its_folder_is_copied(projects, tmp_path):
    """A child no tool reaches lies inside the package, and names a child of its own beside the
    package. The first came with the folder; the second is copied too."""
    shutil.copytree(projects / "tree-builder", projects / "tree-target" / "inner")
    shutil.copytree(projects / "tree-builder", projects / "outer")
    inner = projects / "tree-target" / "inner" / "system.yaml"
    assert "systems: {}" in inner.read_text()
    inner.write_text(inner.read_text().replace("systems: {}", "systems:\n  outer: ../../outer"))
    system_yaml = projects / "tree-target" / "system.yaml"
    system_yaml.write_text(system_yaml.read_text().replace("  smith: ../tree-builder", "  smith: ../tree-builder\n  inner: inner"))
    system, out = run(projects, tmp_path, [change(projects)])
    made = Path(system.hurm.runtime.logged("builds")[-1]["at"])
    assert (made / "tree" / "outer" / "system.yaml").is_file() and (made / "tree" / "target" / "inner" / "system.yaml").is_file()


def test_an_approval_whose_files_cannot_be_read_does_not_end_the_pass(projects, tmp_path, monkeypatch):
    """The human approved, and the package cannot be read when the approval is taken up. Nothing
    is adopted, the pass over the errors goes on, and a human is told."""
    system, out = run(projects, tmp_path, [change(projects)])
    before = files_of(projects / "tree-target")
    answer(system)

    def unreadable(hurm):
        raise OSError("input/output error")
    monkeypatch.setattr(tree, "baseline", unreadable)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["frozen"] is True and "OSError" in tried[0]["why"]
    monkeypatch.undo()
    assert files_of(projects / "tree-target") == before and system.hurm.runtime.open_errors()


# -- a seventh reading: a case that was not asked is evidence of nothing, wherever it is looked at

def test_a_case_that_was_not_asked_passes_nowhere(projects, tmp_path, monkeypatch):
    """A case whose system could not be built was not run, whatever it expects: an error too. In
    the final check it is a case that failed, never one that is unstable."""
    system, out = run(projects, tmp_path, [change(projects, OTHER_NAME)])
    runtime, real = system.hurm.runtime, system.hurm.runtime.rebuild
    monkeypatch.setattr(runtime, "rebuild", lambda **k: (_ for _ in ()).throw(OSError("no such folder")))
    wants_an_error = {**runtime.cases()[0], "expect": {"status": "error"}}
    result = runtime.run_cases([wants_an_error])[0]
    assert result["passed"] is False and result["status"] == "not run" and "could not be set up" in result["problems"][0]

    case = runtime.cases()[0]
    proposal = Proposal("p1", "x", "prompts", "teller", "as it is", "none", {"passed_with": [case["id"]]})
    report = runtime.final_check(proposal)
    assert report["passed"] is False and report["unstable"] == []
    monkeypatch.setattr(runtime, "rebuild", real)


def test_a_comparison_that_was_not_run_shows_no_need_of_the_tool(projects, tmp_path, monkeypatch):
    """The task is run once more with the tools the change brings emptied, and that run cannot be
    set up. That is not a task that needs the tool: nothing is promoted."""
    package, state = projects / "tree-target", tmp_path / "s"
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    replies = {"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": change(projects)}]}}
    system = build(package, state, replies=replies, answers={}, world=world, recorded_replies=recorded(package))
    runtime = system.hurm.runtime
    cases, rebuild = runtime.run_cases, runtime.rebuild

    def watched(*a, **k):
        if k.get("emptied"):
            monkeypatch.setattr(runtime, "rebuild", lambda **kw: (_ for _ in ()).throw(OSError("input/output error")))
            try:
                return cases(*a, **k)
            finally:
                monkeypatch.setattr(runtime, "rebuild", rebuild)
        return cases(*a, **k)
    monkeypatch.setattr(runtime, "run_cases", watched)
    out = system.run(dict(TASK))
    assert out.status == "blocked" and runtime.logged("promoted") == []
    assert "could not be asked with the tools emptied" in runtime.logged("fixes")[-1]["why"]


def test_a_child_forked_while_another_thread_holds_the_cases_is_not_stuck(projects, tmp_path):
    """One thread holds the cases, another forks. The child holds nothing and is held by nothing
    of its parent's: once the parent lets go, it goes in."""
    import signal
    import warnings
    system, at, package = sealed_tree(projects, tmp_path)
    runtime = system.hurm.runtime
    holding, let_go = threading.Event(), threading.Event()

    def holder():
        with runtime.holding_cases():
            holding.set()
            let_go.wait(20)
    worker = threading.Thread(target=holder, daemon=True)
    worker.start()
    assert holding.wait(10)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)      # a fork with threads: what is being looked at
        child = os.fork()
    if child == 0:                                               # 0: it went in. 3: it never did
        signal.signal(signal.SIGALRM, lambda *a: os._exit(3))
        signal.alarm(10)
        try:
            with runtime.holding_cases():
                os._exit(0)
        finally:
            os._exit(2)
    let_go.set()
    worker.join(10)
    _, status = os.waitpid(child, 0)
    assert os.waitstatus_to_exitcode(status) == 0


def test_a_file_that_cannot_be_read_when_a_write_is_taken_back_is_put_back(projects, tmp_path, monkeypatch):
    """A file went in, and then cannot be read: not to check the write, not to see whether it was
    reached. It is put back all the same."""
    system, at, package = sealed_tree(projects, tmp_path)
    before, real, read, n = files_of(package), os.replace, Path.read_bytes, []

    def counted(src, dst):
        n.append(dst)
        return real(src, dst)

    def unreadable(self):
        if n and self == package / "agents" / "teller.yaml":
            raise OSError("input/output error")
        return read(self)
    monkeypatch.setattr(tree.os, "replace", counted)
    monkeypatch.setattr(Path, "read_bytes", unreadable)
    with pytest.raises(OSError, match="input/output"):
        tree.write_into(package, at)
    monkeypatch.undo()
    assert files_of(package) == before

# -- a task that failed is the task tried again (#243): an error's id is counted anew in every state

CARRIED = {"id": "retry-e0001", "world": {"memo.txt": "one\ntwo\n"}, "payload": {"note": "memo.txt"},
           "expect": {"status": "accepted"}}
CARRIED_REPLIES = {"retry-e0001": {"teller": [{"call": {"tool": "lines.count", "args": {"path": "memo.txt"}}},
                                              {"when": "counted 2", "reply": {"artifact": {"lines": 2}}}]}}


def carried_before(projects):
    """The package as an earlier fix left it: `retry-e0001` came with that fix, for another task."""
    path = projects / "tree-target" / "cases.yaml"
    path.write_text(path.read_text().rstrip("\n") + "\n\n" + yaml.safe_dump([CARRIED], sort_keys=False))


def test_a_case_carried_by_an_earlier_fix_does_not_stand_for_the_task_that_failed(projects, tmp_path):
    """The package holds `retry-e0001` from an earlier fix; a new state counts its first error
    e0001 again, for another task. The tree fixes the case the package holds and not the task that
    failed, which is tried under an id of its own and has nothing to pass with: nothing is promoted."""
    carried_before(projects)
    package = projects / "tree-target"
    replies = {k: v for k, v in recorded(package).items() if k != "retry-e0001"} | CARRIED_REPLIES
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    system = build(package, tmp_path / "s", replies={"teller": json.loads(json.dumps(TELLER)),
                                                     "smith": {"smith": [{"files": change(projects)}]}},
                   answers={}, world=world, recorded_replies=replies)
    out = system.run(dict(TASK))
    assert system.hurm.runtime.open_errors()[0]["id"] == "e0001"
    assert "promote" not in out.stages and system.hurm.runtime.logged("promoted") == []
    assert not list(system.hurm.human.dir.glob("*.question.json"))
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert "retry-e0001-2, the task that failed, fails with it as well" in fix["why"]


def test_the_task_that_failed_takes_an_id_nobody_holds_and_is_carried_beside_the_other(projects, tmp_path):
    """The same, with the task that failed answerable: it is tried as `retry-e0001-2`, the tree is
    promoted for it, and the case the package held is kept as it was."""
    carried_before(projects)
    package = projects / "tree-target"
    again = {"retry-e0001-2": recorded(package)["retry-e0001"]}
    replies = {k: v for k, v in recorded(package).items() if k != "retry-e0001"} | CARRIED_REPLIES | again
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    system = build(package, tmp_path / "s", replies={"teller": json.loads(json.dumps(TELLER)),
                                                     "smith": {"smith": [{"files": change(projects)}]}},
                   answers={}, world=world, recorded_replies=replies)
    out = system.run(dict(TASK))
    assert "promote" in out.stages
    asked = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert asked["evidence"]["must_fix"] == ["retry-e0001-2"] and asked["report"]["must_fix"] == {"retry-e0001-2": True}
    held = yaml.safe_load((promoted(system) / "tree" / "target" / "cases.yaml").read_text())
    assert [c["id"] for c in held] == ["lists-then-says", "retry-e0001", "retry-e0001-2"]
    assert held[1] == CARRIED and held[2]["payload"] == TASK


def test_the_final_check_does_not_run_another_task_in_the_place_of_one_it_must_fix(projects, tmp_path):
    """Handed a case to fix whose id the regression set holds for another task, Runtime's final
    check does not run the one it holds instead: the report fails and names the clash."""
    from records import Proposal
    carried_before(projects)
    package = projects / "tree-target"
    system = build(package, tmp_path / "s", replies={}, recorded_replies={**recorded(package), **CARRIED_REPLIES})
    other = {"id": "retry-e0001", "payload": TASK, "expect": {"status": "accepted"}, "to": "teller"}
    proposal = Proposal("p", "smith", tree.SOURCE, tree.TARGET, "", "", {})
    report = system.hurm.runtime.final_check(proposal, [other], package_dir=package)
    assert report["clashes"] == ["retry-e0001"] and report["must_fix"] == {} and report["passed"] is False

# -- a pull request is made in a fresh copy: every package of the tree is held to what was tried

def test_a_copy_where_a_package_under_the_tree_moved_is_not_written(projects, tmp_path):
    """The tree was tried with the builder beside the target as it was then. A copy whose target is
    the same and whose builder is not is no copy of what was tried: nothing is written into it."""
    system, at, package = sealed_tree(projects, tmp_path)
    made_from = json.loads((at / "proposal.json").read_text())["baseline"]["packages"]
    assert set(made_from) == {".", "../tree-builder"}
    copy = tmp_path / "copy"
    for name in ("tree-target", "tree-builder"):
        shutil.copytree(projects / name, copy / name)
    note = copy / "tree-builder" / "system.yaml"
    note.write_text(note.read_text() + "# moved on\n")
    before = files_of(copy)
    with pytest.raises(tree.Moved, match="tree-builder: a package of the tree is not the one the tree was made from"):
        tree.write_into(copy / "tree-target", at, made_from=made_from)
    assert files_of(copy) == before
    shutil.rmtree(copy / "tree-builder")
    with pytest.raises(tree.Moved, match="tree-builder"):          # a package that is not there at all moved too
        tree.write_into(copy / "tree-target", at, made_from=made_from)
    shutil.copytree(projects / "tree-builder", copy / "tree-builder")
    assert tree.write_into(copy / "tree-target", at, made_from=made_from)
    assert files_of(copy / "tree-target") == files_of(at / "tree" / "target")


@pytest.mark.parametrize("moved", [False, True], ids=["as tried", "builder moved after the try"])
def test_a_pull_request_is_made_only_from_the_tree_that_was_tried(projects, tmp_path, on_github, monkeypatch, moved):
    """With `via: pull_request`, the builder (a package beside the target) changes and is pushed
    after the tree was tried and before the pull request is made. The target is as it was; the
    pull request is not made all the same, the question is put as a file, and its approval is
    stale. As tried, the pull request is made."""
    from hurm.runtime import Runtime
    clone = on_github["clone"]
    human = projects / "tree-target" / "human.yaml"                 # by hand: the files stay as change() reads them
    human.write_text(human.read_text().replace("{point: adopt_or_rollback,", "{point: adopt_or_rollback, via: pull_request,"))
    for name in ("tree-target", "tree-builder"):
        shutil.copytree(projects / name, clone / name)
    package = clone / "tree-target"
    git("add", "-A", cwd=clone)
    git("commit", "-q", "-m", "the packages", cwd=clone)
    git("push", "-q", "-u", "origin", "main", cwd=clone)
    real, note = Runtime.final_check, clone / "tree-builder" / "system.yaml"

    def after_the_try(self, *a, **k):
        if moved and "moved on" not in note.read_text():
            note.write_text(note.read_text() + "# moved on\n")
            git("commit", "-q", "-am", "the builder moves on", cwd=clone)
            git("push", "-q", "origin", "main", cwd=clone)
        return real(self, *a, **k)
    monkeypatch.setattr(Runtime, "final_check", after_the_try)
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    replies = {"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": change(projects)}]}}
    system = build(package, tmp_path / "s", replies=replies, answers={}, world=world,
                   recorded_replies=recorded(projects / "tree-target"))
    system.run(dict(TASK))
    fix = system.hurm.runtime.logged("fixes")[-1]
    pulls = logged_by_gh(on_github["gh"], "pull")
    if not moved:
        assert fix["pull_request"] == "https://github.com/example/repo/pull/1" and len(pulls) == 1
        return
    assert "pull_request" not in fix and fix["question"] and pulls == []
    asked = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert "tree-builder: a package of the tree is not the one" in asked["not_a_pull_request"]
    answer(system)
    tried = system.fix()
    assert tried[0]["adopted"] is False and tried[0]["stale"] is True
    assert not (package / "tools" / "count.py").exists()


# -- a change that brings no tool: the error goes on to an Evolver, through the Evolver's own gate

TUNER = """role: evolver
recreate:
  model: small
  config_version: "1"
  seed: 1
  temperature: 0
  requires: [target]
  reads: [prompts]
  writes: [prompts, log]
  tools: []
act:
  kind: model
  max_steps: 2
  prompt: |
    Propose the teller's whole new prompt for the run that failed.

    {payload}

    {tools}

    {observations}
evaluate:
  max_attempts: 1
  criteria: []
improve: {n: 1}
"""
SAYS_FIVE = {"id": "says-five", "world": NOTE, "payload": TASK, "expect": {"status": "accepted"}}


def with_tuner(projects, then="ask.tuner") -> Path:
    """The fixture, with an Evolver beside the builder: an error the builder answers with no tool
    goes on to it (`improve.then`)."""
    package = projects / "tree-target"
    (package / "agents" / "tuner.yaml").write_text(TUNER)
    (package / "tooluse.yaml").write_text((package / "tooluse.yaml").read_text()
                                          + "  - {name: ask.tuner, kind: delegate, agent: tuner, timeout_s: 600}\n")
    teller = package / "agents" / "teller.yaml"
    teller.write_text(teller.read_text().replace("answer.right, ask.smith]", "answer.right, ask.smith, ask.tuner]").replace(
        "improve: {n: 2, by: ask.smith}", f"improve: {{n: 2, by: ask.smith, then: {then}}}"))
    return package


def prompt_alone(package) -> dict:
    """What the builder hands in: the list of tools as it was, and a word more in the teller's prompt."""
    return {"tree/target/tooluse.yaml": (package / "tooluse.yaml").read_text(),
            "tree/target/agents/teller.yaml": (package / "agents" / "teller.yaml").read_text().replace(
                "do not guess", "do not guess; FIVE")}


def proposed(package, case=SAYS_FIVE) -> dict:
    """What the Evolver proposes: the teller's prompt with the word, and the case that shows the error."""
    prompt = yaml.safe_load((package / "agents" / "teller.yaml").read_text())["act"]["prompt"]
    return {"artifact": {"source": "prompts", "name": "teller", "text": prompt.replace("do not guess", "do not guess; FIVE"),
                         "reason": "the teller has no tool that counts: it is told the answer",
                         **({"case": case} if case else {})}}


def handed_on(projects, tmp_path, smith, tuner, human=None, then="ask.tuner"):
    package = with_tuner(projects, then)
    again = {**recorded(package), "says-five": {"teller": [{"when": "FIVE", "reply": {"artifact": {"lines": 5}}}]}}
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    replies = {"teller": json.loads(json.dumps(TELLER)), "smith": {"smith": [{"files": f(package) if callable(f) else f} for f in smith]},
               "tuner": [t(package) if callable(t) else t for t in tuner]}
    system = build(package, tmp_path / "s", replies=replies, answers=human or {}, world=world, recorded_replies=again)
    return system, system.run(dict(TASK))


def test_an_error_a_builder_answers_with_no_tool_goes_on_to_the_evolver(projects, tmp_path):
    """The builder changes the teller's prompt and brings no tool: refused. The same error is then
    handed to the Evolver the agent names, whose proposal is compared with the baseline as any
    proposal of its is, and promoted. Both tries are in the record, the first saying where it went."""
    system, out = handed_on(projects, tmp_path, [prompt_alone], [proposed])
    runtime = system.hurm.runtime
    first, second = runtime.logged("fixes")
    assert (first["by"], first["adopted"], first["handed_on"]) == ("ask.smith", False, "ask.tuner")
    assert "brings no tool" in first["why"]
    assert (second["by"], second["error"]) == ("ask.tuner", first["error"]) and "handed_on" not in second
    assert "promote" in out.stages and "improve: ask.tuner returned accepted: promoted" in out.detail
    tuner = next(r for r in runtime.fleet() if r["agent"] == "tuner")
    assert tuner["artifact"]["evidence"]["must_fix"] == ["says-five"] and tuner["artifact"]["evidence"]["fixed"] == ["says-five"]
    assert [p["proposal"] for p in runtime.logged("promoted")] == [second["proposal"]]   # the Evolver's, and no tree of the builder's
    assert second["proposal"] != first["proposal"] and runtime.logged("promoted")[0]["files"] == ["agents/teller.yaml", "cases.yaml"]
    assert "FIVE" not in (projects / "tree-target" / "agents" / "teller.yaml").read_text()


def test_what_the_builder_wrote_is_not_what_the_evolver_is_handed(projects, tmp_path):
    """The Evolver is handed the error, as it would be had the agent named it alone: the run, the
    task, what failed. Nothing of the builder's change set is in it."""
    system, _ = handed_on(projects, tmp_path, [prompt_alone], [proposed])
    asked = next(a for a in system.hurm.runtime.logged("assignments") if a["to"] == "tuner")
    assert "FIVE" not in json.dumps(asked) and "smith" not in json.dumps(asked.get("payload", {}))


def test_an_approval_adopts_what_the_evolver_proposed_for_the_error_the_builder_left(projects, tmp_path):
    """With the owner's approval there, the Evolver's version of the prompt is adopted, the error
    is closed, and the task is done again with it."""
    package = with_tuner(projects)
    again = {**recorded(package), "says-five": {"teller": [{"when": "FIVE", "reply": {"artifact": {"lines": 5}}}]}}
    world = case_world(tmp_path / "s-world", None, {"world": NOTE})
    replies = {"teller": json.loads(json.dumps(TELLER)) + [{"when": "FIVE", "reply": {"artifact": {"lines": 5}}}],
               "smith": {"smith": [{"files": prompt_alone(package)}]}, "tuner": [proposed(package)]}
    system = build(package, tmp_path / "s", replies=replies, answers={"adopt_or_rollback": [{"choice": "approve"}]},
                   world=world, recorded_replies=again)
    out = system.run(dict(TASK))
    runtime = system.hurm.runtime
    assert out.status == "accepted" and out.artifact == {"lines": 5}
    assert [f["adopted"] for f in runtime.logged("fixes")] == [False, True] and runtime.open_errors() == []
    assert "FIVE" in system.hurm.memory.read("prompts", "teller")


@pytest.mark.parametrize("smith, why", [
    (lambda package: {"tree/target/tooluse.yaml": (package / "tooluse.yaml").read_text()}, "changed nothing"),
    (lambda package: {**prompt_alone(package), "tree/target/oracles/right.py": "print('{}')\n"}, "a human's to change"),
])
def test_a_change_refused_for_another_reason_is_not_handed_on(projects, tmp_path, smith, why):
    """Only a change that brings no tool is an Evolver's matter. A builder that hands in nothing,
    or reaches for what is a human's, has failed as a builder: the error stays with the record."""
    system, out = handed_on(projects, tmp_path, [smith], [proposed])
    fixes = system.hurm.runtime.logged("fixes")
    assert len(fixes) == 1 and why in fixes[0]["why"] and "handed_on" not in fixes[0]
    assert [a["to"] for a in system.hurm.runtime.logged("assignments") if a["to"] == "tuner"] == []


def test_a_tool_that_works_is_the_builders_and_the_evolver_is_not_asked(projects, tmp_path):
    system, out = handed_on(projects, tmp_path, [lambda package: change_with_tuner(projects)], [proposed])
    fixes = system.hurm.runtime.logged("fixes")
    assert len(fixes) == 1 and fixes[0]["by"] == "ask.smith" and "promote" in out.stages
    assert [a["to"] for a in system.hurm.runtime.logged("assignments") if a["to"] == "tuner"] == []


def change_with_tuner(projects) -> dict:
    """The builder's tool, for the fixture as `with_tuner` left it."""
    target = projects / "tree-target"
    return {"tree/target/tools/count.py": COUNT,
            "tree/target/tooluse.yaml": (target / "tooluse.yaml").read_text() + ENTRY,
            "tree/target/agents/teller.yaml": (target / "agents" / "teller.yaml").read_text().replace(
                "ask.smith, ask.tuner]", "ask.smith, ask.tuner, lines.count]")}


def test_an_error_handed_on_is_handed_on_once(projects, tmp_path):
    """The Evolver's proposal shows nothing. The error is not taken back to the builder in the same
    pass: two tries, and it stays open."""
    system, out = handed_on(projects, tmp_path, [prompt_alone, prompt_alone], [lambda package: proposed(package, case=None)])
    runtime = system.hurm.runtime
    assert [f["by"] for f in runtime.logged("fixes")] == ["ask.smith", "ask.tuner"]
    assert [f["adopted"] for f in runtime.logged("fixes")] == [False, False] and len(runtime.open_errors()) == 1
    assert len(runtime.logged("builds")) == 1


def test_an_error_fixed_from_the_record_is_handed_on_the_same_way(projects, tmp_path):
    """The first pass: the builder hands in nothing at all. Later, from the record, the builder
    brings a prompt alone, and the error goes on to the Evolver there too."""
    nothing = lambda package: {"tree/target/tooluse.yaml": (package / "tooluse.yaml").read_text()}    # noqa: E731
    system, out = handed_on(projects, tmp_path, [nothing, prompt_alone], [proposed])
    assert len(system.hurm.runtime.logged("fixes")) == 1
    tried = system.fix()
    assert [(t["by"], t["adopted"]) for t in tried] == [("ask.smith", False), ("ask.tuner", False)]
    assert tried[0]["handed_on"] == "ask.tuner" and tried[1]["proposal"] == system.hurm.runtime.logged("promoted")[-1]["proposal"]


def test_an_answer_said_wrong_with_nothing_expected_goes_past_the_builder_to_the_evolver(projects, tmp_path):
    """The teller's answer was accepted, and someone outside says it is wrong, with only the reason.
    The task is accepted as things stand, so no tool could be shown to fix it: no builder is asked.
    An Evolver can bring a case that shows the error, so the error goes on to the one the agent
    names. Both are in the record."""
    package = with_tuner(projects)
    system = build(package, tmp_path / "s", answers={}, world=case_world(tmp_path / "s-world", None, {"world": NOTE}),
                   replies={"teller": [{"artifact": {"lines": 5}}], "smith": {"smith": []},
                            "tuner": [{"blocker": "nothing in the prompt makes it count"}]})
    out = system.run(dict(TASK))
    assert out.status == "accepted"
    error = system.wrong(out.run_id, "the note has a sixth line on the back")
    tried = system.fix()
    assert [(t["by"], t["adopted"]) for t in tried] == [("ask.smith", False), ("ask.tuner", False)]
    assert tried[0]["handed_on"] == "ask.tuner" and "nothing expected" in tried[0]["why"]
    assert system.hurm.runtime.logged("builds") == []
    assert [e["id"] for e in system.hurm.runtime.open_errors()] == [error["id"]]


def test_the_one_an_error_goes_on_to_is_not_a_tool_of_the_task(projects, tmp_path):
    """`then`, as `by`, is Improve's: the model doing the task is not offered it."""
    system, _ = handed_on(projects, tmp_path, [prompt_alone], [proposed])
    teller = system.agents["teller"]
    assert {"ask.smith", "ask.tuner"} <= teller.act.reserved(teller)


@pytest.mark.parametrize("improve_part, said", [
    ("{n: 2, by: ask.smith, then: ask.smith}", "the builder itself"),
    ("{n: 2, by: ask.smith, then: notes.list}", "not a delegate tool"),
    ("{n: 2, by: ask.smith, then: ask.nobody}", "on its whitelist"),
    ("{n: 2, by: ask.tuner, then: ask.smith}", "only a builder"),
    ("{n: 1, then: ask.tuner}", "has no use"),
    ("{n: 2, by: ask.smith, then: ask.again}", "is a builder"),
])
def test_a_second_hand_that_cannot_take_the_error_is_found_at_load(projects, improve_part, said):
    package = with_tuner(projects)
    teller = package / "agents" / "teller.yaml"
    (package / "tooluse.yaml").write_text((package / "tooluse.yaml").read_text()           # the builder, under a second name
                                          + "  - {name: ask.again, kind: delegate, system: smith, timeout_s: 600}\n")
    teller.write_text(teller.read_text().replace("ask.smith, ask.tuner]", "ask.smith, ask.tuner, ask.again]"))
    teller.write_text(teller.read_text().replace("improve: {n: 2, by: ask.smith, then: ask.tuner}", f"improve: {improve_part}"))
    with pytest.raises(packages.PackageError, match=said):
        packages.load(package)

