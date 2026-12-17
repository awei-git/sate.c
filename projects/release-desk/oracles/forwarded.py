"""The oracle of release-desk: what the announcement forwards is what came back.

The director combines what its two systems returned and edits none of it. A reference to a source
proves only that the source can be read again; it does not prove that the text beside it is the
text that came back. This script is handed, on its standard input, the announcement (`artifact`)
and what each assignment of the run returned as Runtime wrote it down (`returned`), and checks
the forwarded parts field for field:

    notes_file, items     the notes system's `file` and `items`
    getting_started       the qa system's artifact, whole

It exits 0 when every part is as it came back, and otherwise says which is not.
"""
import json
import sys

facts = json.load(sys.stdin)
said = facts.get("artifact") if isinstance(facts.get("artifact"), dict) else {}
back = {}
for r in facts.get("returned") or []:
    back.setdefault(r.get("to"), r.get("artifact"))
notes = back.get("notes") if isinstance(back.get("notes"), dict) else {}
wanted = {"notes_file": notes.get("file"), "items": notes.get("items"), "getting_started": back.get("qa")}
changed = sorted(k for k, v in wanted.items() if v is None or said.get(k) != v)
print(json.dumps({"forwarded_as_returned": not changed, "not_as_returned": changed}))
sys.exit(1 if changed else 0)
