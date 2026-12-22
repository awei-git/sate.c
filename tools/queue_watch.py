#!/usr/bin/env python3
"""One round of the watch over this repository's dispatch queue. No model is called.

    python tools/queue_watch.py --repo OWNER/NAME [--dry-run]

A ticket of the queue is an open issue with an `agent/<name>` label, and a `queue/...` label says
where it stands. A ticket that stays in one place longer than LIMITS allows is waiting for
somebody who may not know it. The round says so once, in a comment that names the owner, on one
standing ticket, and keeps in the body of that ticket what is waiting now and when the last
whole round ended.

Nothing is kept anywhere else. What was already said is read back from the comments of the
standing ticket, so a round that is run twice says nothing twice, and a thing counts as said
only when its comment is there. The body is written last: its time is that of a round that did
everything. .github/workflows/queue-watch.yml runs this every hour.

The watch changes no ticket but its own, and it cannot tell that it has stopped: whoever reads
the time on the standing ticket can.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone

TITLE = "派单队列值班"
BOT = "github-actions[bot]"
# Minutes a ticket may stay in one place. In the nine days before this was written (133 tickets) one
# waited 70 at most to be claimed and ran 17 at most, and 14 of 16 failed runs, which end under
# `queue/blocked`, were dealt with inside 30.
LIMITS = {"queue/ready": 120, "queue/running": 120, "queue/blocked": 30}
SAYS = {"queue/ready": "没人领", "queue/running": "领了没有回帖", "queue/blocked": "停着没人处理"}
STOPPED = 180                                          # minutes between two whole rounds: more is a gap to be told
HEAD = re.compile(r"<!-- queue-watch last=(\S+) rounds=(\d+) -->")
SAID = re.compile(r"<!-- waits (\S+) -->")


def gh(method: str, path: str, **fields):
    argv = ["gh", "api", "--method", method, path]
    if method == "GET":
        argv += ["--paginate", "--slurp"]
    done = subprocess.run(argv + (["--input", "-"] if fields else []), input=json.dumps(fields) if fields else None,
                          capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise SystemExit(f"gh {method} {path}: {done.stderr.strip()[:400]}")
    out = json.loads(done.stdout)
    return [row for page in out for row in page] if method == "GET" else out


def minutes(a: str, b: str) -> int:
    at = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))          # noqa: E731
    return int((at(b) - at(a)).total_seconds() // 60)


def waits(issue: dict, timeline: list, now: str) -> dict | None:
    """The place ISSUE has been in for too long, or None. `key` is the same from round to round for
    one stay in one place, and another for the next stay."""
    here = [l["name"] for l in issue["labels"] if l["name"] in LIMITS]
    put = [e for e in timeline if e.get("event") == "labeled" and e["label"]["name"] in here]
    if not put:
        return None
    last = put[-1]
    label, waited = last["label"]["name"], minutes(last["created_at"], now)
    if waited < LIMITS[label]:
        return None
    return {"key": f"{issue['number']}:{last['id']}", "number": issue["number"], "label": label,
            "since": last["created_at"], "minutes": waited}


def long(m: int) -> str:
    return f"{m} 分钟" if m < 180 else f"{m // 60} 小时" if m < 2880 else f"{m // 1440} 天"


def line(w: dict) -> str:
    return f"- #{w['number']} {SAYS[w['label']]}（`{w['label']}`），已 {long(w['minutes'])}，从 {w['since']} 起"


def body(now: str, rounds: int, waiting: list) -> str:
    return "\n".join([
        f"<!-- queue-watch last={now} rounds={rounds} -->",
        "## 现在等着人的单", "", *([line(w) for w in waiting] or ["没有。"]), "",
        f"最近一轮跑完：**{now}**（第 {rounds} 轮）。每小时一轮，这个时间超过 {STOPPED // 60} 小时没有变，就是值班停了。", "",
        f"规则：{'，'.join(f'`{k}` 满 {v} 分钟' for k, v in LIMITS.items())}。每次停留只提醒一次。"
        "这张单由 `tools/queue_watch.py` 维护，它不改别的单，也不读回帖写了什么。"]) + "\n"


def one_round(api, repo: str, now: str) -> dict:
    owner = repo.split("/")[0]
    issues = [i for i in api("GET", f"repos/{repo}/issues?state=open&per_page=100") if "pull_request" not in i]
    waiting = []
    for issue in sorted(issues, key=lambda i: i["number"]):
        names = {l["name"] for l in issue["labels"]}
        if any(n.startswith("agent/") for n in names) and names & set(LIMITS):
            found = waits(issue, api("GET", f"repos/{repo}/issues/{issue['number']}/timeline?per_page=100"), now)
            waiting += [found] if found else []
    ours = lambda row: row["user"]["login"] in (BOT, owner)                  # noqa: E731  anyone can open an issue or comment
    standing = next((i for i in issues if i["title"] == TITLE and ours(i)), None)
    if standing is None:
        standing = api("POST", f"repos/{repo}/issues", title=TITLE, body="第一轮还没有跑完。", assignees=[owner])
    n = standing["number"]
    said = {key for c in api("GET", f"repos/{repo}/issues/{n}/comments?per_page=100") if ours(c) for key in SAID.findall(c["body"])}
    head = HEAD.search(standing["body"] or "")
    last, rounds = (head.group(1), int(head.group(2))) if head else (None, 0)
    new = [w for w in waiting if w["key"] not in said]
    gap = minutes(last, now) if last else 0
    words = [f"@{owner}"] if new or gap > STOPPED else []
    if gap > STOPPED:
        words += ["", f"值班停过：{last} 之后 {long(gap)}没有跑完一轮，现在恢复了。"]
    if new:
        words += ["", f"{len(new)} 张单等着人：", "", *[f"{line(w)} <!-- waits {w['key']} -->" for w in new]]
    if words:
        api("POST", f"repos/{repo}/issues/{n}/comments", body="\n".join(words) + "\n")
    api("PATCH", f"repos/{repo}/issues/{n}", body=body(now, rounds + 1, waiting))
    return {"at": now, "round": rounds + 1, "ticket": n, "waiting": len(waiting), "new": len(new), "gap": gap}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--dry-run", action="store_true", help="read, and print what would be written")
    args = parser.parse_args()

    def dry(method, path, **fields):
        if method == "GET":
            return [] if "/issues/0/" in path else gh(method, path)      # 0: the ticket a dry run did not open
        print(f"would {method} {path}\n{fields.get('body', '')}")
        return {"number": 0, "body": "", **fields}
    print(json.dumps(one_round(dry if args.dry_run else gh, args.repo, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))))
