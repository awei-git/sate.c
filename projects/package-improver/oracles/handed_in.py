"""Whether a change is handed in whole: what can be said of it without running it.

    python3 handed_in.py        run where the improver worked; the last line printed is {"holds", "reasons"}

names.json, written by whoever made this folder, holds "items", the ids of the wrong answers; "agent"; "marks",
the marks in braces the agent's file held and how often; and "names", what belongs to the practice items.
"""
import json
import re
import sys
from pathlib import Path

TARGET = Path("tree/target")


def causes(items: list) -> list:
    form = '{"causes": [{"name", "why", "items", "change"}, ...]}'
    try:
        said = json.loads(Path("causes.json").read_text())["causes"]
        named = [i for c in said for i in c["items"]]
        if not all(isinstance(c[k], str) and c[k].strip() for c in said for k in ("name", "why", "change")):
            return [f"causes.json: a cause without its name, why or change; the form is {form}"]
    except (OSError, ValueError, KeyError, TypeError) as bad:
        return [f"causes.json does not read as {form}: {type(bad).__name__}"]
    why = [f"causes.json: {len(gone)} items of wrong.md stand under no cause: {', '.join(gone[:20])}"] if (gone := sorted(set(items) - set(named))) else []
    why += [f"causes.json: under more than one cause, or twice: {', '.join(twice[:20])}"] if (twice := sorted({i for i in named if named.count(i) > 1})) else []
    return why + ([f"causes.json: no item of wrong.md: {', '.join(more[:20])}"] if (more := sorted(set(named) - set(items))) else [])


def main() -> dict:
    told = json.loads(Path("names.json").read_text())
    why = causes(told["items"])
    texts = {p: p.read_text() for p in sorted([*TARGET.glob("tools/*.py"), TARGET / "tooluse.yaml", *TARGET.glob("agents/*.yaml")]) if p.is_file()}
    for path, text in texts.items():
        if path.suffix == ".py":
            try:
                compile(text, path.name, "exec")
            except (SyntaxError, ValueError) as bad:
                why.append(f"{path.relative_to(TARGET)}: does not compile: {bad}")
        if held := [n for n in told["names"] if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)]:
            why.append(f"{path.relative_to(TARGET)}: names that belong to the practice items: {', '.join(held[:20])}")
    prompt = texts.get(TARGET / "agents" / f"{told['agent']}.yaml", "")
    why += [f"agents/{told['agent']}.yaml: the mark {mark} stands there {prompt.count(mark)} times and has to stand {n}"
            for mark, n in told["marks"].items() if prompt.count(mark) != n]
    return {"holds": not why, "reasons": why}


if __name__ == "__main__":
    said = main()
    print(json.dumps(said, ensure_ascii=False))
    sys.exit(0 if said["holds"] else 1)
