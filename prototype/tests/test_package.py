"""The package's version is one number, in three places: pyproject.toml, satec.__version__ (which
`satec --version` prints) and the newest version in CHANGELOG.md."""

import re
import subprocess
import sys
from pathlib import Path

import satec
from satec import checkout

PROTO = Path(__file__).resolve().parents[1]
REPO = PROTO.parent


def pyproject_version():
    m = re.search(r'^version = "([^"]+)"$', (PROTO / "pyproject.toml").read_text(), re.M)
    return m.group(1)


def test_the_version_is_semver_and_the_same_in_pyproject_the_package_and_the_changelog():
    v = pyproject_version()
    assert re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", v)
    assert satec.__version__ == v
    versions = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", (REPO / "CHANGELOG.md").read_text(), re.M)
    assert versions and versions[0] == v
    assert f"[{v}]: https://github.com/awei-git/sate.c/releases/tag/v{v}" in (
        REPO / "CHANGELOG.md").read_text()


def test_the_command_prints_the_version():
    r = subprocess.run([sys.executable, "-m", "satec", "--version"], cwd=PROTO,
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == f"satec {pyproject_version()}"


def test_build_finds_the_checkout_from_inside_it_and_says_what_to_do_outside(
        tmp_path, monkeypatch, capsys):
    from satec import __main__ as cli, build
    monkeypatch.delenv("SATEC_HOME", raising=False)
    assert checkout.find() == REPO                       # this package sits in the checkout
    # Installed: the package is not in a checkout. Run outside one, there is none.
    monkeypatch.setattr(checkout, "__file__", str(tmp_path / "site" / "satec" / "checkout.py"))
    monkeypatch.chdir(tmp_path)
    assert checkout.find() is None
    monkeypatch.setattr(build, "ROOT", None)
    pkg = PROTO / "examples" / "packages" / "dupcharge"
    assert cli.main(["build", str(pkg), "--out", str(tmp_path / "out")]) == 2
    assert "set SATEC_HOME" in capsys.readouterr().err
    monkeypatch.chdir(REPO / "docs")
    assert checkout.find() == REPO                       # a parent of the working directory
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SATEC_HOME", str(REPO))
    assert checkout.find() == REPO


def test_evals_says_what_to_do_when_installed_and_run_outside_a_checkout(tmp_path, monkeypatch, capsys):
    """Installed, the recorded cases are not beside the package: evals reads them from the checkout,
    and outside one it refuses with the same sentence as build, before running anything."""
    from satec import __main__ as cli, evals
    monkeypatch.delenv("SATEC_HOME", raising=False)
    assert evals.BUILT == PROTO / "examples" / "built"   # in a clone: beside the package
    monkeypatch.setattr(checkout, "__file__", str(tmp_path / "site" / "satec" / "checkout.py"))
    monkeypatch.setattr(evals, "BUILT", tmp_path / "site" / "examples" / "built")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["evals"]) == 2
    err = capsys.readouterr().err
    assert "evals reads" in err and "set SATEC_HOME" in err
    assert Path.cwd() == tmp_path.resolve() or Path.cwd() == tmp_path   # it changed no directory


def test_help_lists_every_command():
    from satec.__main__ import HANDED_ON
    r = subprocess.run([sys.executable, "-m", "satec", "--help"], cwd=PROTO, capture_output=True, text=True)
    assert r.returncode == 0
    listed = re.search(r"\{([a-z,]+)\}", r.stdout).group(1).split(",")
    commands = re.findall(r"^    python -m satec ([a-z]+) ", __import__("satec.__main__").__main__.__doc__, re.M)
    assert set(HANDED_ON) <= set(listed) and set(commands) <= set(listed), (listed, commands)
