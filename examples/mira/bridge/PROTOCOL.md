# Bridge protocol

The bridge connects a local agent (Python, on a desktop machine) to a mobile app (SwiftUI) through a folder that iCloud Drive keeps in sync. It needs no backend: the agent writes files, the phone reads them; the phone writes command files, the agent reads them. `mira_bridge.py` in this directory is the agent side of the protocol.

The file layout is the source of truth. An optional read-only HTTP mirror (described at the end) can speed up reads, but every write goes through the files.

## Layout

```
<bridge root>/
├── heartbeat.json               agent liveness (agent writes, about every 30 s)
├── users/
│   └── <user_id>/
│       ├── config.json          per-user settings (optional)
│       ├── manifest.json        index of all items (agent-owned)
│       ├── items/               one JSON file per item (agent-owned)
│       │   └── <item_id>.json
│       ├── commands/            the app writes, the agent reads and deletes
│       │   └── cmd_<yyyymmdd>_<hhmmss>_<command_id>.json
│       ├── command_ledger.json  ids of commands already handed to the agent
│       ├── .pending_commands.json  commands the agent re-queued for its next cycle
│       ├── todos.json           todo list
│       └── archive/             items moved out of items/
└── shared/
    └── items/                   items copied here are visible to every user
```

`<bridge root>` is any folder inside the synced drive; the agent and the app are configured with the same path. Each user has a separate namespace under `users/`. One agent process serves several users by iterating `Bridge.for_all_users(root)`, which returns one `Bridge` per directory under `users/` (or a single `default` user when there is none).

## Ownership rules

| Path | Writer | Reader |
|---|---|---|
| `heartbeat.json` | agent | app |
| `items/`, `manifest.json`, `archive/` | agent | app |
| `commands/` | app (creates) | agent (reads, then deletes) |
| `command_ledger.json`, `.pending_commands.json` | agent | agent |
| `config.json` | either, out of band | agent |

The app never edits an item file. A user action (a reply, a cancel, a pin) is a command; the agent applies it and rewrites the item. Keeping one writer per file is what makes a plain file sync safe here: iCloud has no locking, so two writers on the same file would race.

## Item

```json
{
  "id": "req_001",
  "type": "request | discussion | feed",
  "title": "Summarize the release notes",
  "status": "queued | working | needs-input | done | failed | archived",
  "tags": ["urgent"],
  "origin": "user | agent",
  "pinned": false,
  "quick": false,
  "parent_id": "",
  "created_at": "2026-03-26T12:00:00.000Z",
  "updated_at": "2026-03-26T12:01:00.000Z",
  "messages": [
    {
      "id": "a1b2c3d4",
      "sender": "user | agent",
      "content": "Please do this",
      "timestamp": "2026-03-26T12:00:00.000Z",
      "kind": "text | status_card | error"
    }
  ],
  "error": null,
  "result_path": null
}
```

- **Types.** `request`: a task the user asked for. `discussion`: a conversation; one the agent starts begins in `needs-input`. `feed`: a one-way notice from the agent (a briefing, a journal entry), created already `done`.
- **Timestamps** are UTC ISO 8601 with milliseconds and a `Z` suffix, the format the Swift `ISO8601DateFormatter` accepts.
- **Senders** are normalised to `user` or `agent` (`iphone` is accepted as a legacy alias for `user`).
- **Status changes.** A user message on a `done` or `failed` item reopens it as `queued`. Moving to `done`, `failed` or `needs-input` removes any `status_card` messages.
- **Status cards** carry `{"type": "status", "text": ..., "icon": ...}` as JSON in `content`. Emitting a new one replaces the trailing card, so a long task shows one live progress line instead of a stack.
- **De-duplication.** Appending a `text` message identical to the last message from the same sender (within the last five) is a no-op.
- **Errors** set `error` to `{code, message, retryable, timestamp}` and also append a message of kind `error`, so the thread shows it.
- **Decoding** on the app side is fault-tolerant: missing `pinned`, `quick` or `origin` get defaults, and `role` is accepted in place of `sender`. A malformed item must not break the sync of the others.

## Command (app to agent)

```json
{
  "id": "abc12345",
  "type": "new_request | comment | reply | cancel | archive | pin",
  "timestamp": "2026-03-26T12:00:00.000Z",
  "sender": "iphone",
  "title": "Do something",
  "content": "Details here",
  "item_id": "req_001",
  "tags": ["urgent"]
}
```

