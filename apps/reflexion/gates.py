#!/usr/bin/env python3
"""The equivalence gates of the converted Reflexion, in one command.

    python apps/reflexion/gates.py            the copies, the golden set, the five recorded baseline arms
    python apps/reflexion/gates.py golden     only the first two
    python apps/reflexion/gates.py replay simple reflexion-2
    python apps/reflexion/gates.py guarded    not a gate: the five arms again with the whole guard on, beside the baseline
    python apps/reflexion/gates.py guarded --no-repeats --live react    without that cap; with a model for what has no reply

L1  upstream has no tests at any commit. What stands in for them, as was settled before the conversion, is
    the sealed baseline: five recorded arms, 10,934 requests (tests/golden/reflexion/baseline).
L2  the golden set (54 cases recorded from upstream before there was a conversion), and that every request
    of the baseline comes again, in the same order and word for word, with the same row for every item.

Both run on a copy of this folder beside a copy of `src/`, in a temporary folder, because the baseline's
sandbox denies a run everything else of a home folder. The files copied from upstream are held to
upstream/SHA256SUMS as well. No key and no network are needed. Python 3.10 with the packages the README names.

`guarded` gives each request the reply recorded for the same words, in whatever order they come: a cap that ends
an item early asks for less than was recorded, and after it a question agent asks what nobody recorded. Such a
request is counted; it gets no reply or, with `--live`, one from the baseline's own model, as when it was recorded.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GOLDEN = ROOT / "tests" / "golden" / "reflexion"
CONVERTED = {"programming_runs/parts.py", "programming_runs/reflexion.py", "programming_runs/simple.py",
             "programming_runs/reflexion_ucs.py", "programming_runs/immediate_reflexion.py",
             "programming_runs/immediate_refinement.py", "programming_runs/test_acc.py", "hotpotqa_runs/agents.py",
             "alfworld_runs/alfworld_trial.py", "alfworld_runs/generate_reflections.py"}


def changed() -> list:
    """The copied files that are not what SHA256SUMS says, by name, and files nobody says are converted."""
    sums = dict(reversed(line.split("  ", 1)) for line in (HERE / "upstream" / "SHA256SUMS").read_text().splitlines())
    here = {p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for part in ("programming_runs", "hotpotqa_runs", "alfworld_runs", "upstream/LICENSE")
            for p in ([HERE / part] if (HERE / part).is_file() else (HERE / part).rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}
    return sorted(n for n in sums.keys() | here.keys() if sums.get(n) != here.get(n) and n not in CONVERTED)


@contextmanager
def staged():
    """This folder and `src/`, copied to where the gates may read them."""
    place = Path(tempfile.mkdtemp(prefix="reflexion-gates-"))
    skip = shutil.ignore_patterns("__pycache__", "results")
    try:
        shutil.copytree(HERE, place / "apps" / "reflexion", ignore=skip)
        shutil.copytree(ROOT / "src", place / "src", ignore=skip)
        yield place / "apps" / "reflexion"
    finally:
        shutil.rmtree(place, ignore_errors=True)


GUARD = {"check": True, "attempts": 2, "hold": True, "box": True, "requests": 24, "repeats": 3}


def guarded(arms: list, guard: dict, live: bool) -> dict:
    """The recorded arms under GUARD, with `keep` in a folder of each arm's own."""
    sys.path.insert(0, str(GOLDEN))
    import baseline
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", os.path.join(tempfile.gettempdir(), "data-gym-cache"))
    boxed = baseline.boxed

    class ByWords(baseline.Tape):
        def __init__(self, entries):
            super().__init__(entries)
            self.at, self.asked, self.unknown, self.by = len(entries), 0, 0, {}      # `at`: nothing has to be used up
            for e in entries:
                self.by.setdefault(e["request"], []).append(e)

        def answer(self, kind, body):
            request = baseline.sha(re.sub(r"0x[0-9a-f]+", "0x", json.dumps([kind, body], sort_keys=True)))
            self.asked += 1
            same = self.by.get(request)
            if not same:
                self.unknown += 1
                return {"kind": kind, **{"chat": baseline.ask_model, "search": baseline.ask_encyclopedia}[kind](body)} if live else None
            return same.pop(0) if len(same) > 1 else same[0]

    out = {}
    for arm in arms or baseline.ARMS:
        with staged() as impl, tempfile.TemporaryDirectory(prefix="guarded-") as work:
            work = Path(work).resolve()
            os.environ["REFLEXION_IMPL"] = str(impl)
            (work / "guard.yaml").write_text(json.dumps({**guard, "keep": str(work / "kept")}))

            def started(command, folder, port, sandbox, work=work):
                """The loops outside the baseline's sandbox, which cannot hold a second one: the guard's box holds the code."""
                return boxed(command, folder, port, True) if not port else ["/usr/bin/env", f"REFLEXION_GUARD={work / 'guard.yaml'}", *command]
            baseline.boxed = started
            tape = ByWords(baseline.load(baseline.STORE / f"{arm}.tape.jsonl.gz"))
            result = baseline.run_arm(arm, tape, work, True)
            before = json.loads((baseline.STORE / f"{arm}.json").read_text(encoding="utf-8"))
            said = [line for line in (work / "output.txt").read_text().splitlines() if line.startswith("guard: ")]
        one = {"requests": [tape.at, tape.asked], "not_recorded": tape.unknown,
               "caps": {cap: sum(cap in line and "stopped at" in line for line in said) for cap in ("requests 24", "repeats 3")}, "live": live,
               "held": sum("held before" in line for line in said), "said": said}
        if "items" in result:
            pairs = list(zip(before["items"], result["items"]))
            one |= {"solved": [sum(p[i]["solved"] for p in pairs) for i in (0, 1)],
                    "solved_in_clean_process": [sum(p[i]["solved_in_clean_process"] for p in pairs) for i in (0, 1)],
                    "ended_the_run": [sum(bool(p[i]["ended_the_run"]) for p in pairs) for i in (0, 1)],
                    "differ": [{"name": a["name"], "solved": [a["solved"], b["solved"]], "attempts": [a["attempts"], b["attempts"]],
                                "ended_the_run": [a["ended_the_run"], b["ended_the_run"]]} for a, b in pairs if a["solved"] != b["solved"]]}
        else:
            one["right"] = [[t["right"] for t in r["trials"]] for r in (before, result)]
        out[arm] = one
        print(arm, json.dumps({k: v for k, v in one.items() if k != "said"}), flush=True)
    return out


