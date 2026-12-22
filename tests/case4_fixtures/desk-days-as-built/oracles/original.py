"""The tuner's acceptance: a proposal is the whole new text of one prompt of the desk, and the old
program's text stands in it as it did.

    python3 original.py        the task and the candidate on standard input, as the engine hands them

In a prompt of the desk, every line from one that starts with "----- BEGIN ORIGINAL" to the next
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
KEPT = {
 "cio": [
  "aefe8b6a3a456782450110e9947ac0a5958dd6f7495a8c18d95f4ab7e9b41ef9",
  "93d218f018ea33196acccadf235269c0a4bee8799504e554a789e62694c7bd4f"
 ],
 "crowd-r1": [
  "c397172ed183be9ce5c0ce7aed7ec2ae3f95975bcec449bba7132812617fe690",
  "ef1996bd8be310608392ad3f121b25537602ec50f5eeae88c0b4a00df56dd392"
 ],
 "crowd-r2": [
  "c397172ed183be9ce5c0ce7aed7ec2ae3f95975bcec449bba7132812617fe690",
  "0ce88f459e12d722c76905590adc349e420a9ae370b4babc8f5bab63c417b364"
 ],
 "macro-r1": [
  "8a210ba318d60dc2acc347ec09f56b71da2277303870a41efbefbf48409cfd8b",
  "76b161494c92242589237d830815ae28f3125ac5f820d243194c84b7ae7915a9"
 ],
 "macro-r2": [
  "8a210ba318d60dc2acc347ec09f56b71da2277303870a41efbefbf48409cfd8b",
  "fd65d4d5caa4927511415c056e2c05d83c24ff8b119d07d1c111fd0c7e8f7b4c"
 ],
 "micro-r1": [
  "64492225bb59de647a0d65584bc599942b11111ccf4a20295ffa7578d0e4bec8",
  "cbfbe4e558c9c8d450275cd240b6982e9e913a3a581ef590d0689f4d9eb2ab16"
 ],
 "micro-r2": [
  "64492225bb59de647a0d65584bc599942b11111ccf4a20295ffa7578d0e4bec8",
  "f52cb9b17bce8506458e1005e8969ab24e7321b2e599c4dfcabf3902baf5de90"
 ]
}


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
        return ['A proposal gives the whole new text of one prompt of the desk: "source": "prompts", "name", "text".']
    name = artifact.get("name")
    if name not in KEPT:
        return [f"{name!r} is not an agent of the desk whose prompt can change: one of {', '.join(sorted(KEPT))}."]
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
