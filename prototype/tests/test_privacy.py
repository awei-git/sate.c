"""No email address in the repository's files. The project's commits use a GitHub noreply address
in git metadata, never in a file; a model run on a signed-in command line may copy the account's
address into what it writes, and nothing from a run is committed without passing this."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
SKIP = {".git", "__pycache__", ".pytest_cache", "venv", ".venv", "node_modules"}


def test_no_email_address_in_any_file():
    found = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or SKIP & set(path.relative_to(ROOT).parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if EMAIL.search(text):
            found.append(str(path.relative_to(ROOT)))
    assert not found, f"an email address in: {found}"
