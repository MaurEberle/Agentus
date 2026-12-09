from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db import init, reset
from app.db.vault import reset_memory, use_memory
from app.http.app import create_app
from app.llm.hub import PullCheck


@pytest.fixture
def api_env(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AGENTUS_NETWORK_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AGENTUS_NETWORK_VAULT", "memory")
    monkeypatch.delenv("AGENTUS_NETWORK_DEV", raising=False)
    # Hermetic: enqueue asks Ollama whether the model exists (M19).
    monkeypatch.setattr("app.llm.downloads._installed_before", lambda model: False)
    # Hermetic too: enqueue asks the Hugging Face registry about tag and file (2026-12-08).
    monkeypatch.setattr("app.llm.downloads.pull_check", lambda model: PullCheck())
    reset()
    use_memory()
    reset_memory()
    yield
    reset()
    reset_memory()


@pytest.fixture
def client(api_env) -> TestClient:
    init()
    return TestClient(create_app(), base_url="http://127.0.0.1")
