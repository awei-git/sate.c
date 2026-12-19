"""Check the shape of the answer and whether listed files exist."""
import json
import re
import sys
from pathlib import Path


def problem(artifact, root=Path(".")):
    if (not isinstance(artifact, dict) or set(artifact) != {"state", "files"}
            or not isinstance(artifact["state"], str)):
        return "the artifact must name its state as text and give its files"
    entries = artifact["files"]
    names = sorted(entry["name"] for entry in json.loads((root / "manifest.json").read_text())["files"])
    if (not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries)
            or [entry.get("name") for entry in entries] != names):
        return "files must list every manifest name once, in order"
    for entry in entries:
        status = entry.get("status")
        if status not in ("ok", "changed", "missing", "unverified"):
            return "invalid status"
        keys = {"name", "status", "sha256"} if status == "changed" else {"name", "status"}
        if set(entry) != keys or (status == "changed" and (
                not isinstance(entry["sha256"], str) or not re.fullmatch("[0-9a-f]{64}", entry["sha256"]))):
            return "invalid entry fields or digest"
        if (root / "files" / entry["name"]).is_file() == (status == "missing"):
            return "file presence does not match the status"
    return None


if __name__ == "__main__":
    try:
        issue = problem(json.load(sys.stdin).get("artifact"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        issue = "could not read the manifest or artifact"
    print(json.dumps({"holds": issue is None, "problems": [issue] if issue else []}))
    sys.exit(1 if issue else 0)
