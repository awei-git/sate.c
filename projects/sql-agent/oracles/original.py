"""The tuner's acceptance: a proposal is the whole new text of one prompt of the agent, and the old
program's text stands in it as it did.

    python3 original.py        the task and the candidate on standard input, as the engine hands them

In a prompt of the agent, every line from one that starts with "----- BEGIN ORIGINAL" to the next
that starts with "----- END ORIGINAL" is the old program's text. KEPT holds a digest of each such
block of each prompt, in order, and none of their text. A proposal that changes a block, drops
one, adds one or leaves a marker line without its pair is not taken; neither is one that drops a
mark in braces the engine fills. The last line printed is one JSON object: `holds` and `reasons`.
"""
import hashlib
import json
import sys

BEGIN, END = "----- BEGIN ORIGINAL", "----- END ORIGINAL"
MARKS = ("{payload}", "{feedback}", "{observations}")
KEPT = {"analyst": ["19b42f4e8e25796931e29c183d9f16d7c7bd3c09b5078546077a2c93eba500aa"]}


def original(text: str) -> tuple:
    """(the ORIGINAL blocks of a prompt, each from its BEGIN line to its END line with both; the
    marker lines that open or close no block)."""
    found, stray, block = [], [], None
    for line in text.split("\n"):
        if line.startswith(BEGIN):
            if block is not None:
                stray.append(block[0])
            block = [line]
        elif line.startswith(END):
            if block is None:
                stray.append(line)
            else:
                found.append("\n".join([*block, line]))
                block = None
        elif block is not None:
            block.append(line)
    if block is not None:
        stray.append(block[0])
    return found, stray


def problems(artifact) -> list:
    if not isinstance(artifact, dict) or artifact.get("source") != "prompts" or not isinstance(artifact.get("text"), str):
        return ['A proposal gives the whole new text of one prompt of the agent: "source": "prompts", "name", "text".']
    name = artifact.get("name")
    if name not in KEPT:
        return [f"{name!r} is not an agent of this package whose prompt can change: one of {', '.join(sorted(KEPT))}."]
    found, stray = original(artifact["text"])
    now = [hashlib.sha256(block.encode()).hexdigest() for block in found]
    why = [f"The marker line {line!r} opens or closes no ORIGINAL block." for line in stray]
    if len(now) != len(KEPT[name]):
        why.append(f"The prompt of {name} holds {len(KEPT[name])} ORIGINAL blocks; the proposal holds {len(now)}.")
    else:
        why += [f"ORIGINAL block {n} of the prompt of {name} is not what it was. Every line from its BEGIN line to "
                "its END line stays character for character."
                for n, (one, other) in enumerate(zip(now, KEPT[name]), 1) if one != other]
    outside = artifact["text"]
    for block in found:
        outside = outside.replace(block, "")
    why += [f"The mark {mark} must stand in the new text exactly once, outside the ORIGINAL blocks."
            for mark in MARKS if outside.count(mark) != 1]
    return why


if __name__ == "__main__":
    why = problems(json.load(sys.stdin).get("artifact"))
    print(json.dumps({"holds": not why, "reasons": why}, ensure_ascii=False))
    sys.exit(1 if why else 0)
