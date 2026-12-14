"""Where the sate.c checkout is.

The package holds the engine. The template every project file follows
(framework/project.template.json), its checker (tools/project_file.py) and the examples stay in
the repository, one copy each. `build`, `contrast` and `evals` read them from a checkout:

1. the one this package sits in (a clone, or `pip install -e prototype`);
2. else the directory SATEC_HOME names;
3. else the working directory or one of its parents.

An installed package (`pip install ./prototype`) finds the checkout by 2 or 3.
"""

from __future__ import annotations

import os
from pathlib import Path


class CheckoutMissing(FileNotFoundError):
    """No checkout was found; the message says how to give one."""


MARKERS = ("framework/project.template.json", "tools/project_file.py")


def is_checkout(path: Path) -> bool:
    return all((path / m).is_file() for m in MARKERS)


def find() -> Path | None:
    """The checkout's root, or None when there is none."""
    candidates = [Path(__file__).resolve().parents[2]]
    if os.environ.get("SATEC_HOME"):
        candidates.append(Path(os.environ["SATEC_HOME"]).expanduser().resolve())
    cwd = Path.cwd().resolve()
    candidates += [cwd, *cwd.parents]
    return next((c for c in candidates if is_checkout(c)), None)


def require(what: str) -> Path:
    root = find()
    if root is None:
        raise CheckoutMissing(
            f"{what} reads the template and examples from a checkout of the sate.c repository: "
            "run it from inside one, or set SATEC_HOME to its root")
    return root
