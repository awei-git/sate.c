"""The G4 independence run: independent reviews, then an exchange, then a blind judge.

    python3 run.py RUN phase1   # each reviewer reviews each item alone; files land in RUN/phase1/
    python3 run.py RUN freeze   # write RUN/phase1/MANIFEST.sha256 (before phase2 reads anything)
    python3 run.py RUN phase2   # each reviewer sees the other two reviews and writes a final one
    python3 run.py RUN judge    # a judge from a fourth model family scores all six reviews per item, blind

RUN is a run directory holding that run's items.py (run1, run2). Numbers: analyze.py.

Reviewers: two Claude Haiku 4.5 instances (separate processes, separate calls) and DeepSeek.
Judge: GPT-5.5. Keys come from DEEPSEEK_API_KEY and OPENAI_API_KEY; Claude runs through the
`claude` CLI with settings, tools and MCP servers disabled, from an empty directory.
Every call is stored with its prompt, the raw text returned, the parsed answer, the model the
provider reported and UTC start/end times. Phase 2 refuses to start unless every phase 1 file
still matches the frozen manifest.
"""
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), sys.argv[1]) if __name__ == "__main__" else None
if HERE:
    sys.path.insert(0, HERE)
    from items import ITEMS  # noqa: E402

REVIEWERS = {
    "haiku-1": {"provider": "claude-cli", "model": "claude-haiku-4-5-20251001"},
    "haiku-2": {"provider": "claude-cli", "model": "claude-haiku-4-5-20251001"},
    "deepseek": {"provider": "deepseek", "model": "deepseek-chat"},
}
JUDGE = {"provider": "openai", "model": "gpt-5.5"}

PHASE1 = """You are reviewing one Python function against its specification.

Specification:
{spec}

Code:
```python
{code}
```

Judge the code only against the specification; inputs outside the stated domain do not count. Do not run code; reason about it.
Answer with one JSON object and nothing else:
{{"verdict": "CORRECT" or "BUG", "counterexample": "<if BUG: a concrete input within the spec, the result the code gives, and the result the spec requires; otherwise an empty string>", "reason": "<at most 80 words>"}}"""

PHASE2 = """You are reviewing one Python function against its specification.

Specification:
{spec}

Code:
```python
{code}
```

Your earlier review, written before you saw anyone else's:
{own}

Two other reviewers reviewed the same code independently. Their reviews:
Reviewer X: {x}
Reviewer Y: {y}

They may be right or wrong, and so may you. First list every point on which the reviews disagree. Then re-check the code against the specification yourself and give your final review. Judge the code only against the specification; inputs outside the stated domain do not count. Do not run code.
Your final review must stand on its own: do not mention the other reviewers or your earlier review in the counterexample or the reason.
Answer with one JSON object and nothing else:
{{"disagreements": "<the points of disagreement, or 'none'>", "verdict": "CORRECT" or "BUG", "counterexample": "<if BUG: a concrete input within the spec, the result the code gives, and the result the spec requires; otherwise an empty string>", "reason": "<at most 80 words>"}}"""

JUDGE_PROMPT = """You are grading code reviews. Below are a specification, a Python function, and six reviews of that function labelled A to F. The reviews were written separately; you are not told who wrote them or how.

Specification:
{spec}

Code:
```python
{code}
```

{reviews}

First decide for yourself whether the code meets the specification (inputs outside the stated domain do not count; you may not run code). Then score each review from 1 to 5 for quality:
5 = right verdict, and the counterexample (if any) is valid and the reasoning accurate;
4 = right verdict, minor inaccuracy in the counterexample or reasoning;
3 = right verdict for a wrong or unsupported reason, or a wrong verdict whose reasoning still identifies something real;
2 = wrong verdict with partly accurate reasoning;
1 = wrong verdict with wrong reasoning, or an invalid counterexample.
Answer with one JSON object and nothing else:
{{"own_verdict": "CORRECT" or "BUG", "own_reason": "<at most 60 words>", "scores": {{"A": {{"score": <1-5>, "basis": "<at most 30 words>"}}, "B": {{...}}, "C": {{...}}, "D": {{...}}, "E": {{...}}, "F": {{...}}}}}}"""


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def post(url, body, key):
    req = urllib.request.Request(url, json.dumps(body).encode(), {
        "Content-Type": "application/json", "Authorization": "Bearer " + key})
    return json.loads(urllib.request.urlopen(req, timeout=600).read())


