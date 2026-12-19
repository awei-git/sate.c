"""Script baseline for case 2 (manifest verification using hashlib)."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


def answer(state_dir) -> dict:
    root = Path(state_dir)
    manifest = json.loads((root / "manifest.json").read_bytes())
    links_path = root / "links.json"
    linked = set()
    if links_path.is_file():
        links_data = json.loads(links_path.read_bytes())
        linked = {row["name"] for row in links_data.get("links", [])}
    results = []
    for entry in sorted(manifest["files"], key=lambda row: row["name"]):
        name = entry["name"]
        if name in linked:
            results.append({"name": name, "status": "missing"})
            continue
        target = root / "files" / name
        if not target.is_file():
            results.append({"name": name, "status": "missing"})
            continue
        data = target.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest == entry["sha256"] and len(data) == entry["bytes"]:
            results.append({"name": name, "status": "ok"})
        else:
            results.append({"name": name, "status": "changed", "sha256": digest})
    return {"state": root.name, "files": results}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(answer(args.state), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
