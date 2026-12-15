"""A package names an agent run: `"kind": "cli"` beside model and effort in runtime/models.json, a
budget line `money in one run`, and, if it is given one, a directory (`"directory": "$checkout"`).
The builder writes the one fixed command line; the package never gives one."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pkgtext import edit, model_call, put, text as package_text  # noqa: E402

from satec import execjson  # noqa: E402
from satec.build import build  # noqa: E402
from satec.package import read_package  # noqa: E402


def _run(root, index, money=2, kind="cli", directory=True):
    models = json.loads((root / "runtime" / "models.json").read_text())
    models["agents"]["fixer"] = {"model": None, "effort": None, "kind": kind}
    (root / "runtime" / "models.json").write_text(json.dumps(models, indent=2) + "\n")
    if money is not None:
        index["input"]["budget"]["lines"].append({"dimension": "money", "scope": "money in one run",
                                                  "hard_cap": money, "unit": "USD"})
    if directory:
        index["memory"]["sources"].append({"id": "checkout", "directory": "$checkout"})


def _package(tmp_path, **how):
    return put(edit(model_call(package_text("dupcharge")), lambda root, index: _run(root, index, **how)), tmp_path / "p")


def test_an_agent_run_builds_with_the_one_command_line_and_its_cases_replay(tmp_path):
    out = tmp_path / "built"
    r = build(_package(tmp_path), out)
    assert r["built"] and all(ok for _, ok, _ in r["regression"])
    doc = json.loads((out / "project.json").read_text())
    assert execjson.check(doc) == []
    fixer = next(a for a in doc["agents"] if a["id"] == "fixer")
    assert fixer["runtime"]["kind"] == "cli" and fixer["runtime"]["argv"][0] == "claude"
    argv = fixer["runtime"]["argv"]
    assert argv[argv.index("--tools") + 1] == "Edit,Glob,Grep,Read,Write" and "$spend_usd" in argv
    assert fixer["memory"] == {"read": ["artifact", "run.checks", "run.verdict", "checkout"], "write": ["artifact"]}
    assert "apply" not in [s["id"] for s in doc["flow"]]
    assert {"dimension": "money", "scope": "run", "warning": None, "hard_cap": 2, "unit": "USD"} \
        in doc["input"]["budget"]["lines"]
    given = next(s for s in doc["hurm"]["memory"]["sources"] if s["id"] == "checkout")
    assert given["locator"]["kind"] == "directory" and given["locator"]["ref"] == "$checkout"
    # the owner sees it before approval: an assumption with its tools and spend limit
    assert "--tools Edit,Glob,Grep,Read,Write" in (out / "BUILD.md").read_text()
    assert "money left of the 2 USD line" in (out / "BUILD.md").read_text()


def test_a_directory_is_never_hashed_and_a_package_without_the_new_keys_reads_as_before(tmp_path):
    doc, problems = read_package(_package(tmp_path))
    assert problems == [] and doc["directories"] == [{"name": "checkout", "ref": "$checkout"}]
    plain, _ = read_package(put(model_call(package_text("dupcharge")), tmp_path / "plain"))
    assert "directories" not in plain and all("kind" not in m for m in plain["models"].values())


def test_an_agent_run_without_a_money_line_or_alongside_another_worker_is_not_built(tmp_path):
    r = build(_package(tmp_path, money=None), tmp_path / "b1")
    assert not r["built"] and any("money in one run" in n["what"] for n in r["needs_human"])

    def two(root, index):              # refund-desk has two workers
        models = json.loads((root / "runtime" / "models.json").read_text())
        models["agents"]["judge"] = {"model": None, "effort": None, "kind": "cli"}
        (root / "runtime" / "models.json").write_text(json.dumps(models, indent=2) + "\n")
    r = build(put(edit(package_text("refund-desk"), two), tmp_path / "p2"), tmp_path / "b2")
    assert not r["built"] and any("the one worker of a package with one artifact" in n["what"] for n in r["needs_human"])


def test_a_kind_other_than_cli_or_a_directory_without_an_agent_run_is_refused(tmp_path):
    _, problems = read_package(_package(tmp_path, kind="shell"))
    assert any('agents.fixer.kind: "shell" is not "cli"' in p for p in problems)

    def given_only(root, index):
        index["memory"]["sources"].append({"id": "checkout", "directory": "$checkout"})
    r = build(put(edit(model_call(package_text("dupcharge")), given_only), tmp_path / "p2"), tmp_path / "b2")
    assert not r["built"] and any("a directory is given only to an agent run" in n["what"] for n in r["needs_human"])
