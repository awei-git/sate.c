"""The copy that break_the_code.py runs the suite in. The breaks themselves run on main, not on a pull request."""
import subprocess

import pytest
from break_the_code import copy_suite
from conftest import ROOT


def test_the_copy_holds_every_file_of_the_repository(tmp_path):
    if not (ROOT / ".git").exists():
        pytest.skip("no list of files to hold the copy to")
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")[:-1]
    copy_suite(tmp_path)
    assert tracked and [name for name in tracked if not (tmp_path / name).exists()] == []
