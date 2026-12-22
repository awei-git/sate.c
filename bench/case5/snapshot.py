#!/usr/bin/env python3
"""Turn the public record of a dispatch queue into one folder per ticket.

    python bench/case5/snapshot.py fetch RAW                   read the queue's public record into RAW (uses `gh`, reads only)
    python bench/case5/snapshot.py build RAW OUT [--as-of T] [--without N ...]
                                                               write OUT/<number>/ for every ticket, as the record stood at T
    python bench/case5/snapshot.py lock RAW FILE --as-of T     write the digest of every ticket's folder at T to FILE
    python bench/case5/snapshot.py check RAW FILE              build again from RAW and say which folders differ from FILE

A ticket is an issue that carries an `agent/<name>` label. Its folder holds what anyone could
read on the repository at T and nothing else:

    ticket.json     number, title, who it was sent to, the brief, whether it is open, its labels at T
    thread.json     what happened on the ticket, in order: labels put on and taken off, comments,
                    closing. Every entry has an id that stays the same from one snapshot to the next.
    mentions.json   comments and descriptions elsewhere on the repository that name the ticket's number
    ticket.md, thread.md, mentions.md
                    the same three, as text to read: every entry opens with a line `## [<id>] ...`

Everyone on this queue posts through one account, so who wrote a comment is read from the tag
the comment opens with ([Codex], [Gemini], [Claude], [Muse]); a comment with no tag is the owner's.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

REPO = "awei-git/sate.c"
TAG = re.compile(r"^\s*(?:<!--.*?-->\s*)*\**\[(Codex|Gemini|Claude|Muse)(?: poller)?\]", re.IGNORECASE | re.DOTALL)
RECEIPT = re.compile(r"<!--\s*claude-receipt\s*-->")


def pages(text: str) -> list:
    """`gh api --paginate` prints one JSON array per page, one after the other."""
    out, at, read = [], 0, json.JSONDecoder()
    while at < len(text):
        if text[at].isspace():
            at += 1
            continue
        page, at = read.raw_decode(text, at)
        out += page
    return out


def gh(path: str) -> list:
    done = subprocess.run(["gh", "api", "--paginate", path], capture_output=True, text=True, check=True)
    return pages(done.stdout)


def fetch(raw: Path, repo: str = REPO):
    """The whole record. A ticket's timeline is read again only when the ticket changed since RAW was last written."""
    raw.mkdir(parents=True, exist_ok=True)
    kept = raw / "issues.json"
    before = {i["number"]: i["updated_at"] for i in json.loads(kept.read_text())} if kept.exists() else {}
    issues = gh(f"repos/{repo}/issues?state=all&per_page=100")
    (raw / "comments.json").write_text(json.dumps(gh(f"repos/{repo}/issues/comments?per_page=100"), ensure_ascii=False))
    (raw / "timelines").mkdir(exist_ok=True)
    for issue in issues:
        if "pull_request" not in issue and sent_to(issue["labels"]):
            n, line = issue["number"], raw / "timelines" / f"{issue['number']}.json"
            if not line.exists() or before.get(n) != issue["updated_at"]:
                line.write_text(json.dumps(gh(f"repos/{repo}/issues/{n}/timeline?per_page=100"), ensure_ascii=False))
    kept.write_text(json.dumps(issues, ensure_ascii=False))          # last: a fetch cut short is done again


def sent_to(labels) -> str | None:
    names = [l["name"] for l in labels]
    return next((n.split("/", 1)[1] for n in ("agent/codex", "agent/gemini") if n in names), None)


def by(body: str) -> str:
    found = TAG.match(body or "")
    return found.group(1).capitalize() if found else "owner"


def thread(timeline: list, as_of: str) -> list:
    out = []
    for e in timeline:
        at = e.get("created_at")
        if not at or at > as_of:
            continue
        if e["event"] in ("labeled", "unlabeled"):
            out.append({"id": f"e{e['id']}", "at": at, "kind": "label on" if e["event"] == "labeled" else "label off",
                        "label": e["label"]["name"]})
        elif e["event"] == "commented" and not RECEIPT.search(e.get("body") or ""):
            out.append({"id": f"c{e['id']}", "at": at, "kind": "comment", "by": by(e["body"]), "text": e["body"] or ""})
        elif e["event"] in ("closed", "reopened"):
            out.append({"id": f"e{e['id']}", "at": at, "kind": e["event"]})
        elif e["event"] == "renamed":
            out.append({"id": f"e{e['id']}", "at": at, "kind": "renamed", "from": e["rename"]["from"], "to": e["rename"]["to"]})
    return out


