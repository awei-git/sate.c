import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # so `import satec` works from any cwd

from satec.provider import ENV_VARS  # noqa: E402

# The model the environment asks for, kept for the live test only. Every other test runs on the
# stub, so a shell with SATEC_PROVIDER set still gets the offline results.
LIVE_ENV = {k: os.environ[k] for k in ENV_VARS if os.environ.get(k)}


@pytest.fixture(autouse=True)
def _offline_model(monkeypatch):
    for k in ENV_VARS:
        monkeypatch.delenv(k, raising=False)
