#!/usr/bin/env python3
"""Whether a change to a package gets in. Who wrote it, a person, a model or another tool, makes no difference.

    python src/admit.py PACKAGE CHANGED --items ITEMS --judge JUDGE --rules RULES --out OUT
                                        CHANGED is a copy of the package folder with the change made in it
    python src/admit.py PACKAGE --out OUT --settle         put the owner's answers through
    python src/admit.py PACKAGE --out OUT --undo CHANGE    take an adopted change back

What the change is held to is the owner's, and its author is given none of it: ITEMS (JSON), a list of
{"id", "input", and "world", a folder under --worlds, or "files", {path: text}}, items the author has not seen;
JUDGE, a script that gets [{"item", "artifact"}, ...] as JSON on its standard input and prints a list as long, null
for a right answer or a few words on what is wrong; it is not told which version answered. And RULES (YAML):

    agent: analyst           the agent that is asked, and the only one whose file the change may touch
    times: 2                 how often each version is asked each item
    budget: {money_usd: 0.25}                what one answer may spend
    money_usd: 5             what one call of this command may spend (--most: less than that)
    gain: 0                  points in 100 that the lower end of the middle 95 in 100 of the gain must be above
    spoilt: 25               of 100 items that were right every time, how many may be wrong every time with the change
    never: [q1]              items that may not go wrong once
    cost: 2.5                how many times what they cost before all answers together may cost with the change

In this order, and only the last asks anyone:

    fence    what only a human changes is not in it (sate/tree.py); this costs nothing. An oracle or a case that CHANGED
             does not have is taken to be as it was
    trial    the package without the change and with it, each item TIMES times, each from an empty state
    verdict  `passed`, `refused` (it breaks a rule), or `not shown` (the gain could be luck: more items may tell)
    cases    the package's own regression cases: none may be lost, each tried again once if it fails
    ask      the owner, with the counts, every item it spoilt, and the diff. An approval is for this change, digest by
             digest, on the package it was tried on; anything else that lies there by then is not written

The answers are kept in OUT, which belongs to one set of items and what they are worked on, one judge and one set of
rules: the same change on the same package is not tried again until it passes, and the rules do not move once an answer
is there. An answer the model's service never gave is asked for again and is no wrong answer; one the package cannot
read, or a tool of its that runs out of time, is. What it does not do: say that the items are like the work to come, or
stop someone who tries many changes on the same items, or one change over and over with a comment added. It says how
many were tried there before (`tried_here`).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_agentic_system                                  # noqa: E402
import package as packages                                   # noqa: E402
from hurm import candidate, sandbox                          # noqa: E402
from hurm.runtime import unpriced                            # noqa: E402
from records import NoService, PackageError, Proposal, Stop, write_atomic  # noqa: E402
from sate import improve, tree                               # noqa: E402

NUMBER = (int, float)
RULES = {"agent": str, "times": int, "budget": dict, "money_usd": NUMBER, "gain": NUMBER, "spoilt": NUMBER, "never": list, "cost": NUMBER}
DRAWS, LEAST_PIECES = 10_000, 5
ASKED_AGAIN = 3                 # tries at an answer the model's service did not give
JUDGE_TIMEOUT_S = 3600
SAY_IT_AGAIN = "what was answered is kept, and the next call goes on from there"


def interval(rows: list, by: str = "in", seed: str = "admit") -> list:
    """The middle 95 in 100 of the gain, in points of 100, over DRAWS draws of whole pieces: rows that share BY."""
    pieces = {}
    for row in rows:
        piece = pieces.setdefault(row[by], [0, 0])
        piece[0] += row["is"] - row["was"]
        piece[1] += row.get("of", 1)
    pieces, rng, gains = [pieces[k] for k in sorted(pieces)], random.Random(seed), []
    for _ in range(DRAWS):
        drawn = rng.choices(pieces, k=len(pieces))
        gains.append(100 * sum(d[0] for d in drawn) / sum(d[1] for d in drawn))
    gains.sort()
    return [gains[int(DRAWS * .025)], gains[int(DRAWS * .975) - 1]]


def verdict(rows: list, rules: dict) -> dict:
    """What the counts say under RULES. ROWS: {"id", "in", "of", "was", "is", "was_usd", "is_usd"}, right answers of so many."""
    of, was, now, was_usd, is_usd = (sum(r[k] for r in rows) for k in ("of", "was", "is", "was_usd", "is_usd"))
    low, high = interval(rows)
    enough = len({r["in"] for r in rows}) >= LEAST_PIECES
    held = [r for r in rows if r["was"] == r["of"]]
    spoilt = [r["id"] for r in held if r["is"] == 0]
    broken = [f"wrong on {r['id']}, which may not go wrong" for r in rows if r["id"] in rules["never"] and r["is"] < r["of"]]
    if 100 * len(spoilt) > rules["spoilt"] * len(held):
        broken.append(f"{len(spoilt)} of the {len(held)} items that were right every time are wrong every time; {rules['spoilt']:g} in 100 may be")
    if is_usd > rules["cost"] * was_usd:
        broken.append(f"its answers cost {is_usd:.4f} USD where they cost {was_usd:.4f}; {rules['cost']:g} times that is the most")
    if enough and high <= rules["gain"]:
        broken.append(f"it is not better: the middle 95 in 100 of the gain ends at {high:.1f} points in 100")
    sure = enough and low > rules["gain"]
    return {"verdict": "refused" if broken else "passed" if sure else "not shown",
            "why": broken or ([] if sure else [f"the gain could be luck: its middle 95 in 100 begins at {low:.1f}" if enough else "too few items to say anything"]),
            "right": {"of": of, "was": was, "is": now}, "gain_in_points": round(100 * (now - was) / of, 1),
            "middle_95_of_the_gain": [round(low, 1), round(high, 1)], "right_every_time_before": len(held), "spoilt": spoilt,
            "mended": [r["id"] for r in rows if r["is"] == r["of"] and r["was"] == 0],
            "times_the_cost": round(is_usd / was_usd, 2) if was_usd else None}


class Trial:
    """One set of items, one judge, one set of rules, and the folder that is theirs."""

    def __init__(self, package, items, judge, rules, out, worlds=None, jobs: int = 6, replies=None, most: float | None = None):
        self.package, self.out, self.judge, self.jobs = Path(package).resolve(), Path(out).resolve(), Path(judge).resolve(), jobs
        self.worlds = Path(worlds or Path(items).parent).resolve()
        read = [Path(p).read_bytes() for p in (items, judge, rules)]
        self.items, self.rules = json.loads(read[0]), {"never": [], **(yaml.safe_load(read[2]) or {})}
        wrong = sorted(k for k in RULES.keys() | self.rules.keys() if k not in RULES or not isinstance(self.rules.get(k), RULES[k]))
        if wrong or self.rules["times"] < 1 or not self.items or len({i["id"] for i in self.items}) < len(self.items):
            raise PackageError(f"the rules or the items are not as they should be: {', '.join(wrong) or 'times, no item, or an id given twice'}")
        if strange := set(self.rules["never"]) - {i["id"] for i in self.items}:
            raise PackageError(f"the rules name items that are not there: {', '.join(sorted(strange))}")
        self.replies = yaml.safe_load(Path(replies).read_text()) if replies else None
        self.most = min(self.rules["money_usd"], self.rules["money_usd"] if most is None else most)
        used = sorted({i["world"] for i in self.items if i.get("world")})
        self.held_to = {**dict(zip(("items", "judge", "rules"), map(tree.digest, read))),
                        "worlds": tree.of({w: tree.of(tree.files(self.worlds / w)) for w in used}),
                        "recorded": tree.digest(Path(replies).read_bytes()) if replies else None}     # recorded replies are no model's: they have a folder of their own
        self.out.mkdir(parents=True, exist_ok=True)
        if not (kept := self.out / "held_to.json").exists():
            write_atomic(kept, json.dumps(self.held_to, indent=1))
        if json.loads(kept.read_text()) != self.held_to:
            raise PackageError(f"{self.out} belongs to other items, another judge or other rules: a new trial takes a new folder")
        self.system = build_agentic_system.build(self.package, self.out / "state", recorded=self.replies)
        self.hide = tuple(Path(p).resolve() for p in (items, judge, rules, out))     # from every command of the package that is tried
        _hide(self.system, self.hide)
        self.spent, self.guard = 0.0, threading.Lock()

    # -- one version of the package, asked every item

    def answers(self, folder: Path) -> list:
        """Every item TIMES times, by the package at FOLDER. An answer that is there is not asked for again."""
        version, passes = _version(folder), range(1, self.rules["times"] + 1)
        kept = self.out / "answers" / version[:16]
        todo = [(n, item, kept / str(n) / f"{item['id']}.json") for n in passes for item in self.items]
        for n in passes:
            (kept / str(n)).mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(self.jobs) as pool:
            runs = [pool.submit(self._one, folder, version, item, path) for _, item, path in todo if not path.exists()]
            try:
                [run.result() for run in runs]
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise
        return [{"item": item, "pass": n, **json.loads(path.read_text())} for n, item, path in todo]

    @contextlib.contextmanager
    def _paid(self, who: str, may: float, cost):
        """Around whatever spends: what it MAY spend is in `ledger.jsonl` before it starts, what it did spend once it ended, however
        it ended. COST says what is known of that, and whether every call to the model told its price: if one did not, or if the
        try was broken off, it is all that it might have been, or what is known where that is more. A process that is killed in
        between leaves the first line alone, and `spent` counts that whole too."""
        one = {"try": uuid.uuid4().hex[:12], "who": who}
        with self.guard:
            if self.spent + may > self.most:
                raise Stop(f"{who} may spend {may:g} USD, and could take this call past {self.most:g}; {SAY_IT_AGAIN}")
            self._write({**one, "may": may})
            self.spent += may                                    # held until what it did cost is known
        whole = False
        try:
            yield
            whole = True
        finally:
            with self.guard:
                known, priced = cost()
                priced = priced and whole                        # broken off: a call may have been under way
                usd = known if priced else max(known, may)
                self._write({**one, "usd": usd, **({} if priced else {"unpriced": True})})
                self.spent += usd - may

    def _write(self, line: dict):
        with (self.out / "ledger.jsonl").open("a") as ledger:
            ledger.write(json.dumps(line) + "\n")
            ledger.flush()
            os.fsync(ledger.fileno())

    def _one(self, folder: Path, version: str, item: dict, path: Path):
        most = self.rules["budget"].get("money_usd", self.rules["money_usd"])
        for _ in range(ASKED_AGAIN):
            asked = []                                           # the system that answers: its own ledger says what was spent, also when it broke
            cost = lambda: _spent_by(asked)                      # noqa: E731, B023
            with self._paid(f"{version[:16]}/{path.parent.name}/{item['id']}", most, cost):
                out = self._ask(folder, item, asked)
            if _version(folder) != version:                      # an answer of nobody knows what is not kept
                raise PackageError(f"{folder}: the package was changed while it was asked {item['id']}; nothing is said of it")
            if out["probe"]["error_class"] != NoService.error_class:
                write_atomic(path, json.dumps({"status": out["status"], "artifact": out["artifact"] if out["status"] == "accepted" else None,
                                               "usd": cost()[0], "detail": out["detail"][:400]}, ensure_ascii=False))
                return
        raise Stop(f"{item['id']}: the model's service gave no reply ({out['detail'][:200]}); {SAY_IT_AGAIN}")

    def _ask(self, folder: Path, item: dict, asked: list) -> dict:
        with tempfile.TemporaryDirectory(prefix="satec-admit-") as tmp:
            world = self.worlds / item["world"] if item.get("world") else Path(tmp) / "world"
            if item.get("world") and (item.get("files") or candidate.write_scopes(self.system)):     # what one answer writes, the next does not find
                world = shutil.copytree(world, Path(tmp) / "world")
            for name, text in (item.get("files") or {}).items():
                (world / name).parent.mkdir(parents=True, exist_ok=True)
                (world / name).write_text(text)
            unit = build_agentic_system.build(folder, Path(tmp) / "state", world=world, answers={}, trial=1,     # a copy: it improves nothing
                                              replies=self.replies and json.loads(json.dumps(self.replies[item["id"]])))
            _hide(unit, self.hide)
            asked.append(unit)
            return unit.run(item["input"], to=self.rules["agent"], budget=self.rules["budget"]).as_dict()

    def right(self, answers: list) -> list:
        """What the judge says of each answer: None, or what is wrong."""
        said, problem = self.system.hurm.runtime.launch(
            [sys.executable, str(self.judge)], self.judge.parent, JUDGE_TIMEOUT_S, None,
            stdin=json.dumps([{"item": a["item"], "artifact": a["artifact"]} for a in answers]))
        try:
            said = None if problem else json.loads(said)
        except ValueError as bad:
            said, problem = None, bad
        if not isinstance(said, list) or len(said) != len(answers) or tree.digest(self.judge.read_bytes()) != self.held_to["judge"]:
            raise PackageError(f"the judge did not say of each answer whether it is right: {problem or 'another number of them, or it was changed'}")
        return said

    # -- one change

    def admit(self, changed, by: str = "unnamed") -> dict:
        at = self.out / "changes" / tree.of({"package": tree.of(tree.files(self.package)), "changed": tree.of(tree.files(changed))})[:12]
        if (at / "verdict.json").exists():                       # said once: the same change does not get another chance
            return json.loads((at / "verdict.json").read_text())
        said = {"change": at.name, "by": by, "tried_here": len(list((self.out / "changes").glob("*/verdict.json"))), "held_to": self.held_to, **self._judge(changed, at)}
        if said["verdict"] == "passed":
            said |= self._put_to_the_owner(at, said, by)
        write_atomic(at / "verdict.json", json.dumps(said, ensure_ascii=False, indent=1))
        return said

    def _judge(self, changed, at: Path) -> dict:
        tree.materialize(self.system.hurm, at)
        shown = tree.world(at) / "tree" / tree.TARGET
        shutil.rmtree(shown)
        shutil.copytree(changed, shown, ignore=tree.SKIP, symlinks=True)
        try:
            files = tree.changes(at)
            stops = tree.fence(at, files, self.rules["agent"]) if files else ["nothing is changed"]
            loaded = None if stops else packages.load(tree.assemble(at, files) / "tree" / tree.TARGET)
        except tree.UNREAD as bad:
            stops = [f"it does not read as a package: {bad}"]
        if stops:
            return {"verdict": "refused", "why": stops, "tried": False}
        commands = (loaded["systems"] or any(t["kind"] in ("run", "script") for t in loaded["hurm"]["tooluse"]["tools"])
                    or any(a["sate"]["act"]["kind"] == "agent_run" for a in loaded["agents"]))
        if commands and sandbox.backend() == "none":
            raise Stop("nothing holds the commands of a package on this machine (hurm/sandbox.py), so its tools could read the items: nothing is tried")
        places = [at / place / "tree" / tree.TARGET for place in (".", "sealed")]
        versions = [_version(folder) for folder in places]
        both = [self.answers(folder) for folder in places]
        marks = [[mark is None for mark in self.right(answers)] for answers in both]
        rows = {i["id"]: {"id": i["id"], "in": i.get("in", i["id"]), "of": self.rules["times"], "was": 0, "is": 0, "was_usd": 0.0, "is_usd": 0.0,
                           "each": {"was": [], "is": []}} for i in self.items}
        for name, answers, ok in zip(("was", "is"), both, marks):
            for answer, good in zip(answers, ok):
                row = rows[answer["item"]["id"]]
                row[name], row[f"{name}_usd"] = row[name] + good, row[f"{name}_usd"] + answer["usd"]
                row["each"][name].append(good)
        said = {"tried": True, "files": sorted(files), **verdict(list(rows.values()), self.rules)}
        if said["verdict"] == "passed":
            lost = self._lost(places[1])
            said |= {"verdict": "refused", "why": [f"the package's own case {i} is lost" for i in lost]} if lost else {}
        if [_version(folder) for folder in places] != versions:  # what is put to the owner is what answered
            raise PackageError(f"{at}: the package or the change is not what it was when it was asked; nothing is said of it")
        return {**said, "items": list(rows.values())}

    def _lost(self, sealed: Path) -> list:
        """The package's cases that fail twice with the change, and do not without it."""
        runtime = self.system.hurm.runtime
        most = runtime.budget.base["money_usd"]["hard_cap"]          # of all the cases together

        def failing(cases: list, where: Path) -> list:
            failed = []
            for case in cases:
                before, unknown = runtime.budget.spent["money_usd"], runtime.unpriced
                cost = lambda: (runtime.budget.spent["money_usd"] - before, runtime.unpriced == unknown)      # noqa: E731, B023
                with self._paid(f"cases/{case['id']}", max(0.0, most - before), cost):
                    said, = runtime.run_cases([case], live=self.replies is None, package_dir=where)
                if said.get("error_class") == NoService.error_class:
                    raise Stop(f"the model's service gave no reply on {case['id']}, a case of the package's own; {SAY_IT_AGAIN}")
                failed += [] if said["passed"] else [case]
            return failed
        with runtime.budget.reset(None):
            lost = failing(failing(runtime.cases(), sealed), sealed)
            return [c["id"] for c in lost if c not in failing(failing(lost, self.package), self.package)]

    def _put_to_the_owner(self, at: Path, said: dict, by: str) -> dict:
        """The question, made as sate/improve.py makes that of a tree, so that its answer is put through by the same code."""
        made, hurm = at / "sealed", self.system.hurm
        text, made_from = tree.diff(self.package, made), json.loads((at / "manifest.json").read_text())["baseline"]
        proposal = Proposal(f"admit-{at.name}", by, tree.SOURCE, tree.TARGET, text, f"{said['gain_in_points']} points in 100 better on {len(said['items'])} items"
                            + (", on recorded replies: no model was asked" if self.replies else ""))
        shutil.copyfile(at / "manifest.json", made / "manifest.json")
        (made / "change.diff").write_text(text)
        (made / "proposal.json").write_text(json.dumps({"kind": "tree", "proposal": proposal.__dict__, "case": None, "error": None,
                                                        "files": said["files"], "baseline": made_from}, ensure_ascii=False, indent=1, default=str))
        digest, short = improve.sealed(made), {k: v for k, v in said.items() if k != "items"}
        decision = hurm.human.submit(
            "adopt_or_rollback", {"proposal": proposal.id, "by": by, "evidence": short, "candidate": str(made), "candidate_digest": digest,
                                  "change": {"source": proposal.source, "name": proposal.name, "text": text, "reason": proposal.reason}},
            f"A change to {self.system.name}, by {by}", f"{proposal.reason}\n\n```json\n{json.dumps(short, ensure_ascii=False, indent=1)}\n```\n",
            lambda package_dir: tree.write_into(package_dir, made, made_from=made_from["packages"]), wait=False)
        return {"candidate": str(made), "candidate_digest": digest, "question": decision.question, "asked": decision.how}


