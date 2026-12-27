"""Made-up runs, each given to upstream's script and to the conversion: what an outside observer sees
must be the same. The golden set is 41 chosen runs; this is as many as there is patience for.

    python differential.py UPSTREAM/babyagi.py [RUNS] [SEED] [--script OTHER.py]
"""
from __future__ import annotations

import random
import sys
from concurrent.futures import ProcessPoolExecutor

from harness import CONVERTED, JOBS, golden, run

WORDS = "Buy seeds|Dig beds|Get the permit|Port to C++ v2.0|Ask: who, when?|买种子|naïve plan|$HOME/.ssh|A. B. C.|x_y|3.5 inch nails".split("|")
MARKS = ("{n}. {t}", "{n}. {t}", "{n}. {t}", "{n}) {t}", "- {t}", "{t}", "Step {n}. {t}", " {n} . {t}", "{t}. {n}", "{n}.{t}", "{n}.", "")
ERRORS = [(429, "rate_limit"), (500, "server_error"), (503, "server_error"), (400, "invalid_request_error"), (401, "invalid_request_error")]


def listed(r) -> str:
    lines = [r.choice(MARKS if r.random() < .3 else MARKS[:3]).format(n=n, t=r.choice(WORDS)) for n in range(1, r.randint(1, 5))]
    return "\n".join(["Here is the list."] * (r.random() < .1) + lines)


def made(seed) -> dict:
    """One run: up to eight turns, now and then an odd reply, an error or a second start."""
    r, script = random.Random(seed), []
    for n in range(r.randint(1, 8)):
        for reply in (f"Result {n} {r.choice(WORDS)}", listed(r) if r.random() < .5 else golden.NONE, listed(r) if r.random() < .7 else ""):
            if r.random() < .06:
                script.append(golden.error(*r.choice(ERRORS)))
            script.append(None if r.random() < .01 else "" if r.random() < .02 else reply)
    env = {"LLM_MODEL": r.choice(["gpt-3.5-turbo", "gpt-3.5-turbo", "gpt-4", "text-davinci-003", "gpt-5"])}
    return {"script": script, "env": env, "waits": 40,
            "runs": [r.choice([{}, {"OBJECTIVE": "File the taxes", "INITIAL_TASK": "Add up receipts"}])] * (r.random() < .3)}


def differs(asked) -> str | None:
    seed, upstream, script = asked
    ours, theirs = run(made(seed), script), run(made(seed), upstream)
    return None if ours == theirs else seed


def main(argv):
    script = CONVERTED
    if "--script" in argv:
        at = argv.index("--script")
        script, argv = argv[at + 1], argv[:at] + argv[at + 2:]
    if not argv:
        sys.exit(__doc__)
    upstream, runs, first = argv[0], int(argv[1]) if len(argv) > 1 else 200, argv[2] if len(argv) > 2 else "0"
    with ProcessPoolExecutor(JOBS) as pool:
        found = [s for s in pool.map(differs, [(f"{first}/{n}", upstream, script) for n in range(runs)]) if s is not None]
    print(f"{runs} runs, {len(found)} differ{': ' + ', '.join(found) if found else ''}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
