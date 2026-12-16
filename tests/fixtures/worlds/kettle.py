"""A small git repository for the examples' tests: a kettle controller and four commits.

    python tests/fixtures/worlds/kettle.py DIR      make it in DIR

Author, committer and dates are fixed, so the commit ids are the same on every machine.
"""
import os
import subprocess
import sys
from pathlib import Path

COMMITS = [
    ("Add the kettle controller", {
        "README.md": "# kettle\n\nA small controller for an electric kettle.\n\n## Install\n\n"
                     "    pip install kettle\n\n## Use\n\nRun `kettle boil` to boil the water.\n",
        "kettle/settings.py": '"""Settings for the kettle controller."""\n\nBOIL_TIMEOUT_S = 240\nPOLL_S = 10\n',
    }),
    ("Stop the heater after BOIL_TIMEOUT_S", {
        "kettle/control.py": "from kettle.settings import BOIL_TIMEOUT_S\n\n\ndef boil(heater, clock):\n"
                             "    heater.on()\n    clock.wait(BOIL_TIMEOUT_S)\n    heater.off()\n",
    }),
    ("Poll the temperature every 2 s", {
        "kettle/settings.py": '"""Settings for the kettle controller."""\n\nBOIL_TIMEOUT_S = 240\nPOLL_S = 2\n',
    }),
    ("Document the boil timeout in the README", {
        "README.md": "# kettle\n\nA small controller for an electric kettle.\n\n## Install\n\n"
                     "    pip install kettle\n\n## Use\n\nRun `kettle boil` to boil the water. The heater "
                     "switches off after four minutes if the water has not boiled.\n",
    }),
]


def make(folder) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(folder), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "Kettle", "GIT_AUTHOR_EMAIL": "kettle@example.invalid",
           "GIT_COMMITTER_NAME": "Kettle", "GIT_COMMITTER_EMAIL": "kettle@example.invalid"}
    git = lambda *a, **e: subprocess.run(["git", "-c", "commit.gpgsign=false", *a], cwd=folder,  # noqa: E731
                                         env={**env, **e}, check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    for n, (subject, files) in enumerate(COMMITS):
        for name, text in files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text)
        date = f"2026-01-0{n + 1}T12:00:00+00:00"
        git("add", "-A")
        git("commit", "-q", "-m", subject, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    return folder


if __name__ == "__main__":
    make(sys.argv[1])
