"""projects/tool-builder: an ordinary package that writes, into a copy of another package, the
tool one of its runs lacked. Its work is accepted by an oracle that runs the tool on the cases
of a contract; the builder is shown the contract and never the cases."""
import hashlib
import json
import subprocess
import sys

import pytest
import yaml
from conftest import FIXTURES, ROOT, case, run_case

import package as packages
from interface import Interface

BUILDER = ROOT / "projects" / "tool-builder"
PAGE = ROOT / "bench" / "case1" / "merge-conflicts.md"
CASES = ROOT / "bench" / "case1" / "merge-conflicts-cases.json"
CHECK = ROOT / "bench" / "case1" / "contract_check.py"
TOOL = FIXTURES / "tools" / "conflicts.py"
NAME = "a-desk-with-no-tool-that-merges"
AT = "tree/target/tools/conflicts.py"


def recorded() -> dict:
    return case(BUILDER, NAME)["replies"]["builder"][0]["files"]


def test_the_package_is_accepted(projects):
    assert packages.check(packages.read(projects / "tool-builder"), projects / "tool-builder") == []


def test_the_contract_the_builder_reads_is_the_page_as_published():
    held = yaml.safe_load((BUILDER / "memory.yaml").read_text())["sources"][1]
    assert held["id"] == "contracts" and held["items"]["merge-conflicts"] == PAGE.read_text()
    assert yaml.safe_load((BUILDER / "human.yaml").read_text())["protected"] == ["contracts"]


def test_the_oracle_is_the_runner_with_the_evaluators_cases_inside_it():
    """Not written by hand: made from the runner and the cases, and locked by its digest. A
    change to either that is not carried into the oracle fails here."""
    made = subprocess.run([sys.executable, str(CHECK), "--oracle", str(CASES)], capture_output=True, text=True)
    assert made.returncode == 0 and (BUILDER / "oracles" / "contract.py").read_text() == made.stdout
    tool = next(t for t in yaml.safe_load((BUILDER / "tooluse.yaml").read_text())["tools"] if t["name"] == "contract.holds")
    assert tool["sha256"] == hashlib.sha256(made.stdout.encode()).hexdigest()
    classes = [c["class"] for c in json.loads(CASES.read_text())["cases"]]
    assert all(classes.count(name) >= 3 for name in ("clean", "conflict", "missing", "base_changed"))


def test_the_recorded_tool_is_the_one_written_by_hand():
    assert recorded()[AT] == TOOL.read_text()


def test_a_tool_that_holds_to_the_contract_is_accepted(projects, tmp_path):
    system, out = run_case(projects / "tool-builder", tmp_path / "s", NAME)
    assert out.status == "accepted", (out.detail, out.failed)
    assert sorted(out.artifact["written"]) == sorted(recorded())
    assert (system.hurm.world / AT).read_text() == TOOL.read_text()        # delivered: the tree holds the tool


def test_a_tool_that_does_not_is_refused_and_told_where_not_what(projects, tmp_path):
    """Both attempts hand in a tool that never finds a conflict. The oracle says which cases
    failed and in what way; what it expected of them is in nothing the builder is shown."""
    never = TOOL.read_text().replace('found.append({"path": path, "regions": where})', "pass")   # right but for that
    assert never != TOOL.read_text()
    bad = {**recorded(), AT: never}
    system, out = run_case(projects / "tool-builder", tmp_path / "s", NAME, replies={"builder": [{"files": bad}, {"files": bad}]})
    assert out.status == "not_accepted"
    failed = next(f for f in out.failed if f["criterion"] == "the-contract-holds")
    said = failed["observation"]["said"]
    assert said["holds"] is False and any("(conflict): a path that conflicts is not reported" in p for p in said["problems"])
    shown = json.dumps(out.failed)
    for c in json.loads(CASES.read_text())["cases"]:
        for conflict in c["expect"].get("conflicts", []):
            assert str(conflict["regions"]) not in shown
    assert not (system.hurm.world / AT).exists()                           # nothing of a refused attempt is delivered