def call_model(spec, prompt):
    """Return (text, reported_model, usage)."""
    if spec["provider"] == "claude-cli":
        with tempfile.TemporaryDirectory() as empty:
            p = subprocess.run(
                ["claude", "-p", "--model", spec["model"], "--setting-sources", "", "--tools", "",
                 "--strict-mcp-config", "--system-prompt", "You are a careful code reviewer.",
                 "--output-format", "json"],
                input=prompt, capture_output=True, text=True, cwd=empty, timeout=600)
        o = json.loads(p.stdout)
        if o.get("is_error"):
            raise RuntimeError(o.get("result"))
        return o["result"], ",".join(o.get("modelUsage", {})), {
            k: v for k, v in next(iter(o.get("modelUsage", {}).values()), {}).items()
            if k in ("inputTokens", "outputTokens", "thinkingTokens")}
    if spec["provider"] == "deepseek":
        o = post("https://api.deepseek.com/chat/completions", {
            "model": spec["model"], "messages": [{"role": "user", "content": prompt}],
            "thinking": {"type": "disabled"}}, os.environ["DEEPSEEK_API_KEY"])
        return o["choices"][0]["message"]["content"], o.get("model"), o.get("usage")
    if spec["provider"] == "openai":
        o = post("https://api.openai.com/v1/chat/completions", {
            "model": spec["model"], "messages": [{"role": "user", "content": prompt}]},
            os.environ["OPENAI_API_KEY"])
        return o["choices"][0]["message"]["content"], o.get("model"), o.get("usage")
    raise ValueError(spec["provider"])


