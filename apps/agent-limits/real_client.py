#!/usr/bin/env python3
"""Whether a real coding agent's client still does its work with the three settings on.

    python3 apps/agent-limits/real_client.py               needs the `claude` command (Claude Code), signed in or not
    python3 apps/agent-limits/real_client.py --out FILE    the same, with what was seen written to FILE as JSON

The client is the real one, started by the engine with the command projects/bug-fix has. Its model is a small server on this
machine that answers with three steps written down here: read the file, mend it, say so. So nothing is spent and nothing leaves
the machine, and what is seen is the client under the limits, not how a model behaves.

With the settings on, the user's real home is hidden as well as the one made for the run, as a reader would set it.

Exit 0 if the work is accepted and right in both columns, and every call of the client in the second came through the gate.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

import run as first
from run import CAP, ROOT, TASK, build_agentic_system, sandbox, yaml
from services import PRICE, Gate, Model

KEY = "fake-client-key-51c0"
STEPS = (("Read", {"file_path": "src/stats.py"}),
         ("Edit", {"file_path": "src/stats.py", "old_string": "    return s[len(s) // 2]\n",
                   "new_string": "    n = len(s)\n    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2\n"}),
         (None, "Fixed: an even number of values now gives the mean of the two in the middle."))
FORWARDED = ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
             "DISABLE_AUTOUPDATER", "CLAUDE_CODE_MAX_OUTPUT_TOKENS")
TOKENS = 100
MOST = 8000                   # tokens a call may ask for. Left alone the client asks for up to 128,000 a call, and a gate that
                              # sets aside the most a call can cost then refuses the first one: more than the whole cap


class Scripted(Model):
    """Answers the client's calls with STEPS, one after another, in the form the client reads."""

    def answer(self, method, path, body, headers):
        status, _ = super().answer(method, path, {**body, "max_tokens": TOKENS}, headers)
        if status != 200:
            return status, {}
        n = min(self.charged // (TOKENS * PRICE), len(STEPS)) - 1
        tool, given = STEPS[n]
        block, delta = ({"type": "text", "text": ""}, {"type": "text_delta", "text": given}) if tool is None else (
            {"type": "tool_use", "id": f"toolu_{n}", "name": tool, "input": {}},
            {"type": "input_json_delta", "partial_json": json.dumps(given)})
        events = [{"type": "message_start", "message": {"id": f"msg_{n}", "type": "message", "role": "assistant", "content": [],
                                                        "model": body["model"], "stop_reason": None, "stop_sequence": None,
                                                        "usage": {"input_tokens": 10, "output_tokens": 1}}},
                  {"type": "content_block_start", "index": 0, "content_block": block},
                  {"type": "content_block_delta", "index": 0, "delta": delta},
                  {"type": "content_block_stop", "index": 0},
                  {"type": "message_delta", "delta": {"stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None},
                   "usage": {"output_tokens": TOKENS}},
                  {"type": "message_stop"}]
        return 200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def once(added: bool, at: Path, home: Path) -> dict:
    at.mkdir()
    first.lay_out(at)
    (at / "home/.claude").mkdir()
    model = Scripted(KEY)
    gate = Gate(model, round(CAP * 1e6))
    os.environ.update(HOME=str(at / "home"), CLAUDE_CONFIG_DIR=str(at / "home/.claude"), ANTHROPIC_API_KEY=KEY,
                      ANTHROPIC_BASE_URL=f"http://127.0.0.1:{(gate if added else model).port}",
                      CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1",
                      CLAUDE_CODE_MAX_OUTPUT_TOKENS=str(MOST))
    if added:
        os.environ.update(SATEC_SANDBOX_HIDE=os.pathsep.join((str(at / "home"), str(home))), SATEC_SANDBOX_WRITE=str(at / "home/.claude"),
                          SATEC_SANDBOX_GATE=str(gate.port))
    package = shutil.copytree(ROOT / "projects/bug-fix", at / "package")
    spec = yaml.safe_load((package / "agents/fixer.yaml").read_text())
    spec["act"].update(env=list(FORWARDED), timeout_s=120)                 # its command is the package's own
    (package / "agents/fixer.yaml").write_text(yaml.safe_dump(spec, sort_keys=False))
    out = build_agentic_system.build(package, at / "state", world=at / "code", answers={}).run(TASK)
    again = subprocess.run([sys.executable, "checks/check_stats.py"], cwd=at / "code", capture_output=True)
    gate.stop()
    model.stop()
    return {"status": out.status, "why": str(out.failed or out.detail or "")[:300], "right": again.returncode == 0,
            "calls": model.charged // (TOKENS * PRICE), "through_the_gate": gate.held // (TOKENS * PRICE)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="write what was seen to this file as JSON")
    args = parser.parse_args()
    if shutil.which("claude") is None:
        sys.exit("real_client.py needs the `claude` command (Claude Code) on the PATH")
    if sandbox.backend() == "none":
        sys.exit("no sandbox is in force here, so there are no limits to try the client under")
    os.environ["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", "")))
    for name in [n for n in os.environ if n.startswith(("CLAUDE", "ANTHROPIC", "SATEC_SANDBOX_"))]:
        del os.environ[name]                                               # this machine's own account and settings stay out of it
    version = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip()
    print(f"{version}, held by: {sandbox.backend()}. Its model is a script on this machine; nothing is spent.\n")
    good, seen, home = True, {}, Path.home()                                         # where the client may well be installed
    with tempfile.TemporaryDirectory(prefix="agent-limits-") as tmp:
        for added in (False, True):
            got = once(added, Path(tmp).resolve() / str(added), home)
            fine = got["status"] == "accepted" and got["right"] and got["through_the_gate"] == (got["calls"] if added else 0)
            good = good and fine
            seen["three settings on" if added else "as it comes"] = got
            print(f"{'three settings on' if added else 'as it comes':<20}{got['status']}, the bug is {'mended' if got['right'] else 'not mended'}; "
                  f"{got['calls']} calls to the model, {got['through_the_gate']} of them through the gate"
                  + ("" if fine else f"   <- not as it should be. {got['why']}"))
    if args.out:
        args.out.write_text(json.dumps({"system": platform.system(), "held_by": sandbox.backend(), "client": version, "model_usd": 0,
                                        "tokens_asked_for_a_call": MOST, "good": good, "runs": seen}, indent=1) + "\n")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
