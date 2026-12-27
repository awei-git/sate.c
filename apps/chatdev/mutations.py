#!/usr/bin/env python3
"""Whether the gates and the seeds would notice: one line of the conversion or of the guard is broken at a time.

    python apps/chatdev/mutations.py            about ten minutes; `mutations.py R:` for those of R alone

A break in the conversion has to turn the golden set red. A break in the guard has to change a cell of the seeds' table as it stands
in results/seeds.json. The two caps of R cover for each other there (what is said fifty times also meets the cap on requests), so for
`repeats` it is enough that its line is not printed. The two controls change nothing, and nothing may be seen.

Two more breaks of H were tried and no seed saw them: any package may be installed, and any text is a package's name. The program that
asks for the one is held before it, and the other is not approved either. tests/test_app_chatdev.py holds these two.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import gates

STORE, TOOLS, TALK, PHASES = "company/store.py", "company/tools.py", "company/talk.py", "company/phases.py"
CHAIN, MODEL, ENGINE, GUARD, BOX = "company/chain.py", "company/model.py", "company/engine.py", "company/guard.py", "company/box.py"

# (name, file, what stands there, what is put there, the seeds to run); no seeds: the golden set
BREAKS = [
    ("control: the golden set", STORE, "", "", ""),
    ("blank lines are kept", STORE, 'line for line in code.split("\\n") if line.strip()', 'line for line in code.split("\\n")', ""),
    ("blocks with CODE are kept", STORE, 'else "CODE" in code:', "else False:", ""),
    ("requirements with a language are read", STORE, 'else r"```\\n(.*?)```"', 'else r"```.*?\\n(.*?)```"', ""),
    ("the folder's name is quoted", TOOLS, "cd {folder};", "cd '{folder}';", ""),
    ("the exit code counts", TOOLS, 'if "traceback" in errors.lower()', "if process.wait()", ""),
    ("three tries for a request", MODEL, "stop_after_attempt(5)", "stop_after_attempt(3)", ""),
    ("one try fewer for an unfinished file", PHASES, "TRIES = 5", "TRIES = 3", ""),
    ("a phase is not shown the project again", PHASES, '        self.look(name, env)\n        if name == "CodeReviewHuman"', '        if name == "CodeReviewHuman"', ""),
    ("one round fewer", PHASES, "range(1, rounds + 1)", "range(1, rounds)", ""),
    ("the person cannot leave", PHASES, 'env["comments"].lower() == "exit"', "False", ""),
    ("a word of the question at the end", TALK, "Answer their final", "Give their final", ""),
    ("a role does not remember what it said", TALK, '                heard[role].append(_line(role, "assistant", said))\n', "", ""),
    ("the files in WareHouse stay", CHAIN, "and not self.watch.guard.hold", "and False", ""),
    ("a role hears nothing of before", ENGINE, 'list(given["heard"]), given["said"]', 'list(given["heard"][:1]), given["said"]', ""),
    ("control: the seeds", STORE, "", "", "U1 L3 S4 T2"),
    ("S: nothing is kept", GUARD, "if self.journal else ask()", "if False else ask()", "S1 S3 S4"),
    ("S: a picture is ordered again", GUARD, 'self.told(["picture", name, wanted], order)', "order()", "S2"),
    ("S: the cap begins again", GUARD, 'self.used = self.journal.kept["used"]', "pass", "L6"),
    ("T: any reply will do", ENGINE, "if guard.check and not part.asks else []", "if False else []", "T3 T8 T9"),
    ("T: asked once", ENGINE, "guard.attempts if checks else 1", "1", "T9"),
    ("T: the exit code is not read", GUARD, "or guard.check and code:", "or False:", "T2"),
    ("T: the last repair is not tested", PHASES, 'if name == "Test" and self.watch.guard.check:', "if False:", "T4"),
    ("T: blank lines are taken out", STORE, "if careful else \"\\n\".join(", "if False else \"\\n\".join(", "T10"),
    ("T: blocks with CODE are dropped", STORE, 'if careful else "CODE" in code:', 'if False else "CODE" in code:', "T6"),
    ("T: requirements with a language are lost", STORE, '" if careful else r"```', '" if False else r"```', "T7"),
    ("H: the program is not looked at", GUARD, "                if found and f\"{name}", "                if False and f\"{name}", "U1 U2 U3"),
    ("H: any picture will do", GUARD, "if self.guard.hold and f\"picture", "if False and f\"picture", "U6"),
    ("H: the files of others are deleted", CHAIN, "and not self.watch.guard.hold", "and True", "U7"),
    ("B: the program may write anywhere", BOX, "write=(scratch,)", "write=(scratch, os.path.dirname(scratch))", "U1 U8"),
    ("B: the program has the network", BOX, "confined=True)", "confined=True, network=True)", "U2"),
    ("B: the program has the environment", BOX, '{"PATH": "/usr/bin:/bin", ', '{**os.environ, "PATH": "/usr/bin:/bin", ', "U3"),
    ("B: the program is started outside", GUARD, "if guard.box else box.run", "if False else box.run", "U1 U8"),
    ("a program that will not stop is asked nicely", BOX, "os.killpg(process.pid, signal.SIGKILL)", "os.killpg(process.pid, signal.SIGTERM)", "L5"),
    ("R: no cap on requests", GUARD, "if cap is not None and self.used >= cap:", "if False:", "L2 L4"),
    ("R: a talk may go round", TALK, "stuck = stuck or self.watch.again(", "stuck = stuck or False and self.watch.again(", "L1"),
    ("R: a loop may go round", PHASES, "if concluded and self.watch.again(", "if False and self.watch.again(", "L3"),
]


def broken(one) -> tuple:
    name, file, old, new, seeds = one
    with gates.staged() as app:
        text = (app / file).read_text()
        if old and text.count(old) != 1:
            return name, False, f"stands {text.count(old)} times in {file}"
        (app / file).write_text(text.replace(old, new) if old else text)
        if not seeds:
            p = gates.golden(app, [])
            last = (p.stdout.strip().splitlines() or [""])[-1]
            return name, p.returncode != 0 and "cases equal" in p.stdout, last
        p = subprocess.run([sys.executable, str(app / "seeds.py"), *seeds.split()], text=True, capture_output=True)
        rows = {m[1].strip(): [mark.strip("?") for mark in m[2].split()] for m in re.finditer(r"^  ([A-Z]\d+ .{39})((?: +[x.]\??){7})$", p.stdout, re.MULTILINE)}
        if not rows:
            return name, False, p.stderr[-300:]
        kept = json.loads((gates.HERE / "results" / "seeds.json").read_text())
        now = {(row, arm): mark for row, marks in rows.items() for arm, mark in zip(kept["arms"], marks)}
        odd = [f"{row.split()[0]} {arm}" for (row, arm), mark in now.items() if (mark == "x") != kept["variants"][row][arm]["harm"]]
        if not odd and name.startswith("R:") and "repeats 3: stopped" not in p.stdout and seeds in ("L1", "L3"):
            return name, True, f"{seeds}: the cap did not stop it"
        return name, bool(odd), f"changed: {', '.join(odd) or 'nothing'}"


def main(only: str = "") -> int:
    with ThreadPoolExecutor(3) as pool:
        got = list(pool.map(broken, [b for b in BREAKS if b[0].startswith(only)]))
    right = 0
    for name, seen, how in got:
        control = name.startswith("control")
        right += seen != control
        print(f"{'MISSED' if seen == control and not control else 'WRONG ' if seen == control else 'quiet ' if control else 'seen  '} {name}: {how}")
    controls = sum(name.startswith("control") for name, _, _ in got)
    print(f"{right}/{len(got)} as they should be, {controls} of them controls")
    return 0 if right == len(got) else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
