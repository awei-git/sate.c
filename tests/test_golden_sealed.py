"""The golden sets of stage 2 are as they were recorded.

Replaying them needs the upstream checkouts (docs/stage2/README.md). Their seal does not: each
expected file must have the hash its manifest gives it, and no file may be missing or added.
"""
import hashlib
import shutil
from pathlib import Path

import pytest

GOLDEN = Path(__file__).resolve().parent / "golden"
SETS = {"swarm": 27, "gpt-engineer": 20, "chatdev": 34, "generative-agents": 45}


def broken(folder):
    """The expected files of FOLDER that are not what its manifest says, by name."""
    lines = (folder / "MANIFEST.sha256").read_text().splitlines()
    sealed = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    found = {f"expected/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest() for p in (folder / "expected").iterdir()}
    return sorted(n for n in sealed.keys() | found.keys() if sealed.get(n) != found.get(n))


@pytest.mark.parametrize("name, cases", SETS.items())
def test_every_expected_file_matches_its_manifest(name, cases):
    assert broken(GOLDEN / name) == []
    assert len(list((GOLDEN / name / "expected").iterdir())) == cases


@pytest.mark.parametrize("name", SETS)
def test_an_edited_a_missing_and_an_added_file_are_each_found(name, tmp_path):
    folder = tmp_path / name
    shutil.copytree(GOLDEN / name, folder)
    edited, missing = sorted((folder / "expected").iterdir())[:2]
    data = edited.read_bytes()
    edited.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))       # one byte
    missing.unlink()
    (folder / "expected" / "Z99.json").write_text("{}\n")
    assert broken(folder) == sorted([f"expected/{edited.name}", f"expected/{missing.name}", "expected/Z99.json"])