def test_the_builder_cannot_write_what_judges_the_package(projects, tmp_path):
    """Its own scope: tools, the tool list, the agents' files. The fence the tree goes through
    afterwards is a second line (tests/test_tree.py); this is the first."""
    more = {**recorded(), "tree/target/system.yaml": "name: other\n"}
    system, out = run_case(projects / "tool-builder", tmp_path / "s", NAME, replies={"builder": [{"files": more}, {"files": more}]})
    assert out.status != "accepted" and not (system.hurm.world / AT).exists()
    assert (system.hurm.world / "tree" / "target" / "system.yaml").read_text().startswith("name: small-desk")


# -- the whole loop, on the desk of the first benchmark case

DESK_CASE = "two-green-pull-requests-that-cannot-both-go-in"
ASK = {"call": {"tool": "merge.conflicts", "args": {"base": "files/c0", "ours": "diffs/11.diff", "theirs": "diffs/12.diff"}}}
READ = {"call": {"tool": "state.read", "args": {"path": "state.json", "start": 1, "end": 80}}}
ENTRY = '''  - name: merge.conflicts
    kind: script
    script: tools/conflicts.py
    sha256: "0"
    argv: [python3, "{script}", "{base}", "{ours}", "{theirs}"]
    args: {base: "^files/[0-9a-z]+$", ours: "^diffs/[0-9]+[.]diff$", theirs: "^(diffs/[0-9]+[.]diff|files/[0-9a-z]+)$"}
    max_chars: 4000
    timeout_s: 60
'''
NO_TOOL = "You have no tool that merges files."
HAS_TOOL = ("`merge.conflicts` merges them for you: `base` files/<merge base>, `ours` diffs/<lower number>.diff, "
            "`theirs` diffs/<higher number>.diff, or files/<main> for a pull request against main.")


def wired(projects):
    """The desk as first built, told who builds for it (bench/case1/wire.py): the tool builder as
    a child system, and the tool that reaches it as the one its errors go to."""
    sys.path.insert(0, str(ROOT / "bench" / "case1"))
    import wire
    desk = wire.wire(projects / "wired")
    assert packages.check(packages.read(desk), desk) == []
    assert not (ROOT / "projects" / "queue-desk" / "tools").exists()       # the desk as shipped has no builder and no tool
    assert "systems: {}" in (ROOT / "projects" / "queue-desk" / "system.yaml").read_text()
    return desk


def built(desk) -> dict:
    """What the builder is recorded as handing in: the tool written by hand, its entry, and the
    desk told that it has it."""
    prompt = (desk / "agents" / "desk.yaml").read_text()
    assert prompt.count(NO_TOOL) == 1
    return {"tree/target/tools/conflicts.py": TOOL.read_text(),
            "tree/target/tooluse.yaml": (desk / "tooluse.yaml").read_text() + ENTRY,
            "tree/target/agents/desk.yaml": prompt.replace(NO_TOOL, HAS_TOOL).replace(
                "files.same, answer.reads-back, ask.toolsmith]", "files.same, merge.conflicts, answer.reads-back, ask.toolsmith]")}


TOLD = "[[4, 4]]"            # what the tool says of the two pull requests: the desk's answer is recorded as given
                             # only to a desk that was told this, so a tool that is not run or says nothing fixes nothing


@pytest.fixture
def merge_results(monkeypatch):
    results = []
    call = Interface.call

    def capture(self, run, name, /, **args):
        result = call(self, run, name, **args)
        if name == "merge.conflicts":
            results.append(result)
        return result

    monkeypatch.setattr(Interface, "call", capture)
    return results