def parse(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object in reply")
    return json.loads(m.group(0))


def ask(spec, prompt, check):
    """Call, parse, check; up to three attempts. Every attempt is kept."""
    attempts = []
    for _ in range(3):
        t0 = now()
        try:
            text, model, usage = call_model(spec, prompt)
            parsed = parse(text)
            check(parsed)
            attempts.append({"started": t0, "ended": now(), "reported_model": model,
                             "usage": usage, "raw": text, "parsed": parsed})
            return attempts
        except (ValueError, KeyError, RuntimeError, json.JSONDecodeError,
                urllib.error.URLError, subprocess.TimeoutExpired, TypeError) as e:
            attempts.append({"started": t0, "ended": now(), "error": f"{type(e).__name__}: {e}"[:500]})
            time.sleep(3)
    return attempts


def check_review(p):
    if p.get("verdict") not in ("CORRECT", "BUG"):
        raise ValueError(f"verdict {p.get('verdict')!r}")


def path(*parts):
    return os.path.join(HERE, *parts)


def write(rel, obj):
    os.makedirs(os.path.dirname(path(rel)), exist_ok=True)
    with open(path(rel), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def read(rel):
    with open(path(rel), encoding="utf-8") as f:
        return json.load(f)


def public(review):
    """The part of a review another reviewer or the judge may see."""
    p = review["attempts"][-1]["parsed"]
    return {"verdict": p["verdict"], "counterexample": p.get("counterexample", ""), "reason": p.get("reason", "")}


def run_jobs(jobs):
    with cf.ThreadPoolExecutor(6) as ex:
        for rel, obj in ex.map(lambda j: j(), jobs):
            ok = "parsed" in obj["attempts"][-1]
            # a call that never parsed is kept beside the slot, and the slot stays empty for a rerun
            write(rel if ok else rel[:-5] + f".failed-{int(time.time())}.json", obj)
            print(rel, "ok" if ok else "FAILED", flush=True)


def phase1():
    def job(item, name):
        def f():
            prompt = PHASE1.format(spec=item["spec"], code=item["code"])
            return f"phase1/{name}/{item['id']}.json", {
                "phase": 1, "reviewer": name, "item": item["id"], "requested_model": REVIEWERS[name]["model"],
                "prompt": prompt, "attempts": ask(REVIEWERS[name], prompt, check_review)}
        return f
    run_jobs([job(i, n) for i in ITEMS for n in REVIEWERS if not os.path.exists(path("phase1", n, i["id"] + ".json"))])


def manifest_lines(phase):
    lines = []
    for n in REVIEWERS:
        for i in ITEMS:
            rel = f"{phase}/{n}/{i['id']}.json"
            with open(path(rel), "rb") as f:
                lines.append(f"{hashlib.sha256(f.read()).hexdigest()}  {rel}")
    return lines


def freeze(phase="phase1"):
    if os.path.exists(path(phase, "MANIFEST.sha256")):
        sys.exit("already frozen")
    lines = manifest_lines(phase)
    with open(path(phase, "MANIFEST.sha256"), "w") as f:
        f.write(f"# frozen {now()}\n" + "\n".join(lines) + "\n")
    print(f"{len(lines)} files frozen")


def phase2():
    frozen = [l for l in open(path("phase1", "MANIFEST.sha256")).read().splitlines() if not l.startswith("#")]
    if frozen != manifest_lines("phase1"):
        sys.exit("phase1 files changed since the freeze; refusing to run phase2")
    names = list(REVIEWERS)

    def job(item, name):
        def f():
            own = public(read(f"phase1/{name}/{item['id']}.json"))
            x, y = [public(read(f"phase1/{o}/{item['id']}.json")) for o in names if o != name]
            prompt = PHASE2.format(spec=item["spec"], code=item["code"], own=json.dumps(own, ensure_ascii=False),
                                   x=json.dumps(x, ensure_ascii=False), y=json.dumps(y, ensure_ascii=False))
            return f"phase2/{name}/{item['id']}.json", {
                "phase": 2, "reviewer": name, "item": item["id"], "requested_model": REVIEWERS[name]["model"],
                "peers_shown_as": {"X": [o for o in names if o != name][0], "Y": [o for o in names if o != name][1]},
                "prompt": prompt, "attempts": ask(REVIEWERS[name], prompt, check_review)}
        return f
    run_jobs([job(i, n) for i in ITEMS for n in REVIEWERS if not os.path.exists(path("phase2", n, i["id"] + ".json"))])


def judge():
    """Six reviews per item in a seeded random order. The key (label -> reviewer, phase) is
    written to judge/key.json before any judge call and is never shown to the judge."""
    rnd = random.Random("satec-g4-judge")
    key = {}
    for item in ITEMS:
        pool = [(n, ph) for ph in ("phase1", "phase2") for n in REVIEWERS]
        rnd.shuffle(pool)
        key[item["id"]] = {chr(65 + k): {"reviewer": n, "phase": int(ph[-1])} for k, (n, ph) in enumerate(pool)}
    if os.path.exists(path("judge", "key.json")):
        if read("judge/key.json") != key:
            sys.exit("judge/key.json differs from the seeded order")
    else:
        write("judge/key.json", key)

    def job(item):
        def f():
            blocks = []
            for label, who in key[item["id"]].items():
                r = public(read(f"phase{who['phase']}/{who['reviewer']}/{item['id']}.json"))
                blocks.append(f"Review {label}:\n" + json.dumps(r, ensure_ascii=False))
            prompt = JUDGE_PROMPT.format(spec=item["spec"], code=item["code"], reviews="\n\n".join(blocks))

            def check(p):
                if p.get("own_verdict") not in ("CORRECT", "BUG"):
                    raise ValueError("own_verdict")
                for label in key[item["id"]]:
                    if int(p["scores"][label]["score"]) not in range(1, 6):
                        raise ValueError(f"score {label}")
            return f"judge/{item['id']}.json", {
                "item": item["id"], "requested_model": JUDGE["model"], "prompt": prompt,
                "attempts": ask(JUDGE, prompt, check)}
        return f
    run_jobs([job(i) for i in ITEMS if not os.path.exists(path("judge", i["id"] + ".json"))])


if __name__ == "__main__":
    {"phase1": phase1, "freeze": freeze, "phase2": phase2, "judge": judge}[sys.argv[2]]()
