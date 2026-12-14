"""No email address in the repository's files (those git tracks). The project's commits use a GitHub noreply address
in git metadata, never in a file; a model run on a signed-in command line may copy the account's
address into what it writes, and nothing from a run is committed without passing this."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
SKIP = {".git", "__pycache__", ".pytest_cache", "venv", ".venv", "node_modules"}


def _files():
    """The repository's own files: what git tracks (CI checks other repositories out inside the
    tree), or every file when this is not a git checkout."""
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
        return [ROOT / n for n in out.stdout.decode().split("\0") if n]
    except (OSError, subprocess.CalledProcessError):
        return [p for p in ROOT.rglob("*") if not SKIP & set(p.relative_to(ROOT).parts)]


def test_no_email_address_in_any_file():
    found = []
    for path in sorted(_files()):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if EMAIL.search(text):
            found.append(str(path.relative_to(ROOT)))
    assert not found, f"an email address in: {found}"
