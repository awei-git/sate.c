"""Shared by every test: the source on the path, a private copy of the packages a test may change,
and the recorded replies the tests run on.

    projects/                    the example packages (template, repo-qa, release-notes, release-desk)
    tests/fixtures/packages/     packages that exist for the tests (single-agent, multi-agents, desk,
                                 recursive-system)
    tests/fixtures/replies/      recorded model replies, by case id, one file per package
    tests/fixtures/runs/         recorded runs that are not regression cases, one folder per package
    tests/fixtures/worlds/       the git repository the release examples run on

The tests copy both package folders into one folder, side by side, so the children a package names
(`../release-notes`, `../multi-agents`) are where it says they are.
"""
import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(FIXTURES / "worlds"))

import build_agentic_system  # noqa: E402
import kettle  # noqa: E402
import package as packages  # noqa: E402
from hurm.runtime import case_world  # noqa: E402

GIT_WORLD = ("release-notes", "release-desk")        # their cases run on the kettle repository


@pytest.fixture
def projects(tmp_path):
    """A private copy of the example packages and the test packages, side by side."""
    folder = tmp_path / "projects"
    shutil.copytree(ROOT / "projects", folder)
    for p in (FIXTURES / "packages").iterdir():
        shutil.copytree(p, folder / p.name)
    return folder


@pytest.fixture(scope="session")
def kettle_repo(tmp_path_factory):
    """The kettle repository, made once; a case runs on a copy of it."""
    return kettle.make(tmp_path_factory.mktemp("kettle") / "kettle")


def edit(package_dir, change):
    """Apply CHANGE to a package and write it back as its YAML files. CHANGE gets the package as
    package.read gives it: system.yaml's keys at the top, `hurm`, `agents` (each with its `name`
    and its four stages at the top) and `cases`."""
    package_dir = Path(package_dir)
    package = packages.read(package_dir)
    change(package)
    write(package_dir, package)
    return package


def write(package_dir, package):
    package_dir = Path(package_dir)
    dump = lambda name, data: (package_dir / name).write_text(yaml.safe_dump(data, sort_keys=False))  # noqa: E731
    dump("system.yaml", {k: v for k, v in package.items() if k not in ("hurm", "agents", "cases")})
    for part, data in package["hurm"].items():
        dump(f"{part}.yaml", data)
    for f in (package_dir / "agents").glob("*.yaml"):
        f.unlink()
    for a in package["agents"]:
        dump(f"agents/{a['name']}.yaml", {k: v for k, v in a.items() if k != "name"})
    dump("cases.yaml", package["cases"])


def agent_spec(package, name):
    return next(a for a in package["agents"] if a["name"] == name)


def source(package, sid):
    return next(s for s in package["hurm"]["memory"]["sources"] if s["id"] == sid)


def recorded(package_dir) -> dict:
    """The recorded replies for a package's cases and references, by id."""
    path = FIXTURES / "replies" / f"{Path(package_dir).name}.yaml"
    return yaml.safe_load(path.read_text()) if path.exists() else {}


def case(package_dir, name):
    """A regression case with its recorded replies, or a recorded run from tests/fixtures/runs/."""
    package_dir = Path(package_dir)
    for c in yaml.safe_load((package_dir / "cases.yaml").read_text()):
        if c["id"] == name:
            return {**c, "replies": recorded(package_dir).get(name) or {}}
    run = yaml.safe_load((FIXTURES / "runs" / package_dir.name / f"{name}.yaml").read_text())
    return {"id": name, **run}


def build(package_dir, state, replies=None, answers=None, world=None, recorded_replies=None):
    """Built for a test, nobody is at the keyboard: a question with no scripted answer gets none.
    (With `answers=None` the system would wait for an answer file for the point's whole timeout.)"""
    return build_agentic_system.build(package_dir, state, world=world, replies=replies,
                                      answers={} if answers is None else answers,
                                      recorded=recorded(package_dir) if recorded_replies is None else recorded_replies)


def world_for(package_dir, c, tmp, base=None):
    """The world one case runs on: a copy of BASE (the kettle repository for the release
    examples), with the case's own files laid over it."""
    if base is None and Path(package_dir).name in GIT_WORLD:
        base = kettle.make(Path(tmp) / "kettle")
    return case_world(Path(tmp), base, c)


def run_case(package_dir, state, name, **overrides):
    """Build a package with one case's recorded replies and run that case's task on its world."""
    c = {**case(package_dir, name), **overrides}
    state = Path(state)
    world = world_for(package_dir, c, state.parent / f"{state.name}-world")
    system = build(package_dir, state, replies=c.get("replies") or {}, answers=c.get("human") or {}, world=world)
    return system, system.run(c["payload"], to=c.get("to"))
