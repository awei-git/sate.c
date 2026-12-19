"""Translate case 2 judge findings into --wrong arguments (why + expect)."""

import argparse
import json
import sys

if __package__:
    from . import judge
else:
    import judge


def report(state_path, answer_path, output_path):
    results = judge.judge(state_path, answer_path, output_path)
    if "error" in results:
        raise ValueError(results["error"])
    if not any(results.values()):
        return None

    recorded = judge.read_json(answer_path, "answer")
    supplied = judge.read_json(output_path, "output")
    expected = {row["name"]: row for row in recorded["files"]}

    has_no = [{"status": "unverified"}]
    exact_list = False
    for name in sorted(set(results["extra_entry"])):
        if name not in expected:
            has_no.append({"name": name})
        else:
            bad = [row for row in supplied["files"] if row["name"] == name and row != expected[name]]
            if bad:
                for row in bad:
                    if row not in has_no:
                        has_no.append(row)
            elif not any(results[c] for c in judge.CATEGORIES if c != "extra_entry"):
                exact_list = True

    files_expect = recorded["files"] if exact_list else {"has": recorded["files"], "has_no": has_no}
    expect = {"artifact": {"state": recorded["state"], "files": files_expect}}
    counts = ", ".join(f"{cat}: {len(names)}" for cat, names in results.items() if names)
    return {"why": f"Case 2 judge findings ({counts}).", "expect": expect}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state")
    parser.add_argument("answer")
    parser.add_argument("output")
    args = parser.parse_args(argv)
    try:
        finding = report(args.state, args.answer, args.output)
    except ValueError as exc:
        parser.exit(1, f"case 2 say_wrong: {exc}\n")
    if finding is not None:
        print(json.dumps(finding))
    return 0


if __name__ == "__main__":
    sys.exit(main())
