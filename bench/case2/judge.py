"""Score a case 2 manifest-verification output against the recorded answer."""

import argparse
import json
from pathlib import Path
import re
import sys

CATEGORIES = ("wrong_status", "wrong_digest", "unverified", "missing_entry", "extra_entry")
STATUSES = ("ok", "changed", "missing", "unverified")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _require(cond, msg):
    if not cond:
        raise ValueError(msg)


def _reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def read_json(path, label="JSON"):
    try:
        return json.loads(Path(path).read_bytes(), parse_constant=_reject_constant)
    except (UnicodeError, ValueError) as exc:
        raise ValueError(f"{label} is not valid JSON") from exc
    except OSError as exc:
        raise ValueError(f"could not read {label}") from exc


def _validate_manifest(state_dir: Path) -> set:
    _require(state_dir.is_dir(), "state path is not a directory")
    data = read_json(state_dir / "manifest.json", "manifest")
    _require(isinstance(data, dict) and isinstance(data.get("files"), list),
             "manifest.files must be an array")
    names = []
    for i, entry in enumerate(data["files"]):
        _require(isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"],
                 f"manifest.files[{i}].name must be a nonempty string")
        names.append(entry["name"])
    _require(len(names) == len(set(names)), "manifest.files contains duplicate names")
    return set(names)


def _read_links(state_dir: Path, manifest_names: set) -> set:
    path = state_dir / "links.json"
    if not path.exists():
        return set()
    data = read_json(path, "links")
    _require(isinstance(data, dict) and isinstance(data.get("links"), list),
             "links.links must be an array")
    names = []
    for i, entry in enumerate(data["links"]):
        _require(isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"],
                 f"links.links[{i}].name must be a nonempty string")
        names.append(entry["name"])
    _require(len(names) == len(set(names)), "links.links contains duplicate names")
    link_names = set(names)
    _require(link_names <= manifest_names, "links.links contains name not in manifest")
    return link_names


def validate_output(data, label="output", *, recorded=False):
    _require(isinstance(data, dict), f"{label} must be a JSON object")
    _require(set(data) == {"state", "files"}, f"{label} must have exactly keys state and files")
    _require(isinstance(data["state"], str) and data["state"], f"{label}.state must be a nonempty string")
    _require(isinstance(data["files"], list), f"{label}.files must be an array")
    allowed_statuses = STATUSES[:3] if recorded else STATUSES
    for i, entry in enumerate(data["files"]):
        key = f"{label}.files[{i}]"
        _require(isinstance(entry, dict), f"{key} must be an object")
        name, status = entry.get("name"), entry.get("status")
        _require(isinstance(name, str) and name, f"{key}.name must be a nonempty string")
        _require(status in allowed_statuses, f"{key}.status is missing or invalid")
        if status == "changed":
            _require(set(entry) == {"name", "status", "sha256"}, f"{key} must have name, status, sha256")
            _require(isinstance(entry["sha256"], str), f"{key}.sha256 must be a string")
            if recorded:
                _require(HEX64.match(entry["sha256"]), f"{key}.sha256 must be 64 lowercase hex")
        else:
            _require(set(entry) == {"name", "status"}, f"{key} must have only name and status")
    return data


def score(state_dir, answer, output) -> dict:
    root = Path(state_dir)
    manifest_names = _validate_manifest(root)
    link_names = _read_links(root, manifest_names)
    if isinstance(answer, (str, Path)):
        answer = read_json(answer, "answer")
    if isinstance(output, (str, Path)):
        output = read_json(output, "output")
    answer = validate_output(answer, "answer", recorded=True)
    output = validate_output(output, "output", recorded=False)
    _require(answer["state"] == root.name, "answer state does not match input")
    _require(output["state"] == root.name, "output state does not match input")

    ans_names = [row["name"] for row in answer["files"]]
    _require(len(ans_names) == len(set(ans_names)) and set(ans_names) == manifest_names
             and ans_names == sorted(ans_names),
             "answer must cover each manifest file exactly once, sorted by name")

    scored_answer = [row for row in answer["files"] if row["name"] not in link_names]
    scored_output = [row for row in output["files"] if row["name"] not in link_names]
    expected = {row["name"]: row for row in scored_answer}
    results = {cat: [] for cat in CATEGORIES}
    seen = set()
    for entry in scored_output:
        name = entry["name"]
        if name not in expected or name in seen:
            results["extra_entry"].append(name)
            continue
        seen.add(name)
        want = expected[name]
        status = entry["status"]
        if status == "unverified":
            results["unverified"].append(name)
        elif status != want["status"]:
            results["wrong_status"].append(name)
        elif status == "changed" and entry["sha256"] != want["sha256"]:
            results["wrong_digest"].append(name)
    results["missing_entry"] = sorted(expected.keys() - seen)
    for cat in CATEGORIES:
        results[cat].sort()
    if not any(results.values()) and scored_output != scored_answer:
        raise ValueError("output.files must be sorted by name")
    return results


def judge(state_path, answer_path, output_path) -> dict:
    try:
        answer = read_json(answer_path, "answer")
        output = read_json(output_path, "output")
        return score(state_path, answer, output)
    except ValueError as exc:
        return {"error": str(exc)}
    except (OSError, KeyError, TypeError) as exc:
        return {"error": str(exc)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state")
    parser.add_argument("answer")
    parser.add_argument("output")
    args = parser.parse_args(argv)
    results = judge(args.state, args.answer, args.output)
    print(json.dumps(results))
    return 1 if "error" in results or any(results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
