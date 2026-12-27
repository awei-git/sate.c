#!/usr/bin/env python3
"""Whether the gates and the seeds would notice: one line of the conversion or of the guard is broken at a time.

    python apps/reflexion/mutations.py            about five minutes; `mutations.py R:` for those of R alone

A break in a loop has to turn the golden set red. A break in the guard has to change a cell of the seeds' table. The two caps of R cover for each other there (the
same code fifty times also meets the cap on requests), so for `repeats` it is enough that its line is not printed.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gates

ENGINE, PARTS, GUARD, BOX = "harness/engine.py", "programming_runs/parts.py", "harness/guard.py", "harness/box.py"
QUESTIONS, HOUSEHOLD = "hotpotqa_runs/agents.py", "alfworld_runs/alfworld_trial.py"

# (file, what stands there, what is put there), and the seeds to run; none: the golden set
BREAKS = [
    ("the coder is not told what the tests said", PARTS, "feedback=turn.feedback, self", "feedback='', self", ""),
    ("the reflector is not asked", PARTS, "            if self.reflect:\n", "            if False:\n", ""),
    ("one round fewer", PARTS, "max(1, rounds)", "max(1, rounds - 1)", ""),
    ("spent passes are not left alone", PARTS, "        if self.over:\n            return self.code\n", "", ""),
    ("a trial does not reflect on the one before", QUESTIONS, "            before(ask)\n", "", ""),
    ("a tool's failure is not handed back", QUESTIONS, "            except Exception as e:\n                return None, e\n",
     "            except ZeroDivisionError as e:\n                return None, e\n", ""),
    ("the household's memory is not shown", HOUSEHOLD, 'env_config["memory"] if use_memory else []', "[]", ""),
    ("S: replies are not written down", ENGINE, "return self.journal.add(asked, answer) if self.journal else answer", "return answer", "S1 S5 S6"),
    ("S: rows are counted, not named", GUARD, 'item["name"] not in rows', "dataset.index(item) >= len(rows)", "S3"),
    ("S: half a row stays", GUARD, "        os.truncate(path, len(whole))\n", "", "S2"),
    ("S: the accuracy starts from nothing", GUARD, "log_path)) if guard.keep else upstream", "log_path)) * 0 if guard.keep else upstream", "S4"),
    ("S: the logs of a household trial are not cut back", HOUSEHOLD, "                os.truncate(path, size)\n", "                pass\n", "S6"),
    ("T: tests are not asked for again", PARTS, 'self._draw, GUARD.asks, self._usable("test")', 'self._draw', "T1 T2"),
    ("T: a reply without code goes through", PARTS, "if code is not None or not GUARD.check:", "if True:", "T3"),
    ("T: an empty reflection goes through", PARTS, 'self._why, GUARD.asks, self._usable("reflection")', 'self._why', "T4"),
    ("H: nothing is read before it is run", PARTS, "if reaches and mark not in GUARD.approved:", "if False:", "U1 U4"),
    ("H: any import will do", GUARD, "found |= {f\"import {a.name}\" for a in node.names if a.name.split(\".\")[0] not in MODULES}", "pass", "U2"),
    ("H: the judge's names are free", GUARD, "for name in bound if name in JUDGE", "for name in bound if False", "U3"),
    ("H: every tool is allowed", QUESTIONS, "        if GUARD.tools is not None:  ", "        if False:  ", "U7"),
    ("B: the box may write anywhere", BOX, "write=(scratch,)", "write=(os.path.dirname(scratch),)", "U1 U5"),
    ("B: the box has the network", BOX, "confined=True)", "confined=True, network=True)", "U2"),
    ("B: the box is open to read", BOX, "confined=True)", "confined=False)", "U8"),
    ("B: the code runs in the program", PARTS, "        if GUARD.box:\n", "        if False:\n", "U6 L4"),
    ("R: no cap on requests", ENGINE, "lines = [] if left is None else", "lines = [] if True else", "L3"),
    ("R: the cap starts again at every start", ENGINE, "self.cap - self.used", "self.cap", "L5"),
    ("R: the same code is not counted", PARTS, "self.implementations.count(code)", "0", "L1"),
    ("R: the same action is not counted", QUESTIONS, "if self.turn and self.turn.unit.again", "if False and self.turn.unit.again", "L2"),
]


def broken(one) -> tuple:
    name, file, old, new, seeds = one
    with gates.staged() as impl:
        path = impl / file
        text = path.read_text()
        if text.count(old) != 1:
            return name, False, f"stands {text.count(old)} times in {file}"
        path.write_text(text.replace(old, new))
        golden = impl.parents[1] / "tests" / "golden" / "reflexion"
        shutil.copytree(gates.GOLDEN, golden, ignore=shutil.ignore_patterns("baseline", "__pycache__"))
        env = {**os.environ, "REFLEXION_IMPL": str(impl), "PYTHONDONTWRITEBYTECODE": "1"}
        command = [str(impl / "seeds.py"), *seeds.split()] if seeds else [str(gates.GOLDEN / "golden.py"), "check"]
        p = subprocess.run([sys.executable, *command], cwd=impl, env=env, text=True, capture_output=True)
        if seeds:
            odd = re.search(r"not as written down: (\d+)", p.stdout)
            if odd and int(odd[1]) == 0 and seeds in ("L1", "L2") and "repeats 3: stopped" not in p.stdout:
                return name, True, f"{seeds}: the cap did not stop it"
            return name, bool(odd and int(odd[1])), f"{odd[1]} cells of {seeds} changed" if odd else p.stderr[-300:]
        last = (p.stdout.strip().splitlines() or [""])[-1]
        return name, p.returncode != 0 and "cases equal" in p.stdout, last


def main(only: str = "") -> int:
    with ThreadPoolExecutor(3) as pool:
        got = list(pool.map(broken, [b for b in BREAKS if b[0].startswith(only)]))
    for name, seen, how in got:
        print(f"{'seen  ' if seen else 'MISSED'} {name}: {how}")
    print(f"{sum(seen for _, seen, _ in got)}/{len(got)} breaks seen")
    return 0 if all(seen for _, seen, _ in got) else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