def _spent_by(units: list) -> tuple:
    """What these systems spent, the ones under them included, and whether every call of theirs told its price."""
    return sum(u.hurm.runtime.budget.spent["money_usd"] for u in units), not any(map(unpriced, units))


def spent(out) -> float:
    """What the trials in OUT cost, USD: what every try at an answer and at a case did spend, and what it may have spent where it never
    said. So a process that was killed makes this too much and never too little, but for this: a run ends with the model call that
    crosses its cap, and may be that much over it."""
    path, tries = Path(out) / "ledger.jsonl", {}
    for n, line in enumerate(path.read_text().splitlines() if path.exists() else ()):
        row = json.loads(line)
        tries[row.get("try", n)] = row.get("usd", row.get("may"))
    return sum(tries.values())


def _version(folder: Path) -> str:
    """What answers at FOLDER, a package in a tree: its files, and those of every package beside and under it there."""
    return tree.of(tree.files(folder.parent))


def _hide(unit, what: tuple):
    unit.hurm.runtime.states = (*unit.hurm.runtime.states, *what)
    for child in unit.children.values():
        _hide(child, what)


def settle(package, out) -> list:
    """Each change the owner has answered since, put through: an approval writes it into the package and reads it back."""
    system, done = build_agentic_system.build(package, Path(out) / "state"), []
    for path in sorted(Path(out).glob("changes/*/verdict.json")):
        said, settled = json.loads(path.read_text()), path.parent / "settled.json"
        decision = None if settled.exists() or not said.get("question") else system.hurm.human.answered(said["question"])
        if decision is None:
            continue
        merged = said["asked"] == "submitted"                    # a merged pull request has written it already
        came = improve.adopt_promoted(system.hurm, said, decision.by) if decision.choice == "approve" and not merged else {}
        record = {"change": said["change"], "answer": decision.choice, "by": decision.by, **came,
                  "adopted": decision.choice == "approve" and (merged or bool(came.get("readback")))}
        write_atomic(settled, json.dumps(record, ensure_ascii=False, indent=1, default=str))
        done.append(record)
    return done


