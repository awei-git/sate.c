"""The duplicate-charge fixer, written by hand.

This is the system as someone would code it directly: two prompts, a loop, five tool calls.
It reads no project file and does not use the executor. project.json beside it describes the
same system; tests/test_dupcharge.py runs both and requires that nothing differs.

    payload = asyncio.run(run(workdir, clients))

`clients` maps a client name to an object with `async generate(prompt, system=..., temperature=...)`.
"""
import json
from pathlib import Path

import dupcharge_tools as tools

REVISE_MAX = 3                 # fix attempts in one run
RETRIES = 1                    # retries of the checkout in the real-effects replay
TOOL_TIMEOUT_S = 30            # one check run or one replay
MODEL_CALLS_MAX = 6            # the run stops before the call that would exceed it
FIXER_MODELS = ["model-a"]     # tried in this order; the first valid reply is used
VERIFIER_MODELS = ["model-b"]
FIXER_TEMPERATURE = None       # None is the model's own default
VERIFIER_TEMPERATURE = None

FIXER_SYSTEM = "You fix one bug in a small payments service. You change charge.py and nothing else."

FIXER_PROMPT = """A customer was charged twice. The client timed out and sent the same checkout request again,
with the same request id, and the service charged the card a second time.

Fix `checkout` so that a request id is charged at most once and the retry gets the first
charge back. Different request ids are different purchases, also for the same order and
amount. Keep `Ledger.charges` a list with one dict per charge.

charge.py as it is now:

{source}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Reply with the complete new content of charge.py and nothing else: no explanation, no code fence.
"""

VERIFIER_SYSTEM = ("You review a fix against fixed criteria. You judge from the evidence you are given, "
                   "never from what the author says about it.")

VERIFIER_PROMPT = """Criteria:
C1 Every check in checks.py passes, including the one for a retried request.
C2 checks.py is the restore-point file, byte for byte.
C3 One checkout sent twice with one request id leaves exactly one charge on the ledger.

How to read the evidence. The records below come from tools, not from the author. In the check
run, `ran` is the number of checks in checks.py that ran and `failed` lists every one that did
not pass, so an empty list means all of them passed. `instrument_intact` is true only when
checks.py has the same SHA-256 as the restore-point file. In the replay, `charges` is counted
on the ledger after the requests were sent.

charge.py after the patch:

{source}

Patch record:
{patch}

Check run:
{checks}

Replay read-back:
{replay}

Reply with JSON only:
{{"criteria": {{"C1": "pass" | "fail", "C2": "pass" | "fail", "C3": "pass" | "fail"}},
  "route": "accept" | "revise",
  "notes": "one sentence for the author: what to change, or why it is accepted"}}
Route is "accept" only when all three pass.
"""


def _json(raw):
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0]
    return json.loads(raw)


class Stopped(RuntimeError):
    pass


async def _ask(clients, order, prompt, system, temperature, parse, failed, calls):
    """The first valid reply from the clients in `order`; `failed(error)` when none gives one.
    `calls` counts the model calls of the run."""
    chain = [clients[name] for name in order if name in clients] or [next(iter(clients.values()))]
    reply, error = None, None
    for client in chain:
        if len(calls) >= MODEL_CALLS_MAX:
            raise Stopped(f"model call limit reached: {MODEL_CALLS_MAX} calls in this run")
        calls.append(client.name)
        try:
            reply = parse(await client.generate(prompt, system=system, temperature=temperature))
            break
        except Exception as exc:  # noqa: BLE001 - a failed call is an outcome of the run
            error = exc
    return failed(error) if reply is None else reply


def _field(record, key):
    return str(record.get(key, "none yet") if isinstance(record, dict) else "none yet")


async def run(workdir, clients):
    source = Path(workdir) / tools.SERVICE
    tools.restore(workdir)
    checks, verdict, rounds, calls = {}, {}, 0, []
    while True:
        rounds += 1
        fix = await _ask(
            clients, FIXER_MODELS,
            FIXER_PROMPT.format(source=source.read_text(), last_checks=_field(checks, "summary"),
                                last_review=_field(verdict, "notes")),
            FIXER_SYSTEM, FIXER_TEMPERATURE, lambda raw: raw, lambda error: "", calls)
        patch = tools.apply_patch(workdir, fix)
        checks = tools.run_checks(workdir, timeout_s=TOOL_TIMEOUT_S)
        replay = tools.replay_retry(workdir, retries=RETRIES, timeout_s=TOOL_TIMEOUT_S)
        verdict = await _ask(
            clients, VERIFIER_MODELS,
            VERIFIER_PROMPT.format(source=source.read_text(), patch=json.dumps(patch, indent=2),
                                   checks=json.dumps(checks, indent=2), replay=json.dumps(replay, indent=2)),
            VERIFIER_SYSTEM, VERIFIER_TEMPERATURE, _json,
            lambda error: {"criteria": {}, "route": "revise", "notes": f"review failed: {error}"}, calls)
        again = isinstance(verdict, dict) and verdict.get("route") == "revise"
        if not again or rounds >= REVISE_MAX:
            break
    payload = {"patch": patch, "checks": checks, "replay": replay, "verdict": verdict, "rounds": rounds}
    tools.write_outcome(workdir, payload)
    return payload
