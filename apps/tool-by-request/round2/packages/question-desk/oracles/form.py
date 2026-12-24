"""Check the shape of the answer, and that a file is called missing exactly when it is not there."""
import json
from pathlib import Path
import sys


def problem(artifact, root=Path(".")):
    if not isinstance(artifact, dict) or set(artifact) != {"state", "status", "answer"} or not isinstance(artifact["state"], str):
        return "the artifact must name its state as text and give a status and an answer"
    if artifact["status"] not in ("ok", "missing", "not_computed"):
        return "invalid status"
    if isinstance(artifact["answer"], dict) != (artifact["status"] == "ok") or not isinstance(artifact["answer"], (dict, type(None))):
        return "the answer is an object exactly when the status is ok, and null otherwise"
    files = json.loads((root / "request.json").read_text())["files"]
    if all((root / name).is_file() for name in files) == (artifact["status"] == "missing"):
        return "the status is missing exactly when a file the request names is not there"
    return None


if __name__ == "__main__":
    try:
        issue = problem(json.load(sys.stdin).get("artifact"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        issue = "could not read the request or the artifact"
    print(json.dumps({"holds": issue is None, "problems": [issue] if issue else []}))
    sys.exit(1 if issue else 0)
