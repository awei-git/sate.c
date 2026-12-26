"""The golden set recorded from Generative Agents is as it was recorded.

Replaying it needs upstream (docs/stage2/generative-agents-archaeology.md, section 6). Its seal does
not: each expected file must have the hash the manifest gives it, and none may be missing or added.
"""
import hashlib
import shutil
from pathlib import Path

GOLDEN = Path(__file__).resolve().parent / "golden" / "generative-agents"


def broken(folder):
    """The expected files of FOLDER that are not what its manifest says, by name."""
    lines = (folder / "MANIFEST.sha256").read_text().splitlines()
    sealed = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    found = {f"expected/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest() for p in (folder / "expected").iterdir()}
    return sorted(n for n in sealed.keys() | found.keys() if sealed.get(n) != found.get(n))


def test_every_expected_file_matches_the_manifest():
    assert broken(GOLDEN) == []
    assert len(list((GOLDEN / "expected").iterdir())) == 45


def test_an_edited_a_missing_and_an_added_file_are_each_found(tmp_path):
    folder = tmp_path / "generative-agents"
    shutil.copytree(GOLDEN, folder)
    edited, missing = sorted((folder / "expected").iterdir())[:2]
    data = edited.read_bytes()
    edited.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))       # one byte
    missing.unlink()
    (folder / "expected" / "zz_added.json").write_text("{}\n")
    assert broken(folder) == sorted([f"expected/{edited.name}", f"expected/{missing.name}", "expected/zz_added.json"])
