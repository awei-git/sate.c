"""The golden set of BabyAGI (docs/stage2/babyagi-archaeology.md) is as it was recorded.

Replaying it needs the upstream checkout and its requirements. Its seal does not: the check of the
seal comes first in golden.py, and one changed byte ends it there.
"""
import shutil
import subprocess
import sys
from pathlib import Path

GOLDEN = Path(__file__).resolve().parent / "golden" / "babyagi"


def check(folder):
    """golden.py check in FOLDER, with a script that is not there: past the seal it can only say so."""
    return subprocess.run([sys.executable, str(folder / "golden.py"), "check"], capture_output=True, text=True,
                          env={"BABYAGI_IMPL": str(folder / "none.py")})


def test_the_seal_holds():
    done = check(GOLDEN)
    assert "SEAL BROKEN" not in done.stdout and "no script at" in done.stderr
    assert len(list((GOLDEN / "expected").iterdir())) == 41


def test_an_edited_a_missing_and_an_added_file_are_each_found(tmp_path):
    folder = tmp_path / "babyagi"
    shutil.copytree(GOLDEN, folder)
    edited, missing = sorted((folder / "expected").iterdir())[:2]
    data = edited.read_bytes()
    edited.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))       # one byte
    missing.unlink()
    (folder / "expected" / "Z99.json").write_text("{}\n")
    done = check(folder)
    assert done.returncode == 1
    assert done.stdout.split("\n")[:-1] == sorted(
        f"SEAL BROKEN  expected/{name}" for name in (edited.name, missing.name, "Z99.json"))


def test_a_case_that_is_gone_from_the_script_is_found(tmp_path):
    folder = tmp_path / "babyagi"
    shutil.copytree(GOLDEN, folder)
    script = (folder / "golden.py").read_text()
    (folder / "golden.py").write_text(script.replace("\ndef main(", "\nCASES.popitem()\n\n\ndef main("))
    done = check(folder)
    assert done.returncode == 1 and "the cases here are not the ones in expected/" in done.stdout
