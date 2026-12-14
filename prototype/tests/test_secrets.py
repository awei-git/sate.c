"""A live run may sign in with a subscription token from secrets.yaml. The file is ignored by
git, the example holds a placeholder only, and the token goes into the model process's
environment and nowhere else."""
import subprocess
from pathlib import Path

from satec import clients

ROOT = Path(__file__).resolve().parents[2]
FAKE = "sk-test-not-a-real-token"


def test_the_token_from_the_secrets_file_reaches_the_process_environment(tmp_path, monkeypatch):
    monkeypatch.delenv(clients.TOKEN_ENV, raising=False)
    secrets = tmp_path / "secrets.yaml"
    secrets.write_text(f"claude_code_oauth_token: {FAKE}\n")
    assert clients.subscription_env(secrets)[clients.TOKEN_ENV] == FAKE


def test_a_token_already_in_the_environment_wins(tmp_path, monkeypatch):
    monkeypatch.setenv(clients.TOKEN_ENV, "from-env")
    secrets = tmp_path / "secrets.yaml"
    secrets.write_text(f"claude_code_oauth_token: {FAKE}\n")
    assert clients.subscription_env(secrets)[clients.TOKEN_ENV] == "from-env"


def test_the_example_placeholder_and_a_missing_file_add_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv(clients.TOKEN_ENV, raising=False)
    assert clients.TOKEN_ENV not in clients.subscription_env(ROOT / "secrets.example.yaml")
    assert clients.TOKEN_ENV not in clients.subscription_env(tmp_path / "none.yaml")


def test_secrets_yaml_is_ignored_by_git_anywhere_in_the_tree():
    for path in ("secrets.yaml", "prototype/secrets.yaml"):
        done = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
        assert done.returncode == 0, f"{path} is not ignored"
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert not [f for f in tracked if f.endswith("secrets.yaml") and not f.endswith("secrets.example.yaml")]