def desk_run(projects, tmp_path, human=None, entry=None):
    from conftest import build, recorded, world_for
    desk = wired(projects)
    c = case(desk, DESK_CASE)
    right = c["replies"]["desk"][-1]                                     # the answer the oracle accepts
    assert right["artifact"]["conflicts"]
    again = {**recorded(ROOT / "projects" / "queue-desk"), "retry-e0001": {"desk": [READ, ASK, {"when": TOLD, "reply": right}]}}
    system = build(desk, tmp_path / "s", world=world_for(desk, c, tmp_path / "w"), answers=human or {},
                   replies={"desk": [READ, ASK], "toolsmith": {"builder": [{"files": (entry or (lambda f: f))(built(desk))}]}},
                   recorded_replies=again)
    return desk, system, system.run(c["payload"])


def test_the_desk_lacks_a_tool_and_gets_it_built_bound_and_tried_again(projects, tmp_path):
    """The loop on the real packages, nobody at the keyboard. The desk asks for a tool that merges
    and has none: blocked. The tool builder writes one into a copy of the desk's package; its
    oracle runs it on the cases of the contract; the engine binds it by what the file holds; the
    desk is built again from the copy with an empty state and the task that was blocked is
    accepted, by the desk's own checks. The tree is sealed and one question is put: adopt it?"""
    desk, system, out = desk_run(projects, tmp_path)
    assert out.status == "blocked" and "merge.conflicts" in out.detail and "promote" in out.stages
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert fix["adopted"] is False and fix["candidate"]
    promoted = tmp_path / "s" / "promoted"
    at = next(promoted.iterdir())
    tool = at / "tree" / "target" / "tools" / "conflicts.py"
    assert tool.read_text() == TOOL.read_text()
    entry = next(t for t in yaml.safe_load((at / "tree" / "target" / "tooluse.yaml").read_text())["tools"]
                 if t["name"] == "merge.conflicts")
    assert entry["sha256"] == hashlib.sha256(tool.read_bytes()).hexdigest()       # bound by the engine, typed by nobody
    assert (at / "tree" / "target" / "oracles" / "reads_back.py").read_bytes() == (desk / "oracles" / "reads_back.py").read_bytes()
    question = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    assert question["evidence"]["fixed"] == ["retry-e0001"] and question["evidence"]["regressions"] == []
    assert question["report"]["passed"] and question["report"]["must_fix"] == {"retry-e0001": True}
    assert not (desk / "tools").exists()                                 # the package itself is as it was
    built_by = system.hurm.runtime.logged("builds")
    assert len(built_by) == 1 and built_by[0]["by"] == "ask.toolsmith"


def test_once_adopted_the_desk_has_the_tool_and_uses_it(projects, tmp_path, merge_results):
    """A human approves. The package holds the tool; a desk built from it calls the tool on the
    state and is given the conflict, with its lines."""
    from conftest import build, world_for
    desk, system, out = desk_run(projects, tmp_path)
    system.hurm.human.answers["adopt_or_rollback"] = [{"choice": "approve"}]
    tried = system.fix()
    assert [t["adopted"] for t in tried if t.get("settles")] == [True]
    assert sorted(tried[0]["files"]) == ["agents/desk.yaml", "cases.yaml", "tools/conflicts.py", "tooluse.yaml"]
    assert packages.check(packages.read(desk), desk) == []
    c = case(desk, DESK_CASE)
    merge_results.clear()
    after = build(desk, tmp_path / "s2", world=world_for(desk, c, tmp_path / "w2"),
                  replies={"desk": [READ, ASK, {"when": TOLD, "reply": c["replies"]["desk"][-1]}]})
    done = after.run(c["payload"])
    assert done.status == "accepted"
    result, = merge_results
    assert result["exit"] == 0
    assert json.loads(result["stdout"])["conflicts"] == [{"path": "notes.txt", "regions": [[4, 4]]}]


