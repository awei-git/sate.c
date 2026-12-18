"""tools/: the command lines a package carries that are not its judges. Locked by their digest and
run like a script in oracles/, but the builder's to change, and never what a check judges by."""
import pytest
from conftest import build, case, edit, world_for

import package as packages
from hurm.tooluse import ToolContext, sha256
from records import PackageError

COUNT = "tools/count.py"
CODE = "import sys\nprint(len(open(sys.argv[1]).read().splitlines()))\n"


def carry(package_dir, rel=COUNT, code=CODE, **more):
    """Put a script at REL of the package and name it with a `script` tool."""
    path = package_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code)
    tool = {"name": "lines.count", "kind": "script", "script": rel, "sha256": sha256(code.encode()),
            "argv": ["python3", "{script}", "{file}"], "args": {"file": "^src/[a-z_]+[.]py$"},
            "max_chars": 200, "timeout_s": 10, **more}
    edit(package_dir, lambda p: p["hurm"]["tooluse"]["tools"].append(tool))
    return tool


def test_a_package_carries_a_command_line_of_its_own_in_tools(projects, tmp_path):
    carry(projects / "bug-fix")
    loaded = packages.load(projects / "bug-fix")
    assert loaded["oracles"][COUNT] == CODE.encode()
    c = case(projects / "bug-fix", "median-of-an-even-list")
    world = world_for(projects / "bug-fix", c, tmp_path / "w")
    system = build(projects / "bug-fix", tmp_path / "s", replies={}, world=world)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    ctx = ToolContext("fixer", "r1", "t1", world, workspace, lambda *a: "")
    got = system.hurm.tooluse.get("lines.count").function(ctx, file="src/stats.py")
    assert got["exit"] == 0 and got["stdout"].strip() == str(len((world / "src" / "stats.py").read_text().splitlines()))


@pytest.mark.parametrize("change, said", [
    (lambda pkg: (pkg / COUNT).write_text(CODE + "# one more line\n"), "is not the script its sha256 names"),
    (lambda pkg: (pkg / "tools" / "helper.py").write_text("x = 1\n"), "no script tool names"),
    (lambda pkg: ((pkg / COUNT).unlink(), (pkg / COUNT).symlink_to("/etc/hosts")), "is not a file of the package"),
    (lambda pkg: ((pkg / "tools").rename(pkg.parent / "kept"), (pkg / "tools").symlink_to(pkg.parent / "kept")),
     "a link is not a folder"),
])
def test_what_lies_in_tools_is_named_and_is_what_its_digest_says(projects, change, said):
    carry(projects / "bug-fix")
    change(projects / "bug-fix")
    with pytest.raises(PackageError, match=said):
        packages.load(projects / "bug-fix")


@pytest.mark.parametrize("rel", ["scripts/count.py", "tools/../oracles/check.py", "tools/./count.py", "tools"])
def test_a_script_lies_in_oracles_or_in_tools_and_nowhere_else(projects, rel):
    carry(projects / "bug-fix")
    edit(projects / "bug-fix", lambda p: p["hurm"]["tooluse"]["tools"][-1].update(script=rel))
    with pytest.raises(PackageError, match="oracles/ or tools/ folder"):
        packages.load(projects / "bug-fix")


def test_no_check_judges_by_a_script_in_tools(projects):
    """A judge is the human's. A script in tools/ is the builder's to change, so a check that
    judged by one would be a judge the judged could rewrite."""
    carry(projects / "bug-fix", args={"file": "^checks/[a-z_]+[.]py$"})

    def judge_by_the_tool(p):
        fixer = next(a for a in p["agents"] if a["name"] == "fixer")
        fixer["recreate"]["tools"].append("lines.count")
        for c in fixer["evaluate"]["criteria"]:
            if c.get("tool") == "check.run":
                c["tool"] = "lines.count"
    edit(projects / "bug-fix", judge_by_the_tool)
    with pytest.raises(PackageError, match="a check judges by a script in oracles/"):
        packages.load(projects / "bug-fix")


def test_one_script_is_not_named_from_both_folders_under_one_spelling(projects):
    carry(projects / "bug-fix")
    carry(projects / "bug-fix", rel="tools/Count.py", name="lines.again")
    try:
        packages.load(projects / "bug-fix")
    except PackageError as refused:                  # a file system that folds case: one file, two spellings
        assert "names the same script" in str(refused)
    else:                                            # one that does not: two files, both named, both run
        assert set(packages.load(projects / "bug-fix")["oracles"]) >= {COUNT, "tools/Count.py"}