The file name is `cmd_<date>_<time>_<id>.json`; the last `_`-separated part is the command id, so a command already in the ledger can be skipped without opening its file (which may still be a cloud placeholder).

## Command delivery

`Bridge.poll_commands()` runs once per agent cycle:

1. Ask iCloud to download the `commands/` folder (`brctl download`; skipped where `brctl` does not exist).
2. For each `*.json` file: skip it if its id (from the file name, then from the JSON `id`) is already in the ledger; otherwise read it.
3. Record every newly read id in `command_ledger.json` with a timestamp, and write the ledger **before** deleting any file.
4. Delete the command files, best-effort.
5. Prepend anything in `.pending_commands.json` (commands the agent pushed back with `requeue_command()` because it was busy), then return the list.

The guarantee follows from that order. A crash before step 3 leaves the files in place, so the next cycle reads them again. After step 3 the same command id is never handed to the agent twice: the ledger is the de-duplication record, and a file whose deletion failed is skipped and deleted on a later pass. The handoff is therefore at-most-once from the ledger write on: a crash between the ledger write and the end of the agent's handling loses that command rather than repeating it, which suits commands a person can simply send again. An agent that is too busy to handle a command must call `requeue_command()` (de-duplicated by `item_id`) rather than drop it. Ledger entries older than 7 days are pruned when the ledger is next written.

A command file that cannot be read yet (an iCloud placeholder, or a half-synced file) is copied to a temp file and parsed; if that fails, the agent forces a download and reads it again. If it still cannot be read it is left alone, not recorded and not deleted, and is tried again next cycle.

## Manifest

```json
{
  "updated_at": "2026-03-26T12:01:00.000Z",
  "generation": 42,
  "items": [
    {"id": "req_001", "type": "request", "status": "done", "updated_at": "2026-03-26T12:01:00.000Z"}
  ]
}
```

The app does not scan every item file on each poll. It reads `manifest.json`, compares each entry's `updated_at` with its cache, and fetches only the items that changed. `generation` increases by one on every manifest write, so the app can tell that something changed without diffing.

Every item write updates the manifest incrementally (replace or append that item's entry). If the manifest is missing or unreadable, the agent rebuilds it from `items/` and continues the generation count from the old file when it can read one.

## Heartbeat

```json
{
  "timestamp": "2026-03-26T12:00:00.000Z",
  "status": "online",
  "busy": false,
  "active_count": 0,
  "agent_status": {}
}
```

The app treats the agent as online when `timestamp` is less than 180 seconds old. `agent_status` is optional free-form detail.

## Per-user config

`users/<user_id>/config.json` is optional:

```json
{"agent_name": "Agent", "display_name": "default"}
```

`agent_name` is how the agent refers to itself in that user's threads. Without the file the defaults above apply, with `display_name` set to the user id.

## Maintenance

`archive_done_items(days=7)` keeps `items/` small. Pinned items are never archived. Otherwise an item moves to `archive/` with status `archived` when it is:

- `done`, `failed` or `completed` and not updated for `days`;
- `queued` and not updated for `days` (stuck);
- `working` and not updated for `2 * days` (dead);
- `needs-input`, with no user message at all, and not updated for 12 hours.

Item files that no longer parse are deleted once they are older than 12 hours. The manifest is rebuilt when anything moved.

## Writing files

Every write goes to `<name>.tmp` first and is then renamed over the target. A rename within one directory is atomic, so the other side, or the sync daemon uploading in between, only ever sees the old file or the new one, never a half-written JSON document. Readers ignore `*.tmp`.

## iCloud placeholders

iCloud Drive may list a file whose contents are not on the device yet. The agent forces downloads with `brctl download` and retries reads a few times; the app does the same with `startDownloadingUbiquitousItem()`. On systems without `brctl` the bridge works on any folder, synced or not, which is how the tests run.

## Optional HTTP mirror

When the phone and the desktop are on the same trusted network, a small HTTP service can serve reads faster than iCloud propagates them:

- `GET /api/heartbeat`
- `GET /api/<user_id>/manifest`
- `GET /api/<user_id>/items/<item_id>`

The mirror only reads the same files. Commands, the ledger, the manifest and item ownership stay in the file protocol, and the mirror answers only for known user ids.
