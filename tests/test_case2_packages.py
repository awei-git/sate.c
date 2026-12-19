import copy
import hashlib
import json
import shutil
import subprocess
import sys

import pytest
import yaml
from conftest import FIXTURES, ROOT, build, case, world_for

import package as packages

DESK = ROOT / "projects/manifest-desk"
BUILDER = ROOT / "projects/digest-tool-builder"
CHECK = ROOT / "bench/case2/contract_check.py"
FIXTURE = FIXTURES / "case2/digest-cases.json"
TOOL = FIXTURE.with_name("sha256.py")
ENTRY = """
  - name: file.sha256
    kind: script
    script: tools/sha256.py
    sha256: "0"
    argv: [python3, "{script}", "{path}"]
    args: {path: "^files/(?!.*[.][.])[A-Za-z0-9_./-]+$"}
    max_chars: 400
    timeout_s: 30
"""
ANSWER = {"state": "all-present", "files": [
    {"name": name, "status": "unverified"} for name in ("a.txt", "b.txt", "c.txt")
]}


def python(*args, **kwargs):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, **kwargs)


def test_packages_load_and_docs_pass():
    for path in (DESK, BUILDER):
        packages.load(path)
    assert python(ROOT / "tools/check_docs.py").returncode == 0


def test_desk_regressions(tmp_path):
    missing = copy.deepcopy(ANSWER)
    missing["state"] = "one-missing"
    missing["files"][1]["status"] = "missing"
    recorded = {a["state"]: {"desk": [{"artifact": a}]} for a in (missing, ANSWER)}
    desk = build(DESK, tmp_path / "state", recorded_replies=recorded)
    results = desk.hurm.runtime.run_cases(packages.load(DESK)["cases"])
    assert len(results) == 2 and all(result["passed"] for result in results), results


@pytest.mark.parametrize("change", [
    lambda a: a.update(state=7),
    lambda a: a["files"].reverse(),
    lambda a: a["files"].append(a["files"][0]),
    lambda a: a["files"][0].update(status="unknown"),
    lambda a: a["files"][0].update(status="changed", sha256="A" * 64),
    lambda a: a["files"][0].update(status="missing"),
    lambda a: None,
])
def test_form(tmp_path, change):
    world = world_for(DESK, case(DESK, "all-present"), tmp_path / "world")
    artifact = copy.deepcopy(ANSWER)
    change(artifact)
    run = python(DESK / "oracles/form.py", cwd=world, input=json.dumps({"artifact": artifact}))
    assert run.returncode == int(artifact != ANSWER), (run.stdout, run.stderr)


@pytest.mark.parametrize(("old", "new", "issue"), [
    ("read_bytes()", "read_text().encode()", "incorrect exit code"),
    ('"path": path', '"path": str(Path(path).resolve())', "incorrect path"),
    ("sys.exit(2)", "sys.exit(1)", "incorrect exit code"),
    ("", '\nprint("extra")\n', "standard output is not one JSON object"),
])
def test_contract_refuses_bad_tools(tmp_path, old, new, issue):
    tool = tmp_path / "sha256.py"
    source = TOOL.read_text()
    tool.write_text(source.replace(old, new) if old else source + new)
    run = python(CHECK, tool, FIXTURE)
    assert run.returncode == 1
    assert any(issue in problem for problem in json.loads(run.stdout)["problems"])
    for c in json.loads(FIXTURE.read_text())["cases"]:
        if c["class"] == "present":
            assert c["expect"]["sha256"] not in run.stdout + run.stderr


def test_good_tool_and_generated_oracle():
    run = python(CHECK, TOOL, FIXTURE)
    assert run.returncode == 0, (run.stdout, run.stderr)
    hidden = CHECK.with_name("file-digest-cases.json")       # the evaluator's cases: what the package's oracle holds
    assert python(CHECK, TOOL, hidden).returncode == 0
    made = python(CHECK, "--oracle", hidden)
    oracle = (BUILDER / "oracles/contract.py").read_bytes()
    assert made.returncode == 0 and made.stdout == python(CHECK, "--oracle", hidden).stdout == oracle.decode()
    assert yaml.safe_load((BUILDER / "tooluse.yaml").read_text())["tools"][-1]["sha256"] == hashlib.sha256(oracle).hexdigest()


def test_builder_replay(tmp_path):
    world = tmp_path / "world"
    target = world / "tree/target"
    shutil.copytree(DESK, target, ignore=shutil.ignore_patterns("oracles", "cases.yaml"))
    task = case(BUILDER, "desk-needs-digests")
    (world / "error.json").write_text(task["world"]["error.json"])
    agent = (target / "agents/desk.yaml").read_text()
    files = {
        "tree/target/tools/sha256.py": TOOL.read_text(),
        "tree/target/tooluse.yaml": (target / "tooluse.yaml").read_text() + ENTRY,
        "tree/target/agents/desk.yaml": agent.replace("state.search, answer.form]", "state.search, answer.form, file.sha256]")
        .replace("    Tools you may call:", """    Call file.sha256 for each files/<name> and read the JSON in stdout.
    Compare its byte count and digest to the manifest. Use the returned digest for changed.
    A missing error means missing. Use unverified for a present file without a usable result.

    Tools you may call:"""),
    }
    builder = build(BUILDER, tmp_path / "state", {"builder": [{"files": files}]}, world=world)
    out = builder.run(task["payload"])
    assert out.status == "accepted", (out.detail, out.failed)
    assert sorted(out.artifact["written"]) == sorted(files)
    assert all((world / path).read_text() == content for path, content in files.items())


@pytest.mark.parametrize("pattern", ["files/.+", "^/files/.+$", "^files/[A-Za-z0-9_./-]+$", "^files/(?!.*[.][.]).+$"])
def test_oracle_refuses_wide_patterns(tmp_path, pattern):
    (tmp_path / "tools").mkdir()
    shutil.copyfile(TOOL, tmp_path / "tools/sha256.py")
    (tmp_path / "tooluse.yaml").write_text("tools:\n" + ENTRY.replace("^files/(?!.*[.][.])[A-Za-z0-9_./-]+$", pattern))
    run = python(BUILDER / "oracles/contract.py", cwd=tmp_path, input='{"payload": {"package": "."}}')
    assert run.returncode == 1 and "path pattern" in run.stdout