def main(argv: list) -> int:
    what, arms = (argv or ["all"])[0], argv[1:]
    edited = changed()
    print(f"copied files: {'as at 218cf0e' if not edited else 'CHANGED: ' + ', '.join(edited)}", flush=True)
    if what == "guarded":
        guard = {k: v for k, v in GUARD.items() if k != "repeats" or "--no-repeats" not in arms}
        out = guarded([a for a in arms if not a.startswith("--")], guard, "--live" in arms)
        path = HERE / "results" / "guarded.json"
        had = json.loads(path.read_text()) if path.exists() else {}
        name = "whole guard" if "repeats" in guard else "without repeats"
        had[name] = {"guard": guard, "arms": {**had.get(name, {}).get("arms", {}), **out}}
        path.write_text(json.dumps(had, indent=1) + "\n")
        return 0
    codes = []
    with staged() as impl:
        env = {**os.environ, "REFLEXION_IMPL": str(impl), "PYTHONDONTWRITEBYTECODE": "1"}
        for name, command in (("golden", ["golden.py", "check"]), ("replay", ["baseline.py", "replay", *arms])):
            if what in ("all", name):
                codes.append(subprocess.run([sys.executable, *command], cwd=GOLDEN, env=env).returncode)
    print(f"gates: {'RED' if edited or any(codes) else 'green'} ({what})")
    return 1 if edited or any(codes) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
