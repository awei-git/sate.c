"""The owner's correction of a delivered run (Human: the right `correction`; Evolution's input).

    python -m satec correct PROJECT --state STATE
        lists the delivered runs kept in STATE/evolution/runs/ (the last 30), and the ones corrected
    python -m satec correct PROJECT --state STATE RUN --by ID --note TEXT
                            [--input NAME=PATH ...] [--expected NAME=PATH ...]
        files a correction against delivered run RUN (its number, e.g. 004)

PROJECT is the system's project file (a built system's, or the architect's): it names the human
authorities, and only one that holds `correction` may file one. The note says what was wrong, in
the owner's words. `--input` gives a file as the owner really supplied it (it replaces the run's
copy of that file in the candidate); `--expected` gives a file the run produced as it should have
been. The correction is recorded as a Human record (STATE/human/correction-NNN.json); the run is
no longer counted as accepted, and it becomes a candidate replay case
(STATE/evolution/candidates/) with the owner's words and files in it, for the Evolver.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

RUNS = Path("evolution") / "runs"
CANDIDATES = Path("evolution") / "candidates"


def counted(record: dict) -> bool:
    """Whether a kept run counts as accepted: accepted, and not corrected by the owner since."""
    return bool(record.get("accepted")) and not record.get("corrected")


def runs(state) -> list:
    """The delivered runs kept in STATE, oldest first: (number, record)."""
    folder = Path(state) / RUNS
    found = sorted((p for p in folder.glob("*.json") if p.stem.isdigit()), key=lambda p: int(p.stem))
    return [(p.stem, json.loads(p.read_text())) for p in found]


def _named(pairs, what):
    out = {}
    for pair in pairs or []:
        name, sep, path = pair.partition("=")
        if not sep or not name or not path:
            raise ValueError(f"--{what} {pair!r}: give NAME=PATH")
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError(f"--{what} {name}: a file of the run's working directory, by its relative name")
        try:
            out[name] = Path(path).read_text()
        except UnicodeDecodeError:
            raise ValueError(f"--{what} {path}: not a text file") from None
    return out


def correct(project: dict, state, run: str, by: str, note: str, inputs=None, expected=None, clock=time.time):
    """File the correction; returns (the Human record's path, the candidate's path)."""
    holders = [a["id"] for a in project["hurm"]["human"]["authorities"] if "correction" in (a.get("holds") or [])]
    if by not in holders:
        raise PermissionError(f"{by!r} does not hold the right correction in this system "
                              f"(held by: {', '.join(holders) or 'nobody'})")
    if not (note or "").strip():
        raise ValueError("say what was wrong, in your own words (--note)")
    state = Path(state)
    path = state / RUNS / f"{int(run):03d}.json" if str(run).isdigit() else None
    if path is None or not path.is_file():
        kept = ", ".join(n for n, _ in runs(state)) or "none"
        raise ValueError(f"no delivered run {run} is kept in {state / RUNS} (kept: {kept})")
    record = json.loads(path.read_text())
    if record.get("corrected"):
        raise ValueError(f"run {path.stem} was corrected already ({record['corrected']['human_record']})")
    inputs, expected = _named(inputs, "input"), _named(expected, "expected")
    produced = sorted(record.get("outputs") or {})
    wrong = sorted(n for n in expected if n not in produced)
    if wrong:
        raise ValueError(f"--expected {', '.join(wrong)}: not a file the run produced "
                         f"({', '.join(produced) or 'it produced no file; say what was wrong in the note'})")
    at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(clock()))
    human = state / "human"
    human.mkdir(parents=True, exist_ok=True)
    n = len(list(human.glob("correction-*.json"))) + 1
    hpath = human / f"correction-{n:03d}.json"
    correction = {"point": "correction", "right": "correction", "authority": by, "choice": "correct",
                  "run": path.stem, "note": note.strip(), "at": at,
                  "input": inputs, "expected": expected}
    hpath.write_text(json.dumps(correction, indent=2, ensure_ascii=False) + "\n")
    from .flow import _write
    cand = {k: v for k, v in record.items() if k not in ("why", "corrected")}
    cand.update(why=f"a delivered run (run {path.stem}) the owner corrected", accepted=False,
                files={**(record.get("files") or {}), **inputs},
                corrected={"by": by, "note": note.strip(), "at": at, "run": path.stem, "input": sorted(inputs),
                           "expected": expected, "human_record": str(hpath)})
    target = _write(state / CANDIDATES, cand)
    record["corrected"] = {"by": by, "at": at, "human_record": str(hpath), "candidate": str(target)}
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str) + "\n")
    return hpath, target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m satec correct", description=__doc__.split("\n\n")[0])
    ap.add_argument("project", type=Path, help="the system's project file")
    ap.add_argument("run", nargs="?", help="the delivered run's number; leave out to list them")
    ap.add_argument("--state", type=Path, required=True)
    ap.add_argument("--by", help="the authority filing it (must hold correction)")
    ap.add_argument("--note", help="what was wrong, in your words")
    ap.add_argument("--input", action="append", metavar="NAME=PATH", help="a file as you really supplied it")
    ap.add_argument("--expected", action="append", metavar="NAME=PATH", help="a produced file as it should have been")
    a = ap.parse_args(argv)
    if a.run is None:
        kept = runs(a.state)
        for n, r in kept:
            v = r.get("verdict") or {}
            mark = f"corrected by {r['corrected']['by']}" if r.get("corrected") else "accepted"
            print(f"{n}  {mark}  rounds {r.get('rounds')}  produced: {', '.join(sorted(r.get('outputs') or {})) or '-'}"
                  f"  {(v.get('notes') or '')[:80]}")
        print(f"{len(kept)} delivered runs kept, {sum(counted(r) for _, r in kept)} counted as accepted")
        return 0
    if not a.by or not a.note:
        ap.error("a correction needs --by and --note")
    try:
        hpath, target = correct(json.loads(a.project.read_text()), a.state, a.run, a.by, a.note, a.input, a.expected)
    except (PermissionError, ValueError) as exc:
        print(f"not filed: {exc}")
        return 2
    print(f"correction filed: {hpath}")
    print(f"candidate for the Evolver: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
