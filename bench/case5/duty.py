#!/usr/bin/env python3
"""The reader on duty: which tickets are due to be read, and the words of the day's report.

    python bench/case5/duty.py due SNAP --read FILE             the tickets the reader has to read today
    python bench/case5/duty.py report SNAP RUN [RUN] --book FILE --read FILE --day DATE
                                                                enter what is new in the book and print the day's report
    python bench/case5/duty.py ticks TEXT --book FILE           what the owner ticked in a report; written to FILE

SNAP is what `snapshot.py build` wrote, built `--without` the patrol's own tickets; RUN is a folder
of answers as `patrol.py` writes them. No command here calls a model, posts anything or decides
whether the reader is right: the owner does that, with one box out of three for each ticket.

The report goes by ticket and not by thing. Two runs of the same reader cut what a reply leaves into
different things more often than not (steady.py), and agree far more often on whether anything on
the ticket still waits. What the clock can tell without a reader is not here: tools/queue_watch.py
on main says it every hour.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUIET = 360                                            # minutes: in the record up to the lock, 19 of 20 replies
                                                       # that anyone answered were answered within six hours
MOST = 10                                              # tickets in one day's report
BOXES = {"missed": "确实漏了，要做", "known": "属实，但已经知道、在做或不做", "wrong": "不属实"}


def _status():
    spec = importlib.util.spec_from_file_location("patrol_status", HERE.parents[1] / "projects/queue-patrol/tools/status.py")
    module = importlib.util.module_from_spec(spec)
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True       # a .pyc in the package is a file no tool names
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


STATUS = _status()


def tickets(snap: Path) -> list:
    return sorted(int(d.name) for d in snap.iterdir() if d.name.isdigit())


def mark(folder: Path) -> str:
    """The digest of what was said on and about a ticket. The hour it is read at and the labels are not in it."""
    said = [[e["id"], e["text"]] for name in ("thread", "mentions")
            for e in json.loads((folder / f"{name}.json").read_text()) if e["kind"] == "comment"]
    return hashlib.sha256(json.dumps(said, ensure_ascii=False).encode()).hexdigest()


def due(snap: Path, read: dict) -> list:
    """Tickets with a reply where something was said since they were last read, and nothing in the last six hours."""
    out = []
    for n in tickets(snap):
        said = STATUS.status(snap / str(n))
        if not said["replies"] or read.get(str(n)) == mark(snap / str(n)):
            continue
        last = max([r["at"] for r in said["replies"]] + [e["at"] for e in said["later"]])
        if STATUS.minutes(last, said["as_of"]) >= QUIET:
            out.append(n)
    return out


def take_in(book: list, snap: Path, runs: list) -> list:
    """The book with every ticket the runs of today call open. A ticket is entered once for one state of its
    record: said again only after something was said on it. RUNS are folders of answers, one for each time the
    reader read: with more than one, a ticket is entered when any of them calls it open, and `open_in` says how
    many did. What does not fit in today's report waits here, not in anybody's memory."""
    out = []
    for n in tickets(snap):
        rows = [row for row in (load(run / f"{n}.json", {}) for run in runs) if row.get("status") == "accepted"]
        left = [[{k: t[k] for k in ("from", "quote", "what")} for t in row["artifact"]["left"] if not t["taken"]] for row in rows]
        said = mark(snap / str(n))
        if any(left) and not any((e["ticket"], e["mark"]) == (n, said) for e in book):
            out.append({"id": None, "day": None, "owner": None, "ticket": n, "mark": said, "read": len(rows),
                        "open_in": sum(map(bool, left)), "left": max(left, key=len)})
    return book + out


def list_today(book: list, day: str) -> list:
    """Give the tickets that waited longest an id and today's date, at most MOST of them. A second
    call on the same day lists nothing more."""
    out = [e for e in book if e["day"] == day]
    if not out:
        for e in [e for e in book if e["day"] is None][:MOST]:
            out.append(e)
            e.update(day=day, id=f"{day}-{len(out)}")
    return out


def report(day: str, today: list, waiting: int, read: int, no_answer: list, usd: float, titles: dict) -> str:
    """The day's report, on a day with nothing to say too: a day that is missing is a reader that did not run."""
    lines = ["<!-- queue-patrol -->", f"[巡检] {day}", "",
             f"读了 {read} 张单，今天列 {len(today)} 张" + (f"，另有 {waiting} 张排在后面" if waiting else "") +
             (f"，{len(no_answer)} 张没读出结果，明天再读（{'、'.join(map(str, no_answer))}）" if no_answer else "") +
             f"，花费 {usd:.2f} 美元。"]
    if today:
        lines += ["", "下面每张单的回帖里，巡检看到有事留下、记录里没人接。每张单勾一个框，没勾的算还没看。"]
    for e in today:
        lines += ["", f"### {e['id']}　单 {e['ticket']}：{titles.get(e['ticket'], '')}", ""]
        if e["open_in"] < e["read"]:
            lines += [f"读了 {e['read']} 遍，{e['open_in']} 遍这样说。", ""]
        for t in e["left"]:
            quote = re.sub(r"\s+", " ", t["quote"]).strip()
            lines += [f"- {t['what']}", f"  > {quote}"]
        lines += ["", *[f"- [ ] {says} <!-- {e['id']} {word} -->" for word, says in BOXES.items()]]
    return "\n".join(lines) + "\n"


def ticks(text: str) -> dict:
    """What the owner ticked, by the entry's id. No box or more than one: no answer yet."""
    said = {}
    for box, name, word in re.findall(rf"^- \[([ xX])\] .+? <!-- (\S+) ({'|'.join(BOXES)}) -->\s*$", text, re.MULTILINE):
        if box != " ":
            said.setdefault(name, []).append(word)
    return {name: words[0] for name, words in said.items() if len(words) == 1}


def load(path: Path, empty):
    return json.loads(path.read_text()) if path.exists() else empty


def keep(path: Path, what):
    path.write_text(json.dumps(what, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("do", choices=("due", "report", "ticks"))
    parser.add_argument("first", type=Path)
    parser.add_argument("runs", type=Path, nargs="*")
    parser.add_argument("--read", type=Path, help="what each ticket's record was when it was last read")
    parser.add_argument("--book", type=Path, help="every ticket found open so far, with what the owner said of it")
    parser.add_argument("--day")
    args = parser.parse_args()
    if args.do == "due":
        print(" ".join(map(str, due(args.first, load(args.read, {})))))
    elif args.do == "report":
        book, read = take_in(load(args.book, []), args.first, args.runs), load(args.read, {})
        today = list_today(book, args.day)
        rows = [json.loads(p.read_text()) for run in args.runs for p in run.glob("*.json")]
        titles = {n: json.loads((args.first / str(n) / "ticket.json").read_text())["title"] for n in tickets(args.first)}
        done = {r["ticket"] for r in rows if r["status"] == "accepted"}
        text = report(args.day, today, sum(e["day"] is None for e in book), len({r["ticket"] for r in rows}),
                      sorted({r["ticket"] for r in rows} - done), sum(r["usd"] for r in rows), titles)
        keep(args.book, book)                          # the book first: a report that is not posted can be printed again
        keep(args.read, {**read, **{str(n): mark(args.first / str(n)) for n in done}})
        print(text, end="")
    else:
        book, said = load(args.book, []), ticks(args.first.read_text())
        for e in book:
            e["owner"] = said.get(e["id"], e["owner"])
        keep(args.book, book)
        print(f"{len(said)} answered, {sum(e['owner'] is None for e in book)} waiting")
