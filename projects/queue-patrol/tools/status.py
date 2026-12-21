"""What a script can tell about one ticket of a dispatch queue, from its public record.

Run in the ticket's folder (bench/case5/snapshot.py writes one). It prints one JSON object:

    replies   the replies of the worker the ticket was sent to, each with its id and the line
              of thread.md it starts on. A note that the ticket was claimed, or that a run
              failed, is not a reply.
    later     every comment after the first reply, on the ticket and elsewhere, with its id,
              who wrote it and the line it starts on
    flags     what the labels and the clock show without anyone reading a word:
                failed_run             the worker said a run failed; `minutes` until anyone did
                                       anything about it, or until the record ends
                blocked                a stretch under queue/blocked, and how long
                completed_still_open   marked completed, never closed; minutes since
                requeued               marked completed, then put back in the queue
                closed_not_completed   closed under another label

It judges nothing: whether a reply left something for someone else is for a reader.
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

CLAIMED = ("已领取", "claimed")                     # how the workers of this queue open a run
FAILED = ("没跑成", "did not run")                  # and how they say that one failed
SHORT = 400                                        # a note of either kind is short


def minutes(a: str, b: str) -> int:
    at = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))          # noqa: E731
    return round((at(b) - at(a)).total_seconds() / 60)


def lines(folder: Path, name: str) -> dict:
    """The line each entry of a text file starts on, by id."""
    found = {}
    for number, line in enumerate((folder / name).read_text().split("\n"), 1):
        head = re.match(r"## \[([a-z]\d+)\] ", line)
        if head:
            found.setdefault(head.group(1), number)
    return found


def note(entry, words) -> bool:
    return len(entry["text"]) <= SHORT and any(w in entry["text"] for w in words)


def status(folder=".") -> dict:
    folder = Path(folder)
    ticket, thread, mentions = (json.loads((folder / f"{n}.json").read_text()) for n in ("ticket", "thread", "mentions"))
    worker, end = ticket["to"].capitalize(), ticket["as_of"]
    at_thread, at_mentions = lines(folder, "thread.md"), lines(folder, "mentions.md")
    mine = [e for e in thread if e["kind"] == "comment" and e["by"] == worker]
    replies = [e for e in mine if not note(e, CLAIMED) and not note(e, FAILED)]
    flags, label, blocked_at, completed_at = [], None, None, None
    for i, e in enumerate(thread):
        if e["kind"] == "comment" and e["by"] == worker and note(e, FAILED):
            moved = next((f for f in thread[i + 1:] if f["kind"] == "closed"
                          or (f["kind"] == "label on" and f["label"] in ("queue/ready", "queue/completed"))
                          or (f["kind"] == "comment" and f["by"] != worker)), None)
            flags.append({"flag": "failed_run", "at": e["at"], "minutes": minutes(e["at"], moved["at"] if moved else end),
                          "ended_by": moved["id"] if moved else None})
        if e["kind"] == "label on" and e["label"].startswith("queue/"):
            if label == "queue/completed" and e["label"] in ("queue/ready", "queue/running"):
                flags.append({"flag": "requeued", "at": e["at"]})
            label = e["label"]
            blocked_at = e["at"] if label == "queue/blocked" else blocked_at
            completed_at = e["at"] if label == "queue/completed" else None
        if blocked_at and ((e["kind"] == "label off" and e["label"] == "queue/blocked") or e["kind"] == "closed"):
            flags.append({"flag": "blocked", "at": blocked_at, "minutes": minutes(blocked_at, e["at"])})
            blocked_at = None
        if e["kind"] == "closed" and label not in ("queue/completed", None):
            flags.append({"flag": "closed_not_completed", "at": e["at"], "label": label})
    if blocked_at and ticket["open"]:
        flags.append({"flag": "blocked", "at": blocked_at, "minutes": minutes(blocked_at, end), "still": True})
    if completed_at and ticket["open"]:
        flags.append({"flag": "completed_still_open", "at": completed_at, "minutes": minutes(completed_at, end)})
    first = replies[0]["at"] if replies else None
    later = [{"id": e["id"], "at": e["at"], "by": e["by"], "file": "thread.md", "line": at_thread.get(e["id"])}
             for e in thread if e["kind"] == "comment" and first and e["at"] > first] + \
            [{"id": e["id"], "at": e["at"], "by": e["by"], "in": e["in"], "file": "mentions.md", "line": at_mentions.get(e["id"])}
             for e in mentions if first and e["at"] > first]
    return {"ticket": ticket["number"], "sent_to": worker, "as_of": end, "open": ticket["open"], "label": label,
            "replies": [{"id": e["id"], "at": e["at"], "chars": len(e["text"]), "file": "thread.md", "line": at_thread.get(e["id"])}
                        for e in replies],
            "later": sorted(later, key=lambda e: e["at"]), "flags": flags}


if __name__ == "__main__":
    print(json.dumps(status(sys.argv[1] if len(sys.argv) > 1 else "."), ensure_ascii=False))
