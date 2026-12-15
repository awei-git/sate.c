"""The engine imports nothing outside `satec/engine/` but the standard library.

The files under `satec/engine/` hold the lifecycle and the guarantees. Reading a package, the
command line, the step program and the model clients are outside it, and they call in; the engine
does not call out. Today some imports still cross that line. They are listed here: a crossing
not on the list fails, and a listed crossing that is gone fails until it is taken off the list,
so the list can only shrink.
"""
import ast
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / "satec" / "engine"

CROSSINGS = {
    ("core.py", "satec.project"),
    ("methods.py", "satec.provider"),
    ("system.py", "satec.adopt"),
    ("system.py", "satec.audit"),
    ("system.py", "satec.flow"),
    ("system.py", "satec.project"),
    ("system.py", "satec.provider"),
    ("hurm/memory.py", "yaml"),
}


def _imported(path: Path):
    """Every module one engine file imports, absolute, at any depth of the file."""
    here = ["satec", "engine", *path.relative_to(ENGINE).parent.parts]
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if not node.level:
                yield node.module
                continue
            base = here[:len(here) - node.level + 1]
            if node.module:
                yield ".".join(base + [node.module])
            else:
                yield from (".".join(base + [a.name]) for a in node.names)


def _crossings():
    found = set()
    for path in sorted(ENGINE.rglob("*.py")):
        for mod in _imported(path):
            top = mod.split(".")[0]
            if mod == "satec.engine" or mod.startswith("satec.engine."):
                continue
            if top in sys.stdlib_module_names or top == "__future__":
                continue
            name = ".".join(mod.split(".")[:2]) if top == "satec" else top
            found.add((path.relative_to(ENGINE).as_posix(), name))
    return found


def test_the_engine_imports_nothing_outside_it_that_is_not_listed():
    new = _crossings() - CROSSINGS
    assert not new, f"the engine imports outside itself: {sorted(new)}"


def test_a_crossing_that_is_gone_comes_off_the_list():
    gone = CROSSINGS - _crossings()
    assert not gone, f"no longer imported, take off CROSSINGS: {sorted(gone)}"


def test_the_check_sees_a_crossing(tmp_path, monkeypatch):
    """The parser is not blind: an engine file that imports the step program is caught."""
    (tmp_path / "hurm").mkdir()
    (tmp_path / "core.py").write_text("from ..flow import Flow\nfrom . import records\n")
    (tmp_path / "hurm" / "memory.py").write_text("from ...build import plan\nfrom ..records import x\n")
    monkeypatch.setattr(sys.modules[__name__], "ENGINE", tmp_path)
    assert _crossings() == {("core.py", "satec.flow"), ("hurm/memory.py", "satec.build")}
