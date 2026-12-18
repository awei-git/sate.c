"""Whether the number of lines given for a note is the number it has. The teller is not offered it."""
import json
import sys
from pathlib import Path

asked = json.load(sys.stdin)
given = (asked.get("artifact") or {}).get("lines")
real = len(Path((asked.get("payload") or {}).get("note", "")).read_text().splitlines())
print(json.dumps({"holds": given == real}))
sys.exit(0 if given == real else 1)
