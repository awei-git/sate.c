"""Stands in for `claude -p --output-format json` in the tests. FAKE_CLAUDE_SERVED names the model
its reply says answered (in `modelUsage`); empty or unset, the reply says nothing about it."""
import json
import os

served = os.environ.get("FAKE_CLAUDE_SERVED", "")
reply = {"type": "result", "is_error": False, "result": "fine", "total_cost_usd": 0.01}
if served:
    reply["modelUsage"] = {name: {"inputTokens": 1, "outputTokens": 1} for name in served.split(",")}
print(json.dumps(reply))
