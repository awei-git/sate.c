"""Stands in for a coding agent in the tests. It runs in the copy it was given and does what its
MODE says; MODE is the first word of the environment variable FAKE_AGENT."""
import json
import os
import sys
import time
from pathlib import Path

mode = os.environ.get("FAKE_AGENT", "sign")
seen = sorted(p.name for p in Path(".").iterdir())
if mode == "hang":
    time.sleep(30)
if mode == "fail":
    sys.exit("the agent gave up")
if mode == "fail-spent":                                     # it spent, then failed
    print(json.dumps({"total_cost_usd": 0.05}))
    sys.exit(1)
if mode == "env":                                            # what the command was allowed to see
    Path("notes.md").write_text(" ".join(sorted(os.environ)) + "\n")
    print(json.dumps({"total_cost_usd": 0.0}))
    sys.exit(0)
if mode == "delete":
    os.remove("notes.md")
    print(json.dumps({"total_cost_usd": 0.01}))
    sys.exit(0)
if mode != "outside-only":
    Path("notes.md").write_text(Path("notes.md").read_text() + "-- ed\n")
if mode in ("outside", "outside-only"):
    Path("brief.md").write_text("rewritten\n")              # readable, not writable
    Path("new.md").write_text("made up\n")                  # not in the scope at all
if mode == "link":
    os.remove("notes.md")
    os.symlink("/etc/hosts", "notes.md")
served = os.environ.get("FAKE_AGENT_SERVED")                 # the model its reply says answered
print(json.dumps({"total_cost_usd": 0.02, "saw": seen, "prompt": sys.argv[1][:40]}
                 | ({"modelUsage": {served: {"outputTokens": 1}}} if served else {})))
