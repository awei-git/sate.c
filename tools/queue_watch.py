#!/usr/bin/env python3
"""One round of the watch over this repository's dispatch queue. No model is called.

    python tools/queue_watch.py --repo OWNER/NAME [--dry-run]

A ticket of the queue is an open issue with an `agent/<name>` label, and a `queue/...` label says
where it stands (only someone with rights on the repository can put either on). A ticket that stays
in one place longer than LIMITS allows is waiting for somebody who may not know it. The round says
so in a comment that names the owner, on one standing ticket the workflow opened for itself, and
keeps in the body of that ticket what is waiting now and when the last whole round ended.

Nothing is kept anywhere else. What was already said is read back from the comments of the
standing ticket: a round that is run twice says nothing twice, and a thing counts as said only
when its comment is there. The body is written last, with the time at which everything had been read. If the
standing ticket was closed it is opened again; to end the watch, turn its workflow off.
.github/workflows/queue-watch.yml is scheduled every hour.

The watch changes no ticket but its own. It does not see a wait that began and ended between two
rounds, and it cannot tell that it has stopped: whoever reads the time on the standing ticket can.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from urllib.parse import quote

TITLE = "派单队列值班"
BOT = "github-actions[bot]"
# Minutes a ticket may stay in one place. Replayed over the ten days before this was written (186 tickets,
# 387 stays), these say 3 stays under ready, 1 under running and 29 under blocked, 16 of them begun on one day.
LIMITS = {"queue/ready": 60, "queue/running": 60, "queue/blocked": 30}
SAYS = {"queue/ready": "没人领", "queue/running": "领了没有回帖", "queue/blocked": "停着没人处理"}
STOPPED = 180                                          # minutes between two whole rounds that are a gap to be told
HEAD = re.compile(r"<!-- queue-watch last=(\S+) rounds=(\d+) -->")
SAID = re.compile(r"<!-- (?:waits|gap) (\S+) -->")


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
    """The place ISSUE has been in for too long, or None. The timeline alone says which labels are on: it is
    read after the list of issues, and may know better. Of several that are on, the one put on last counts.
    `key` is the same from round to round for one stay in one place, and another for the next stay."""
    on = {}
    for e in sorted((e for e in timeline if e.get("event") in ("labeled", "unlabeled")),
                    key=lambda e: (e["created_at"], e["id"])):
        on.pop(e["label"]["name"], None)
        if e["event"] == "labeled" and e["label"]["name"] in LIMITS:
            on[e["label"]["name"]] = e
    here = list(on.values())
    if not here:
        return None
    label, waited = here[-1]["label"]["name"], minutes(here[-1]["created_at"], now)
    if waited < LIMITS[label]:
        return None
    return {"key": f"{issue['number']}:{here[-1]['id']}", "number": issue["number"], "label": label,
            "since": here[-1]["created_at"], "minutes": waited}


def long(m: int) -> str:
    return f"{m} 分钟" if m < 180 else f"{m // 60} 小时" if m < 2880 else f"{m // 1440} 天"


def line(w: dict) -> str:
    return f"- #{w['number']} {SAYS[w['label']]}（`{w['label']}`），已 {long(w['minutes'])}，从 {w['since']} 起"


def body(now: str, rounds: int, waiting: list) -> str:
    return "\n".join([
        f"<!-- queue-watch last={now} rounds={rounds} -->",
        "## 现在等着人的单", "", *([line(w) for w in waiting] or ["没有。"]), "",
        f"最近一轮跑完：**{now}**（第 {rounds} 轮）。计划每小时一轮。这个时间旧于 {STOPPED // 60} 小时，说明这段时间没有一轮跑完。", "",
        f"规则：{'，'.join(f'`{k}` 满 {v} 分钟' for k, v in LIMITS.items())}。每次停留只提醒一次。"
        "这张单由 `tools/queue_watch.py` 维护，它不改别的单，也不读回帖写了什么。"]) + "\n"


def one_round(api, repo: str, clock) -> dict:
    """CLOCK gives the time: once when the round begins, for what waits; once when everything is read,
    for the time that is kept and the gap since the one kept before."""
    owner, began = repo.split("/")[0], clock()
    issues = [i for i in api("GET", f"repos/{repo}/issues?state=open&per_page=100") if "pull_request" not in i]
    waiting = []
    for issue in sorted(issues, key=lambda i: i["number"]):
        names = {l["name"] for l in issue["labels"]}
        if any(n.startswith("agent/") for n in names) and names & set(LIMITS):
            found = waits(issue, api("GET", f"repos/{repo}/issues/{issue['number']}/timeline?per_page=100"), began)
            waiting += [found] if found else []
    ours = lambda row: row["user"]["login"] == BOT                           # noqa: E731  anyone can open an issue or comment
    standing = next((i for i in api("GET", f"repos/{repo}/issues?state=all&creator={quote(BOT)}&per_page=100")
                     if i["title"] == TITLE and ours(i)), None)
    if standing is None:
        standing = api("POST", f"repos/{repo}/issues", title=TITLE, body="第一轮还没有跑完。", assignees=[owner])
    n = standing["number"]
    said = {key for c in api("GET", f"repos/{repo}/issues/{n}/comments?per_page=100") if ours(c) for key in SAID.findall(c["body"])}
    head = HEAD.search(standing["body"] or "")
    last, rounds = (head.group(1), int(head.group(2))) if head else (None, 0)
    new = [w for w in waiting if w["key"] not in said]
    ended = clock()
    gap = minutes(last, ended) if last else 0
    words = []
    if gap >= STOPPED and last not in said:
        words += ["", f"{last} 之后 {long(gap)}没有一轮跑完，现在恢复了。 <!-- gap {last} -->"]
    if new:
        words += ["", f"{len(new)} 张单等着人：", "", *[f"{line(w)} <!-- waits {w['key']} -->" for w in new]]
    if words:
        api("POST", f"repos/{repo}/issues/{n}/comments", body="\n".join([f"@{owner}", *words]) + "\n")
    api("PATCH", f"repos/{repo}/issues/{n}", body=body(ended, rounds + 1, waiting), state="open")
    return {"at": ended, "round": rounds + 1, "ticket": n, "waiting": len(waiting), "new": len(new), "gap": gap}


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
    print(json.dumps(one_round(dry if args.dry_run else gh, args.repo,
                               lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))))
