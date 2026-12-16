"""Shared by every test: the source on the path, and a way to get a copy of the project packages
that a test may change."""
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import build_agentic_system  # noqa: E402


@pytest.fixture
def projects(tmp_path):
    """A private copy of projects/. A test edits it freely."""
    shutil.copytree(ROOT / "projects", tmp_path / "projects")
    return tmp_path / "projects"


def edit(package_dir, change):
    """Apply CHANGE to a package's package.json in place."""
    path = Path(package_dir) / "package.json"
    package = json.loads(path.read_text())
    change(package)
    path.write_text(json.dumps(package, indent=1))
    return package


def case(package_dir, name):
    path = Path(package_dir) / "cases" / f"{name}.json"
    return json.loads((path if path.exists() else Path(package_dir) / "runs" / f"{name}.json").read_text())


def build(package_dir, state, replies=None, answers=None):
    """Built for a test, nobody is at the keyboard: a question with no scripted answer gets none.
    (With `answers=None` the system would wait for an answer file for the point's whole timeout.)"""
    return build_agentic_system.build(package_dir, state, replies=replies, answers={} if answers is None else answers)


def run_case(package_dir, state, name, **overrides):
    """Build a package with one case's recorded replies and run that case's task."""
    c = {**case(package_dir, name), **overrides}
    system = build(package_dir, state, replies=c.get("replies") or {}, answers=c.get("human") or {})
    return system, system.run(c["payload"], to=c.get("to"))


def agent_spec(package, name):
    return next(a for a in package["agents"] if a["name"] == name)
