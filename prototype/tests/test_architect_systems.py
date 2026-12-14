"""The architect and a system the person points to (docs/architect.md §4): the run variable
`systems` names packages; the architect reads what each one is, calls it as a tool, writes none of
its files, and the build copies, builds and replays it. Also the rule on a departure from a default
the person accepted, in the write and criteria prompts."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ARCH = HERE / "architect"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ARCH))

import architect_tools  # noqa: E402
from satec import execjson  # noqa: E402
from satec.evals import case_variables  # noqa: E402
from satec.flow import run  # noqa: E402

CASE = ARCH / "cases" / "calls-two-systems.json"
PACKAGES = HERE / "examples" / "packages"


def _run(case, tmp_path, **variables):
    c = json.loads(case.read_text())
    clients = {n: execjson.ReplayClient(n, r) for n, r in c["replay"].items()}
    out = run(execjson.load(ARCH / "project.json"), clients=clients, repo=ARCH, state_dir=tmp_path / "state",
              answers=c["answers"], never_wait=True,
              variables={**case_variables(c), "idea": c["idea"],
                         "workdir": str(tmp_path / "work"), **variables})
    return out, clients["model-architect"]


def _prompt(client, key):
    return next(x["prompt"] for x in client.calls if x["key"] == key)


def test_the_architect_reads_each_system_the_person_points_to():
    said = json.loads(architect_tools.describe_systems(f"{PACKAGES / 'refund-desk'}, {PACKAGES / 'order-reply'}"))
    assert [s["name"] for s in said] == ["refund-desk", "order-reply"]
    refunds = said[0]
    assert refunds["goal"] and refunds["inputs"] and refunds["artifacts"] and refunds["judgment_points"]
    assert {"dimension", "scope", "hard_cap", "unit"} == set(refunds["budget"][0])
    assert [f["file"] for f in said[1]["inputs"]] == ["orders.csv", "policy.md", "question.txt"]
    assert architect_tools.describe_systems("") == "none: the person pointed to no system"
    built = json.loads(architect_tools.describe_systems(str(HERE / "examples" / "built" / "refund-desk")))
    assert "point to the package directory" in built[0]["cannot_be_called"]


def test_a_run_without_systems_says_none_and_builds_as_before(tmp_path):
    out, client = _run(ARCH / "cases" / "accepted-first-round.json", tmp_path)
    assert out["lifecycle"]["status"] == "delivered"
    for key in ("architect.questions", "architect.write"):
        assert "none: the person pointed to no system" in _prompt(client, key)


def test_the_systems_are_called_copied_built_and_shown_to_the_owner(tmp_path):
    out, client = _run(CASE, tmp_path)
    assert out["lifecycle"]["status"] == "delivered", out["lifecycle"]
    reply = _prompt(client, "architect.write")
    assert str(PACKAGES / "refund-desk") in reply
    assert "File: systems/" not in json.loads(CASE.read_text())["replay"]["model-architect"]["architect.write"]
    pkg, built = tmp_path / "work" / "package", Path(out["payload"]["built"])
    for name in ("refund-desk", "order-reply"):
        assert (pkg / "systems" / name / "project.json").read_text() == (PACKAGES / name / "project.json").read_text()
        assert (built / "systems" / name / "BUILD.md").is_file()
    assert '"ref":\n  "system:NAME"' in reply                    # the rule that says how to call it
    asked = next((tmp_path / "state" / "human").glob("*criteria.question.json")).read_text()
    assert "refund-desk" in asked and "order-reply" in asked


def _write_reply(tmp_path, edit):
    c = json.loads(CASE.read_text())
    reply = c["replay"]["model-architect"]["architect.write"]
    return architect_tools.build_system(tmp_path / "w", edit(reply), {"choice": "approve", "by": "owner"},
                                        c["idea"], case_variables(c)["systems"])


def test_a_reply_that_writes_a_called_system_s_files_is_refused(tmp_path):
    got = _write_reply(tmp_path, lambda r: r + "\nFile: systems/refund-desk/notes.md\n```markdown\nmine\n```\n")
    assert not got["ok"] and "copied from the path the person gave" in got["failed"][0]


def test_a_system_the_person_did_not_point_to_is_refused(tmp_path):
    c = json.loads(CASE.read_text())
    got = architect_tools.build_system(tmp_path / "w", c["replay"]["model-architect"]["architect.write"],
                                       None, c["idea"], str(PACKAGES / "refund-desk"))
    assert not got["ok"]
    assert "tooluse.systems names order-reply, but the person pointed to no package of that name" in got["failed"][0]


def test_a_departure_from_an_accepted_default_is_named_in_notes_and_criteria():
    write = (ARCH / "prompts" / "write.md").read_text()
    criteria = (ARCH / "prompts" / "criteria.md").read_text()
    assert 'name it in notes.md under "Departures"' in write and "Never change such a value silently" in write
    assert "departure from a default the person accepted" in criteria
    doc = execjson.load(ARCH / "project.json")
    assert "Departures" in doc["prompts"]["texts"]["architect.write"]["text"]


def test_the_architect_is_told_that_its_line_covers_the_systems_it_calls():
    """#88: a caller's "model calls in one run" covers its called systems' calls, and a grant is
    taken out of it. The architect reads that where it sizes the budget, and each system's own line."""
    write = (ARCH / "prompts" / "write.md").read_text()
    assert "covers its own calls and every\n  call of the systems it calls" in write
    assert "nor this package's own line of that scope" in write
    assert "is one total: its own calls and theirs" in (ARCH / "prompts" / "questions.md").read_text()
    seen = json.loads(architect_tools.describe_systems(str(PACKAGES / "refund-desk")))[0]
    assert {"scope": "model calls in one run", "hard_cap": 6} == {k: seen["budget"][1][k] for k in ("scope", "hard_cap")} \
        or any(b["scope"] == "model calls in one run" for b in seen["budget"])