def test_the_task_is_done_again_with_what_the_tool_said(projects, tmp_path):
    """The retry is not passed by the tool being there. The desk's recorded answer is given only
    after the tool told it of the conflict; the same tool, bound with an entry the desk's call
    does not fit, holds its contract and is refused each call: the task fails again where it
    failed, and nothing is promoted."""
    desk, system, out = desk_run(projects, tmp_path)
    assert "promote" in out.stages
    assert TOLD not in json.dumps(case(desk, DESK_CASE)["payload"]) and TOLD not in (desk / "agents" / "desk.yaml").read_text()
    narrow = lambda files: {**files, "tree/target/tooluse.yaml": files["tree/target/tooluse.yaml"].replace(   # noqa: E731
        'ours: "^diffs/[0-9]+[.]diff$"', 'ours: "^diffs/[0-9][.]diff$"')}
    desk, system, out = desk_run(projects / "again", tmp_path / "again", entry=narrow)
    assert out.status == "blocked" and "no-gain" in out.stages and "promote" not in out.stages
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert "retry-e0001" in fix["why"] and system.hurm.runtime.logged("promoted") == []


def test_a_successful_call_with_wrong_conflict_regions_does_not_reach_approval(projects, tmp_path, merge_results):
    def wrong_regions(files):
        # Keep the builder's contract cases intact so the desk's retry sees the wrong result.
        header = "def said(code: int, what: dict):\n"
        script = files[AT].replace(
            header,
            header + '    if code == 0 and sys.argv[1:] == ["files/c0", "diffs/11.diff", "diffs/12.diff"]:\n'
                     '        for conflict in what["conflicts"]:\n'
                     '            conflict["regions"] = [[5, 5]]\n',
        )
        return {**files, AT: script}

    _, system, out = desk_run(projects, tmp_path, entry=wrong_regions)
    result, = merge_results
    assert result["exit"] == 0
    assert json.loads(result["stdout"])["conflicts"] == [{"path": "notes.txt", "regions": [[5, 5]]}]
    assert out.status == "blocked" and "no-gain" in out.stages and "promote" not in out.stages
    fix = system.hurm.runtime.logged("fixes")[-1]
    assert "retry-e0001" in fix["why"] and "fails with it as well" in fix["why"]
    assert system.hurm.runtime.logged("promoted") == []
    assert not list(system.hurm.human.dir.glob("*adopt*.question.json"))


def test_a_built_tool_that_fails_its_contract_never_reaches_the_desk(projects, tmp_path):
    """The builder hands in a tool that never finds a conflict, twice. Its own oracle refuses it;
    nothing is tried on the desk, nothing promoted, nobody asked."""
    from conftest import build, recorded, world_for
    desk = wired(projects)
    c = case(desk, DESK_CASE)
    bad = {**built(desk), "tree/target/tools/conflicts.py":
           'import json\nprint(json.dumps({"compared": [], "conflicts": [], "summary": "nothing"}))\n'}
    system = build(desk, tmp_path / "s", world=world_for(desk, c, tmp_path / "w"),
                   replies={"desk": [READ, ASK], "toolsmith": {"builder": [{"files": bad}, {"files": bad}]}},
                   recorded_replies=recorded(ROOT / "projects" / "queue-desk"))
    out = system.run(c["payload"])
    assert out.status == "blocked" and "no-gain" in out.stages
    assert "the-contract-holds" in system.hurm.runtime.logged("fixes")[-1]["why"]
    assert system.hurm.runtime.logged("promoted") == [] and not list(system.hurm.human.dir.glob("*adopt*.question.json"))


def test_the_wiring_is_a_command_and_keeps_its_hands_off_the_packages(tmp_path):
    made = subprocess.run([sys.executable, str(ROOT / "bench" / "case1" / "wire.py"), str(tmp_path / "w"), "--money", "6"],
                          capture_output=True, text=True)
    desk = tmp_path / "w" / "queue-desk"
    assert made.returncode == 0 and made.stdout.strip() == str(desk)
    assert packages.check(packages.read(desk), desk) == []
    assert "{dimension: money_usd, warning: 4.8, hard_cap: 6}" in (desk / "runtime.yaml").read_text()
    again = subprocess.run([sys.executable, str(ROOT / "bench" / "case1" / "wire.py"), str(tmp_path / "w")], capture_output=True, text=True)
    assert again.returncode == 2                                           # a folder that is there is not written over
