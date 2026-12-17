"""The oracle of bug-fix: whether the code under src/ is fixed.

The worker reads a copy of each check in checks/ of its world; this script, not that copy, is
what judges. It lies in the package, where no worker can reach it, and the package names its
sha256: a changed script is not run. It is run in the candidate world, which it reads and does not
write, with the name of the check the task gives:

    python3 oracles/check.py checks/check_stats.py

It exits 0 and prints "all checks passed" when every assertion of that check holds.
"""
import sys

sys.path.insert(0, "src")


def stats():
    from stats import median
    assert median([3, 1, 2]) == 2
    assert median([4, 1, 3, 2]) == 2.5
    assert median([7]) == 7


def slug():
    from slug import slugify
    assert slugify("Hello, World!") == "hello-world"
    assert slugify("  Two   spaces ") == "two-spaces"
    assert slugify("Version 2.0 is out") == "version-2-0-is-out"


def calendar():
    from calendar_rules import is_leap
    assert is_leap(2024) and not is_leap(2023)
    assert not is_leap(1900) and not is_leap(2100)
    assert is_leap(2000) and is_leap(2400)


CHECKS = {"checks/check_stats.py": stats, "checks/check_slug.py": slug, "checks/check_calendar.py": calendar}

if len(sys.argv) != 2 or sys.argv[1] not in CHECKS:
    sys.exit(f"no such check: {sys.argv[1:]!r}; one of {', '.join(CHECKS)}")
CHECKS[sys.argv[1]]()
print("all checks passed")
