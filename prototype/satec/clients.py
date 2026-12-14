"""Model clients a project file can name in hurm.runtime.clients[].entrypoint.

A client is built from its own entry of the project file and has `name`, `model`,
`async generate(prompt, system=..., temperature=...)` and `get_stats()`.
"""
import asyncio
import json
import os
import tempfile
from pathlib import Path

TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
SECRETS = Path(__file__).resolve().parents[2] / "secrets.yaml"     # ignored by git; see secrets.example.yaml


def subscription_env(secrets=None) -> dict:
    """The environment for one `claude` process. A token already in the environment is used as
    it is. Otherwise, when secrets.yaml (or the file SATEC_SECRETS names) holds a
    `claude_code_oauth_token` that is not the example's placeholder, it is passed in the
    process's environment only. The token is never printed, logged or put in an error."""
    env = dict(os.environ)
    if env.get(TOKEN_ENV):
        return env
    path = Path(secrets or os.environ.get("SATEC_SECRETS") or SECRETS)
    if not path.is_file():
        return env
    import yaml
    token = (yaml.safe_load(path.read_text()) or {}).get("claude_code_oauth_token")
    if isinstance(token, str) and token.strip() and not token.strip().startswith("<"):
        env[TOKEN_ENV] = token.strip()
    return env


class ClaudeCli:
    """One model call is one `claude -p` process: no tools, none of the user's settings, and
    the step's system prompt in place of the default one. The model, the effort and the timeout
    are the entry's; nothing here picks a model.

    The command runs in the system's temporary directory, so no project instructions are read
    into the call. It signs in with the command line's own login, or with a subscription token
    from secrets.yaml when there is none in the environment (`subscription_env`).
    """

    def __init__(self, entry: dict):
        if not entry["model"]:
            raise ValueError(f"client {entry['id']}: the project file names no model")
        self.name, self.effort = entry["id"], entry["effort"]
        # model_env, when the entry names one and it is set, picks the model for this run
        self.model = (os.environ.get(entry["model_env"]) if entry.get("model_env") else None) or entry["model"]
        self.timeout_s = entry["timeout_s"]
        self.binary = entry["requires"]["binary"] or "claude"
        self.requests, self.cost_usd, self.answered_by = 0, 0.0, set()

    def command(self, prompt, system=None):
        argv = [self.binary, "-p", prompt, "--model", self.model, "--tools", "", "--setting-sources", "",
                "--output-format", "json"]
        if self.effort:
            argv += ["--effort", self.effort]
        if system:
            argv += ["--system-prompt", system]
        return argv

    async def generate(self, prompt, system=None, temperature=None):
        if temperature is not None:
            raise ValueError(f"client {self.name}: the command line takes no temperature; the step sets {temperature}")
        process = await asyncio.create_subprocess_exec(
            *self.command(prompt, system), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, cwd=tempfile.gettempdir(), env=subscription_env())
        try:
            out, err = await asyncio.wait_for(process.communicate(), timeout=self.timeout_s)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise TimeoutError(f"client {self.name}: no reply within {self.timeout_s} s") from None
        try:
            reply = json.loads(out)
        except ValueError:
            raise RuntimeError(f"client {self.name}: exit {process.returncode}, "
                               f"{(err or out).decode(errors='replace').strip()[:300]}") from None
        if reply.get("is_error") or not isinstance(reply.get("result"), str):
            raise RuntimeError(f"client {self.name}: {str(reply.get('result'))[:300]}")
        self.requests += 1
        self.cost_usd += reply.get("total_cost_usd") or 0.0
        self.answered_by.update(reply.get("modelUsage") or {})
        return reply["result"]

    def get_stats(self):
        return {"provider": "anthropic", "model": self.model, "requests": self.requests,
                "cost_usd": round(self.cost_usd, 6), "answered_by": sorted(self.answered_by)}