def undo(package, out, change: str) -> list:
    """The package as it was before CHANGE was adopted, if it is still what the adoption left. Returns the files put back."""
    at = Path(out).resolve() / "changes" / change
    if not (at / "settled.json").exists() or not json.loads((at / "settled.json").read_text())["adopted"]:
        raise PackageError(f"{change}: no change that was adopted here")
    if tree.files(at / "tree") != json.loads((at / "manifest.json").read_text())["files"]:
        raise PackageError(f"{change}: what was kept of the package is not what was kept: nothing is written")
    put_back = tree.write_into(package, at, made_from=tree.of(tree.files(at / "sealed" / "tree" / tree.TARGET)))
    write_atomic(at / "settled.json", json.dumps({**json.loads((at / "settled.json").read_text()), "adopted": False, "undone": put_back}, indent=1))
    return put_back


def shown(said: dict) -> str:
    lines = [f"{said['verdict']}: change {said['change']}, by {said['by']}" + (" (recorded replies: no model was asked)" if said.get("held_to", said).get("recorded") else ""),     # an older verdict has it at the top
             *(f"  {why}" for why in said["why"])]
    if said["tried"]:
        right, (low, high) = said["right"], said["middle_95_of_the_gain"]
        lines += [f"  right      {right['was']} of {right['of']} answers before, {right['is']} with it: {said['gain_in_points']:+g} points in 100 (middle 95 in 100: {low:g} to {high:g})",
                  f"  mended     {len(said['mended'])} items wrong every time before and right every time now",
                  f"  spoilt     {len(said['spoilt'])} of the {said['right_every_time_before']} items right every time before, wrong every time now" + (f": {', '.join(said['spoilt'])}" if said["spoilt"] else ""),
                  f"  cost       {said['times_the_cost'] or 'not known: no'} times what the answers cost before"]
    if said.get("question"):
        lines.append(f"  asked      the owner: {said['question']}; then --settle")
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("package", type=Path)
    p.add_argument("changed", type=Path, nargs="?", help="a copy of the package folder with the change in it")
    for name in ("items", "judge", "rules", "worlds"):
        p.add_argument(f"--{name}", type=Path)
    p.add_argument("--out", type=Path, required=True, help="where the answers, the verdicts and the questions are kept")
    p.add_argument("--by", default="unnamed", help="who wrote the change")
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--most", type=float, help="USD this call may spend, where that is less than the rules say")
    p.add_argument("--replies", type=Path, help="recorded replies by the id of an item or a case (YAML): no model is called")
    p.add_argument("--settle", action="store_true")
    p.add_argument("--undo", metavar="CHANGE")
    a = p.parse_args(argv)
    try:
        if a.settle or a.undo:
            print(json.dumps(settle(a.package, a.out) if a.settle else undo(a.package, a.out, a.undo), ensure_ascii=False, indent=1, default=str))
            return 0
        if not (a.changed and a.items and a.judge and a.rules):
            p.error("a change is held to --items, --judge and --rules")
        said = Trial(a.package, a.items, a.judge, a.rules, a.out, a.worlds, a.jobs, a.replies, a.most).admit(a.changed, a.by)
        print(shown(said))
        return {"passed": 0, "refused": 1, "not shown": 2}[said["verdict"]]
    except Stop as stop:
        print(f"{type(stop).__name__}: {stop}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
