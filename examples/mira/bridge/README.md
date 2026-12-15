# bridge

The phone-to-agent link: a file protocol over a folder that iCloud Drive syncs, with no backend. `PROTOCOL.md` is the specification; `mira_bridge.py` is the agent side (stdlib only).

The agent owns item files and the manifest, the phone writes command files, and every write is tmp-then-rename. Commands are de-duplicated through a ledger written before the command files are deleted. The manifest carries a generation counter so the app fetches only changed items.

```python
from mira_bridge import Bridge

bridge = Bridge("/path/to/synced/Bridge", user_id="default")
bridge.heartbeat()
for cmd in bridge.poll_commands():
    if cmd["type"] == "new_request":
        bridge.create_item(cmd["item_id"], "request", cmd.get("title", ""), cmd.get("content", ""))
        bridge.update_status(cmd["item_id"], "done", agent_message="Done.")
```

## Tests

```
pytest bridge/tests
```

The tests run on a temp directory with `brctl` (the iCloud download helper) made unavailable, so they work on any OS.
