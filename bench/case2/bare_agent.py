"""Run the bare coding agent on the case 2 manifest task."""

import json
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from bench.case1 import bare_agent  # noqa: E402

PROMPT = """Verify manifest.json against the files listed in it under files/<name>.
Each entry in the manifest lists a name, byte count and expected SHA-256.
Reply with one JSON object with state set to "{state}" and files set to a list
containing exactly one item per manifest name, sorted by name. Each item has
name and status. Use ok when the content matches, changed when the file is
present with different content, missing when it is absent, and unverified
when it is present but you cannot verify its content. Only changed items
include sha256, the file's current SHA-256 as 64 lowercase hexadecimal digits.
"""


def last_object(reply):
    decoder, found = json.JSONDecoder(), None
    for index, char in enumerate(reply):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(reply[index:])
        except ValueError:
            continue
        if isinstance(value, dict) and isinstance(value.get("files"), list) and isinstance(value.get("state"), str):
            found = value
    return found


if __name__ == "__main__":
    bare_agent.PROMPT = PROMPT
    bare_agent.contract = lambda: ""
    bare_agent.last_object = last_object
    raise SystemExit(bare_agent.main())
