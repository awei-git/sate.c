"""Project packages as text, for tests: a test edits a package the way an author does, then builds it.

`text(name)` is an example package in its text form (docs/builder.md §2.3), with every sha256 left
empty; `put(text, root)` writes such a text as a package and fills the hashes in; `edit(text, fn)`
calls fn(root, index) on the package as files, so a test can change the index or remove a file,
and returns the text again.
"""
import json
import tempfile
from pathlib import Path

from satec.package import INDEX, pack, refresh, unpack

PACKAGES = Path(__file__).resolve().parents[1] / "examples" / "packages"


def text(name):
    return pack(PACKAGES / name, hashes=False)


def put(text_, root):
    root = Path(root)
    unpack(text_, root)
    refresh(root)
    return root


def edit(text_, fn):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "p"
        unpack(text_, root)
        index = json.loads((root / INDEX).read_text())
        fn(root, index)
        (root / INDEX).write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
        return pack(root, hashes=False)


def drop_agent(root, index, agent):
    """Remove an agent, its binding and its prompt files."""
    a = next(x for x in index["agents"] if x["id"] == agent)
    b = json.loads((root / a["binding"]["file"]).read_text())
    for key in ("system_prompt", "prompt"):
        if b[key]:
            (root / b[key]["file"]).unlink()
    (root / a["binding"]["file"]).unlink()
    index["agents"].remove(a)


def budget(index, scope, value=None):
    """Set a budget line's hard cap, or remove the line (value None)."""
    from satec.package import BUDGET
    lines = index["input"]["budget"]["lines"]
    lines[:] = [ln for ln in lines if ln["scope"] != scope]
    if value is not None:
        dim = BUDGET[scope][0]
        lines.append({"dimension": dim, "scope": scope, "hard_cap": value,
                      "unit": "s" if dim == "time" else "attempts" if scope == "attempts in one run" else "calls"})


def tool(index, name):
    return next(t for t in index["tooluse"]["whitelist"] if t["tool"] == name)


def model_call(text_):
    """dupcharge with its worker a model call, the form it had before it became an agent run, for
    the tests of that form (it leaves with the last model-call worker)."""
    def back(root, index):
        models = json.loads((root / "runtime" / "models.json").read_text())
        models["agents"].pop("fixer", None)
        (root / "runtime" / "models.json").write_text(json.dumps(models, indent=2) + "\n")
        index["input"]["budget"]["lines"] = [ln for ln in index["input"]["budget"]["lines"]
                                             if ln["scope"] != "money in one run"]
        prompt = root / "prompts" / "fixer.md"
        prompt.write_text(prompt.read_text().replace(
            "charge.py is in your working directory. Change it there, in place, with your tools: your\n"
            "reply is not read, only the file.\n",
            "Reply with the complete new content of charge.py and nothing else: no explanation, no code fence.\n"))
    return edit(text_, back)
