"""The dupcharge path, end to end, with no step program: its package builds byte for byte into
examples/built/dupcharge, and its replay set (regress, which runs a file fill binds through the
engine's lifecycle) passes every case."""
from pathlib import Path

from satec import build as builder
from satec import fill
from satec.execjson import load

PROTO = Path(__file__).resolve().parents[1]
PACKAGE = PROTO / "examples" / "packages" / "dupcharge"
BUILT = PROTO / "examples" / "built" / "dupcharge"


def _files(directory):
    return {str(p.relative_to(directory)): p.read_bytes() for p in sorted(directory.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def test_the_package_builds_byte_for_byte_into_the_committed_directory(tmp_path):
    report = builder.build(PACKAGE, tmp_path / "dupcharge")
    assert report["built"], report["needs_human"]
    assert _files(tmp_path / "dupcharge") == _files(BUILT), (
        "examples/built/dupcharge is not what the builder writes; rebuild it: "
        "python -m satec build examples/packages/dupcharge --out examples/built/dupcharge")


def test_regress_runs_every_case_through_fill_and_each_passes():
    assert fill.fits(load(BUILT / "project.json")) == []          # so regress takes the fill branch
    rows = builder.regress(BUILT)
    assert len(rows) == 8 and all(ok for _, ok, _ in rows), [r for r in rows if not r[1]]
