"""The engine imports nothing outside `satec/engine/` but the standard library.

The files under `satec/engine/` hold the lifecycle and the guarantees. Reading a project file or
a package, the step program, the command line and the model clients are outside it: they call
in, and what the engine needs from them (the model, how to open a called system, the auditor)
is handed to it. The engine does not call out.

Three ways around an import statement are closed too: no call to `__import__` or
`importlib.import_module` in the engine, and no attribute named `flow` (the step program, once
reached as `ctx.sys.flow`).
"""
import ast
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / "satec" / "engine"


def _crossings(engine: Path = None):
    engine = engine or ENGINE
    found = set()
    for path in sorted(engine.rglob("*.py")):
        rel = path.relative_to(engine).as_posix()
        here = ["satec", "engine", *path.relative_to(engine).parent.parts]
        for mod in _imported_from(path, engine, here):
            top = mod.split(".")[0]
            if mod == "satec.engine" or mod.startswith("satec.engine."):
                continue
            if top in sys.stdlib_module_names or top == "__future__":
                continue
            found.add((rel, ".".join(mod.split(".")[:2]) if top == "satec" else top))
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
                if name in ("__import__", "import_module"):
                    found.add((rel, f"{name}()"))
            elif isinstance(node, ast.Attribute) and node.attr == "flow":
                found.add((rel, ".flow"))
    return found


def _imported_from(path: Path, engine: Path, here: list):
    """Every module one engine file imports, absolute, at any depth of the file."""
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


def test_the_engine_reaches_nothing_outside_it():
    found = _crossings()
    assert not found, f"the engine reaches outside itself: {sorted(found)}"


def test_the_check_sees_each_way_out(tmp_path):
    """The check is not blind: each way an engine file could reach outside is caught."""
    (tmp_path / "hurm").mkdir()
    (tmp_path / "core.py").write_text(
        "from ..flow import Flow\nfrom . import records\nimport requests\n"
        "def f(ctx):\n    import satec.package\n    return ctx.sys.flow\n")
    (tmp_path / "methods.py").write_text(
        "import importlib\nfrom .. import build\n"
        "m = importlib.import_module('satec.build')\nn = __import__('satec.flow')\n")
    (tmp_path / "hurm" / "memory.py").write_text("from ...build import plan\nfrom ..records import x\n")
    assert _crossings(tmp_path) == {
        ("core.py", "satec.flow"), ("core.py", "requests"), ("core.py", "satec.package"),
        ("core.py", ".flow"), ("methods.py", "satec.build"), ("methods.py", "import_module()"),
        ("methods.py", "__import__()"), ("hurm/memory.py", "satec.build")}
