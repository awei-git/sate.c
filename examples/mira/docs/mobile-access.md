# Mobile access

The owner talks to Mira from a phone: new requests, replies in a thread, approvals, status. The transport went through three implemented stages and one designed stage. Each stage kept the same rule: the phone never connects to an endpoint that is open to the internet.

## Stage 1: a file bus over iCloud Drive

The first transport needed no server at all. Phone and agent exchanged JSON files in a shared iCloud Drive folder, and Apple's sync did the delivery. The full specification is in [`bridge/PROTOCOL.md`](../bridge/PROTOCOL.md); the Python side is [`bridge/mira_bridge.py`](../bridge/mira_bridge.py).

- **Layout:** a heartbeat file at the root; per user, a `commands/` folder the phone writes and the agent consumes, one JSON file per item (a request, a discussion thread, a daily feed) that only the agent writes, a manifest indexing the items, a command ledger and an archive.
- **Atomic writes:** every file is written to a temporary name and renamed into place, so a reader never sees a half-written file, even while sync is in progress.
- **Two-phase command delivery:** the agent records a command's ID in the ledger before deleting the command file. A crash after recording cannot cause the command to be processed twice; a crash before recording leaves the file in place for the next cycle.
- **Incremental sync:** the phone reads the manifest, compares timestamps with its local cache and fetches only the items that changed.
- **Placeholders:** iCloud may show a file as present but download it only on demand. Both sides force the download (`brctl download` on the Mac, `startDownloadingUbiquitousItem` on the phone) and retry, instead of treating the file as missing or empty.
- **Liveness:** the agent rewrites the heartbeat about every 30 seconds, so the phone can tell whether the agent is running.

Trade-offs: zero infrastructure and zero attack surface beyond the user's own cloud account, at the cost of sync latency that Apple does not guarantee.

## Stage 2: a local HTTPS API

When latency started to matter, the agent exposed an HTTPS API on the local network.

- Discovery through mDNS (Bonjour).
- A self-signed certificate whose SHA-256 fingerprint is pinned in the phone app, plus a local token.
- Task endpoints with client-supplied idempotency IDs for creates and replies, so a retried request from a flaky connection never creates a duplicate.
- The canonical state moved into a database behind the API. The iCloud folder was demoted to a disaster-recovery import path that the normal dispatch loop never reads.

## Stage 3: an authenticated bridge on the cloud host

When production moved to AWS, the bridge moved with it.

- Events are written to a ledger on the host, and unauthenticated requests are rejected.
- The cutover was a one-shot, fixed operation: it imported the items from the previous transport, verified each original ID in the new ledger, kept the original files unchanged, and refuses to run a second time once its attempt directory exists.
- Rolling back the code keeps the newest ledger instead of restoring a backup, so no event accepted after the cutover can be lost.

## Stage 4 (designed): Access and Tunnel

The facade described in [deployment](deployment.md#facade-designed-not-deployed) adds a browser path to the web consoles: Cloudflare Access for login, an outbound-only Tunnel from the workbench, and JWT verification inside the application that fails closed. It is written as a reviewed configuration package and has not been applied.
