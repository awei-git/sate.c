"""Whether a change is handed in whole: what can be said of it without running it.

    python3 handed_in.py        run where the improver worked; the last line printed is {"holds", "reasons"}

names.json, written by whoever made this folder, holds "items", the ids of the wrong answers; "agent"; "marks",
the marks in braces the agent's file held and how often; "files", what each file of the package was, by its digest;
"tools", each tool there was with its script; and "names", what belongs to the practice items.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

TARGET = Path("tree/target")


def causes(items: list) -> list:
    form = '{"causes": [{"name", "why", "items", "change"}, ...]}'
    try:
        said = json.loads(Path("causes.json").read_text())["causes"]
        named = [i for c in said for i in c["items"]]
        if len({c["name"] for c in said}) < len(said):
            return ["causes.json: two causes have one name"]
        if not all(isinstance(c[k], str) and c[k].strip() for c in said for k in ("name", "why", "change")):
            return [f"causes.json: a cause without its name, why or change; the form is {form}"]
    except (OSError, ValueError, KeyError, TypeError) as bad:
        return [f"causes.json does not read as {form}: {type(bad).__name__}"]
    why = [f"causes.json: {len(gone)} items of wrong.md stand under no cause: {', '.join(gone[:20])}"] if (gone := sorted(set(items) - set(named))) else []
    why += [f"causes.json: under more than one cause, or twice: {', '.join(twice[:20])}"] if (twice := sorted({i for i in named if named.count(i) > 1})) else []
    return why + ([f"causes.json: no item of wrong.md: {', '.join(more[:20])}"] if (more := sorted(set(named) - set(items))) else [])


def tools(told: dict) -> list:
    """A new tool has a script of its own: the engine takes no second tool on the script of one that was there."""
    try:
        now = {t["name"]: t.get("script") for t in yaml.safe_load((TARGET / "tooluse.yaml").read_text())["tools"]}
    except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError) as bad:
        return [f"tooluse.yaml does not read as a list of tools: {type(bad).__name__}: {bad}"]
    new = {name: script for name, script in now.items() if name not in told["tools"]}
    why = [f"tooluse.yaml: the new tool {name} runs {script}, the script of a tool that was there; give it a file of its own"
           for name, script in new.items() if script in told["tools"].values()]
    why += [f"tooluse.yaml: the new tool {name} names {script}, and there is no such file" for name, script in new.items()
            if not (isinstance(script, str) and (TARGET / script).is_file())]
    return why + [f"tooluse.yaml: the tool {name} is gone" for name in told["tools"] if name not in now]


def main() -> dict:
    told = json.loads(Path("names.json").read_text())
    why = causes(told["items"]) + tools(told)
    texts = {p: p.read_text() for p in sorted([*TARGET.glob("tools/*.py"), TARGET / "tooluse.yaml", *TARGET.glob("agents/*.yaml")]) if p.is_file()}
    for path, text in texts.items():
        if path.suffix == ".py":
            try:
                compile(text, path.name, "exec")
            except (SyntaxError, ValueError) as bad:
                why.append(f"{path.relative_to(TARGET)}: does not compile: {bad}")
        if held := [n for n in told["names"] if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)]:
            why.append(f"{path.relative_to(TARGET)}: names that belong to the practice items: {', '.join(held[:20])}")
    if all(told["files"].get(path.as_posix()) == hashlib.sha256(text.encode()).hexdigest() for path, text in texts.items()):
        why.append("nothing in the package was changed")
    prompt = texts.get(TARGET / "agents" / f"{told['agent']}.yaml", "")
    why += [f"agents/{told['agent']}.yaml: the mark {mark} stands there {prompt.count(mark)} times and has to stand {n}"
            for mark, n in told["marks"].items() if prompt.count(mark) != n]
    return {"holds": not why, "reasons": why}


if __name__ == "__main__":
    said = main()
    print(json.dumps(said, ensure_ascii=False))
    sys.exit(0 if said["holds"] else 1)
