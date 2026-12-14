"""docs/invariants-tests.md maps each invariant of framework/core.md §6 to the checks and tests
that check it. These tests keep the map true: every invariant has a row, and every test, check
function and fixture the map names exists."""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
MAP = REPO / "docs" / "invariants-tests.md"
CORE = REPO / "framework" / "core.md"
STATUS = {"checked", "partly checked"}


def invariants():
    """The IDs in core.md §6's table, in order."""
    section = CORE.read_text().split("## 6. Invariants", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\| (I-\d+) \|", section, re.M)


def rows():
    """Invariant ID -> the row's cells, for the map's first table."""
    out = {}
    for line in MAP.read_text().splitlines():
        m = re.match(r"^\| (I-\d+) ", line)
        if m:
            out[m.group(1)] = [c.strip() for c in line.strip().strip("|").split("|")]
    return out


def defined(path: Path, name: str) -> bool:
    return re.search(rf"^def {re.escape(name)}\(", path.read_text(), re.M) is not None


def test_every_invariant_has_one_row_and_no_other_rows():
    assert invariants() == [f"I-{n}" for n in range(1, 18)]
    assert list(rows()) == invariants()


@pytest.mark.parametrize("inv", [f"I-{n}" for n in range(1, 18)])
def test_the_row_names_a_static_check_a_fixture_and_a_runtime_test_that_exist(inv):
    static, runtime, status, gap = rows()[inv][1:5]
    assert status in STATUS, f"{inv}: status {status!r}"
    if status == "partly checked":
        assert gap, f"{inv}: a partly checked invariant says what is not asserted"
    refs = re.findall(r"`([^`]+)`", static)
    checks = [r.split("::") for r in refs if "::" in r]
    fixtures = [r for r in refs if r.startswith("tools/fixtures/")]
    assert checks and fixtures, inv
    for path, name in checks:
        assert defined(REPO / path, name), f"{inv}: {path}::{name} is not defined"
    for f in fixtures:
        assert (REPO / f).is_file(), f"{inv}: {f} is missing"
    assert f"bad-{inv.lower()}.yaml" in static, f"{inv}: its own fixture is not named"
    tests = [r.split("::") for r in re.findall(r"`([^`]+)`", runtime)]
    assert tests, f"{inv}: no runtime test"
    for path, name in tests:
        assert path.startswith("prototype/tests/test_"), path
        assert defined(REPO / path, name), f"{inv}: {path}::{name} is not defined"