def render(ticket: dict, events: list, mentions: list) -> dict:
    """The files of one ticket's folder, by name."""
    def entry(e):
        head = f"## [{e['id']}] {e['at']} "
        if e["kind"] == "comment":
            where = f", in #{e['in']} \"{e['in_title']}\"" if "in" in e else ""
            return f"{head}{'description' if e['id'].startswith('b') else 'comment'} by {e['by']}{where}\n\n{e['text'].strip()}\n"
        if e["kind"] in ("label on", "label off"):
            return f"{head}{e['kind']}: {e['label']}\n"
        if e["kind"] == "renamed":
            return f"{head}renamed from \"{e['from']}\" to \"{e['to']}\"\n"
        return f"{head}{e['kind']}\n"
    dump = lambda o: json.dumps(o, ensure_ascii=False, indent=1) + "\n"                     # noqa: E731
    head = (f"# Ticket #{ticket['number']}: {ticket['title']}\n\nSent to: {ticket['to']}\nOpened: {ticket['created_at']}\n"
            f"The record as it stood at: {ticket['as_of']}\nOpen at that moment: {'yes' if ticket['open'] else 'no'}\n"
            f"Labels at that moment: {', '.join(ticket['labels']) or 'none'}\n\n## What was asked\n\n{ticket['brief'].strip()}\n")
    return {"ticket.json": dump(ticket), "thread.json": dump(events), "mentions.json": dump(mentions),
            "ticket.md": head,
            "thread.md": f"# What happened on ticket #{ticket['number']}, in order\n\n" + "\n".join(map(entry, events)),
            "mentions.md": f"# What was written elsewhere that names ticket #{ticket['number']}\n\n"
                           + ("\n".join(map(entry, mentions)) if mentions else "Nothing.\n")}


def names(number: int, text: str) -> bool:
    return re.search(rf"(?<![\w/])#{number}(?!\d)|/(?:issues|pull)/{number}(?!\d)", text or "") is not None


def build(raw: Path, out: Path, as_of: str | None = None, only=None, without=()):
    """WITHOUT names issues that are left out whole, their comments with them: what the patrol
    itself wrote would otherwise read as somebody taking the thing it names."""
    issues = [i for i in json.loads((raw / "issues.json").read_text()) if i["number"] not in without]
    comments = [c for c in json.loads((raw / "comments.json").read_text())
                if int(c["issue_url"].rsplit("/", 1)[1]) not in without]
    as_of = as_of or max(c["created_at"] for c in comments)          # the last thing anyone wrote
    title = {i["number"]: i["title"] for i in issues}
    made = []
    for issue in sorted(issues, key=lambda i: i["number"]):
        n, who = issue["number"], sent_to(issue["labels"])
        if "pull_request" in issue or not who or issue["created_at"] > as_of or (only and n not in only):
            continue
        events = thread(json.loads((raw / "timelines" / f"{n}.json").read_text()), as_of)
        labels = set()
        for e in events:
            if e["kind"] == "label on":
                labels.add(e["label"])
            elif e["kind"] == "label off":
                labels.discard(e["label"])
        is_open = not any(e["kind"] == "closed" for e in events) or \
            [e["kind"] for e in events if e["kind"] in ("closed", "reopened")][-1] == "reopened"
        mentions = []
        for other in issues:
            if other["number"] != n and issue["created_at"] <= other["created_at"] <= as_of and names(n, other["body"]):
                mentions.append({"id": f"b{other['number']}", "at": other["created_at"], "kind": "comment", "in": other["number"],
                                 "in_title": other["title"], "by": by(other["body"]), "text": other["body"]})
        for c in comments:
            where = int(c["issue_url"].rsplit("/", 1)[1])
            if where != n and issue["created_at"] <= c["created_at"] <= as_of and names(n, c["body"]) \
                    and not RECEIPT.search(c["body"] or ""):
                mentions.append({"id": f"c{c['id']}", "at": c["created_at"], "kind": "comment", "in": where,
                                 "in_title": title.get(where, ""), "by": by(c["body"]), "text": c["body"]})
        folder = out / str(n)
        folder.mkdir(parents=True, exist_ok=True)
        ticket = {"number": n, "title": issue["title"], "to": who, "created_at": issue["created_at"], "as_of": as_of,
                  "open": is_open, "labels": sorted(labels), "brief": issue["body"] or ""}
        for name, text in render(ticket, events, sorted(mentions, key=lambda m: m["at"])).items():
            (folder / name).write_text(text)
        made.append(n)
    return made


def digests(raw: Path, as_of: str) -> dict:
    """The digest of every ticket's folder as the record stood at AS_OF, by number."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        made = build(raw, Path(tmp), as_of)
        return {str(n): hashlib.sha256(b"".join((Path(tmp) / str(n) / name).read_bytes() for name in
                                                ("ticket.json", "thread.json", "mentions.json"))).hexdigest() for n in made}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("do", choices=("fetch", "build", "lock", "check"))
    parser.add_argument("raw", type=Path)
    parser.add_argument("out", type=Path, nargs="?")
    parser.add_argument("--as-of", help="an ISO time in UTC, as GitHub writes it; default: the last comment fetched")
    parser.add_argument("--only", type=int, nargs="*")
    parser.add_argument("--without", type=int, nargs="*", default=[], help="issues left out whole: the patrol's own")
    args = parser.parse_args()
    if args.do == "fetch":
        fetch(args.raw)
    elif args.do == "lock":
        args.out.write_text(json.dumps({"repository": REPO, "as_of": args.as_of, "tickets": digests(args.raw, args.as_of)}, indent=1) + "\n")
    elif args.do == "check":
        lock = json.loads(args.out.read_text())
        now = digests(args.raw, lock["as_of"])
        differ = sorted(int(n) for n in lock["tickets"] if now.get(n) != lock["tickets"][n])
        print(f"{len(lock['tickets']) - len(differ)} of {len(lock['tickets'])} tickets as locked" + (f"; differ: {differ}" if differ else ""))
        raise SystemExit(1 if differ else 0)
    else:
        print(len(build(args.raw, args.out, args.as_of, set(args.only or []) or None, set(args.without))), "tickets")
